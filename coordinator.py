"""DataUpdateCoordinator for E.ON Virtual Battery."""
from __future__ import annotations

import logging
from datetime import datetime, date, timezone, timedelta
from zoneinfo import ZoneInfo

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy, PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .const import (
    CONF_EAN,
    CONF_CLIENT_SECRET,
    CONF_CLIENT_ID,
    CONF_BALANCE_ACTIVE,
    CONF_PRICE_VT,
    CONF_PRICE_NT,
    CONF_DIST_FEE_VT,
    CONF_DIST_FEE_NT,
    DOMAIN,
    UPDATE_INTERVAL,
    KEY_LAST_UPDATE,
    KEY_ULOZENO_MESIAC,
    KEY_CERPANIE_MESIAC,
    KEY_PREPAD_MESIAC,
    KEY_USPORY_MESIAC,
    KEY_VB_EXPIRATION,
    BILLING_START_MONTH,
    BILLING_START_DAY,
    KEY_DATA_DATE,
    KEY_DATA_TIMESTAMP,
    KEY_LAST_COMPLETE_DAY, KEY_CURRENT_STATE_KWH, KEY_CURRENT_STATE_PERCENT,
)
from .distribuce24.client import Distribuce24Client, Distribuce24HDOClient, EGDHdoSpecs
from .eon_virtual_battery_logic.logic import load_from_april_start

_LOGGER = logging.getLogger(__name__)

# Czech timezone for E.ON billing logic
CZ_TZ = ZoneInfo("Europe/Prague")


class EONVirtualBatteryCoordinator(DataUpdateCoordinator):
    """Class to manage fetching E.ON Virtual Battery data."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize."""
        self.config_entry = entry
        self.client = Distribuce24Client(
            hass=hass,
            client_id=entry.data[CONF_CLIENT_ID],
            client_secret=entry.data[CONF_CLIENT_SECRET]
        )
        self.ean = entry.data[CONF_EAN]
        
        self.balance_active = entry.data.get(CONF_BALANCE_ACTIVE, True)
        
        self.hdo_client = Distribuce24HDOClient(
            hass=hass,
            specs=EGDHdoSpecs(
                psc=entry.data.get("psc", "12345"),
                code_a=entry.data.get("code_a", "1"),
                code_b=entry.data.get("code_b", "2"),
                code_dp=entry.data.get("code_dp", "3"),
                sazba=entry.data.get("sazba", "D57d"),
            )
        )
        
        try:
            self.price_vt = float(entry.data.get(CONF_PRICE_VT, 4000.0))
        except ValueError:
            self.price_vt = 4000.0
            
        try:
            self.price_nt = float(entry.data.get(CONF_PRICE_NT, 3500.0))
        except ValueError:
            self.price_nt = 3500.0
            
        try:
            self.dist_fee_vt = float(entry.data.get(CONF_DIST_FEE_VT, 500.0))
        except ValueError:
            self.dist_fee_vt = 500.0
            
        try:
            self.dist_fee_nt = float(entry.data.get(CONF_DIST_FEE_NT, 200.0))
        except ValueError:
            self.dist_fee_nt = 200.0

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )

    def _get_vb_expiration_date(self) -> date:
        """Calculate the virtual battery expiration date."""
        today = datetime.now(tz=CZ_TZ).date()
        billing_start = date(today.year, BILLING_START_MONTH, BILLING_START_DAY)
        if today < billing_start:
            return billing_start
        return date(today.year + 1, BILLING_START_MONTH, BILLING_START_DAY)

    async def _async_update_data(self):
        """Fetch data from API endpoint."""
        try:
            await self.hdo_client.update()
            
            vb_processor = await load_from_april_start(
                client=self.client, 
                ean=self.ean, 
                balance=self.balance_active,
                price_vt=self.price_vt,
                price_nt=self.price_nt,
                dist_fee_vt=self.dist_fee_vt,
                dist_fee_nt=self.dist_fee_nt,
                hdo_client=self.hdo_client,
            )
            
            if not vb_processor:
                 raise UpdateFailed("Failed to load and process data")

            return await self.hass.async_add_executor_job(self._process_data_sync, vb_processor)

        except Exception as err:
            raise UpdateFailed(f"Error communicating with API: {err}") from err

    def _process_data_sync(self, vb_processor):
        """Synchronous method to process calculated data."""
        try:
            monthly_data_list = vb_processor.monthly_eon_summary()
            current_month_data = next((m for m in monthly_data_list if m.get("is_current_month")), None)
        except RuntimeError:
            current_month_data = None

        try:
            interval_monthly_data_list = vb_processor.monthly_summary()
            
            _LOGGER.info(f"Loaded {len(interval_monthly_data_list)} months from monthly_summary()")
            for i, m in enumerate(interval_monthly_data_list):
                month_name = getattr(m, 'year_month', getattr(m, 'month', f"Index {i}"))
                total_charging = getattr(m, 'vb_charging_kwh', getattr(m, 'vb_charging_vt_kwh', 0) + getattr(m, 'vb_charging_nt_kwh', 0))
                total_discharging = getattr(m, 'vb_discharging_kwh', getattr(m, 'vb_discharging_vt_kwh', 0) + getattr(m, 'vb_discharging_nt_kwh', 0))
                _LOGGER.info(
                    f"Month {month_name}: "
                    f"Charged={total_charging:.2f} "
                    f"(VT={getattr(m, 'vb_charging_vt_kwh', 0):.2f}, NT={getattr(m, 'vb_charging_nt_kwh', 0):.2f}), "
                    f"Discharged={total_discharging:.2f} "
                    f"(VT={getattr(m, 'vb_discharging_vt_kwh', 0):.2f}, NT={getattr(m, 'vb_discharging_nt_kwh', 0):.2f}), "
                    f"Savings={getattr(m, 'savings_czk', 0):.2f} CZK, "
                    f"Net Effect={getattr(m, 'net_effect_czk', 0):.2f} CZK, "
                    f"Spilled={getattr(m, 'vb_spilled_kwh', 0):.2f} kWh"
                )

            current_interval_month_data = interval_monthly_data_list[-1] if interval_monthly_data_list else None
        except RuntimeError:
            current_interval_month_data = None

        ulozeno_mesiac, ulozeno_mesiac_vt, ulozeno_mesiac_nt = 0.0, 0.0, 0.0
        cerpanie_mesiac, cerpanie_mesiac_vt, cerpanie_mesiac_nt = 0.0, 0.0, 0.0
        uspory_mesiac, efekt_mesiac, prepad_mesiac = 0.0, 0.0, 0.0
        bonus_rovnovaha = 450.0 if self.balance_active else 0.0

        now_date = datetime.now(tz=CZ_TZ)
        current_month_str = f"{now_date.year}-{now_date.month:02d}"

        if current_month_data:
            ulozeno_mesiac = current_month_data.get("stored_kwh", 0.0)
            cerpanie_mesiac = current_month_data.get("drawn_kwh", 0.0)

        # Iba ak posledné dáta naozaj patria do aktuálneho mesiaca, inak zostanú nuly (mesiac sa resetol)
        if current_interval_month_data and current_interval_month_data.month == current_month_str:
            ulozeno_mesiac_vt = current_interval_month_data.vb_charging_vt_kwh
            ulozeno_mesiac_nt = current_interval_month_data.vb_charging_nt_kwh
            cerpanie_mesiac_vt = current_interval_month_data.vb_discharging_vt_kwh
            cerpanie_mesiac_nt = current_interval_month_data.vb_discharging_nt_kwh
            uspory_mesiac = current_interval_month_data.savings_czk
            efekt_mesiac = current_interval_month_data.net_effect_czk
            prepad_mesiac = current_interval_month_data.vb_spilled_kwh

        return {
            KEY_CURRENT_STATE_KWH: getattr(vb_processor, 'current_state_kwh', 0),
            KEY_CURRENT_STATE_PERCENT: getattr(vb_processor, 'current_state_percent', 0),
            KEY_LAST_COMPLETE_DAY: getattr(vb_processor, 'last_complete_day', None),
            KEY_LAST_UPDATE: datetime.now(timezone.utc),
            KEY_VB_EXPIRATION: self._get_vb_expiration_date(),
            KEY_DATA_DATE: getattr(vb_processor, 'last_complete_day', None),
            KEY_DATA_TIMESTAMP: getattr(vb_processor, 'last_data_timestamp', None),
            KEY_ULOZENO_MESIAC: ulozeno_mesiac,
            "ulozeno_mesiac_vt": ulozeno_mesiac_vt,
            "ulozeno_mesiac_nt": ulozeno_mesiac_nt,
            KEY_CERPANIE_MESIAC: cerpanie_mesiac,
            "cerpanie_mesiac_vt": cerpanie_mesiac_vt,
            "cerpanie_mesiac_nt": cerpanie_mesiac_nt,
            KEY_USPORY_MESIAC: uspory_mesiac,
            "efekt_mesiac": efekt_mesiac,
            KEY_PREPAD_MESIAC: prepad_mesiac,
            "bonus_rovnovaha": bonus_rovnovaha,
        }

    async def import_statistics(self):
        """Import historical data as statistics."""
        _LOGGER.info("Starting statistics import.")
        
        vb_processor = await load_from_april_start(
            self.client, self.ean, balance=self.balance_active, price_vt=self.price_vt,
            price_nt=self.price_nt, dist_fee_vt=self.dist_fee_vt, dist_fee_nt=self.dist_fee_nt,
            hdo_client=self.hdo_client,
        )

        if not vb_processor:
            _LOGGER.error("Failed to load data for statistics import.")
            return

        daily_reports = await self.hass.async_add_executor_job(vb_processor.daily_summary)
        _LOGGER.debug(f"Loaded {len(daily_reports)} daily reports for processing.")

        sensor_metadata = {
            KEY_CURRENT_STATE_KWH: {"name": "Aktuální stav VB", "unit": UnitOfEnergy.KILO_WATT_HOUR, "device_class": SensorDeviceClass.ENERGY, "entity_id_suffix": "current_state_kwh", "sum_based": False},
            KEY_CURRENT_STATE_PERCENT: {"name": "Aktuální stav VB (%)", "unit": PERCENTAGE, "device_class": SensorDeviceClass.BATTERY, "entity_id_suffix": "current_state_percent", "sum_based": False},
            KEY_ULOZENO_MESIAC: {"name": "Uloženo do VB tento měsíc", "unit": UnitOfEnergy.KILO_WATT_HOUR, "device_class": SensorDeviceClass.ENERGY, "entity_id_suffix": "stored_month_kwh", "sum_based": True},
            "ulozeno_mesiac_vt": {"name": "Uloženo do VB tento měsíc (VT)", "unit": UnitOfEnergy.KILO_WATT_HOUR, "device_class": SensorDeviceClass.ENERGY, "entity_id_suffix": "stored_month_vt_kwh", "sum_based": True},
            "ulozeno_mesiac_nt": {"name": "Uloženo do VB tento měsíc (NT)", "unit": UnitOfEnergy.KILO_WATT_HOUR, "device_class": SensorDeviceClass.ENERGY, "entity_id_suffix": "stored_month_nt_kwh", "sum_based": True},
            KEY_CERPANIE_MESIAC: {"name": "Čerpání z VB tento měsíc (Spolu)", "unit": UnitOfEnergy.KILO_WATT_HOUR, "device_class": SensorDeviceClass.ENERGY, "entity_id_suffix": "drawn_month_kwh", "sum_based": True},
            "cerpanie_mesiac_vt": {"name": "Čerpání z VB tento měsíc (VT)", "unit": UnitOfEnergy.KILO_WATT_HOUR, "device_class": SensorDeviceClass.ENERGY, "entity_id_suffix": "drawn_month_vt_kwh", "sum_based": True},
            "cerpanie_mesiac_nt": {"name": "Čerpání z VB tento měsíc (NT)", "unit": UnitOfEnergy.KILO_WATT_HOUR, "device_class": SensorDeviceClass.ENERGY, "entity_id_suffix": "drawn_month_nt_kwh", "sum_based": True},
            KEY_PREPAD_MESIAC: {"name": "Energie propadlá nad kapacitu", "unit": UnitOfEnergy.KILO_WATT_HOUR, "device_class": SensorDeviceClass.ENERGY, "entity_id_suffix": "spilled_month_kwh", "sum_based": True},
            KEY_USPORY_MESIAC: {"name": "Odhad úspor za silovou elektřinu", "unit": "CZK", "device_class": SensorDeviceClass.MONETARY, "entity_id_suffix": "savings_month_czk", "sum_based": True},
            "efekt_mesiac": {"name": "Čistý efekt VB", "unit": "CZK", "device_class": SensorDeviceClass.MONETARY, "entity_id_suffix": "net_effect_month_czk", "sum_based": True},
        }

        from homeassistant.helpers import entity_registry as er
        ent_reg = er.async_get(self.hass)

        for key, meta in sensor_metadata.items():
            # Získame správne entity_id z registry na základe unique_id
            unique_id = f"{self.config_entry.entry_id}_{key}"
            entity_id = ent_reg.async_get_entity_id("sensor", DOMAIN, unique_id)
            statistic_id = entity_id if entity_id else f"sensor.{self.ean}_{meta['entity_id_suffix']}"
            
            stats, sum_value = [], 0
            monthly_sum = 0
            current_month = None
            is_sum_based = meta.get("sum_based", True)

            for report in daily_reports:
                value_map = {
                    KEY_CURRENT_STATE_KWH: report.vb_state_end_of_day_kwh,
                    KEY_CURRENT_STATE_PERCENT: round(report.vb_state_end_of_day_kwh / 4000.0 * 100, 1),
                    KEY_ULOZENO_MESIAC: report.vb_charging_kwh,
                    "ulozeno_mesiac_vt": report.vb_charging_vt_kwh,
                    "ulozeno_mesiac_nt": report.vb_charging_nt_kwh,
                    KEY_CERPANIE_MESIAC: report.vb_discharging_kwh,
                    "cerpanie_mesiac_vt": report.vb_discharging_vt_kwh,
                    "cerpanie_mesiac_nt": report.vb_discharging_nt_kwh,
                    KEY_PREPAD_MESIAC: report.vb_spilled_kwh,
                    KEY_USPORY_MESIAC: report.savings_czk,
                    "efekt_mesiac": report.net_effect_czk,
                }
                value = value_map.get(key)
                if value is None: continue

                # Oprava času pre štatistiky: zaokrúhlenie na celú hodinu a posun do UTC, ale logicky podľa lokálneho dňa.
                if is_sum_based:
                    # report.date is in ISO format, we treat it as representing the local day start
                    # then convert properly back to UTC for the statistics engine
                    local_dt = datetime.fromisoformat(report.date).replace(tzinfo=CZ_TZ)
                    start_ts = local_dt.astimezone(timezone.utc)
                else:
                    # End of day 23:00 in local time converted to UTC
                    local_dt = datetime.fromisoformat(report.date).replace(hour=23, minute=0, second=0, microsecond=0, tzinfo=CZ_TZ)
                    start_ts = local_dt.astimezone(timezone.utc)
                
                # Sledujeme lokálny mesiac
                month_key = (local_dt.year, local_dt.month)
                if current_month != month_key:
                    monthly_sum = 0
                    current_month = month_key
                
                if is_sum_based:
                    sum_value += value
                    monthly_sum += value
                    stat_to_add = {"start": start_ts, "sum": sum_value, "state": monthly_sum}
                else:
                    stat_to_add = {
                        "start": start_ts, 
                        "state": value,
                        "mean": value,
                        "min": value,
                        "max": value,
                    }
                stats.append(stat_to_add)

            metadata = {
                "has_mean": not is_sum_based, "has_sum": is_sum_based, "name": meta["name"],
                "source": "recorder", "statistic_id": statistic_id, "unit_of_measurement": meta["unit"],
            }
            
            _LOGGER.info(f"Importing {len(stats)} stats for '{statistic_id}'.")

            try:
                await get_instance(self.hass).async_add_executor_job(
                    async_import_statistics, self.hass, metadata, stats
                )
                _LOGGER.info(f"Successfully imported statistics for '{statistic_id}'.")
            except Exception as e:
                _LOGGER.error(f"Error importing statistics for '{statistic_id}': {e}", exc_info=True)
