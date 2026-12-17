"""Transforme episodes/AAAA-MM-JJ.md en MP3 (voix Piper) et régénère le flux podcast dans site/."""
import hashlib, html, re, subprocess, sys, tempfile
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path

BASE_URL = "https://benardm.github.io/Techpod"
VOICE = "fr_FR-siwis-medium"  # voix française, licence CC BY 4.0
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


def synthesize(text: str, mp3: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        source, wav = Path(tmp, "t.txt"), Path(tmp, "a.wav")
        source.write_text(text, encoding="utf-8")
        subprocess.run([sys.executable, "-m", "piper", "-m", VOICE, "-i", str(source),
                        "-f", str(wav), "--sentence-silence", "0.35"], check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav),
                        "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "44100", "-b:a", "64k",
                        str(mp3)], check=True)


def duration(mp3: Path) -> int:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(mp3)], check=True, capture_output=True, text=True)
    return round(float(out.stdout))


def main() -> None:
    SITE.mkdir(exist_ok=True)
    episodes = sorted(p for p in Path("episodes").glob("*.md")
                      if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem))[-KEEP:]
    for source in episodes:
        text = spoken_text(source.read_text(encoding="utf-8"))
        digest = hashlib.sha256((VOICE + text).encode()).hexdigest()
        mp3, stamp = SITE / f"{source.stem}.mp3", SITE / f"{source.stem}.sha"
        if not mp3.exists() or not stamp.exists() or stamp.read_text() != digest:
            synthesize(text, mp3)
            stamp.write_text(digest)

    keep = {p.stem for p in episodes}
    for old in [*SITE.glob("*.mp3"), *SITE.glob("*.sha")]:
        if old.stem not in keep:
            old.unlink()

    items = []
    for source in reversed(episodes):
        day, mp3 = source.stem, SITE / f"{source.stem}.mp3"
        date = datetime.fromisoformat(day).replace(hour=5, tzinfo=timezone.utc)
        notes = html.escape(source.read_text(encoding="utf-8"))
        items.append(f"""<item>
<title>Veille du {date:%d/%m/%Y}</title>
<guid isPermaLink="false">techpod-{day}</guid>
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
