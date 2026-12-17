"""Enroll one display using its HTTPS address and separate API token."""
import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AuthenticationError, Client, DisplayError, validate_url


class ConfigFlow(config_entries.ConfigFlow, domain="home_display"):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                url = validate_url(user_input["url"])
                client = Client(async_get_clientsession(self.hass), url, user_input["token"])
                await client.status()
            except AuthenticationError:
                errors["base"] = "invalid_auth"
            except ValueError:
                errors["base"] = "invalid_url"
            except (DisplayError, aiohttp.ClientError):
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(url)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=url, data={**user_input, "url": url})
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required("url"): str, vol.Required("token"): str}),
            errors=errors,
        )
