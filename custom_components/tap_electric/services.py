"""Actions of the Tap Electric integration."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import TapApiError, TapAuthError
from .const import DOMAIN

SERVICE_GET_LOCATION = "get_location"
ATTR_LOCATION_ID = "location_id"

GET_LOCATION_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_LOCATION_ID): vol.All(
            cv.string, vol.Strip, vol.Length(min=1)
        )
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions once, independent of the account's connection."""

    async def _get_location(call: ServiceCall) -> ServiceResponse:
        entries = list(hass.data.get(DOMAIN, {}).values())
        if not entries:
            raise ServiceValidationError("Tap Electric is not connected")
        try:
            location = await entries[0]["client"].async_get_location(
                call.data[ATTR_LOCATION_ID]
            )
        except (TapApiError, TapAuthError) as err:
            raise HomeAssistantError(f"Tap could not return this location: {err}") from err
        return {"location": location}

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_LOCATION,
        _get_location,
        schema=GET_LOCATION_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
