#!/usr/bin/env python3
"""Teste le clonage de VOTRE voix avec Qwen3-TTS (Base) sur un extrait de la veille.

Préparez un enregistrement propre de 15 à 30 s (calme, sans musique) : voix.wav
et son texte exact : voix.txt (ce que vous lisez, mot pour mot). Puis :

    uv run --python 3.12 --with "mlx-audio>=0.6.8" --with soundfile --with numpy \
        tools/test_clone_qwen.py voix.wav voix.txt

Sortie : voix_test/clone_qwen_1.7B.wav (et 0.6B pour comparer la vitesse).
Si votre enregistrement est en m4a/mp3 : ffmpeg -i voix.m4a -ar 24000 -ac 1 voix.wav
"""
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf
from mlx_audio.tts.utils import load_model

if len(sys.argv) < 3:
    sys.exit(__doc__)
ref_audio = sys.argv[1]
ref_text = Path(sys.argv[2]).read_text(encoding="utf-8").strip()
TEXTE = ("Une faille critique touche des millions de routeurs. "
         "Le constructeur a publié un correctif hier soir, et les spécialistes conseillent de l'installer dès ce matin. "
         "Selon l'éditeur, plus de quarante mille appareils seraient déjà visés par des attaques automatisées.")
sortie = Path("voix_test")
sortie.mkdir(exist_ok=True)

for nom, repo in [("1.7B", "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16"),
                  ("0.6B", "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-bf16")]:
    print(f"\n=== Qwen3 {nom}", flush=True)
    try:
        t0 = time.time()
        modele = load_model(repo)
        morceaux, sr = [], 24000
        for r in modele.generate(text=TEXTE, ref_audio=ref_audio, ref_text=ref_text, lang_code="french"):
            morceaux.append(np.array(r.audio).reshape(-1))
            sr = getattr(r, "sample_rate", sr)
        audio = np.concatenate(morceaux)
        sf.write(sortie / f"clone_qwen_{nom}.wav", audio, sr)
        print(f"OK : {len(audio) / sr:.1f} s d'audio en {time.time() - t0:.1f} s")
    except Exception as e:
        print("ÉCHEC :", type(e).__name__, str(e)[:300])
print("\nÉcoutez voix_test/clone_qwen_*.wav")
