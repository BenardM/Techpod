"""Une vidéo verticale pixel art par sujet, plus une page de validation (site/videos/)."""
import array, hashlib, html, io, json, math, random, re, subprocess, tempfile, wave
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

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
THEMES = {  # rubrique : (clé, accent, ciel haut, ciel bas)
    "Tech": ("tech", (70, 190, 255), (10, 14, 40), (30, 52, 100)),
    "Développement": ("dev", (255, 150, 60), (24, 10, 32), (86, 34, 58)),
    "Intelligence": ("ia", (186, 130, 255), (14, 8, 40), (54, 30, 104)),
}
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
        d.ellipse((3, 3, 28, 28), fill=(255, 200, 60), outline=ink); d.ellipse((7, 7, 24, 24), outline=(180, 120, 20))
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


def mascot(accent, mouth: int, blink: bool, anchor: bool) -> Image.Image:
    """Présentateur robot : casque pour Rémy, antenne pour Vivienne ; la bouche suit la voix."""
    im = Image.new("RGBA", (40, 44))
    d = ImageDraw.Draw(im)
    ink, body = (12, 12, 24, 255), (226, 230, 244, 255)
    if anchor:
        d.arc((5, 2, 34, 28), 180, 360, fill=accent, width=3)
        d.rectangle((3, 14, 7, 23), fill=accent); d.rectangle((32, 14, 36, 23), fill=accent)
    else:
        d.line((20, 1, 20, 7), fill=body); d.rectangle((18, 0, 22, 3), fill=accent)
    d.rectangle((7, 6, 32, 29), fill=body, outline=ink); d.rectangle((10, 10, 29, 26), fill=ink)
    for x in (14, 23):
        d.rectangle((x, 15 if blink else 13, x + 2, 15 if blink else 17), fill=accent)
    d.rectangle((16, 21, 23, 21 + mouth), fill=accent)
    d.rectangle((11, 31, 28, 43), fill=accent, outline=ink); d.rectangle((18, 33, 21, 40), fill=body)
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
        ImageDraw.Draw(tile).rounded_rectangle((0, 0, 45, 45), 6, fill=(24, 24, 32) if light else (250, 250, 252))
        tile.alpha_composite(Image.open(io.BytesIO(png)).convert("RGBA"), (5, 5))
        tiles.append(tile)
    return tiles


def loop_frames(key: str, tmp: Path) -> list[Path]:
    """Images d'une boucle fournie (Higgsfield par exemple), si elle existe."""
    source = Path(f"assets/loops/{key}.mp4")
    if not source.exists():
        return []
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(source), "-t", "10", "-vf",
                    f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}",
                    str(tmp / "loop%04d.png")], check=True)
    return sorted(tmp.glob("loop*.png"))


class Scene:
    def __init__(self, topic: dict, date: str, tmp: Path):
        self.topic, self.date = topic, date
        self.key, self.accent, top, bottom = next(
            (v for k, v in THEMES.items() if topic["section"].startswith(k)), THEMES["Tech"])
        rng = random.Random(topic["title"])
        self.sky = Image.new("RGB", (W, H))
        d = ImageDraw.Draw(self.sky)
        for y in range(0, H, 6):  # dégradé en bandes, façon 16 bits
            d.rectangle((0, y, W, y + 5), fill=tuple(int(a + (b - a) * y / H) for a, b in zip(top, bottom)))
        self.stars = [(rng.randrange(W), rng.randrange(H // 2), rng.random() * 6) for _ in range(55)]
        self.towers = [[(x, rng.randrange(20, hmax), rng.randrange(14, 30)) for x in range(0, 2 * W, 26)]
                       for hmax in (80, 52)]
        text = " ".join([topic["title"], *topic["sentences"]])
        kind = next(k for p, k in ICONS if re.search(p, topic["title"] + " " + text[:250], re.I))
        self.icon = sprite(kind, self.accent).resize((64, 64), Image.NEAREST)
        self.tiles = logos(text)
        self.loop = loop_frames(self.key, tmp)
        probe = ImageDraw.Draw(self.sky.copy())
        size = 24
        while True:
            self.title_font = font(size, 700)
            self.title = wrap(probe, topic["title"], self.title_font, 236)
            if len(self.title) * (size + 3) <= 90 or size <= 14:
                break
            size -= 1

    def background(self, n: int) -> Image.Image:
        t = n / FPS
        if self.loop:
            return ImageEnhance.Brightness(Image.open(self.loop[n % len(self.loop)]).convert("RGB")).enhance(0.45)
        im = self.sky.copy()
        d = ImageDraw.Draw(im)
        for x, y, phase in self.stars:
            if math.sin(t * 2 + phase) > -0.4:
                big = math.sin(t * 2 + phase) > 0.9
                d.rectangle((x, y, x + big, y + big), fill=(220, 230, 255))
        for layer, (speed, shade, base) in enumerate(((5, (24, 24, 52), 420), (11, (12, 12, 30), 436))):
            for i, (x, height, width) in enumerate(self.towers[layer]):
                px = int((x - t * speed) % (2 * W)) - 30
                d.rectangle((px, base - height, px + width, H), fill=shade)
                for wy in range(base - height + 4, base - 3, 8):
                    for wx in range(px + 3, px + width - 2, 7):
                        if (wx - px + wy * 3 + i * 5 + int(t * 1.5 + i) % 3) % 11 < 3:
                            d.rectangle((wx, wy, wx + 1, wy + 2), fill=self.accent)
        d.rectangle((0, 440, W, H), fill=(8, 8, 20))
        for k in range(9):  # sol en perspective qui défile
            y = 440 + ((k + t * 1.2) % 9) ** 1.7
            d.line((0, y, W, y), fill=tuple(c // 3 for c in self.accent))
        return im

    def frame(self, n: int, total: int, caption: str, progress: float, level: float, anchor: bool) -> Image.Image:
        t = n / FPS
        im = self.background(n).convert("RGBA")
        d = ImageDraw.Draw(im)
        d.fontmode = "1"  # sans lissage : texte en pixels nets

        def write(x, y, text, f, fill=(255, 255, 255)):
            d.text((x + 1, y + 1), text, font=f, fill=(0, 0, 0))
            d.text((x, y), text, font=f, fill=fill)

        write(16, 26, "TECHPOD", font(22, 700), self.accent if int(t * 2) % 9 == 0 else (255, 255, 255))
        write(W - 16 - int(d.textlength(self.date, font=font(14))), 31, self.date, font(14), (170, 176, 200))
        label = self.topic["section"].upper()
        slide = int(max(0, 1 - t * 3) * -200)
        d.rectangle((16 + slide, 55, 28 + slide + d.textlength(label, font=font(14)), 73), fill=self.accent)
        d.text((22 + slide, 56), label, font=font(14), fill=(10, 10, 20))
        shown = int(t * 34)  # titre tapé lettre par lettre
        for i, line in enumerate(self.title):
            write(16, 80 + i * (self.title_font.size + 3), line[:max(0, shown)], self.title_font)
            shown -= len(line)

        bob = round(math.sin(t * 2.4) * 4)
        for k in range(10):  # particules autour de l'illustration
            a = t * 0.9 + k * 0.628
            x, y = 62 + math.cos(a) * 44, 212 + math.sin(a) * 34
            d.rectangle((x, y, x + 1, y + 1), fill=self.accent)
        im.alpha_composite(self.icon, (30, 180 + bob))
        for i, tile in enumerate(self.tiles):  # logos qui rebondissent à l'arrivée
            age = t - 0.6 - i * 0.35
            if age > 0:
                drop = int(-60 * math.exp(-5 * age) * abs(math.cos(9 * age)))
                im.alpha_composite(tile, (118 + i * 48, 190 + drop + round(math.sin(t * 2 + i) * 2)))

        if caption:
            words = caption.split()
            visible = max(1, math.ceil(len(words) * min(1, progress * 1.12)))
            size = 17
            while True:
                f = font(size)
                lines = wrap(d, caption, f, 222)
                if len(lines) * (size + 3) <= 96 or size <= 11:
                    break
                size -= 1
            box = Image.new("RGBA", im.size)
            ImageDraw.Draw(box).rectangle((10, 254, W - 10, 264 + len(lines) * (size + 3)), fill=(6, 6, 18, 205),
                                          outline=self.accent)
            im.alpha_composite(box)
            count = 0
            for i, line in enumerate(lines):
                x = 20
                for word in line.split():
                    count += 1
                    if count <= visible:
                        write(x, 258 + i * (size + 3), word, f, self.accent if count == visible else (232, 236, 250))
                    x += d.textlength(word + " ", font=f)

        face = mascot(self.accent, int(level * 4), n % 37 < 2, anchor).resize((60, 66), Image.NEAREST)
        im.alpha_composite(face, (16, 366 + (round(math.sin(t * 5)) if level > 0.2 else 0)))
        for i in range(14):  # égaliseur
            height = 2 + int(level * 16 * abs(math.sin(i * 1.7 + t * 9)))
            d.rectangle((86 + i * 6, 415 - height, 89 + i * 6, 415), fill=self.accent)
        write(86, 419, "Voix de synthèse · résumé IA", font(13), (190, 196, 220))
        d.rectangle((0, 0, int(W * n / max(1, total - 1)), 3), fill=self.accent)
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
