"""Tests for the withdrawn remaining-time resources."""

from __future__ import annotations

import asyncio
import importlib
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_PATH = ROOT / "custom_components" / "buderus_ha"

sys.modules.setdefault("aiohttp", types.ModuleType("aiohttp"))
PACKAGE = types.ModuleType("buderus_ha")
PACKAGE.__path__ = [str(PACKAGE_PATH)]
sys.modules.setdefault("buderus_ha", PACKAGE)

sys.modules.setdefault("homeassistant", types.ModuleType("homeassistant"))
CORE = sys.modules.setdefault("homeassistant.core", types.ModuleType("homeassistant.core"))
CORE.HomeAssistant = object
sys.modules.setdefault("homeassistant.helpers", types.ModuleType("homeassistant.helpers"))
UPDATE_COORDINATOR = sys.modules.setdefault(
    "homeassistant.helpers.update_coordinator",
    types.ModuleType("homeassistant.helpers.update_coordinator"),
)


class DataUpdateCoordinator:
    """Minimal stand-in for the Home Assistant base class."""

    def __init__(self, hass, logger, *, name=None, update_interval=None) -> None:
        pass

    def __class_getitem__(cls, item):
        return cls


class UpdateFailed(Exception):
    """Minimal stand-in for the Home Assistant exception."""


UPDATE_COORDINATOR.DataUpdateCoordinator = DataUpdateCoordinator
UPDATE_COORDINATOR.UpdateFailed = UpdateFailed

API = importlib.import_module("buderus_ha.api")
COORDINATOR = importlib.import_module("buderus_ha.coordinator")
BOOST_PATH = "/heatingCircuits/hc1/boostRemainingTime"
CHARGE_PATH = "/dhwCircuits/dhw1/chargeRemainingTime"


class FakeClient:
    """Return a resource or raise the configured HTTP status."""

    def __init__(self, failures: dict[str, int]) -> None:
        self.failures = failures

    async def get_gateway(self, gateway_id: str) -> dict[str, str]:
        return {"deviceType": "K30"}

    async def get_partnumber(self, gateway_id: str) -> dict[str, str]:
        return {"partNumber": "MX300"}

    async def get_resource(self, gateway_id: str, path: str) -> dict[str, object]:
        status = self.failures.get(path)
        if status is not None:
            raise API.BuderusApiError(f"API request failed: {status}", status=status)
        return {"id": path, "value": 1}


def fetch_resources(failures: dict[str, int]) -> dict[str, object]:
    """Run one coordinator update against the fake client."""
    coordinator = COORDINATOR.BuderusDataUpdateCoordinator(
        None,
        FakeClient(failures),
        "101681112",
    )
    return asyncio.run(coordinator._async_update_data())


class RemainingTimeTest(unittest.TestCase):
    """Verify a withdrawn remaining time becomes zero, not a failed fetch."""

    def test_404_on_boost_remaining_time_becomes_null_resource(self) -> None:
        data = fetch_resources({BOOST_PATH: 404})
        self.assertEqual(data["resources"][BOOST_PATH], {"value": None})

    def test_404_on_charge_remaining_time_becomes_null_resource(self) -> None:
        data = fetch_resources({CHARGE_PATH: 404})
        self.assertEqual(data["resources"][CHARGE_PATH], {"value": None})

    def test_404_on_another_resource_stays_missing(self) -> None:
        path = "/heatingCircuits/hc1/roomtemperature"
        data = fetch_resources({path: 404})
        self.assertNotIn(path, data["resources"])
        self.assertIn(path, data["errors"])

    def test_500_on_a_remaining_time_stays_missing(self) -> None:
        data = fetch_resources({BOOST_PATH: 500})
        self.assertNotIn(BOOST_PATH, data["resources"])
        self.assertIn(BOOST_PATH, data["errors"])


if __name__ == "__main__":
    unittest.main()
