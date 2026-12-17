"""Transforme episodes/AAAA-MM-JJ.md en MP3 (edge-tts, Piper en secours) et régénère le flux podcast dans site/."""
import hashlib, html, re, subprocess, sys, tempfile, time
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path

BASE_URL = "https://benardm.github.io/Techpod"
VOICE = "fr-FR-VivienneMultilingualNeural"  # voix en ligne de Microsoft Edge (edge-tts)
BACKUP_VOICE = "fr_FR-siwis-medium"  # Piper, hors ligne, licence CC BY 4.0
SAMPLE_VOICES = {"vivienne": VOICE, "remy": "fr-FR-RemyMultilingualNeural"}
KEEP = 14
SITE = Path("site")


def spoken_text(markdown: str) -> str:
    """Retire la section « Liens », les URL et la mise en forme Markdown."""
    text = re.split(r"(?im)^\W*liens\W*$", markdown)[0]
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"(?m)^\s*(#+|[-*>])\s+", "", text)
    text = re.sub(r"[*_`]+", "", text)
    lines = [l.strip() for l in text.splitlines() if l.strip(" -")]
    # Un point final aux titres pour que la voix marque une pause.
    return "\n".join(l if l[-1] in ".!?:…»" else l + "." for l in lines)


def edge(text: str, voice: str, out: Path) -> bool:
    """Synthèse avec edge-tts, trois essais. Renvoie False si le service refuse."""
    source = out.with_suffix(".txt")
    source.write_text(text, encoding="utf-8")
    for attempt in range(3):
        result = subprocess.run(["edge-tts", "--voice", voice, "-f", str(source),
                                 "--write-media", str(out)])
        if result.returncode == 0 and out.stat().st_size > 0:
            return True
        time.sleep(10 * (attempt + 1))
    return False


def encode(source: Path, mp3: Path) -> None:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(source),
                    "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "44100", "-b:a", "64k",
                    str(mp3)], check=True)


def synthesize(text: str, mp3: Path) -> bool:
    """Crée le MP3. Renvoie False si la voix de secours a été utilisée."""
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp, "a.mp3")
        ok = edge(text, VOICE, raw)
        if not ok:
            print("::warning::edge-tts indisponible, voix de secours Piper", flush=True)
            raw, source = Path(tmp, "a.wav"), Path(tmp, "t.txt")
            source.write_text(text, encoding="utf-8")
            subprocess.run([sys.executable, "-m", "piper", "-m", BACKUP_VOICE, "-i", str(source),
                            "-f", str(raw), "--sentence-silence", "0.35"], check=True)
        encode(raw, mp3)
        return ok


def samples() -> None:
    """Courts extraits pour comparer les voix."""
    text = ("Au sommaire : Google et Gemini, une faille Cisco, des mises à jour pour Apache Tomcat, "
            "GitLab et Chrome. GitHub Copilot accepte les applications MCP, et Replit rachète Cline, "
            "un agent de code open source. Côté Java, on parle aussi de Spring Boot.")
    for name, voice in SAMPLE_VOICES.items():
        target = SITE / f"essai-{name}.mp3"
        if not target.exists():
            with tempfile.TemporaryDirectory() as tmp:
                raw = Path(tmp, "a.mp3")
                if edge(text, voice, raw):
                    encode(raw, target)


def duration(mp3: Path) -> int:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(mp3)], check=True, capture_output=True, text=True)
    return round(float(out.stdout))


def main() -> None:
    SITE.mkdir(exist_ok=True)
    episodes = sorted(p for p in Path("episodes").glob("*.md")
                      if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem))[-KEEP:]
    files = {}
    for source in episodes:
        text = spoken_text(source.read_text(encoding="utf-8"))
        digest = hashlib.sha256((VOICE + text).encode()).hexdigest()
        # Le nom change avec le texte ou la voix : l'application retélécharge l'épisode.
        mp3 = SITE / f"{source.stem}-{digest[:8]}.mp3"
        if not mp3.exists():
            if not synthesize(text, mp3):
                mp3 = mp3.rename(mp3.with_name(f"{mp3.stem}-secours.mp3"))
        files[source.stem] = mp3

    samples()
    for old in [*SITE.glob("*.mp3"), *SITE.glob("*.sha")]:
        if old not in files.values() and not old.name.startswith("essai-"):
            old.unlink()

    items = []
    for source in reversed(episodes):
        day, mp3 = source.stem, files[source.stem]
        date = datetime.fromisoformat(day).replace(hour=5, tzinfo=timezone.utc)
        notes = html.escape(source.read_text(encoding="utf-8"))
        items.append(f"""<item>
<title>Veille du {date:%d/%m/%Y}</title>
<guid isPermaLink="false">techpod-{mp3.stem}</guid>
<pubDate>{format_datetime(date)}</pubDate>
<description>{notes}</description>
<enclosure url="{BASE_URL}/{mp3.name}" length="{mp3.stat().st_size}" type="audio/mpeg"/>
<itunes:duration>{duration(mp3)}</itunes:duration>
</item>""")

    (SITE / "feed.xml").write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
<channel>
<title>Techpod</title>
<link>{BASE_URL}/</link>
<language>fr</language>
<description>Veille quotidienne : tech, développement, cybersécurité et IA.</description>
<itunes:author>Techpod</itunes:author>
<itunes:block>Yes</itunes:block>
{chr(10).join(items)}
</channel>
</rss>
""", encoding="utf-8")


if __name__ == "__main__":
    main()
