from __future__ import annotations

from typing import Any

DOMAIN = "buderus_ha"

CONF_ACCESS_TOKEN = "access_token"
CONF_EXPIRES_AT = "expires_at"
CONF_GATEWAY_ID = "gateway_id"
CONF_REFRESH_TOKEN = "refresh_token"

CONF_FAST_INTERVAL = "fast_interval"
CONF_DYNAMIC_INTERVAL = "dynamic_interval"
CONF_CONFIG_INTERVAL = "config_interval"
CONF_STATS_INTERVAL = "stats_interval"
CONF_EMON_INTERVAL = "emon_interval"
CONF_METADATA_INTERVAL = "metadata_interval"
CONF_POLL_DHW = "poll_dhw"

# Fast interval is in seconds; the other intervals are in minutes.
DEFAULT_OPTIONS: dict[str, Any] = {
    CONF_FAST_INTERVAL: 60,
    CONF_DYNAMIC_INTERVAL: 5,
    CONF_CONFIG_INTERVAL: 15,
    CONF_STATS_INTERVAL: 60,
    CONF_EMON_INTERVAL: 30,
    CONF_METADATA_INTERVAL: 24 * 60,
    CONF_POLL_DHW: True,
}

DEFAULT_USER_AGENT = "DashApp/3.7.0 (iOS-Release)"
POINTT_BASE_URL = "https://pointt-api.bosch-thermotechnology.com/pointt-api/api/v1"

OAUTH_AUTHORIZE_URL = "https://singlekey-id.com/auth/connect/authorize"
OAUTH_CLIENT_ID = "762162C0-FA2D-4540-AE66-6489F189FADC"
OAUTH_REDIRECT_URI = "com.buderus.tt.dashtt://app/login"
OAUTH_SCOPES = (
    "openid",
    "email",
    "profile",
    "offline_access",
    "pointt.gateway.claiming",
    "pointt.gateway.removal",
    "pointt.gateway.list",
    "pointt.gateway.users",
    "pointt.gateway.resource.dashapp",
    "pointt.castt.flow.token-exchange",
    "bacon",
    "hcc.tariff.read",
)
OAUTH_STYLE_ID = "tt_bud"
OAUTH_TOKEN_URL = "https://singlekey-id.com/auth/connect/token"

PLATFORMS = ["number", "select", "sensor", "switch"]

EMON_TOTAL_CONSUMPTION_PATH = "/heatSources/emon/totalConsumption"
EMON_CH_CONSUMPTION_PATH = "/heatSources/emon/chConsumption"
EMON_DHW_CONSUMPTION_PATH = "/heatSources/emon/dhwConsumption"
EMON_COOLING_CONSUMPTION_PATH = "/heatSources/emon/coolingConsumption"

EMON_RESOURCE_PATHS: tuple[str, ...] = (
    EMON_TOTAL_CONSUMPTION_PATH,
    EMON_CH_CONSUMPTION_PATH,
    EMON_DHW_CONSUMPTION_PATH,
    EMON_COOLING_CONSUMPTION_PATH,
)
