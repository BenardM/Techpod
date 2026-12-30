"""Transforme episodes/AAAA-MM-JJ.md en MP3 (edge-tts, Piper en secours) et régénère le flux podcast dans site/."""
import base64, hashlib, html, json, os, re, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import date, datetime, timezone
from email.utils import format_datetime
from pathlib import Path

BASE_URL = "https://benardm.github.io/Techpod"
VOICE = "fr-FR-VivienneMultilingualNeural"  # voix en ligne de Microsoft Edge (edge-tts)
BACKUP_VOICE = "fr_FR-siwis-medium"  # Piper, hors ligne, licence CC BY 4.0
ANCHOR = "fr-FR-RemyMultilingualNeural"  # titres et relances ; VOICE développe
KEEP = 14
SPEED = 1.0  # vitesse de lecture (1.0 = normale)
MUSIC = Path("assets/fond.mp3")  # boucle lo-fi originale
MUSIC_VOLUME = 0.13  # environ 18 dB sous la voix
MUSIC_DIR = Path("assets/music")  # boucles lo-fi synthétisées (tools/make_music.py)
NEW_MUSIC_FROM = "2026-12-21"  # les épisodes précédents gardent assets/fond.mp3


def music_files(day: str) -> list[Path]:
    """Playlist du jour : toutes les boucles, dans un ordre qui change chaque jour."""
    tracks = sorted(MUSIC_DIR.glob("*.mp3"))
    if day < NEW_MUSIC_FROM or not tracks:
        return [MUSIC]
    start = date.fromisoformat(day).toordinal() % len(tracks)
    return tracks[start:] + tracks[:start]
INTRO = 2.5  # secondes de musique seule au début et à la fin
SFX_DIR = Path("assets/sfx")  # jingle d'ouverture et transition (tools/make_sfx.py)
MODERN_MUSIC_VOLUME = 0.3  # plus fort dans les silences, la voix le fait baisser (ducking)
GEMINI_MODEL = "gemini-3.8-flash-tts"
GEMINI_VOICES = {ANCHOR: "Charon", VOICE: "Kore"}  # présentateur, chroniqueuse
GEMINI_STYLE = {ANCHOR: "natural French radio news presenter, clear and lively, never robotic",
                VOICE: "warm, curious French tech journalist telling the story, natural rhythm"}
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


def script(markdown: str, modern: bool = False) -> list[tuple[str, str]]:
    """Découpe façon journal radio : ANCHOR dit les titres, VOICE développe."""
    body = re.split(r"(?im)^\W*liens\W*$", markdown)[0]
    parts: list[tuple[str, str]] = []
    breaks: set[int] = set()  # indices où un nouveau segment commence (épisodes récents : un chapitre par rubrique)
    in_summary = False
    for block in re.split(r"\n\s*\n", body):
        text = spoken_text(block)
        if not text:
            continue
        if block.lstrip().startswith("#"):
            was_summary = in_summary
            in_summary = "sommaire" in text.lower()
            if was_summary and not in_summary:
                breaks.add(len(parts))
            parts.append((ANCHOR, text))
        elif in_summary or block.lstrip().startswith("-") or text.startswith("C'est tout"):
            parts.append((ANCHOR, text))
        else:
            title, *rest = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ý])", text, maxsplit=1)
            parts.append((ANCHOR, title))
            if rest:
                parts.append((VOICE, rest[0]))
    merged: list[tuple[str, str]] = []
    for index, (voice, text) in enumerate(parts):
        if merged and merged[-1][0] == voice and not (modern and index in breaks):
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
        segments = script(source.read_text(encoding="utf-8"), source.stem >= NEW_MUSIC_FROM)
        music = music_files(source.stem)
        modern = source.stem >= NEW_MUSIC_FROM
        extra = b""
        if modern:
            extra = b"".join(p.read_bytes() for p in sorted(SFX_DIR.glob("*.mp3"))) + voice_engine(source.stem, segments).encode() + b"sans-transition"
        digest = hashlib.sha256(repr((segments, SPEED, MUSIC_VOLUME, INTRO)).encode() + b"".join(m.read_bytes() for m in music) + extra).hexdigest()
        # Le nom change avec le texte ou la voix : l'application retélécharge l'épisode.
        mp3 = SITE / f"{source.stem}-{digest[:8]}.mp3"
        if not mp3.exists():
            if not (synthesize_modern if modern else synthesize)(segments, mp3, music):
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




# --- Épisodes à partir de NEW_MUSIC_FROM : Gemini TTS (si clé), jingle, transitions, ducking, chapitres ---

def gemini_key() -> str:
    """Gemini TTS est désactivé par défaut (quota gratuit trop faible) : GEMINI_TTS=1 pour le réactiver."""
    if os.environ.get("GEMINI_TTS") != "1":
        return ""
    return os.environ.get("GEMINI_API_KEY", "").strip()


def gemini(text: str, voice: str, out: Path) -> bool:
    """Synthèse avec Gemini TTS (REST), mise à la vitesse SPEED. Renvoie False en cas d'échec."""
    name = GEMINI_VOICES.get(voice, "Kore")
    body = {"contents": [{"role": "user", "parts": [{"text": text, "speech_metadata": {"style": GEMINI_STYLE.get(voice, "")}}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "responseFormat": {"audio": {"mimeType": "AUDIO_L16", "sampleRate": 24000}},
                                 "speechConfig": {"voiceConfig": {"voice": name}}}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    for attempt in range(5):
        try:
            request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                             headers={"x-goog-api-key": gemini_key(), "Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=240) as response:
                data = json.load(response)
            raw = out.with_suffix(".pcm")
            raw.write_bytes(base64.b64decode(data["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]))
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(raw),
                            "-af", f"atempo={SPEED}", str(out.with_suffix(".wav"))], check=True)
            return True
        except urllib.error.HTTPError as error:
            print(f"::warning::Gemini TTS HTTP {error.code} : {error.read()[:200]!r}", flush=True)
            if error.code not in (429, 500, 503):
                return False
            time.sleep(20 * (attempt + 1))
        except Exception as error:  # réponse inattendue, réseau
            print(f"::warning::Gemini TTS : {type(error).__name__} {str(error)[:120]}", flush=True)
            time.sleep(10)
    return False


VOIX_DIR = Path("voix")  # voix pré-générées sur le Mac (tools/voix_mac.py), un dossier par jour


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


def video_voice(day: str, text: str) -> Path:
    """Fichier de voix (généré sur le Mac) pour une phrase d'une vidéo."""
    return VOIX_DIR / day / "v" / (hashlib.sha1(text.encode()).hexdigest()[:12] + ".ogg")


def segments_hash(segments: list[tuple[str, str]]) -> str:
    return hashlib.sha256(repr(segments).encode()).hexdigest()[:16]


def mac_voices_ready(day: str, segments: list[tuple[str, str]]) -> list[Path] | None:
    """Fichiers voix du Mac pour ce jour, seulement s'ils correspondent exactement au texte actuel."""
    folder = VOIX_DIR / day
    manifest = folder / "manifest.json"
    if not manifest.exists():
        return None
    try:
        if json.loads(manifest.read_text()).get("hash") != segments_hash(segments):
            print(f"::warning::voix du Mac pour {day} : texte modifié depuis, ignorées", flush=True)
            return None
    except ValueError:
        return None
    files = [folder / f"{i:03}.ogg" for i in range(len(segments))]
    return files if all(f.exists() for f in files) else None


def voice_engine(day: str, segments: list[tuple[str, str]]) -> str:
    if mac_voices_ready(day, segments):
        try:
            voix = json.loads((VOIX_DIR / day / "manifest.json").read_text()).get("voix", [])
        except Exception:
            voix = []
        return "voxtral-" + "+".join(sorted(voix))
    return "gemini" if gemini_key() else "edge"


def fduration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         check=True, capture_output=True, text=True)
    return float(out.stdout)


def chapter_title(voice: str, text: str, following: str | None, index: int) -> str | None:
    """Titre de chapitre : sommaire, chaque sujet (titre dit par le présentateur) et la conclusion."""
    if voice == ANCHOR and following == VOICE and index > 0:
        title = text.splitlines()[-1]
    elif index == 0:
        title = "Au sommaire"
    elif following is None:
        title = "Pour finir"
    else:
        return None
    title = title.rstrip(".")
    return title if len(title) <= 70 else title[:67].rsplit(" ", 1)[0] + "…"


def synthesize_modern(segments: list[tuple[str, str]], mp3: Path, music: list[Path]) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        engines = ([("gemini", gemini)] if gemini_key() else []) + [("edge", edge)]
        files: list[Path] = []
        mac = mac_voices_ready(mp3.stem[:10], segments)
        if mac:
            for i, source_file in enumerate(mac):
                target = folder / f"voxtral-{i:03}.wav"
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(source_file), "-ar", "24000", "-ac", "1",
                                "-af", f"atempo={SPEED}", str(target)], check=True)
                files.append(target)
            print("Voix : Mac (" + voice_engine(mp3.stem[:10], segments) + ")", flush=True)
            engines = []
        for name, engine in engines:
            files = []
            for i, (voice, text) in enumerate(segments):
                base = folder / f"{name}-{i:03}"
                target = base.with_suffix(".wav") if name == "gemini" else base.with_suffix(".mp3")
                if not engine(text, voice, base.with_suffix(".mp3") if name == "edge" else target):
                    break
                files.append(target)
            if len(files) == len(segments):
                print(f"Voix : {name}", flush=True)
                break
            print(f"::warning::{name} indisponible, essai suivant", flush=True)
        else:
            if not mac:
                return synthesize(segments, mp3, music)
        clips = []
        for i, ((voice, text), path) in enumerate(zip(segments, files)):
            following = segments[i + 1][0] if i + 1 < len(segments) else None
            title = chapter_title(voice, text, following, i)
            clips.append((path, title))
        encode_modern(clips, mp3, music)
        return True


def encode_modern(clips: list[tuple[Path, str | None]], mp3: Path, music: list[Path]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        voice = folder / "voix.wav"
        inputs = [arg for path, _ in clips for arg in ("-i", str(path))]
        fmt = "aformat=sample_rates=24000:channel_layouts=mono"
        pads = "".join(f"[{i}:a]{fmt},apad=pad_dur=0.25[a{i}];" for i in range(len(clips)))
        chain = "".join(f"[a{i}]" for i in range(len(clips)))
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex",
                        f"{pads}{chain}concat=n={len(clips)}:v=0:a=1,loudnorm=I=-16:TP=-1.5[out]",
                        "-map", "[out]", "-ar", "44100", str(voice)], check=True)
        total = fduration(voice) + 2 * INTRO
        marks, now = [], INTRO
        for path, title in clips:
            if title:
                marks.append((now, title))
            now += fduration(path) + 0.25
        lines = [";FFMETADATA1"]
        for k, (start, title) in enumerate(marks):
            end = marks[k + 1][0] if k + 1 < len(marks) else total
            safe = re.sub(r"([=;#\\])", r"\\\1", title)
            lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}", f"END={int(end * 1000)}", f"title={safe}"]
        meta = folder / "chapitres.txt"
        meta.write_text("\n".join(lines) + "\n", encoding="utf-8")
        bed = music[0]
        if len(music) > 1:
            bed = folder / "fond.mp3"
            listing = folder / "fond.txt"
            listing.write_text("".join(f"file '{m.resolve()}'\n" for m in music), encoding="utf-8")
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                            "-c:a", "libmp3lame", "-b:a", "96k", str(bed)], check=True)
        mix = (f"[0:a]adelay={int(INTRO * 1000)}:all=1,apad=pad_dur={INTRO},asplit=2[v][sc];"
               f"[1:a]volume={MODERN_MUSIC_VOLUME},afade=t=in:d=1,afade=t=out:st={total - 2.5}:d=2.5[m0];"
               "[m0][sc]sidechaincompress=threshold=0.03:ratio=2.5:attack=15:release=500[m];"
               "[2:a]volume=0.9[j];"
               "[v][m][j]amix=inputs=3:duration=first:normalize=0,alimiter=limit=0.95[out]")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(voice), "-stream_loop", "-1", "-i", str(bed),
                        "-i", str(SFX_DIR / "jingle.mp3"), "-f", "ffmetadata", "-i", str(meta), "-filter_complex", mix,
                        "-map", "[out]", "-map_chapters", "3", "-ar", "44100", "-ac", "2", "-b:a", "96k", str(mp3)], check=True)


if __name__ == "__main__":
    main()
