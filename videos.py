"""ElectroPod : jusqu'à 3 vidéos verticales par jour, plus une page de validation (site/videos/)."""
import array, hashlib, html, json, math, re, shutil, subprocess, tempfile, wave
from pathlib import Path

from build import SITE, SPEED, VOICE, edge, music_files, topics, video_voice
from electropod import scenes

OUT = SITE / "videos"
MAX_VIDEOS = 3
FPS = 30
QUESTION, OUTRO = 2.4, 4.6  # secondes après la voix
GABARIT = Path("electropod/gabarit.html")
MUSIC_VOLUME = 0.3  # comme le podcast : la voix fait baisser la musique
SEGMENT, FONDU = 16, 2  # un autre morceau toutes les 14 s environ
GSAP = Path("node_modules/gsap/dist/gsap.min.js")
# fond, encre, accent, discret
PALETTES = {1: ("#f3f1ec", "#111111", "#e0301e", "#807b73"), 2: ("#101114", "#f3f1ec", "#ff5a43", "#8b8a90"),
            4: ("#f4efe2", "#14161f", "#1d4ed8", "#807c73"), 5: ("#10372b", "#f2ead8", "#ff9a66", "#8fa89e")}
# rubrique : (couleur principale, couleur des sources et de la question, nom affiché)
RUBRIQUES = {"Tech": (4, 2, "Tech"), "Logiciels": (2, 4, "Logiciels"), "Cybers": (1, 2, "Cybersécurité"),
             "IA": (5, 2, "IA"), "Dével": (2, 1, "Développement")}
N_BARS = 23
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


def rubrique(section: str) -> tuple[int, int, str]:
    return next((v for k, v in RUBRIQUES.items() if section.startswith(k)), (1, 2, section))


def logos(text: str) -> str:
    """Logos des marques citées dans la phrase de titre."""
    found = []
    for pattern, slug in BRANDS.items():
        match = re.search(pattern, text)
        path = Path(f"assets/logos/{slug}.svg")
        if match and path.exists():
            found.append((match.start(), slug, path.read_text()))
    if not found:
        return ""
    return '<div class="logos fade">' + "".join(svg for _, _, svg in sorted(found)[:3]) + "</div>"


def entry_for(text: str, board: list[dict]) -> dict:
    return next((b for b in board if b.get("debut") and text.startswith(b["debut"])), {})


def choose(found: list[dict], board: list[dict]) -> list[dict]:
    """Les sujets classés par le storyboard (champ « video »), sinon un par rubrique prioritaire."""
    ranked = []
    for topic in found:
        rank = entry_for(topic["title"], board).get("video")
        if isinstance(rank, int):
            ranked.append((rank, len(ranked), topic))
    if ranked:
        return [t for _, _, t in sorted(ranked, key=lambda r: r[:2])][:MAX_VIDEOS]
    picked = []
    for prefix in ("Cybers", "IA", "Tech"):
        picked += [t for t in found if t["section"].startswith(prefix)][:1]
    return picked[:MAX_VIDEOS]


def run(*args) -> None:
    subprocess.run([str(a) for a in args], check=True)


def bar_levels(pcm: bytes) -> list[list[float]]:
    samples, step = array.array("h", pcm), 44100 // 15
    lv = [math.sqrt(sum(x * x for x in samples[i:i + step]) / max(1, len(samples[i:i + step])))
          for i in range(0, len(samples), step)]
    peak = sorted(lv)[int(len(lv) * .95)] or 1
    shape = [.2, .4, .3, .6, .85, .55, 1, .72, .45, .8, .5, .35]
    return [[round(max(.06, min(1, v / peak) * (shape[(i * 5 + k * 3) % 12] * .55 + .45 * (1 - abs(i - 11) / 11.5))), 3)
             for i in range(N_BARS)] for k, v in enumerate(lv)]


def captions(parts: list[str], times: list[tuple[float, float]]) -> list[list[tuple]]:
    groups = []
    for text, (a0, a1) in zip(parts, times):
        words = text.split()
        total, x, duration, group = sum(len(w) + 1 for w in words), a0, a1 - a0 - .15, []
        for word in words:
            d = duration * (len(word) + 1) / total
            if word in (":", "?", "!", ";", "«", "»"):
                x += d
                continue
            group.append((word, x, x + d))
            x += d
            if len(group) == 4 or sum(len(g[0]) for g in group) >= 16 or word[-1] in ",.:":
                groups.append(group)
                group = []
        if group:
            groups.append(group)
    return groups


def voices(parts: list[str], day: str, tmp: Path) -> tuple[list, bytes] | None:
    times, pcm, t = [], b"", 0.0
    for i, text in enumerate(parts):
        raw, wav = video_voice(day, text), tmp / f"s{i}.wav"
        if raw.exists():  # voix générée sur le Mac
            af = f"atempo={SPEED},apad=pad_dur=0.15"
        else:
            raw, af = tmp / f"s{i}.mp3", "apad=pad_dur=0.15"
            if not edge(text, VOICE, raw):
                return None
        run("ffmpeg", "-v", "error", "-y", "-i", raw, "-af", af, "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le", wav)
        with wave.open(str(wav)) as w:
            data = w.readframes(w.getnframes())
        times.append((t, t + len(data) / 2 / 44100))
        t, pcm = times[-1][1], pcm + data
    return times, pcm


def mix(tmp: Path, pcm: bytes, tracks: list[Path], total: float) -> None:
    """Voix + musique qui enchaîne plusieurs morceaux, baissée sous la voix."""
    with wave.open(str(tmp / "v.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100); w.writeframes(pcm)
    count = math.ceil(total / (SEGMENT - FONDU)) + 1
    args = ["ffmpeg", "-v", "error", "-y", "-i", tmp / "v.wav"]
    for j in range(count):
        args += ["-ss", 24, "-t", SEGMENT, "-i", tracks[j % len(tracks)]]
    chain, last = "", "1:a"
    for j in range(2, count + 1):
        chain += f"[{last}][{j}:a]acrossfade=d={FONDU}[c{j}];"
        last = f"c{j}"
    chain += (f"[0:a]loudnorm=I=-14:TP=-1.5,aresample=44100,apad=pad_dur={QUESTION + OUTRO},asplit=2[v][sc];"
              f"[{last}]volume={MUSIC_VOLUME},afade=t=in:d=1,afade=t=out:st={total - 2:.3f}:d=2[m0];"
              "[m0][sc]sidechaincompress=threshold=0.03:ratio=2.5:attack=15:release=500[m];"
              "[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95")
    run(*args, "-filter_complex", chain, "-t", f"{total:.3f}", "-ar", "44100", tmp / "mix.wav")


def render(topic: dict, day: str, date: str, target: Path, board: list[dict], tracks: list[Path]) -> bool:
    main, alt, name = rubrique(topic["section"])
    parts = [topic["title"]] + topic["sentences"]
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        spoken = voices(parts, day, tmp)
        if not spoken:
            return False
        times, pcm = spoken
        voice_end = times[-1][1]
        total = voice_end + QUESTION + OUTRO
        shots = []  # (début, palette, délai du compteur, html)
        for i, (text, (start, _)) in enumerate(zip(parts, times)):
            entry = entry_for(text, board)
            body, delay = scenes.scene(entry, text)
            if i == 0:
                body += logos(text)
            shots.append((start, alt if entry.get("modele") == "source" else main, delay, body))
        question = entry_for(topic["title"], board).get("question") or "qu'en pensez-vous"
        shots.append((voice_end, alt, 0, scenes.line("Et vous ?") + scenes.accent(str(question).rstrip(" ?") + " ?")))
        mix(tmp, pcm, tracks, total)
        groups = captions(parts, times)
        body = "".join(f'<div class="shot" id="s{i}">{s[3]}</div>' for i, s in enumerate(shots))
        body += "".join(f'<div class="cap sans" id="c{i}">' + " ".join(
            f'<span id="w{i}_{j}">{html.escape(w[0])}</span>' for j, w in enumerate(g)) + "</div>" for i, g in enumerate(groups))
        bars = "".join(f'<i class="b{" k" if i % 3 == 0 else ""}"></i>' for i in range(N_BARS))
        data = dict(shots=[[s[0], s[1], s[2]] for s in shots], caps=[[[w[1], w[2]] for w in g] for g in groups],
                    levels=bar_levels(pcm), pal=PALETTES, total=total, voice=voice_end)
        colours = "".join(f"--{k}:{v};" for k, v in zip(("bg", "ink", "acc", "mut"), PALETTES[main]))
        page = GABARIT.read_text(encoding="utf-8")
        for key, value in (("__VARS__", colours), ("__RUBRIQUE__", html.escape(name)), ("__DATE__", date),
                           ("__D__", f"{total:.3f}"), ("__B__", bars), ("__J__", json.dumps(data)), ("__H__", body)):
            page = page.replace(key, value)
        (tmp / "index.html").write_text(page, encoding="utf-8")
        for file in Path("assets/fonts").glob("*.woff2"):
            shutil.copy(file, tmp / file.name)
        shutil.copy(GSAP, tmp / "gsap.min.js")
        run("npx", "--no-install", "hyperframes", "render", tmp, "-o", target.resolve(), "--fps", FPS,
            "--quality", "delivery", "--crf", 23, "--quiet")
    return True


def main() -> None:
    source = sorted(Path("episodes").glob("????-??-??.md"))[-1]
    day = source.stem
    markdown = source.read_text(encoding="utf-8")
    date = f"{day[8:]}.{day[5:7]}.{day[2:4]}"
    board_file = source.with_suffix(".json")
    try:
        board = json.loads(board_file.read_text(encoding="utf-8")) if board_file.exists() else []
        board = [b for b in board if isinstance(b, dict)]
    except (ValueError, TypeError):
        print("::warning::storyboard illisible, phrases affichées telles quelles", flush=True)
        board = []
    inputs = [Path(__file__), GABARIT, Path("electropod/scenes.py")] + sorted((Path("voix") / day / "v").glob("*.ogg"))
    digest = hashlib.sha256((markdown + json.dumps(board) + str(SPEED)).encode()
                            + b"".join(p.read_bytes() for p in inputs)).hexdigest()
    OUT.mkdir(parents=True, exist_ok=True)
    state = OUT / "state.json"
    if state.exists() and json.loads(state.read_text()) == digest:
        return
    for old in OUT.iterdir():
        old.unlink()
    cards, complete = [], True
    tracks = music_files(day)
    for n, topic in enumerate(choose(topics(markdown), board), 1):
        name = f"{day}-{n:02}-{digest[:6]}.mp4"
        try:
            first = (n - 1) * 3 % len(tracks)  # chaque vidéo commence par un autre morceau
            done = render(topic, day, date, OUT / name, board, tracks[first:] + tracks[:first])
        except subprocess.CalledProcessError as error:
            print(f"::warning::vidéo {n} : {error}", flush=True)
            done = False
        if not done:
            complete = False
            continue
        post = f"{topic['title']}\n\n#ElectroScope #ElectroPod #tech #actu"
        cards.append(f"""<article><h2>{n}. {html.escape(topic['title'])}</h2>
<video src="{name}" controls playsinline preload="metadata"></video>
<p><a href="{name}" download>Télécharger la vidéo</a></p>
<textarea readonly rows="5">{html.escape(post)}</textarea></article>""")
    (OUT / "index.html").write_text(f"""<!doctype html><html lang="fr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>ElectroPod</title><style>body{{font:16px system-ui;margin:16px;max-width:480px}}
video,textarea{{width:100%}}video{{aspect-ratio:9/16;background:#000}}article{{margin-bottom:40px}}</style>
<h1>ElectroPod du {date}</h1><p>Avant de publier : activer l'option « contenu généré par IA ».</p>{''.join(cards)}</html>""",
                              encoding="utf-8")
    if complete:
        state.write_text(json.dumps(digest))


if __name__ == "__main__":
    main()
