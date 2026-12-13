"""Tests for players: rank decoding, assembly, recorded payloads, client lookup, logs."""

import asyncio
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from opendota_sdk import OpenDotaAsyncClient, OpenDotaError, PlayerMedal
from opendota_sdk.assembler import Assembler

API_FIXTURES = Path(__file__).parent / "fixtures" / "opendota_api"


def _load(name: str) -> dict:
    with (API_FIXTURES / name).open(encoding="utf-8") as handle:
        return json.load(handle)


def _payload(**overrides):
    payload = {
        "profile": {
            "account_id": 7,
            "personaname": "Tester",
            "name": None,
            "plus": True,
            "steamid": "76561197960265735",
            "avatar": "https://example.test/a.jpg",
            "profileurl": "https://example.test/p/",
            "last_login": "2020-01-02T03:04:05.000Z",
            "loccountrycode": "NZ",
        },
        "rank_tier": 53,
        "leaderboard_rank": None,
        "computed_mmr": 3500.5,
        "computed_mmr_turbo": None,
        "aliases": [
            {"personaname": "Old", "name_since": "2011-07-27T17:27:19.000Z"},
        ],
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def assembler():
    return Assembler()


# --- Assembler -------------------------------------------------------------------


def test_player_maps_profile_fields(assembler):
    player = assembler.normalize_player(_payload(), account_id=7)

    assert player.account_id == 7
    assert player.persona_name == "Tester"
    assert player.name is None
    assert player.steam_id == "76561197960265735"
    assert player.avatar_url == "https://example.test/a.jpg"
    assert player.profile_url == "https://example.test/p/"
    assert player.is_plus is True
    assert player.country_code == "NZ"
    assert player.last_login == datetime(2020, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert player.estimated_mmr == 3500.5
    assert player.leaderboard_rank is None
    assert not player.is_empty


def test_player_decodes_rank_tier_into_medal_and_stars(assembler):
    player = assembler.normalize_player(_payload(rank_tier=53), account_id=7)

    assert player.rank is not None
    assert player.rank.medal is PlayerMedal.LEGEND
    assert player.rank.stars == 3


def test_player_immortal_has_no_stars(assembler):
    player = assembler.normalize_player(
        _payload(rank_tier=80, leaderboard_rank=82), account_id=7
    )

    assert player.rank is not None
    assert player.rank.medal is PlayerMedal.IMMORTAL
    assert player.rank.stars == 0
    assert player.leaderboard_rank == 82


def test_player_nulls_stay_none_never_zero(assembler):
    player = assembler.normalize_player(
        _payload(rank_tier=None, computed_mmr=None, aliases=[]), account_id=7
    )

    assert player.rank is None
    assert player.estimated_mmr is None
    assert player.leaderboard_rank is None
    assert player.aliases == []


def test_player_aliases_keep_order_and_parse_timestamps(assembler):
    player = assembler.normalize_player(
        _payload(
            aliases=[
                {"personaname": "B", "name_since": "2026-06-09T03:00:05.000Z"},
                {"personaname": "A", "name_since": None},
            ]
        ),
        account_id=7,
    )

    assert [a.persona_name for a in player.aliases] == ["B", "A"]
    assert player.aliases[0].since == datetime(2026, 6, 9, 3, 0, 5, tzinfo=UTC)
    assert player.aliases[1].since is None


def test_player_keeps_the_raw_payload(assembler):
    payload = _payload()

    assert assembler.normalize_player(payload, account_id=7).raw == payload


@pytest.mark.parametrize(
    "raw",
    [
        None,
        [],
        {},
        {"profile": None},
        _payload(rank_tier=0),
        _payload(rank_tier=90),
        _payload(rank_tier="gold"),
        _payload(leaderboard_rank="top"),
        _payload(computed_mmr="lots"),
        _payload(aliases="nope"),
        _payload(aliases=["nope"]),
        _payload(aliases=[{"name_since": None}]),
        _payload(aliases=[{"personaname": "x", "name_since": "yesterday"}]),
        _payload(profile={"last_login": "yesterday"}),
        _payload(profile={"last_login": 5}),
    ],
)
def test_player_rejects_malformed_payloads(assembler, raw):
    with pytest.raises(OpenDotaError, match="Cannot build Player 7"):
        assembler.normalize_player(raw, account_id=7)


# --- Recorded payloads ----------------------------------------------------------


def test_recorded_immortal_player(assembler):
    player = assembler.normalize_player(
        _load("player_86745912.json"), account_id=86745912
    )

    assert player.persona_name == "SGA"
    assert player.rank is not None
    assert player.rank.medal is PlayerMedal.IMMORTAL
    assert player.leaderboard_rank == 82
    assert player.estimated_mmr == pytest.approx(4185.068)
    assert player.is_plus is True
    assert player.last_login == datetime(2015, 7, 4, 22, 30, 19, 778000, tzinfo=UTC)
    assert len(player.aliases) == len(_load("player_86745912.json")["aliases"])
    assert all(a.since is not None for a in player.aliases)
    assert not player.is_empty


def test_recorded_unranked_player(assembler):
    player = assembler.normalize_player(_load("player_1.json"), account_id=1)

    assert player.persona_name == "LarryUmelmahay"
    assert player.rank is None
    assert player.leaderboard_rank is None
    assert player.estimated_mmr is None
    assert len(player.aliases) == 2
    assert not player.is_empty


def test_recorded_unknown_player_is_empty_not_an_error(assembler):
    """OpenDota answers an unknown account id with HTTP 200 and an empty profile."""
    player = assembler.normalize_player(
        _load("player_unknown.json"), account_id=99999999999
    )

    assert player.is_empty
    assert player.persona_name is None
    assert player.rank is None


# --- Client ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_player_fetches_the_player_path():
    calls = []

    async def fake_get(path, **kwargs):
        calls.append(path)
        return _load("player_86745912.json")

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=fake_get)
        player = await client.get_player(86745912)

    assert calls == ["/players/86745912"]
    assert player.account_id == 86745912
    assert player.rank is not None
    assert player.rank.medal is PlayerMedal.IMMORTAL


@pytest.mark.asyncio
async def test_get_player_is_not_cached():
    """No per-id cache: it would grow without bound for a caller serving many users."""
    calls = []

    async def fake_get(path, **kwargs):
        calls.append(path)
        return _payload()

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=fake_get)
        await client.get_player(7)
        await asyncio.gather(client.get_player(7), client.get_player(8))

    assert calls == ["/players/7", "/players/7", "/players/8"]


@pytest.mark.asyncio
async def test_get_player_for_unknown_id_returns_an_empty_player():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=_load("player_unknown.json"))
        player = await client.get_player(99999999999)

    assert player.is_empty


@pytest.mark.asyncio
async def test_get_player_raises_on_a_malformed_payload():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value={"unexpected": True})
        with pytest.raises(OpenDotaError, match="Cannot build Player 7"):
            await client.get_player(7)


@pytest.mark.asyncio
async def test_get_player_logs_each_fetch_at_debug(caplog):
    caplog.set_level(logging.DEBUG, logger="opendota_sdk")

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value=_payload())
        await client.get_player(7)

    records = [r for r in caplog.records if "player" in r.getMessage()]
    assert [r.levelno for r in records] == [logging.DEBUG]
    assert (
        records[0]
        .getMessage()
        .startswith("Loaded player 7 (1 aliases, ranked: True) in ")
    )
    assert records[0].getMessage().endswith("s; not cached")
