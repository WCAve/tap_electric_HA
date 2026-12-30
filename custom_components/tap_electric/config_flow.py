"""Config flow for Tap Electric (refresh-token based, with reauth)."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import TapApiError, TapAuthError, TapElectricClient
from .const import (
    CONF_COUNT_OUT_OF_SERVICE,
    CONF_IDLE_SCAN_INTERVAL,
    CONF_LOCATIONS,
    CONF_NOTIFY_CLICK_ACTION,
    CONF_NOTIFY_ENABLED,
    CONF_NOTIFY_ENERGY_STEP,
    CONF_NOTIFY_TARGETS,
    CONF_PRECOND_MIN_POWER,
    CONF_PRECOND_SETTLE_MIN,
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL,
    DEFAULT_IDLE_SCAN_INTERVAL,
    DEFAULT_NOTIFY_ENERGY_STEP,
    DEFAULT_PRECOND_MIN_POWER,
    DEFAULT_PRECOND_SETTLE_MIN,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .locations import place_label

_LOGGER = logging.getLogger(__name__)

CONF_LOCATION = "location"

_TOKEN_SCHEMA = vol.Schema({vol.Required(CONF_REFRESH_TOKEN): str})


async def _validate_token(hass, token: str) -> TapElectricClient:
    client = TapElectricClient(async_get_clientsession(hass), refresh_token=token.strip())
    await client.async_validate()
    return client


def _location_selector(
    location_ids, places: dict[str, dict], multiple: bool = False
) -> selector.SelectSelector:
    """Pick locations by address; an id can be typed as well."""
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[
                selector.SelectOptionDict(value=i, label=place_label(i, places.get(i)))
                for i in location_ids
            ],
            multiple=multiple,
            custom_value=True,
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def _clean_ids(location_ids: list[str]) -> list[str]:
    return list(dict.fromkeys(i.strip() for i in location_ids if i.strip()))


def _dashboard_paths(hass) -> list[str]:
    """Best-effort list of Lovelace dashboard paths for the tap-action dropdown.

    Wrapped defensively: whatever happens, the options form must still render.
    """
    paths = ["/lovelace"]
    try:
        lovelace = hass.data.get("lovelace")
        dashboards = getattr(lovelace, "dashboards", None)
        if dashboards is None and isinstance(lovelace, dict):
            dashboards = lovelace.get("dashboards")
        if isinstance(dashboards, dict):
            for url_path in dashboards:
                if url_path and f"/{url_path}" not in paths:
                    paths.append(f"/{url_path}")
    except Exception:  # noqa: BLE001
        pass
    return paths


class TapConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the Tap Electric config flow."""

    VERSION = 1

    def _connected_entry(self) -> config_entries.ConfigEntry | None:
        loaded = self.hass.data.get(DOMAIN, {})
        return next(
            (e for e in self._async_current_entries() if e.entry_id in loaded), None
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """With an account connected, adding usually means another location."""
        if self._connected_entry():
            return self.async_show_menu(
                step_id="user", menu_options=["location", "account"]
            )
        return await self.async_step_account()

    async def async_step_location(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Follow a location with the account that is already connected."""
        entry = self._connected_entry()
        if entry is None:
            return self.async_abort(reason="cannot_connect")
        data = self.hass.data[DOMAIN][entry.entry_id]
        followed = entry.options.get(CONF_LOCATIONS, [])
        errors: dict[str, str] = {}
        if user_input is not None:
            location_id = user_input[CONF_LOCATION].strip()
            if location_id in followed:
                return self.async_abort(reason="location_already_added")
            try:
                await data["client"].async_get_location(location_id)
            except TapAuthError:
                errors["base"] = "invalid_token"
            except TapApiError as err:
                _LOGGER.debug("Location %s not added: %s", location_id, err)
                errors["base"] = "location_not_found"
            else:
                counted = entry.options.get(CONF_COUNT_OUT_OF_SERVICE, [])
                if user_input[CONF_COUNT_OUT_OF_SERVICE]:
                    counted = _clean_ids([*counted, location_id])
                self.hass.config_entries.async_update_entry(
                    entry,
                    options={
                        **entry.options,
                        CONF_LOCATIONS: [*followed, location_id],
                        CONF_COUNT_OUT_OF_SERVICE: counted,
                    },
                )
                return self.async_abort(reason="location_added")

        places = data["live"].places
        schema = vol.Schema(
            {
                vol.Required(CONF_LOCATION): _location_selector(
                    [i for i in places if i not in followed], places
                ),
                vol.Required(CONF_COUNT_OUT_OF_SERVICE, default=False): bool,
            }
        )
        return self.async_show_form(
            step_id="location",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_account(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                client = await _validate_token(self.hass, user_input[CONF_REFRESH_TOKEN])
            except TapAuthError:
                errors["base"] = "invalid_token"
            except TapApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during Tap Electric setup")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(
                    client.profile_id or "tap_electric_account"
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=client.account_label or "Tap Electric",
                    data={CONF_REFRESH_TOKEN: client.refresh_token},
                    options={CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL},
                )
        return self.async_show_form(
            step_id="account", data_schema=_TOKEN_SCHEMA, errors=errors
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> FlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        if user_input is not None:
            try:
                client = await _validate_token(self.hass, user_input[CONF_REFRESH_TOKEN])
            except TapAuthError:
                errors["base"] = "invalid_token"
            except TapApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during Tap Electric reauth")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    reauth_entry,
                    data={**reauth_entry.data, CONF_REFRESH_TOKEN: client.refresh_token},
                )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=_TOKEN_SCHEMA, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> "TapOptionsFlow":
        return TapOptionsFlow()


class TapOptionsFlow(config_entries.OptionsFlow):
    """Poll intervals, preconditioning thresholds, and Android notifications."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            user_input[CONF_LOCATIONS] = _clean_ids(user_input.get(CONF_LOCATIONS, []))
            user_input[CONF_COUNT_OUT_OF_SERVICE] = [
                i
                for i in _clean_ids(user_input.get(CONF_COUNT_OUT_OF_SERVICE, []))
                if i in user_input[CONF_LOCATIONS]
            ]
            return self.async_create_entry(title="", data=user_input)

        opts = self.config_entry.options
        followed = opts.get(CONF_LOCATIONS, [])
        # Not loaded (e.g. Tap unreachable): the followed ones can still be edited.
        data = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        places = data["live"].places if data else {}
        location_selector = _location_selector(
            dict.fromkeys([*followed, *places]), places, multiple=True
        )
        notify_services = sorted(
            self.hass.services.async_services().get("notify", {}).keys()
        )
        dashboards = _dashboard_paths(self.hass)

        schema = vol.Schema(
            {
                vol.Optional(CONF_LOCATIONS, default=followed): location_selector,
                vol.Optional(
                    CONF_COUNT_OUT_OF_SERVICE,
                    default=opts.get(CONF_COUNT_OUT_OF_SERVICE, []),
                ): location_selector,
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(int, vol.Range(min=15, max=3600)),
                vol.Optional(
                    CONF_IDLE_SCAN_INTERVAL,
                    default=opts.get(CONF_IDLE_SCAN_INTERVAL, DEFAULT_IDLE_SCAN_INTERVAL),
                ): vol.All(int, vol.Range(min=60, max=3600)),
                vol.Optional(
                    CONF_PRECOND_SETTLE_MIN,
                    default=opts.get(CONF_PRECOND_SETTLE_MIN, DEFAULT_PRECOND_SETTLE_MIN),
                ): vol.All(int, vol.Range(min=1, max=120)),
                vol.Optional(
                    CONF_PRECOND_MIN_POWER,
                    default=opts.get(CONF_PRECOND_MIN_POWER, DEFAULT_PRECOND_MIN_POWER),
                ): vol.All(vol.Coerce(float), vol.Range(min=0.01, max=10.0)),
                vol.Optional(
                    CONF_NOTIFY_ENABLED,
                    default=opts.get(CONF_NOTIFY_ENABLED, False),
                ): bool,
                vol.Optional(
                    CONF_NOTIFY_TARGETS,
                    default=opts.get(CONF_NOTIFY_TARGETS, []),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=notify_services,
                        multiple=True,
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional(
                    CONF_NOTIFY_ENERGY_STEP,
                    default=opts.get(CONF_NOTIFY_ENERGY_STEP, DEFAULT_NOTIFY_ENERGY_STEP),
                ): vol.All(vol.Coerce(float), vol.Range(min=0.05, max=10.0)),
                vol.Optional(
                    CONF_NOTIFY_CLICK_ACTION,
                    default=opts.get(CONF_NOTIFY_CLICK_ACTION, ""),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=dashboards,
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
