# Changelog

## 0.4.0 - Unreleased

### Added

- Discover heating circuits advertised by the gateway and create circuit-specific sensors, writable numbers, selects, and boost switches. Existing `hc1` entity IDs remain unchanged.
- Add optional room-humidity sensors for circuits that return a valid percentage value.
- Name additional-circuit entities with their circuit number and add them when the gateway reports new circuits.

### Notes

- This release builds on v0.3.0 and focuses on multi-circuit support. Real multi-circuit hardware validation is still required before publication.

## 0.3.0 - 2026-12-09

- Added gateway sensors and writable controls, recognized additional reported status values, and improved authentication recovery.

## 0.2.0 - 2026-08-27

### Added

- Add cumulative electricity consumption, produced heat, and environmental energy sensors from the PointT energy-monitoring resources.

### Fixed

- Add the reported `cooling`, `heating_auto`, `heating_manual_off`,
  `manual_on_eco`, and `manual_on_high` enum values with English and German
  translations. Fixes #7, #9, and #19.
- Report enum values that are not declared in a sensor description as unknown and
  log them once instead of raising a `ValueError` on every coordinator update.
  Prevents recurrences of #5, #7, #9, and #19.
- Add the missing state translations for heating circuit switch programs A and B.
- Log the underlying SingleKey or gateway validation error during initial setup so
  the generic setup error can be diagnosed without logging the submitted redirect
  URL or authorization code. Helps investigate #6.

## 0.1.3 - 2026-07-15

### Fixed

- Add `off` as a valid heating circuit operation mode and include translations. Fixes #2 via #4.
- Add `cooling_manual_on` as a valid heating circuit overall status via #3.
- Add `summer_idle` as a valid heating circuit overall status. Fixes part of #5.
- Add `auto` as a valid DHW overall status. Fixes part of #5.

## 0.1.2 - 2026-05-25

### Fixed

- Correct DHW Eco and Eco+ labels.
