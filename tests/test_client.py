"""Tests for OpenDota client."""

import asyncio
import inspect
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from opendota_sdk._config import OpenDotaClientConfig
from opendota_sdk._errors import OpenDotaError
from opendota_sdk.assembler import Assembler
from opendota_sdk.client import OpenDotaAsyncClient
from opendota_sdk.enums import (
    HeroAttackType,
    HeroName,
    HeroPrimaryAttribute,
    HeroRole,
    HeroSkillBracket,
    ItemName,
)
from opendota_sdk.models import AbilityBehavior, Hero, HeroStats, HeroTalent, Item


@pytest.mark.asyncio
@patch("opendota_sdk.client.AsyncHTTPTransport")
async def test_async_client_initialization(mock_transport_class):
    """Test async client initialization with config propagation."""
    mock_transport = MagicMock()
    mock_transport_class.return_value = mock_transport

    config = OpenDotaClientConfig(api_key="custom_key")
    client = OpenDotaAsyncClient(config=config)

    assert client._config.api_key == "custom_key"
    mock_transport_class.assert_called_once()


@pytest.mark.asyncio
async def test_get_heroes_returns_typed_hero_models():
    heroes_api = [
        {
            "id": 1,
            "name": "npc_dota_hero_antimage",
            "localized_name": "Anti-Mage",
            "primary_attr": "agi",
            "attack_type": "Melee",
            "roles": ["Carry", "Escape"],
            "legs": 2,
        }
    ]
    heroes_constants = {
        "1": {
            "img": "/apps/dota2/images/heroes/antimage_full.png",
            "icon": "/apps/dota2/images/heroes/icons/antimage.png",
            "base_health": 200,
            "base_health_regen": 1.0,
            "base_mana": 75,
            "base_mana_regen": 0.0,
            "base_armor": 0.0,
            "base_mr": 25,
            "base_attack_min": 29,
            "base_attack_max": 33,
            "base_attack_time": 100,
            "base_str": 21,
            "base_agi": 24,
            "base_int": 12,
            "str_gain": 1.6,
            "agi_gain": 2.8,
            "int_gain": 1.8,
            "attack_point": 0.3,
            "attack_range": 150,
            "projectile_speed": 0,
            "attack_rate": 1.4,
            "move_speed": 310,
            "turn_rate": 0.6,
            "cm_enabled": True,
            "day_vision": 1800,
            "night_vision": 800,
        }
    }

    hero_abilities = {
        "npc_dota_hero_antimage": {
            "abilities": ["antimage_mana_break", "generic_hidden"],
            "talents": [
                {"name": "special_bonus_hp_regen_3", "level": 1},
            ],
        }
    }
    abilities = {
        "antimage_mana_break": {
            "dname": "Mana Break",
            "behavior": "Passive",
            "dmg_type": "Physical",
            "desc": "Burns an opponent's mana on each attack.",
            "attrib": [
                {
                    "key": "percent_damage_per_burn",
                    "header": "MANA BURNED AS DAMAGE:",
                    "value": "60",
                },
                {
                    "key": "mana_per_hit",
                    "header": "MANA BURNED PER HIT:",
                    "value": ["25", "30"],
                },
            ],
        },
    }

    hero_lore = {"antimage": "The monks of Turstarkuri watched..."}

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(
            side_effect=[
                heroes_api,
                heroes_constants,
                hero_abilities,
                abilities,
                hero_lore,
            ]
        )

        heroes = await client.get_heroes()

    assert len(heroes) == 1
    hero = heroes[0]
    assert isinstance(hero, Hero)
    assert hero.localized_name == "Anti-Mage"
    assert hero.image == "/apps/dota2/images/heroes/antimage_full.png"
    assert hero.primary_attribute is HeroPrimaryAttribute.AGILITY
    assert hero.attack_type is HeroAttackType.MELEE
    assert hero.roles == [HeroRole.CARRY, HeroRole.ESCAPE]
    assert all(isinstance(role, HeroRole) for role in hero.roles)

    assert [ability.name for ability in hero.abilities] == [
        "antimage_mana_break",
        "generic_hidden",
    ]
    mana_break = hero.abilities[0]
    assert mana_break.title == "Mana Break"
    assert mana_break.behaviors == [AbilityBehavior.PASSIVE]
    assert mana_break.attributes[1].value == ["25", "30"]
    assert mana_break.attributes[1].display == "MANA BURNED PER HIT:"
    generic_hidden = hero.abilities[1]
    assert generic_hidden.title == "Generic Hidden"
    assert hero.lore == "The monks of Turstarkuri watched..."
    assert hero.talents == [
        HeroTalent(
            name="special_bonus_hp_regen_3",
            level=1,
            title="Special Bonus Hp Regen 3",
        )
    ]


@pytest.mark.asyncio
async def test_get_heroes_caches_after_first_call():
    heroes_api = [
        {
            "id": 1,
            "name": "npc_dota_hero_antimage",
            "localized_name": "Anti-Mage",
            "primary_attr": "agi",
            "attack_type": "Melee",
            "roles": ["Carry"],
            "legs": 2,
        }
    ]
    heroes_constants = {"1": {}}

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=[heroes_api, heroes_constants, {}, {}, {}])

        first = await client.get_heroes()
        second = await client.get_heroes()

    assert first == second
    assert first[0] is second[0]
    assert client._get.await_count == 5


@pytest.mark.asyncio
async def test_get_heroes_raises_opendota_error_on_malformed_hero():
    heroes_api = [{"id": 1, "name": "npc_dota_hero_antimage"}]
    heroes_constants: dict[str, dict] = {}

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=[heroes_api, heroes_constants, {}, {}, {}])

        with pytest.raises(OpenDotaError, match="localized_name"):
            await client.get_heroes()


_ANTIMAGE_HEROES_API = [
    {
        "id": 1,
        "name": "npc_dota_hero_antimage",
        "localized_name": "Anti-Mage",
        "primary_attr": "agi",
        "attack_type": "Melee",
        "roles": ["Carry"],
    }
]
_ANTIMAGE_HEROES_CONSTANTS = {"1": {}}


def _antimage_side_effect() -> list:
    return [_ANTIMAGE_HEROES_API, _ANTIMAGE_HEROES_CONSTANTS, {}, {}, {}]


@pytest.mark.asyncio
async def test_get_hero_by_id_returns_matching_hero():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        hero = await client.get_hero(hero_id=1)

    assert isinstance(hero, Hero)
    assert hero.localized_name == "Anti-Mage"


@pytest.mark.asyncio
async def test_get_hero_by_name_returns_matching_hero():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        hero = await client.get_hero(hero_name="npc_dota_hero_antimage")

    assert isinstance(hero, Hero)
    assert hero.id == 1


@pytest.mark.asyncio
async def test_get_hero_accepts_a_hero_name_member_positionally():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        hero = await client.get_hero(HeroName.ANTI_MAGE)

    assert isinstance(hero, Hero)
    assert hero.id == 1
    assert hero.name == HeroName.ANTI_MAGE


@pytest.mark.asyncio
async def test_get_hero_accepts_an_internal_name_string_positionally():
    # Heroes newer than HeroName can still be looked up by their internal name.
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        hero = await client.get_hero("npc_dota_hero_antimage")

    assert isinstance(hero, Hero)
    assert hero.id == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query", ["Anti-Mage", "anti-mage", "  ANTI MAGE ", "antimage", "Anti_Mage"]
)
async def test_find_hero_matches_display_name_loosely(query):
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        hero = await client.find_hero(query)

    assert hero is client._heroes_by_id[1]


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["Anti", "Sniper", ""])
async def test_find_hero_returns_none_without_exact_match(query):
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        assert await client.find_hero(query) is None


@pytest.mark.asyncio
async def test_find_hero_ignores_apostrophes():
    api = [
        {
            "id": 53,
            "name": "npc_dota_hero_furion",
            "localized_name": "Nature's Prophet",
            "primary_attr": "int",
            "attack_type": "Ranged",
            "roles": ["Carry"],
        }
    ]
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=[api, {"53": {}}, {}, {}, {}])

        hero = await client.find_hero("natures prophet")

    assert hero is not None
    assert hero.id == 53


@pytest.mark.asyncio
async def test_find_hero_shares_the_heroes_cache_under_gather():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        found = await asyncio.gather(
            client.find_hero("Anti-Mage"),
            client.find_hero("antimage"),
            client.get_hero(hero_id=1),
        )

    assert client._get.await_count == 5
    assert found[0] is found[1] is found[2]


@pytest.mark.asyncio
async def test_get_hero_not_found_returns_none():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        hero = await client.get_hero(hero_id=999)

    assert hero is None


@pytest.mark.asyncio
async def test_get_hero_reuses_heroes_cache():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        await client.get_hero(hero_id=1)
        await client.get_hero(hero_name="npc_dota_hero_antimage")

    assert client._get.await_count == 5


@pytest.mark.asyncio
async def test_get_hero_requires_exactly_one_lookup_key():
    async with OpenDotaAsyncClient() as client:
        with pytest.raises(ValueError, match="Either hero_id or hero_name"):
            await client.get_hero()

        with pytest.raises(ValueError, match="Provide either hero_id or hero_name"):
            await client.get_hero(hero_id=1, hero_name="npc_dota_hero_antimage")

        with pytest.raises(ValueError, match="Provide either hero_id or hero_name"):
            await client.get_hero(HeroName.ANTI_MAGE, hero_id=1)


_BLINK_ITEMS_DATA = {"blink": {"id": 1, "dname": "Blink Dagger", "cost": 2250}}


@pytest.mark.asyncio
async def test_get_items_returns_typed_item_models():
    items_data = {
        "blink": {"id": 1, "dname": "Blink Dagger", "cost": 2250},
        "recipe_arcane_blink": {
            "id": 606,
            "dname": "Arcane Blink Recipe",
            "cost": 1750,
            "behavior": False,
        },
    }

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=items_data)

        items = await client.get_items()

    assert len(items) == 2
    assert all(isinstance(item, Item) for item in items)
    assert {item.name for item in items} == {"blink", "recipe_arcane_blink"}


@pytest.mark.asyncio
async def test_get_item_by_id_returns_typed_item_model():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=_BLINK_ITEMS_DATA)

        item = await client.get_item(item_id=1)

    assert isinstance(item, Item)
    assert item.name == "blink"
    assert item.descriptive_name == "Blink Dagger"


@pytest.mark.asyncio
async def test_get_item_by_name_returns_typed_item_model():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=_BLINK_ITEMS_DATA)

        item = await client.get_item(item_name="blink")

    assert isinstance(item, Item)
    assert item.name == "blink"


@pytest.mark.asyncio
async def test_get_item_takes_item_name_member_or_string_positionally():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=_BLINK_ITEMS_DATA)

        by_member = await client.get_item(ItemName.BLINK_DAGGER)
        by_string = await client.get_item("blink")

    assert by_member is not None
    assert by_member is by_string
    assert by_member.name == ItemName.BLINK_DAGGER


def test_get_item_id_is_keyword_only():
    params = inspect.signature(OpenDotaAsyncClient.get_item).parameters

    assert params["item_id"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["item_name"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD


@pytest.mark.asyncio
async def test_get_item_not_found_returns_none():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=_BLINK_ITEMS_DATA)

        item = await client.get_item(item_id=999)

    assert item is None


@pytest.mark.asyncio
async def test_get_item_requires_exactly_one_lookup_key():
    async with OpenDotaAsyncClient() as client:
        with pytest.raises(ValueError, match="Either item_id or item_name"):
            await client.get_item()

        with pytest.raises(ValueError, match="Provide either item_id or item_name"):
            await client.get_item(item_id=1, item_name="blink")


@pytest.mark.asyncio
async def test_get_item_shares_cache_and_identity_with_get_items():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=_BLINK_ITEMS_DATA)

        items = await client.get_items()
        item = await client.get_item(item_id=1)

        client._get.assert_awaited_once()

    assert item is items[0]


@pytest.mark.asyncio
async def test_get_items_calls_transport_exactly_once():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value={})

        await client.get_items()

        client._get.assert_awaited_once_with("/constants/items")


@pytest.mark.asyncio
async def test_get_items_caches_after_first_call():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=_BLINK_ITEMS_DATA)

        first = await client.get_items()
        second = await client.get_items()

    assert first == second
    client._get.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_items_returned_list_mutation_does_not_affect_cache():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=_BLINK_ITEMS_DATA)

        first = await client.get_items()
        first.append(first[0])
        second = await client.get_items()

    assert len(second) == 1


@pytest.mark.asyncio
async def test_get_heroes_returned_list_mutation_does_not_affect_cache():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_antimage_side_effect())

        first = await client.get_heroes()
        first.append(first[0])
        second = await client.get_heroes()

    assert len(second) == 1


@pytest.mark.asyncio
async def test_get_items_concurrent_calls_fetch_only_once():
    async def slow_get(path, **kwargs):
        await asyncio.sleep(0)
        return _BLINK_ITEMS_DATA

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=slow_get)

        results = await asyncio.gather(client.get_items(), client.get_items())

    client._get.assert_awaited_once()
    assert results[0] == results[1]


@pytest.mark.asyncio
async def test_get_heroes_concurrent_calls_fetch_only_once():
    async def slow_get(path, **kwargs):
        await asyncio.sleep(0)
        responses = {
            "/heroes": _ANTIMAGE_HEROES_API,
            "/constants/heroes": _ANTIMAGE_HEROES_CONSTANTS,
        }
        return responses.get(path, {})

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=slow_get)

        results = await asyncio.gather(client.get_heroes(), client.get_heroes())

    assert client._get.await_count == 5
    assert results[0] == results[1]


@pytest.mark.asyncio
async def test_get_items_end_to_end_with_real_transport_and_assembler():
    raw_items_payload = {
        "blink": {"id": 1, "dname": "Blink Dagger", "cost": 2250},
        "recipe_arcane_blink": {
            "id": 606,
            "dname": "Arcane Blink Recipe",
            "cost": 1750,
            "behavior": False,
        },
    }

    async with OpenDotaAsyncClient() as client:
        client._transport.request_json = AsyncMock(return_value=raw_items_payload)

        items = await client.get_items()

    assert len(items) == 2
    assert {item.name for item in items} == {"blink", "recipe_arcane_blink"}


@pytest.mark.asyncio
async def test_get_items_handles_real_items_json_payload(real_items_json):
    async with OpenDotaAsyncClient() as client:
        client._transport.request_json = AsyncMock(return_value=real_items_json)

        items = await client.get_items()

    assert len(items) == len(real_items_json)
    assert all(isinstance(item, Item) for item in items)


_HERO_STATS_API = [
    {
        "id": 1,
        "name": "npc_dota_hero_antimage",
        "1_pick": 16301,
        "1_win": 8008,
        "pub_pick": 521236,
        "pub_win": 259663,
        "pro_pick": 2,
        "pro_win": 1,
        "pro_ban": 1,
    },
    {
        "id": 2,
        "name": "npc_dota_hero_axe",
        "1_pick": 20863,
        "1_win": 10969,
        "pub_pick": 857075,
        "pub_win": 432005,
    },
]


def _stub_stats_heroes(client):
    """Give the client hero constants for ids 1 and 2, as `get_hero_stats()` joins them."""
    heroes = {
        entry["id"]: Assembler().normalize_hero(
            {
                "id": entry["id"],
                "name": entry["name"],
                "localized_name": str(entry["name"])
                .removeprefix("npc_dota_hero_")
                .title(),
                "primary_attr": "agi",
                "attack_type": "Melee",
                "roles": ["Carry"],
            }
        )
        for entry in _HERO_STATS_API
    }
    client.get_heroes = AsyncMock(return_value=list(heroes.values()))
    client._heroes_by_id = heroes


@pytest.mark.asyncio
async def test_get_hero_stats_attaches_the_hero_to_each_entry():
    async with OpenDotaAsyncClient() as client:
        _stub_stats_heroes(client)
        client._get = AsyncMock(return_value=_HERO_STATS_API)

        stats = await client.get_hero_stats()

    assert [entry.hero.localized_name for entry in stats] == ["Antimage", "Axe"]
    assert all(entry.hero is client._heroes_by_id[entry.hero_id] for entry in stats)


@pytest.mark.asyncio
async def test_get_hero_stats_drops_heroes_missing_from_the_constants(caplog):
    async with OpenDotaAsyncClient() as client:
        _stub_stats_heroes(client)
        del client._heroes_by_id[2]
        client._get = AsyncMock(return_value=_HERO_STATS_API)

        stats = await client.get_hero_stats()

    assert [entry.hero_id for entry in stats] == [1]
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "missing from the hero constants (2)" in warnings[0].getMessage()


@pytest.mark.asyncio
async def test_get_hero_stats_returns_typed_models():
    async with OpenDotaAsyncClient() as client:
        _stub_stats_heroes(client)
        client._get = AsyncMock(return_value=_HERO_STATS_API)

        stats = await client.get_hero_stats()

    assert len(stats) == 2
    assert all(isinstance(entry, HeroStats) for entry in stats)
    assert [entry.hero_name for entry in stats] == [
        "npc_dota_hero_antimage",
        "npc_dota_hero_axe",
    ]
    antimage = stats[0]
    assert antimage.pub_picks == 521236
    assert antimage.brackets[0].bracket is HeroSkillBracket.HERALD
    client._get.assert_awaited_once_with("/heroStats")


@pytest.mark.asyncio
async def test_get_hero_stats_caches_and_returns_fresh_lists():
    async with OpenDotaAsyncClient() as client:
        _stub_stats_heroes(client)
        client._get = AsyncMock(return_value=_HERO_STATS_API)

        first = await client.get_hero_stats()
        second = await client.get_hero_stats()

    assert client._get.await_count == 1
    assert first == second
    assert first is not second

    first.clear()
    assert len(second) == 2


@pytest.mark.asyncio
async def test_get_hero_stats_concurrent_calls_fetch_once():
    async def slow_get(path, **kwargs):
        await asyncio.sleep(0.01)
        return _HERO_STATS_API

    async with OpenDotaAsyncClient() as client:
        _stub_stats_heroes(client)
        client._get = AsyncMock(side_effect=slow_get)

        results = await asyncio.gather(client.get_hero_stats(), client.get_hero_stats())

    assert client._get.await_count == 1
    assert results[0] == results[1]


@pytest.mark.asyncio
async def test_get_hero_stat_resolves_by_id():
    async with OpenDotaAsyncClient() as client:
        _stub_stats_heroes(client)
        client._get = AsyncMock(return_value=_HERO_STATS_API)

        found = await client._get_hero_stat(hero_id=2)
        missing = await client._get_hero_stat(hero_id=999)

    assert found is not None
    assert found.hero_name == "npc_dota_hero_axe"
    assert missing is None


def test_per_hero_lookups_are_not_public_client_methods():
    # AGENTS.md §3.6: per-hero data is reached through `Hero`, not the client.
    for name in ("get_hero_stat", "get_hero_item_popularity", "get_hero_matchups"):
        assert not hasattr(OpenDotaAsyncClient, name), name


@pytest.mark.asyncio
async def test_client_passes_concurrency_and_retry_after_to_the_transport():
    client = OpenDotaAsyncClient(max_concurrency=3)
    try:
        assert client._config.max_concurrency == 3
        assert client._transport._slots._value == 3
        assert client._retry_policy.max_retry_after == 120.0
    finally:
        await client.close()

    config = OpenDotaClientConfig(max_retry_after=45.0)
    client = OpenDotaAsyncClient(config=config)
    try:
        assert client._retry_policy.max_retry_after == 45.0
    finally:
        await client.close()


def test_client_rejects_non_positive_concurrency():
    with pytest.raises(ValueError, match="max_concurrency must be at least 1"):
        OpenDotaAsyncClient(max_concurrency=0)


# --- Hero item popularity --------------------------------------------------------

_POPULARITY_ITEMS = {
    "blink": {"id": 1, "dname": "Blink Dagger", "cost": 2250},
    "branches": {"id": 16, "dname": "Iron Branch", "cost": 50},
}


def _popularity_payload(late_game=None):
    return {
        "start_game_items": {"16": 167},
        "early_game_items": {},
        "mid_game_items": {},
        "late_game_items": late_game if late_game is not None else {"1": 12},
    }


def _popularity_get(calls=None, delay=0.0, inflight=None):
    """Path-keyed `_get` stand-in; optionally records calls and peak concurrency."""

    async def fake_get(path, **kwargs):
        if calls is not None:
            calls.append(path)
        if inflight is not None:
            inflight["now"] += 1
            inflight["peak"] = max(inflight["peak"], inflight["now"])
        try:
            await asyncio.sleep(delay)
        finally:
            if inflight is not None:
                inflight["now"] -= 1
        if path == "/constants/items":
            return _POPULARITY_ITEMS
        if path.endswith("/itemPopularity"):
            return _popularity_payload()
        raise AssertionError(f"unexpected path {path}")

    return fake_get


@pytest.mark.asyncio
async def test_get_hero_item_popularity_resolves_items():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_popularity_get())

        popularity = await client._get_hero_item_popularity(hero_id=1)

    assert popularity.hero_id == 1
    assert popularity.start_game[0].item.descriptive_name == "Iron Branch"
    assert popularity.start_game[0].purchases == 167
    assert popularity.late_game[0].item.name == "blink"


@pytest.mark.asyncio
async def test_get_hero_item_popularity_is_cached_per_hero():
    calls = []
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_popularity_get(calls))

        first = await client._get_hero_item_popularity(hero_id=1)
        second = await client._get_hero_item_popularity(hero_id=1)
        await client._get_hero_item_popularity(hero_id=2)

    assert first is second
    assert sorted(calls) == [
        "/constants/items",
        "/heroes/1/itemPopularity",
        "/heroes/2/itemPopularity",
    ], "items fetched once; each hero fetched once"


@pytest.mark.asyncio
async def test_concurrent_calls_for_one_hero_share_one_request():
    calls = []
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=_popularity_get(calls, delay=0.01))

        results = await asyncio.gather(
            *(client._get_hero_item_popularity(hero_id=1) for _ in range(5))
        )

    assert calls.count("/heroes/1/itemPopularity") == 1
    assert all(result is results[0] for result in results)


@pytest.mark.asyncio
async def test_different_heroes_fetch_in_parallel_not_in_series():
    """Per-hero locks: one shared lock would serialize these and peak at 1 in flight."""
    calls = []
    inflight = {"now": 0, "peak": 0}
    async with OpenDotaAsyncClient() as client:
        client.get_items = AsyncMock(return_value=[])
        client._items_by_id = {}
        client._get = AsyncMock(side_effect=_popularity_get(calls, 0.01, inflight))

        await asyncio.gather(
            *(
                client._get_hero_item_popularity(hero_id=hero_id)
                for hero_id in range(1, 6)
            )
        )

    assert len(calls) == 5
    assert inflight["peak"] == 5


@pytest.mark.asyncio
async def test_unknown_hero_item_popularity_is_empty_not_an_error():
    async def fake_get(path, **kwargs):
        if path == "/constants/items":
            return _POPULARITY_ITEMS
        return {
            "start_game_items": {},
            "early_game_items": {},
            "mid_game_items": {},
            "late_game_items": {},
        }

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=fake_get)

        popularity = await client._get_hero_item_popularity(hero_id=99999)

    assert popularity.is_empty
