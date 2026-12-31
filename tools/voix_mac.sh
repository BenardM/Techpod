#!/bin/bash
# Lancé chaque matin par launchd : attend l'épisode du jour, génère les voix Voxtral et les envoie.
cd "$(dirname "$0")/.." || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
jour=$(date +%F)
for essai in 1 2 3 4 5 6 7 8; do
  git pull --rebase -q 2>/dev/null
  [ -f "episodes/$jour.md" ] && break
  echo "$(date +%T) épisode du $jour pas encore publié (essai $essai), nouvel essai dans 10 min"
  sleep 600
done
[ -f "episodes/$jour.md" ] || { echo "Aucun épisode pour $jour"; exit 1; }
exec uv run --python 3.12 --with "mlx-audio>=0.6.8" --with "mistral-common[audio]" --with soundfile --with numpy --with num2words \
  tools/voix_mac.py "$jour" --push
