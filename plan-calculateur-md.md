# Plan — Calculateur HOI4 pour Millennium Dawn

Version : 1.2 · Date : 2026-12-05 · Statut : validé (Florian, 2026-12-04)

## 1. Objectif et livrable

Une version du simulateur de bataille terrestre qui respecte exactement les
mécaniques du mod **Millennium Dawn (MD) 2.0.3** : unités, équipements, règles
de combat, tactiques, terrains, météo, traits et expérience tirés des fichiers
du mod. Livrable : l'application complète (moteur, concepteur de divisions,
interface PySide6) sur la branche `MD/main` du dépôt `HOI4_Calculator`. Elle se
lance comme la version vanilla (`Lancer le calculateur.bat`).

## 2. Contexte nécessaire à l'exécutant

- **Dépôt** : `E:\Github Local\HOI4_Calculator`, Python 3.12, PySide6, `.venv`.
  Tests : `.venv\Scripts\python.exe -m pytest tests` (lancer l'interface en
  `QT_QPA_PLATFORM=offscreen` pour les tests et captures).
- **Code de départ** : tag `1.5` (`0ee92bd`), simulateur vanilla 1.20.1
  audité. Fichiers clés :
  - `tools/import_vanilla.py` : lit `common/units`, `common/units/equipment`,
    les defines, et écrit une extraction JSON. **Il lit déjà les fichiers de MD
    sans modification** : 89 unités hors QG, 605 équipements (l'extraction de MD
    en garde ensuite 214 : ceux que les unités utilisent), aucun équipement
    requis manquant.
  - `tools/build_data.py` : construit `data/battalions.json` et
    `data/equipment.json` depuis l'extraction (table `UNITS` codée à la main
    pour vanilla, à remplacer).
  - `engine/equipment.py` (stats d'une unité = somme de ses équipements ×
    (1 + modificateurs)), `engine/composition.py` (agrégation d'une division,
    grille, soutien régimentaire), `engine/combat.py`, `engine/battle.py`,
    `engine/modifiers.py`, `engine/tactics.py`, `engine/settings.py`.
  - `data/tactics.json`, `terrains.json`, `weather.json`, `temperature.json`,
    `experience.json`, `leader_traits.json` : tirés du **wiki vanilla**, à
    remplacer par des extractions des fichiers MD.
  - `gui/division_editor.py` (concepteur), `gui/battle_window.py`.
- **Sources** (vérifiées le 2026-12-04) :
  - MD 2.0.3 : `F:/SteamLibrary/steamapps/workshop/content/394360/2777392649`
    (`supported_version` 1.19.*).
  - Jeu 1.20.1 : `F:/SteamLibrary/steamapps/common/Hearts of Iron IV`. Il donne
    les valeurs que MD ne surcharge pas : c'est la combinaison réellement jouée.
  - Noms français : dossier `localisation/french` du mod (et la traduction
    Workshop 3475913955). Repli sur `localisation/english`, puis sur l'identifiant.
  - Le wiki MD n'a aucune page sur le combat terrestre. Le wiki HOI4 sert pour
    les formules du moteur que MD ne change que par paramètres.
  - **En cas de conflit, les fichiers font foi.**
- **Superposition des fichiers** (comme le jeu) : un dossier listé en
  `replace_path` dans `descriptor.mod` de MD remplace tout le dossier vanilla
  (c'est le cas de `common/units`, `common/units/equipment`, `common/unit_leader`,
  `common/technologies`, `common/doctrines`, `history/units`) ; sinon, un
  fichier MD de même chemin relatif remplace le fichier vanilla
  (`common/combat_tactics.txt`, `common/terrain/00_terrain.txt`,
  `common/weather.txt`, `common/acclimatation.txt`) ; les defines =
  `common/defines/00_defines.lua` vanilla, puis chaque ligne
  `NDefines.<Namespace>.<CLE> = <valeur>` de `MD_defines.lua` (896 surcharges).
- **Conventions de Florian** : interface et textes en français, commits en
  français se terminant par `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`,
  liens de fichiers en markdown dans les réponses.

### Dépôt et versionnage
- Branche de travail : `MD/main` · créée depuis le tag `1.5` (`0ee92bd`) ·
  version visée : `0.X` (première pré-version : 0.1).
- Fusion prévue : **non**, dans aucun sens. `MD/main` et `Fable/main` vivent
  séparément ; aucun report de `Fable/main` n'est prévu.
- Tags : `MD-v1`, `MD-v1.1`… posés **uniquement** quand Florian déclare une
  version finie. Aucun tag de pré-version sans demande.

## 3. Décisions figées

| # | Décision | Raison |
|---|---|---|
| D1 | Branche `MD/main` depuis le tag `1.5` ; jamais fusionnée ; versions 0.X ; tags `MD-v…` | Réponses de Florian |
| D2 | Données et règles extraites des fichiers (MD par-dessus le jeu 1.20.1, règles de superposition du §2) ; aucune valeur tirée du wiki quand un fichier la donne | « Les fichiers font foi » |
| D3 | Le moteur lit toutes ses constantes de combat depuis `data/rules.json` (généré) au lieu de constantes vanilla codées en dur (table du §7.2) | MD change 84 règles de combat |
| D4 | Équipement (A) seulement : variantes **génériques datées** (`MBT_4`, `infantry_weapons_5`…), choisies par année ; leurs noms par pays (`FRA_MBT_4` → « AMX-56 Leclerc ») ne servent qu'à l'affichage. Pas de concepteur de chars, pas de modèles historiques `create_equipment_variant` | Réponse 1 de Florian |
| D5 | Exclues : unités `hq_*`, `fake_intel_unit`, zombies (`zombie*`, `zombies`), aliens (`ALN_*`), walkers (`*walker*`), artillerie spatiale (`space_artillery*`), et toute unité dont un équipement requis n'a aucune variante générique datée (HACS, CHIMERA…) | Réponse 2 de Florian |
| D6 | Doctrines, technologies, idées, bonus de pays : curseurs manuels de bataille, comme en vanilla | Réponse 3 du cadrage |
| D7 | Grille du concepteur : 5 colonnes × 5 rangées fixes (comme en vanilla : état standard sans doctrines) ; soutien régimentaire MD : 3 rangées sous chaque colonne, rangée n accessible à partir de 1, 3 puis 5 bataillons dans la colonne | `MD_defines.lua` |
| D8 | Expérience : 10 niveaux (`UNIT_EXP_LEVELS` MD, 9 seuils) ; bonus du niveau i (0 à 9) = (i − 1) × `EXPERIENCE_COMBAT_FACTOR` × 100 %, soit −5 %, 0, +5 … +40 % | Règle déduite : elle redonne exactement les −25/0/+25/+50/+75 % vanilla avec 0,25. Marquée « déduite » dans le code et le README |
| D9 | Contenu vanilla retiré de la branche : divisions du guide Paradox, templates d'exemple vanilla, tables tirées du wiki. Exemples remplacés par des divisions générées depuis `common/ai_templates/MD_generic.txt` | Contenu sans objet en MD |
| D10 | Identifiants des unités = identifiants du jeu MD (`L_Inf_Bat`…) ; noms affichés depuis la localisation | Pas d'historique de templates MD à préserver |
| D11 | Exécution en phase 3 : Opus 5.5, effort medium | Voir §9 |
| D12 | Un équipement sans année dans son fichier prend le `start_year` de la technologie qui le débloque (`enable_equipments`) ; seuls ceux sans technologie datée restent « sans année » (D5) | Décision de Florian en phase 3 (étape 1) : `Rec_tank_0…5` (blindés légers) ; la règle concorde avec 119 équipements datés |

## 4. Laissé libre à l'exécutant

- Le découpage interne des modules et des fonctions, tant que les critères
  d'acceptation sont tenus.
- Le renommage de `tools/import_vanilla.py` (ex. `tools/import_game.py`) et de
  l'extraction (`tools/sources/md_concepteur.json`).
- Les libellés et couleurs des 11 catégories de colonnes dans l'interface.
- Le choix de la liste d'années proposées, tant que chaque année où au moins
  une variante change y figure.
- Le nombre de divisions d'exemple (au moins une par rôle de `MD_generic.txt`
  exploitable).

## 5. Architecture / structure du livrable

```
tools/
  import_game.py        # extraction : jeu + mod, superposition, defines fusionnés,
                        # unités, équipements, tactiques, terrains, météo,
                        # acclimatation, traits, localisation (FR, repli EN)
  build_data.py         # data/*.json depuis l'extraction (aucune table codée à la main
                        # hors exclusions et libellés d'interface)
  sources/md_concepteur.json   # extraction versionnée (régénérable)
data/
  rules.json            # règles de combat et du concepteur (defines fusionnés)
  battalions.json  equipment.json  tactics.json  terrains.json  weather.json
  temperature.json  experience.json  leader_traits.json  countries.json
engine/
  rules.py              # chargement de rules.json (objet RULES)
  …                     # combat.py, battle.py, modifiers.py, tactics.py,
                        # composition.py, division.py lisent RULES
gui/                    # concepteur : 11 catégories, 3 rangées régimentaires,
                        # sélecteurs Année et Pays, 10 niveaux d'expérience
saves/divisions/MD/     # divisions d'exemple générées
plan-calculateur-md.md  etat-calculateur-md.md
```

## 6. Étapes

| # | Étape | Dépend de | Critère d'acceptation (« fini quand… ») |
|---|---|---|---|
| 0 | Créer `MD/main` depuis le tag `1.5`, y commiter `plan-calculateur-md.md` et `etat-calculateur-md.md` | — | `git rev-parse MD/main~1` = `0ee92bd` ; `Fable/main` inchangée ; la suite de tests passe (209) |
| 1 | Extraction jeu + mod (`tools/import_game.py --game <jeu> --mod <MD>`) : superposition du §2, defines fusionnés (deux syntaxes), unités, équipements (y compris `duplicate_archetypes`), et localisation FR→EN des unités, des équipements génériques, des noms par pays (`<TAG>_<variante>`) et des noms de pays | 0 | L'extraction contient 106 unités dont 89 hors QG, 214 équipements (ceux utilisés par les unités), `PEN_VS_AVERAGE` = 0,425, `LAND_COMBAT_STR_DICE_SIZE` = 4, `UNIT_EXP_LEVELS` à 9 seuils ; `FRA_MBT_4` → « AMX-56 Leclerc » ; un test vérifie ces valeurs |
| 2 | Règles : `data/rules.json` généré (table du §7.2), `engine/rules.py`, remplacement des constantes codées en dur ; valeurs par défaut des paramètres (`settings.py`) tirées des règles | 1 | Aucune des constantes du §7.2 ne reste en dur (vérifié par recherche dans `engine/`) ; tests : dé de PV 4, engagement 3×, part coordonnée 0,29, renfort 0,05, tactique toutes les 24 h, recon 2,5, paliers de perforation à 11 niveaux |
| 3 | Unités et équipements MD : `build_data.py` sans table `UNITS` vanilla ; exclusions D5 ; variantes génériques datées seulement (exclure les variantes du concepteur : définies dans un fichier `*tank_chassis.txt` hors archétype ou portant `module_slots`, et les variantes sans année après application de D12) ; catégories de colonne = `group` MD ; drapeau artillerie = catégorie `category_artillery` ou type `artillery` | 1 | Recalcul indépendant (script de test séparé, sans réutiliser l'extracteur) : 0 écart sur toutes les unités ; test de couverture : toute unité terrestre MD présente hors D5 ; `data/battalions.json` et `equipment.json` = sortie de `build_data.py` (test) |
| 4 | Concepteur MD : 11 catégories de colonnes, une seule par colonne ; soutien régimentaire 3 rangées (seuils 1/3/5, `allowed_battalion_groups`) ; perforation 42,5 % du max ; exclusions `same_support_type` ; `battalion_mult` ; vitesse avec `affects_speed` | 2, 3 | Tests : colonne mélangée refusée ; une compagnie régimentaire de rangée 2 refusée sous une colonne de 2 bataillons et acceptée à 3 ; perforation d'un exemple calculée à la main avec 0,425 |
| 5 | Équipement par année + noms par pays : sélecteur Année (années où une variante change, de 1965 à 2075), sélecteur Pays (optionnel, « générique » par défaut) ; info-bulles et aperçu affichent le nom de la variante (« Chars : AMX-56 Leclerc (CCP 1995) ») ; template : clés `Equipement` (année) et `Pays` | 3, 4 | Tests : `MBT_4` retenu pour 1995 à 2014, `MBT_5` en 2015 ; nom FRA affiché ; aller-retour de sauvegarde des deux clés |
| 6 | Tactiques MD : extraction de `combat_tactics.txt` vers le schéma de `data/tactics.json` (table du §7.3), 9 phases | 1 | 95 tactiques chargées ; chaque condition traduite ou, à défaut, listée dans le README avec son traitement ; une bataille de 200 tours passe par au moins 3 phases différentes (graine fixe) |
| 7 | Terrains, météo, acclimatation, traits de généraux, expérience depuis les fichiers MD (table du §7.4) | 1 | Plaine : largeur 144, +72 par direction ; 10 niveaux d'expérience avec les bonus de D8 ; traits lus de `common/unit_leader/01_army_leader_traits.txt` ; tests sur ces valeurs |
| 8 | Retrait du contenu vanilla (D9) et divisions d'exemple générées depuis `MD_generic.txt` (rôles hors zombies et « god of war », conditions `enable` ignorées) | 3, 4, 5 | Plus aucun fichier du guide Paradox ni template vanilla ; au moins une division par rôle exploitable ; chaque exemple passe `validate_grid` et redonne ses stats enregistrées |
| 9 | Interface : palette par catégorie MD, 3 rangées régimentaires, sélecteurs Année/Pays, 10 niveaux d'expérience, tactiques MD ; titre « Simulateur de bataille HOI4 — Millennium Dawn 0.1 » | 4, 5, 6, 7 | Captures hors écran du concepteur et de la fenêtre de bataille sans texte tronqué ; chaque template d'exemple se charge sans avertissement |
| 10 | Vérification finale : suite de tests, batailles avec chaque template, lancement réel de l'application | 0–9 | Tous les tests passent ; une bataille par template sans erreur ; `Lancer le calculateur.bat` ouvre la fenêtre |
| 11 | Documentation : README de la branche (sources, version MD, règles déduites, approximations, commandes de régénération), version 0.1, état du projet à jour | 10 | Le README ne mentionne plus de données vanilla du wiki ; l'état liste toutes les étapes cochées |

Ordre : 0 → 1 → (2, 3, 6, 7 dans n'importe quel ordre) → 4 → 5 → 8 → 9 → 10 → 11.
Commit sur `MD/main` à la fin de chaque étape vérifiée ; jamais de push, de
fusion ni de tag sans demande de Florian.

## 7. Formats exacts et exemples

### 7.1 Extraits des fichiers MD

```
NDefines.NMilitary.PEN_VS_AVERAGE = 0.425 -- 0.4 Increase pen avaiable to units
```
```
L_Inf_Bat : group = infantry, combat_width = 3, max_strength = 20,
            max_organisation = 46, need = { infantry_weapons_type = 200,
            L_AT_Equipment = 20, AA_Equipment = 20, cnc_equipment_type = 20 },
            transport = cnc_equipment_type
```
```
equipment_l_french.yml :  MBT_4: "CCP 1995"   FRA_MBT_4: "AMX-56 Leclerc"
```
Les fichiers de localisation sont en UTF-8 avec BOM, au format
` clé:0 "texte"` (le numéro après `:` est facultatif ; ignorer les
commentaires `#` hors guillemets).

### 7.2 Règles lues depuis `data/rules.json`

| Define (`NMilitary` sauf mention) | Vanilla | MD | Utilisé par |
|---|---|---|---|
| `PIERCING_THRESHOLDS` / `PIERCING_THRESHOLD_DAMAGE_VALUES` | 4 paliers | 11 paliers (1,00…0,00 / 1,00…0,50) | `modifiers.armor_piercing_factor` : premier seuil ≤ perforation/blindage → valeur |
| `LAND_COMBAT_STR_DICE_SIZE` / `ORG_DICE_SIZE` | 2 / 4 | 4 / 4 | dés de dégâts (`combat.py`) |
| `LAND_COMBAT_STR_ARMOR_ON_SOFT_DICE_SIZE` / `ORG_…` | 2 / 6 | 3 / 6 | dés quand le blindage de l'attaquant n'est pas percé par la cible (remplacent les dés de base) |
| `LAND_COMBAT_STR_DAMAGE_MODIFIER` / `ORG_…` | 0,06 / 0,053 | 0,06 / 0,053 | défauts de `hp_damage_coef` / `org_damage_coef` |
| `LAND_COMBAT_STR_ARMOR_DEFLECTION_FACTOR` / `ORG_…` | 0,5 / 0,5 | 0,5 / 0,3 | voir piège P2 |
| `SOFT_ATTACK_TARGETING_FACTOR` / `HARD_…` | 1,0 / 1,2 | 1,0 / 1,4 | choix de la cible prioritaire |
| `ENGAGEMENT_WIDTH_PER_WIDTH` | 2,0 | 3,0 | largeur d'engagement |
| `DAMAGE_SPLIT_ON_FIRST_TARGET` | 0,35 | 0,29 | part coordonnée de base |
| `REINFORCE_CHANCE` | 0,02 | 0,05 | défaut de `reinforce_chance` |
| `TACTIC_SWAP_FREQUENCEY` | 12 | 24 | défaut de `tactic_reselect_interval` |
| `RECON_SKILL_IMPACT` | 5 | 2,5 | bonus d'initiative de recon |
| `COMBAT_STACKING_START` / `_EXTRA` / `_PENALTY` | 5 / 3 / −0,02 | vanilla | `battle.py` |
| `COMBAT_OVER_WIDTH_PENALTY` / `_MAX` | −1 / −0,33 | vanilla | `battle.py` |
| `LAND_COMBAT_FORT_DAMAGE_CHANCE` / `LAND_COMBAT_COLLATERAL_FORT_FACTOR` | 5 / 0,005 | 15 / 0,07 | érosion des forts |
| `DIG_IN_FACTOR` / `UNIT_DIGIN_CAP` | 0,02 / 5 | 0,02 / 10 | retranchement |
| `COMBAT_MINIMUM_TIME` | 4 | 6 | aucune fin de bataille avant N heures |
| `EXPERIENCE_COMBAT_FACTOR` / `UNIT_EXP_LEVELS` | 0,25 / 4 seuils | 0,05 / 9 seuils | expérience (D8) |
| `ARMOR_VS_AVERAGE` / `PEN_VS_AVERAGE` | 0,4 / 0,4 | 0,4 / 0,425 | `composition.py` |
| `MAX_DIVISION_BRIGADE_WIDTH` / `_HEIGHT`, `MAX_DIVISION_SUPPORT_HEIGHT` | 5 / 5 / 5 | vanilla | grille |
| `MAX_REGIMENTAL_SUPPORT_WIDTH` / `_HEIGHT`, `REGIMENTAL_SUPPORT_REQUIRED_BATTALIONS` | 5 / 1 / {3} | 5 / 3 / {1,3,5} | soutien régimentaire |
| `FUEL_CAPACITY_DEFAULT_HOURS` | 96 | vanilla | carburant |

Règle générale : toute autre constante du moteur qui a un define dans les
fichiers est lue depuis les règles ; celles qui n'en ont pas (pénalité de nuit,
ravitaillement…) restent telles quelles et sont listées dans le README.

### 7.3 Traduction des tactiques (`combat_tactics.txt` → `tactics.json`)

| Fichier | `tactics.json` |
|---|---|
| nom `tactic_x` | `name` (libellé : localisation, sinon identifiant sans `tactic_`) |
| `is_attacker = yes/no` | `side` |
| `trigger.phase = <p>` (`no` = phase de reconnaissance) | `phase` |
| `phase = <p>` (hors trigger) | `begins_phase` |
| `base.factor` + `modifier { add, has_trait / is_fighting_in_terrain }` | `weight` + `weight_rules` |
| `attacker` / `defender` | `attacker_damage` / `defender_damage` |
| `combat_width` / `attacker_movement_speed` | `width` / `movement` |
| `countered_by` | `countered_by` |
| `skill`, `skill_advantage`, `has_trait`, `hardness`, `frontage_full`, `has_reserves`, `is_fighting_in_terrain`, `OR`, `AND` | conditions existantes de `engine/tactics.py` (`skill_gt`, `skill_advantage_gt`, `trait`, `hardness_gt`, `terrain`, `frontage_full`, `reserves_available`), à étendre pour `OR`/`AND` |
| `has_combat_modifier` (2 tactiques) | condition toujours fausse (tactique jamais choisie), signalée dans le README |

### 7.4 Autres tables

| Donnée | Fichier MD | Champs |
|---|---|---|
| Terrains | `common/terrain/00_terrain.txt` | `combat_width` → `combat_width` ; `combat_support_width` → `extra_width_per_direction` ; `movement_cost`, attrition et modificateurs présents |
| Météo | `common/weather.txt` | conditions et leurs modificateurs de combat ; transitions conservées si le fichier n'en donne pas |
| Températures | `common/acclimatation.txt` | paliers et effets |
| Traits | `common/unit_leader/01_army_leader_traits.txt` | traits de généraux utilisés par les tactiques et leurs effets de combat |
| Expérience | defines (D8) ; noms des niveaux depuis la localisation si présents, sinon « Niveau 1 » à « Niveau 10 » | 10 niveaux |
| Pays | localisation `TAG: "nom"` des pays qui ont au moins un nom de variante | sélecteur Pays |

## 8. Pièges connus et risques

| Risque / piège | Parade |
|---|---|
| P1. MD est prévu pour le jeu 1.19, le jeu installé est en 1.20.1 | C'est la combinaison jouée : on prend les fichiers 1.20.1 pour tout ce que MD ne surcharge pas, et le README le dit |
| P2. Sens exact des facteurs de déflexion du blindage (`…_ARMOR_DEFLECTION_FACTOR`) | Chercher leur usage dans le wiki *Land battle* actuel. S'il est documenté, l'appliquer et le tester ; sinon ne pas l'appliquer, le signaler à Florian et le noter dans le README |
| P3. Bonus d'expérience déduit (D8) | Code et README le marquent « règle déduite » ; un test vérifie qu'elle redonne les valeurs vanilla avec 0,25 |
| P4. Variantes du concepteur mêlées aux génériques (`medium_tank_chassis_0…` dans `MD_tank_chassis.txt`) | Règle d'exclusion de l'étape 3 ; test : aucune variante retenue ne vient du concepteur |
| P5. `transport = cnc_equipment_type` (matériel de commandement comme transport) et équipements sans vitesse | `engine/equipment.compute` gère un transport absent de `need` ; ajouter un test sur `L_Inf_Bat` |
| P6. Conditions de tactiques non modélisées | Table §7.3 ; tout cas non couvert est listé, jamais ignoré en silence |
| P7. Localisation : BOM, numéros de version, guillemets échappés, clés en double | Lecteur dédié testé ; en cas de doublon, le dernier fichier lu l'emporte (ordre alphabétique, comme le jeu) |
| P8. Une étape du plan contredite par les fichiers | S'arrêter et le signaler à Florian ; un problème de structure renvoie en phase 2 |

## 9. Modèle d'exécution

**Opus 5.5, effort medium.** Plusieurs critères du choix d'Opus sont vrais :
l'exécution est longue et agentique, touche de nombreux fichiers d'un code
existant (moteur, concepteur, interface, outils, tests), et garde des zones de
jugement (traduction des tactiques, piège P2).

## 10. Hors périmètre

- Concepteur de chars et modèles historiques par pays (`create_equipment_variant`).
- Aviation, marine, missiles, carte, production, ravitaillement réel.
- Doctrines, technologies, idées et bonus de pays autrement qu'en curseurs manuels.
- Unités exclues (D5) et quartiers généraux d'armée.
- Tout report de modifications entre `Fable/main` et `MD/main`.

## Consigne à l'exécutant

Suivre les étapes dans l'ordre et vérifier chaque critère d'acceptation. En cas
d'étape impossible, ambiguë ou contredite par la réalité, **s'arrêter et le
signaler plutôt qu'improviser**.
