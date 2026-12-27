"""Tests for a player's hero record: assembly, recorded payloads, client, relationship."""

import asyncio
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from opendota_sdk import HeroName, OpenDotaAsyncClient, OpenDotaError
from opendota_sdk.assembler import Assembler
from opendota_sdk.models import Hero, Player, PlayerHero, PlayerHeroes

API_FIXTURES = Path(__file__).parent / "fixtures" / "opendota_api"
_HERO_NAMES = {1: "Anti-Mage", 2: "Axe", 3: "Bane", 4: "Bloodseeker"}


def _load(name: str) -> list[dict]:
    with (API_FIXTURES / name).open(encoding="utf-8") as handle:
        return json.load(handle)


def _hero(hero_id: int, name: str | None = None) -> Hero:
    return Assembler().normalize_hero(
        {
            "id": hero_id,
            "name": name or f"npc_dota_hero_{hero_id}",
            "localized_name": _HERO_NAMES.get(hero_id, f"Hero {hero_id}"),
            "primary_attr": "agi",
            "attack_type": "Melee",
            "roles": ["Carry"],
        }
    )


def _row(hero_id, games=0, win=0, with_games=0, with_win=0, against=0, against_win=0):
    return {
        "hero_id": hero_id,
        "last_played": 1_700_000_000 if games else 0,
        "games": games,
        "win": win,
        "with_games": with_games,
        "with_win": with_win,
        "against_games": against,
        "against_win": against_win,
    }


@pytest.fixture
def heroes_by_id():
    return {hero_id: _hero(hero_id) for hero_id in _HERO_NAMES}


@pytest.fixture
def assembler():
    return Assembler()


# --- Assembler -------------------------------------------------------------------


def test_heroes_resolve_ids_and_map_every_count(assembler, heroes_by_id):
    result = assembler.normalize_player_heroes(
        [_row(2, 10, 6, 4, 3, 8, 5)], account_id=7, heroes_by_id=heroes_by_id
    )

    entry = result.heroes[0]
    assert result.account_id == 7
    assert entry.hero.localized_name == "Axe"
    assert (entry.games, entry.wins) == (10, 6)
    assert (entry.with_games, entry.with_wins) == (4, 3)
    assert (entry.against_games, entry.against_wins) == (8, 5)
    assert entry.win_rate == 0.6
    assert entry.with_win_rate == 0.75
    assert entry.against_win_rate == 0.625


def test_last_played_is_utc_datetime_or_none_for_zero(assembler, heroes_by_id):
    result = assembler.normalize_player_heroes(
        [_row(1, 5, 2), _row(2, 0, 0, with_games=3, with_win=1)],
        account_id=7,
        heroes_by_id=heroes_by_id,
    )

    by_name = {h.hero.localized_name: h for h in result.heroes}
    assert by_name["Anti-Mage"].last_played == datetime.fromtimestamp(
        1_700_000_000, UTC
    )
    assert by_name["Axe"].last_played is None


def test_win_rates_are_none_without_games(assembler, heroes_by_id):
    result = assembler.normalize_player_heroes(
        [_row(1, 0, 0, against=2, against_win=1)],
        account_id=7,
        heroes_by_id=heroes_by_id,
    )

    entry = result.heroes[0]
    assert entry.win_rate is None
    assert entry.with_win_rate is None
    assert entry.against_win_rate == 0.5


def test_heroes_sort_most_games_first_with_stable_ties(assembler, heroes_by_id):
    result = assembler.normalize_player_heroes(
        [_row(4, 10), _row(3, 50), _row(2, 10), _row(1, 80)],
        account_id=7,
        heroes_by_id=heroes_by_id,
    )

    assert [h.hero.localized_name for h in result.heroes] == [
        "Anti-Mage",
        "Bane",
        "Axe",
        "Bloodseeker",
    ]


def test_heroes_with_no_games_in_any_role_are_dropped_but_kept_on_raw(
    assembler, heroes_by_id, caplog
):
    raw = [_row(1, 3, 1), _row(2), _row(3, 0, 0, with_games=2)]

    with caplog.at_level(logging.DEBUG, logger="opendota_sdk"):
        result = assembler.normalize_player_heroes(
            raw, account_id=7, heroes_by_id=heroes_by_id
        )

    assert [h.hero.id for h in result.heroes] == [1, 3]
    assert result.raw == raw
    assert caplog.records == []


def test_all_zero_payload_is_empty_not_an_error(assembler, heroes_by_id):
    """OpenDota answers an unknown or private account with every count zero."""
    result = assembler.normalize_player_heroes(
        [_row(1), _row(2)], account_id=7, heroes_by_id=heroes_by_id
    )

    assert result.is_empty
    assert len(result.raw) == 2


def test_unresolved_hero_ids_drop_with_one_warning(assembler, heroes_by_id, caplog):
    raw = [_row(2, 5, 1), _row(9002, 3, 1), _row(9001, 2, 1), _row(9003)]

    with caplog.at_level(logging.WARNING, logger="opendota_sdk"):
        result = assembler.normalize_player_heroes(
            raw, account_id=7, heroes_by_id=heroes_by_id
        )

    assert [h.hero.id for h in result.heroes] == [2]
    assert result.raw == raw
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [
        (
            logging.WARNING,
            (
                "Heroes for player 7 reference 2 hero id(s) missing from the hero "
                "constants (9001, 9002); leaving them out"
            ),
        )
    ]


@pytest.mark.parametrize(
    "raw",
    [
        {},
        "nope",
        None,
        ["nope"],
        [{**_row(1, 1, 1), "games": None}],
        [{**_row(1, 1, 1), "hero_id": "x"}],
        [{**_row(1, 1, 1), "last_played": None}],
        [{k: v for k, v in _row(1, 1, 1).items() if k != "against_win"}],
    ],
)
def test_malformed_payloads_raise(assembler, heroes_by_id, raw):
    with pytest.raises(OpenDotaError, match="Cannot build PlayerHeroes"):
        assembler.normalize_player_heroes(raw, account_id=7, heroes_by_id=heroes_by_id)


# --- PlayerHeroes.get() -----------------------------------------------------------


def _two(assembler, heroes_by_id):
    return assembler.normalize_player_heroes(
        [_row(2, 9, 4), _row(3, 1, 1)], account_id=7, heroes_by_id=heroes_by_id
    )


def test_get_by_hero_id_and_name(assembler, heroes_by_id):
    result = _two(assembler, heroes_by_id)

    assert result.get(heroes_by_id[3]) is result.heroes[1]
    assert result.get(2) is result.heroes[0]
    assert result.get("npc_dota_hero_3") is result.heroes[1]


def test_get_by_hero_name_member(assembler):
    anti_mage = _hero(1, "npc_dota_hero_antimage")
    result = assembler.normalize_player_heroes(
        [_row(1, 4, 2)], account_id=7, heroes_by_id={1: anti_mage}
    )

    assert result.get(HeroName.ANTI_MAGE) is result.heroes[0]


def test_get_returns_none_when_not_played(assembler, heroes_by_id):
    result = _two(assembler, heroes_by_id)

    assert result.get(1) is None
    assert result.get("npc_dota_hero_unknown") is None


# --- Recorded payloads ------------------------------------------------------------


@pytest.fixture(scope="module")
def real_heroes():
    """Heroes for every id in the recorded payloads, so none are dropped as unknown."""
    ids = {row["hero_id"] for row in _load("player_86745912_heroes.json")}
    return {hero_id: _hero(hero_id) for hero_id in ids}


def test_recorded_active_player(assembler, real_heroes):
    raw = _load("player_86745912_heroes.json")

    result = assembler.normalize_player_heroes(
        raw, account_id=86745912, heroes_by_id=real_heroes
    )

    played = [row for row in raw if row["games"]]
    assert len(played) > 100
    assert result.heroes[0].hero.id == 11
    assert (result.heroes[0].games, result.heroes[0].wins) == (167, 115)
    assert result.heroes[0].with_games == 59
    assert result.heroes[0].last_played == datetime.fromtimestamp(1782853806, UTC)
    games = [h.games for h in result.heroes]
    assert games == sorted(games, reverse=True)
    assert {h.hero.id for h in result.heroes} >= {r["hero_id"] for r in played}
    assert result.raw == raw


@pytest.mark.parametrize("name", ["player_1_heroes.json", "player_unknown_heroes.json"])
def test_recorded_empty_players_are_empty_not_errors(assembler, real_heroes, name):
    raw = _load(name)

    result = assembler.normalize_player_heroes(
        raw, account_id=1, heroes_by_id=real_heroes
    )

    assert len(raw) > 100, "OpenDota sends one all-zero entry per hero, not []"
    assert result.is_empty
    assert result.raw == raw


# --- Client ----------------------------------------------------------------------


def _stub_heroes(client, heroes_by_id):
    client.get_heroes = AsyncMock(return_value=list(heroes_by_id.values()))
    client._heroes_by_id = heroes_by_id


@pytest.mark.asyncio
async def test_get_player_heroes_fetches_the_path_and_resolves_heroes(heroes_by_id):
    async with OpenDotaAsyncClient() as client:
        _stub_heroes(client, heroes_by_id)
        client._get = AsyncMock(return_value=[_row(2, 5, 3)])

        result = await client._get_player_heroes(account_id=86745912)

    client._get.assert_awaited_once_with("/players/86745912/heroes")
    assert result.account_id == 86745912
    assert result.heroes[0].hero.localized_name == "Axe"


@pytest.mark.asyncio
async def test_get_player_heroes_is_not_cached(heroes_by_id):
    """No cache and no lock: an account-keyed cache would grow without bound."""
    calls = []

    async def fake_get(path, **kwargs):
        calls.append(path)
        return [_row(2, 5, 3)]

    async with OpenDotaAsyncClient() as client:
        _stub_heroes(client, heroes_by_id)
        client._get = AsyncMock(side_effect=fake_get)
        first = await client._get_player_heroes(account_id=7)
        await asyncio.gather(
            client._get_player_heroes(account_id=7),
            client._get_player_heroes(account_id=8),
        )

    assert calls == [
        "/players/7/heroes",
        "/players/7/heroes",
        "/players/8/heroes",
    ]
    assert first.heroes[0].games == 5


@pytest.mark.asyncio
async def test_get_player_heroes_for_unknown_account_is_empty(heroes_by_id):
    async with OpenDotaAsyncClient() as client:
        _stub_heroes(client, heroes_by_id)
        client._get = AsyncMock(return_value=[_row(1), _row(2)])

        result = await client._get_player_heroes(account_id=99999999999)

    assert result.is_empty


@pytest.mark.asyncio
async def test_get_player_heroes_raises_on_a_malformed_payload(heroes_by_id):
    async with OpenDotaAsyncClient() as client:
        _stub_heroes(client, heroes_by_id)
        client._get = AsyncMock(return_value={"error": "nope"})

        with pytest.raises(OpenDotaError, match="Cannot build PlayerHeroes"):
            await client._get_player_heroes(account_id=7)


@pytest.mark.asyncio
async def test_get_player_heroes_logs_each_fetch_at_debug(heroes_by_id, caplog):
    caplog.set_level(logging.DEBUG, logger="opendota_sdk")

    async with OpenDotaAsyncClient() as client:
        _stub_heroes(client, heroes_by_id)
        client._get = AsyncMock(return_value=[_row(2, 5, 3), _row(3)])
        await client._get_player_heroes(account_id=7)
        await client._get_player_heroes(account_id=7)

    fills = [
        (r.levelno, r.getMessage())
        for r in caplog.records
        if "played heroes" in r.getMessage()
    ]
    assert len(fills) == 2
    for level, message in fills:
        assert level == logging.DEBUG
        assert message.startswith("Loaded 1 played heroes for player 7 in ")
        assert message.endswith("; not cached")


# --- Relationship method ---------------------------------------------------------


@pytest.mark.asyncio
async def test_player_get_heroes_outside_client_scope_raises():
    with pytest.raises(OpenDotaError, match="No active OpenDotaAsyncClient"):
        await Player(account_id=7).get_heroes()


@pytest.mark.asyncio
async def test_player_get_heroes_delegates_to_active_client():
    """A one-line delegation: the client still owns the fetch and assembly."""
    async with OpenDotaAsyncClient() as client:
        client._get_player_heroes = AsyncMock(return_value="sentinel")

        result = await Player(account_id=7).get_heroes()

    assert result == "sentinel"
    client._get_player_heroes.assert_awaited_once_with(account_id=7)


def test_docstrings_say_every_count_may_undercount() -> None:
    # OpenDota computes games, wins and last_played from the same per-match hero
    # data as the with/against counts, so none of them is an exact tally. An
    # earlier docstring said only the with/against counts could undercount.
    doc = " ".join((PlayerHero.__doc__ or "").split())
    assert "Every count may undercount, `games` and `wins` included" in doc
    assert "lower bound" in doc
    assert "may undercount" in " ".join((PlayerHeroes.__doc__ or "").split())
