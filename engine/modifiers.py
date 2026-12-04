"""Cumul des modificateurs de combat (CDC §8.5).

Tous les modificateurs se cumulent **multiplicativement** : chaque entrée
est un pourcentage relatif (ex. −15 pour −15 %) et le facteur final vaut
``max(prod(1 + p/100), 0.01)`` — plancher à 1 %, jamais négatif ni nul.

Chaque fonction renvoie ``(facteur, détail)`` où ``détail`` est la liste
``[(libellé, pourcentage), …]`` utilisée par les logs et les tooltips.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from engine.rules import RULES

if TYPE_CHECKING:  # imports uniquement pour l'annotation, pas à l'exécution
    from engine.battle import Battle, Camp
    from engine.division import Division

MIN_FACTOR = 0.01

# Pénalités maximales de pénurie de ravitaillement (§8.5)
SUPPLY_ATTACK_MAX = {"attacker": -25.0, "defender": -35.0}
SUPPLY_DEFENSE_MAX = {"attacker": -65.0, "defender": -15.0}

# Pénalités et bonus lus dans les règles (defines du jeu et du mod), en %.
NIGHT_PENALTY = 100.0 * RULES.night_penalty
ENCIRCLEMENT_PENALTY = 100.0 * RULES.encircled_penalty
PARADROP_PENALTY = 100.0 * RULES.paradrop_penalty
NAVAL_INVASION_PENALTY = 100.0 * RULES.amphibious_penalty
FORT_PENALTY_PER_LEVEL = 100.0 * RULES.fort_penalty_per_level
ENTRENCHMENT_PER_POINT = 100.0 * RULES.dig_in_factor
SMALL_RIVER_PENALTY = 100.0 * RULES.river_small
LARGE_RIVER_PENALTY = 100.0 * RULES.river_large
LEADER_SKILL_PER_POINT = 2.5        # sans define : calibrage du moteur (§8.5)


def combine(entries: list[tuple[str, float]]) -> float:
    """Cumul multiplicatif d'une liste de pourcentages, plancher 1 %."""
    factor = 1.0
    for _, pct in entries:
        factor *= 1.0 + pct / 100.0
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

    # Compétence du commandant (+2,5 %/pt)
    if camp.leader is not None:
        lvl = camp.leader.attack_level if is_attack_stat else camp.leader.defense_level
        if lvl:
            entries.append(("Compétence du commandant", LEADER_SKILL_PER_POINT * lvl))

    # Ravitaillement
    if sp.supply_shortage > 0:
        max_pen = SUPPLY_ATTACK_MAX[side] if is_attack_stat else SUPPLY_DEFENSE_MAX[side]
        entries.append(("Manque de ravitaillement", max_pen * sp.supply_shortage))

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
        if sp.air_support_bonus:
            entries.append(("Soutien aérien", sp.air_support_bonus * 100))
    else:
        if sp.nation_defense_bonus:
            entries.append(("Bonus de nation", sp.nation_defense_bonus * 100))

    return entries


def attack_entries(division: "Division", camp: "Camp", battle: "Battle") -> list[tuple[str, float]]:
    """Modificateurs appliqués aux stats d'attaque (soft/hard attack)."""
    p = battle.params
    sp = p.attacker if camp.is_attacker else p.defender
    entries = _common_entries(division, camp, battle, is_attack_stat=True)

    # Nuit : −50 % pour les deux camps, atténuable
    if p.is_night:
        entries.append(("Nuit", NIGHT_PENALTY * (1.0 - sp.night_attack_bonus)))

    # Supériorité aérienne ennemie, atténuée par le terrain
    if sp.enemy_air_superiority > 0:
        pen = sp.enemy_air_superiority * (1.0 - p.terrain.enemy_air_mitigation)
        entries.append(("Supériorité aérienne ennemie", -pen * 100))

    # Météo (attaque)
    if p.weather.attack:
        entries.append((f"Météo ({p.weather.nom})", p.weather.attack * 100))

    # Température (modificateurs statiques du jeu)
    if p.temperature.attack:
        entries.append((f"Température ({p.temperature.nom})", p.temperature.attack * 100))

    if camp.is_attacker:
        # Terrain du défenseur
        if p.terrain.attack_modifier:
            entries.append((f"Terrain ({p.terrain.nom})", p.terrain.attack_modifier * 100))
        # Rivières
        if p.large_river:
            entries.append(("Grande rivière", LARGE_RIVER_PENALTY))
        elif p.small_river:
            entries.append(("Petite rivière", SMALL_RIVER_PENALTY))
        # Débarquement amphibie (simplifié ou progressif, extra §7.2)
        if p.naval_invasion:
            if p.naval_invasion_advanced:
                entries.append(("Débarquement amphibie (progressif)",
                                battle.naval_invasion_factor))
            else:
                entries.append(("Débarquement amphibie", NAVAL_INVASION_PENALTY))
        # Fort (niveaux annulés par les directions supplémentaires)
        if p.effective_fort_level:
            entries.append((f"Fort niveau {p.effective_fort_level}",
                            FORT_PENALTY_PER_LEVEL * p.effective_fort_level))
        # Bonus de planification
        if p.planning_bonus:
            entries.append(("Bonus de planification", p.planning_bonus * 100))
    else:
        # Défenseur encerclé : pénalise aussi ses stats
        if p.encirclement:
            entries.append(("Encerclement", ENCIRCLEMENT_PENALTY))

    # Parachutage récent (−30 % pendant 48 h)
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

    if camp.is_attacker:
        # La percée de l'attaquant subit terrain, rivières, fort, météo (§7.1, §7.2)
        if p.terrain.attack_modifier:
            entries.append((f"Terrain ({p.terrain.nom})", p.terrain.attack_modifier * 100))
        if p.large_river:
            entries.append(("Grande rivière", LARGE_RIVER_PENALTY))
        elif p.small_river:
            entries.append(("Petite rivière", SMALL_RIVER_PENALTY))
        if p.naval_invasion:
            if p.naval_invasion_advanced:
                entries.append(("Débarquement amphibie (progressif)",
                                battle.naval_invasion_factor))
            else:
                entries.append(("Débarquement amphibie", NAVAL_INVASION_PENALTY))
        if p.effective_fort_level:
            entries.append((f"Fort niveau {p.effective_fort_level}",
                            FORT_PENALTY_PER_LEVEL * p.effective_fort_level))
        if p.weather.breakthrough:
            entries.append((f"Météo ({p.weather.nom})", p.weather.breakthrough * 100))
        if p.temperature.breakthrough:
            entries.append((f"Température ({p.temperature.nom})",
                            p.temperature.breakthrough * 100))
    else:
        # Terrain : bonus de défense du défenseur (forêt, ville…)
        if p.terrain.defense_modifier:
            entries.append((f"Terrain ({p.terrain.nom})", p.terrain.defense_modifier * 100))
        # Retranchement (DIG_IN_FACTOR par point)
        if p.entrenchment:
            entries.append(("Retranchement", ENTRENCHMENT_PER_POINT * p.entrenchment))
        # Encerclement (−30 %)
        if p.encirclement:
            entries.append(("Encerclement", ENCIRCLEMENT_PENALTY))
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
