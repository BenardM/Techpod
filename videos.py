"""Une vidéo verticale par sujet du dernier épisode, plus une page de validation (site/videos/)."""
import hashlib, html, json, re, subprocess, tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from build import ANCHOR, INTRO, MUSIC, MUSIC_VOLUME, SITE, SPEED, VOICE, duration, edge, spoken_text

W, H = 1080, 1920
OUT = SITE / "videos"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf"
COLORS = {"Tech": (64, 156, 255), "Développement": (255, 138, 61), "Intelligence": (168, 110, 255)}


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


def fit(draw, text, bold, size, width, height):
    """Plus grande taille de police qui tient dans la zone."""
    while True:
        font = ImageFont.truetype(FONT.format("-Bold" if bold else ""), size)
        lines = wrap(draw, text, font, width)
        if len(lines) * size * 1.3 <= height or size <= 30:
            return font, lines
        size -= 2


def frame(topic: dict, caption: str, date: str, path: Path) -> None:
    accent = next((c for k, c in COLORS.items() if topic["section"].startswith(k)), (80, 200, 160))
    image = Image.new("RGB", (W, H), (16, 18, 28))
    draw = ImageDraw.Draw(image)
    bold = lambda s: ImageFont.truetype(FONT.format("-Bold"), s)
    # Les marges basses et droites restent libres pour les boutons des réseaux.
    draw.text((80, 170), "TECHPOD", font=bold(64), fill=(255, 255, 255))
    draw.text((80, 255), date, font=ImageFont.truetype(FONT.format(""), 36), fill=(150, 155, 175))
    draw.rounded_rectangle((80, 340, 120 + draw.textlength(topic["section"].upper(), font=bold(30)), 402), 14, fill=accent)
    draw.text((100, 353), topic["section"].upper(), font=bold(30), fill=(16, 18, 28))
    font, lines = fit(draw, topic["title"], True, 76, 880, 440)
    y = 460
    for line in lines:
        draw.text((80, y), line, font=font, fill=(255, 255, 255))
        y += font.size * 1.25
    draw.rectangle((80, 940, 240, 950), fill=accent)
    if caption:
        font, lines = fit(draw, caption, False, 54, 860, 500)
        y = 1000
        for line in lines:
            draw.text((80, y), line, font=font, fill=(220, 224, 235))
            y += font.size * 1.3
    draw.text((80, 1540), "Voix de synthèse · résumé généré par IA", font=ImageFont.truetype(FONT.format(""), 28), fill=(120, 125, 145))
    image.save(path)


def render(topic: dict, date: str, target: Path) -> bool:
    parts = [(ANCHOR, topic["title"], "")] + [(VOICE, s, s) for s in topic["sentences"]]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        frames, audio = [], []
        for i, (voice, text, caption) in enumerate(parts):
            raw, wav, png = tmp / f"{i}.mp3", tmp / f"{i}.wav", tmp / f"{i}.png"
            if not edge(text, voice, raw):
                return False
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(raw), "-af", "apad=pad_dur=0.15",
                            "-ar", "44100", "-ac", "1", str(wav)], check=True)
            frame(topic, caption, date, png)
            length = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                           "-of", "csv=p=0", str(wav)], capture_output=True, text=True,
                                          check=True).stdout)
            frames.append(f"file '{png}'\nduration {length:.3f}")
            audio.append(f"file '{wav}'")
        (tmp / "v.txt").write_text("\n".join(frames + [f"file '{png}'"]))
        (tmp / "a.txt").write_text("\n".join(audio))
        mix = (f"[1:a]loudnorm=I=-14:TP=-1.5,apad=pad_dur=1[v];[2:a]volume={MUSIC_VOLUME}[m];"
               "[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", str(tmp / "v.txt"),
                        "-f", "concat", "-safe", "0", "-i", str(tmp / "a.txt"),
                        "-stream_loop", "-1", "-i", str(MUSIC), "-filter_complex", mix,
                        "-map", "0:v", "-map", "[a]", "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
                        "-tune", "stillimage", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                        "-ar", "44100", "-shortest", "-movflags", "+faststart", str(target)], check=True)
    return True


def main() -> None:
    source = sorted(Path("episodes").glob("????-??-??.md"))[-1]
    markdown = source.read_text(encoding="utf-8")
    date = "/".join(reversed(source.stem.split("-")))
    digest = hashlib.sha256((markdown + Path(__file__).read_text() + str(SPEED)).encode()).hexdigest()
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
