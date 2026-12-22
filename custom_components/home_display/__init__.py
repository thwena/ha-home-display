"""Coordinate display state and expose validated automation actions."""
from datetime import timedelta
import logging
from time import monotonic

import aiohttp
import voluptuous as vol

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Client, DisplayError
from .capabilities import supported_actions

DOMAIN = "home_display"
PLATFORMS = ["sensor", "binary_sensor"]
_LOGGER = logging.getLogger(__name__)
ACTION_FIELDS = {
    vol.Required("action"): str,
    vol.Optional("target"): str,
    vol.Optional("seconds"): vol.All(vol.Coerce(float), vol.Range(min=1, max=86400)),
    vol.Optional("expires"): vol.All(vol.Coerce(float), vol.Range(min=1, max=86400)),
    vol.Optional("text"): vol.All(str, vol.Length(max=4096)),
    vol.Optional("layout"): str,
    vol.Optional("trigger"): str,
    vol.Optional("mode"): vol.In(["event", "manual", "emergency"]),
    vol.Optional("duration"): vol.All(int, vol.Range(min=1, max=86400)),
    vol.Optional("priority"): vol.All(int, vol.Range(min=0, max=100)),
}
SEQUENCE_ACTION = vol.Schema({
    **ACTION_FIELDS, vol.Required("action"): vol.All(str, vol.NotIn(["wait"])),
})
WAIT_STEP = vol.Schema({
    vol.Required("action"): "wait",
    vol.Required("seconds"): vol.All(vol.Coerce(float), vol.Range(min=.001, max=86400)),
})


def validate_sequence(steps, supported):
    validated = []
    for index, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            raise HomeAssistantError(f"Sequence step {index}: expected an action dictionary")
        action = step.get("action")
        if action == "wait" and "time" in step:
            raise HomeAssistantError(
                f"Sequence step {index}: wait takes seconds, so replace 'time' with 'seconds'"
            )
        try:
            schema = WAIT_STEP if action == "wait" else SEQUENCE_ACTION
            validated.append(schema(step))
        except vol.Invalid as error:
            raise HomeAssistantError(f"Sequence step {index}: {error}") from None
        if action != "wait" and action not in supported:
            raise HomeAssistantError(f"Sequence step {index}: selected display does not support this action")
    return validated


def temperature_text(temperature, unit):
    if type(temperature) in (int, float) and -1000 < temperature < 1000 and unit in ("°C", "°F", "K"):
        return f"{temperature:g} {unit}"
    return ""


def forecast_days(response, entity_id, unit):
    days = []
    for item in response.get(entity_id, {}).get("forecast", ()):
        timestamp = dt_util.parse_datetime(item.get("datetime", ""))
        if timestamp is None:
            continue
        days.append({
            "day": dt_util.as_local(timestamp).date().isoformat(),
            "condition": item.get("condition") or "unknown",
            "high": temperature_text(item.get("temperature"), unit),
            "low": temperature_text(item.get("templow"), unit),
        })
        if len(days) == 5:
            break
    return days


def start_publisher(hass, entry, client, entity_ids):
    failed = False
    pending = False
    task = None
    forecast_task = None
    forecasts = {}
    forecast_expiry = {}

    async def publish():
        nonlocal failed, pending
        while pending:
            pending = False
            states = {}
            temperatures = {}
            for entity_id in entity_ids:
                current = hass.states.get(entity_id)
                states[entity_id] = current.state if current else "unavailable"
                if current and entity_id.startswith("weather."):
                    temperature = temperature_text(current.attributes.get("temperature"),
                                                   current.attributes.get("temperature_unit"))
                    if temperature:
                        temperatures[entity_id] = temperature
            try:
                await client.publish(states, temperatures, forecasts)
            except (DisplayError, aiohttp.ClientError):
                if not failed:
                    _LOGGER.warning("Could not publish entity states to Home Display")
                failed = True
            else:
                failed = False

    @callback
    def request_publish(_event=None):
        nonlocal pending, task
        pending = True
        if task is None or task.done():
            task = entry.async_create_background_task(hass, publish(), "Publish Home Display entity states")

    @callback
    def state_changed(event):
        old_state, new_state = event.data["old_state"], event.data["new_state"]
        if (old_state is None or new_state is None or old_state.state != new_state.state
                or (new_state.entity_id.startswith("weather.") and any(
                    old_state.attributes.get(key) != new_state.attributes.get(key)
                    for key in ("temperature", "temperature_unit")
                ))):
            request_publish()

    async def refresh_forecasts():
        try:
            targets = await client.entity_targets()
        except (DisplayError, aiohttp.ClientError):
            return
        active = weather_entities.intersection(targets.get("forecast_entities", ()))
        changed = False
        for entity_id in forecasts.keys() - active:
            del forecasts[entity_id]
            forecast_expiry.pop(entity_id, None)
            changed = True
        for entity_id in sorted(active):
            if forecast_expiry.get(entity_id, 0) > monotonic():
                continue
            current = hass.states.get(entity_id)
            unit = current.attributes.get("temperature_unit") if current else None
            try:
                response = await hass.services.async_call(
                    "weather", "get_forecasts", {"entity_id": entity_id, "type": "daily"},
                    blocking=True, return_response=True,
                )
                forecasts[entity_id] = forecast_days(response, entity_id, unit)
            except (HomeAssistantError, ValueError, TypeError):
                forecasts.pop(entity_id, None)
                forecast_expiry[entity_id] = monotonic() + 60
            else:
                forecast_expiry[entity_id] = monotonic() + 900
            changed = True
        if changed:
            request_publish()

    @callback
    def request_forecasts(_now=None):
        nonlocal forecast_task
        if forecast_task is None or forecast_task.done():
            forecast_task = entry.async_create_background_task(hass, refresh_forecasts(),
                                                                "Refresh Home Display forecasts")

    weather_entities = {entity_id for entity_id in entity_ids if entity_id.startswith("weather.")}
    if weather_entities:
        entry.async_on_unload(async_track_time_interval(hass, request_forecasts, timedelta(minutes=1)))
        request_forecasts()

    entry.async_on_unload(async_track_state_change_event(hass, entity_ids, state_changed))
    entry.async_on_unload(async_track_time_interval(hass, request_publish, timedelta(seconds=15)))
    request_publish()


async def reload_entry(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


class Coordinator(DataUpdateCoordinator):
    async def _async_update_data(self):
        try:
            return await self.client.status()
        except (DisplayError, aiohttp.ClientError) as error:
            raise UpdateFailed(str(error)) from error


async def async_setup_entry(hass, entry):
    settings = {**entry.data, **entry.options}
    entry.async_on_unload(entry.add_update_listener(reload_entry))
    session = async_get_clientsession(hass)
    if settings.get("control_enabled", True):
        unlock_client = (
            Client(session, settings["url"], settings["unlock_token"])
            if settings.get("unlock_enabled", False) else None
        )
        await setup_control(hass, entry, Client(session, settings["url"], settings["token"]), unlock_client)
    if settings.get("publish_enabled", False):
        start_publisher(hass, entry, Client(session, settings["url"], settings["publish_token"]), settings["entities"])
    return True


async def setup_control(hass, entry, client, unlock_client=None):
    coordinator = Coordinator(hass, _LOGGER, name=DOMAIN, config_entry=entry,
                              update_interval=timedelta(seconds=5))
    coordinator.client = client
    coordinator.unlock_client = unlock_client
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    def selected_display(entry_id):
        target = hass.data[DOMAIN].get(entry_id)
        if target is None:
            raise HomeAssistantError("Unknown Home Display entry")
        return target

    async def control(call):
        data = dict(call.data)
        target = selected_display(data.pop("entry_id"))
        action = data.pop("action")
        if action not in supported_actions(target.data or {}):
            raise HomeAssistantError("The selected display does not support this action")
        try:
            result = await target.client.action(action, **data)
        except (DisplayError, aiohttp.ClientError) as error:
            raise HomeAssistantError(str(error)) from error
        target.async_set_updated_data(result)

    async def run_sequence(call):
        target = selected_display(call.data["entry_id"])
        try:
            steps = validate_sequence(call.data["steps"], supported_actions(target.data or {}))
        except HomeAssistantError as error:
            _LOGGER.warning("Home Display sequence rejected before sending: %s", error)
            raise
        try:
            await target.client.sequence(steps)
        except (DisplayError, aiohttp.ClientError) as error:
            raise HomeAssistantError(str(error)) from error

    if not hass.services.has_service(DOMAIN, "control"):
        hass.services.async_register(DOMAIN, "control", control, schema=vol.Schema({
            vol.Required("entry_id"): str,
            **ACTION_FIELDS,
        }))
        hass.services.async_register(DOMAIN, "run_sequence", run_sequence, schema=vol.Schema({
            vol.Required("entry_id"): str,
            vol.Required("steps"): vol.All(list, vol.Length(min=1, max=8)),
        }))
    if unlock_client and not hass.services.has_service(DOMAIN, "unlock"):
        async def unlock(call):
            target = selected_display(call.data["entry_id"])
            if target.unlock_client is None:
                raise HomeAssistantError("Remote unlock is disabled for the selected Home Display")
            try:
                await target.unlock_client.unlock()
            except (DisplayError, aiohttp.ClientError) as error:
                raise HomeAssistantError(str(error)) from error
            await target.async_request_refresh()

        hass.services.async_register(DOMAIN, "unlock", unlock, schema=vol.Schema({
            vol.Required("entry_id"): str,
        }))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    if entry.entry_id not in hass.data.get(DOMAIN, {}):
        return True
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    hass.data[DOMAIN].pop(entry.entry_id)
    if (hass.services.has_service(DOMAIN, "unlock")
            and not any(target.unlock_client for target in hass.data[DOMAIN].values())):
        hass.services.async_remove(DOMAIN, "unlock")
    if not hass.data[DOMAIN]:
        hass.services.async_remove(DOMAIN, "control")
        hass.services.async_remove(DOMAIN, "run_sequence")
    return True
