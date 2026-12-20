"""Coordinate display state and expose validated automation actions."""
import asyncio
from datetime import timedelta
import logging

import aiohttp
import voluptuous as vol

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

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


def start_publisher(hass, entry, client, entity_ids):
    lock = asyncio.Lock()
    failed = False

    async def publish(_now=None):
        nonlocal failed
        if lock.locked():
            return
        async with lock:
            states = {}
            for entity_id in entity_ids:
                current = hass.states.get(entity_id)
                states[entity_id] = current.state if current else "unavailable"
            try:
                await client.publish(states)
            except (DisplayError, aiohttp.ClientError):
                if not failed:
                    _LOGGER.warning("Could not publish entity states to Home Display")
                failed = True
            else:
                failed = False

    entry.async_on_unload(async_track_time_interval(hass, publish, timedelta(seconds=15)))
    entry.async_create_background_task(hass, publish(), "Home Display initial entity state")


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
        await setup_control(hass, entry, Client(session, settings["url"], settings["token"]))
    if settings.get("publish_enabled", False):
        start_publisher(hass, entry, Client(session, settings["url"], settings["publish_token"]), settings["entities"])
    return True


async def setup_control(hass, entry, client):
    coordinator = Coordinator(hass, _LOGGER, name=DOMAIN, config_entry=entry,
                              update_interval=timedelta(seconds=5))
    coordinator.client = client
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
        steps = call.data["steps"]
        supported = supported_actions(target.data or {})
        if any(step["action"] != "wait" and step["action"] not in supported for step in steps):
            raise HomeAssistantError("The selected display does not support an action in this sequence")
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
            vol.Required("steps"): vol.All(
                [vol.Any(WAIT_STEP, SEQUENCE_ACTION)], vol.Length(min=1, max=8)
            ),
        }))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    if entry.entry_id not in hass.data.get(DOMAIN, {}):
        return True
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    hass.data[DOMAIN].pop(entry.entry_id)
    if not hass.data[DOMAIN]:
        hass.services.async_remove(DOMAIN, "control")
        hass.services.async_remove(DOMAIN, "run_sequence")
    return True
