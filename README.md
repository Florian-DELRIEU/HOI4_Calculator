# Simulateur de bataille HOI4 — Millennium Dawn

Version **0.2** (pré-version) de la lignée `MD` : la calculette de bataille du
projet, adaptée au mod **Millennium Dawn: A Modern Day Mod 2.0.3** sur
*Hearts of Iron IV* 1.20.2.1 : batailles **terrestres, aériennes et navales**.
Deux camps (attaquant / défenseur), un déroulé
**tour par tour (1 tour = 1 heure de jeu)**, et les unités, équipements,
règles de combat, tactiques, terrains, météo et doctrines **lus dans les
fichiers du mod et du jeu**. Les formules du moteur de combat sont celles du
wiki HOI4 ([Land battle](https://hoi4.paradoxwikis.com/Land_battle)) ; MD n'en
change que les paramètres. En cas de conflit, les fichiers font foi.

Cette branche vit séparément de `HOI/main` (version vanilla) : elle n'y est
jamais fusionnée. Ce n'est **pas** un jeu de stratégie : pas de carte, pas de
recherche, pas de production. Les systèmes hors périmètre (renseignement,
technologies, idées…) sont des **curseurs manuels** de bataille.

## Onglet Aérien

- Deux camps, plusieurs escadres : avion, nombre, mission, expérience, efficacité de mission.
- Avions : 69 modèles génériques datés, 169 modèles nommés du mod (« Rafale C [FRA] ») et vos conceptions (★).
- Un combat toutes les 8 h : détection, tirs, désorganisation des bombardiers, escorte, pertes, DCA des États.
- Valeurs de MD : 97,5 % de détection dès 100 avions, dégâts × 0,3 × 1,1, missions limitées aux armes montées.
- Drones kamikazes : perdus après leur mission.
- Les bonus d'efficacité propres à une mission (doctrines) améliorent l'agilité, l'attaque et la défense des avions ;
  celui de l'escorte n'a aucun effet en jeu (wiki). Supposé : ils se multiplient avec les autres bonus et valent aussi pour les avions embarqués.

## Onglet Naval

- 304 navires du mod, convois et vos conceptions ; bataille en mer (heure par heure) ou frappe sur un port.
- Positionnement (70 % de base), escorte (1,5 escorteur par navire capital), choix des cibles, missiles
  (« canons lourds » pour le jeu), torpilles, grenades, perforation, coups et avaries critiques, sous-marins, retraite.
- Avions embarqués (12 par point de pont) ou basés à terre. Un avion polyvalent prend la **tâche** choisie :
  frappe navale ou chasse.
- Amiral : attaque et défense 3 %/point, coordination +5 % de toucher/point, manœuvre +2 % de positionnement/point.
- « Moyenne sur N combats » : chances et pertes moyennes.

## Appui au sol

- Bonus de 45 % × avions engagés / maximum ; maximum : 2 avions par point de largeur ennemie.
- Dégâts directs toutes les 8 h ; la DCA des divisions les réduit (90 % au plus) et abat des avions (2 % par passe).

## Compléments terrestres

- **Doctrines** : terrestre, équipement, forces spéciales et aérienne, avec leur avancement ; traits du général et du
  maréchal (ses traits de général passent pour moitié). Compétences : 4 %/point d'attaque et de défense.
- **Ligne de front** : aucune division n'entre une fois la largeur remplie ; une seule réserve tente d'entrer par heure.
- **Tour** : les deux camps tirent en même temps, les dégâts s'appliquent ensuite (le wiki ne précise pas l'ordre des tirs).
- **Année du matériel** : libre, de 1965 à 2075, par division ou pour tout un camp.
- **Jours de préparation** : planification (2 %/jour, 10 % au plus) et retranchement (1/jour, 10 au plus).
- **Navires au large** : 0,85 % de malus par point de canon léger, 0,001 % par point de missile, 75 % au plus.
- **Carburant, ravitaillement, bilan des pertes** (hommes, matériel perdu, récupéré et capturé).

## Concepteurs d'avions et de navires

- Cellules, coques, modules et améliorations du mod ; « Partir d'un modèle » charge un modèle réel à modifier.

## Éditeurs d'équipements, de bataillons et d'avions

- **Éditeur d'équipements…** : armes, artillerie, chars, transports aux stats
  écrites à la main, ou copiées d'un équipement du mod. Un équipement utilisé par
  un bataillon ne peut pas être supprimé. Sa **famille Millennium Dawn** (char de
  combat, VCI…) lui donne les bonus de doctrine de cette famille ; « Aucune » : pas
  de bonus. Fichier : `saves/equipements.json`.
- **Éditeur de bataillons…**, deux modes :
  - « Stats manuelles » : les stats sont saisies ; aucun équipement associé.
  - « Calculé depuis l'équipement » : on choisit les équipements et leur quantité.
    Règle du jeu : la **quantité compte pour le coût et les pertes, pas pour
    l'attaque ni la défense**. Stat = somme des équipements × (1 + bonus du bataillon) ;
    vitesse = celle du transport, sinon du plus lent. PV, organisation, largeur,
    effectif, ravitaillement, initiative et reconnaissance restent saisis.
- Partir d'un bataillon du mod garde sa famille : doctrines, terrain et bonus des
  compagnies de soutien. Un bataillon créé de zéro n'en reçoit aucun.
- Un équipement « modèle de l'année » suit l'année du matériel de la division ;
  un modèle précis ou personnel ne change pas.
- Modifier un équipement ou un bataillon met à jour les divisions enregistrées qui
  l'utilisent, sauf celles dont les stats ont été retouchées à la main. Une bataille
  déjà commencée garde les anciennes stats.
- **Avions aux stats manuelles…** (onglets Aérien et Naval) : nom, rôle, famille,
  missions et stats, sans concepteur. La famille fixe la taille de l'escadrille et les bonus
  de doctrine. Ils servent aussi à l'appui au sol. Fichier : `saves/avions.json`.
- Des tests recréent chaque bataillon et chaque avion de combat du mod avec ces
  éditeurs et vérifient que les stats sont identiques.

## Lancer en un clic (Windows)

Double-cliquer sur **`Lancer le calculateur.bat`**. Au premier lancement, il
crée l'environnement `.venv` et installe les dépendances (Python 3.12 ou plus
récent) ; ensuite il ouvre directement la fenêtre. Au premier lancement, les
30 divisions d'exemple MD sont créées dans `saves/divisions/MD/`.

## Lancer en développement

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows  (source .venv/bin/activate sur macOS)
pip install -r requirements.txt
python main.py
```

Tests : `python -m pytest tests`.

## Régénérer les données depuis le jeu et le mod

```bash
python tools/import_game.py --game "F:/SteamLibrary/steamapps/common/Hearts of Iron IV" --mod "F:/SteamLibrary/steamapps/workshop/content/394360/2777392649"
python tools/build_data.py
python tools/import_designer.py --game "<dossier du jeu>" --mod "<dossier du mod>"
python tools/import_doctrines.py --game "<dossier du jeu>" --mod "<dossier du mod>"
python -m persistence.examples --force
```

1. `tools/import_game.py` superpose le mod au jeu comme le fait le jeu (un
   dossier listé en `replace_path` remplace tout le dossier du jeu ; sinon un
   fichier du mod remplace celui du jeu) et écrit
   `tools/sources/md_concepteur.json` : defines fusionnés (`00_defines.lua`
   puis les lignes `NDefines.X.Y = …` de `MD_defines.lua`), unités,
   équipements, tactiques, terrains, météo, doctrines, traits, modèles de
   divisions de l'IA, années des technologies et noms (localisation
   française, repli anglais).
2. `tools/build_data.py` en tire les fichiers de `data/` : `rules.json`,
   `battalions.json`, `equipment.json`, `countries.json`, `tactics.json`,
   `terrains.json`, `weather.json`, `temperature.json`, `experience.json`, `examples.json`. `--check` affiche
   le rapport (unités et tactiques écartées) sans rien écrire.
3. `tools/import_designer.py` écrit `designer.json` (concepteurs et modèles nommés), `planes.json`, `naval.json`
   et `defines.json` (constantes et compétences) ; `tools/import_doctrines.py` écrit `doctrines.json` et
   `commander_traits.json`.
4. `persistence.examples` recrée les divisions d'exemple.

Des tests vérifient que les fichiers de `data/` sont exactement ceux produits
par l'extraction, recalculent chaque unité de façon indépendante, et
contrôlent que **toute unité terrestre de MD** est présente hors exclusions.

## Architecture

| Dossier | Rôle |
|---|---|
| `engine/` | Moteur pur Python, sans interface : `rules.py` (règles lues dans `data/rules.json`), `equipment.py` (stats d'une unité depuis son équipement), `composition.py` (division, grille, soutiens), `combat.py`, `battle.py`, `modifiers.py`, `tactics.py`, `army.py` (général, préparation), `air.py` (appui au sol), `aircombat.py`, `naval.py`, `designer.py`, `effects.py` (doctrines, traits), `losses.py`, `params.py`, `division.py`, `rng.py`, `logs.py`. |
| `data/` | Tables générées depuis les fichiers (ne pas éditer à la main). |
| `gui/` | PySide6 : onglets Terrestre, Aérien et Naval, concepteurs de divisions, d'avions et de navires, doctrines, éditeurs de bataillons, de leaders et de tactiques, sauvegardes, thème clair/sombre. |
| `persistence/` | Templates de division, divisions d'exemple, leaders, batailles, export CSV. |
| `tools/` | Extraction (`import_game.py`) et construction des données (`build_data.py`). |
| `saves/` | Données utilisateur ; `divisions/MD/` contient les exemples. |

## Règles de Millennium Dawn appliquées

Toutes viennent des defines fusionnés (`data/rules.json` donne le define de
chaque valeur) :

| Règle | Vanilla | MD |
|---|---|---|
| Paliers perforation / blindage | 4 (1,00 / 0,80 / 0,65 / 0,50) | 11 (1,00 → 0,50 par 0,05) |
| Dé de PV / d'organisation | 1d2 / 1d4 | 1d4 / 1d4 |
| Dés quand le blindage de l'attaquant n'est pas percé | 1d2 / 1d6 | 1d3 / 1d6 |
| Chance de toucher (avec défenses / sans) | 10 % / 40 % | 20 % / 70 % |
| Largeur d'engagement | 2 × la largeur | 3 × la largeur |
| Part des dégâts sur la cible prioritaire | 35 % | 29 % |
| Poids des attaques dures dans le choix de la cible | 1,2 | 1,4 |
| Dépassement de largeur | −1 %/point, plafond −33 % | −1,5 %/point, plafond −66 % |
| Renfort depuis la réserve | 2 %/h | 5 %/h |
| Changement de tactique | 12 h | 24 h |
| Avantage de reconnaissance | +5 de compétence | +2,5 |
| Durée minimale d'un combat | 4 h | 6 h |
| Nuit | −50 % | −80 % |
| Fort | −15 %/niveau | −7,5 %/niveau |
| Rivière petite / grande | −30 % / −60 % | −20 % / −40 % |
| Parachutage récent | −30 % pendant 48 h | −15 % pendant 12 h |
| Débarquement amphibie | −50 % | −35 % |
| Érosion des forts | 5 % de chance, facteur 0,005 | 15 %, facteur 0,07 |
| Retranchement | +2 %/point, plafond 5 | +2 %/point, plafond 10 |
| Perforation de la division | 40 % du max + 60 % de la moyenne | 42,5 % + 57,5 % |
| Expérience | 5 niveaux, 0,25 par niveau | 10 niveaux, 0,05 par niveau |

Constantes sans define, gardées telles quelles : plafond de part coordonnée
(90 %), jour de 6 h à 18 h.

## Concepteur de divisions

- **Grille** : 5 colonnes × 5 rangées fixes (le jeu en ouvre 3 au départ et
  davantage par les doctrines ; la division est conçue dans cet état
  standard). **Une seule catégorie de bataillons par colonne**, parmi les 11 de
  MD : infanterie, forces spéciales, infanterie de marine, mobile, aéroporté,
  bataillons légers, blindés, milice, aéromobile, appui de combat, soutien.
- **Compagnies de soutien** : 5 emplacements ; deux compagnies d'une même
  famille (`same_support_type`) sont refusées. Certaines ont une largeur de
  combat, qui compte dans la division. Une compagnie sans `affects_speed = no`
  ralentit la division.
- **Soutien régimentaire** : 3 rangées sous chaque colonne ; la rangée 1
  s'ouvre à partir de 1 bataillon dans la colonne, la 2 à partir de 3, la 3 à
  partir de 5. Chaque compagnie n'accepte que certaines catégories de colonne.
  Sans effet sur la vitesse ni sur la largeur.
- **Effets des compagnies** (`battalion_mult`) appliqués aux unités visées :
  +10 % d'organisation de première ligne (transmissions), +10 % d'attaque
  douce de l'artillerie (reco rangers)… Les effets hors stats de division
  (retranchement, moral, suppression) restent en texte dans l'info-bulle.
- **Année du matériel** : chaque unité reçoit, pour chacun de ses
  équipements, la variante générique la plus récente disponible l'année
  choisie (1965 à 2075). Une variante sans
  année dans son fichier prend celle de la technologie qui la débloque (cas
  des chars de reconnaissance `Rec_tank_*`). Le coût IC suit.
- **Noms de matériel** : le sélecteur de pays affiche les noms du jeu
  (« Chars : AMX-56 Leclerc (CCP 1995) » pour la France). Sans effet sur les
  stats : tous les noms d'une même variante ont les mêmes stats.
- **Onglet « Terrains »** : modificateurs d'attaque, de défense et de
  mouvement de la division (moyenne des bataillons de ligne + somme des
  compagnies ; informatif).

**Non importés** : unités de quartier général d'armée, leurre de
renseignement, zombies, aliens, walkers, artillerie spatiale, et les
mécanisées HACS (équipement sans variante datée). Pas de concepteur de chars
ni de modèles historiques par pays (`create_equipment_variant`).

### Divisions d'exemple

`saves/divisions/MD/<rôle>/` contient 30 divisions tirées des modèles de
divisions de l'IA de MD (`common/ai_templates/MD_generic.txt`) : garnison,
milice, infanterie légère, marines, forces spéciales, assaut aérien,
aéroporté mécanisé, infanterie motorisée, mécanisées (VTT, VCI), blindées.
Elles sont calculées avec l'équipement de l'an 2000. Quelques compagnies
régimentaires des modèles de l'IA ne trouvent pas d'emplacement autorisé : le
générateur les signale (`python -m persistence.examples`).

## Tactiques et doctrines

- **92 tactiques** de `combat_tactics.txt`, réparties en 10 phases :
  reconnaissance (phase de départ), engagement, percée éclair, bataille en
  profondeur, combat rapproché, repli tactique, prise et défense de pont,
  combat urbain, insurrection.
- Conditions traduites : phase, compétence, avantage de compétence, trait du
  général, dureté, front plein, réserves, terrain, franchissement de rivière,
  OU / ET / NON. Poids : facteur de base, ajouts et multiplicateurs selon le
  trait ou le terrain.
- **Tactiques de doctrine** : 30 tactiques (`active = no`) ne sont
  disponibles qu'avec la doctrine qui les débloque (bouton « Doctrines » de
  chaque camp), ou cochées à la main dans « Modificateurs du camp ».
- Écartées : 3 tactiques qu'aucune doctrine ne débloque (deux de scénario
  spécial, une jamais disponible).

## Choix d'interprétation (règles non écrites dans les fichiers)

- **Bonus d'expérience** : niveau i (0 à 9) = (i − 1) × 5 %, soit −5 % à
  +40 %. Règle déduite : avec le facteur vanilla 0,25 elle redonne exactement
  les −25 / 0 / +25 / +50 / +75 % du jeu de base.
- **Facteurs de déflexion du blindage** (`LAND_COMBAT_*_ARMOR_DEFLECTION_FACTOR`) :
  leur usage n'est pas documenté ; non appliqués.
- **Érosion des forts** : le calibrage du moteur est mis à l'échelle par le
  rapport entre le facteur de MD et celui du jeu de base.
- **Météo dynamique** : le jeu simule la météo par région ; les transitions
  utilisées ici sont approximatives et modifiables (`data/weather.json`). Les
  effets de chaque météo et température, eux, viennent des fichiers.
- **Terrains** : largeurs, attrition, attaque, défense et atténuation de la
  supériorité aérienne lues dans `common/terrain/00_terrain.txt`.
- **Expérience des navires et des avions** : les fichiers ne donnent que le malus du premier niveau et le bonus du
  dernier ; la progression entre les deux est supposée régulière.
- **Organisation d'un navire** : celle de la classe plus celle de la coque et des modules (addition supposée).
- **Organisation donnée par le matériel terrestre** (« C3ISTAR », 0,1 à 0,37) : non comptée, son unité n'est pas claire.
- **Vitesse d'une unité sans transport** : celle de son matériel le plus lent (une compagnie d'entretien ramène une
  division blindée à 4 km/h). À vérifier en jeu ; sans effet sur le combat.
- **Génie** : son « +75 % de retranchement » n'a pas `add = yes` ; c'est donc un pourcentage de l'apport des
  bataillons d'infanterie, qui est nul. Les bonus d'initiative, eux, sont ajoutés.
- **Combat aérien embarqué** : `CARRIER_COMBAT_DAMAGE_STATS_MULTIPLIER` (0,5) et `AIR_COMBAT_FINAL_DAMAGE_SCALE` ne sont
  pas utilisés : le wiki ne leur donne aucun rôle dans la formule.
- **Vitesse de fuite navale** comptée par jour ; vagues des porte-avions toutes les 8 h.
- **Ravitaillement et carburant** : baisse supposée régulière entre plein et pénurie.
- **Non calculé** : accidents d'avions, mines, réparations, troupes en exil, acclimatation, mouvement, expérience
  gagnée, efficacité des escortes de convois.
- MD est prévu pour le jeu 1.19 ; les valeurs que le mod ne surcharge pas sont
  prises dans le jeu installé (1.20.2.1), combinaison réellement jouée.

## Paramètres configurables

Le bouton **« Paramètres… »** expose des leviers du moteur : coefficients de
dégâts, chances de toucher, renforts, intervalle des tactiques, érosion des
forts, cycle jour/nuit, météo dynamique, graine aléatoire. Les valeurs par
défaut sont celles de MD. Le dialogue enregistre dans `saves/settings.json`.

## Empaqueter un exécutable

```powershell
.venv\Scripts\pyinstaller --noconfirm --windowed --name "SimulateurHOI4-MD" --add-data "data;data" main.py
```

L'application est générée dans `dist/SimulateurHOI4-MD/`. Le dossier `saves/`
est créé à côté de l'exécutable, avec les divisions d'exemple, au premier
lancement. Sous macOS, utiliser `--add-data "data:data"` et construire sur un
Mac.

## Format des sauvegardes

- **Templates de division** : un JSON par template dans `saves/divisions/`
  (sous-dossiers libres) : `Nom de Template`, stats (`PV`, `Organisation`,
  `Soft Attack`…), `Experience`, `Recon`, `Bataillons`, `Grille`,
  `Compagnies de soutien`, `Soutien regimentaire` (15 emplacements, colonne
  par colonne), `Equipement` (année ; absente = 1965) et `Pays` (noms de
  matériel ; absent = noms génériques) et `Favori` (`true` ; absent = pas
  favorite). Le concepteur range les divisions dans un arbre de dossiers
  (créer, renommer, supprimer un dossier vide, déplacer une division) avec une
  entrée « ★ Favoris » en tête ; la liste de chaque camp suit le même ordre.
- **Batailles** : `saves/battles/<nom>.json`, état complet y compris le
  générateur aléatoire.
- **Logs** : export CSV (`;`, UTF-8 BOM pour Excel).
