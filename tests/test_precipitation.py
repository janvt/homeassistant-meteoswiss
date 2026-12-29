"""The action that returns the range of the precipitation forecast."""

import asyncio

import pytest
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.meteoswiss import precipitation
from custom_components.meteoswiss.const import DOMAIN
from custom_components.meteoswiss.ogd import OGDError

from .fakes import FakeOGD

pytestmark = pytest.mark.usefixtures("fake_ogd", "frozen_now")


async def set_up(hass, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def get_range(hass, entry_id):
    return await hass.services.async_call(
        DOMAIN,
        "get_precipitation_range",
        {"config_entry_id": entry_id},
        blocking=True,
        return_response=True,
    )


async def test_hourly_and_daily(hass, entry):
    await set_up(hass, entry)
    # Nothing is read before it is asked for.
    assert FakeOGD.range_calls == []

    response = await get_range(hass, entry.entry_id)

    assert FakeOGD.range_calls == [((800500, 2), "202610201200")]
    assert response["run"] == "2026-10-20T12:00:00+00:00"
    # It is 12:30: from the hour we are in, of a forecast from 09:00 on.
    assert len(response["hourly"]) == 9
    assert response["hourly"][0] == {
        "datetime": "2026-10-20T12:00:00+00:00",
        "low": 0.0,
        "expected": pytest.approx(0.3),
        "high": pytest.approx(2.3),
    }
    assert [day["date"] for day in response["daily"]] == [
        "2026-10-20",
        "2026-10-21",
        "2026-10-22",
    ]
    assert response["daily"][1] == {
        "date": "2026-10-21",
        "low": 0.0,
        "expected": 0.5,
        "high": 2.5,
    }


async def test_not_while_downloads_are_paused(hass, entry):
    await set_up(hass, entry)
    await entry.runtime_data.async_set_paused(True)

    with pytest.raises(ServiceValidationError) as raised:
        await get_range(hass, entry.entry_id)
    assert raised.value.translation_key == "downloads_paused"
    assert FakeOGD.range_calls == []


async def test_not_for_an_entry_that_is_not_loaded(hass, entry):
    await set_up(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)

    for entry_id in (entry.entry_id, "unknown"):
        with pytest.raises(ServiceValidationError) as raised:
            await get_range(hass, entry_id)
        assert raised.value.translation_key == "entry_not_loaded"


async def test_files_that_cannot_be_downloaded(hass, entry):
    await set_up(hass, entry)
    FakeOGD.range_error = OGDError("down")

    with pytest.raises(HomeAssistantError) as raised:
        await get_range(hass, entry.entry_id)
    assert raised.value.translation_key == "precipitation_range_unavailable"
    assert raised.value.translation_placeholders == {"error": "down"}


async def test_the_run_of_a_forecast_kept_during_an_outage(hass, entry, frozen_now):
    await set_up(hass, entry)
    FakeOGD.forecast_error = OGDError("down")
    frozen_now.tick(3 * 3600)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)

    response = await get_range(hass, entry.entry_id)

    assert response["run"] == "2026-10-20T12:00:00+00:00"
    assert response["hourly"][0]["datetime"] == "2026-10-20T15:00:00+00:00"


async def test_a_slow_server(hass, entry, monkeypatch):
    await set_up(hass, entry)
    FakeOGD.range_gate = asyncio.Event()  # never set
    monkeypatch.setattr(precipitation, "PRECIPITATION_RANGE_TIMEOUT", 0)

    with pytest.raises(HomeAssistantError) as raised:
        await get_range(hass, entry.entry_id)
    assert raised.value.translation_key == "precipitation_range_timeout"
    assert raised.value.translation_placeholders == {"seconds": "0"}


async def test_without_a_forecast(hass, entry):
    await set_up(hass, entry)
    entry.runtime_data.data["forecast"] = None

    with pytest.raises(HomeAssistantError) as raised:
        await get_range(hass, entry.entry_id)
    assert raised.value.translation_key == "precipitation_range_unavailable"
    assert FakeOGD.range_calls == []
