# Simulateur de bataille HOI4

Calculette de bataille isolée reproduisant fidèlement le moteur de combat
terrestre de *Hearts of Iron IV* : deux camps (attaquant / défenseur), un
déroulé **tour par tour (1 tour = 1 heure de jeu)**, les formules et tables
officielles du wiki ([Land battle](https://hoi4.paradoxwikis.com/Land_battle),
[Combat tactics](https://hoi4.paradoxwikis.com/Combat_tactics),
[Land units](https://hoi4.paradoxwikis.com/Land_units),
[Terrain](https://hoi4.paradoxwikis.com/Terrain),
[Weather](https://hoi4.paradoxwikis.com/Weather)).

Ce n'est **pas** un jeu de stratégie : pas de carte, pas de recherche, pas de
production. Les systèmes hors périmètre (aviation, ravitaillement,
renseignement…) sont exposés comme des **curseurs manuels** appliqués en
modificateurs de combat.

## Lancer en un clic (Windows)

Double-cliquer sur **`Lancer le calculateur.bat`** à la racine du projet. Au
premier lancement, il crée l'environnement `.venv` et installe les dépendances
(Python 3.12 ou plus récent requis) ; ensuite il ouvre directement la fenêtre.
Il exécute les sources : aucun exécutable à reconstruire après une mise à jour.

## Appui au sol

- Indiquez le nombre d'avions de chaque camp : le bonus vaut 25 % × avions engagés / maximum.
- Maximum : 3 × largeur du front ennemi, réduit selon le terrain.
- Dégâts directs toutes les 8 h : attaque au sol × avions = nombre d'attaques, 40 % de chance de toucher.
- DCA des divisions : réduit les dégâts (jusqu'à 75 %) et abat des avions (7 % de chance par passe).
- L'avion peut être un modèle générique du jeu ou une de vos conceptions (★).

## Onglet Aérien

- Deux camps, plusieurs escadres (avion, nombre, mission, expérience, efficacité de mission).
- Un combat toutes les 8 h (8 h, 16 h, 24 h) : détection, tirs, désorganisation des bombardiers,
  escorte, pertes, puis DCA des États pour les missions au sol.
- Détection : 10 % (région contrôlée) + 50 % (radar) + 80 % (3 000 avions), réduite la nuit et par mauvais temps.
- Au plus 3 avions tirent sur chaque avion ennemi détecté.
- Les bonus d'efficacité propres à une mission (doctrines) améliorent l'agilité, l'attaque et la défense des avions ;
  celui de l'escorte n'a aucun effet en jeu (wiki). Supposé : ils se multiplient avec les autres bonus et valent aussi pour les avions embarqués.
- Non modélisé : les accidents. Supposé : la répartition des bonus entre les niveaux d'expérience,
  la réduction du malus de nuit.

## Onglet Naval

- Bataille en mer (heure par heure) ou frappe aérienne sur un port ; navires génériques, conçus par le joueur, ou convois.
- Positionnement, escorte (écrans, porte-avions), choix des cibles, chance de toucher selon le profil, perforation,
  coups et avaries critiques, sous-marins cachés ou repérés, retraite.
- Avions : embarqués (répartis selon la taille des ponts) ou basés à terre, kamikazes, DCA des navires.
- Amiral (attaque, défense, manœuvre, traits ; la coordination ne sert qu'aux renforts, non modélisés), doctrines navale et aérienne, zone, météo, nuit.
- « Moyenne sur N combats » : chances et pertes moyennes.
- Supposé, à vérifier en jeu :
  - la vitesse de fuite est par jour, comme l'écrivent les fichiers du jeu ;
  - les bonus de chance de toucher s'additionnent ; les convois fuient dès la 8e heure ;
  - vagues des porte-avions toutes les 6 h (fichiers du jeu ; le wiki parle de 8 h).
- Non modélisé : mines, réparations, renforts automatiques selon la coordination (saisir l'heure d'arrivée).

## Doctrines et traits

- Tous les effets viennent des fichiers du jeu (`data/doctrines.json`, `data/commander_traits.json`).
- Au sol : doctrines terrestre, des forces spéciales et aérienne, choisies par camp ; traits du général et du maréchal.
  Le maréchal passe ses compétences et ses traits de général pour moitié, ses traits de maréchal et de personnalité en entier.
- Un bonus propre à un type d'unités (infanterie, blindés…) compte au prorata des bataillons de ligne concernés.
- Mise à jour : `python tools/import_doctrines.py "<dossier du jeu>"`.
- Non calculé : troupes en exil ou hors du pays, acclimatation, mouvement, expérience gagnée.

## Compléments terrestres

- **Jours de préparation** : planification (attaque et percée) et retranchement (attaque et défense du défenseur),
  avec doctrines, traits, compétence de planification et génie. La planification baisse de 1 % par jour (3 % en ordres directs).
- **Navires au large** : 0,05 % de malus à l'ennemi par point de canon lourd, 0,025 % par point de canon léger, 33 % au plus.
- **Canon ferroviaire** : affaiblit forts, retranchement et ennemi ; un seul compte.
- **Carburant** : sous 25 % de réserve, les véhicules perdent leurs stats, jusqu'à ×0,1 (vitesse ×0,4).
- **Sans ravitaillement** : malus de combat, et organisation limitée à 35 % du maximum.
- **Bilan** : part de PV perdue × 70 % en hommes et en équipement ; le vainqueur récupère fiabilité² × 40 % par division
  (borné à 100 %) et capture de l'équipement selon ses compagnies et ses traits.
- **Chars conçus** : bouton « Chars conçus » de l'éditeur de divisions. Chars lance-flammes et amphibies
  (léger, moyen, lourd) : une conception est obligatoire.
- Supposé, à vérifier en jeu : baisse régulière entre 25 % et 0 % de carburant et entre ravitaillé et pénurie totale ;
  réductions de doctrine sur les malus d'encerclement et de débarquement appliquées en proportion du malus ;
  canon ferroviaire et navires cumulés séparément.

## Concepteurs

- Avions, navires et chars : cellules, modules et améliorations lus dans les fichiers du jeu (`data/designer.json`).
- Mise à jour après une nouvelle version : `python tools/import_game.py "<dossier du jeu>"`.

## Éditeurs d'équipements, de bataillons et d'avions

- **Éditeur d'équipements…** : armes, artillerie, chars, transports aux stats
  écrites à la main, ou copiées d'un équipement du jeu. Un équipement utilisé par
  un bataillon ne peut pas être supprimé. Fichier : `saves/equipements.json`.
- **Éditeur de bataillons…**, deux modes :
  - « Stats manuelles » : les stats sont saisies ; aucun équipement associé.
  - « Calculé depuis l'équipement » : on choisit les équipements et leur quantité.
    Règle du jeu : la **quantité compte pour le coût et les pertes, pas pour
    l'attaque ni la défense**. Stat = somme des équipements × (1 + bonus du bataillon) ;
    vitesse = celle du transport, sinon du plus lent. PV, organisation, largeur,
    effectif, ravitaillement, initiative et reconnaissance restent saisis.
- Partir d'un bataillon du jeu garde sa famille : doctrines, terrain et bonus des
  compagnies de soutien. Un bataillon créé de zéro n'en reçoit aucun.
- Un équipement « modèle de l'année » suit l'équipement choisi pour la division ;
  un modèle précis ou personnel ne change pas.
- Modifier un équipement ou un bataillon met à jour les divisions enregistrées qui
  l'utilisent, sauf celles dont les stats ont été retouchées à la main. Une bataille
  déjà commencée garde les anciennes stats.
- **Avions aux stats manuelles…** (onglets Aérien et Naval) : nom, rôle, missions et
  stats, sans concepteur. Ils servent aussi à l'appui au sol. Fichier : `saves/avions.json`.
- Des tests recréent chaque bataillon et chaque avion de combat du jeu avec ces
  éditeurs et vérifient que les stats sont identiques.

## Lancer en développement

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows  (source .venv/bin/activate sur macOS)
pip install -r requirements.txt
python main.py
```

Tests du moteur :

```bash
python -m pytest tests
```

## Architecture

| Dossier | Rôle |
|---|---|
| `engine/` | Moteur de combat pur Python, **aucune dépendance UI**, testé unitairement. `rng.py` (arrondi probabiliste, dés), `division.py`, `combat.py` (ciblage §8.3, dégâts §8.4), `modifiers.py` (cumul multiplicatif §8.5, plancher 1 %), `tactics.py` (initiative déterministe §9.2, tirage pondéré, contres, phases), `composition.py` (agrégation bataillons §6.1), `battle.py` (camps, front/réserves, tours), `params.py`, `logs.py`, `paths.py`. |
| `data/` | Tables de référence JSON, séparées du code : `terrains.json`, `weather.json`, `battalions.json`, `tactics.json` (53 tactiques officielles, 6 phases), `experience.json`, `doctrines.json`, `commander_traits.json`. |
| `gui/` | PySide6 : fenêtre de bataille, éditeur de divisions (composition **ou** stats manuelles), éditeur de leaders, éditeur de tactiques personnalisées, gestionnaire de sauvegardes, thème clair/sombre. |
| `persistence/` | Lecture/écriture JSON : templates de division (compatibles avec l'ancien format `Nom de Template`/`PV`/`Attaque`…), leaders, sauvegardes de bataille nommées, export CSV des logs. |
| `saves/` | Données utilisateur : `divisions/` (rangeables en sous-dossiers), `battles/`, `leaders.json`, `tactics_custom.json`. |

### Pourquoi PySide6 ?

Richesse des widgets (tableaux, dialogues, tooltips riches sur les logs),
theming clair/sombre natif via `Fusion` + palettes, et licence **LGPL**
compatible avec la distribution d'un exécutable. Un seul framework, pas de
mélange.

## Fidélité au jeu — points clés

- **Dégâts** (§8.4) : nb d'attaques = arrondi *probabiliste* de
  (attaque modifiée / 10) ; toucher 10 % tant que la cible a des défenses,
  40 % ensuite ; PV = 1d2 × 0,06 ; organisation = 1d4 (1d6 si le blindage de
  l'attaquant n'est pas percé) × 0,053.
- **Paliers piercing/armor** : ≥100 % → ×1 ; ≥75 % → ×0,8 ; ≥50 % → ×0,65 ;
  <50 % → ×0,5.
- **Force** : dégâts mis à l'échelle par paliers de 10 % des PV restants.
- **Ciblage** : largeur d'engagement 2×, part coordonnée
  min(35 % + coordination × (1 + initiative), 90 %) vers la cible prioritaire.
- **Tactiques** : re-sélection toutes les 12 h ; l'Initiative est
  **déterministe** (compétences des généraux, +5 si avantage de recon,
  égalité → défenseur) ; le perdant choisit en premier, le gagnant a +35 %
  de poids par point d'avantage sur les tactiques qui contrent ; une tactique
  contrée perd tous ses effets. Les tactiques de doctrine doivent être
  débloquées par camp. Override manuel possible par camp, et
  tactiques personnalisées via l'éditeur.
- **Fort** : −15 %/niveau, chaque direction d'attaque supplémentaire annule
  un niveau (jamais le dernier) ; érosion progressive par dégâts collatéraux
  (5 % par attaque).
- **Largeur** : pénalité de dépassement plafonnée à −33 % ; empilement
  −2 %/division au-delà de 5 + 3 par direction supplémentaire. Aucune division
  n'entre une fois la largeur remplie. Une seule réserve tente d'entrer par
  heure (2 % de base).
- **Tour** : les deux camps tirent en même temps, les dégâts s'appliquent
  ensuite. Le wiki ne précise pas l'ordre des tirs.

### Écarts assumés / choix d'interprétation

- **Dé d'organisation 1d6** : le CDC dit « son piercing dépasse l'armor de la
  cible » ; le moteur applique la règle réelle du jeu (« armor de l'attaquant
  > piercing de la cible », l'unité *bouge plus librement* car non percée).
- **Largeur par direction supplémentaire** : le bonus **par terrain** (§7.1,
  ex. +35 en plaine) est utilisé, plus précis que le « +40 » générique du §8.1.
- **Limite d'empilement** : appliquée aux deux camps (comme dans le projet de
  référence), le CDC ne distinguant pas les camps.
- **Stats des bataillons** : recalculées depuis les fichiers du jeu (1.20.1),
  équipement de 1ʳᵉ génération par défaut.
- Débarquement amphibie : −50 % ; l'avancée (attaque ×0,2 → ×1 en 48 h) est en option.
- **Niveau du général** : s'il n'est pas saisi, il est estimé depuis l'attaque et la défense.
- **Taux de renfort** : 2 % + bonus + 25 % de l'initiative + vitesse ; le cumul additif est déduit.

### Aviation (curseurs)

La supériorité aérienne ennemie réduit la défense et la percée ; l'appui
aérien augmente l'attaque, la défense et la percée. La DCA de chaque division
annule jusqu'à 75 % du malus : 0,75 × x / (x + 625), avec x = attaque
aérienne ^ 1,5 (`00_defines.lua`, 1.20.2.1).

## Empaqueter un exécutable

### Windows

```powershell
.venv\Scripts\pyinstaller --noconfirm --windowed --name "SimulateurHOI4" --add-data "data;data" main.py
```

L'application est générée dans `dist/SimulateurHOI4/SimulateurHOI4.exe`.
Le dossier `saves/` est créé **à côté de l'exécutable** au premier lancement
(avec deux templates d'exemple). Pour un fichier unique, ajouter `--onefile`
(démarrage plus lent).

### macOS

À exécuter **sur un Mac** (PyInstaller ne cross-compile pas) :

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pyinstaller --noconfirm --windowed --name "SimulateurHOI4" --add-data "data:data" main.py
```

Attention au séparateur `--add-data` : `;` sous Windows, `:` sous macOS/Linux.
Le bundle `.app` est généré dans `dist/`. Pour distribuer hors de votre
machine, signez/notarisez le bundle ou demandez aux utilisateurs d'autoriser
l'app dans *Réglages > Confidentialité et sécurité*.

## Paramètres configurables

Le bouton **« Paramètres… »** de la fenêtre de bataille ouvre un dialogue qui
expose des tunables du moteur, normalement codés en dur : coefficients de
dégâts PV/organisation, chances de toucher, taux de renfort depuis la
réserve, intervalle de re-sélection des tactiques, activation des
tactiques / de l'érosion des forts / de l'arrêt automatique, et une graine
aléatoire fixe pour des batailles reproductibles. Ce sont des leviers directs
sur la **durée des batailles** (augmenter les coefficients de dégâts ou les
chances de toucher raccourcit les combats).

Les valeurs par défaut correspondent aux constantes officielles. Le dialogue
permet d'**enregistrer** (vers `saves/settings.json`), de **charger** et de
**rétablir les valeurs par défaut**. Les modifications validées prennent effet
pour les batailles suivantes. Techniquement, tout passe par l'objet partagé
`engine.settings.SETTINGS` ; le dialogue se construit automatiquement depuis
`engine.settings.FIELD_META`, donc ajouter un paramètre = ajouter un champ à la
dataclass `Settings` et une entrée dans `FIELD_META`.

## Concepteur de divisions

L'onglet **« Concepteur »** de l'éditeur de divisions reproduit celui du jeu :
une grille de **5 colonnes × 5 rangées** de bataillons de ligne (25 max) et
**5 emplacements de soutien**. On choisit une unité dans la palette puis on
clique une case (clic droit = vider ; « ▼ Colonne » remplit toute une colonne).
Les statistiques de la division — PV, organisation, attaques, défense, percée,
blindage, perce-blindage, dureté, largeur, vitesse, initiative, reconnaissance,
et les chiffres de conception (effectif, coût IC, ravitaillement, carburant) —
se recalculent à chaque modification, et l'onglet « Statistiques » les suit.
L'emplacement d'une unité n'influence pas les stats (comme dans le jeu), mais
il est mémorisé dans la clé `Grille` du template.

- **Règles du jeu** (fichiers `common/units` et `00_defines.lua`) :
  - **une seule catégorie de bataillons par colonne** (infanterie, mobile,
    appui, appui mobile, blindés, appui blindé) ;
  - **blindage et perce-blindage** = 40 % du max + 60 % de la moyenne ;
  - **vitesse** = l'unité la plus lente, **compagnies de soutien comprises**
    (une reco à cheval ramène une division motorisée à 6,4 km/h), sauf celles
    que le jeu marque `affects_speed = no` (artillerie, génie, logistique…) ;
  - **effets des compagnies** sur les bataillons visés, calculés : +10 %
    d'attaque douce de l'artillerie (reco), +10 % de PV de l'infanterie
    (hôpital), +15 % de percée des marines (pionniers)… Les effets hors stats
    de division (retranchement, moral, pertes récupérées…) restent en texte
    dans l'info-bulle ;
  - **compagnies exclusives** (`same_support_type`) : deux recos, deux génies…
    sont refusés ; la brigade d'hélicoptères bloque les trois autres compagnies
    d'hélicoptères, l'évacuation sanitaire l'hôpital de campagne, les
    transports par hélicoptère la logistique.
- **Soutien régimentaire** : une compagnie sous chaque colonne d'au moins 3
  bataillons, parmi les catégories qu'elle accepte (canons d'infanterie,
  batteries antichar/antiaériennes/de roquettes, armes lourdes, chasseurs de
  chars et DCA automotrice de soutien). Sans effet sur la largeur ni la vitesse.
  Mémorisé dans la clé `Soutien regimentaire` du template.
- **Terrains** : l'onglet « Terrains » affiche les modificateurs d'attaque, de
  défense et de mouvement de la division (moyenne des bataillons de ligne +
  somme des compagnies). La bataille les applique, ajoutés aux malus de
  terrain, rivière, fort et débarquement (débarquement et attaque d'un fort :
  le malus peut être annulé, jamais transformé en bonus).
- **Grille** : 5 rangées fixes par colonne (le jeu en donne 4 au départ et la
  5ᵉ par les doctrines ; la division est conçue dans cet état standard).
- **Données** : unités génériques, sans concepteur de chars, tirées des
  fichiers du jeu (HOI4 1.20.1). `python tools/import_vanilla.py "<dossier du
  jeu>"` extrait les unités, équipements et defines dans
  `tools/sources/vanilla_concepteur.json`, puis `python tools/build_data.py`
  régénère `data/battalions.json` et `data/equipment.json`. Chaque unité est
  recalculée comme dans le jeu : somme des stats de ses équipements requis ×
  (1 + modificateurs de l'unité). Des tests vérifient que les fichiers versionnés
  sont bien ceux produits par l'extraction et que **toute unité terrestre du jeu**
  est couverte, hors exclusions explicites.
- **Non importés** : chars amphibies léger/moyen/lourd et chars lance-flammes
  léger/moyen/lourd (leur équipement n'existe que comme châssis du concepteur
  de chars), unités de quartier général d'armée, leurre de renseignement.
- **Génération d'équipement** : les stats de `data/battalions.json` sont celles
  de la 1ʳᵉ génération de chaque équipement (infanterie de 1918, char léger de
  1934…). Le sélecteur **« Génération d'équipement »** (équipement de base, puis
  1936, 1939, 1940, 1941, 1942, 1943, 1944, 1945) donne à chaque unité, pour
  chacun de ses équipements, le modèle générique le plus récent disponible
  cette année-là (ou le plus ancien s'il n'en existe pas encore, ex. mécanisée
  avant 1940) : infanterie, artillerie, antichar, DCA, roquettes, camions,
  mécanisés, automitrailleuses, chars, canons automoteurs, hélicoptères…,
  **compagnies de soutien comprises** ; le coût IC suit. Mémorisé dans la clé
  `Equipement` du template (absente = équipement de base). Seules les stats
  d'équipement sont modélisées, pas les technologies en pourcentage, les
  doctrines ni les bonus de nation (curseurs manuels de bataille).
- Les CSV navals et aériens ne sont pas utilisés (hors périmètre du combat
  terrestre).

### Divisions d'exemple (guide Paradox)

`saves/divisions/Guide Paradox/<année>/` contient les 15 designs de la section
« Example Division Designs » du
[Beginner's Guide to Unit Types & Division Design](https://forum.paradoxplaza.com/forum/threads/beginners-guide-to-unit-types-division-design.942449/)
(GAGA Extrem), déclinés par époque en **43 templates** :

| Design | 1936 | 1939 | 1942 | 1945 |
|---|---|---|---|---|
| Infanterie de base / intermédiaire / de luxe / de luxe XL | ✓ | ✓ | ✓ | |
| Antichar, antiaérienne, garnison, sécurité | ✓ | ✓ | ✓ | |
| Assaut de masse, infanterie lourde, artillerie, motorisée | | ✓ | ✓ | |
| Fer de lance blindé, canons d'assaut | légers | moyens | lourds | modernes |
| Blindée mixte | | moyens | lourds | modernes |

- Les compagnies entre crochets dans le guide (facultatives) sont toutes mises.
- Le guide écrit « ARM », « SP-ART », « TD » sans classe : la classe de chars
  suit l'époque (choix du calculateur, pas du guide). La variante 1945 prend
  l'équipement disponible en 1945.
- Le guide date de 2016 : avec les largeurs actuelles (artillerie automotrice 2
  au lieu de 3), les divisions blindées font 16 ou 18 de large au lieu de 20.
  Les compositions sont celles du guide.
- Chaque époque reçoit l'équipement générique disponible cette année-là, pour
  toutes les unités.

`python tools/guide_divisions.py` recrée les fichiers manquants sans toucher à
ceux déjà présents (`--force` pour tout réécrire, `--check` pour le rapport).
Un exécutable empaqueté ne les contient pas : copier le dossier dans son
`saves/divisions/`.

## Format des sauvegardes

- **Templates de division** : un JSON par template dans `saves/divisions/`
  (sous-dossiers libres), clés héritées de l'ancien format (`Nom de Template`,
  `PV`, `Organisation`, `Soft Attack`, `Hard Attack`, `Defense`,
  `Attaque` = percée, `Piercing`, `Armor`, `Hardness`, `Width`, `Initiative`)
  étendues (`Experience`, `Recon`, `Bataillons`, `Grille`, `Compagnies de soutien`) et `Favori` (`true` ; absent = pas favorite).
  Le concepteur range les divisions dans un arbre de dossiers (créer, renommer,
  supprimer un dossier vide, déplacer une division) avec une entrée « ★ Favoris »
  en tête ; la liste de chaque camp suit le même ordre.
  Les anciens fichiers « liste » sont lus tels quels et importables.
- **Batailles** : `saves/battles/<nom>.json` — état complet (§12), y compris
  l'état du générateur aléatoire : recharger puis rejouer donne exactement
  la même suite de bataille.
- **Logs** : export CSV (`;` comme séparateur, UTF-8 BOM pour Excel) avec
  tour, camp, divisions, tactique, attaques/défenses, coups, dégâts PV/org,
  facteurs cumulés et détail des bonus.
