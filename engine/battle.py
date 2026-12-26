"""Orchestration d'une bataille : camps, ligne de front, réserves, tours."""
from __future__ import annotations

from engine import air, army, combat, losses
from engine.composition import equipment_of_year
from engine.defines import MILITARY, NAVY
from engine.division import Division
from engine.effects import Effects
from engine.gamedata import WEATHER, WEATHER_TRANSITIONS
from engine.leader import Leader, LeaderAbility
from engine.logs import RoundLog
from engine.params import BattleParams
from engine.rng import CombatRNG
from engine.rules import RULES
from engine.settings import SETTINGS
from engine.tactics import ActiveTactic, TacticManager, TacticRegistry

FORT_INTEGRITY_PER_LEVEL = 1.0     # un niveau de fort
INVASION_ROUNDS = int(NAVY["AMPHIBIOUS_INVADE_MOVEMENT_COST"]      # heures de débarquement
                      / NAVY["AMPHIBIOUS_INVADE_SPEED_BASE"])
INVASION_ATTACK_LOW = NAVY["AMPHIBIOUS_INVADE_ATTACK_LOW"]         # × au début, 1 à la fin
INVASION_DEFEND_LOW = NAVY["AMPHIBIOUS_INVADE_DEFEND_LOW"]
INITIATIVE_REINFORCE_FACTOR = MILITARY["ARMY_INITIATIVE_REINFORCE_FACTOR"]
SPEED_REINFORCE_BONUS = MILITARY["SPEED_REINFORCEMENT_BONUS"]      # par tranche de 100 %
INFANTRY_SPEED = 4.0
# Cycle jour/nuit : 12 h de jour, 12 h de nuit (wiki + CDC §7.3).
# La nuit court de DAY_END (18 h) à DAY_START (6 h).
DAY_START_HOUR = 6
DAY_END_HOUR = 18


class Camp:
    """Un des deux camps de la bataille."""

    def __init__(self, is_attacker: bool, leader: Leader | None = None):
        self.is_attacker = is_attacker
        self.leader = leader or Leader()
        self.field_marshal: Leader | None = None
        self.divisions: list[Division] = []
        self.frontline: list[Division] = []
        self.reserves: list[Division] = []
        self.retreated: list[Division] = []
        self.destroyed: list[Division] = []
        self.width_penalty = 0.0      # % ≤ 0
        self.stacking_penalty = 0.0   # % ≤ 0
        self.manual_tactic: str | None = None   # override joueur (§9.3)
        # Capacités de leader activées : [(capacité, tours restants), …]
        self.active_abilities: list[list] = []
        self.ability_uses: dict[str, int] = {}
        # Doctrines et traits du camp, relus par Battle.refresh_units
        self.effects = Effects()
        self.entrenched = False

    @property
    def side(self) -> str:
        return "attacker" if self.is_attacker else "defender"

    @property
    def label(self) -> str:
        return "Attaquant" if self.is_attacker else "Défenseur"

    def add_division(self, division: Division) -> None:
        self.divisions.append(division)

    @property
    def active_divisions(self) -> list[Division]:
        return [d for d in self.divisions if d.can_fight]

    @property
    def frontline_width(self) -> float:
        return sum(d.stats.width for d in self.frontline)

    @property
    def total_recon(self) -> float:
        """Meilleure valeur de reconnaissance du camp (réserves incluses, §9.2)."""
        best = max((d.recon for d in self.active_divisions), default=0.0)
        bonus = self.effects.mod("recon_factor")
        if self.entrenched:
            bonus += self.effects.mod("recon_factor_while_entrenched")
        return best * (1 + bonus)

    # ------------------------------------------------------ ligne de front

    def battle_width(self, battle: "Battle") -> float:
        return battle.effective_combat_width

    # ------------------------------------------------------- capacités

    def activate_ability(self, ability: LeaderAbility, events: list[str]) -> bool:
        """Active une capacité de maréchal (§5) si des usages restent."""
        used = self.ability_uses.get(ability.name, 0)
        if used >= ability.uses_per_battle:
            return False
        self.ability_uses[ability.name] = used + 1
        if ability.attack_bonus or ability.defense_bonus:
            self.active_abilities.append([ability, ability.duration_rounds])
        if ability.org_restore:
            for division in self.active_divisions:
                division.current_org = min(
                    division.current_org + ability.org_restore,
                    division.stats.organisation)
        events.append(f"{self.label} : capacité « {ability.name} » activée.")
        return True

    def tick_abilities(self) -> None:
        for entry in list(self.active_abilities):
            entry[1] -= 1
            if entry[1] <= 0:
                self.active_abilities.remove(entry)

    def has_room(self, division: Division, battle: "Battle") -> bool:
        """Une division entre en ligne si la largeur n'est pas déjà remplie et
        si le dépassement reste sous le plafond (§8.1) ; un front vide
        l'accepte toujours."""
        width, limit = self.frontline_width, self.battle_width(battle)
        return not self.frontline or (
            width < limit and width + division.stats.width <= RULES.max_overwidth_ratio * limit)

    def deploy(self, battle: "Battle", events: list[str]) -> None:
        """Place en ligne les divisions qui rentrent, le reste en réserve."""
        for division in self.divisions:
            if division in self.frontline or division in self.reserves:
                continue
            if not division.can_fight:
                continue
            if self.has_room(division, battle):
                self.frontline.append(division)
                division.in_frontline = True
                events.append(f"{self.label} : {division.name} rejoint la ligne de front.")
            else:
                self.reserves.append(division)
                events.append(f"{self.label} : {division.name} placée en réserve.")

    def try_reinforce(self, battle: "Battle", rng: CombatRNG, events: list[str]) -> None:
        """Une seule division en réserve tente d'entrer à chaque heure (§8.2) :
        la première qui tient dans la largeur, sans tirage si le front est vide."""
        division = next((d for d in self.reserves
                         if d.can_fight and self.has_room(d, battle)), None)
        if division is None:
            return
        if not self.frontline or rng.chance(self.reinforce_chance(division, battle)):
            self.reserves.remove(division)
            self.frontline.append(division)
            division.in_frontline = True
            events.append(f"{self.label} : {division.name} renforce la ligne de front.")

    def reinforce_chance(self, division: Division, battle: "Battle") -> float:
        """Chance par heure : base du jeu + bonus du camp + 25 % de l'initiative de la
        division + 1 % par tranche de 100 % de vitesse au-dessus de 4 km/h
        (jusqu'à 200 %). Le cumul additif est déduit des commentaires du jeu."""
        side = (battle.params.attacker if self.is_attacker
                else battle.params.defender)
        speed = min(max(division.stats.speed / INFANTRY_SPEED - 1.0, 0.0), 2.0)
        return (SETTINGS.reinforce_chance + side.reinforce_rate
                + self.effects.mod("land_reinforce_rate")
                + INITIATIVE_REINFORCE_FACTOR * division.stats.initiative
                + SPEED_REINFORCE_BONUS * speed)

    def compute_penalties(self, battle: "Battle") -> None:
        """Pénalités de dépassement de largeur et d'empilement (§8.1)."""
        width = self.battle_width(battle)
        total = self.frontline_width
        if width > 0 and total > width:
            excess_pct = 100.0 * (total - width) / width
            self.width_penalty = max(RULES.over_width_penalty * excess_pct,
                                     100.0 * RULES.over_width_penalty_max)
        else:
            self.width_penalty = 0.0

        limit = RULES.stacking_start + RULES.stacking_extra * battle.params.extra_directions
        excess = len(self.frontline) - limit
        self.stacking_penalty = 100.0 * RULES.stacking_penalty * excess if excess > 0 else 0.0

    def force_to_reserve(self, division: Division) -> bool:
        """Retire manuellement une division du front vers la réserve
        (décision du joueur, indépendamment de son état) — clic droit
        « Mettre en réserve » dans la fenêtre de bataille."""
        if division not in self.frontline:
            return False
        self.frontline.remove(division)
        self.reserves.append(division)
        division.in_frontline = False
        return True

    def force_to_frontline(self, division: Division) -> bool:
        """Envoie manuellement une division en première ligne, depuis la
        réserve ou après un repli (décision du joueur, sans tenir compte de
        la limite de largeur) — clic droit « Mettre au front ». Une division
        sans organisation qui n'est pas en état de combattre se repliera de
        nouveau au nettoyage de fin de tour."""
        if division in self.frontline or division not in self.divisions:
            return False
        if division in self.reserves:
            self.reserves.remove(division)
        elif division in self.retreated:
            self.retreated.remove(division)
        else:
            return False
        self.frontline.append(division)
        division.in_frontline = True
        return True

    def cleanup(self, events: list[str]) -> None:
        """Retire les divisions détruites ou en déroute en fin de tour."""
        for division in list(self.frontline):
            if division.is_destroyed:
                self.frontline.remove(division)
                self.destroyed.append(division)
                events.append(f"{self.label} : {division.name} est DÉTRUITE.")
            elif division.is_broken:
                self.frontline.remove(division)
                self.retreated.append(division)
                events.append(f"{self.label} : {division.name} se replie (organisation épuisée).")
        for division in list(self.reserves):
            if division.is_destroyed:
                self.reserves.remove(division)
                self.destroyed.append(division)

    # ---------------------------------------------------------- rapports

    def hp_pool(self) -> tuple[float, float]:
        """PV courants/max de TOUTE la composition (y compris repliées et
        détruites) — utilisé pour le rapport de pertes de fin de bataille."""
        cur = sum(d.current_hp for d in self.divisions)
        tot = sum(d.stats.hp for d in self.divisions)
        return cur, tot

    def active_hp_pool(self) -> tuple[float, float]:
        """PV courants des divisions encore actives (front + réserve)
        rapportés au total de la composition — pour la barre d'équilibre.
        Une division repliée ne compte plus, même si elle a encore des PV :
        elle ne participe plus au combat."""
        active = self.frontline + self.reserves
        cur = sum(d.current_hp for d in active)
        tot = sum(d.stats.hp for d in self.divisions)
        return cur, tot

    def org_pool(self) -> tuple[float, float]:
        active = self.frontline + self.reserves
        cur = sum(d.current_org for d in active)
        tot = sum(d.stats.organisation for d in self.divisions)
        return cur, tot


class Battle:
    """Une bataille : deux camps, des paramètres, un déroulé tour par tour."""

    def __init__(self, params: BattleParams | None = None,
                 attacker_leader: Leader | None = None,
                 defender_leader: Leader | None = None,
                 seed: int | None = None,
                 tactic_registry: TacticRegistry | None = None,
                 use_tactics: bool = True):
        self.params = params or BattleParams()
        self.rng = CombatRNG(seed)
        self.attacker = Camp(True, attacker_leader)
        self.defender = Camp(False, defender_leader)
        self.round = 0
        self.logs: list[RoundLog] = []
        self.result: str | None = None   # None | "attacker" | "defender"
        self.active_tactics: dict[str, ActiveTactic | None] = {"attacker": None, "defender": None}
        self.battle_phase = "default"
        self.tactic_manager = TacticManager(tactic_registry) if use_tactics else None
        # Jauge d'intégrité du niveau de fort courant (§8.6)
        self.fort_integrity = FORT_INTEGRITY_PER_LEVEL
        self._pending_events: list[str] = []
        # Extra optionnel (§7.2) : tours écoulés depuis le début du
        # débarquement, pour la version progressive.
        self.naval_invasion_round = 0

    # ------------------------------------------------- doctrines, préparation

    def side_params(self, camp: Camp):
        return self.params.attacker if camp.is_attacker else self.params.defender

    def refresh_units(self, keep_state: bool = False) -> None:
        """Relit doctrines, traits et carburant, et met les divisions à jour."""
        for camp in (self.attacker, self.defender):
            side = self.side_params(camp)
            camp.effects = army.camp_effects(side, camp.leader, camp.field_marshal)
            camp.entrenched = not camp.is_attacker and bool(
                self.params.entrenchment or self.params.preparation_days)
            for division in camp.divisions:
                division.refresh(camp.effects, side.fuel, keep_state,
                                 equipment_of_year(side.equipment_year)
                                 if side.equipment_year else "")

    @property
    def planning_bonus(self) -> float:
        """Bonus de planification de l'attaquant à ce tour."""
        p, camp = self.params, self.attacker
        bonus = p.planning_bonus
        if p.preparation_days > 0:
            bonus = army.planning(p.preparation_days, camp.effects, camp.leader,
                                  camp.field_marshal)
        return army.planning_left(bonus, max(self.round - 1, 0), camp.effects,
                                  p.manual_orders)

    def entrenchment_of(self, division: Division) -> float:
        """Points de retranchement d'une division du défenseur."""
        if self.params.preparation_days > 0:
            return army.entrenchment(self.params.preparation_days, division,
                                     self.defender.effects)
        return self.params.entrenchment

    def _supply_limits(self) -> None:
        """Sans ravitaillement, l'organisation ne dépasse pas 35 % du maximum."""
        for camp in (self.attacker, self.defender):
            shortage = self.side_params(camp).supply_shortage
            if shortage <= 0:
                continue
            for division in camp.divisions:
                loss = ((1 - army.SUPPLY_ORG_MAX_CAP) * shortage
                        * army.supply_relief(division, camp.effects))
                division.current_org = min(
                    division.current_org, round(division.stats.organisation * (1 - loss), 3))

    def environment_snapshot(self) -> str:
        """Résumé complet de l'état de la bataille pour le mode de log
        « Tout afficher » : terrain, météo, cycle jour/nuit, fortifications,
        encerclement, retranchement, débarquement amphibie — y compris les
        paramètres statiques qui ne génèrent pas d'événement discret."""
        p = self.params
        parts = [f"Terrain : {p.terrain.nom}", f"Météo : {p.weather.nom}"]
        if p.temperature_id != "normal":
            parts.append(f"Température : {p.temperature.nom}")
        if SETTINGS.day_night_cycle_enabled:
            parts.append(f"Heure : {self.current_hour} h "
                         f"({'Nuit' if p.is_night else 'Jour'})")
        else:
            parts.append(f"Nuit : {'Oui' if p.is_night else 'Non'}")
        if p.large_river:
            parts.append("Grande rivière")
        elif p.small_river:
            parts.append("Petite rivière")
        if p.fort_level > 0:
            parts.append(f"Fort : niveau {p.fort_level} "
                         f"(intégrité {self.fort_integrity:.0%})")
        if p.encirclement:
            parts.append("Défenseur encerclé")
        if p.preparation_days:
            parts.append(f"Préparation : {p.preparation_days} jour(s)")
        elif p.entrenchment:
            parts.append(f"Retranchement : {p.entrenchment}")
        if p.naval_invasion:
            if p.naval_invasion_advanced:
                parts.append(f"Débarquement amphibie : progressif "
                            f"(attaque ×{self.invasion_factors[0]:.2f}, tour "
                            f"{min(self.naval_invasion_round, INVASION_ROUNDS)}/"
                            f"{INVASION_ROUNDS})")
            else:
                parts.append("Débarquement amphibie : actif (pénalité fixe)")
        return " | ".join(parts)

    @property
    def invasion_factors(self) -> tuple[float, float]:
        """Multiplicateurs (attaque, percée) selon l'avancée du débarquement,
        de 0,2 et 1,5 au début à 1 et 1 après 48 h. Ils s'ajoutent au malus
        amphibie fixe ; ce cumul n'est pas vérifiable dans les fichiers."""
        progress = min(self.naval_invasion_round / INVASION_ROUNDS, 1.0)
        return (INVASION_ATTACK_LOW + (1.0 - INVASION_ATTACK_LOW) * progress,
                INVASION_DEFEND_LOW + (1.0 - INVASION_DEFEND_LOW) * progress)

    def apply_fort_damage(self, amount: float) -> None:
        """Érosion progressive du fort par dégâts collatéraux (§8.6)."""
        if self.params.fort_level <= 0:
            return
        self.fort_integrity -= amount
        while self.fort_integrity <= 0 and self.params.fort_level > 0:
            self.params.fort_level -= 1
            self.fort_integrity += FORT_INTEGRITY_PER_LEVEL
            self._pending_events.append(
                f"Les fortifications cèdent : niveau de fort réduit à {self.params.fort_level}.")
        if self.params.fort_level <= 0:
            self.fort_integrity = 0.0

    @property
    def effective_combat_width(self) -> float:
        """Largeur de combat modifiée par les tactiques actives (§9.1) : elles
        n'agissent pas sur la largeur ajoutée par les directions d'attaque."""
        factor = 1.0
        for tactic in self.active_tactics.values():
            if tactic is not None:
                factor *= tactic.effective_width_factor
        flanks = self.params.flanking_width
        return (self.params.base_combat_width - flanks) * factor + flanks

    # ------------------------------------------------------------ camps

    def camp(self, side: str) -> Camp:
        return self.attacker if side == "attacker" else self.defender

    def enemy_of(self, camp: Camp) -> Camp:
        return self.defender if camp.is_attacker else self.attacker

    def damage_factor_for(self, camp: Camp) -> tuple[float, str]:
        """Facteur de dégâts des tactiques actives pour le camp qui frappe.

        Les deux tactiques actives (attaquant ET défenseur) modifient chacune
        les dégâts des deux camps (§9.5 : colonnes « Dégâts ATK/DEF »).
        """
        factor = 1.0
        names = []
        for side in ("attacker", "defender"):
            tactic = self.active_tactics.get(side)
            if tactic is None:
                continue
            f = tactic.damage_factor_for(camp.side)
            if f != 1.0:
                factor *= f
            names.append(tactic.name)
        return factor, " / ".join(names)

    def org_damage_factor_for(self, camp: Camp) -> float:
        factor = 1.0
        for tactic in self.active_tactics.values():
            if tactic is not None:
                factor *= tactic.org_damage_factor_for(camp.side)
        return factor

    # ------------------------------------------------------------- tours

    @property
    def is_over(self) -> bool:
        return self.result is not None

    # ------------------------------------------------ environnement dynamique

    @property
    def current_hour(self) -> int:
        """Heure de jeu (0-23) du tour courant, dérivée de l'heure de départ."""
        elapsed = max(self.round - 1, 0)
        return (SETTINGS.battle_start_hour + elapsed) % 24

    @staticmethod
    def _is_night_at(hour: int) -> bool:
        """Nuit de 18 h à 6 h (12 h de jour, 12 h de nuit)."""
        return not (DAY_START_HOUR <= hour < DAY_END_HOUR)

    def _roll_weather(self) -> str:
        """Tire la météo suivante selon la table de transitions pondérée."""
        weights = WEATHER_TRANSITIONS.get(self.params.weather_id)
        if not weights:
            return self.params.weather_id
        options = [w for w in weights if w in WEATHER]
        if not options:
            return self.params.weather_id
        return self.rng.weighted_choice(options, [weights[w] for w in options])

    def _advance_environment(self, log: RoundLog) -> None:
        # Cycle jour/nuit : recalcule is_night depuis l'heure courante.
        if SETTINGS.day_night_cycle_enabled:
            night = self._is_night_at(self.current_hour)
            if night != self.params.is_night:
                self.params.is_night = night
                if night:
                    log.events.append(f"La nuit tombe ({self.current_hour} h) — "
                                      f"−50 % à l'attaque des deux camps.")
                else:
                    log.events.append(f"Le jour se lève ({self.current_hour} h).")

        # Météo dynamique : re-tirage à chaque période (après le tour 1).
        if SETTINGS.dynamic_weather_enabled:
            period = max(1, SETTINGS.weather_change_period)
            if self.round > 1 and (self.round - 1) % period == 0:
                new_weather = self._roll_weather()
                if new_weather != self.params.weather_id:
                    log.events.append(
                        f"La météo change : {self.params.weather.nom} → "
                        f"{WEATHER[new_weather].nom}.")
                    self.params.weather_id = new_weather

    def run_round(self) -> RoundLog:
        """Exécute un tour de combat (1 heure de jeu)."""
        if self.is_over:
            return RoundLog(round=self.round, events=["La bataille est terminée."])

        self.round += 1
        log = RoundLog(round=self.round, phase=self.battle_phase)

        self.refresh_units()
        self._supply_limits()

        # Environnement dynamique : cycle jour/nuit et météo évolutive
        self._advance_environment(log)

        # Débarquement amphibie progressif (extra optionnel §7.2)
        if self.params.naval_invasion and self.params.naval_invasion_advanced:
            self.naval_invasion_round += 1

        # 1. Re-sélection des tactiques (le paramètre « activer les tactiques »
        #    est respecté en temps réel : le désactiver en cours de bataille
        #    stoppe immédiatement les re-tirages et neutralise les tactiques
        #    déjà actives).
        if self.tactic_manager is not None and SETTINGS.tactics_enabled:
            self.tactic_manager.maybe_reselect(self, log)
        elif not SETTINGS.tactics_enabled and any(self.active_tactics.values()):
            self.active_tactics = {"attacker": None, "defender": None}
            log.events.append("Tactiques désactivées (paramètre) — "
                              "aucune tactique active.")

        # 2. Déploiement initial + renforts depuis la réserve
        for camp in (self.attacker, self.defender):
            if self.round == 1:
                camp.deploy(self, log.events)
            else:
                camp.deploy(self, log.events)   # nouvelles divisions ajoutées en cours de bataille
                camp.try_reinforce(self, self.rng, log.events)
            camp.compute_penalties(self)

        # 3. Pools de défense du tour
        for camp in (self.attacker, self.defender):
            for division in camp.frontline:
                combat.compute_defense_pool(division, camp, self, self.rng)

        # 4. Ciblage
        for camp in (self.attacker, self.defender):
            enemy = self.enemy_of(camp)
            for division in camp.frontline:
                combat.build_target_list(division, enemy.frontline, self.rng)

        # 5. Résolution simultanée : les deux camps tirent dans l'état du
        #    début du tour, puis les dégâts sont appliqués
        damage: list[tuple[Division, float, float]] = []
        for camp in (self.attacker, self.defender):
            for division in camp.frontline:
                log.attacks.extend(
                    combat.resolve_attacks(division, camp, self, self.rng, damage))
        for target, hp_damage, org_damage in damage:
            target.take_damage(hp_damage, org_damage)

        # 5 bis. Dégâts directs de l'appui au sol (option, toutes les 8 h)
        if (SETTINGS.cas_damage_enabled
                and (self.round - 1) % max(1, SETTINGS.cas_interval) == 0):
            for camp in (self.attacker, self.defender):
                air.resolve_cas(self, camp, self.rng, log.events)

        # 6. Événements différés (érosion de fort…)
        if self._pending_events:
            log.events.extend(self._pending_events)
            self._pending_events.clear()

        # 7. Décompte parachutage/capacités, nettoyage, fin de bataille
        for camp in (self.attacker, self.defender):
            for division in camp.divisions:
                if division.paradropped_rounds_left > 0:
                    division.paradropped_rounds_left -= 1
            camp.tick_abilities()
            camp.cleanup(log.events)

        atk_t = self.active_tactics.get("attacker")
        def_t = self.active_tactics.get("defender")
        log.attacker_tactic = atk_t.name if atk_t else ""
        log.defender_tactic = def_t.name if def_t else ""
        log.environment = self.environment_snapshot()

        self._check_end(log)
        self.logs.append(log)
        return log

    def run_rounds(self, n: int, stop_on_end: bool = True) -> list[RoundLog]:
        results = []
        for _ in range(n):
            if stop_on_end and self.is_over:
                break
            results.append(self.run_round())
        return results

    def _check_end(self, log: RoundLog) -> None:
        # COMBAT_MINIMUM_TIME : un combat dure au moins N heures.
        if self.round < RULES.combat_minimum_time:
            return
        defender_alive = self.defender.frontline or self.defender.reserves
        attacker_alive = self.attacker.frontline or self.attacker.reserves
        if not defender_alive:
            self.result = "attacker"
            log.events.append("VICTOIRE DE L'ATTAQUANT — le défenseur n'a plus de division en état de combattre.")
        elif not attacker_alive:
            self.result = "defender"
            log.events.append("VICTOIRE DU DÉFENSEUR — l'attaquant n'a plus de division en état de combattre.")

    # --------------------------------------------------------- indicateurs

    def victory_balance(self) -> float:
        """Équilibre des forces 0..1 (part de l'attaquant), basé sur
        l'organisation et les PV restants des deux camps."""
        def score(camp: Camp) -> float:
            org_cur, org_tot = camp.org_pool()
            hp_cur, hp_tot = camp.active_hp_pool()
            org_part = org_cur / org_tot if org_tot else 0.0
            hp_part = hp_cur / hp_tot if hp_tot else 0.0
            return 0.7 * org_part + 0.3 * hp_part

        a, d = score(self.attacker), score(self.defender)
        return a / (a + d) if (a + d) > 0 else 0.5

    def casualty_report(self) -> dict:
        """Bilan des pertes humaines et matérielles (voir ``engine.losses``)."""
        return losses.report(self)
