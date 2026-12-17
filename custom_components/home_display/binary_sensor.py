from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([DisplayLock(hass.data[DOMAIN][entry.entry_id], entry.entry_id)])


class DisplayLock(CoordinatorEntity, BinarySensorEntity):
    def __init__(self, coordinator, entry_id):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}-locked"
        self._attr_name = "Home Display Privacy Locked"

    @property
    def is_on(self):
        return self.coordinator.data["locked"]
