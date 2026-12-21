"""Transforme episodes/AAAA-MM-JJ.md en MP3 (edge-tts, Piper en secours) et régénère le flux podcast dans site/."""
import hashlib, html, re, subprocess, sys, tempfile, time
from datetime import date, datetime, timezone
from email.utils import format_datetime
from pathlib import Path

BASE_URL = "https://benardm.github.io/Techpod"
VOICE = "fr-FR-VivienneMultilingualNeural"  # voix en ligne de Microsoft Edge (edge-tts)
BACKUP_VOICE = "fr_FR-siwis-medium"  # Piper, hors ligne, licence CC BY 4.0
ANCHOR = "fr-FR-RemyMultilingualNeural"  # titres et relances ; VOICE développe
KEEP = 14
SPEED = 1.2  # vitesse de lecture
MUSIC = Path("assets/fond.mp3")  # boucle lo-fi originale
MUSIC_VOLUME = 0.13  # environ 18 dB sous la voix
MUSIC_DIR = Path("assets/music")  # boucles lo-fi synthétisées (tools/make_music.py)
NEW_MUSIC_FROM = "2026-12-22"  # les épisodes précédents gardent assets/fond.mp3


def music_files(day: str) -> list[Path]:
    """Playlist du jour : toutes les boucles, dans un ordre qui change chaque jour."""
    tracks = sorted(MUSIC_DIR.glob("*.mp3"))
    if day < NEW_MUSIC_FROM or not tracks:
        return [MUSIC]
    start = date.fromisoformat(day).toordinal() % len(tracks)
    return tracks[start:] + tracks[:start]
INTRO = 2.5  # secondes de musique seule au début et à la fin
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
        result = subprocess.run(["edge-tts", "--voice", voice, f"--rate={round((SPEED - 1) * 100):+d}%", "-f", str(source),
                                 "--write-media", str(out)])
        if result.returncode == 0 and out.stat().st_size > 0:
            return True
        time.sleep(10 * (attempt + 1))
    return False


def script(markdown: str) -> list[tuple[str, str]]:
    """Découpe façon journal radio : ANCHOR dit les titres, VOICE développe."""
    body = re.split(r"(?im)^\W*liens\W*$", markdown)[0]
    parts: list[tuple[str, str]] = []
    in_summary = False
    for block in re.split(r"\n\s*\n", body):
        text = spoken_text(block)
        if not text:
            continue
        if block.lstrip().startswith("#"):
            in_summary = "sommaire" in text.lower()
            parts.append((ANCHOR, text))
        elif in_summary or block.lstrip().startswith("-") or text.startswith("C'est tout"):
            parts.append((ANCHOR, text))
        else:
            title, *rest = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý])", text, maxsplit=1)
            parts.append((ANCHOR, title))
            if rest:
                parts.append((VOICE, rest[0]))
    merged: list[tuple[str, str]] = []
    for voice, text in parts:
        if merged and merged[-1][0] == voice:
            merged[-1] = (voice, merged[-1][1] + "\n" + text)
        else:
            merged.append((voice, text))
    return merged


def encode(sources: list[Path], mp3: Path, music: list[Path]) -> None:
    """Assemble les segments, normalise la voix puis ajoute la musique de fond."""
    with tempfile.TemporaryDirectory() as tmp:
        voice = Path(tmp, "voix.wav")
        inputs = [arg for source in sources for arg in ("-i", str(source))]
        pads = "".join(f"[{i}:a]apad=pad_dur=0.25[a{i}];" for i in range(len(sources)))
        chain = "".join(f"[a{i}]" for i in range(len(sources)))
        graph = f"{pads}{chain}concat=n={len(sources)}:v=0:a=1,loudnorm=I=-16:TP=-1.5[out]"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                        "-map", "[out]", "-ar", "44100", str(voice)], check=True)
        total = duration(voice) + 2 * INTRO
        bed = music[0]
        if len(music) > 1:  # enchaîne les boucles : le fond change au fil de l'épisode
            bed = Path(tmp, "fond.mp3")
            listing = Path(tmp, "fond.txt")
            listing.write_text("".join(f"file '{m.resolve()}'\n" for m in music), encoding="utf-8")
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                            "-c:a", "libmp3lame", "-b:a", "96k", str(bed)], check=True)
        mix = (f"[0:a]adelay={int(INTRO * 1000)}:all=1,apad=pad_dur={INTRO}[v];"
               f"[1:a]volume={MUSIC_VOLUME},afade=t=in:d=1,afade=t=out:st={total - 2.5}:d=2.5[m];"
               "[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[out]")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(voice),
                        "-stream_loop", "-1", "-i", str(bed), "-filter_complex", mix,
                        "-map", "[out]", "-ar", "44100", "-b:a", "96k", str(mp3)], check=True)


def synthesize(segments: list[tuple[str, str]], mp3: Path, music: list[Path]) -> bool:
    """Crée le MP3. Renvoie False si la voix de secours a été utilisée."""
    with tempfile.TemporaryDirectory() as tmp:
        sources = []
        for i, (voice, text) in enumerate(segments):
            raw = Path(tmp, f"{i:03}.mp3")
            if not edge(text, voice, raw):
                break
            sources.append(raw)
        ok = len(sources) == len(segments)
        if not ok:
            print("::warning::edge-tts indisponible, voix de secours Piper", flush=True)
            wav, source = Path(tmp, "a.wav"), Path(tmp, "t.txt")
            source.write_text("\n".join(t for _, t in segments), encoding="utf-8")
            subprocess.run([sys.executable, "-m", "piper", "-m", BACKUP_VOICE, "-i", str(source),
                            "-f", str(wav), "--sentence-silence", "0.3", "--length-scale", str(round(1 / SPEED, 2))], check=True)
            sources = [wav]
        encode(sources, mp3, music)
        return ok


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
        segments = script(source.read_text(encoding="utf-8"))
        music = music_files(source.stem)
        digest = hashlib.sha256(repr((segments, SPEED, MUSIC_VOLUME, INTRO)).encode() + b"".join(m.read_bytes() for m in music)).hexdigest()
        # Le nom change avec le texte ou la voix : l'application retélécharge l'épisode.
        mp3 = SITE / f"{source.stem}-{digest[:8]}.mp3"
        if not mp3.exists():
            if not synthesize(segments, mp3, music):
                mp3 = mp3.rename(mp3.with_name(f"{mp3.stem}-secours.mp3"))
        files[source.stem] = mp3

    for old in [*SITE.glob("*.mp3"), *SITE.glob("*.sha")]:
        if old not in files.values():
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
