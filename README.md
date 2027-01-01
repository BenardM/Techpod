# Techpod

Podcast de veille quotidienne. Un fichier `episodes/AAAA-MM-JJ.md` poussé sur `main`
déclenche la génération du MP3 et la mise à jour du flux :
https://benardm.github.io/Techpod/feed.xml

Activation : Settings > Pages > Source : GitHub Actions.

## Vidéos ElectroPod

`videos.py` rend jusqu'à 3 vidéos verticales par jour avec HyperFrames (`electropod/gabarit.html`, `electropod/scenes.py`).
Le format du storyboard est décrit dans `electropod/STORYBOARD.md`. Sans lui, chaque phrase s'affiche en entier.

En local (Node 22, ffmpeg) : `npm ci && npx hyperframes browser ensure && python videos.py`.
