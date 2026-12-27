"""Tests for a player's win/loss record: assembly, recorded payloads, client, relationship."""

import asyncio
import json
import logging
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from opendota_sdk import OpenDotaAsyncClient, OpenDotaError, PlayerWinLoss
from opendota_sdk.assembler import Assembler
from opendota_sdk.models import Player

API_FIXTURES = Path(__file__).parent / "fixtures" / "opendota_api"


def _load(name: str) -> dict:
    with (API_FIXTURES / name).open(encoding="utf-8") as handle:
        return json.load(handle)


@pytest.fixture
def assembler():
    return Assembler()


# --- Assembler -------------------------------------------------------------------


def test_win_loss_maps_lose_to_losses_and_derives_values(assembler):
    result = assembler.normalize_player_win_loss({"win": 3, "lose": 1}, account_id=7)

    assert isinstance(result, PlayerWinLoss)
    assert result.account_id == 7
    assert (result.wins, result.losses) == (3, 1)
    assert result.games == 4
    assert result.win_rate == 0.75
    assert not result.is_empty
    assert result.raw == {"win": 3, "lose": 1}


def test_all_zero_payload_is_empty_with_no_win_rate(assembler):
    result = assembler.normalize_player_win_loss({"win": 0, "lose": 0}, account_id=7)

    assert result.is_empty
    assert result.games == 0
    assert result.win_rate is None


@pytest.mark.parametrize(
    "raw",
    [
        [],
        "nope",
        None,
        {},
        {"win": 1},
        {"lose": 1},
        {"win": None, "lose": 1},
        {"win": "x", "lose": 1},
        {"win": True, "lose": 1},
        {"win": 1, "lose": -1},
    ],
)
def test_malformed_payloads_raise(assembler, raw):
    with pytest.raises(OpenDotaError, match="Cannot build PlayerWinLoss"):
        assembler.normalize_player_win_loss(raw, account_id=7)


# --- Recorded payloads -----------------------------------------------------------


def test_recorded_active_player(assembler):
    raw = _load("player_86745912_wl.json")

    result = assembler.normalize_player_win_loss(raw, account_id=86745912)

    assert (result.wins, result.losses) == (raw["win"], raw["lose"])
    assert result.games == result.wins + result.losses
    assert result.games > 0
    assert result.win_rate == result.wins / result.games
    assert result.raw == raw


@pytest.mark.parametrize("name", ["player_1_wl.json", "player_unknown_wl.json"])
def test_recorded_empty_players_are_empty_not_errors(assembler, name):
    raw = _load(name)

    result = assembler.normalize_player_win_loss(raw, account_id=1)

    assert raw == {"win": 0, "lose": 0}
    assert result.is_empty
    assert result.win_rate is None


# --- Client ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_player_win_loss_fetches_the_path():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value={"win": 5, "lose": 2})

        result = await client._get_player_win_loss(account_id=86745912)

    client._get.assert_awaited_once_with("/players/86745912/wl")
    assert result.account_id == 86745912
    assert (result.wins, result.losses) == (5, 2)


@pytest.mark.asyncio
async def test_get_player_win_loss_is_not_cached():
    """No cache and no lock: an account-keyed cache would grow without bound."""
    calls = []

    async def fake_get(path, **kwargs):
        calls.append(path)
        return {"win": 1, "lose": 1}

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(side_effect=fake_get)
        await client._get_player_win_loss(account_id=7)
        await asyncio.gather(
            client._get_player_win_loss(account_id=7),
            client._get_player_win_loss(account_id=8),
        )

    assert calls == ["/players/7/wl", "/players/7/wl", "/players/8/wl"]


@pytest.mark.asyncio
async def test_get_player_win_loss_for_unknown_account_is_empty():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value={"win": 0, "lose": 0})

        result = await client._get_player_win_loss(account_id=99999999999)

    assert result.is_empty


@pytest.mark.asyncio
async def test_get_player_win_loss_raises_on_a_malformed_payload():
    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value={"error": "nope"})

        with pytest.raises(OpenDotaError, match="Cannot build PlayerWinLoss"):
            await client._get_player_win_loss(account_id=7)


@pytest.mark.asyncio
async def test_get_player_win_loss_logs_each_fetch_at_debug(caplog):
    caplog.set_level(logging.DEBUG, logger="opendota_sdk")

    async with OpenDotaAsyncClient() as client:
        client._get = AsyncMock(return_value={"win": 5, "lose": 2})
        await client._get_player_win_loss(account_id=7)
        await client._get_player_win_loss(account_id=7)

    fills = [
        (r.levelno, r.getMessage())
        for r in caplog.records
        if "win/loss" in r.getMessage()
    ]
    assert len(fills) == 2
    for level, message in fills:
        assert level == logging.DEBUG
        assert message.startswith("Loaded win/loss for player 7 (5 wins, 2 losses) in ")
        assert message.endswith("; not cached")


# --- Relationship method ---------------------------------------------------------


@pytest.mark.asyncio
async def test_player_get_win_loss_outside_client_scope_raises():
    with pytest.raises(OpenDotaError, match="No active OpenDotaAsyncClient"):
        await Player(account_id=7).get_win_loss()


@pytest.mark.asyncio
async def test_player_get_win_loss_delegates_to_active_client():
    """A one-line delegation: the client still owns the fetch and assembly."""
    async with OpenDotaAsyncClient() as client:
        client._get_player_win_loss = AsyncMock(return_value="sentinel")

        result = await Player(account_id=7).get_win_loss()

    assert result == "sentinel"
    client._get_player_win_loss.assert_awaited_once_with(account_id=7)


def test_docstring_says_zero_can_be_private_history() -> None:
    doc = " ".join((PlayerWinLoss.__doc__ or "").split())
    assert "private" in doc
    assert "any lobby or game mode" in doc
