# État du projet — Calculateur HOI4 pour Millennium Dawn

Slug : calculateur-md · Mis à jour : 2026-12-26 · Statut : version 0.2, en attente des retours d'usage

## Version 0.2 (2026-12-26, Opus 5.6)
- Moteur aligné sur la version vanilla `HOI/main` (report du contenu, sans fusion des branches), constantes lues dans les fichiers de MD 2.0.3 et du jeu 1.20.2.1.
- Ajoutés : batailles aériennes, batailles navales, avions dans les deux, concepteurs d'avions et de navires, doctrines complètes, traits du mod, préparation, carburant, pertes, année du matériel libre.
- Corrigé : compétence d'un général à 4 % par point (2,5 % auparavant).
- Le hors-périmètre « aviation, marine » ci-dessous n'est plus d'actualité (demande de Florian). Reste exclu : le concepteur de chars.
- Interprétations à vérifier en jeu : voir README, « Choix d'interprétation ».

## Reprise (historique)
- Phase en cours : 4 Peaufinage (points 1 à 5 faits le 2026-12-05 ; reste le point 6, retours d'usage de Florian)
- Modèle conseillé : Sonnet 5.5, effort low à medium
- Branche de travail : `MD/main` (créée le 2026-12-04, commit `cfea910`) · base : tag `1.5` (`0ee92bd`, tête de `Fable/main`) · version en cours : 0.1 (aucun tag)
- Prochaine action exacte : sur la branche `MD/main`, traiter les retours d'usage de Florian (point 6). Si aucun retour, la phase 4 est terminée : Florian décide du tag `MD-v1`. Commit par point, jamais de push, fusion ni tag sans demande.
- Pour reprendre : nouvelle conversation sur Sonnet 5.5 → `/planification` → joindre ce fichier (+ `plan-calculateur-md.md`).
- Ces deux fichiers sont versionnés sur `MD/main` (absents de `Fable/main`).

## Récapitulatif de cadrage (validé le 2026-12-04)
- **Objectif** : une version du calculateur de bataille qui respecte exactement les mécaniques de Millennium Dawn (MD).
- **Livrable** : l'application complète (moteur, concepteur, interface) sur la branche `MD/main`, version parallèle de `Fable/main`, « comme un mod » : jamais fusionnée, dans aucun sens. Tags `MD-v1`… à la décision de Florian.
- **Version cible** : MD 2.0.3 installé (Workshop 2777392649, `supported_version` 1.19.*), sur le jeu installé HOI4 1.20.1.
- **Sources** : fichiers du jeu et du mod, wiki en complément ; en cas de conflit, **les fichiers font foi**.
- **Équipement** : variantes génériques datées, avec leurs noms par pays (option A) ; pas de concepteur de chars ni de modèles historiques.
- **Mécaniques hors combat** (doctrines, technologies, idées, bonus de pays) : comme pour vanilla, en curseurs manuels de bataille.
- **Environnement** : Claude Code, dépôt `HOI4_Calculator`, Python 3.12 + PySide6, `.venv`.
- **Critères de réussite** (proposés) : données et règles recalculées depuis les fichiers MD, vérifiées par un recalcul indépendant et par des tests ; toutes les unités terrestres MD couvertes hors exclusions motivées ; l'application se lance et joue des batailles MD.
- **Hors périmètre** : aviation, marine, carte, production, quartiers généraux d'armée, concepteur de chars, unités particulières (zombies, aliens, walkers, variantes sans année, artillerie spatiale).

## Inventaire des ressources (vérifié le 2026-12-04)
| Ressource | Où | Utilité |
|---|---|---|
| Mod MD 2.0.3 | `F:/SteamLibrary/steamapps/workshop/content/394360/2777392649` | unités, équipements, règles, tactiques, terrains, météo, traits, noms |
| Jeu HOI4 1.20.1 | `F:/SteamLibrary/steamapps/common/Hearts of Iron IV` | valeurs par défaut des règles que MD ne surcharge pas |
| Traduction FR de MD | Workshop 3475913955 (+ dossier `localisation/french` du mod) | noms français (unités, variantes : « AMX-56 Leclerc ») |
| Wiki MD | millenniumdawn.github.io | aucune page sur le combat terrestre : les fichiers sont la seule source |
| Wiki HOI4 | hoi4.paradoxwikis.com | formules du moteur de combat (MD ne change que des paramètres) |
| Code existant | tag `1.5` : `tools/import_vanilla.py`, `tools/build_data.py`, `engine/equipment.py` | l'extracteur lit déjà MD : 89 unités hors QG, 605 équipements, aucun équipement requis manquant |

Constats clés :
- MD **remplace** `common/units`, `equipment`, `technologies`, `doctrines`, `unit_leader`, `history/units` (`replace_path`), et a ses propres `combat_tactics.txt`, `terrain/00_terrain.txt`, `weather.txt`, `acclimatation.txt`.
- `MD_defines.lua` surcharge 896 valeurs, dont 84 de `NMilitary` utiles au combat : paliers de perforation (11 niveaux, de 1,00 à 0,50), dé de PV 4 (vanilla 2), `PEN_VS_AVERAGE` 0,425, `HARD_ATTACK_TARGETING_FACTOR` 1,4, largeur d'engagement 3× (vanilla 2×), part coordonnée 0,29 (vanilla 0,35), renforts 0,05 (vanilla 0,02), tactiques toutes les 24 h (vanilla 12), recon 2,5 (vanilla 5), grille de 3 rangées minimum, soutien régimentaire 3 rangées (seuils de 1, 3 et 5 bataillons). La syntaxe est `NDefines.NMilitary.X = …` (l'extracteur actuel ne lit que la syntaxe vanilla).
- Le moteur actuel code ces valeurs en dur (`combat.py`, `battle.py`, `tactics.py`, `modifiers.py`) : elles devront venir des règles extraites.
- Colonnes MD : infantry, special_forces, marine_infantry, mobile, airborne_infantry, light_bat, armor, militia, airmobile, combat_support, support (11 catégories, contre 7 en vanilla).
- Équipements génériques datés de 1965 à 2075 (`infantry_weapons_1…12`, `MBT_1…8`, `APC_…`, `IFV_…`…) : le modèle « variante par année » de la branche vanilla s'applique.
- Variantes nommées : (1) noms par pays des équipements génériques dans la localisation (`USA_MBT_4: "M1A2 Abrams"`, 1 505 noms d'armes, 215 de chars) ; (2) modèles historiques par pays créés dans `history/countries` (`create_equipment_variant`, châssis + modules de `MD_tank_modules.txt`).
- Tactiques MD : 95 (vanilla 56), 9 phases ; conditions déjà gérées par le moteur (phase, compétence, trait, terrain, dureté, front plein, réserves), sauf `has_combat_modifier` (2 tactiques).
- Unités particulières : zombies, aliens (`ALN_*`), « walkers », variantes sans année (HACS, CHIMERA, GNSS), artillerie spatiale.

## Pistes évoquées (non retenues comme décisions)
- Faire lire au moteur un « jeu de règles » (defines extraits) plutôt que des constantes, pour que les corrections du moteur de `Fable/main` restent faciles à reporter.
- Générer des divisions d'exemple depuis `common/ai_templates` de MD (à la place du guide Paradox vanilla).

## Plan
`plan-calculateur-md.md`, version 1.2 (v1 validée le 2026-12-04 ; D12 ajoutée sur décision de Florian ; v1.2 : critère de l'étape 1 corrigé à 214 équipements, le 2026-12-05).

## Avancement de l'exécution
- [x] Étape 0 — Créer `MD/main` depuis le tag `1.5`, commiter plan et état
- [x] Étape 1 — Extraction jeu + mod (`tools/import_game.py`)
- [x] Étape 2 — Règles : `data/rules.json`, `engine/rules.py`
- [x] Étape 3 — Unités et équipements MD (`build_data.py`)
- [x] Étape 4 — Concepteur MD (catégories, soutien régimentaire, perforation 0,425)
- [x] Étape 5 — Équipement par année + noms par pays
- [x] Étape 6 — Tactiques MD
- [x] Étape 7 — Terrains, météo, acclimatation, traits, expérience
- [x] Étape 8 — Retrait du contenu vanilla, divisions d'exemple MD
- [x] Étape 9 — Interface
- [x] Étape 10 — Vérification finale
- [x] Étape 11 — Documentation, version 0.1

## Fichiers produits
| Fichier | Rôle | Statut |
|---|---|---|
| `etat-calculateur-md.md` | état du projet | à jour |
| `plan-calculateur-md.md` | plan v1.2 | validé |
| `tools/import_game.py`, `tools/build_data.py` | extraction et construction des données MD | fait |
| `data/*.json` | données MD générées | fait |
| `engine/rules.py` et moteur | règles lues dans les defines | fait |
| `persistence/examples.py`, `saves/divisions/MD/` | 30 divisions d'exemple | fait |
| `tests/test_md_extraction.py`, `test_md_audit.py` et tests adaptés | 217 tests | passent |
| `README.md` | documentation de la branche | fait |

## Écarts au plan et remontées
- Étape 1 : l'extraction relève aussi l'année de la technologie qui débloque chaque équipement (`tech_years`). Six variantes génériques n'ont pas d'année dans leur fichier (`Rec_tank_0…5`, chars de reconnaissance) ; décision de Florian : les dater par la technologie qui les débloque (plan v1.1, D12).
- Étape 6 : 33 tactiques MD sont `active = no` (débloquées par une doctrine). Décision de Florian : choix des doctrines par camp, comme dans le jeu (grande doctrine terrestre, théorie opérationnelle, doctrine dédiée), lues dans `common/doctrines` ; 3 tactiques écartées car aucune doctrine ne les débloque (2 de scénario spécial, 1 jamais).
- Étape 6 : les phases d'une tactique peuvent être listées dans un OU (`tactic_tactical_withdrawal`) ; conversion corrigée.
- Étape 7 : météo et températures lues dans `common/modifiers/00_static_modifiers.txt` (version MD) ; terrains MD avec bonus de défense (`units.defence`) et nouveau terrain `supercity`.
- Étape 4 : certaines compagnies MD ont une largeur de combat ; elle compte dans la division (sauf soutiens régimentaires).
- Règles MD lues en plus de la table du plan (règle générale §7.2) : chances de toucher (20 % / 70 %), nuit −80 %, fort −7,5 %/niveau, rivières −20/−40 %, parachutage −15 % pendant 12 h, débarquement −35 %, encerclement −30 %.
- Facteurs de déflexion du blindage (P2) : usage non documenté dans le wiki, non appliqués.

## Écarts de modèle assumés
- Aucun.

## Relecture de conformité (2026-12-05, Opus 5.5)
Conforme au plan v1.1, aucun écart structurel. Écarts mineurs relevés, à traiter en peaufinage.

## Peaufinage
Fait le 2026-12-05 (Sonnet 5.5), un commit par point (`f149d72`, `d1ab05d`, `e9d95f5`, `f59fd25`) :
1. [x] Test de l'étape 6 : « Armor division » (4 divisions, `thunder_run`) contre « L inf brigade » (16 divisions, `static_defense`), forêt, graine 12345 → 200 tours, phases `default`, `main`, `thunder_run`. Une seule division de chaque côté finit en 18 tours : l'effectif a été augmenté pour que la bataille dure.
2. [x] Test sur `data/leader_traits.json` (« Attaquant agressif » présent, traits uniques, source `common/unit_leader`).
3. [x] Plan v1.2 : l'extraction garde 214 équipements (605 avant filtrage).
4. [x] Options vanilla retirées de `SideParams` ; les anciennes sauvegardes se chargent (clés ignorées, test ajouté). La condition `flag` des tactiques reste, mais aucune tactique MD ne l'utilise. Le test du drapeau `is_japan` est devenu un test « drapeau absent = faux ».
5. [x] Rien à faire (commits groupés).
6. [x] Retours d'usage de Florian (`retours-usage-md.md`), traités en 0.2.

## Questions ouvertes
- Aucune. Réponses du 2026-12-04 : (1) variantes génériques nommées par pays seulement (A) ; (2) unités particulières exclues ; (3) les deux versions vivent séparément, sans report ; (4) tags `MD-v1`.
