"""Tests for item record parsing and item assembly."""

import logging

import pytest

from opendota_sdk._errors import OpenDotaError
from opendota_sdk._records import ItemRecord
from opendota_sdk.assembler import Assembler
from opendota_sdk.enums import (
    HeroAttackType,
    HeroPrimaryAttribute,
    HeroRole,
    HeroSkillBracket,
)
from opendota_sdk.models import (
    AbilityBehavior,
    DamageType,
    Dispellable,
    HeroTalent,
    ItemAbilityType,
    ItemQuality,
    ItemTargetTeam,
    ItemTargetType,
)

_MINIMAL_HERO_PAYLOAD = {
    "id": 1,
    "name": "npc_dota_hero_antimage",
    "localized_name": "Anti-Mage",
    "primary_attr": "agi",
    "attack_type": "Melee",
    "roles": ["Carry", "Escape"],
}

# Shared falsy-default fields observed on real recipe/token-shaped dotaconstants entries.
_FALSY_ITEM_DEFAULTS = {
    "notes": "",
    "attrib": [],
    "mc": False,
    "hc": False,
    "cd": False,
    "lore": "",
    "components": None,
    "created": False,
    "charges": False,
}


@pytest.fixture
def assembler() -> Assembler:
    return Assembler()


def test_item_record_from_raw_preserves_aliases_and_raw_payload():
    raw = {
        "id": "42",
        "dname": "Arcane Blink",
        "img": "/apps/dota2/images/items/arcane_blink_png.png",
        "mc": "25",
        "hc": "0",
        "cd": "7",
        "bkb_pierce": "yes",
        "description": "Teleport with arcane power.",
    }

    record = ItemRecord.from_raw(raw)

    assert record.id == 42
    assert record.name == "Arcane Blink"
    assert record.dname == "Arcane Blink"
    assert record.mc == "25"
    assert record.hc == "0"
    assert record.cd == "7"
    assert record.bkbpierce == "yes"
    assert record.desc == "Teleport with arcane power."
    assert record.raw == raw


def test_normalize_item_builds_typed_item_from_raw_payload(assembler):
    raw = {
        "id": "1",
        "name": "blink",
        "dname": "Blink Dagger",
        "img": "/apps/dota2/images/items/blink_png.png",
        "cost": "2250",
        "created": "yes",
        "mc": "0",
        "hc": "false",
        "cd": "15",
        "hint": ["Blink to a target point."],
        "notes": "Disabled by recent damage.",
        "desc": "Short distance teleport.",
        "qual": "component",
        "dmg_type": "Magical",
        "dispellable": "No",
        "target_team": ["Friendly"],
        "behavior": "Point Target, Instant Cast",
        "charges": "0",
        "bkbpierce": "no",
        "tier": "1",
        "attrib": [{"key": "blink_range", "value": "1200", "display": "range"}],
        "abilities": [
            {
                "type": "active",
                "title": "Blink",
                "description": "Teleport to a target point.",
            },
            {
                "type": "invalid",
                "title": "Ignored",
                "description": "Should not be included.",
            },
        ],
        "target_type": ["Hero", "Tree", "Unknown"],
        "components": ["staff_of_wizardry", None],
    }

    item = assembler.normalize_item(raw)

    assert item.id == 1
    assert item.name == "blink"
    assert item.descriptive_name == "Blink Dagger"
    assert item.cost == 2250
    assert item.created is True
    assert item.mana_cost == 0
    assert item.health_cost is False
    assert item.cooldown == 15
    assert item.description == "Short distance teleport."
    assert item.notes == "Disabled by recent damage."
    assert item.hints == ["Blink to a target point."]
    assert item.quality is ItemQuality.COMPONENT
    assert item.damage_type is DamageType.MAGICAL
    assert item.dispellable is Dispellable.NO
    assert item.target_team is ItemTargetTeam.FRIENDLY
    assert item.behaviors == [
        AbilityBehavior.POINT_TARGET,
        AbilityBehavior.INSTANT_CAST,
    ]
    assert item.charges == 0
    assert item.black_king_bar_pierce is False
    assert item.tier == 1
    assert item.attributes[0].key == "blink_range"
    assert item.attributes[0].value == ["1200"]
    assert len(item.abilities) == 1
    assert item.abilities[0].type is ItemAbilityType.ACTIVE
    assert item.target_types == [ItemTargetType.HERO, ItemTargetType.TREE]
    assert item.components == ["staff_of_wizardry"]
    assert item.raw == raw


def test_normalize_item_defaults_missing_or_unknown_values(assembler):
    item = assembler.normalize_item(
        {
            "id": None,
            "name": None,
            "cost": None,
            "created": None,
            "mc": "unknown",
            "behavior": ["Unknown"],
            "qual": "unknown",
            "target_team": ["Unknown"],
        }
    )

    assert item.id == 0
    assert item.name == ""
    assert item.cost == 0
    assert item.created is False
    assert item.mana_cost is False
    assert item.behaviors is False
    assert item.quality is None
    assert item.target_team is None


# --- Phase A: ItemRecord.from_raw --------------------------------------------------


def test_item_record_alias_precedence_primary_key_wins_when_both_present():
    raw = {
        "id": 1,
        "mc": "10",
        "mana_cost": "999",
        "hc": "5",
        "health_cost": "999",
        "cd": "3",
        "cooldown": "999",
        "bkb_pierce": "yes",
        "bkbpierce": "no",
        "desc": "primary desc",
        "description": "fallback desc",
    }

    record = ItemRecord.from_raw(raw)

    assert record.mc == "10"
    assert record.hc == "5"
    assert record.cd == "3"
    assert record.bkbpierce == "yes"
    assert record.desc == "primary desc"


def test_item_record_alias_fallback_key_used_when_primary_absent():
    raw = {
        "id": 1,
        "mana_cost": "999",
        "health_cost": "888",
        "cooldown": "777",
        "bkbpierce": "no",
        "description": "fallback desc",
    }

    record = ItemRecord.from_raw(raw)

    assert record.mc == "999"
    assert record.hc == "888"
    assert record.cd == "777"
    assert record.bkbpierce == "no"
    assert record.desc == "fallback desc"


def test_item_record_name_fallback_chain():
    both_present = ItemRecord.from_raw(
        {"id": 1, "name": "blink", "dname": "Blink Dagger"}
    )
    assert both_present.name == "blink"

    only_dname = ItemRecord.from_raw({"id": 1, "dname": "Blink Dagger"})
    assert only_dname.name == "Blink Dagger"

    neither = ItemRecord.from_raw({"id": 1})
    assert neither.name == ""


@pytest.mark.parametrize("raw_id", [None, 0, ""])
def test_item_record_id_defaults_to_zero_for_falsy_values(raw_id):
    record = ItemRecord.from_raw({"id": raw_id})
    assert record.id == 0


def test_item_record_id_missing_key_defaults_to_zero():
    assert ItemRecord.from_raw({}).id == 0


def test_item_record_raw_is_an_independent_copy():
    raw = {"id": 1, "name": "blink"}
    record = ItemRecord.from_raw(raw)

    raw["name"] = "mutated"

    assert record.raw["name"] == "blink"


def test_item_record_from_raw_all_defaults():
    record = ItemRecord.from_raw({})

    assert record.id == 0
    assert record.name == ""
    assert record.dname == ""
    assert record.img == ""
    assert record.cost is None
    assert record.created is None
    assert record.mc is None
    assert record.hc is None
    assert record.cd is None
    assert record.charges is None
    assert record.components is None
    assert record.attrib is None
    assert record.abilities is None
    assert record.behavior is None
    assert record.hint is None
    assert record.qual is None
    assert record.dmg_type is None
    assert record.dispellable is None
    assert record.target_team is None
    assert record.target_type is None
    assert record.tier is None
    assert record.bkbpierce is None
    assert record.desc is None
    assert record.notes is None
    assert record.lore is None
    assert record.raw == {}


def test_item_record_recipe_shaped_payload_has_no_qual_or_abilities():
    # Real dotaconstants entry (recipe_arcane_blink): recipes omit qual/abilities entirely.
    raw = {
        "id": 606,
        "img": "/apps/dota2/images/dota_react/items/recipe.png?t=1593393829403",
        "dname": "Arcane Blink Recipe",
        "cost": 1750,
        "behavior": False,
        "notes": "",
        "attrib": [],
        "mc": False,
        "hc": False,
        "cd": False,
        "lore": "",
        "components": None,
        "created": False,
        "charges": False,
    }

    record = ItemRecord.from_raw(raw)

    assert record.qual is None
    assert record.abilities is None


# --- Phase B: Assembler private normalization helpers -------------------------------


@pytest.mark.parametrize("value", [True, False])
def test_normalize_bool_passthrough_for_bools(value, assembler):
    assert assembler._normalize_bool(value) is value


@pytest.mark.parametrize("value", ["yes", "true", "1", "YES", " True "])
def test_normalize_bool_truthy_strings(value, assembler):
    assert assembler._normalize_bool(value) is True


@pytest.mark.parametrize("value", ["no", "false", "0", "NO", " False "])
def test_normalize_bool_falsy_strings(value, assembler):
    assert assembler._normalize_bool(value) is False


@pytest.mark.parametrize(
    "value,expected", [(1, True), (0, False), (2.0, True), (0.0, False)]
)
def test_normalize_bool_numeric_values(value, expected, assembler):
    assert assembler._normalize_bool(value) is expected


def test_normalize_bool_unrecognized_string_and_none_return_default(assembler):
    assert assembler._normalize_bool("maybe") is None
    assert assembler._normalize_bool("maybe", default=False) is False
    assert assembler._normalize_bool(None) is None
    assert assembler._normalize_bool(None, default=True) is True


def test_normalize_int_none_returns_default(assembler):
    assert assembler._normalize_int(None) is None
    assert assembler._normalize_int(None, default=7) == 7


def test_normalize_int_passthrough_and_coercion(assembler):
    assert assembler._normalize_int(5) == 5
    assert assembler._normalize_int(3.9) == 3
    assert assembler._normalize_int("42") == 42
    assert assembler._normalize_int("  42  ") == 42
    assert assembler._normalize_int("not a number") is None
    assert assembler._normalize_int("not a number", default=-1) == -1


def test_normalize_bool_or_int_checks_bool_before_int(assembler):
    assert assembler._normalize_bool_or_int(True) is True
    assert assembler._normalize_bool_or_int(False) is False
    assert assembler._normalize_bool_or_int(5) == 5
    assert assembler._normalize_bool_or_int(5.0) == 5
    assert assembler._normalize_bool_or_int("yes") is True
    assert assembler._normalize_bool_or_int("no") is False
    assert assembler._normalize_bool_or_int("10") == 10
    assert assembler._normalize_bool_or_int("garbage") is None
    assert assembler._normalize_bool_or_int("garbage", default=False) is False


def test_normalize_str_none_passthrough_and_coercion(assembler):
    assert assembler._normalize_str(None) is None
    assert assembler._normalize_str("blink") == "blink"
    assert assembler._normalize_str(42) == "42"
    assert assembler._normalize_str(True) == "True"


def test_normalize_enum_exact_match_list_and_invalid(assembler):
    assert assembler._normalize_enum("Yes", Dispellable) is Dispellable.YES
    assert assembler._normalize_enum(["Unknown", "Yes"], Dispellable) is Dispellable.YES
    assert assembler._normalize_enum(["Unknown", "Also Unknown"], Dispellable) is None
    assert assembler._normalize_enum("Unknown", Dispellable) is None
    assert assembler._normalize_enum(None, Dispellable) is None


def test_normalize_str_list_variants(assembler):
    assert assembler._normalize_str_list(None) == []
    assert assembler._normalize_str_list(["a", None, "b"]) == ["a", "b"]
    assert assembler._normalize_str_list("Friendly") == ["Friendly"]


def test_normalize_dict_list_filters_non_dict_entries(assembler):
    assert assembler._normalize_dict_list("not a list") == []
    assert assembler._normalize_dict_list(
        [{"key": "a"}, "not a dict", {"key": "b"}]
    ) == [
        {"key": "a"},
        {"key": "b"},
    ]


def test_normalize_attributes_defaults_missing_fields(assembler):
    attributes = assembler._normalize_attributes(
        [{"value": "10"}, {"key": "range", "value": "1200", "display": "Range"}]
    )

    assert attributes[0].key == ""
    assert attributes[0].value == ["10"]
    assert attributes[0].display is None
    assert attributes[1].display == "Range"


def test_normalize_abilities_covers_all_real_ability_types(assembler):
    # active/passive/use/upgrade/toggle are all observed in items.json (e.g. rapier's "toggle").
    raw_abilities = [
        {"type": "active", "title": "A", "description": "a"},
        {"type": "passive", "title": "P", "description": "p"},
        {"type": "use", "title": "U", "description": "u"},
        {"type": "upgrade", "title": "Up", "description": "up"},
        {"type": "toggle", "title": "T", "description": "t"},
        {"type": "invalid", "title": "Bad", "description": "bad"},
        {"title": "Missing Type"},
    ]

    abilities = assembler._normalize_abilities(raw_abilities)

    assert [ability.type for ability in abilities] == [
        ItemAbilityType.ACTIVE,
        ItemAbilityType.PASSIVE,
        ItemAbilityType.USE,
        ItemAbilityType.UPGRADE,
        ItemAbilityType.TOGGLE,
    ]


def test_normalize_abilities_defaults_missing_title_and_description(assembler):
    abilities = assembler._normalize_abilities([{"type": "active"}])
    assert abilities[0].title == ""
    assert abilities[0].description == ""


@pytest.mark.parametrize(
    "value,expected",
    [
        (True, True),
        (False, False),
        ("Point Target", [AbilityBehavior.POINT_TARGET]),
        (
            "Point Target, Instant Cast",
            [AbilityBehavior.POINT_TARGET, AbilityBehavior.INSTANT_CAST],
        ),
        # Real shape (e.g. faerie_fire): behavior as a JSON list of strings, not a comma string.
        (
            ["Instant Cast", "No Target"],
            [AbilityBehavior.INSTANT_CAST, AbilityBehavior.NO_TARGET],
        ),
        ([], False),
    ],
)
def test_normalize_behaviors_variants(value, expected, assembler):
    assert assembler._normalize_behaviors(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Friendly", ItemTargetTeam.FRIENDLY),
        # Real value from ethereal_blade: only "Enemy" is captured, "Friendly" is silently dropped.
        (["Enemy", "Friendly"], ItemTargetTeam.ENEMY),
        ([], None),
        ("Both", ItemTargetTeam.BOTH),
    ],
)
def test_normalize_target_team_variants(value, expected, assembler):
    assert assembler._normalize_target_team(value) is expected


@pytest.mark.parametrize(
    "value,expected",
    [
        ("Hero", [ItemTargetType.HERO]),
        ([], []),
    ],
)
def test_normalize_target_types_variants(value, expected, assembler):
    assert assembler._normalize_target_types(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, []),
        (["blink", None, "reaver"], ["blink", "reaver"]),
        # Real items (pipe, urn_of_shadows, hydras_breath) have a literal "" entry;
        # it names no item, so blank and whitespace-only entries are dropped.
        (["ring_of_tarrasque", "cloak", ""], ["ring_of_tarrasque", "cloak"]),
        (["cloak", "  ", ""], ["cloak"]),
    ],
)
def test_normalize_components_variants(value, expected, assembler):
    assert assembler._normalize_components(value) == expected


# --- Phase C: Assembler.normalize_item end-to-end contract --------------------------


def test_normalize_item_recipe_shaped_payload_defaults(assembler):
    raw = {
        **_FALSY_ITEM_DEFAULTS,
        "id": 606,
        "name": "recipe_arcane_blink",
        "dname": "Arcane Blink Recipe",
        "cost": 1750,
        "behavior": False,
    }

    item = assembler.normalize_item(raw)

    assert item.quality is None
    assert item.abilities == []
    assert item.behaviors is False
    assert item.components == []


def test_normalize_item_handles_keys_missing_entirely_not_just_null(assembler):
    # recipe_iron_talon-shaped: hc and charges keys are entirely absent, not explicit null.
    # (Intentionally not built from _FALSY_ITEM_DEFAULTS: it must omit hc/charges, not set them.)
    raw = {
        "id": 238,
        "name": "recipe_iron_talon",
        "dname": "Iron Talon Recipe",
        "cost": 125,
        "desc": "",
        "notes": "",
        "attrib": [],
        "mc": False,
        "cd": False,
        "lore": "",
        "components": None,
        "created": False,
    }

    item = assembler.normalize_item(raw)

    assert item.health_cost is False
    assert item.charges is False


def test_normalize_item_neutral_token_null_cost_and_absent_quality(assembler):
    raw = {
        **_FALSY_ITEM_DEFAULTS,
        "id": 2091,
        "name": "tier1_token",
        "dname": "Tier 1 Token",
        "cost": None,
        "behavior": "No Target",
    }

    item = assembler.normalize_item(raw)

    assert item.cost == 0
    assert item.quality is None


@pytest.mark.parametrize(
    "name,expected",
    [
        ("mechanical_arm", "Mechanical Arm"),
        ("horizon", "Horizon"),
        ("greater_mango", "Greater Mango"),
        ("super_blink", "Super Blink"),
        ("miniboss_minion_summoner", "Miniboss Minion Summoner"),
    ],
)
def test_normalize_item_humanizes_name_when_dname_is_absent(name, expected, assembler):
    item = assembler.normalize_item({"id": 1, "name": name, "cost": 0})

    assert item.name == expected
    assert item.descriptive_name == ""


def test_normalize_item_name_unaffected_when_dname_present(assembler):
    item = assembler.normalize_item(
        {"id": 1, "name": "blink", "dname": "Blink Dagger", "cost": 2250}
    )

    assert item.name == "blink"
    assert item.descriptive_name == "Blink Dagger"


def test_normalize_item_consumable_laning_quality(assembler):
    item = assembler.normalize_item(
        {"id": 218, "name": "ward_dispenser", "qual": "consumable;laning", "cost": 50}
    )

    assert item.quality is ItemQuality.CONSUMABLE_LANING


def test_normalize_item_target_team_and_target_type_as_bare_strings(assembler):
    item = assembler.normalize_item(
        {
            "id": 4,
            "name": "chainmail",
            "dname": "Chainmail",
            "target_team": "Friendly",
            "target_type": "Hero",
            "cost": 500,
        }
    )

    assert item.target_team is ItemTargetTeam.FRIENDLY
    assert item.target_types == [ItemTargetType.HERO]


def test_normalize_item_target_type_multi_value_list_retains_order(assembler):
    item = assembler.normalize_item(
        {
            "id": 1123,
            "name": "blood_grenade",
            "dname": "Blood Grenade",
            "target_team": "Enemy",
            "target_type": ["Hero", "Basic"],
            "cost": 50,
        }
    )

    assert item.target_types == [ItemTargetType.HERO, ItemTargetType.BASIC]


def test_normalize_item_strong_dispels_only(assembler):
    item = assembler.normalize_item(
        {
            "id": 96,
            "name": "sheepstick",
            "dname": "Scythe of Vyse",
            "dispellable": "Strong Dispels Only",
            "cost": 5200,
        }
    )

    assert item.dispellable is Dispellable.STRONG_DISPELS_ONLY


@pytest.mark.parametrize("quality_value", [quality.value for quality in ItemQuality])
def test_normalize_item_resolves_every_item_quality_enum_value(
    quality_value, assembler
):
    item = assembler.normalize_item(
        {
            "id": 1,
            "name": "test_item",
            "dname": "Test Item",
            "qual": quality_value,
            "cost": 0,
        }
    )

    assert item.quality is ItemQuality(quality_value)


def test_item_raw_excluded_from_equality_and_repr(assembler):
    base = {"id": 1, "name": "blink", "dname": "Blink Dagger", "cost": 2250}
    item_a = assembler.normalize_item({**base, "raw_marker": "a"})
    item_b = assembler.normalize_item({**base, "raw_marker": "b"})

    assert item_a == item_b
    assert "raw=" not in repr(item_a)


def test_item_as_dict_returns_a_copy_of_raw(assembler):
    item = assembler.normalize_item(
        {"id": 1, "name": "blink", "dname": "Blink Dagger", "cost": 2250}
    )

    as_dict = item.as_dict()
    as_dict["mutated"] = True

    assert "mutated" not in item.raw


def test_normalize_record_delegates_to_item_record_from_raw(assembler):
    raw = {"id": 1, "name": "blink"}
    assert assembler.normalize_record(raw) == ItemRecord.from_raw(raw)


def test_list_items_preserves_order_and_count_for_mixed_input(assembler):
    raw_dict = {"id": 1, "name": "blink", "dname": "Blink Dagger"}
    raw_record = ItemRecord.from_raw({"id": 2, "name": "reaver", "dname": "Reaver"})

    items = assembler.list_items([raw_dict, raw_record])

    assert [item.id for item in items] == [1, 2]
    assert [item.name for item in items] == ["blink", "reaver"]


def test_get_item_is_equivalent_to_normalize_item(assembler):
    raw = {"id": 1, "name": "blink", "dname": "Blink Dagger"}

    assert assembler.get_item(raw) == assembler.normalize_item(raw)


def test_normalize_item_accepts_pre_built_item_record_directly(assembler):
    record = ItemRecord(id=99, name="custom", dname="Custom Item", raw={"custom": True})

    item = assembler.normalize_item(record)

    assert item.id == 99
    assert item.descriptive_name == "Custom Item"
    assert item.raw == {"custom": True}


def test_normalize_hero_coerces_enum_fields_from_raw_strings(assembler):
    hero = assembler.normalize_hero(_MINIMAL_HERO_PAYLOAD)

    assert hero.primary_attribute is HeroPrimaryAttribute.AGILITY
    assert hero.attack_type is HeroAttackType.MELEE
    assert hero.roles == [HeroRole.CARRY, HeroRole.ESCAPE]
    assert all(isinstance(role, HeroRole) for role in hero.roles)


def test_normalize_hero_defaults_missing_optional_numeric_fields(assembler):
    hero = assembler.normalize_hero(_MINIMAL_HERO_PAYLOAD)

    assert hero.base_health == 0
    assert hero.base_health_regen == 0.0
    assert hero.turn_rate is None
    assert hero.captains_mode_enabled is False
    assert hero.roles == [HeroRole.CARRY, HeroRole.ESCAPE]


def test_normalize_hero_preserves_raw_payload(assembler):
    hero = assembler.normalize_hero(_MINIMAL_HERO_PAYLOAD)

    assert hero.raw == _MINIMAL_HERO_PAYLOAD


@pytest.mark.parametrize(
    "missing_field",
    ["id", "name", "localized_name", "primary_attr", "attack_type"],
)
def test_normalize_hero_raises_on_missing_identity_fields(missing_field, assembler):
    payload = {**_MINIMAL_HERO_PAYLOAD}
    del payload[missing_field]

    with pytest.raises(OpenDotaError):
        assembler.normalize_hero(payload)


def test_normalize_hero_ignores_unknown_extra_keys(assembler):
    payload = {**_MINIMAL_HERO_PAYLOAD, "some_future_field": "unexpected"}

    hero = assembler.normalize_hero(payload)

    assert hero.id == 1
    assert hero.raw["some_future_field"] == "unexpected"


# --- Hero abilities / talents -------------------------------------------------------

_BERSERKERS_CALL_RAW = {
    "dname": "Berserker's Call",
    "behavior": "No Target",
    "desc": "Axe taunts nearby enemy units.",
    "attrib": [
        {"key": "radius", "header": "RADIUS:", "value": "315"},
        {
            "key": "bonus_armor",
            "header": "BONUS ARMOR:",
            "value": ["12", "13", "14", "15"],
        },
        {
            "key": "abilitycastpoint",
            "header": "CAST TIME:",
            "value": "0.3",
            "generated": True,
        },
    ],
    "mc": ["90", "100", "110", "120"],
    "cd": ["18", "16", "14", "12"],
}


def test_normalize_hero_ability_resolves_header_list_values_and_generated_flag(
    assembler,
):
    ability = assembler.normalize_hero_ability(
        "axe_berserkers_call", _BERSERKERS_CALL_RAW
    )

    assert ability.name == "axe_berserkers_call"
    assert ability.title == "Berserker's Call"
    assert ability.behaviors == [AbilityBehavior.NO_TARGET]
    assert ability.attributes[0].display == "RADIUS:"
    assert ability.attributes[0].value == ["315"]
    assert ability.attributes[1].value == ["12", "13", "14", "15"]
    assert ability.attributes[1].generated is False
    assert ability.attributes[2].generated is True
    assert ability.mana_cost == [90.0, 100.0, 110.0, 120.0]
    assert ability.cooldown == [18.0, 16.0, 14.0, 12.0]


def test_normalize_hero_ability_falls_back_to_humanized_name_when_unresolved(
    assembler,
):
    ability = assembler.normalize_hero_ability("axe_unknown_spell", None)

    assert ability.name == "axe_unknown_spell"
    assert ability.title == "Axe Unknown Spell"
    assert ability.description == ""
    assert ability.behaviors is False
    assert ability.attributes == []
    assert ability.mana_cost == []
    assert ability.cooldown == []


def test_normalize_hero_ability_normalizes_flat_scalar_cost_and_cooldown(assembler):
    ability = assembler.normalize_hero_ability(
        "axe_counter_helix", {"dname": "Counter Helix", "cd": "0.3"}
    )

    assert ability.mana_cost == []
    assert ability.cooldown == [0.3]


def test_normalize_hero_ability_skips_unparseable_cost_and_cooldown_values(assembler):
    ability = assembler.normalize_hero_ability(
        "phantom_lancer_juxtapose",
        {"dname": "Juxtapose", "mc": "undefined", "cd": "undefined"},
    )

    assert ability.mana_cost == []
    assert ability.cooldown == []


def test_normalize_hero_ability_skips_unparseable_entries_within_a_list(assembler):
    ability = assembler.normalize_hero_ability(
        "some_spell", {"dname": "Some Spell", "cd": ["10", "undefined", "5"]}
    )

    assert ability.cooldown == [10.0, 5.0]


def test_normalize_hero_ability_reads_is_innate_directly(assembler):
    innate = assembler.normalize_hero_ability(
        "axe_one_man_army", {"dname": "One Man Army", "is_innate": True}
    )
    not_innate = assembler.normalize_hero_ability(
        "axe_berserkers_call", _BERSERKERS_CALL_RAW
    )

    assert innate.is_innate is True
    assert not_innate.is_innate is False


def test_normalize_hero_talent_parses_name_and_level(assembler):
    talent = assembler.normalize_hero_talent(
        {"name": "special_bonus_strength_15", "level": 3}
    )

    assert talent == HeroTalent(
        name="special_bonus_strength_15", level=3, title="Special Bonus Strength 15"
    )


def test_normalize_hero_talent_resolves_title_from_abilities_by_name(assembler):
    talent = assembler.normalize_hero_talent(
        {"name": "special_bonus_strength_15", "level": 3},
        abilities_by_name={
            "special_bonus_strength_15": {"dname": "+15 Strength"},
        },
    )

    assert talent.title == "+15 Strength"


def test_normalize_hero_builds_abilities_and_talents_from_merged_payload(assembler):
    payload = {
        **_MINIMAL_HERO_PAYLOAD,
        "abilities": ["axe_berserkers_call", "axe_unknown_spell"],
        "talents": [{"name": "special_bonus_strength_15", "level": 3}],
    }

    hero = assembler.normalize_hero(
        payload, abilities_by_name={"axe_berserkers_call": _BERSERKERS_CALL_RAW}
    )

    assert [a.name for a in hero.abilities] == [
        "axe_berserkers_call",
        "axe_unknown_spell",
    ]
    assert hero.abilities[0].title == "Berserker's Call"
    assert hero.abilities[1].title == "Axe Unknown Spell"
    assert hero.talents == [
        HeroTalent(
            name="special_bonus_strength_15",
            level=3,
            title="Special Bonus Strength 15",
        )
    ]


def test_normalize_hero_flattens_nested_ability_name_lists(assembler):
    payload = {
        **_MINIMAL_HERO_PAYLOAD,
        "abilities": [
            "monkey_king_wukongs_command",
            ["monkey_king_untransform", "monkey_king_transfiguration"],
        ],
    }

    hero = assembler.normalize_hero(payload)

    assert [a.name for a in hero.abilities] == [
        "monkey_king_wukongs_command",
        "monkey_king_untransform",
        "monkey_king_transfiguration",
    ]


def test_normalize_hero_defaults_abilities_and_talents_to_empty_when_absent(assembler):
    hero = assembler.normalize_hero(_MINIMAL_HERO_PAYLOAD)

    assert hero.abilities == []
    assert hero.talents == []


def test_normalize_hero_defaults_lore_to_empty_string_when_absent(assembler):
    hero = assembler.normalize_hero(_MINIMAL_HERO_PAYLOAD)

    assert hero.lore == ""


def test_normalize_hero_reads_lore_from_merged_payload(assembler):
    hero = assembler.normalize_hero({**_MINIMAL_HERO_PAYLOAD, "lore": "A grim tale."})

    assert hero.lore == "A grim tale."


def test_hero_innate_abilities_property_filters_correctly(assembler):
    payload = {
        **_MINIMAL_HERO_PAYLOAD,
        "abilities": ["axe_berserkers_call", "axe_one_man_army"],
    }

    hero = assembler.normalize_hero(
        payload,
        abilities_by_name={
            "axe_berserkers_call": _BERSERKERS_CALL_RAW,
            "axe_one_man_army": {"dname": "One Man Army", "is_innate": True},
        },
    )

    assert [a.name for a in hero.innate_abilities] == ["axe_one_man_army"]


def test_hero_innate_abilities_property_empty_when_none_are_innate(assembler):
    hero = assembler.normalize_hero(
        {
            **_MINIMAL_HERO_PAYLOAD,
            "abilities": ["axe_berserkers_call"],
        },
        abilities_by_name={"axe_berserkers_call": _BERSERKERS_CALL_RAW},
    )

    assert hero.innate_abilities == []


def test_normalize_hero_end_to_end_with_real_axe_fixtures(
    assembler,
    real_heroes_json,
    real_hero_abilities_json,
    real_abilities_json,
    real_hero_lore_json,
):
    axe_constants = next(
        entry
        for entry in real_heroes_json.values()
        if entry["name"] == "npc_dota_hero_axe"
    )
    axe_hero_abilities = real_hero_abilities_json["npc_dota_hero_axe"]
    merged = {
        **axe_constants,
        "abilities": axe_hero_abilities["abilities"],
        "talents": axe_hero_abilities["talents"],
        "lore": real_hero_lore_json["axe"],
    }

    axe = assembler.normalize_hero(merged, abilities_by_name=real_abilities_json)

    assert axe.name == "npc_dota_hero_axe"
    assert [a.name for a in axe.innate_abilities] == ["axe_one_man_army"]
    assert len(axe.talents) == 8
    assert all(talent.title for talent in axe.talents)
    assert any(a.name == "axe_berserkers_call" for a in axe.abilities)
    assert axe.lore == real_hero_lore_json["axe"]
    assert axe.lore != ""

    berserkers_call = next(a for a in axe.abilities if a.name == "axe_berserkers_call")
    assert berserkers_call.mana_cost == [90.0, 100.0, 110.0, 120.0]
    assert berserkers_call.cooldown == [18.0, 16.0, 14.0, 12.0]
    counter_helix = next(a for a in axe.abilities if a.name == "axe_counter_helix")
    assert counter_helix.cooldown == [0.3]


_HERO_STATS_PAYLOAD = {
    "id": 1,
    "name": "npc_dota_hero_antimage",
    "localized_name": "Anti-Mage",
    "1_pick": 16301,
    "1_win": 8008,
    "2_pick": 53493,
    "2_win": 26663,
    "8_pick": 0,
    "8_win": 0,
    "turbo_picks": 255234,
    "turbo_picks_trend": [46526, 28839, 33580],
    "turbo_wins": 126981,
    "turbo_wins_trend": [23352, 14425, 16661],
    "pro_pick": 2,
    "pro_win": 1,
    "pro_ban": 1,
    "pub_pick": 521236,
    "pub_pick_trend": [98152, 60914, 67692],
    "pub_win": 259663,
    "pub_win_trend": [48829, 30383, 33809],
}


def _stats_hero(assembler, hero_id: int = 1, name: str = "npc_dota_hero_antimage"):
    return assembler.normalize_hero(
        {
            "id": hero_id,
            "name": name,
            "localized_name": f"Hero {hero_id}",
            "primary_attr": "agi",
            "attack_type": "Melee",
            "roles": ["Carry"],
        }
    )


def test_normalize_hero_stats_builds_typed_model(assembler):
    hero = _stats_hero(assembler)
    stats = assembler.normalize_hero_stats(_HERO_STATS_PAYLOAD, hero=hero)

    assert stats.hero is hero
    assert stats.hero_id == 1
    assert stats.hero_name == "npc_dota_hero_antimage"
    assert stats.pub_picks == 521236
    assert stats.pub_wins == 259663
    assert stats.turbo_picks == 255234
    assert stats.turbo_wins == 126981
    assert stats.pro_picks == 2
    assert stats.pro_wins == 1
    assert stats.pro_bans == 1
    assert stats.pub_picks_trend == [98152, 60914, 67692]
    assert stats.turbo_wins_trend == [23352, 14425, 16661]
    assert stats.raw == _HERO_STATS_PAYLOAD
    assert stats.as_dict() == _HERO_STATS_PAYLOAD


def test_normalize_hero_stats_folds_flat_bracket_keys_into_typed_entries(assembler):
    stats = assembler.normalize_hero_stats(
        _HERO_STATS_PAYLOAD, hero=_stats_hero(assembler)
    )

    brackets = {entry.bracket: entry for entry in stats.brackets}
    assert set(brackets) == {
        HeroSkillBracket.HERALD,
        HeroSkillBracket.GUARDIAN,
        HeroSkillBracket.IMMORTAL,
    }
    assert brackets[HeroSkillBracket.HERALD].picks == 16301
    assert brackets[HeroSkillBracket.HERALD].wins == 8008
    # Immortal is present in the payload but always zeroed by the public API.
    assert brackets[HeroSkillBracket.IMMORTAL].picks == 0
    assert brackets[HeroSkillBracket.IMMORTAL].win_rate is None


def test_normalize_hero_stats_computes_win_rates(assembler):
    stats = assembler.normalize_hero_stats(
        _HERO_STATS_PAYLOAD, hero=_stats_hero(assembler)
    )

    assert stats.pub_win_rate == pytest.approx(259663 / 521236)
    assert stats.turbo_win_rate == pytest.approx(126981 / 255234)
    assert stats.pro_win_rate == pytest.approx(0.5)

    herald = next(e for e in stats.brackets if e.bracket is HeroSkillBracket.HERALD)
    assert herald.win_rate == pytest.approx(8008 / 16301)


def test_normalize_hero_stats_win_rates_are_none_without_picks(assembler):
    stats = assembler.normalize_hero_stats(
        {"id": 1, "name": "npc_dota_hero_antimage"}, hero=_stats_hero(assembler)
    )

    assert stats.brackets == []
    assert stats.pub_win_rate is None
    assert stats.turbo_win_rate is None
    assert stats.pro_win_rate is None
    assert stats.pub_picks == 0


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "npc_dota_hero_antimage"},
        {"id": 1},
        {"id": None, "name": "npc_dota_hero_antimage"},
        {"id": 1, "name": ""},
    ],
)
def test_normalize_hero_stats_requires_id_and_name(assembler, payload):
    with pytest.raises(OpenDotaError, match="Cannot build HeroStats"):
        assembler.normalize_hero_stats(payload, hero=_stats_hero(assembler))


def test_list_hero_stats_preserves_order_and_attaches_heroes(assembler):
    second = {**_HERO_STATS_PAYLOAD, "id": 2, "name": "npc_dota_hero_axe"}
    heroes = {
        1: _stats_hero(assembler, 1),
        2: _stats_hero(assembler, 2, "npc_dota_hero_axe"),
    }

    stats = assembler.list_hero_stats(
        [_HERO_STATS_PAYLOAD, second], heroes_by_id=heroes
    )

    assert [entry.hero_id for entry in stats] == [1, 2]
    assert [entry.hero for entry in stats] == [heroes[1], heroes[2]]


def test_list_hero_stats_drops_unknown_heroes_with_one_warning(assembler, caplog):
    raw = [
        _HERO_STATS_PAYLOAD,
        {**_HERO_STATS_PAYLOAD, "id": 9002, "name": "npc_dota_hero_b"},
        {**_HERO_STATS_PAYLOAD, "id": 9001, "name": "npc_dota_hero_a"},
    ]

    with caplog.at_level(logging.WARNING, logger="opendota_sdk"):
        stats = assembler.list_hero_stats(raw, heroes_by_id={1: _stats_hero(assembler)})

    assert [entry.hero_id for entry in stats] == [1]
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (
            logging.WARNING,
            (
                "Hero statistics reference 2 hero id(s) missing from the hero "
                "constants (9001, 9002); leaving them out"
            ),
        )
    ]


def test_list_hero_stats_logs_nothing_when_everything_resolves(assembler, caplog):
    with caplog.at_level(logging.WARNING, logger="opendota_sdk"):
        assembler.list_hero_stats(
            [_HERO_STATS_PAYLOAD], heroes_by_id={1: _stats_hero(assembler)}
        )

    assert caplog.records == []


def test_list_hero_stats_still_requires_id_and_name(assembler):
    with pytest.raises(OpenDotaError, match="Cannot build HeroStats"):
        assembler.list_hero_stats([{"name": "x"}], heroes_by_id={})


def test_normalize_int_list_skips_unparseable_entries(assembler):
    assert assembler._normalize_int_list([1, "2", None, "nope", 3.7]) == [1, 2, 3]
    assert assembler._normalize_int_list(None) == []
    assert assembler._normalize_int_list(5) == [5]


# --- Hero item popularity --------------------------------------------------------


@pytest.fixture
def popularity_items(assembler):
    raw = [
        {"id": 1, "name": "blink", "dname": "Blink Dagger", "cost": 2250},
        {"id": 16, "name": "branches", "dname": "Iron Branch", "cost": 50},
        {"id": 29, "name": "boots", "dname": "Boots of Speed", "cost": 500},
        {"id": 145, "name": "bfury", "dname": "Battle Fury", "cost": 4100},
    ]
    return {item.id: item for item in assembler.list_items(raw)}


def test_item_popularity_resolves_ids_to_items(assembler, popularity_items):
    popularity = assembler.normalize_hero_item_popularity(
        {
            "start_game_items": {"16": 167},
            "early_game_items": {"29": 98},
            "mid_game_items": {"145": 95},
            "late_game_items": {"1": 12},
        },
        hero_id=1,
        items_by_id=popularity_items,
    )

    assert popularity.hero_id == 1
    assert popularity.start_game[0].item.descriptive_name == "Iron Branch"
    assert popularity.start_game[0].purchases == 167
    assert [e.item.name for e in popularity.early_game] == ["boots"]
    assert [e.item.name for e in popularity.mid_game] == ["bfury"]
    assert [e.item.name for e in popularity.late_game] == ["blink"]


def test_item_popularity_sorts_most_purchased_first_with_stable_ties(
    assembler, popularity_items
):
    popularity = assembler.normalize_hero_item_popularity(
        {"mid_game_items": {"1": 5, "16": 40, "29": 40, "145": 90}},
        hero_id=1,
        items_by_id=popularity_items,
    )

    assert [(e.item.name, e.purchases) for e in popularity.mid_game] == [
        ("bfury", 90),
        ("boots", 40),
        ("branches", 40),
        ("blink", 5),
    ]


def test_item_popularity_missing_phase_is_empty(assembler, popularity_items):
    popularity = assembler.normalize_hero_item_popularity(
        {"start_game_items": {"16": 3}}, hero_id=1, items_by_id=popularity_items
    )

    assert popularity.early_game == []
    assert popularity.mid_game == []
    assert popularity.late_game == []
    assert not popularity.is_empty


def test_item_popularity_for_unknown_hero_is_empty(assembler, popularity_items):
    """OpenDota answers an unknown hero id with four empty phases and HTTP 200."""
    empty = {
        "start_game_items": {},
        "early_game_items": {},
        "mid_game_items": {},
        "late_game_items": {},
    }

    popularity = assembler.normalize_hero_item_popularity(
        empty, hero_id=99999, items_by_id=popularity_items
    )

    assert popularity.is_empty


def test_item_popularity_drops_unknown_items_with_one_warning(
    assembler, popularity_items, caplog
):
    raw = {
        "start_game_items": {"16": 3, "9001": 7},
        "late_game_items": {"1": 2, "9002": 1, "not-an-id": 4},
    }

    with caplog.at_level(logging.WARNING, logger="opendota_sdk"):
        popularity = assembler.normalize_hero_item_popularity(
            raw, hero_id=1, items_by_id=popularity_items
        )

    assert [e.item.id for e in popularity.start_game] == [16]
    assert [e.item.id for e in popularity.late_game] == [1]
    assert popularity.raw == raw, "dropped ids stay available on raw"
    assert [r.getMessage() for r in caplog.records] == [
        (
            "Item popularity for hero 1 references 3 item id(s) missing from "
            "/constants/items (9001, 9002, not-an-id); leaving them out"
        )
    ]


def test_item_popularity_logs_nothing_when_everything_resolves(
    assembler, popularity_items, caplog
):
    with caplog.at_level(logging.DEBUG, logger="opendota_sdk"):
        assembler.normalize_hero_item_popularity(
            {"start_game_items": {"16": 3}}, hero_id=1, items_by_id=popularity_items
        )

    assert caplog.records == []


@pytest.mark.parametrize(
    "raw",
    [[], "nope", None, {"mid_game_items": ["145"]}, {"late_game_items": 3}],
)
def test_item_popularity_rejects_malformed_payloads(assembler, popularity_items, raw):
    with pytest.raises(OpenDotaError, match="Cannot build HeroItemPopularity"):
        assembler.normalize_hero_item_popularity(
            raw, hero_id=1, items_by_id=popularity_items
        )
