#!/usr/bin/env python3
"""Génère les voix de l'épisode du jour avec Voxtral (Mistral) sur un Mac Apple Silicon.

À lancer depuis la racine du dépôt Techpod :
    uv run --python 3.12 --with "mlx-audio>=0.6.8" --with "mistral-common[audio]" --with soundfile --with numpy \
        tools/voix_mac.py [AAAA-MM-JJ] [--push]

Écrit voix/AAAA-MM-JJ/NNN.ogg (un fichier par segment) et manifest.json, puis avec --push
les commit et pousse (seulement le dossier voix/). GitHub mixe ensuite avec la musique.
Licence du modèle : CC BY-NC 4.0 (usage non commercial).
"""
import json
import os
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
    voix_utilisees = sorted(set(VOIX.values()))
    ancien = json.loads(manifest.read_text()) if manifest.exists() else {}
    deja = ancien.get("hash") == manifest_hash and ancien.get("voix") == voix_utilisees
    if deja:
        print("Voix déjà générées pour ce texte, on passe à l'envoi.")
    else:
        from mlx_audio.tts.utils import load_model
        model = load_model(MODEL)
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
        start = time.time()
        for i, (voice, text) in enumerate(segments):
            parts, rate = [], 24000
            for result in model.generate(text=text, voice=VOIX[voice]):
                parts.append(np.array(result.audio).reshape(-1))
                rate = getattr(result, "sample_rate", rate)
            sf.write(folder / f"{i:03}.ogg", np.concatenate(parts), rate, format="OGG", subtype="VORBIS")
            print(f"[{i + 1}/{len(segments)}] {time.time() - start:.0f} s", flush=True)
    if not deja:
        manifest.write_text(json.dumps({"hash": manifest_hash, "segments": len(segments), "model": MODEL, "voix": voix_utilisees}))
    if not push:
        print("Terminé (sans --push : rien n'est envoyé).")
        return
    for old in sorted(p for p in Path("voix").iterdir() if p.is_dir())[:-GARDER]:
        shutil.rmtree(old)
    git("add", "-A", "voix")
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode != 0:
        git("commit", "-q", "-m", f"Voix Voxtral du {day}")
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
