"""Doctrines et traits : cumul conforme aux fichiers du jeu."""
import pytest

from engine import effects as fx


def test_every_track_offers_subdoctrines():
    assert len(fx.GRAND_DOCTRINES) == 12 and len(fx.SUBDOCTRINES) == 91
    for grand in fx.GRAND_DOCTRINES.values():
        assert len(grand["etapes"]) in (len(grand["branches"]), 0) or grand["dossier"] == fx.SPECIAL
        for track in grand["branches"]:
            assert fx.subdoctrines(track)


def test_rewards_and_milestone_stack():
    choice = fx.DoctrineChoice("new_fleet_in_being", {"carriers": ("floating_airfields", 2)})
    partial = choice.effects()
    assert partial.mod("sortie_efficiency") == pytest.approx(0.10)
    assert partial.units["carrier"]["max_organisation"] == 40
    assert partial.mod("navy_capital_ship_attack_factor") == 0
    choice.tracks["carriers"] = ("floating_airfields", 5)
    # troisième branche terminée : l'étape correspondante s'ajoute
    assert choice.effects().mod("navy_capital_ship_attack_factor") == pytest.approx(0.10)
    assert fx.DoctrineChoice.from_dict(choice.to_dict()) == choice


def test_unknown_doctrine_is_neutral():
    assert fx.DoctrineChoice("disparue", {"x": ("y", 3)}).effects() == fx.Effects()


def test_marshal_traits_do_not_apply_to_a_corps():
    traits = ["offensive_doctrine", "desert_fox"]
    corps, marshal = (fx.trait_effects(traits, c) for c in (fx.CORPS, fx.MARSHAL))
    assert corps.mod("org_loss_when_moving") == 0
    assert marshal.mod("org_loss_when_moving") == pytest.approx(-0.3)
    assert corps.terrain("desert")["attack"] == pytest.approx(0.1)
    assert fx.trait_skills(traits, "attack") == 1


def test_admiral_traits_are_separate():
    assert "ironside" in fx.available_traits(fx.NAVY)
    assert "ironside" not in fx.available_traits(fx.CORPS)
    cruiser = fx.trait_effects(["cruiser_captain"], fx.NAVY)
    assert cruiser.unit_stats(["light_cruiser"])["naval_damage_factor"] == pytest.approx(0.1)
