"""Paramètres d'une bataille : terrain, météo, fortifications et les
curseurs manuels du CDC §9.5 (ravitaillement, aviation, renseignement…)."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

from engine.effects import doctrine_tactics
from engine.gamedata import (TEMPERATURE, TERRAINS, WEATHER, Terrain,
                             TemperatureLevel, WeatherCondition)


@dataclass
class SideParams:
    """Curseurs manuels par camp (CDC §9.5)."""

    coordination: float = 0.0          # stat de camp (radio/RADAR), 0..~0.5
    supply_shortage: float = 0.0       # 0 = ravitaillé, 1 = pénurie totale
    enemy_air_superiority: float = 0.0 # pénalité subie, voir ENEMY_AIR_SUPERIORITY_IMPACT
    air_support_bonus: float = 0.0     # bonus manuel d'appui aérien (+%)
    cas_planes: int = 0                # avions d'appui au sol (0 = curseur manuel)
    cas_plane: str = "cas1"            # modèle, voir data/planes.json
    # conception du joueur ou avion aux stats manuelles (prioritaire sur cas_plane)
    cas_design: dict | None = None
    nation_attack_bonus: float = 0.0   # bonus de nation (attaque, ±)
    nation_defense_bonus: float = 0.0  # bonus de nation (défense, ±)
    intel_advantage: float = 0.0       # 0..0.15 (réglé directement en %)
    night_attack_bonus: float = 0.0    # atténuation de la pénalité de nuit, 0..1
    artillery_ratio: float = 0.0       # override manuel du ratio d'artillerie
    # Tactiques « active = no » débloquées en plus de celles des doctrines
    unlocked_tactics: list[str] = field(default_factory=list)
    preferred_tactic: str = ""         # tactique favorite du pays (+25 %)
    reinforce_rate: float = 0.0        # bonus de taux de renfort (radio, doctrine)
    multiple_combats: bool = False     # toutes les divisions dans plusieurs combats
    # Doctrines du pays : dossier (land, equipment, special_forces, air) ->
    # DoctrineChoice.to_dict()
    doctrines: dict = field(default_factory=dict)
    equipment_year: int = 0            # année du matériel du camp (0 = celle des divisions)
    on_core: bool = False              # combat sur le territoire national du camp
    fuel: float = 1.0                  # réserve de carburant des divisions, 0..1
    shore_heavy_attack: float = 0.0    # canons lourds des navires au large (somme)
    shore_light_attack: float = 0.0    # canons légers des navires au large (somme)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SideParams":
        """Les clés inconnues sont ignorées. Les anciennes sauvegardes ne
        gardaient des doctrines que leurs tactiques : on les débloque."""
        side = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        for key in ("grand_doctrine", "operational_doctrine", "dedicated_doctrine"):
            for tactic in doctrine_tactics(data.get(key, "")):
                if tactic not in side.unlocked_tactics:
                    side.unlocked_tactics.append(tactic)
        return side


@dataclass
class BattleParams:
    terrain_id: str = "plains"
    weather_id: str = "clear"
    temperature_id: str = "normal"      # extra optionnel (§7.3), voir data/temperature.json
    is_night: bool = False
    small_river: bool = False
    large_river: bool = False
    naval_invasion: bool = False
    naval_invasion_advanced: bool = False  # extra optionnel (§7.2) : pénalité progressive
    fort_level: int = 0
    extra_directions: int = 0          # directions d'attaque supplémentaires
    combat_width_override: float = 0.0 # 0 = largeur auto (terrain) ; >0 = largeur imposée
    encirclement: bool = False         # défenseur encerclé (−30 %)
    entrenchment: int = 0              # retranchement du défenseur (+2 %/pt)
    planning_bonus: float = 0.0        # attaquant (fraction)
    # Jours de préparation avant l'attaque : au-dessus de 0, planification et
    # retranchement sont calculés et les deux valeurs ci-dessus sont ignorées.
    preparation_days: int = 0
    manual_orders: bool = False        # ordres donnés à la main : planification perdue plus vite
    victory_points: int = 0            # valeur du point de victoire (Urban Defense)
    attacker: SideParams = field(default_factory=SideParams)
    defender: SideParams = field(default_factory=SideParams)

    @property
    def terrain(self) -> Terrain:
        return TERRAINS[self.terrain_id]

    @property
    def weather(self) -> WeatherCondition:
        return WEATHER[self.weather_id]

    @property
    def temperature(self) -> TemperatureLevel:
        return TEMPERATURE[self.temperature_id]

    @property
    def base_combat_width(self) -> float:
        """Largeur de bataille : terrain + bonus par direction supplémentaire
        (§7.1/§8.1 — on utilise le bonus propre au terrain, plus précis que
        le « +40 » générique du §8.1).

        Si ``combat_width_override`` est fixé (> 0), il impose directement la
        largeur de base (terrain et directions ignorés pour ce calcul) —
        « aire de combat » réglée manuellement dans les paramètres."""
        if self.combat_width_override > 0:
            return self.combat_width_override
        return self.terrain.combat_width + self.flanking_width

    @property
    def flanking_width(self) -> float:
        """Largeur ajoutée par les directions d'attaque supplémentaires."""
        if self.combat_width_override > 0:
            return 0
        return self.extra_directions * self.terrain.extra_width_per_direction

    @property
    def effective_fort_level(self) -> int:
        """Chaque direction d'attaque supplémentaire annule un niveau de fort,
        mais jamais le dernier (§7.2 — mécanique `extra_side` conservée)."""
        if self.fort_level <= 0:
            return 0
        return max(self.fort_level - self.extra_directions, 1)

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "BattleParams":
        data = dict(data)
        atk = SideParams.from_dict(data.pop("attacker", {}))
        deff = SideParams.from_dict(data.pop("defender", {}))
        fields = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        fields.pop("attacker", None)
        fields.pop("defender", None)
        return cls(attacker=atk, defender=deff, **fields)
