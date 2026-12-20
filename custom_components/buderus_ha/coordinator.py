from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
import logging
from time import monotonic
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BuderusApiError, BuderusAuthError, BuderusPointTClient
from .const import (
    CONF_CONFIG_INTERVAL,
    CONF_DYNAMIC_INTERVAL,
    CONF_EMON_INTERVAL,
    CONF_FAST_INTERVAL,
    CONF_METADATA_INTERVAL,
    CONF_POLL_DHW,
    CONF_STATS_INTERVAL,
    DEFAULT_OPTIONS,
    DOMAIN,
    EMON_RESOURCE_PATHS,
)
from .emon import extract_emon_values
from .circuits import discover_heating_circuits

LOGGER = logging.getLogger(__name__)

RESOURCE_PATHS: tuple[str, ...] = (
    "/system/info",
    "/system/sensors/temperatures/outdoor_t1",
    "/gateway/serialId",
    "/gateway/dataProcessing/status",
    "/gateway/tzInfo/timeZone",
    "/gateway/uuid",
    "/gateway/wifi/mac",
    "/gateway/versionFirmware",
    "/gateway/versionHardware",
    "/heatingCircuits",
    "/heatingCircuits/hc1/activeSwitchProgram",
    "/heatingCircuits/hc1/operationMode",
    "/heatingCircuits/hc1/currentRoomSetpoint",
    "/heatingCircuits/hc1/manualRoomSetpoint",
    "/heatingCircuits/hc1/currentSuWiMode",
    "/heatingCircuits/hc1/heatCoolMode",
    "/heatingCircuits/hc1/heatingType",
    "/heatingCircuits/hc1/controlType",
    "/heatingCircuits/hc1/maxFlowTemp",
    "/heatingCircuits/hc1/overallStatus",
    "/heatingCircuits/hc1/roomtemperature",
    "/heatingCircuits/hc1/actualHumidity",
    "/heatingCircuits/hc1/suWiSwitchMode",
    "/heatingCircuits/hc1/suWiThreshold",
    "/heatingCircuits/hc1/switchProgramMode",
    "/heatingCircuits/hc1/boostMode",
    "/heatingCircuits/hc1/boostDuration",
    "/dhwCircuits",
    "/dhwCircuits/dhw1/actualTemp",
    "/dhwCircuits/dhw1/charge",
    "/dhwCircuits/dhw1/chargeDuration",
    "/dhwCircuits/dhw1/currentSetpoint",
    "/dhwCircuits/dhw1/operationMode",
    "/dhwCircuits/dhw1/overallStatus",
    "/dhwCircuits/dhw1/reduceTempOnAlarm",
    "/dhwCircuits/dhw1/singleChargeSetpoint",
    "/dhwCircuits/dhw1/tdMode",
    "/heatSources/info",
    "/heatSources/actualHeatDemand",
    "/heatSources/actualModulation",
    "/heatSources/chStatus",
    "/heatSources/compressor/status",
    "/heatSources/actualSupplyTemperature",
    "/heatSources/systemPressure",
    "/heatSources/returnTemperature",
    "/heatSources/numberOfStarts",
    "/heatSources/hs1/heatPumpType",
    "/heatSources/hs1/numberOfStarts",
    "/heatSources/hs1/type",
    "/heatSources/hs1/supplyFlowCondenserTemp",
    "/heatSources/Source/eHeater/status",
    "/heatSources/workingTime/totalSystem",
    "/system/brand",
    "/system/bus",
    "/system/country",
    "/system/globalSeasonOptimizer/currentMode",
    "/system/iSRC/supportStatus",
    "/notifications",
    # ---- every remaining readable resource this gateway serves ------------------------------------
    # Found by crawling /heatSources, /dhwCircuits, /heatingCircuits, /system, /gateway and /zones and by
    # probing 489 candidate paths from the community k40rf-bridge resource list against an MX300 gateway
    # (`/gateway/versionHardware` reports `K30RF_v1`, firmware 15.00.01): 97 leaves answer 200, and these
    # are the ones without an entity. A container can be forbidden while its leaves are readable —
    # `/heatSources/compressor` answers 403, `/heatSources/compressor/powerElecActual` does not — so
    # crawling the containers alone does not find them.
    "/heatSources/compressor/powerElecActual",
    "/heatSources/eHeater/powerElecActual",
    "/heatSources/hs1/refrigerant/status",
    "/heatSources/hs1/refrigerant/compressorActualSpeed",
    "/heatSources/hs1/workingTime",
    "/heatSources/systemPressureRange",
    "/heatSources/additionalHeater/flowTemp",
    "/heatSources/flameStatus",
    "/heatSources/pvContactState",
    "/heatSources/emStatus",
    "/dhwCircuits/dhw1/chargeRemainingTime",
    "/dhwCircuits/dhw1/currentTemperatureLevel",
    "/dhwCircuits/dhw1/temperatureLevels/eco",
    "/dhwCircuits/dhw1/temperatureLevels/low",
    "/dhwCircuits/dhw1/temperatureLevels/high",
    "/dhwCircuits/dhw1/temperatureLevels/off",
    "/heatingCircuits/hc1/boostRemainingTime",
    "/heatingCircuits/hc1/suWiCoolingThreshold",
    "/heatingCircuits/hc1/temperatureLevels/comfort2",
    "/heatingCircuits/hc1/temperatureLevels/eco",
    "/system/awayMode/enabled",
    "/gateway/versionFirmware",
    "/gateway/versionHardware",
    "/gateway/brand",
    "/gateway/swPrefix",
    "/gateway/wifi/ip/ipv4",
)

# Every resource above belongs to exactly one group. Group membership is based on
# how fast the value can meaningfully change, so users can tune one interval per
# group instead of polling all 82 resources every minute.
FAST_RESOURCES = frozenset({
    "/system/sensors/temperatures/outdoor_t1",
    "/heatingCircuits/hc1/currentRoomSetpoint",
    "/heatingCircuits/hc1/manualRoomSetpoint",
    "/heatingCircuits/hc1/roomtemperature",
    "/dhwCircuits/dhw1/actualTemp",
    "/dhwCircuits/dhw1/currentSetpoint",
    "/heatSources/actualSupplyTemperature",
    "/heatSources/returnTemperature",
})

DYNAMIC_RESOURCES = frozenset({
    "/system/awayMode/enabled",
    "/heatingCircuits/hc1/operationMode",
    "/heatingCircuits/hc1/overallStatus",
    "/heatingCircuits/hc1/actualHumidity",
    "/heatingCircuits/hc1/boostMode",
    "/heatingCircuits/hc1/boostRemainingTime",
    "/dhwCircuits/dhw1/charge",
    "/dhwCircuits/dhw1/operationMode",
    "/dhwCircuits/dhw1/overallStatus",
    "/dhwCircuits/dhw1/chargeRemainingTime",
    "/dhwCircuits/dhw1/currentTemperatureLevel",
    "/heatSources/actualHeatDemand",
    "/heatSources/actualModulation",
    "/heatSources/chStatus",
    "/heatSources/compressor/status",
    "/heatSources/systemPressure",
    "/heatSources/hs1/supplyFlowCondenserTemp",
    "/heatSources/Source/eHeater/status",
    "/heatSources/compressor/powerElecActual",
    "/heatSources/eHeater/powerElecActual",
    "/heatSources/hs1/refrigerant/status",
    "/heatSources/hs1/refrigerant/compressorActualSpeed",
    "/heatSources/additionalHeater/flowTemp",
    "/heatSources/flameStatus",
    "/heatSources/emStatus",
    "/notifications",
})

CONFIG_RESOURCES = frozenset({
    "/gateway/dataProcessing/status",
    "/heatingCircuits/hc1/activeSwitchProgram",
    "/heatingCircuits/hc1/currentSuWiMode",
    "/heatingCircuits/hc1/heatCoolMode",
    "/heatingCircuits/hc1/maxFlowTemp",
    "/heatingCircuits/hc1/boostDuration",
    "/heatingCircuits/hc1/temperatureLevels/comfort2",
    "/dhwCircuits/dhw1/chargeDuration",
    "/dhwCircuits/dhw1/singleChargeSetpoint",
    "/dhwCircuits/dhw1/temperatureLevels/eco",
    "/dhwCircuits/dhw1/temperatureLevels/low",
    "/dhwCircuits/dhw1/temperatureLevels/high",
    "/heatSources/pvContactState",
})

STATS_RESOURCES = frozenset({
    "/system/globalSeasonOptimizer/currentMode",
    "/heatingCircuits/hc1/suWiThreshold",
    "/heatingCircuits/hc1/suWiCoolingThreshold",
    "/heatingCircuits/hc1/temperatureLevels/eco",
    "/heatSources/numberOfStarts",
    "/heatSources/hs1/numberOfStarts",
    "/heatSources/workingTime/totalSystem",
    "/heatSources/hs1/workingTime",
})

CACHE_RESOURCES = frozenset({
    "/system/info",
    "/system/brand",
    "/system/bus",
    "/system/country",
    "/system/iSRC/supportStatus",
    "/gateway/serialId",
    "/gateway/tzInfo/timeZone",
    "/gateway/versionFirmware",
    "/gateway/versionHardware",
    "/gateway/brand",
    "/gateway/swPrefix",
    "/gateway/wifi/ip/ipv4",
    "/heatingCircuits",
    "/heatingCircuits/hc1/heatingType",
    "/heatingCircuits/hc1/controlType",
    "/heatingCircuits/hc1/suWiSwitchMode",
    "/heatingCircuits/hc1/switchProgramMode",
    "/dhwCircuits/dhw1/reduceTempOnAlarm",
    "/dhwCircuits/dhw1/tdMode",
    "/heatSources/hs1/heatPumpType",
    "/heatSources/hs1/type",
})

SKIPPED_RESOURCES = frozenset({
    "/gateway/uuid",
    "/gateway/wifi/mac",
    "/dhwCircuits",
    "/dhwCircuits/dhw1/temperatureLevels/off",
    "/heatSources/info",
    "/heatSources/systemPressureRange",
})

CACHE = "cache"
FAST = "fast"
DYNAMIC = "dynamic"
CONFIG = "config"
STATS = "stats"
EMON = "emon"

RESOURCE_GROUPS: dict[str, frozenset[str]] = {
    CACHE: CACHE_RESOURCES,
    FAST: FAST_RESOURCES,
    DYNAMIC: DYNAMIC_RESOURCES,
    CONFIG: CONFIG_RESOURCES,
    STATS: STATS_RESOURCES,
}

INTERVAL_OPTIONS: dict[str, str] = {
    CACHE: CONF_METADATA_INTERVAL,
    DYNAMIC: CONF_DYNAMIC_INTERVAL,
    CONFIG: CONF_CONFIG_INTERVAL,
    STATS: CONF_STATS_INTERVAL,
    EMON: CONF_EMON_INTERVAL,
}


def _is_dhw_path(path: str) -> bool:
    return (
        path == "/dhwCircuits"
        or path.startswith("/dhwCircuits/")
        or path == "/heatSources/emon/dhwConsumption"
    )


def _expand_paths(templates: Iterable[str], circuits: tuple[str, ...]) -> list[str]:
    paths: list[str] = []
    for template in templates:
        if "/hc1/" in template:
            paths.extend(template.replace("/hc1/", f"/{circuit}/", 1) for circuit in circuits)
        else:
            paths.append(template)
    return list(dict.fromkeys(paths))


class BuderusDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch PointT resources according to the configured polling groups."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: BuderusPointTClient,
        gateway_id: str,
        options: dict[str, Any] | None = None,
    ) -> None:
        self.options: dict[str, Any] = {**DEFAULT_OPTIONS, **(options or {})}
        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=int(self.options[CONF_FAST_INTERVAL])),
        )
        self.client = client
        self.gateway_id = gateway_id
        self.heating_circuits: tuple[str, ...] = ("hc1",)
        self._gateway: dict[str, Any] | None = None
        self._partnumber: dict[str, Any] | None = None
        self._resources: dict[str, dict[str, Any]] = {}
        self._next_update: dict[str, float] = {
            CACHE: 0.0,
            DYNAMIC: 0.0,
            CONFIG: 0.0,
            STATS: 0.0,
            EMON: 0.0,
        }

    def _interval(self, group: str) -> float:
        option = INTERVAL_OPTIONS[group]
        return max(1, int(self.options[option])) * 60

    def _group_paths(self, group: str) -> list[str]:
        paths = _expand_paths(RESOURCE_GROUPS[group], self.heating_circuits)
        if not self.options.get(CONF_POLL_DHW, True):
            paths = [path for path in paths if not _is_dhw_path(path)]
        return paths

    async def _async_fetch(self, paths: Iterable[str], errors: dict[str, str]) -> dict[str, dict[str, Any]]:
        resources: dict[str, dict[str, Any]] = {}
        for path in paths:
            try:
                resources[path] = await self.client.get_resource(self.gateway_id, path)
            except BuderusApiError as err:
                errors[path] = str(err)
                LOGGER.debug("Failed to fetch %s: %s", path, err)
        return resources

    async def _async_update_cache(self, now: float, errors: dict[str, str]) -> None:
        try:
            gateway = await self.client.get_gateway(self.gateway_id)
            partnumber = await self.client.get_partnumber(self.gateway_id)
        except BuderusApiError as err:
            errors["/gateway"] = str(err)
            if self._gateway is None or self._partnumber is None:
                raise UpdateFailed(str(err)) from err
        else:
            self._gateway = gateway
            self._partnumber = partnumber

        try:
            container = await self.client.get_resource(self.gateway_id, "/heatingCircuits")
        except BuderusApiError as err:
            errors["/heatingCircuits"] = str(err)
            LOGGER.debug("Failed to fetch /heatingCircuits: %s", err)
        else:
            self._resources["/heatingCircuits"] = container
            discovered = discover_heating_circuits(container)
            if discovered:
                self.heating_circuits = discovered

        cache_paths = [
            path for path in self._group_paths(CACHE) if path != "/heatingCircuits"
        ]
        self._resources.update(await self._async_fetch(cache_paths, errors))
        self._next_update[CACHE] = now + self._interval(CACHE)

    async def _async_update_data(self) -> dict[str, Any]:
        errors: dict[str, str] = {}
        now = monotonic()

        if now >= self._next_update[CACHE] or self._gateway is None or self._partnumber is None:
            await self._async_update_cache(now, errors)

        for group in (FAST, DYNAMIC, CONFIG, STATS):
            if group == FAST or now >= self._next_update[group]:
                self._resources.update(await self._async_fetch(self._group_paths(group), errors))
                if group != FAST:
                    self._next_update[group] = now + self._interval(group)

        await self._async_update_emon_resources(now, errors)

        if not self._resources:
            raise UpdateFailed("No Buderus resources could be fetched")

        return {
            "gateway": self._gateway or {},
            "partnumber": self._partnumber or {},
            "resources": dict(self._resources),
            "errors": errors,
        }

    async def async_refresh_resource(self, path: str) -> None:
        """Read back a single written resource without polling every group."""
        try:
            resource = await self.client.get_resource(self.gateway_id, path)
        except BuderusApiError as err:
            LOGGER.debug("Failed to refresh %s: %s", path, err)
            return
        self._resources[path] = resource
        current = self.data or {}
        resources = dict(current.get("resources", {}))
        resources[path] = resource
        errors = {key: value for key, value in current.get("errors", {}).items() if key != path}
        self.async_set_updated_data({**current, "resources": resources, "errors": errors})

    async def _async_update_emon_resources(self, now: float, errors: dict[str, str]) -> None:
        """Refresh optional lifetime energy counters at the configured EMON interval."""
        if now < self._next_update[EMON]:
            return
        self._next_update[EMON] = now + self._interval(EMON)

        paths = list(EMON_RESOURCE_PATHS)
        if not self.options.get(CONF_POLL_DHW, True):
            paths = [path for path in paths if not _is_dhw_path(path)]

        for path in paths:
            try:
                payload = await self.client.get_resource(self.gateway_id, path)
            except BuderusAuthError as err:
                if err.status == 401:
                    self._next_update[EMON] = 0.0
                    raise UpdateFailed(str(err)) from err
                self._resources.pop(path, None)
                LOGGER.debug("EMON resource %s is not supported", path)
            except BuderusApiError as err:
                errors[path] = str(err)
                LOGGER.debug("Failed to fetch EMON resource %s: %s", path, err)
            else:
                if not extract_emon_values(payload):
                    message = f"Unexpected or empty EMON response for {path}"
                    errors[path] = message
                    LOGGER.debug(message)
                    continue
                self._resources[path] = payload
