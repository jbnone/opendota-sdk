"""Tests for `Item.get_components()`: resolution, no extra fetch, delegation, logs."""

import asyncio
import json
import logging
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from opendota_sdk import ItemName, OpenDotaAsyncClient, OpenDotaError

_ITEMS = json.loads(
    (Path(__file__).parent / "fixtures" / "items.json").read_text(encoding="utf-8")
)


def _client(payload=None, calls=None):
    client = OpenDotaAsyncClient()

    async def fake_get(path, **_kwargs):
        if calls is not None:
            calls.append(path)
        return payload if payload is not None else _ITEMS

    client._get = fake_get
    return client


def _payload(**components):
    """Tiny constants payload: `name -> components` (None means no components)."""
    return {
        name: {
            "id": index,
            "dname": name.upper(),
            "img": "",
            "cost": 100,
            "created": False,
            "mc": False,
            "hc": False,
            "cd": False,
            "charges": False,
            "components": parts,
        }
        for index, (name, parts) in enumerate(components.items(), start=1)
    }


@pytest.mark.asyncio
async def test_components_resolve_to_items_in_order():
    async with _client() as client:
        item = await client.get_item(ItemName.OVERWHELMING_BLINK)
        components = await item.get_components()

    assert item.components
    assert [part.name for part in components] == item.components


@pytest.mark.asyncio
async def test_item_without_components_returns_empty_list():
    async with _client() as client:
        blink = await client.get_item(ItemName.BLINK_DAGGER)
        parts = await blink.get_components()

    assert blink.components == []
    assert parts == []


@pytest.mark.asyncio
async def test_empty_names_are_skipped_without_a_warning(caplog):
    payload = _payload(a=None, b=["a", ""])
    async with _client(payload) as client:
        b = await client.get_item("b")
        with caplog.at_level(logging.WARNING, logger="opendota_sdk"):
            parts = await b.get_components()

    assert [part.name for part in parts] == ["a"]
    assert caplog.records == []


@pytest.mark.asyncio
async def test_missing_components_are_dropped_with_one_warning(caplog):
    payload = _payload(a=None, b=["a", "gone", "gone", "also_gone"])
    async with _client(payload) as client:
        b = await client.get_item("b")
        with caplog.at_level(logging.WARNING, logger="opendota_sdk"):
            parts = await b.get_components()

    assert [part.name for part in parts] == ["a"]
    assert b.components == ["a", "gone", "gone", "also_gone"]
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert warnings[0].getMessage() == (
        "Item b references 2 component(s) missing from /constants/items "
        "(also_gone, gone); leaving them out"
    )


@pytest.mark.asyncio
async def test_resolving_components_never_fetches_beyond_the_cached_items():
    calls: list[str] = []
    async with _client(calls=calls) as client:
        item = await client.get_item(ItemName.OVERWHELMING_BLINK)
        await asyncio.gather(*(item.get_components() for _ in range(5)))

    assert calls == ["/constants/items"]


@pytest.mark.asyncio
async def test_get_components_fetches_items_if_not_yet_cached():
    async with _client() as first:
        item = await first.get_item(ItemName.OVERWHELMING_BLINK)

    calls: list[str] = []
    async with _client(calls=calls):
        parts = await item.get_components()

    assert [part.name for part in parts] == item.components
    assert calls == ["/constants/items"]


@pytest.mark.asyncio
async def test_get_components_outside_client_scope_raises():
    async with _client() as client:
        item = await client.get_item(ItemName.OVERWHELMING_BLINK)

    with pytest.raises(OpenDotaError, match="No active OpenDotaAsyncClient"):
        await item.get_components()


@pytest.mark.asyncio
async def test_get_components_delegates_to_active_client():
    async with _client() as client:
        item = await client.get_item(ItemName.OVERWHELMING_BLINK)
        client._get_item_components = AsyncMock(return_value="sentinel")

        result = await item.get_components()

    assert result == "sentinel"
    client._get_item_components.assert_awaited_once_with(item=item)


def test_every_fixture_component_resolves():
    """Regression sweep: no recorded item references a component the constants lack."""
    for name, data in _ITEMS.items():
        for component in data.get("components") or []:
            assert not component or component in _ITEMS, (name, component)
