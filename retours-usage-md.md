# Retours d'usage — Calculateur HOI4 pour Millennium Dawn

> **Traités dans la version 0.2 (2026-12-26).**
> 1. Panneau « Statistiques de la division » : lisible en entier, avec défilement ; l'année est affichée seule.
> 2. « Année du matériel » : saisie libre de 1965 à 2075 par division, **et** par camp dans la fenêtre de bataille
>    (réglage « celle de chaque division » par défaut). Les anciennes sauvegardes se chargent (`basic` = 1965).
>    Deux matériels d'années différentes dans une même division sont normaux : le mod n'a pas de variante de
>    chaque arme pour chaque année.

Date : 2026-12-05 · Branche : `MD/main` · Point 6 du peaufinage (voir `etat-calculateur-md.md`)
Contexte : Python 3.12 + PySide6, tests `.venv\Scripts\python.exe -m pytest tests` (217 passent). Un commit par point, jamais de push, fusion ni tag sans demande de Florian.

Capture jointe : panneau « Statistiques de la division » de l'onglet Composition du concepteur (`gui/division_editor.py`).

## 1. Affichage du panneau « Statistiques de la division » (bug d'interface)

Constat sur la capture :
- Le panneau est trop étroit : les valeurs sont coupées à droite (« 1, », « 6. », « 2. », « Équipement de 19 », « 97.8 », « 307.2 / 3 »).
- Les valeurs de plusieurs lignes ne s'affichent pas du tout (PV, Organisation, Blindage, Perce-blindage, Largeur de combat, Initiative, Reconnaissance, Ravitaillement) : elles sont poussées hors de la zone visible.
- Le texte « Équipement de 1975 » est long et élargit le tableau.

Cause probable : `stats_box.setMinimumWidth(270)` (ligne ~334) et `preview_label` (QLabel riche, non redimensionnable) dans un `QGroupBox` sans défilement ; `body.addWidget(stats_box, stretch=1)` ne laisse pas assez de place face à la grille et à la palette. Le tableau HTML est généré par `_format_preview` (ligne ~560).

À faire :
- Rendre le panneau lisible en entier : largeur minimale suffisante (ou calculée sur le contenu), `QScrollArea` si besoin, valeurs jamais tronquées.
- Raccourcir l'entrée « Génération d'équipement » dans ce panneau (afficher l'année seule, ex. « 1975 »).
- Vérifier visuellement avec `QT_QPA_PLATFORM=offscreen` et une capture, à plusieurs largeurs de fenêtre.

## 2. Choix de l'année du matériel (et de la division)

Demande de Florian : MD couvre plus de 100 ans (équipements génériques de 1965 à 2075). Il veut pouvoir choisir l'année du matériel, ou de la division, simplement. Il ne comprend pas à quoi sert le champ « Génération d'équipement ».

Ce que fait aujourd'hui « Génération d'équipement » (`engine/composition.py`, `data/equipment.json`) :
- C'est une liste fixe de « générations » (`basic` = 1965, 1975, 1985, 1995, 2005, 2015, 2020, 2025, 2030, 2035…), chacune associée à une année.
- Pour chaque équipement requis par une unité (armes légères, ATGM, MANPADS, véhicules…), le calcul prend la variante générique la plus récente disponible cette année-là (`pick_variant`, `with_equipment`, `chosen_variants`). Les stats de la division et le coût IC en découlent.
- Conséquence : deux équipements peuvent avoir des années différentes dans la liste « Matériel » (ex. capture : Small Arms 1975, ATGM 1965, MANPADS 1965, VBTT 1975), parce qu'un type d'équipement n'a pas de variante plus récente que celle-là à cette date. À vérifier que c'est bien le cas et non un défaut.
- Le libellé est peu parlant : rien n'indique que c'est une année, ni ce qui change.

À faire (à proposer à Florian avant de trancher) :
- Remplacer ou compléter la liste fixe par un **choix d'année** (curseur ou liste de toutes les années de 1965 à 2075, ou au minimum une saisie libre), et renommer le champ, par exemple « Année du matériel ».
- Afficher à côté ce que l'année change : la variante retenue par équipement (la liste « Matériel » existe déjà) et l'écart de stats.
- Décider si l'année se choisit **par division** (déjà le cas : `DivisionTemplate.equipment`) ou aussi **globalement** pour toutes les divisions d'une bataille (une année par camp, pratique pour comparer deux époques).
- Garder la lecture des anciennes sauvegardes (`equipment` = identifiant de génération, absent = `basic`) : convertir l'identifiant en année.
- Mettre à jour `persistence/divisions.py`, `persistence/examples.py` (divisions d'exemple calculées pour 2000, `START_YEAR`), les tests (`test_composition.py`, `test_division_editor.py`) et le README.

Question ouverte pour Florian : année par division seulement, ou aussi une année par camp dans la fenêtre de bataille ?
