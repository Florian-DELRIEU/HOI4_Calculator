"""Cumul des modificateurs de combat (CDC §8.5).

Tous les modificateurs se cumulent **multiplicativement** : chaque entrée
est un pourcentage relatif (ex. −15 pour −15 %) et le facteur final vaut
``max(prod(1 + p/100), 0.01)`` — plancher à 1 %, jamais négatif ni nul.

Chaque fonction renvoie ``(facteur, détail)`` où ``détail`` est la liste
``[(libellé, pourcentage), …]`` utilisée par les logs et les tooltips.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from engine import air, army
from engine import effects as fx
from engine.defines import MILITARY
from engine.rules import RULES

if TYPE_CHECKING:  # imports uniquement pour l'annotation, pas à l'exécution
    from engine.battle import Battle, Camp
    from engine.division import Division

MIN_FACTOR = 0.01

# Pénalités maximales de pénurie de ravitaillement (§8.5)
SUPPLY_ATTACK_MAX = {side: 100.0 * MILITARY[f"COMBAT_SUPPLY_LACK_{side.upper()}_ATTACK"]
                     for side in ("attacker", "defender")}
SUPPLY_DEFENSE_MAX = {side: 100.0 * MILITARY[f"COMBAT_SUPPLY_LACK_{side.upper()}_DEFEND"]
                      for side in ("attacker", "defender")}

# Pénalités et bonus lus dans les règles (defines du jeu et du mod), en %.
NIGHT_PENALTY = 100.0 * RULES.night_penalty
ENCIRCLEMENT_PENALTY = 100.0 * RULES.encircled_penalty
PARADROP_PENALTY = 100.0 * RULES.paradrop_penalty
NAVAL_INVASION_PENALTY = 100.0 * RULES.amphibious_penalty
FORT_PENALTY_PER_LEVEL = 100.0 * RULES.fort_penalty_per_level
ENTRENCHMENT_PER_POINT = 100.0 * RULES.dig_in_factor
SMALL_RIVER_PENALTY = 100.0 * RULES.river_small
LARGE_RIVER_PENALTY = 100.0 * RULES.river_large
FIELD_MARSHAL_RATIO = MILITARY["FIELD_MARSHAL_ARMY_BONUS_RATIO"]
MULTIPLE_COMBATS_PENALTY = 100.0 * MILITARY["MULTIPLE_COMBATS_PENALTY"]
AA_MAX_REDUCTION = MILITARY["ENEMY_AIR_SUPERIORITY_DEFENSE"]
AA_STEEPNESS = MILITARY["ENEMY_AIR_SUPERIORITY_DEFENSE_STEEPNESS"]


def anti_air_reduction(air_attack: float) -> float:
    """Part du malus de supériorité aérienne annulée par la DCA de la
    division : a × x / (x + b), avec x = attaque aérienne ^ 1,5."""
    x = max(air_attack, 0.0) ** 1.5
    return AA_MAX_REDUCTION * x / (x + AA_STEEPNESS)


def combine(entries: list[tuple[str, float]]) -> float:
    """Cumul multiplicatif d'une liste de pourcentages, plancher 1 %."""
    factor = 1.0
    for _, pct in entries:
        # borné à −100 % : deux facteurs négatifs ne doivent pas s'annuler
        factor *= 1.0 + max(pct, -100.0) / 100.0
    return max(factor, MIN_FACTOR)


def _common_entries(division: "Division", camp: "Camp", battle: "Battle",
                    is_attack_stat: bool) -> list[tuple[str, float]]:
    """Modificateurs communs aux deux camps."""
    entries: list[tuple[str, float]] = []
    side = "attacker" if camp.is_attacker else "defender"
    sp = battle.params.attacker if camp.is_attacker else battle.params.defender

    # Expérience de la division
    if division.experience_bonus:
        entries.append((f"Expérience ({division.experience})", division.experience_bonus))

    # Compétences du commandant et du maréchal (tables du mod)
    skill = army.leader_bonus(camp.leader, camp.effects, fx.CORPS, is_attack_stat)
    if skill:
        entries.append(("Compétence du commandant", skill))
    marshal = camp.field_marshal
    skill = army.leader_bonus(marshal, camp.effects, fx.MARSHAL, is_attack_stat)
    if skill:
        entries.append(("Compétence du maréchal", skill * FIELD_MARSHAL_RATIO))

    # Traits et doctrines : bonus généraux, puis selon la composition
    effects = camp.effects
    names = (("offence", "army_attack_factor") if is_attack_stat
             else ("defence", "army_defence_factor"))
    if effects.mod(*names):
        entries.append(("Traits et doctrines", effects.mod(*names) * 100))
    if not is_attack_stat and camp.is_attacker and effects.mod("breakthrough_factor"):
        entries.append(("Traits : percée", effects.mod("breakthrough_factor") * 100))
    kind = "attack" if is_attack_stat else "defence"
    if sp.on_core and effects.mod(f"army_core_{kind}_factor"):
        entries.append(("Doctrine : territoire national",
                        effects.mod(f"army_core_{kind}_factor") * 100))
    typed = army.type_bonus(division, effects, kind)
    if typed:
        entries.append(("Traits et doctrines (type d'unités)", round(typed * 100, 4)))

    if sp.multiple_combats or division.multiple_combats:
        entries.append(("Plusieurs combats", MULTIPLE_COMBATS_PENALTY))

    # Ravitaillement
    if sp.supply_shortage > 0:
        max_pen = SUPPLY_ATTACK_MAX[side] if is_attack_stat else SUPPLY_DEFENSE_MAX[side]
        relief = effects.mod("supply_combat_penalties_on_core_factor") if sp.on_core else 0.0
        entries.append(("Manque de ravitaillement",
                        round(max_pen * sp.supply_shortage * max(1 + relief, 0.0), 4)))

    # Capacités de leader activées (§5)
    for ability, _rounds_left in camp.active_abilities:
        bonus = ability.attack_bonus if is_attack_stat else ability.defense_bonus
        if bonus:
            entries.append((f"Capacité : {ability.name}", bonus))

    # Renseignement et bonus de nation
    if is_attack_stat:
        if sp.intel_advantage:
            entries.append(("Avantage de renseignement", sp.intel_advantage * 100))
        if sp.nation_attack_bonus:
            entries.append(("Bonus de nation", sp.nation_attack_bonus * 100))
    else:
        if sp.nation_defense_bonus:
            entries.append(("Bonus de nation", sp.nation_defense_bonus * 100))

    # Navires ennemis au large : attaque et défense
    enemy_side = battle.params.defender if camp.is_attacker else battle.params.attacker
    enemy_effects = battle.enemy_of(camp).effects
    shelling = army.shore_bombardment(enemy_side, enemy_effects)
    if shelling:
        entries.append(("Bombardement côtier", round(-shelling * 100, 4)))

    # Appui aérien : attaque et défense/percée
    # (calculé d'après les avions engagés, sinon curseur manuel)
    support = (air.support_bonus(battle, camp) if sp.cas_planes
               else sp.air_support_bonus) * (1 + effects.mod("air_cas_present_factor"))
    if support:
        entries.append(("Soutien aérien", support * 100))

    return entries


def _adjuster(division: "Division", camp: "Camp", terrain: str, key: str) -> float:
    """Ajustement propre aux unités de la division, en % (moyenne des
    bataillons de ligne + somme des compagnies ; nul en mode manuel), plus les
    traits du commandement."""
    return (division.terrain.get(terrain, {}).get(key, 0.0)
            + camp.effects.terrain(terrain).get(key, 0.0)) * 100


def _add_adjusted(entries: list, label: str, base: float, adjust: float,
                  capped: bool = False) -> None:
    """Ajoute ``base`` + ``adjust`` (cumul additif). ``capped`` : les unités
    peuvent annuler le malus mais pas le transformer en bonus."""
    total = base + adjust
    if capped:
        total = min(total, 0.0)
    if total:
        entries.append((f"{label}, unités comprises" if adjust else label,
                        round(total, 4)))


def _add_assault_entries(entries: list, division: "Division", camp: "Camp",
                         battle: "Battle", fort_key: str, river_key: str) -> None:
    """Terrain, rivière, débarquement et fort subis par l'attaquant.
    ``fort_key``/``river_key`` : « attack » pour les attaques, « defence »
    pour la percée."""
    p, effects = battle.params, camp.effects
    rough = 1 - effects.mod("terrain_penalty_reduction")
    _add_adjusted(entries, f"Terrain ({p.terrain.nom})",
                  p.terrain.attack_modifier * 100
                  * (rough if p.terrain.attack_modifier < 0 else 1),
                  _adjuster(division, camp, p.terrain_id, "attack"))
    if p.large_river or p.small_river:
        label, base = (("Grande rivière", LARGE_RIVER_PENALTY) if p.large_river
                       else ("Petite rivière", SMALL_RIVER_PENALTY))
        _add_adjusted(entries, label, base, _adjuster(division, camp, "river", river_key))
    if p.naval_invasion:
        _add_adjusted(entries, "Débarquement amphibie",
                      NAVAL_INVASION_PENALTY * (1 + effects.mod("naval_invasion_penalty")),
                      _adjuster(division, camp, "amphibious", "attack"), capped=True)
        if p.naval_invasion_advanced:
            attack, breakthrough = battle.invasion_factors
            factor = attack if fort_key == "attack" else breakthrough
            if factor != 1.0:
                entries.append(("Avancée du débarquement",
                                round((factor - 1.0) * 100, 4)))
    if p.effective_fort_level:
        _add_adjusted(entries, f"Fort niveau {p.effective_fort_level}",
                      FORT_PENALTY_PER_LEVEL * p.effective_fort_level
                      * (1 + battle.enemy_of(camp).effects.mod(
                          "land_bunker_effectiveness_factor")),
                      _adjuster(division, camp, "fort", fort_key),
                      capped=fort_key == "attack")


def _add_planning(entries: list, battle: "Battle") -> None:
    """Planification de l'attaquant : attaque et percée."""
    if battle.planning_bonus:
        entries.append(("Bonus de planification", round(battle.planning_bonus * 100, 4)))


def _add_entrenchment(entries: list, division: "Division", battle: "Battle") -> None:
    """Retranchement du défenseur (DIG_IN_FACTOR par point) : attaque et défense."""
    points = battle.entrenchment_of(division)
    if points:
        entries.append(("Retranchement", round(ENTRENCHMENT_PER_POINT * points, 4)))


def _add_encirclement(entries: list, camp: "Camp", battle: "Battle") -> None:
    if battle.params.encirclement:
        entries.append(("Encerclement", ENCIRCLEMENT_PENALTY
                        * (1 + camp.effects.mod("pocket_penalty"))))


def attack_entries(division: "Division", camp: "Camp", battle: "Battle") -> list[tuple[str, float]]:
    """Modificateurs appliqués aux stats d'attaque (soft/hard attack)."""
    p = battle.params
    sp = p.attacker if camp.is_attacker else p.defender
    entries = _common_entries(division, camp, battle, is_attack_stat=True)

    # Nuit : les deux camps, atténuable
    if p.is_night:
        night = (NIGHT_PENALTY * (1.0 - sp.night_attack_bonus)
                 + camp.effects.mod("land_night_attack") * 100)
        if night < 0:
            entries.append(("Nuit", night))

    # Météo (attaque)
    if p.weather.attack:
        entries.append((f"Météo ({p.weather.nom})", p.weather.attack * 100))

    # Température (modificateurs statiques du jeu)
    if p.temperature.attack:
        entries.append((f"Température ({p.temperature.nom})", p.temperature.attack * 100))

    if camp.is_attacker:
        _add_assault_entries(entries, division, camp, battle, fort_key="attack",
                             river_key="attack")
        _add_planning(entries, battle)
    else:
        _add_adjusted(entries, f"Terrain ({p.terrain.nom})", 0.0,
                      _adjuster(division, camp, p.terrain_id, "defence"))
        _add_entrenchment(entries, division, battle)
        _add_encirclement(entries, camp, battle)

    # Parachutage récent (PARADROP_PENALTY pendant PARADROP_HOURS)
    if division.paradropped_rounds_left > 0:
        entries.append(("Parachutage récent", PARADROP_PENALTY))

    # Pénalités de largeur / empilement du camp
    if camp.width_penalty:
        entries.append(("Dépassement de largeur", camp.width_penalty))
    if camp.stacking_penalty:
        entries.append(("Empilement", camp.stacking_penalty))

    return entries


def defense_entries(division: "Division", camp: "Camp", battle: "Battle") -> list[tuple[str, float]]:
    """Modificateurs appliqués à la stat défensive : ``defense`` pour le
    défenseur, ``breakthrough`` (percée) pour l'attaquant."""
    p = battle.params
    entries = _common_entries(division, camp, battle, is_attack_stat=False)

    # Supériorité aérienne ennemie : défense et percée, atténuée par le terrain
    sp = p.attacker if camp.is_attacker else p.defender
    if sp.enemy_air_superiority > 0:
        doctrine = (1 + battle.enemy_of(camp).effects.mod("army_bonus_air_superiority_factor")
                    + camp.effects.mod("enemy_army_bonus_air_superiority_factor",
                                       "air_superiority_bonus_in_combat"))
        pen = (sp.enemy_air_superiority * (1.0 - p.terrain.enemy_air_mitigation)
               * (1.0 - anti_air_reduction(division.stats.air_attack)) * max(doctrine, 0.0))
        entries.append(("Supériorité aérienne ennemie", -pen * 100))

    if camp.is_attacker:
        # La percée de l'attaquant subit terrain, rivières, fort, météo (§7.1, §7.2)
        _add_assault_entries(entries, division, camp, battle, fort_key="defence",
                             river_key="defence")
        _add_planning(entries, battle)
        if p.weather.breakthrough:
            entries.append((f"Météo ({p.weather.nom})", p.weather.breakthrough * 100))
        if p.temperature.breakthrough:
            entries.append((f"Température ({p.temperature.nom})",
                            p.temperature.breakthrough * 100))
    else:
        _add_adjusted(entries, f"Terrain ({p.terrain.nom})", p.terrain.defense_modifier * 100,
                      _adjuster(division, camp, p.terrain_id, "defence"))
        if p.effective_fort_level:
            _add_adjusted(entries, "Défense du fort", 0.0,
                          _adjuster(division, camp, "fort", "defence"))
        _add_entrenchment(entries, division, battle)
        _add_encirclement(entries, camp, battle)
        # Météo (défense, ex. inondation +50 %)
        if p.weather.defense:
            entries.append((f"Météo ({p.weather.nom})", p.weather.defense * 100))

    if division.paradropped_rounds_left > 0:
        entries.append(("Parachutage récent", PARADROP_PENALTY))

    return entries


def armor_piercing_factor(attacker_piercing: float, target_armor: float) -> float:
    """Facteur de dégâts selon le ratio perforation / blindage (§8.4.5) :
    paliers PIERCING_THRESHOLDS / PIERCING_THRESHOLD_DAMAGE_VALUES des règles."""
    return RULES.piercing_factor(attacker_piercing, target_armor)
