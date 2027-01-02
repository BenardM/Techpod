Storyboard des ElectroPod : écris aussi episodes/AAAA-MM-JJ.json (même date), un tableau JSON avec une entrée par phrase (titre compris) des 2 sujets publiés seuls (voir « Vidéos à un sujet »), et d'un 3e sujet de secours classé "video": 3, et d'eux seuls. Décide d'abord des 4 actus du récap.

Chaque entrée a "debut" (les 4 à 6 premiers mots de la phrase, copiés à l'identique) et "modele". La phrase de titre de chaque sujet retenu ajoute "video" (1, 2, 3 : du plus fort au moins fort) et "question" (question courte posée au spectateur, sans majuscule initiale, terminée par « ? »).

Vouvoie toujours le spectateur (« vous », « votre ») : jamais de « tu », « ton » ou « ta ».

Modèles (textes très courts, uniquement des faits présents dans la phrase) :
- "titre" : "ligne" (2 à 4 mots), "accent" (1 à 3 mots), "sous" (facultatif)
- "chiffre" : "valeur" (6 caractères au plus, ex. "5 %", "350 M$"), "intro", "sous"
- "avant_apres" : "avant" et "apres" (nombres entiers, ex. 2035 et 2027), "intro", "sous"
- "source" : "media", "info" (60 caractères au plus)
- "liste" : "intro", "points" (2 ou 3 textes courts)
- "noms" : "noms" (1 à 3 noms de produits ou d'organismes), "intro", "sous"
- "barre" : "noms" (1 ou 2 noms abandonnés ou supprimés), "intro", "sous"
- "valide" (bonne nouvelle) ou "alerte" (risque, limite) : "ligne", "accent"

Varie les modèles : jamais deux fois de suite le même.

## Vidéos à un sujet : choix et accroche

Les sujets classés "video" 1 et 2 sont publiés seuls. Choisis-les « grand public » : ils touchent la vie quotidienne (maison, famille, argent, téléphone, démarches, transports, loisirs), se comprennent sans jargon, et ne figurent pas parmi les 4 actus du récap. Écarte les sujets réservés aux informaticiens (CVE, outils d'administration, code), sauf si tu ne trouves rien d'autre.

La phrase de titre de ces deux sujets utilise un modèle d'accroche animée (pas les modèles ci-dessus) :
- "revele" : "sur" (2 à 4 mots), "mot" (un seul mot court), "cache" (1 à 3 mots, ce qu'il cache), "sous" (facultatif)
- "choc" : "sur", "valeur" (8 caractères au plus, ex. "3 jours"), "sous"
- "envol" : "sur", "elements" (2 à 4 choses perdues, volées, supprimées ou suspendues, 1 à 3 mots chacune), "sous"

Deux accroches différentes le même jour. L'accroche ne promet rien que le sujet ne confirme.

## Récap vidéo : episodes/AAAA-MM-JJ.recap.json

Écris aussi ce fichier et ajoute-le au même commit que les deux autres (c'est un troisième fichier autorisé). Il n'est lu que par les vidéos : le texte du podcast ne change pas.

Format :
{"accroche": {"texte": "...", "modele": "titre", "ligne": "...", "accent": "...", "sous": "..."},
 "sommaire": {"texte": "On y revient à la fin. Mais d'abord, trois autres actus.", "modele": "liste", "intro": "Au sommaire", "points": ["...", "...", "..."]},
 "actus": [{"rubrique": "IA", "phrases": [{"texte": "...", "modele": "...", ...}]}],
 "question": {"texte": "Et vous, ... ?", "question": "... ?"},
 "abonnement": "Abonnez-vous pour le récap de demain."}

- 4 actus, 3 ou 4 phrases chacune, la plus forte en dernier. La rubrique est le titre de sa rubrique dans l'épisode.
- "texte" est la phrase dite par la voix : écrite pour la vidéo, courte (20 mots au plus), compréhensible seule, en vouvoyant.
- L'accroche (12 mots au plus) annonce la dernière actu sans la dévoiler entièrement. Chaque actu commence par une transition brève (« On commence avec », « Ensuite », « Puis », « Et enfin »).
- Le sommaire fait le lien entre l'accroche et la première actu : il annonce que le sujet de l'accroche vient à la fin, puis affiche les 3 autres actus (3 ou 4 mots chacune).
- Durée visée : 75 à 90 secondes, soit 210 à 240 mots en tout.
- Uniquement des faits présents dans l'épisode du jour, après contrôle, avec les mêmes réserves (« selon X », rumeur).
- Les champs "modele" sont ceux décrits plus haut.
