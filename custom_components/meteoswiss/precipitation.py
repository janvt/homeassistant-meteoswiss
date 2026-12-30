"""The range of the precipitation forecast, as an action's response.

Only on request (the get_precipitation_range action): Home Assistant's
forecasts have no field for it, and its files are not read otherwise.
"""

from __future__ import annotations

import asyncio
import datetime

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from custom_components.meteoswiss.const import DOMAIN
from custom_components.meteoswiss.coordinator import loaded_coordinator
from custom_components.meteoswiss.ogd import HOUR, OGDError

# Seconds the action may take, so that a slow server does not hold up an
# automation: each request has a timeout of its own, but there are many, and
# they are made again when they fail.  It normally takes about a second.
PRECIPITATION_RANGE_TIMEOUT = 120

SERVICE_GET_PRECIPITATION_RANGE = "get_precipitation_range"
GET_PRECIPITATION_RANGE_SCHEMA = vol.Schema(
    {vol.Required("config_entry_id"): cv.string}
)


def async_setup_services(hass: HomeAssistant) -> None:
    async def get_precipitation_range(call: ServiceCall) -> ServiceResponse:
        coordinator = loaded_coordinator(hass, call.data["config_entry_id"])
        if coordinator.paused:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="downloads_paused"
            )
        point = coordinator.data["point"]
        forecast = coordinator.data["forecast"]
        try:
            if point is None or forecast is None:
                raise OGDError("No forecast yet")
            async with asyncio.timeout(PRECIPITATION_RANGE_TIMEOUT):
                amounts = await coordinator.client.get_precipitation_range(
                    point, forecast
                )
        except TimeoutError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="precipitation_range_timeout",
                translation_placeholders={"seconds": str(PRECIPITATION_RANGE_TIMEOUT)},
            ) from exc
        except OGDError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="precipitation_range_unavailable",
                translation_placeholders={"error": str(exc)},
            ) from exc
        now = datetime.datetime.now(datetime.UTC)
        return {
            # An earlier one than the latest while no forecast can be obtained.
            "run": amounts["run"].isoformat(),
            # From the hour we are in, like the weather entity's forecast.
            "hourly": [
                {
                    "datetime": hour["time"].isoformat(),
                    "low": hour["low"],
                    "expected": hour["expected"],
                    "high": hour["high"],
                }
                for hour in amounts["hourly"]
                if hour["time"] + HOUR > now
            ],
            "daily": [
                {
                    "date": day["date"],
                    "low": day["low"],
                    "expected": day["expected"],
                    "high": day["high"],
                }
                for day in amounts["daily"]
            ],
        }

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_PRECIPITATION_RANGE,
        get_precipitation_range,
        schema=GET_PRECIPITATION_RANGE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
