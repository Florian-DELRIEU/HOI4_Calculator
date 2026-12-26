"""Modèle de leader / commandant (CDC §5)."""
from __future__ import annotations

from dataclasses import dataclass, field

from engine.effects import TRAITS

# anciennes sauvegardes : les traits y étaient rangés sous leur nom français
_BY_NAME = {trait["nom"].lower(): tid for tid, trait in reversed(TRAITS.items())}


def trait_id(name: str) -> str:
    """Identifiant du jeu d'un trait, d'après son nom (anglais, français) ou lui-même."""
    slug = name.strip().lower().replace(" ", "_")
    return next((t for t in (name, slug, f"trait_{slug}") if t in TRAITS),
                _BY_NAME.get(name.strip().lower(), name))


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
    # Compétences telles qu'affichées dans le jeu : points donnés par les traits compris
    attack_level: int = 0      # +4 % d'attaque par point (MD)
    defense_level: int = 0     # +4 % de défense par point (MD)
    traits: list[str] = field(default_factory=list)   # identifiants du jeu ou noms libres
    preferred_tactic: str = "" # +50 % de poids de sélection (§5)
    abilities: list[LeaderAbility] = field(default_factory=list)
    level: int = 0             # niveau du commandant ; 0 = estimé
    planning_level: int = 0    # planification : +5 % de vitesse, +2 % de maximum par point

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
        return trait_id(trait) in {trait_id(t) for t in self.traits}

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "attack_level": self.attack_level,
            "defense_level": self.defense_level,
            "traits": list(self.traits),
            "preferred_tactic": self.preferred_tactic,
            "abilities": [vars(a) for a in self.abilities],
            "level": self.level,
            "planning_level": self.planning_level,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Leader":
        abilities = [LeaderAbility(**a) for a in data.get("abilities", [])]
        return cls(
            name=data.get("name", "Sans leader"),
            attack_level=int(data.get("attack_level", 0)),
            defense_level=int(data.get("defense_level", 0)),
            traits=[trait_id(t) for t in data.get("traits", [])],
            preferred_tactic=data.get("preferred_tactic", ""),
            abilities=abilities,
            level=int(data.get("level", 0)),
            planning_level=int(data.get("planning_level", 0)),
        )
