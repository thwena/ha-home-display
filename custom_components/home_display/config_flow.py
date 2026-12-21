"""Configure control and entity publishing independently for each display."""
import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AuthenticationError, Client, DisplayError, validate_url


def feature_fields(values):
    return {
        vol.Required("control_enabled", default=values.get("control_enabled", True)): bool,
        vol.Optional("token", default=values.get("token", "")): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        ),
        vol.Required("unlock_enabled", default=values.get("unlock_enabled", False)): bool,
        vol.Optional("unlock_token", default=values.get("unlock_token", "")): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        ),
        vol.Required("publish_enabled", default=values.get("publish_enabled", False)): bool,
        vol.Optional("publish_token", default=values.get("publish_token", "")): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        ),
        vol.Optional("entities", default=values.get("entities", [])): selector.EntitySelector(
            selector.EntitySelectorConfig(multiple=True)
        ),
    }


async def validate_features(hass, url, values):
    control = values.get("control_enabled", True)
    publish = values.get("publish_enabled", False)
    if values.get("unlock_enabled", False):
        if not control:
            return {"unlock_enabled": "unlock_requires_control"}
        if not values.get("unlock_token"):
            return {"unlock_token": "token_required"}
    if not control and not publish:
        return {"base": "choose_features"}
    if control and not values.get("token"):
        return {"token": "token_required"}
    if publish and not values.get("publish_token"):
        return {"publish_token": "token_required"}
    if publish and not 1 <= len(values.get("entities", [])) <= 100:
        return {"entities": "entity_count"}
    session = async_get_clientsession(hass)
    try:
        if control:
            await Client(session, url, values["token"]).status()
        if publish:
            await Client(session, url, values["publish_token"]).entity_targets()
    except AuthenticationError:
        return {"base": "invalid_auth"}
    except (DisplayError, aiohttp.ClientError):
        return {"base": "cannot_connect"}
    return {}


class ConfigFlow(config_entries.ConfigFlow, domain="home_display"):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return OptionsFlow()

    async def async_step_user(self, user_input=None):
        values = user_input or {}
        errors = {}
        if user_input is not None:
            try:
                url = validate_url(values["url"])
            except ValueError:
                errors["url"] = "invalid_url"
            else:
                errors = await validate_features(self.hass, url, values)
                if not errors:
                    await self.async_set_unique_id(url)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(title=url, data={**values, "url": url})
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required("url", default=values.get("url", "")): str,
                                    **feature_fields(values)}),
            errors=errors,
        )


class OptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        values = {**self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            values.update(user_input)
            errors = await validate_features(self.hass, self.config_entry.data["url"], values)
            if not errors:
                return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=vol.Schema(feature_fields(values)), errors=errors)
