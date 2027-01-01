"""Unit tests for core holiday loading/filtering behavior."""

from datetime import date
import unittest
from unittest.mock import patch

from pvpc_holidays.core import (
    HolidayRecord,
    PVPCError,
    async_get_pvpc_holidays,
    async_load_holiday_records,
    async_warmup_source,
    _decode_payload,
    download_holiday_csv,
    fetch_python_holidays,
    get_pvpc_holidays,
    load_holiday_records,
    parse_holiday_csv,
    select_pvpc_holidays,
    warmup_source,
)


CSV_SAMPLE = """PROVINCIA,LOCALIDAD,FECHA,TIPO,DESCRIPCION
,,01-01-2024,Nacional,Año Nuevo
,,29-03-2024,Nacional,Viernes Santo
,,01-05-2024,Nacional,Fiesta del trabajo
,,12-10-2024,Nacional,Fiesta nacional de España
"""


class SelectRulesTest(unittest.TestCase):
    """Tests for selection and normalization rules."""

    def test_csv_wrong_year_is_not_a_valid_calendar(self):
        with patch("pvpc_holidays.core.download_holiday_csv", return_value=CSV_SAMPLE):
            with self.assertRaises(PVPCError):
                get_pvpc_holidays(2027)

    def test_bom_and_unrecognized_charset(self):
        for charset in ("utf-8", "invalid-charset"):
            self.assertEqual(_decode_payload(CSV_SAMPLE.encode("utf-8-sig"), charset), CSV_SAMPLE)

    def test_timeout_and_private_url_do_not_escape(self):
        with patch("pvpc_holidays.core.urlopen", side_effect=TimeoutError), self.assertLogs(
            "pvpc_holidays.core", level="DEBUG"
        ) as logs:
            with self.assertRaises(PVPCError):
                download_holiday_csv(2027, csv_url="https://example.invalid/?test=synthetic")
        self.assertNotIn("synthetic", str(logs.output))

    def test_invalid_csv_url_does_not_escape(self):
        with self.assertRaises(PVPCError) as error:
            download_holiday_csv(2027, csv_url="synthetic-invalid")
        self.assertNotIn("synthetic", str(error.exception))

    def test_local_and_regional_rows_are_excluded(self):
        records = parse_holiday_csv(CSV_SAMPLE + ",,09-01-2024,Local,Example\n,,10-01-2024,Autonómico,Example\n")
        self.assertEqual(select_pvpc_holidays(records, year=2024),
                         select_pvpc_holidays(parse_holiday_csv(CSV_SAMPLE), year=2024))

    def test_calendar_language_is_independent_of_host(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        provider = Mock(return_value={date(2027, 3, 26): "Viernes Santo"})
        with patch.dict("sys.modules", {"holidays": SimpleNamespace(country_holidays=provider)}):
            fetch_python_holidays(2027)
        self.assertEqual(provider.call_args.kwargs.get("language"), "es")

    def test_select_rules_and_fixed_dates(self) -> None:
        """Apply selection rules and verify fixed-date behavior."""
        records = parse_holiday_csv(CSV_SAMPLE)
        result = select_pvpc_holidays(records, year=2024)

        self.assertEqual(result[date(2024, 1, 1)], "Año Nuevo")
        self.assertEqual(result[date(2024, 5, 1)], "Fiesta del Trabajo")

        self.assertNotIn(date(2024, 3, 29), result)  # Viernes Santo
        self.assertNotIn(date(2024, 10, 12), result)  # Saturday

        self.assertEqual(result[date(2024, 11, 1)], "Todos los Santos")
        self.assertEqual(result[date(2024, 12, 6)], "Día de la Constitución")
        self.assertEqual(result[date(2025, 1, 1)], "Año Nuevo")
        self.assertEqual(result[date(2025, 1, 6)], "Epifanía del Señor")
        self.assertEqual(len(result), 6)

    def test_parse_maps_name_variants_to_canonical(self) -> None:
        """Map known source name variants to canonical holiday names."""
        csv_sample = """PROVINCIA,LOCALIDAD,FECHA,TIPO,DESCRIPCION
,,06-12-2026,Nacional,Día de la Constitución Española
,,06-01-2026,Nacional,Epifania del Señor
"""
        records = parse_holiday_csv(csv_sample)
        by_day = {record.day: record.description for record in records}
        self.assertEqual(by_day[date(2026, 12, 6)], "Día de la Constitución")
        self.assertEqual(by_day[date(2026, 1, 6)], "Epifanía del Señor")

    def test_invalid_source_raises_error(self) -> None:
        """Reject unknown source names."""
        with self.assertRaises(PVPCError):
            load_holiday_records(2026, source="invalid-source")  # type: ignore[arg-type]

    def test_next_year_fixed_days_exclude_weekend(self) -> None:
        """Do not add next-year fixed days when they fall on a weekend."""
        result = select_pvpc_holidays([], year=2021)
        self.assertNotIn(date(2022, 1, 1), result)  # Saturday
        self.assertEqual(result[date(2022, 1, 6)], "Epifanía del Señor")


class AsyncAndWarmupTest(unittest.IsolatedAsyncioTestCase):
    """Async wrapper and warmup helper tests."""

    async def test_async_get_matches_sync_for_csv_source(self) -> None:
        """Return exactly the same output as sync API for CSV source."""
        with patch("pvpc_holidays.core.download_holiday_csv", return_value=CSV_SAMPLE):
            sync_result = get_pvpc_holidays(2024, source="csv")
            async_result = await async_get_pvpc_holidays(2024, source="csv")
            self.assertEqual(sync_result, async_result)

    async def test_async_get_matches_sync_for_python_holidays_source(self) -> None:
        """Return exactly the same output as sync API for python-holidays source."""
        source_records = [
            HolidayRecord(date(2026, 1, 1), "Año Nuevo", "Nacional", "", ""),
            HolidayRecord(date(2026, 1, 6), "Epifanía del Señor", "Nacional", "", ""),
            HolidayRecord(date(2026, 4, 3), "Viernes Santo", "Nacional", "", ""),
            HolidayRecord(date(2026, 5, 1), "Fiesta del Trabajo", "Nacional", "", ""),
            HolidayRecord(date(2026, 8, 15), "Asunción de la Virgen", "Nacional", "", ""),
            HolidayRecord(date(2026, 10, 12), "Fiesta Nacional de España", "Nacional", "", ""),
            HolidayRecord(date(2026, 11, 1), "Todos los Santos", "Nacional", "", ""),
            HolidayRecord(date(2026, 12, 6), "Día de la Constitución", "Nacional", "", ""),
            HolidayRecord(date(2026, 12, 8), "Inmaculada Concepción", "Nacional", "", ""),
            HolidayRecord(date(2026, 12, 25), "Natividad del Señor", "Nacional", "", ""),
        ]
        with patch("pvpc_holidays.core.fetch_python_holidays", return_value=source_records):
            sync_result = get_pvpc_holidays(2026, source="python-holidays")
            async_result = await async_get_pvpc_holidays(2026, source="python-holidays")
            self.assertEqual(sync_result, async_result)

    async def test_async_load_holiday_records_matches_sync(self) -> None:
        """Load-records async wrapper matches sync loader output."""
        source_records = [HolidayRecord(date(2026, 1, 1), "Año Nuevo", "Nacional", "", "")]
        with patch("pvpc_holidays.core.fetch_python_holidays", return_value=source_records):
            sync_records = load_holiday_records(2026, source="python-holidays")
            async_records = await async_load_holiday_records(2026, source="python-holidays")
            self.assertEqual(sync_records, async_records)

    async def test_warmup_helpers_are_repeatable(self) -> None:
        """Warmup helpers are idempotent-ish across repeated calls."""
        source_records = [
            HolidayRecord(date(2026, 1, 1), "Año Nuevo", "Nacional", "", ""),
            HolidayRecord(date(2026, 1, 6), "Epifanía del Señor", "Nacional", "", ""),
        ]
        with patch("pvpc_holidays.core.fetch_python_holidays", return_value=source_records):
            first = warmup_source(2026, source="python-holidays")
            second = warmup_source(2026, source="python-holidays")
            third = await async_warmup_source(2026, source="python-holidays")
            self.assertEqual(first, 2)
            self.assertEqual(second, first)
            self.assertEqual(third, first)


if __name__ == "__main__":
    unittest.main()
