"""Discover heating circuits and expand entities without changing legacy IDs."""

from __future__ import annotations

from dataclasses import replace
import math
import re
from typing import Any

_CIRCUIT_ID = re.compile(r"/heatingCircuits/(hc[1-9][0-9]*)")


def discover_heating_circuits(payload: dict[str, Any]) -> tuple[str, ...]:
    """Accept only circuit IDs advertised by the API, never arbitrary URLs."""
    references = payload.get("references", [])
    if not isinstance(references, list):
        return ()
    circuits = set()
    for reference in references:
        if not isinstance(reference, dict):
            continue
        identifier = reference.get("id")
        if isinstance(identifier, str) and (match := _CIRCUIT_ID.fullmatch(identifier)):
            circuits.add(match[1])
    return tuple(sorted(circuits, key=lambda circuit: int(circuit[2:])))


def expand_descriptions(descriptions: tuple, circuits: tuple[str, ...]):
    """Keep hc1 keys; give other circuits independent keys and translated names."""
    for description in descriptions:
        if not description.resource_path.startswith("/heatingCircuits/hc1/"):
            yield description
            continue
        for circuit in circuits:
            if circuit == "hc1":
                yield description
            else:
                yield replace(
                    description,
                    key=f"{description.key}_{circuit}",
                    translation_key=f"{description.translation_key or description.key}_numbered",
                    resource_path=description.resource_path.replace("/hc1/", f"/{circuit}/", 1),
                )


def circuit_placeholders(resource_path: str) -> dict[str, str]:
    """Return a display number for translated entity names."""
    match = re.match(r"/heatingCircuits/hc([1-9][0-9]*)/", resource_path)
    return {"circuit": match[1]} if match else {}


def humidity_value(resource: dict[str, Any] | None) -> float | None:
    """Accept finite relative humidity in percent, including zero."""
    if not resource or resource.get("unitOfMeasure") not in (None, "%"):
        return None
    value = resource.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or not 0 <= value <= 100:
        return None
    return float(value)


def register_entities(entry, coordinator, descriptions, factory, async_add_entities, supported):
    """Add newly discovered entities on refresh without duplicating existing ones."""
    added: set[str] = set()

    def add_discovered() -> None:
        if not coordinator.data:
            return
        entities = []
        for description in expand_descriptions(descriptions, coordinator.heating_circuits):
            if description.key in added or not supported(description):
                continue
            entities.append(factory(coordinator, description))
            added.add(description.key)
        if entities:
            async_add_entities(entities)

    add_discovered()
    entry.async_on_unload(coordinator.async_add_listener(add_discovered))
