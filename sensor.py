"""Sensor platform for E.ON Virtual Battery."""
from __future__ import annotations

from datetime import date, datetime
import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    KEY_CURRENT_STATE_KWH,
    KEY_CURRENT_STATE_PERCENT,
    KEY_LAST_COMPLETE_DAY,
    KEY_ULOZENO_MESIAC,
    KEY_ULOZENO_MESIAC_VT,
    KEY_ULOZENO_MESIAC_NT,
    KEY_CERPANIE_MESIAC,
    KEY_CERPANIE_MESIAC_VT,
    KEY_CERPANIE_MESIAC_NT,
    KEY_USPORY_MESIAC,
    KEY_EFEKT_MESIAC,
    KEY_PREPAD_MESIAC,
    KEY_BONUS_ROVNOVAHA,
    KEY_LAST_UPDATE,
    KEY_VB_EXPIRATION,
    KEY_DATA_DATE,
    KEY_DATA_TIMESTAMP,
)
from .coordinator import EONVirtualBatteryCoordinator

_LOGGER = logging.getLogger(__name__)

async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the sensor platform."""
    coordinator = hass.data[DOMAIN][entry.entry_id]

    async_add_entities(
        [
            EONVirtualBatteryStateSensor(coordinator, entry),
            EONVirtualBatteryPercentSensor(coordinator, entry),
            EONVirtualBatteryStoredMonthSensor(coordinator, entry),
            EONVirtualBatteryStoredMonthVtSensor(coordinator, entry),
            EONVirtualBatteryStoredMonthNtSensor(coordinator, entry),
            EONVirtualBatteryDrawnMonthSensor(coordinator, entry),
            EONVirtualBatteryDrawnMonthVtSensor(coordinator, entry),
            EONVirtualBatteryDrawnMonthNtSensor(coordinator, entry),
            EONVirtualBatterySavingsMonthSensor(coordinator, entry),
            EONVirtualBatteryBonusBalanceSensor(coordinator, entry),
            EONVirtualBatteryNetEffectMonthSensor(coordinator, entry),
            EONVirtualBatterySpilledMonthSensor(coordinator, entry),
            EONLastUpdateSensor(coordinator, entry),
            EONVirtualBatteryExpirationSensor(coordinator, entry),
            EONVirtualBatteryDataDateSensor(coordinator, entry),
        ]
    )


class EONVirtualBatterySensorBase(CoordinatorEntity[EONVirtualBatteryCoordinator], SensorEntity):
    """Base class for E.ON Virtual Battery sensors."""

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entry = entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"E.ON Virtual Battery ({entry.data['ean']})",
            manufacturer="E.ON / Distribuce24",
            model="Virtual Battery+",
        )

    @property
    def extra_state_attributes(self):
        """Return extra attributes."""
        if self.coordinator.data:
            return {
                "data_timestamp": self.coordinator.data.get(KEY_DATA_TIMESTAMP)
            }
        return {}


class EONVirtualBatteryStateSensor(EONVirtualBatterySensorBase):
    """Sensor for current battery state in kWh."""

    _attr_has_entity_name = True
    _attr_translation_key = "current_state_kwh"
    _attr_device_class = SensorDeviceClass.ENERGY_STORAGE
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_CURRENT_STATE_KWH}"
        self._attr_name = "Aktuální stav VB"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_CURRENT_STATE_KWH)
        return None

    @property
    def extra_state_attributes(self):
        """Return extra attributes."""
        attrs = super().extra_state_attributes
        if self.coordinator.data:
            last_day = self.coordinator.data.get(KEY_LAST_COMPLETE_DAY)
            attrs.update({
                "last_complete_day": last_day.isoformat() if last_day else None
            })
        return attrs


class EONVirtualBatteryPercentSensor(EONVirtualBatterySensorBase):
    """Sensor for current battery state in percent."""

    _attr_has_entity_name = True
    _attr_translation_key = "current_state_percent"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_CURRENT_STATE_PERCENT}"
        self._attr_name = "Stav VB v %"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_CURRENT_STATE_PERCENT)
        return None


class EONVirtualBatteryStoredMonthSensor(EONVirtualBatterySensorBase):
    """Sensor for energy stored in the current month."""

    _attr_has_entity_name = True
    _attr_translation_key = "stored_month_kwh"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_ULOZENO_MESIAC}"
        self._attr_name = "Uloženo do VB tento měsíc"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_ULOZENO_MESIAC)
        return None


class EONVirtualBatteryStoredMonthVtSensor(EONVirtualBatterySensorBase):
    """Sensor for energy stored in VT in the current month."""

    _attr_has_entity_name = True
    _attr_translation_key = "stored_month_vt_kwh"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_ULOZENO_MESIAC_VT}"
        self._attr_name = "Uloženo do VB tento měsíc (VT)"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_ULOZENO_MESIAC_VT)
        return None


class EONVirtualBatteryStoredMonthNtSensor(EONVirtualBatterySensorBase):
    """Sensor for energy stored in NT in the current month."""

    _attr_has_entity_name = True
    _attr_translation_key = "stored_month_nt_kwh"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_ULOZENO_MESIAC_NT}"
        self._attr_name = "Uloženo do VB tento měsíc (NT)"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_ULOZENO_MESIAC_NT)
        return None


class EONVirtualBatteryDrawnMonthSensor(EONVirtualBatterySensorBase):
    """Sensor for total energy drawn from VB in the current month."""

    _attr_has_entity_name = True
    _attr_translation_key = "drawn_month_kwh"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_CERPANIE_MESIAC}"
        self._attr_name = "Čerpání z VB tento měsíc (Spolu)"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_CERPANIE_MESIAC)
        return None


class EONVirtualBatteryDrawnMonthVtSensor(EONVirtualBatterySensorBase):
    """Sensor for energy drawn from VB in High Tariff (VT) in the current month."""

    _attr_has_entity_name = True
    _attr_translation_key = "drawn_month_vt_kwh"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_CERPANIE_MESIAC_VT}"
        self._attr_name = "Čerpání z VB tento měsíc (VT)"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_CERPANIE_MESIAC_VT)
        return None


class EONVirtualBatteryDrawnMonthNtSensor(EONVirtualBatterySensorBase):
    """Sensor for energy drawn from VB in Low Tariff (NT) in the current month."""

    _attr_has_entity_name = True
    _attr_translation_key = "drawn_month_nt_kwh"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_CERPANIE_MESIAC_NT}"
        self._attr_name = "Čerpání z VB tento měsíc (NT)"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_CERPANIE_MESIAC_NT)
        return None


class EONVirtualBatterySavingsMonthSensor(EONVirtualBatterySensorBase):
    """Sensor for estimated savings in the current month."""

    _attr_has_entity_name = True
    _attr_translation_key = "savings_month_czk"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "CZK"
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_USPORY_MESIAC}"
        self._attr_name = "Odhad úspor za silovou elektřinu"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_USPORY_MESIAC)
        return None


class EONVirtualBatteryBonusBalanceSensor(EONVirtualBatterySensorBase):
    """Sensor for E.ON balance bonus."""

    _attr_has_entity_name = True
    _attr_translation_key = "bonus_balance_czk"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "CZK"
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_BONUS_ROVNOVAHA}"
        self._attr_name = "Fixní měsíční bonus"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_BONUS_ROVNOVAHA, 0.0)
        return 0.0


class EONVirtualBatteryNetEffectMonthSensor(EONVirtualBatterySensorBase):
    """Sensor for net effect in the current month."""

    _attr_has_entity_name = True
    _attr_translation_key = "net_effect_month_czk"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "CZK"
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_EFEKT_MESIAC}"
        self._attr_name = "Čistý efekt"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_EFEKT_MESIAC)
        return None


class EONVirtualBatterySpilledMonthSensor(EONVirtualBatterySensorBase):
    """Sensor for energy spilled over capacity in the current month."""

    _attr_has_entity_name = True
    _attr_translation_key = "spilled_month_kwh"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_PREPAD_MESIAC}"
        self._attr_name = "Energie propadlá nad kapacitu"

    @property
    def native_value(self) -> float | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_PREPAD_MESIAC)
        return None


class EONLastUpdateSensor(EONVirtualBatterySensorBase):
    """Sensor for the last update date from the EGD portal."""

    _attr_has_entity_name = True
    _attr_translation_key = "last_update"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_LAST_UPDATE}"
        self._attr_name = "Poslední aktualizace dat"

    @property
    def native_value(self) -> datetime | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_LAST_UPDATE)
        return None


class EONVirtualBatteryExpirationSensor(EONVirtualBatterySensorBase):
    """Sensor for the virtual battery expiration date."""

    _attr_has_entity_name = True
    _attr_translation_key = "vb_expiration"
    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_VB_EXPIRATION}"
        self._attr_name = "Platnost VB"

    @property
    def native_value(self) -> date | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_VB_EXPIRATION)
        return None


class EONVirtualBatteryDataDateSensor(EONVirtualBatterySensorBase):
    """Sensor for the date the VB data is valid for."""

    _attr_has_entity_name = True
    _attr_translation_key = "data_date"
    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, coordinator: EONVirtualBatteryCoordinator, entry: ConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_{KEY_DATA_DATE}"
        self._attr_name = "Platnost dat VB"

    @property
    def native_value(self) -> date | None:
        """Return the state of the sensor."""
        if self.coordinator.data:
            return self.coordinator.data.get(KEY_DATA_DATE)
        return None
