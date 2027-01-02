#!/usr/bin/env python3
"""Génère les voix de l'épisode du jour avec Voxtral (Mistral) sur un Mac Apple Silicon.

À lancer depuis la racine du dépôt Techpod :
    uv run --python 3.12 --with "mlx-audio>=0.6.8" --with "mistral-common[audio]" --with soundfile --with numpy \
        tools/voix_mac.py [AAAA-MM-JJ] [--push]

Écrit voix/AAAA-MM-JJ/NNN.ogg (un fichier par segment) et manifest.json, puis avec --push
les commit et pousse (seulement le dossier voix/). GitHub mixe ensuite avec la musique.
Moteur : votre voix clonée avec Qwen3-TTS (1.7B par défaut) (Apache 2.0) si l'échantillon existe
(~/.techpod/voix.wav + voix.txt, ou voix.wav + voix.txt à la racine ; jamais envoyés à GitHub),
sinon Voxtral (CC BY-NC 4.0, usage non commercial) avec la voix fr_female.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build  # noqa: E402  (même découpage en segments que le serveur)

MODEL = os.environ.get("VOXTRAL_MODEL", "mlx-community/Voxtral-4B-TTS-2603-mlx-4bit")
VOIX = {build.ANCHOR: os.environ.get("VOIX_PRESENTATEUR", "fr_female"),
        build.VOICE: os.environ.get("VOIX_CHRONIQUEUR", "fr_female")}
GARDER = 3  # jours de voix conservés dans le dépôt
QWEN_MODEL = os.environ.get("QWEN_MODEL", "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16")
QWEN_TAG = "qwen3-" + ("1.7B" if "1.7B" in QWEN_MODEL else "0.6B") + "-clone"


def echantillon() -> tuple[Path, str] | None:
    """Enregistrement de référence (votre voix) et son texte, s'ils existent."""
    for dossier in (Path.home() / ".techpod", Path(".")):
        wav, txt = dossier / "voix.wav", dossier / "voix.txt"
        if wav.exists() and txt.exists():
            return wav, txt.read_text(encoding="utf-8").strip()
    return None


def en_lettres(texte: str) -> str:
    """Écrit les nombres en toutes lettres (le modèle lit mal les chiffres). Sans num2words : texte inchangé."""
    try:
        from num2words import num2words
    except ImportError:
        return texte
    def fr(n, **kw):
        return num2words(n, lang="fr", **kw)
    texte = re.sub(r"(?<=\d)[\u00a0\u202f ](?=\d{3}\b)", "", texte)  # 40 000 -> 40000
    def decimal(m):
        decimales = " ".join("zéro" if c == "0" else fr(int(c)) for c in m[2])
        return f"{fr(int(m[1]))} virgule {decimales}"
    texte = re.sub(r"\b(\d+),(\d+)\b", decimal, texte)  # avant les unités : 19,99 €
    texte = re.sub(r"(\w+)\s?%", lambda m: m[1] + " pour cent", texte)
    texte = re.sub(r"(\w+)\s?€", lambda m: m[1] + " euros", texte)
    texte = re.sub(r"(\w+)\s?\$", lambda m: m[1] + " dollars", texte)
    texte = re.sub(r"\b1er\b", "premier", texte)
    texte = re.sub(r"\b(\d+)(?:e|ème|eme)\b", lambda m: fr(int(m[1]), to="ordinal"), texte)
    texte = re.sub(r"\b\d+\b", lambda m: fr(int(m[0])), texte)
    return texte


def decouper(texte: str, taille: int = 280) -> list[str]:
    """Phrases regroupées en morceaux d'au plus ~taille caractères (Qwen dérive sur les textes longs)."""
    phrases = re.split(r"(?<=[.!?…])\s+", texte.strip())
    morceaux, courant = [], ""
    for ph in phrases:
        if courant and len(courant) + len(ph) + 1 > taille:
            morceaux.append(courant)
            courant = ph
        else:
            courant = f"{courant} {ph}".strip()
    if courant:
        morceaux.append(courant)
    return morceaux


def synth(model, ref, voice: str, text: str) -> tuple[np.ndarray, int]:
    """Une phrase ou un segment : voix clonée (Qwen3) si un échantillon existe, sinon Voxtral."""
    parts, rate = [], 24000
    if ref:
        pause = np.zeros(int(0.12 * rate), dtype=np.float32)
        for morceau in decouper(en_lettres(text)):
            for result in model.generate(text=morceau, ref_audio=str(ref[0]), ref_text=ref[1], lang_code="french"):
                parts.append(np.array(result.audio).reshape(-1))
                rate = getattr(result, "sample_rate", rate)
            parts.append(pause)
    else:
        for result in model.generate(text=en_lettres(text), voice=VOIX[voice]):
            parts.append(np.array(result.audio).reshape(-1))
            rate = getattr(result, "sample_rate", rate)
    return np.concatenate(parts), rate


def faire_videos(model, ref, source: Path, day: str) -> None:
    """Voix des vidéos verticales : titre (présentateur) et phrases (chroniqueur) de chaque sujet."""
    todo = []
    for topic in build.topics(source.read_text(encoding="utf-8")):
        todo.append((build.ANCHOR, topic["title"]))
        todo += [(build.VOICE, s) for s in topic["sentences"]]
    recap = source.with_name(f"{day}.recap.json")  # script du récap vidéo, absent du podcast
    if recap.exists():
        try:
            r = json.loads(recap.read_text(encoding="utf-8"))
            textes = [r["accroche"]["texte"], r["sommaire"]["texte"]]
            textes += [p["texte"] for actu in r["actus"] for p in actu["phrases"]]
            textes += [r["question"]["texte"], r["abonnement"]]
            todo += [(build.VOICE, t) for t in textes]
        except Exception as erreur:  # un récap mal formé ne doit pas bloquer les autres voix
            print(f"Récap vidéo ignoré : {erreur}")
    manquants = [(v, t) for v, t in todo if not build.video_voice(day, t).exists()]
    if not manquants:
        print("Voix des vidéos déjà prêtes.")
        return
    if model is None:
        from mlx_audio.tts.utils import load_model
        model = load_model(QWEN_MODEL if ref else MODEL)
    (Path("voix") / day / "v").mkdir(parents=True, exist_ok=True)
    start = time.time()
    for n, (voice, text) in enumerate(manquants, 1):
        audio, rate = synth(model, ref, voice, text)
        sf.write(build.video_voice(day, text), audio, rate, format="OGG", subtype="VORBIS")
        print(f"[vidéos {n}/{len(manquants)}] {time.time() - start:.0f} s", flush=True)


def git(*args: str) -> None:
    subprocess.run(["git", *args], check=True)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    push = "--push" in sys.argv
    day = args[0] if args else date.today().isoformat()
    source = Path("episodes") / f"{day}.md"
    if push:
        git("pull", "--rebase", "-q")
    if not source.exists():
        sys.exit(f"Pas d'épisode pour {day} ({source}).")
    segments = build.script(source.read_text(encoding="utf-8"), True)
    manifest_hash = build.segments_hash(segments)
    folder = Path("voix") / day
    manifest = folder / "manifest.json"
    ref = echantillon() if os.environ.get("VOIX_MOTEUR", "qwen") == "qwen" else None
    voix_utilisees = [QWEN_TAG] if ref else sorted(set(VOIX.values()))
    ancien = json.loads(manifest.read_text()) if manifest.exists() else {}
    deja = ancien.get("hash") == manifest_hash and ancien.get("voix") == voix_utilisees
    if deja:
        print("Voix déjà générées pour ce texte, on passe à l'envoi.")
    else:
        from mlx_audio.tts.utils import load_model
        if ref:
            print(f"Voix clonée ({ref[0]}) avec {QWEN_MODEL}")
        else:
            print("Pas d'échantillon de voix : repli sur Voxtral.")
        model = load_model(QWEN_MODEL if ref else MODEL)
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        start = time.time()
        for i, (voice, text) in enumerate(segments):
            audio, rate = synth(model, ref, voice, text)
            sf.write(folder / f"{i:03}.ogg", audio, rate, format="OGG", subtype="VORBIS")
            print(f"[{i + 1}/{len(segments)}] {time.time() - start:.0f} s", flush=True)
    if not deja:
        manifest.write_text(json.dumps({"hash": manifest_hash, "segments": len(segments), "model": QWEN_MODEL if ref else MODEL, "voix": voix_utilisees}))
    if os.environ.get("VOIX_VIDEOS", "1") != "0":
        faire_videos(model if not deja else None, ref, source, day)
    if not push:
        print("Terminé (sans --push : rien n'est envoyé).")
        return
    for old in sorted(p for p in Path("voix").iterdir() if p.is_dir())[:-GARDER]:
        shutil.rmtree(old)
    git("add", "-A", "voix")
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
        git("commit", "-q", "-m", f"Voix du {day}")
    # pousse aussi un commit resté local ; si GitHub a avancé entre-temps, on se resynchronise et on réessaie
    for essai in range(4):
        git("pull", "--rebase", "-q")
        if subprocess.run(["git", "push", "-q"]).returncode == 0:
            break
        time.sleep(5)
    else:
        sys.exit("Envoi impossible après 4 essais.")
    print("Voix envoyées à GitHub.")


if __name__ == "__main__":
    main()
