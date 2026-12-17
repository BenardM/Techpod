"""Une vidéo verticale en traits minimalistes par sujet, plus une page de validation (site/videos/)."""
import array, hashlib, html, io, json, math, re, subprocess, tempfile, wave
from pathlib import Path

import cairosvg
from PIL import Image, ImageChops, ImageDraw, ImageFont

from build import ANCHOR, MUSIC, MUSIC_VOLUME, SITE, SPEED, VOICE, edge, spoken_text

OUT = SITE / "videos"


def topics(markdown: str) -> list[dict]:
    body = re.split(r"(?im)^\W*liens\W*$", markdown)[0]
    section, found = None, []
    for block in re.split(r"\n\s*\n", body):
        block = block.strip()
        if block.startswith("##"):
            name = block.lstrip("# ").strip()
            section = None if "sommaire" in name.lower() else name
            continue
        text = spoken_text(block)
        # Ignore le sommaire, la conclusion et les paragraphes « rien à signaler ».
        if not section or block.startswith(("-", "#")) or text.startswith("C'est tout") or len(text.split()) < 40:
            continue
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý«])", text)
        found.append({"section": section, "title": sentences[0], "sentences": sentences[1:]})
    return found


def wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line]




W, H, FPS = 1080, 1920, 24
BG, TEXT, MUTED, RULE = (23, 13, 28), (247, 238, 245), (141, 115, 137), (61, 42, 66)
THEMES = {"Tech": (195, 162, 255), "Développement": (255, 100, 114), "Intelligence": (255, 134, 192)}
# Dessins animés créés avec Higgsedit (Higgsfield) : 3 s chacun, dans cet ordre.
DRAWINGS = ["bug", "shield", "lock", "scales", "chip", "coin", "phone", "robot", "network", "globe"]
DRAWING_SECONDS = 3
BRANDS = {  # motif dans le texte : logo (fichiers officiels Simple Icons)
    r"Gemini": "googlegemini", r"Chrome": "googlechrome", r"Google": "google", r"Apple|iPhone": "apple",
    r"Samsung": "samsung", r"Meta\b|WhatsApp": "meta", r"Cisco": "cisco", r"Tomcat": "apachetomcat",
    r"GitLab": "gitlab", r"GitHub": "github", r"Replit": "replit", r"Anthropic|Claude": "anthropic",
    r"Spring": "spring", r"Angular": "angular", r"TypeScript": "typescript", r"Next\.js": "nextdotjs",
    r"Fortinet": "fortinet", r"\bF5\b": "f5", r"\bSAP\b": "sap", r"Veeam": "veeam",
    r"New York Times": "newyorktimes", r"Nvidia": "nvidia", r"TikTok": "tiktok", r"Firefox": "firefox",
    r"Linux": "linux", r"Android": "android", r"Docker": "docker", r"Kubernetes": "kubernetes",
    r"Mistral": "mistralai", r"Hugging Face": "huggingface", r"DeepSeek": "deepseek",
    r"Alibaba": "alibabadotcom", r"YouTube": "youtube", r"Cloudflare": "cloudflare", r"Intel\b": "intel",
}
ICONS = [  # premier motif trouvé, dans le titre puis dans le texte
    (r"fuite|données|mot de passe|chiffr", "lock"), (r"faille|vulnérab|malveil|pirat|attaqu", "bug"),
    (r"justice|plainte|procur|amende|tribunal|attaquent|régulation|loi\b", "scales"),
    (r"rachète|rachat|achat|milliard|investi|levée", "coin"), (r"puce|mémoire|processeur|GPU", "chip"),
    (r"sécurité|pare-feu|cyber|alerte", "shield"), (r"lunettes|téléphone|iPhone|smartphone|montre", "phone"),
    (r"agent|assistant|robot", "robot"), (r"modèle|intelligence|réseau", "network"),
]


def drawing_for(title: str, text: str) -> str:
    for source in (title, text):
        for pattern, kind in ICONS:
            if re.search(pattern, source, re.I):
                return kind
    return "globe"


def font(size: int, weight: int = 400):
    return ImageFont.truetype(f"assets/fonts/dm-sans-latin-{weight}-normal.woff", size)


def logos(text: str) -> list[Image.Image]:
    """Logos des marques citées, en une seule couleur discrète."""
    found = []
    for pattern, slug in BRANDS.items():
        match = re.search(pattern, text)
        if match and Path(f"assets/logos/{slug}.svg").exists():
            found.append((match.start(), slug))
    images = []
    for _, slug in sorted(found)[:3]:
        svg = Path(f"assets/logos/{slug}.svg").read_text().replace("<svg ", '<svg fill="#f7eef5" ', 1)
        png = cairosvg.svg2png(bytestring=svg.encode(), output_width=48, output_height=48)
        images.append(Image.open(io.BytesIO(png)).convert("RGBA"))
    return images


def drawing_frames(kind: str, tmp: Path) -> list[Image.Image]:
    """Images du dessin, en niveaux de gris (servent de masque, colorées selon la rubrique)."""
    source = Path("assets/loops/traits.mp4")
    if not source.exists():
        return []
    start = DRAWINGS.index(kind) * DRAWING_SECONDS
    subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(start), "-i", str(source), "-frames:v",
                    str(DRAWING_SECONDS * FPS), "-vf", f"fps={FPS},format=gray", str(tmp / "d%04d.png")], check=True)
    return [Image.open(p).copy() for p in sorted(tmp.glob("d*.png"))]


def fit(draw, text: str, width: int, height: int, size: int, smallest: int):
    while True:
        face = font(size)
        lines = wrap(draw, text, face, width)
        if len(lines) * int(size * 1.28) <= height or size <= smallest:
            return face, lines, int(size * 1.28)
        size -= 2


def spaced(draw, x: int, y: int, text: str, face, fill, spacing: int) -> None:
    for char in text:
        draw.text((x, y), char, font=face, fill=fill)
        x += draw.textlength(char, font=face) + spacing


class Scene:
    def __init__(self, topic: dict, date: str, tmp: Path):
        self.accent = next((v for k, v in THEMES.items() if topic["section"].startswith(k)), THEMES["Tech"])
        text = " ".join(topic["sentences"])
        self.drawing = drawing_frames(drawing_for(topic["title"], text), tmp)
        self.fill = Image.new("RGB", (W, 640), self.accent)
        self.blank = Image.new("RGB", (W, H), BG)
        base = self.blank.copy()
        d = ImageDraw.Draw(base)
        d.text((96, 116), "techpod", font=font(40, 700), fill=TEXT)
        d.text((984 - d.textlength(date, font=font(32)), 122), date, font=font(32), fill=MUTED)
        d.rectangle((96, 196, 984, 197), fill=RULE)
        d.text((96, 1765), "Voix de synthèse · résumé IA", font=font(28), fill=MUTED)
        for i, logo in enumerate(reversed(logos(topic["title"] + " " + text))):
            base.paste(logo, (936 - i * 72, 1756), logo)
        self.base = base
        # Titre et rubrique : calque séparé, qui monte en fondu au début.
        head = base.copy()
        d = ImageDraw.Draw(head)
        spaced(d, 96, 268, topic["section"].upper(), font(30), self.accent, 5)
        face, lines, step = fit(d, topic["title"], 888, 390, 76, 44)
        for i, line in enumerate(lines):
            d.text((96, 344 + i * step), line, font=face, fill=TEXT)
        self.head = head
        self.cache = {}

    def caption_layer(self, caption: str, visible: int) -> Image.Image:
        key = (caption, visible)
        if key not in self.cache:
            layer = self.head.copy()
            d = ImageDraw.Draw(layer)
            face, lines, step = fit(d, caption, 888, 190, 46, 30)
            count = 0
            for i, line in enumerate(lines):
                x = 96
                for word in line.split():
                    count += 1
                    if count <= visible:
                        d.text((x, 1440 + i * step), word, font=face, fill=self.accent if count == visible else TEXT)
                    x += d.textlength(word + " ", font=face)
            self.cache = {key: layer}
        return self.cache[key]

    def wave(self, t: float, level: float) -> Image.Image:
        """Ligne continue qui ondule avec la voix (dessinée en double taille puis réduite)."""
        strip = Image.new("RGB", (888 * 2, 100 * 2), BG)
        points = []
        for x in range(0, 888 * 2 + 1, 6):
            u = x / (888 * 2)
            swell = math.sin(u * math.pi) * (4 + 70 * level)
            points.append((x, 100 + swell * math.sin(u * 46 - t * 9) * (0.6 + 0.4 * math.sin(u * 13 + t * 3))))
        ImageDraw.Draw(strip).line(points, fill=self.accent, width=6, joint="curve")
        return strip.resize((888, 100), Image.LANCZOS)

    def frame(self, n: int, total: int, caption: str, progress: float, level: float) -> Image.Image:
        t = n / FPS
        words = caption.split()
        visible = max(1, math.ceil(len(words) * min(1, progress * 1.12))) if words else 0
        layer = self.caption_layer(caption, visible)
        if t < 0.6:  # apparition en fondu du titre
            ease = 1 - (1 - t / 0.6) ** 3
            moved = self.base.copy()
            moved.paste(layer.crop((0, 240, W, 760)), (0, 240 + int(24 * (1 - ease))))
            im = Image.blend(self.base, moved, ease)
        else:
            im = layer.copy()
        if self.drawing:
            im.paste(self.fill, (0, 760), self.drawing[min(n, len(self.drawing) - 1)])
        im.paste(self.wave(t, level), (96, 1640))
        ImageDraw.Draw(im).rectangle((0, H - 6, int(W * n / max(1, total - 1)), H), fill=self.accent)
        return im


def levels(path: Path) -> list[float]:
    """Volume de la voix pour chaque image (anime la bouche et l'égaliseur)."""
    with wave.open(str(path)) as w:
        step = w.getframerate() // FPS
        values = []
        while data := w.readframes(step):
            samples = array.array("h", data)
            values.append(math.sqrt(sum(s * s for s in samples) / len(samples)))
    peak = max(values, default=0) or 1
    return [min(1.0, v / peak * 1.4) for v in values]


def render(topic: dict, date: str, target: Path) -> bool:
    parts = [(ANCHOR, topic["title"], "")] + [(VOICE, s, s) for s in topic["sentences"]]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        timeline, pcm = [], []
        for i, (voice, text, caption) in enumerate(parts):
            raw, wav = tmp / f"{i}.mp3", tmp / f"{i}.wav"
            if not edge(text, voice, raw):
                return False
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw), "-af", "apad=pad_dur=0.15",
                            "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", str(wav)], check=True)
            with wave.open(str(wav)) as w:
                pcm.append(w.readframes(w.getnframes()))
        full = tmp / "voix.wav"
        with wave.open(str(full), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
            w.writeframes(b"".join(pcm))
        elapsed = 0.0
        for (voice, _, caption), data in zip(parts, pcm):
            start, elapsed = elapsed, elapsed + len(data) / 2 / 44100
            for n in range(round(start * FPS), round(elapsed * FPS)):
                timeline.append((caption, (n / FPS - start) / (elapsed - start)))
        volume = levels(full)
        scene = Scene(topic, date, tmp)
        mix = (f"[1:a]loudnorm=I=-14:TP=-1.5,apad=pad_dur=1[v];[2:a]volume={MUSIC_VOLUME}[m];"
               "[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]")
        encoder = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-i", str(full), "-stream_loop", "-1", "-i", str(MUSIC),
             "-filter_complex", mix, "-map", "0:v", "-map", "[a]", "-r", str(FPS), "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
             "-ar", "44100", "-shortest", "-movflags", "+faststart", str(target)], stdin=subprocess.PIPE)
        for n, (caption, progress) in enumerate(timeline):
            level = volume[n] if n < len(volume) else 0.0
            encoder.stdin.write(scene.frame(n, len(timeline), caption, progress, level).tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("ffmpeg a échoué")
    return True


def main() -> None:
    source = sorted(Path("episodes").glob("????-??-??.md"))[-1]
    markdown = source.read_text(encoding="utf-8")
    date = "/".join(reversed(source.stem.split("-")))
    digest = hashlib.sha256((markdown + Path(__file__).read_text() + str(SPEED) + "".join(str(p.stat().st_size) for p in sorted(Path("assets").rglob("*")) if p.is_file())).encode()).hexdigest()
    OUT.mkdir(parents=True, exist_ok=True)
    state = OUT / "state.json"
    if state.exists() and json.loads(state.read_text()) == digest:
        return
    for old in OUT.iterdir():
        old.unlink()
    cards, complete = [], True
    for n, topic in enumerate(topics(markdown), 1):
        name = f"{source.stem}-{n:02}-{digest[:6]}.mp4"
        if not render(topic, date, OUT / name):
            print(f"::warning::vidéo {n} non générée (voix indisponible)", flush=True)
            complete = False
            continue
        post = f"{topic['title']}\n\nSynthèse générée par IA. #tech #actu #dev #IA"
        cards.append(f"""<article><h2>{n}. {html.escape(topic['title'])}</h2>
<video src="{name}" controls playsinline preload="metadata"></video>
<p><a href="{name}" download>Télécharger la vidéo</a></p>
<textarea readonly rows="5">{html.escape(post)}</textarea></article>""")
    (OUT / "index.html").write_text(f"""<!doctype html><html lang="fr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Techpod vidéos</title><style>body{{font:16px system-ui;margin:16px;max-width:480px}}
video,textarea{{width:100%}}video{{aspect-ratio:9/16;background:#000}}article{{margin-bottom:40px}}</style>
<h1>Vidéos du {date}</h1>{''.join(cards)}</html>""", encoding="utf-8")
    if complete:
        state.write_text(json.dumps(digest))


if __name__ == "__main__":
    main()
