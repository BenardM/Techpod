"""Une vidéo verticale en traits minimalistes par sujet, plus une page de validation (site/videos/)."""
import array, hashlib, html, io, json, math, random, re, subprocess, tempfile, wave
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
# Scènes animées créées avec Higgsedit (Higgsfield) : 6 s chacune, dans cet ordre.
SCENES = ["alerte", "faille", "attaque", "fuite", "verrou", "bouclier", "correctif", "tunnel", "calendrier",
          "chiffre", "argent", "rachat", "justice", "lancement", "puce", "telephone", "reseau", "robot",
          "code", "monde", "interdit", "hausse"]
SCENE_FRAMES, SCENE_TOP = 6 * FPS, 730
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
# Repli sans storyboard : premier motif trouvé dans la phrase.
KEYWORDS = [
    (r"fuite|données (volées|exposées)|exfiltr", "fuite"), (r"mot de passe|authentifi|chiffrement|identifiant", "verrou"),
    (r"correct|mise à jour|patch|version corrigée", "correctif"), (r"VPN|accès à distance|connexion", "tunnel"),
    (r"attaqu|pirat|malveil|hacker|exploit", "attaque"), (r"faille|vulnérab|bug", "faille"),
    (r"justice|plainte|procur|amende|tribunal|loi\b|régulat", "justice"), (r"rachète|rachat|acqui", "rachat"),
    (r"milliard|million|dollar|euro|levée|investi", "argent"), (r"interdi|bloqu|suspen|refus", "interdit"),
    (r"hausse|croissance|record|progress|pour cent|%", "hausse"),
    (r"depuis|janvier|février|mars|avril|mai\b|juin|juillet|août|septembre|octobre|novembre|décembre|semaine", "calendrier"),
    (r"lance|annonce|dévoile|présente|disponible|sortie", "lancement"), (r"puce|mémoire|processeur|GPU", "puce"),
    (r"téléphone|iPhone|smartphone|application|montre|lunettes", "telephone"), (r"code|développeur|open source|framework|Java", "code"),
    (r"modèle|intelligence|réseau", "reseau"), (r"agent|assistant|robot", "robot"),
    (r"sécurité|protège|protection", "bouclier"), (r"alerte|attention|urgent", "alerte"),
]


def plan(text: str, storyboard: list[dict], previous: str) -> tuple[str, str]:
    """Scène et texte affiché pour une phrase : storyboard du jour, sinon mots-clés."""
    for entry in storyboard:
        if entry.get("debut") and text.startswith(entry["debut"]) and entry.get("scene") in SCENES:
            return entry["scene"], str(entry.get("texte", ""))[:28]
    found = [kind for pattern, kind in KEYWORDS if re.search(pattern, text, re.I)]
    fresh = [kind for kind in found if kind != previous]
    neutral = ["monde", "reseau", "robot", "telephone"]
    after = neutral[(neutral.index(previous) + 1) % len(neutral)] if previous in neutral else neutral[len(text) % len(neutral)]
    return (fresh or found or [after])[0], ""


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


def scene_frames(kind: str) -> list[Image.Image]:
    """Images d'une scène, en niveaux de gris (servent de masque, colorées selon la rubrique)."""
    source = Path("assets/loops/scenes.mp4")
    if not source.exists():
        return []
    start = SCENES.index(kind) * SCENE_FRAMES / FPS
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(start), "-i", str(source), "-frames:v",
                          str(SCENE_FRAMES), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         check=True, capture_output=True).stdout
    size = 1080 * 600
    return [Image.frombytes("L", (1080, 600), raw[i:i + size]) for i in range(0, len(raw) - size + 1, size)]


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
    def __init__(self, topic: dict, date: str):
        self.accent = next((v for k, v in THEMES.items() if topic["section"].startswith(k)), THEMES["Tech"])
        text = " ".join(topic["sentences"])
        self.loaded = (None, [])
        self.fill = Image.new("RGB", (W, 600), self.accent)
        self.dim = tuple((a * 3 + b) // 4 for a, b in zip(BG, self.accent))
        rng = random.Random(topic["title"])
        self.dots = [(rng.randrange(W), rng.randrange(210, 1750), rng.uniform(18, 50), rng.choice((3, 4, 6)))
                     for _ in range(20)]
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

    def illustrate(self, im: Image.Image, kind: str, label: str, local: int) -> None:
        if self.loaded[0] != kind:
            self.loaded = (kind, scene_frames(kind))
        frames = self.loaded[1]
        if frames:
            # Après 6 s, on reboucle sur la seconde moitié (mouvements périodiques).
            half = len(frames) // 2
            mask = frames[local if local < len(frames) else half + (local - half) % half]
            if local < 8:  # fondu entre deux scènes
                mask = mask.point(lambda v: v * (local + 1) // 9)
            im.paste(self.fill, (0, SCENE_TOP), mask)
        if label and local >= 8:
            d = ImageDraw.Draw(im)
            size = 96 if kind == "chiffre" else 46
            while d.textlength(label, font=font(size, 700)) > (340 if kind == "chiffre" else 888) and size > 26:
                size -= 2
            y = SCENE_TOP + 300 if kind == "chiffre" else SCENE_TOP + 635
            d.text((W / 2, y), label, font=font(size, 700), fill=TEXT, anchor="mm")

    def frame(self, n: int, total: int, caption: str, progress: float, level: float,
              kind: str, label: str, local: int) -> Image.Image:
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
        draw = ImageDraw.Draw(im)
        for x, y, speed, size in self.dots:  # fond animé : points qui montent
            py = 210 + int((y - 210 - t * speed) % 1540)
            if not 320 < py < 720:  # pas derrière le titre
                draw.ellipse((x, py, x + size, py + size), fill=self.dim)
        self.illustrate(im, kind, label, local)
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


def render(topic: dict, date: str, target: Path, storyboard: list[dict]) -> bool:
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
        elapsed, plans, previous = 0.0, [], ""
        for _, text, _ in parts:
            plans.append(plan(text, storyboard, previous))
            previous = plans[-1][0]
        for (voice, _, caption), data, (kind, label) in zip(parts, pcm, plans):
            start, elapsed = elapsed, elapsed + len(data) / 2 / 44100
            first = round(start * FPS)
            for n in range(first, round(elapsed * FPS)):
                timeline.append((caption, (n / FPS - start) / (elapsed - start), kind, label, n - first))
        volume = levels(full)
        scene = Scene(topic, date)
        mix = (f"[1:a]loudnorm=I=-14:TP=-1.5,apad=pad_dur=1[v];[2:a]volume={MUSIC_VOLUME}[m];"
               "[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]")
        encoder = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-i", str(full), "-stream_loop", "-1", "-i", str(MUSIC),
             "-filter_complex", mix, "-map", "0:v", "-map", "[a]", "-r", str(FPS), "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
             "-ar", "44100", "-shortest", "-movflags", "+faststart", str(target)], stdin=subprocess.PIPE)
        for n, (caption, progress, kind, label, local) in enumerate(timeline):
            level = volume[n] if n < len(volume) else 0.0
            encoder.stdin.write(scene.frame(n, len(timeline), caption, progress, level, kind, label, local).tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("ffmpeg a échoué")
    return True


def main() -> None:
    source = sorted(Path("episodes").glob("????-??-??.md"))[-1]
    markdown = source.read_text(encoding="utf-8")
    date = "/".join(reversed(source.stem.split("-")))
    board = source.with_suffix(".json")
    try:
        storyboard = json.loads(board.read_text(encoding="utf-8")) if board.exists() else []
        storyboard = [e for e in storyboard if isinstance(e, dict)]
    except (ValueError, TypeError):
        print("::warning::storyboard illisible, scènes choisies par mots-clés", flush=True)
        storyboard = []
    digest = hashlib.sha256((markdown + json.dumps(storyboard) + Path(__file__).read_text() + str(SPEED) + "".join(str(p.stat().st_size) for p in sorted(Path("assets").rglob("*")) if p.is_file())).encode()).hexdigest()
    OUT.mkdir(parents=True, exist_ok=True)
    state = OUT / "state.json"
    if state.exists() and json.loads(state.read_text()) == digest:
        return
    for old in OUT.iterdir():
        old.unlink()
    cards, complete = [], True
    for n, topic in enumerate(topics(markdown), 1):
        name = f"{source.stem}-{n:02}-{digest[:6]}.mp4"
        if not render(topic, date, OUT / name, storyboard):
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
