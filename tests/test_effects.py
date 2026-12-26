"""Doctrines et traits : cumul conforme aux fichiers du jeu."""
import pytest

from engine import effects as fx


def test_every_track_offers_subdoctrines():
    assert len(fx.GRAND_DOCTRINES) == 28 and len(fx.SUBDOCTRINES) == 154
    for grand in fx.GRAND_DOCTRINES.values():
        assert len(grand["etapes"]) in (len(grand["branches"]), 0) or grand["dossier"] == fx.SPECIAL
        for track in grand["branches"]:
            assert fx.subdoctrines(track)


def test_rewards_and_milestone_stack():
    choice = fx.DoctrineChoice("blue_water", {"capital_ships": ("carrier_operations", 3)})
    partial = choice.effects()
    assert partial.mod("navy_carrier_air_targetting_factor") == pytest.approx(0.25)
    assert partial.mod("carrier_traffic") == pytest.approx(0.5)
    assert partial.mod("fighter_sortie_efficiency") == 0
    assert partial.mod("navy_org_factor") == 0
    choice.tracks["capital_ships"] = ("carrier_operations", 5)
    # première branche terminée : l'étape correspondante s'ajoute
    assert choice.effects().mod("navy_org_factor") == pytest.approx(0.15)
    assert fx.DoctrineChoice.from_dict(choice.to_dict()) == choice


def test_same_track_can_be_used_several_times():
    """« Marine d'eaux lointaines » a trois emplacements de navires capitaux."""
    names = [t for t, _ in fx.slots("blue_water")]
    assert names[:3] == ["capital_ships", "capital_ships#2", "capital_ships#3"]
    choice = fx.DoctrineChoice("blue_water", {
        "capital_ships": ("carrier_operations", 0), "capital_ships#2": ("escort_carriers", 9)})
    # c'est l'étape du deuxième emplacement qui est acquise
    assert choice.effects().mod("screening_efficiency") >= 0.25
    assert choice.effects().mod("navy_org_factor") == 0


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
    effects = fx.trait_effects(["cruiser_adherent"], fx.NAVY)
    assert effects.mod("navy_capital_ship_attack_factor") == pytest.approx(0.1)
