# Changelog

## Unreleased

- Reject CSV feeds without national records for the requested year, filter regional and local rows, and handle UTF-8 byte order marks and unknown charset labels.
- Report transport failures as `PVPCError` without logging custom URLs.
- Request Spanish calendar names so the Good Friday filter is independent of host language.

## 1.1.0

- Added async-safe APIs:
  - `async_get_pvpc_holidays(...)`
  - `async_load_holiday_records(...)`
  - `async_warmup_source(...)`
- Added warmup helpers:
  - `warmup_source(...)`
  - `async_warmup_source(...)`
- Improved source-loading logs with source, year, mode (`full`/`warmup`), and record counts.
- Added final computation summary logs with source and holiday count.
- Added tests for async parity and warmup repeatability.
