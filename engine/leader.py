"""Modèle de leader / commandant (CDC §5)."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LeaderAbility:
    """Capacité de maréchal simplifiée : activation manuelle, bonus temporaire.

    ``attack_bonus``/``defense_bonus`` en pourcentage relatif (+10 = +10 %),
    ``org_restore`` en points d'organisation rendus immédiatement à toutes
    les divisions du camp.
    """

    name: str
    attack_bonus: float = 0.0
    defense_bonus: float = 0.0
    org_restore: float = 0.0
    duration_rounds: int = 24
    uses_per_battle: int = 1


@dataclass
class Leader:
    name: str = "Sans leader"
    attack_level: int = 0      # +2,5 % d'attaque par point
    defense_level: int = 0     # +2,5 % de défense par point
    traits: list[str] = field(default_factory=list)
    preferred_tactic: str = "" # +50 % de poids de sélection (§5)
    abilities: list[LeaderAbility] = field(default_factory=list)
    level: int = 0             # niveau du commandant ; 0 = estimé

    @property
    def skill(self) -> int:
        """Niveau du commandant : initiative et déclencheurs de tactiques.

        Sans niveau saisi, il est estimé d'après l'attaque et la défense : un
        niveau rapporte 3 points répartis sur 4 compétences
        (``COMMANDER_LEVEL_UP_STAT_COUNT``), en partant de 1 partout.
        """
        if self.level:
            return self.level
        points = self.attack_level + self.defense_level
        return max(round((2 * points - 1) / 3), 1) if points else 0

    def has_trait(self, trait: str) -> bool:
        return trait in self.traits

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "attack_level": self.attack_level,
            "defense_level": self.defense_level,
            "traits": list(self.traits),
            "preferred_tactic": self.preferred_tactic,
            "abilities": [vars(a) for a in self.abilities],
            "level": self.level,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Leader":
        abilities = [LeaderAbility(**a) for a in data.get("abilities", [])]
        return cls(
            name=data.get("name", "Sans leader"),
            attack_level=int(data.get("attack_level", 0)),
            defense_level=int(data.get("defense_level", 0)),
            traits=list(data.get("traits", [])),
            preferred_tactic=data.get("preferred_tactic", ""),
            abilities=abilities,
            level=int(data.get("level", 0)),
        )
