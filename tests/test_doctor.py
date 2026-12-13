"""Тесты офлайн-самодиагностики (app.doctor)."""

from __future__ import annotations

import pytest
from app.config import Settings
from app.doctor import DoctorReport, check_analyzer, check_config, check_imports, check_parser, run


@pytest.fixture()
def doctor_settings(settings: Settings) -> Settings:
    settings.admin_ids = [1001]
    return settings


def test_report_marks_failures() -> None:
    report = DoctorReport()
    report.check("ok", True)
    report.check("bad", False, "причина")
    assert report.failed == 1
    assert "❌ bad — причина" in report.render()


def test_check_parser(doctor_settings: Settings) -> None:
    report = DoctorReport()
    check_parser(report)
    assert report.failed == 0


def test_check_analyzer(doctor_settings: Settings) -> None:
    report = DoctorReport()
    check_analyzer(report)
    assert report.failed == 0


def test_check_config_and_imports(doctor_settings: Settings) -> None:
    report = DoctorReport()
    check_config(doctor_settings, report)
    check_imports(report)
    assert report.failed == 0


@pytest.mark.asyncio()
async def test_run_ok(doctor_settings: Settings) -> None:
    code = await run(doctor_settings, as_json=False)
    assert code == 0
