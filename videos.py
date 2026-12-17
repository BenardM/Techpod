"""Une vidéo verticale pixel art minimaliste par sujet, plus une page de validation (site/videos/)."""
import array, hashlib, html, io, json, math, random, re, subprocess, tempfile, wave
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw, ImageFont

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



W, H, FPS = 270, 480, 12  # dessin en petit, agrandi x4 sans lissage
THEMES = {  # rubrique : (clé, accent) ; palette mauve / rose / rouge
    "Tech": ("tech", (190, 150, 255)),
    "Développement": ("dev", (255, 92, 108)),
    "Intelligence": ("ia", (255, 130, 190)),
}
TOP, BOTTOM = (28, 14, 34), (48, 18, 44)  # fond prune
TEXT, MUTED = (248, 238, 246), (170, 140, 166)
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
ICONS = [  # premier motif trouvé : illustration
    (r"faille|vulnérab|pirat", "bug"), (r"fuite|données|mot de passe", "lock"),
    (r"justice|plainte|procur|amende|régulation", "scales"), (r"puce|mémoire|processeur", "chip"),
    (r"milliard|rachète|achat|investi", "coin"), (r"lunettes|téléphone|iPhone", "phone"),
    (r"modèle|agent|intelligence", "robot"), (r".", "globe"),
]


def font(size: int, weight: int = 400):
    return ImageFont.truetype(f"assets/fonts/pixelify-{weight}.ttf", size)


def sprite(kind: str, accent) -> Image.Image:
    """Illustrations pixel art originales, 32x32."""
    im = Image.new("RGBA", (32, 32))
    d = ImageDraw.Draw(im)
    ink, white = (12, 12, 24, 255), (240, 244, 255, 255)
    if kind == "bug":
        for y in (13, 19, 25):
            d.line((3, y - 3, 10, y), fill=white); d.line((28, y - 3, 21, y), fill=white)
        d.ellipse((8, 9, 23, 28), fill=accent, outline=ink); d.ellipse((11, 3, 20, 11), fill=white, outline=ink)
        d.line((15, 12, 15, 27), fill=ink, width=2); d.point([(13, 6), (18, 6)], fill=ink)
    elif kind == "lock":
        d.arc((8, 2, 23, 22), 180, 360, fill=white, width=3); d.line((9, 12, 9, 16), fill=white, width=3)
        d.line((22, 12, 22, 16), fill=white, width=3)
        d.rectangle((5, 15, 26, 29), fill=accent, outline=ink); d.ellipse((13, 18, 18, 23), fill=ink)
        d.rectangle((15, 22, 16, 26), fill=ink)
    elif kind == "scales":
        d.rectangle((15, 4, 16, 28), fill=white); d.rectangle((9, 28, 22, 30), fill=white)
        d.rectangle((3, 7, 28, 8), fill=white)
        for x in (5, 26):
            d.line((x, 8, x - 4, 18), fill=white); d.line((x, 8, x + 4, 18), fill=white)
            d.pieslice((x - 5, 13, x + 5, 23), 0, 180, fill=accent)
    elif kind == "chip":
        for p in range(8, 26, 4):
            d.rectangle((p, 2, p + 1, 29), fill=white); d.rectangle((2, p, 29, p + 1), fill=white)
        d.rectangle((6, 6, 25, 25), fill=ink, outline=accent); d.rectangle((11, 11, 20, 20), fill=accent)
    elif kind == "coin":
        d.ellipse((3, 3, 28, 28), fill=accent, outline=ink); d.ellipse((7, 7, 24, 24), outline=white)
        d.arc((11, 9, 23, 23), 50, 310, fill=ink, width=2)
        d.line((9, 14, 18, 14), fill=ink); d.line((9, 18, 17, 18), fill=ink)
    elif kind == "phone":
        d.rounded_rectangle((8, 1, 23, 30), 3, fill=ink, outline=white); d.rectangle((10, 5, 21, 25), fill=accent)
        d.rectangle((13, 27, 18, 28), fill=white); d.line((12, 9, 19, 9), fill=white); d.line((12, 12, 17, 12), fill=white)
    elif kind == "robot":
        d.line((15, 1, 15, 6), fill=white); d.rectangle((13, 0, 17, 2), fill=accent)
        d.rectangle((5, 7, 26, 24), fill=white, outline=ink); d.rectangle((8, 10, 23, 19), fill=ink)
        d.rectangle((10, 13, 13, 16), fill=accent); d.rectangle((18, 13, 21, 16), fill=accent)
        d.rectangle((10, 26, 21, 31), fill=accent); d.rectangle((2, 13, 4, 18), fill=accent); d.rectangle((27, 13, 29, 18), fill=accent)
    else:
        d.ellipse((3, 3, 28, 28), fill=accent, outline=ink); d.ellipse((10, 3, 21, 28), outline=white)
        d.line((3, 15, 28, 15), fill=white); d.line((6, 8, 25, 8), fill=white); d.line((6, 23, 25, 23), fill=white)
    return im


def logos(text: str) -> list[Image.Image]:
    colors = json.loads(Path("assets/logos/colors.json").read_text())
    found = []
    for pattern, slug in BRANDS.items():
        match = re.search(pattern, text)
        if match and slug in colors:
            found.append((match.start(), slug))
    tiles = []
    for _, slug in sorted(found)[:3]:
        color = "#" + colors[slug]
        r, g, b = (int(colors[slug][i:i + 2], 16) for i in (0, 2, 4))
        svg = Path(f"assets/logos/{slug}.svg").read_text().replace("<svg ", f'<svg fill="{color}" ', 1)
        png = cairosvg.svg2png(bytestring=svg.encode(), output_width=36, output_height=36)
        light = 0.3 * r + 0.6 * g + 0.1 * b > 190
        tile = Image.new("RGBA", (46, 46))
        ImageDraw.Draw(tile).rounded_rectangle((0, 0, 45, 45), 10, fill=(28, 14, 34) if light else (248, 238, 246))
        tile.alpha_composite(Image.open(io.BytesIO(png)).convert("RGBA"), (5, 5))
        tiles.append(tile)
    return tiles


def loop_frames(key: str, tmp: Path) -> list[Path]:
    """Fond animé (motion design Higgsfield) : un seul fichier, 8 s par rubrique."""
    source = Path("assets/loops/loops.mp4")
    if not source.exists():
        return []
    start = ["tech", "dev", "ia"].index(key) * 8
    subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(start), "-i", str(source), "-t", "8", "-vf",
                    f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}",
                    str(tmp / "loop%04d.png")], check=True)
    return sorted(tmp.glob("loop*.png"))


class Scene:
    def __init__(self, topic: dict, date: str, tmp: Path):
        self.topic, self.date = topic, date
        self.key, self.accent = next(
            (v for k, v in THEMES.items() if topic["section"].startswith(k)), THEMES["Tech"])
        rng = random.Random(topic["title"])
        self.sky = Image.new("RGB", (W, H))
        d = ImageDraw.Draw(self.sky)
        for y in range(H):
            d.line((0, y, W, y), fill=tuple(int(a + (b - a) * y / H) for a, b in zip(TOP, BOTTOM)))
        # Quelques pixels qui montent lentement : seul décor.
        self.dots = [(rng.randrange(W), rng.randrange(H), rng.uniform(4, 11), rng.choice((1, 2, 2, 3)))
                     for _ in range(14)]
        text = " ".join([topic["title"], *topic["sentences"]])
        kind = next(k for p, k in ICONS if re.search(p, topic["title"] + " " + text[:250], re.I))
        self.tiles = logos(text)
        # Une seule illustration : les logos cités, sinon une icône.
        self.icon = None if self.tiles else sprite(kind, self.accent).resize((64, 64), Image.NEAREST)
        self.loop = loop_frames(self.key, tmp)
        probe = ImageDraw.Draw(self.sky.copy())
        size = 24
        while True:
            self.title_font = font(size, 700)
            self.title = wrap(probe, topic["title"], self.title_font, 222)
            if len(self.title) * (size + 4) <= 120 or size <= 14:
                break
            size -= 1

    def background(self, n: int) -> Image.Image:
        if self.loop:
            return Image.open(self.loop[n % len(self.loop)]).convert("RGB")
        im = self.sky.copy()
        d = ImageDraw.Draw(im)
        for x, y, speed, size in self.dots:
            py = int((y - n / FPS * speed) % H)
            d.rectangle((x, py, x + size - 1, py + size - 1),
                        fill=tuple((c + 2 * b) // 3 for c, b in zip(self.accent, BOTTOM)))
        return im

    def frame(self, n: int, total: int, caption: str, progress: float, level: float, anchor: bool) -> Image.Image:
        t = n / FPS
        im = self.background(n).convert("RGBA")
        d = ImageDraw.Draw(im)
        d.fontmode = "1"  # sans lissage : texte en pixels nets

        d.text((24, 30), "TECHPOD", font=font(14, 700), fill=TEXT)
        d.text((W - 24 - d.textlength(self.date, font=font(13)), 31), self.date, font=font(13), fill=MUTED)
        d.text((24, 74), self.topic["section"].upper(), font=font(13), fill=self.accent)
        d.rectangle((24, 93, 24 + int(28 * min(1, t * 2)), 94), fill=self.accent)
        shown = int(t * 34)  # titre tapé lettre par lettre
        for i, line in enumerate(self.title):
            d.text((24, 106 + i * (self.title_font.size + 4)), line[:max(0, shown)], font=self.title_font, fill=TEXT)
            shown -= len(line)

        rise = int(14 * math.exp(-4 * max(0, t - 0.4)))
        if t > 0.4:
            if self.icon:
                im.alpha_composite(self.icon, (24, 238 + rise))
            for i, tile in enumerate(self.tiles):
                im.alpha_composite(tile, (24 + i * 54, 246 + rise))

        if caption:
            words = caption.split()
            visible = max(1, math.ceil(len(words) * min(1, progress * 1.12)))
            size = 17
            while True:
                f = font(size)
                lines = wrap(d, caption, f, 222)
                if len(lines) * (size + 4) <= 96 or size <= 11:
                    break
                size -= 1
            count = 0
            for i, line in enumerate(lines):
                x = 24
                for word in line.split():
                    count += 1
                    if count <= visible:
                        d.text((x, 320 + i * (size + 4)), word, font=f,
                               fill=self.accent if count == visible else TEXT)
                    x += d.textlength(word + " ", font=f)

        for i in range(5):  # indicateur de voix
            height = 2 + int(level * 12 * abs(math.sin(i * 1.7 + t * 9)))
            d.rectangle((24 + i * 6, 436 - height // 2, 26 + i * 6, 436 + height // 2), fill=self.accent)
        d.text((62, 429), "Voix de synthèse · résumé IA", font=font(13), fill=MUTED)
        d.rectangle((0, H - 3, int(W * n / max(1, total - 1)), H), fill=self.accent)
        return im.convert("RGB")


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
                timeline.append((caption, (n / FPS - start) / (elapsed - start), voice == ANCHOR))
        volume = levels(full)
        scene = Scene(topic, date, tmp)
        mix = (f"[1:a]loudnorm=I=-14:TP=-1.5,apad=pad_dur=1[v];[2:a]volume={MUSIC_VOLUME}[m];"
               "[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a];"
               "[0:v]scale=1080:1920:flags=neighbor[o]")
        encoder = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-i", str(full), "-stream_loop", "-1", "-i", str(MUSIC),
             "-filter_complex", mix, "-map", "[o]", "-map", "[a]", "-r", str(FPS), "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
             "-ar", "44100", "-shortest", "-movflags", "+faststart", str(target)], stdin=subprocess.PIPE)
        for n, (caption, progress, anchor) in enumerate(timeline):
            level = volume[n] if n < len(volume) else 0.0
            encoder.stdin.write(scene.frame(n, len(timeline), caption, progress, level, anchor).tobytes())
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
