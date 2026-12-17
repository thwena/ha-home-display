from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        DisplaySensor(coordinator, entry.entry_id, key)
        for key in ("layout", "mode", "trigger", "remaining", "streams", "capabilities")
    )


class DisplaySensor(CoordinatorEntity, SensorEntity):
    def __init__(self, coordinator, entry_id, key):
        super().__init__(coordinator)
        self.key = key
        self._attr_unique_id = f"{entry_id}-{key}"
        self._attr_name = f"Home Display {key.title()}"
        if key == "remaining":
            self._attr_native_unit_of_measurement = "s"

    @property
    def native_value(self):
        value = self.coordinator.data.get(self.key)
        if self.key == "capabilities":
            return self.coordinator.data.get("display_id", "default")
        return len(value) if self.key == "streams" and isinstance(value, dict) else value

    @property
    def extra_state_attributes(self):
        if self.key == "capabilities":
            return {"capabilities": self.coordinator.data.get("capabilities", {}),
                    "modules": self.coordinator.data.get("modules", {})}
        if self.key == "streams":
            return {"health": self.coordinator.data.get("streams", {})}
        return None
