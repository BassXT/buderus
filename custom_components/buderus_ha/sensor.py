from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfEnergy,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    EMON_CH_CONSUMPTION_PATH,
    EMON_COOLING_CONSUMPTION_PATH,
    EMON_DHW_CONSUMPTION_PATH,
    EMON_TOTAL_CONSUMPTION_PATH,
)
from .coordinator import BuderusDataUpdateCoordinator
from .emon import emon_value, environmental_energy, total_electricity
from .enum_helpers import enum_slug, enum_state
from .circuits import circuit_placeholders, humidity_value, register_entities

_LOGGER = logging.getLogger(__name__)

# Enum values that were already reported as unknown, so each one is logged once
# per Home Assistant run instead of on every coordinator update.
_REPORTED_UNKNOWN_ENUM_VALUES: set[tuple[str, str]] = set()

@dataclass(frozen=True, kw_only=True)
class BuderusSensorEntityDescription(SensorEntityDescription):
    resource_path: str
    value_key: str = "value"
    value_kind: str = "value"
    value_scale: float = 1.0
    requires_value: bool = False


ENERGY_KWH: dict[str, Any] = {
    "device_class": SensorDeviceClass.ENERGY,
    "native_unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR,
    "state_class": SensorStateClass.TOTAL_INCREASING,
    "suggested_display_precision": 2,
    "requires_value": True,
}


SENSOR_DESCRIPTIONS: tuple[BuderusSensorEntityDescription, ...] = (
    BuderusSensorEntityDescription(
        key="actual_supply_temperature",
        translation_key="actual_supply_temperature",
        resource_path="/heatSources/actualSupplyTemperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="return_temperature",
        translation_key="return_temperature",
        resource_path="/heatSources/returnTemperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="outdoor_temperature",
        translation_key="outdoor_temperature",
        resource_path="/system/sensors/temperatures/outdoor_t1",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="central_heating_status",
        translation_key="central_heating_status",
        resource_path="/heatSources/chStatus",
        device_class=SensorDeviceClass.ENUM,
        options=["off", "on"],
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_operation_mode",
        translation_key="heating_circuit_operation_mode",
        resource_path="/heatingCircuits/hc1/operationMode",
        device_class=SensorDeviceClass.ENUM,
        options=["manual", "auto", "off"],
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_overall_status",
        translation_key="heating_circuit_overall_status",
        resource_path="/heatingCircuits/hc1/overallStatus",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "ch_enabled",
            "ch_disabled",
            "cooling_manual_on",
            "summer_idle",
            "heating_auto",
            "heating_manual_off",
            "heating_manual_on",
        ],
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_active_switch_program",
        translation_key="heating_circuit_active_switch_program",
        resource_path="/heatingCircuits/hc1/activeSwitchProgram",
        device_class=SensorDeviceClass.ENUM,
        options=["a", "b"],
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_current_room_setpoint",
        translation_key="heating_circuit_current_room_setpoint",
        resource_path="/heatingCircuits/hc1/currentRoomSetpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_manual_room_setpoint",
        translation_key="heating_circuit_manual_room_setpoint",
        resource_path="/heatingCircuits/hc1/manualRoomSetpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_summer_winter_mode",
        translation_key="heating_circuit_summer_winter_mode",
        resource_path="/heatingCircuits/hc1/currentSuWiMode",
        device_class=SensorDeviceClass.ENUM,
        options=["forced", "off", "cooling"],
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_heat_cool_mode",
        translation_key="heating_circuit_heat_cool_mode",
        resource_path="/heatingCircuits/hc1/heatCoolMode",
        device_class=SensorDeviceClass.ENUM,
        options=["heat", "cool", "heat_cool"],
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_room_temperature",
        translation_key="heating_circuit_room_temperature",
        resource_path="/heatingCircuits/hc1/roomtemperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_room_humidity",
        name="Heating circuit room humidity",
        resource_path="/heatingCircuits/hc1/actualHumidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    # The heat-source pressure: how a heat pump fails quietly — the loop loses water, the pressure falls, and
    # the plant warns instead of heating.
    BuderusSensorEntityDescription(
        key="heat_source_system_pressure",
        name="Heat source system pressure",
        resource_path="/heatSources/systemPressure",
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.BAR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_max_flow_temperature",
        translation_key="heating_circuit_max_flow_temperature",
        resource_path="/heatingCircuits/hc1/maxFlowTemp",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_summer_winter_switch_mode",
        translation_key="heating_circuit_summer_winter_switch_mode",
        resource_path="/heatingCircuits/hc1/suWiSwitchMode",
        device_class=SensorDeviceClass.ENUM,
        options=["off", "automatic", "forced", "cooling"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_summer_winter_threshold",
        translation_key="heating_circuit_summer_winter_threshold",
        resource_path="/heatingCircuits/hc1/suWiThreshold",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    # Condenser-side flow temperature: the only readable value that describes the DHW heat exchange itself.
    # The water sensors sit behind the 3-way valve on the heating-circuit side, so during a charge they say
    # nothing about it.
    BuderusSensorEntityDescription(
        key="heat_source_condenser_temperature",
        name="Heat source condenser temperature",
        resource_path="/heatSources/hs1/supplyFlowCondenserTemp",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    BuderusSensorEntityDescription(
        key="dhw_actual_temperature",
        translation_key="dhw_actual_temperature",
        resource_path="/dhwCircuits/dhw1/actualTemp",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="dhw_current_setpoint",
        translation_key="dhw_current_setpoint",
        resource_path="/dhwCircuits/dhw1/currentSetpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="dhw_operation_mode",
        translation_key="dhw_operation_mode",
        resource_path="/dhwCircuits/dhw1/operationMode",
        device_class=SensorDeviceClass.ENUM,
        options=["off", "low", "high", "ownprogram", "eco"],
    ),
    BuderusSensorEntityDescription(
        key="dhw_overall_status",
        translation_key="dhw_overall_status",
        resource_path="/dhwCircuits/dhw1/overallStatus",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "dhw_enabled",
            "dhw_disabled",
            "auto",
            "manual_on_eco",
            "manual_on_high",
            "td",
            "extra",
            "manual_off",
            "manual_on_low",
        ],
    ),
    BuderusSensorEntityDescription(
        key="dhw_charge",
        translation_key="dhw_charge",
        resource_path="/dhwCircuits/dhw1/charge",
        device_class=SensorDeviceClass.ENUM,
        options=["start", "stop"],
    ),
    BuderusSensorEntityDescription(
        key="dhw_charge_duration",
        translation_key="dhw_charge_duration",
        resource_path="/dhwCircuits/dhw1/chargeDuration",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="dhw_single_charge_setpoint",
        translation_key="dhw_single_charge_setpoint",
        resource_path="/dhwCircuits/dhw1/singleChargeSetpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="dhw_reduce_temperature_on_alarm",
        translation_key="dhw_reduce_temperature_on_alarm",
        resource_path="/dhwCircuits/dhw1/reduceTempOnAlarm",
        device_class=SensorDeviceClass.ENUM,
        options=["off", "on"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="dhw_thermal_disinfection_mode",
        translation_key="dhw_thermal_disinfection_mode",
        resource_path="/dhwCircuits/dhw1/tdMode",
        device_class=SensorDeviceClass.ENUM,
        options=["on", "off"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="actual_heat_demand",
        translation_key="actual_heat_demand",
        resource_path="/heatSources/actualHeatDemand",
        value_kind="values_non_empty_join",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "none",
            "ch",
            "dhw",
            "frost",
            "ch_dhw",
            "ch_frost",
            "dhw_frost",
            "ch_dhw_frost",
        ],
    ),
    BuderusSensorEntityDescription(
        key="actual_modulation",
        translation_key="actual_modulation",
        resource_path="/heatSources/actualModulation",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="compressor_status",
        translation_key="compressor_status",
        resource_path="/heatSources/compressor/status",
        device_class=SensorDeviceClass.ENUM,
        options=["off", "heating", "cooling", "dhw", "pool", "pool_heat", "defrost", "alarm"],
    ),
    BuderusSensorEntityDescription(
        key="electric_heater_status",
        translation_key="electric_heater_status",
        resource_path="/heatSources/Source/eHeater/status",
        device_class=SensorDeviceClass.ENUM,
        options=["off", "heating", "dhw", "pool", "pool_heat", "alarm"],
    ),
    BuderusSensorEntityDescription(
        key="number_of_starts",
        translation_key="number_of_starts",
        resource_path="/heatSources/numberOfStarts",
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BuderusSensorEntityDescription(
        key="number_of_starts_heating",
        translation_key="number_of_starts_heating",
        resource_path="/heatSources/hs1/numberOfStarts",
        value_key="ch",
        value_kind="values_dict_key",
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BuderusSensorEntityDescription(
        key="number_of_starts_dhw",
        translation_key="number_of_starts_dhw",
        resource_path="/heatSources/hs1/numberOfStarts",
        value_key="dhw",
        value_kind="values_dict_key",
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    BuderusSensorEntityDescription(
        key="number_of_starts_cooling",
        translation_key="number_of_starts_cooling",
        resource_path="/heatSources/hs1/numberOfStarts",
        value_key="cooling",
        value_kind="values_dict_key",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="total_system_working_time",
        translation_key="total_system_working_time",
        resource_path="/heatSources/workingTime/totalSystem",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_scale=1 / 3600,
        suggested_display_precision=1,
    ),
    BuderusSensorEntityDescription(
        key="notification_count",
        translation_key="notification_count",
        resource_path="/notifications",
        value_kind="values_length",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    BuderusSensorEntityDescription(
        key="heat_pump_type",
        translation_key="heat_pump_type",
        resource_path="/heatSources/hs1/heatPumpType",
        device_class=SensorDeviceClass.ENUM,
        options=["air_water", "liquid_water", "exhaust_air_water"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="heat_source_type",
        translation_key="heat_source_type",
        resource_path="/heatSources/hs1/type",
        device_class=SensorDeviceClass.ENUM,
        options=["no_appliance", "oil_boiler", "gas_boiler", "heatpump", "unknown_boiler", "e_boiler"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_heating_type",
        translation_key="heating_circuit_heating_type",
        resource_path="/heatingCircuits/hc1/heatingType",
        device_class=SensorDeviceClass.ENUM,
        options=["radiator", "convector", "floor"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_control_type",
        translation_key="heating_circuit_control_type",
        resource_path="/heatingCircuits/hc1/controlType",
        device_class=SensorDeviceClass.ENUM,
        # The resource reports four values. Two of them (`isrc`, `vbh`) are not in the tuple this
        # integration shipped, so the sensor read unknown and warned once per poll for every plant that
        # uses them (`isrc` is the panel's "Einzelraumgeführt").
        options=["wdcoptimized", "wdcsimplified", "isrc", "vbh"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="heating_circuit_switch_program_mode",
        translation_key="heating_circuit_switch_program_mode",
        resource_path="/heatingCircuits/hc1/switchProgramMode",
        device_class=SensorDeviceClass.ENUM,
        options=["level"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="gateway_data_processing_status",
        translation_key="gateway_data_processing_status",
        resource_path="/gateway/dataProcessing/status",
        device_class=SensorDeviceClass.ENUM,
        options=["in_progress", "completed"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="gateway_timezone",
        translation_key="gateway_timezone",
        resource_path="/gateway/tzInfo/timeZone",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="system_brand",
        translation_key="system_brand",
        resource_path="/system/brand",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="system_bus",
        translation_key="system_bus",
        resource_path="/system/bus",
        device_class=SensorDeviceClass.ENUM,
        options=["no_bus", "detecting", "ems2_0"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="system_country",
        translation_key="system_country",
        resource_path="/system/country",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="global_season_optimizer_mode",
        translation_key="global_season_optimizer_mode",
        resource_path="/system/globalSeasonOptimizer/currentMode",
        device_class=SensorDeviceClass.ENUM,
        options=["off", "heating", "cooling"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="isrc_support_status",
        translation_key="isrc_support_status",
        resource_path="/system/iSRC/supportStatus",
        device_class=SensorDeviceClass.ENUM,
        options=[
            "not_supported_incompatible_controller",
            "not_supported_pairing_enabled",
            "supported",
            "in_evaluation",
        ],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    BuderusSensorEntityDescription(
        key="emon_total_electricity",
        translation_key="emon_total_electricity",
        resource_path=EMON_TOTAL_CONSUMPTION_PATH,
        value_kind="emon_total_electricity",
        icon="mdi:transmission-tower",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_total_compressor",
        translation_key="emon_total_compressor",
        resource_path=EMON_TOTAL_CONSUMPTION_PATH,
        value_key="compressor",
        value_kind="emon_value",
        icon="mdi:heat-pump-outline",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_total_electric_heater",
        translation_key="emon_total_electric_heater",
        resource_path=EMON_TOTAL_CONSUMPTION_PATH,
        value_key="eheater",
        value_kind="emon_value",
        icon="mdi:radiator",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_heating_compressor",
        translation_key="emon_heating_compressor",
        resource_path=EMON_CH_CONSUMPTION_PATH,
        value_key="compressor",
        value_kind="emon_value",
        icon="mdi:radiator",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_heating_electric_heater",
        translation_key="emon_heating_electric_heater",
        resource_path=EMON_CH_CONSUMPTION_PATH,
        value_key="eheater",
        value_kind="emon_value",
        icon="mdi:radiator",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_dhw_compressor",
        translation_key="emon_dhw_compressor",
        resource_path=EMON_DHW_CONSUMPTION_PATH,
        value_key="compressor",
        value_kind="emon_value",
        icon="mdi:water-boiler",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_dhw_electric_heater",
        translation_key="emon_dhw_electric_heater",
        resource_path=EMON_DHW_CONSUMPTION_PATH,
        value_key="eheater",
        value_kind="emon_value",
        icon="mdi:water-boiler",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_cooling_compressor",
        translation_key="emon_cooling_compressor",
        resource_path=EMON_COOLING_CONSUMPTION_PATH,
        value_key="compressor",
        value_kind="emon_value",
        icon="mdi:snowflake",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_total_heat_produced",
        translation_key="emon_total_heat_produced",
        resource_path=EMON_TOTAL_CONSUMPTION_PATH,
        value_key="outputProduced",
        value_kind="emon_value",
        icon="mdi:heat-wave",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_heating_heat_produced",
        translation_key="emon_heating_heat_produced",
        resource_path=EMON_CH_CONSUMPTION_PATH,
        value_key="outputProduced",
        value_kind="emon_value",
        icon="mdi:heat-wave",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_dhw_heat_produced",
        translation_key="emon_dhw_heat_produced",
        resource_path=EMON_DHW_CONSUMPTION_PATH,
        value_key="outputProduced",
        value_kind="emon_value",
        icon="mdi:heat-wave",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_cooling_heat_produced",
        translation_key="emon_cooling_heat_produced",
        resource_path=EMON_COOLING_CONSUMPTION_PATH,
        value_key="outputProduced",
        value_kind="emon_value",
        icon="mdi:snowflake",
        **ENERGY_KWH,
    ),
    BuderusSensorEntityDescription(
        key="emon_total_environmental_energy",
        translation_key="emon_total_environmental_energy",
        resource_path=EMON_TOTAL_CONSUMPTION_PATH,
        value_kind="emon_environmental_energy",
        icon="mdi:leaf",
        **ENERGY_KWH,
    ),

)


# ---- the rest of what the gateway serves ------------------------------------------------------------
# Same source as `coordinator.RESOURCE_PATHS`: 97 leaves answer 200 on this gateway, 48 of them already had an
# entity, and these are the remaining scalars. Written as a table, one line per scalar, because nine lines of
# keyword arguments per description would bury the list.
#
# `state_class` is **derived, not declared**: `MEASUREMENT` only where the value is a number with a unit and
# not an enum. A `state_class` on a string resource makes Home Assistant cast the state to float and refuse
# the entity outright — measured, `gateway/versionFirmware` ("15.00.01") failed to add with
# `ValueError: could not convert string to float`, and because `async_add_entities` takes a generator, that
# one refusal silently dropped every entity after it in the table.
#
# `options` for the ENUM sensors are declared per description, in the **slug form `enum_slug` produces**
# (`notConnected` -> `not_connected`), because the state is normalised before it is compared: a value declared
# the plant's way but not the slug way reads as undeclared. Only values seen on the gateway are declared — a
# guessed list logs every other value as undeclared, which is how `alarm` stayed invisible until it had a
# sensor.
#
# Deliberately **not** here, because no entity can honestly show them: `gateway/thirdPartyLicenseInformation`
# and `zones/configuration` (kilobyte blobs), `wifi/ssid` and `zones/list` (lists), the base64 `name` fields,
# `hc1/switchPrograms/A` (answers null here) and `variableTariff/supportStatus` (a constant).
_EXTRA_SENSORS: tuple[tuple[str, str, Any, Any, str, tuple[str, ...], str], ...] = (
    # (key, resource path, unit, device_class, icon, options, kind)
    ("compressor_power_electrical", "/heatSources/compressor/powerElecActual",
     "W", SensorDeviceClass.POWER, "mdi:flash", (), "meas"),
    ("eheater_power_electrical", "/heatSources/eHeater/powerElecActual",
     "W", SensorDeviceClass.POWER, "mdi:radiator", (), "meas"),
    ("compressor_mode", "/heatSources/hs1/refrigerant/status",
     None, SensorDeviceClass.ENUM, "mdi:heat-pump", ("off", "heating", "cooling", "dhw", "pool", "pool_heat", "defrost", "alarm"), "enum"),
    ("compressor_speed", "/heatSources/hs1/refrigerant/compressorActualSpeed",
     "%", None, "mdi:speedometer", (), "meas"),
    ("dhw_charge_remaining", "/dhwCircuits/dhw1/chargeRemainingTime",
     "min", SensorDeviceClass.DURATION, "mdi:timer-sand", (), "meas"),
    ("hc1_boost_remaining", "/heatingCircuits/hc1/boostRemainingTime",
     "min", SensorDeviceClass.DURATION, "mdi:timer-sand", (), "meas"),
    ("dhw_temperature_level", "/dhwCircuits/dhw1/currentTemperatureLevel",
     None, SensorDeviceClass.ENUM, "mdi:water-boiler", ("off", "low", "high", "eco"), "enum"),
    ("dhw_level_eco", "/dhwCircuits/dhw1/temperatureLevels/eco",
     "\u00b0C", SensorDeviceClass.TEMPERATURE, "mdi:water-boiler", (), "meas"),
    ("dhw_level_low", "/dhwCircuits/dhw1/temperatureLevels/low",
     "\u00b0C", SensorDeviceClass.TEMPERATURE, "mdi:water-boiler", (), "meas"),
    ("dhw_level_high", "/dhwCircuits/dhw1/temperatureLevels/high",
     "\u00b0C", SensorDeviceClass.TEMPERATURE, "mdi:water-boiler", (), "meas"),
    ("hc1_level_comfort2", "/heatingCircuits/hc1/temperatureLevels/comfort2",
     "\u00b0C", SensorDeviceClass.TEMPERATURE, "mdi:home-thermometer", (), "meas"),
    ("hc1_level_eco", "/heatingCircuits/hc1/temperatureLevels/eco",
     "\u00b0C", SensorDeviceClass.TEMPERATURE, "mdi:home-thermometer", (), "meas"),
    ("hc1_suwi_cooling_threshold", "/heatingCircuits/hc1/suWiCoolingThreshold",
     "\u00b0C", SensorDeviceClass.TEMPERATURE, "mdi:sun-snowflake", (), "meas"),
    ("additional_heater_flow", "/heatSources/additionalHeater/flowTemp",
     "\u00b0C", SensorDeviceClass.TEMPERATURE, "mdi:thermometer", (), "meas"),
    ("flame_status", "/heatSources/flameStatus",
     None, SensorDeviceClass.ENUM, "mdi:fire", ("off", "on"), "enum"),
    ("pv_contact_state", "/heatSources/pvContactState",
     None, SensorDeviceClass.ENUM, "mdi:solar-power", ("off", "on"), "enum"),
    ("energy_manager_state", "/heatSources/emStatus",
     None, SensorDeviceClass.ENUM, "mdi:home-battery", ("not_connected", "inactive", "active_ch", "active_dhw"), "enum"),
    ("away_mode", "/system/awayMode/enabled",
     None, SensorDeviceClass.ENUM, "mdi:bag-suitcase", ("on", "off"), "enum"),
    ("gateway_firmware", "/gateway/versionFirmware",
     None, None, "mdi:chip", (), "text"),
    ("gateway_hardware", "/gateway/versionHardware",
     None, None, "mdi:chip", (), "text"),
    ("gateway_brand", "/gateway/brand",
     None, None, "mdi:chip", (), "text"),
    ("gateway_sw_prefix", "/gateway/swPrefix",
     None, None, "mdi:chip", (), "text"),
    ("gateway_ip", "/gateway/wifi/ip/ipv4",
     None, None, "mdi:ip-network", (), "text"),
)

# The per-mode runtime counters arrive as `emonValue` dictionaries in **seconds**; hours are what a reader
# wants, so they reuse `value_kind="emon_value"` with a `value_scale`.
_EXTRA_COUNTERS: tuple[tuple[str, str], ...] = (
    # (key, key inside the emonValue dictionary)
    ("working_time_heating", "ch"),
    ("working_time_dhw", "dhw"),
    ("working_time_cooling", "cooling"),
    ("working_time_total", "total"),
)

SENSOR_DESCRIPTIONS += tuple(
    BuderusSensorEntityDescription(
        key=key,
        translation_key=key,
        resource_path=path,
        native_unit_of_measurement=unit,
        device_class=device_class,
        state_class=(
            SensorStateClass.MEASUREMENT
            if kind == "meas" and unit and device_class != SensorDeviceClass.ENUM
            else None
        ),
        icon=icon,
        options=options or None,
        entity_category=EntityCategory.DIAGNOSTIC,
    )
    for key, path, unit, device_class, icon, options, kind in _EXTRA_SENSORS
) + tuple(
    BuderusSensorEntityDescription(
        key=key,
        translation_key=key,
        resource_path="/heatSources/hs1/workingTime",
        value_key=value_key,
        value_kind="emon_value",
        value_scale=1 / 3600,
        native_unit_of_measurement=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:clock-outline",
        entity_category=EntityCategory.DIAGNOSTIC,
    )
    for key, value_key in _EXTRA_COUNTERS
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: BuderusDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    register_entities(
        entry, coordinator, SENSOR_DESCRIPTIONS, BuderusSensor, async_add_entities,
        lambda description: (
            not description.resource_path.startswith("/heatingCircuits/")
            or description.resource_path.startswith("/heatingCircuits/hc1/")
            or description.resource_path in coordinator.data["resources"]
        ) and (
            not description.resource_path.endswith("/actualHumidity")
            or description.resource_path.startswith("/heatingCircuits/hc1/")
            or humidity_value(coordinator.data["resources"].get(description.resource_path)) is not None
        ),
    )


class BuderusSensor(CoordinatorEntity[BuderusDataUpdateCoordinator], SensorEntity):
    entity_description: BuderusSensorEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BuderusDataUpdateCoordinator,
        description: BuderusSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.gateway_id}_{description.key}"
        self._attr_translation_placeholders = circuit_placeholders(description.resource_path)

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        if self.entity_description.requires_value:
            return self.native_value is not None
        if self.entity_description.resource_path.startswith("/heatingCircuits/"):
            return self.entity_description.resource_path in self.coordinator.data["resources"]
        return True

    @property
    def native_value(self) -> Any:
        resource = self.coordinator.data["resources"].get(self.entity_description.resource_path)
        if not resource:
            return None

        if self.entity_description.key == "heating_circuit_room_humidity":
            return humidity_value(resource)

        if self.entity_description.value_kind == "values_length":
            return len(resource.get("values") or [])

        if self.entity_description.value_kind == "values_non_empty_join":
            values = [str(value) for value in resource.get("values") or [] if value not in ("", None)]
            return self._enum_state(", ".join(values)) if values else "none"

        if self.entity_description.value_kind == "values_dict_key":
            for item in resource.get("values") or []:
                if isinstance(item, dict) and self.entity_description.value_key in item:
                    return item[self.entity_description.value_key]
            return None

        if self.entity_description.value_kind == "emon_value":
            # The scale exists because the unit a resource reports in and the unit an entity shows need not be
            # the same: the per-mode counters arrive in seconds and are shown in hours. The default 1.0 keeps
            # every emon sensor that does not set it byte-for-byte identical.
            value = emon_value(resource, self.entity_description.value_key)
            if value is None:
                return None
            return value * self.entity_description.value_scale

        if self.entity_description.value_kind == "emon_total_electricity":
            return total_electricity(resource)

        if self.entity_description.value_kind == "emon_environmental_energy":
            return environmental_energy(resource)

        value = resource.get(self.entity_description.value_key)
        if value in (32767.0, -32768.0):
            return None
        if isinstance(value, (int, float)) and self.entity_description.value_scale != 1.0:
            return value * self.entity_description.value_scale
        if self.entity_description.device_class == SensorDeviceClass.ENUM and isinstance(value, str):
            return self._enum_state(value)
        return value

    def _enum_state(self, value: str) -> str | None:
        """Return the enum state, or None if the API reports an undeclared value.

        The API occasionally returns values that are not part of the declared
        options, which Home Assistant rejects with a ValueError on every update.
        Reporting the sensor as unknown keeps the entity usable and logs the
        undeclared value once so it can be added to the description.
        """
        options = self.entity_description.options
        state = enum_state(value, options)
        if state is None:
            undeclared_state = enum_slug(value)
            marker = (self.entity_description.key, undeclared_state)
            if marker not in _REPORTED_UNKNOWN_ENUM_VALUES:
                _REPORTED_UNKNOWN_ENUM_VALUES.add(marker)
                _LOGGER.warning(
                    "%s returned the undeclared value '%s' for %s; reporting the sensor "
                    "as unknown. Please report this value at "
                    "https://github.com/BassXT/buderus/issues",
                    self.entity_description.resource_path,
                    undeclared_state,
                    self.entity_description.key,
                )
        return state

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        resource = self.coordinator.data["resources"].get(self.entity_description.resource_path)
        if not resource:
            return None
        return {
            "resource_id": resource.get("id"),
            "resource_type": resource.get("type"),
            "writeable": resource.get("writeable"),
        }

    @property
    def device_info(self) -> dict[str, Any]:
        gateway = self.coordinator.data.get("gateway", {})
        partnumber = self.coordinator.data.get("partnumber", {})
        resources = self.coordinator.data.get("resources", {})

        firmware = resources.get("/gateway/versionFirmware", {}).get("value") or gateway.get("firmwareVersion")
        hardware = resources.get("/gateway/versionHardware", {}).get("value") or gateway.get("hardwareVersion")

        return {
            "identifiers": {(DOMAIN, self.coordinator.gateway_id)},
            "manufacturer": "Buderus/Bosch",
            "model": f"{gateway.get('deviceType')} {partnumber.get('partNumber')}".strip(),
            "name": f"Buderus Gateway {self.coordinator.gateway_id}",
            "sw_version": firmware,
            "hw_version": hardware,
            "serial_number": resources.get("/gateway/serialId", {}).get("value"),
        }
