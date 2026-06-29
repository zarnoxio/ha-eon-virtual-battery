"""
virtual_battery.py
====================
Module for calculating the state and economics of the "Virtual Battery+" service from E.ON (2026).

Rules according to E.ON documentation:
  - VB+ Capacity: 1, 2, 3 or 4 MWh (packages)
  - Monthly fees: 99 / 199 / 299 / 450 CZK
  - E.ON Balance Bonus: 450 CZK/month (deducted from the fee; if the fee is lower, the difference is paid out)
  - Energy above the capacity limit is forfeited (not returned)
  - The old VB ends on March 31, 2026 - the new VB+ starts at zero
  - Price of active electricity for savings estimation: configurable (default 4,000 CZK/MWh)
  - Capacity (Package) is calculated dynamically based on max energy reached in billing year.

Inputs (lists of dicts from the Distribuce24 API):
  [{'timestamp': '2026-01-27T00:00:00.000Z', 'value': 0.32, ...}, ...]
  where 'value' is in kW (15-minute interval -> kWh = value * 0.25)
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone, date, timedelta
from typing import Any
from calendar import monthrange
from zoneinfo import ZoneInfo

import pandas as pd

# Initialize logger
_LOGGER = logging.getLogger(__name__)

# Czech timezone for E.ON billing logic
CZ_TZ = ZoneInfo("Europe/Prague")


# ---------------------------------------------------------------------------
# Package Configuration
# ---------------------------------------------------------------------------

PACKAGES: dict[int, int] = {
    1: 99,
    2: 199,
    3: 299,
    4: 450,
}
"""Mapping of package capacity (MWh) -> monthly fee (CZK)."""

BALANCE_BONUS_CZKM: int = 450
"""Monthly reward for E.ON Balance (CZK)."""

VB_START_DATE: datetime = datetime(2026, 4, 1, tzinfo=CZ_TZ)
"""The new VB+ starts on April 1, 2026; state is not accumulated before this date."""


# ---------------------------------------------------------------------------
# Auxiliary Data Classes
# ---------------------------------------------------------------------------

@dataclass
class IntervalRecord:
    """Result of one 15-minute interval."""
    timestamp: datetime
    consumption_kwh: float
    feedin_kwh: float
    balance_kwh: float
    vb_charged_kwh: float
    vb_charged_vt_kwh: float
    vb_charged_nt_kwh: float
    vb_discharged_kwh: float
    vb_discharged_vt_kwh: float
    vb_discharged_nt_kwh: float
    vb_spilled_kwh: float
    vb_state_kwh: float
    is_nt: bool


@dataclass
class DailyReport:
    """Summary for one day."""
    date: str
    end_of_day_timestamp: datetime
    consumption_kwh: float
    feedin_kwh: float
    vb_charging_kwh: float
    vb_charging_vt_kwh: float
    vb_charging_nt_kwh: float
    vb_discharging_kwh: float
    vb_discharging_vt_kwh: float
    vb_discharging_nt_kwh: float
    vb_spilled_kwh: float
    vb_state_end_of_day_kwh: float
    savings_czk: float
    net_effect_czk: float


@dataclass
class MonthlyReport:
    """Summary for one calendar month."""
    month: str
    consumption_kwh: float
    feedin_kwh: float
    vb_charging_kwh: float
    vb_charging_vt_kwh: float
    vb_charging_nt_kwh: float
    vb_discharging_kwh: float
    vb_discharging_vt_kwh: float
    vb_discharging_nt_kwh: float
    vb_spilled_kwh: float
    capacity_mwh: int
    fee_czk: int
    balance_bonus_czk: int
    real_price_czk: int
    savings_czk: float
    net_effect_czk: float
    vb_state_end_kwh: float = 0.0


# ---------------------------------------------------------------------------
# Main Class
# ---------------------------------------------------------------------------

class VirtualBatteryCalculation:
    """
    Calculates the continuous state and economics of the Virtual Battery+ (E.ON, 2026).
    """

    def __init__(
        self,
        balance: bool = False,
        initial_state_kwh: float = 0.0,
        price_vt: float = 4000.0,
        price_nt: float = 3500.0,
        dist_fee_vt: float = 500.0,
        dist_fee_nt: float = 200.0,
    ) -> None:
        self.balance: bool = balance
        self.price_vt_kwh: float = price_vt / 1_000.0
        self.price_nt_kwh: float = price_nt / 1_000.0
        self.dist_fee_vt_kwh: float = dist_fee_vt / 1_000.0
        self.dist_fee_nt_kwh: float = dist_fee_nt / 1_000.0
        self.initial_state_kwh: float = initial_state_kwh
        self._intervals: list[IntervalRecord] = []
        self._monthly_max_states: dict[tuple[int, int], float] = {}

    def get_dynamic_capacity_mwh(self, max_state_kwh: float) -> int:
        """Determines the package size (MWh) based on the maximum state reached."""
        if max_state_kwh <= 1000: return 1
        if max_state_kwh <= 2000: return 2
        if max_state_kwh <= 3000: return 3
        return 4

    @staticmethod
    def _parse_record(record: dict[str, Any]) -> tuple[datetime | None, float | None]:
        """Returns (UTC timestamp, kW value) from one interval record."""
        ts_raw = record.get("timestamp", "")
        value_kw_raw = record.get("value")
        if not ts_raw or value_kw_raw is None:
            return None, None
        try:
            ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            value_kw = float(value_kw_raw)
            return ts, value_kw
        except (ValueError, TypeError):
            return None, None

    @staticmethod
    def _extract_intervals(source: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Normalizes API input into a flat list of intervals."""
        if not source: return []
        if isinstance(source[0], list):
            source = [item for sublist in source for item in sublist]
        if not source: return []
        first = source[0]
        if isinstance(first, dict) and "data" in first:
            return [item for envelope in source if isinstance(envelope, dict) for item in envelope.get("data", [])]
        return source

    @staticmethod
    def _records_to_series(source: list[dict[str, Any]]) -> dict[datetime, float]:
        """Converts source into a dict {timestamp: kW}."""
        intervals = VirtualBatteryCalculation._extract_intervals(source)
        return {ts: val for rec in intervals if isinstance(rec, dict) for ts, val in [VirtualBatteryCalculation._parse_record(rec)] if ts and val is not None}

    def _get_billing_year_start(self, timestamp: datetime) -> datetime:
        """Returns the start of the billing year (April 1st) for a given local timestamp."""
        ts_local = timestamp.astimezone(CZ_TZ)
        year = ts_local.year if ts_local.month >= 4 else ts_local.year - 1
        return datetime(year, 4, 1, tzinfo=CZ_TZ)

    async def calculate(
        self,
        consumption_records: list[dict[str, Any]],
        feedin_records: list[dict[str, Any]],
        hdo_client: Any = None,
    ) -> "VirtualBatteryCalculation":
        """Processes records and calculates the continuous VB+ state."""
        consumption_map = self._records_to_series(consumption_records)
        feedin_map = self._records_to_series(feedin_records)
        
        all_timestamps = sorted([ts for ts in set(consumption_map) | set(feedin_map) if ts >= VB_START_DATE])
        if not all_timestamps:
            _LOGGER.warning("No data available on or after the VB_START_DATE.")
            return self

        hdo_states = {}
        if hdo_client:
            try:
                tasks = [hdo_client.is_nt_active(ts) for ts in all_timestamps]
                hdo_states = {ts: "ON" for ts, is_nt in zip(all_timestamps, await asyncio.gather(*tasks)) if is_nt}
            except Exception as e:
                _LOGGER.warning(f"Failed to fetch HDO states: {e}")

        vb_state = self.initial_state_kwh
        intervals = []
        current_billing_year_start = None
        max_state_in_billing_year = 0.0

        current_month = None
        monthly_feedin_total = 0.0
        monthly_consumption_total = 0.0
        monthly_start_state = self.initial_state_kwh

        for ts in all_timestamps:
            ts_local = ts.astimezone(CZ_TZ)
            billing_year_start = self._get_billing_year_start(ts_local)

            if current_billing_year_start != billing_year_start:
                if current_billing_year_start is not None:
                    vb_state = 0.0
                current_billing_year_start = billing_year_start
                max_state_in_billing_year = vb_state
                monthly_start_state = vb_state
                monthly_feedin_total = 0.0
                monthly_consumption_total = 0.0

            # Detekcia nového mesiaca na základe lokálneho času
            if current_month is None:
                current_month = (ts_local.year, ts_local.month)
            elif current_month != (ts_local.year, ts_local.month):
                # SME V NOVOM MESIACI - UROBÍME E.ON TRUE-UP
                # E.ON ignoruje naše denné dropy na nulu. Vypočítame teoretický stav:
                eon_theoretical_state = monthly_start_state + monthly_feedin_total - monthly_consumption_total
                
                # Zostatok nemôže byť záporný
                eon_theoretical_state = max(0.0, eon_theoretical_state)
                # Zostatok nemôže prekročiť 4000
                eon_theoretical_state = min(4000.0, eon_theoretical_state)

                # TVRDÝ RESET STAVU BATÉRIE podľa E.ONu
                vb_state = round(eon_theoretical_state, 5)
                
                # Pripravíme premenné na ďalší mesiac
                monthly_start_state = vb_state
                monthly_feedin_total = 0.0
                monthly_consumption_total = 0.0
                current_month = (ts_local.year, ts_local.month)

            is_nt = hdo_states.get(ts) == "ON"

            raw_consumption_kw = consumption_map.get(ts, 0.0)
            raw_feedin_kw = feedin_map.get(ts, 0.0)

            consumption_kwh = raw_consumption_kw * 0.25
            feedin_kwh = raw_feedin_kw * 0.25

            charged = 0.0
            discharged = 0.0
            spilled = 0.0

            if feedin_kwh > 0:
                space = 4000.0 - vb_state
                actual_charge = min(feedin_kwh, space)
                spilled = feedin_kwh - actual_charge
                charged = actual_charge
                vb_state = round(vb_state + actual_charge, 5)

            if consumption_kwh > 0:
                actual_discharge = min(consumption_kwh, vb_state)
                discharged = actual_discharge
                vb_state = round(vb_state - actual_discharge, 5)
            
            # Kumulácia pre mesačný True-Up (surové kWh bez nettingu)
            monthly_consumption_total += consumption_kwh
            monthly_feedin_total += feedin_kwh
            
            net_balance = round(feedin_kwh - consumption_kwh, 5)

            charged_vt, charged_nt = 0.0, 0.0
            discharged_vt, discharged_nt = 0.0, 0.0

            if is_nt:
                charged_nt = charged
                discharged_nt = discharged
            else:
                charged_vt = charged
                discharged_vt = discharged

            if vb_state > max_state_in_billing_year:
                max_state_in_billing_year = vb_state
            
            month_key = (ts_local.year, ts_local.month)
            if self._monthly_max_states.get(month_key, 0.0) < max_state_in_billing_year:
                self._monthly_max_states[month_key] = max_state_in_billing_year

            intervals.append(IntervalRecord(
                timestamp=ts,
                consumption_kwh=consumption_kwh,
                feedin_kwh=feedin_kwh,
                balance_kwh=net_balance,
                vb_charged_kwh=charged,
                vb_charged_vt_kwh=charged_vt,
                vb_charged_nt_kwh=charged_nt,
                vb_discharged_kwh=discharged,
                vb_discharged_vt_kwh=discharged_vt,
                vb_discharged_nt_kwh=discharged_nt,
                vb_spilled_kwh=spilled,
                vb_state_kwh=vb_state,
                is_nt=is_nt
            ))
        
        self._intervals = intervals
        return self

    def daily_summary(self) -> list[DailyReport]:
        """Returns a list of daily reports based on local CZ time."""
        if not self._intervals: return []
        df = self._to_raw_df()
        df["timestamp_local"] = df["timestamp"].dt.tz_convert(CZ_TZ)
        df["date"] = df["timestamp_local"].dt.date
        
        daily = []
        for day, grp in df.groupby("date"):
            ts_local = pd.to_datetime(day)
            end_of_day_ts = datetime(ts_local.year, ts_local.month, ts_local.day, 23, 59, 59, tzinfo=CZ_TZ)
            
            discharged_vt = grp["vb_discharged_vt_kwh"].sum()
            discharged_nt = grp["vb_discharged_nt_kwh"].sum()
            savings = (discharged_vt * self.price_vt_kwh) + (discharged_nt * self.price_nt_kwh)
            
            month_key = (ts_local.year, ts_local.month)
            capacity_mwh = self.get_dynamic_capacity_mwh(self._monthly_max_states.get(month_key, 0.0))
            real_price = PACKAGES[capacity_mwh] - (BALANCE_BONUS_CZKM if self.balance else 0)
            net_effect = savings - (real_price / ts_local.days_in_month)
            
            daily.append(DailyReport(
                date=day.isoformat(),
                end_of_day_timestamp=end_of_day_ts,
                consumption_kwh=round(grp["consumption_kwh"].sum(), 4),
                feedin_kwh=round(grp["feedin_kwh"].sum(), 4),
                vb_charging_kwh=round(grp["vb_charged_kwh"].sum(), 4),
                vb_charging_vt_kwh=round(grp["vb_charged_vt_kwh"].sum(), 4),
                vb_charging_nt_kwh=round(grp["vb_charged_nt_kwh"].sum(), 4),
                vb_discharging_kwh=round(grp["vb_discharged_kwh"].sum(), 4),
                vb_discharging_vt_kwh=round(discharged_vt, 4),
                vb_discharging_nt_kwh=round(discharged_nt, 4),
                vb_spilled_kwh=round(grp["vb_spilled_kwh"].sum(), 4),
                vb_state_end_of_day_kwh=round(grp["vb_state_kwh"].iloc[-1], 4),
                savings_czk=round(savings, 2),
                net_effect_czk=round(net_effect, 2),
            ))
        return daily

    def monthly_summary(self) -> list[MonthlyReport]:
        """Returns a list of monthly reports including economics based on local CZ time."""
        if not self._intervals: return []
        df = self._to_raw_df()
        df["timestamp_local"] = df["timestamp"].dt.tz_convert(CZ_TZ)
        df["month_str"] = df["timestamp_local"].dt.strftime('%Y-%m')
        reports = []
        
        state_start = self.initial_state_kwh
        
        for month_str, grp in df.groupby("month_str"):
            year, month = map(int, month_str.split('-'))
            
            # Surové totals za mesiac
            consumption = grp["consumption_kwh"].sum()
            feedin = grp["feedin_kwh"].sum()
            spilled = grp["vb_spilled_kwh"].sum()
            
            # Sumy z denných simulácií (ponecháme len nabíjanie)
            charged = feedin  # E.ON berie surový feedin
            charged_vt = grp[~grp["is_nt"]]["feedin_kwh"].sum()
            charged_nt = grp[grp["is_nt"]]["feedin_kwh"].sum()

            # E.ON RETROAKTÍVNY TRUE-UP PRE VYBÍJANIE A ÚSPORY
            total_available = state_start + feedin
            s_vt = grp[~grp["is_nt"]]["consumption_kwh"].sum()
            s_nt = grp[grp["is_nt"]]["consumption_kwh"].sum()

            if total_available >= consumption:
                # Batéria retroaktívne pokryje CELÚ spotrebu mesiaca
                discharged = consumption
                discharged_vt = s_vt
                discharged_nt = s_nt
            else:
                # Batéria nepokryje všetko, rozdelíme to proporcionálne
                discharged = total_available
                ratio_vt = s_vt / consumption if consumption > 0 else 0
                discharged_vt = total_available * ratio_vt
                discharged_nt = total_available * (1 - ratio_vt)

            savings = (discharged_vt * self.price_vt_kwh) + (discharged_nt * self.price_nt_kwh)
            
            # Nový koncový stav
            state_end = max(0.0, total_available - consumption)
            state_end = min(4000.0, state_end)

            capacity_mwh = self.get_dynamic_capacity_mwh(self._monthly_max_states.get((year, month), 0.0))
            real_price = PACKAGES[capacity_mwh] - (BALANCE_BONUS_CZKM if self.balance else 0)
            
            reports.append(MonthlyReport(
                month=month_str,
                consumption_kwh=round(consumption, 4),
                feedin_kwh=round(feedin, 4),
                vb_charging_kwh=round(charged, 4),
                vb_charging_vt_kwh=round(charged_vt, 4),
                vb_charging_nt_kwh=round(charged_nt, 4),
                vb_discharging_kwh=round(discharged, 4),
                vb_discharging_vt_kwh=round(discharged_vt, 5),
                vb_discharging_nt_kwh=round(discharged_nt, 5),
                vb_spilled_kwh=round(spilled, 4),
                capacity_mwh=capacity_mwh,
                fee_czk=PACKAGES[capacity_mwh],
                balance_bonus_czk=(BALANCE_BONUS_CZKM if self.balance else 0),
                real_price_czk=real_price,
                savings_czk=round(savings, 2),
                net_effect_czk=round(savings - real_price, 2),
                vb_state_end_kwh=round(state_end, 4)
            ))
            
            state_start = state_end
            
        return reports

    def _to_raw_df(self) -> pd.DataFrame:
        df = pd.DataFrame([vars(r) for r in self._intervals])
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        return df

    @property
    def current_state_kwh(self) -> float:
        """Current VB state in kWh."""
        if not self._intervals: return 0.0
        from collections import defaultdict
        daily = defaultdict(list)
        for rec in self._intervals: daily[rec.timestamp.astimezone(CZ_TZ).date()].append(rec)
        for day in sorted(daily.keys(), reverse=True):
            if len(daily[day]) >= 90: return sorted(daily[day], key=lambda r: r.timestamp)[-1].vb_state_kwh
        return self._intervals[-1].vb_state_kwh if self._intervals else 0.0

    @property
    def current_state_percent(self) -> float:
        """Current VB state in % of the MAX package capacity (4000)."""
        return round(self.current_state_kwh / 4000.0 * 100, 1) if self._intervals else 0.0

    @property
    def last_complete_day(self) -> date | None:
        """The date of the last day from which the current state originates."""
        if not self._intervals: return None
        from collections import defaultdict
        daily = defaultdict(list)
        for rec in self._intervals: daily[rec.timestamp.astimezone(CZ_TZ).date()].append(rec)
        for day in sorted(daily.keys(), reverse=True):
            if len(daily[day]) >= 90: return day
        return self._intervals[-1].timestamp.astimezone(CZ_TZ).date() if self._intervals else None

    @property
    def last_data_timestamp(self) -> datetime | None:
        """The timestamp of the last available data interval."""
        return self._intervals[-1].timestamp if self._intervals else None

    def monthly_eon_summary(self) -> list[dict]:
        """Recalculates monthly results using E.ON's billing logic."""
        if not self._intervals: return []
        
        now_local = datetime.now(tz=timezone.utc).astimezone(CZ_TZ)
        current_month_key = (now_local.year, now_local.month)
        
        df = self._to_raw_df()
        df["timestamp_local"] = df["timestamp"].dt.tz_convert(CZ_TZ)
        df["year"] = df["timestamp_local"].dt.year
        df["month"] = df["timestamp_local"].dt.month
        
        reports = []
        state_start = self.initial_state_kwh
        
        for (year, month), grp in df.groupby(["year", "month"]):
            is_current = (year, month) == current_month_key
            
            feedin = grp["feedin_kwh"].sum()
            consumption = grp["consumption_kwh"].sum()
            
            stored = grp["vb_charged_kwh"].sum()
            drawn = grp["vb_discharged_kwh"].sum()
            
            # Mesačné zarovnanie (True-up)
            net_balance = feedin - consumption
            state_end = max(0.0, state_start + net_balance)
            state_end = min(4000.0, state_end)
            
            reports.append({
                "month": f"{year}-{month:02d}",
                "feedin_kwh": round(feedin, 4),
                "consumption_kwh": round(consumption, 4),
                "stored_kwh": round(stored, 4),
                "drawn_kwh": round(drawn, 4),
                "state_start_kwh": round(state_start, 4),
                "state_end_kwh": round(state_end, 4),
                "is_current_month": is_current
            })
            
            state_start = state_end

        return reports

async def load_from_april_start(
    client, ean: str, balance: bool = True, price_vt: float = 4000.0, price_nt: float = 3500.0,
    dist_fee_vt: float = 500.0, dist_fee_nt: float = 200.0, hdo_client: Any = None,
    feedin_profile: str = "ISC1", consumption_profile: str = "ICC1"
) -> VirtualBatteryCalculation:
    """Downloads data and returns a filled VirtualBatteryCalculation object."""
    start_date = VB_START_DATE
    now = datetime.now(timezone.utc).astimezone(CZ_TZ)
    effective_date_to = now.replace(
        hour=23, minute=59, second=59, microsecond=0
    )
    all_feedin_raw, all_consumption_raw = [], []
    current_month_start = start_date.replace(day=1)
    
    while current_month_start <= effective_date_to:
        month_end = current_month_start.replace(day=monthrange(current_month_start.year, current_month_start.month)[1], hour=23, minute=59, second=59)
        api_date_to = min(effective_date_to, month_end)
        
        # Try to download data for the whole requested period
        # If it fails (e.g. because of the newest days), fallback to previous days until successful
        fallback_date_to = api_date_to
        success = False
        
        while fallback_date_to >= current_month_start:
            _LOGGER.info(f"Downloading data for: {current_month_start.strftime('%Y-%m-%d')} to {fallback_date_to.strftime('%Y-%m-%d')}")
            try:
                feedin_raw, consumption_raw = await asyncio.gather(
                    client.async_get_spotreby(ean, feedin_profile, current_month_start, fallback_date_to),
                    client.async_get_spotreby(ean, consumption_profile, current_month_start, fallback_date_to)
                )
                if feedin_raw and consumption_raw:
                    all_feedin_raw.append(feedin_raw)
                    all_consumption_raw.append(consumption_raw)
                    success = True
                    break
                else:
                    _LOGGER.debug(f"Data returned empty for {current_month_start.strftime('%Y-%m-%d')} to {fallback_date_to.strftime('%Y-%m-%d')}, trying previous day.")
            except Exception as e:
                _LOGGER.debug(f"Data download failed for {current_month_start.strftime('%Y-%m-%d')} to {fallback_date_to.strftime('%Y-%m-%d')}: {e}, trying previous day.")
            
            # Fallback by one day
            fallback_date_to = (fallback_date_to - timedelta(days=1)).replace(hour=23, minute=59, second=59, microsecond=0)
            
        if not success:
            _LOGGER.warning(f"Failed to download data for any period between {current_month_start.strftime('%Y-%m-%d')} and {api_date_to.strftime('%Y-%m-%d')}.")
            break
            
        current_month_start = (current_month_start.replace(day=1) + timedelta(days=32)).replace(day=1)

    vb = VirtualBatteryCalculation(balance=balance, initial_state_kwh=0.0, price_vt=price_vt, price_nt=price_nt, dist_fee_vt=dist_fee_vt, dist_fee_nt=dist_fee_nt)
    await vb.calculate(all_consumption_raw, all_feedin_raw, hdo_client)
    return vb