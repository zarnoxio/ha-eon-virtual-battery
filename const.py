"""Constants for the E.ON Virtual Battery integration."""
from datetime import timedelta

DOMAIN = "eon_vb"

CONF_EAN = "ean"
CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"
CONF_CAPACITY_MWH = "capacity_mwh"

CONF_BALANCE_ACTIVE = "rovnovaha_aktivni"
CONF_PRICE_VT = "cena_vt"
CONF_PRICE_NT = "cena_nt"
CONF_DIST_FEE_VT = "distribucni_poplatok_vt"
CONF_DIST_FEE_NT = "distribucni_poplatok_nt"

# HDO constants
CONF_HDO_PSC = "hdo_psc"
CONF_HDO_CODE_A = "hdo_code_a"
CONF_HDO_CODE_B = "hdo_code_b"
CONF_HDO_CODE_DP = "hdo_code_dp"
CONF_HDO_SAZBA = "hdo_sazba"
CONF_HDO_RELAY = "hdo_relay"
CONF_HDO_REGION = "hdo_region"


# Billing cycle constants
BILLING_START_MONTH = 4
BILLING_START_DAY = 1

# Capacity limits and pricing (in kWh and CZK)
MAX_CAPACITY_KWH = 4000
PACKAGE_PRICES = {
    1000: 99,
    2000: 199,
    3000: 299,
    4000: 450
}

# Bonus
ROVNOVAHA_BONUS_CZK = 450

# Calculation constants
INTERVAL_MULTIPLIER = 0.25  # kW to kWh for 15-minute intervals

UPDATE_INTERVAL = timedelta(hours=6)  # Data from Distribuce24 updates usually once a day

# Sensor keys
KEY_CURRENT_STATE_KWH = "current_state_kwh"
KEY_CURRENT_STATE_PERCENT = "current_state_percent"
KEY_LAST_COMPLETE_DAY = "last_complete_day"
KEY_ULOZENO_MESIAC = "ulozeno_mesiac"
KEY_ULOZENO_MESIAC_VT = "ulozeno_mesiac_vt"
KEY_ULOZENO_MESIAC_NT = "ulozeno_mesiac_nt"
KEY_CERPANIE_MESIAC = "cerpanie_mesiac"
KEY_CERPANIE_MESIAC_VT = "cerpanie_mesiac_vt"
KEY_CERPANIE_MESIAC_NT = "cerpanie_mesiac_nt"
KEY_USPORY_MESIAC = "uspory_mesiac"
KEY_EFEKT_MESIAC = "efekt_mesiac"
KEY_PREPAD_MESIAC = "prepad_mesiac"
KEY_BONUS_ROVNOVAHA = "bonus_rovnovaha"
KEY_LAST_UPDATE = "last_update"
KEY_VB_EXPIRATION = "vb_expiration"
KEY_DATA_DATE = "data_date"
KEY_DATA_TIMESTAMP = "data_timestamp"
