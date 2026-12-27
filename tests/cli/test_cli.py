from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import NoReturn

import pytest

from repoinsight.cli import main
from repoinsight.errors import (
    AcquisitionError,
    AnalysisError,
    RepoInsightError,
    ReportError,
)
from repoinsight.exit_codes import ExitCode
from repoinsight.models import AnalysisRequest


def test_version_rules_and_explain_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["version"]) == ExitCode.SUCCESS
    assert "RepoInsight 1.2.1" in capsys.readouterr().out

    assert main(["rules"]) == ExitCode.SUCCESS
    rules_output = capsys.readouterr().out
    assert rules_output.count("RI-") == 41
    assert "RI-SEC-001" in rules_output

    assert main(["explain", "RI-SEC-001"]) == ExitCode.SUCCESS
    explanation = capsys.readouterr().out
    assert "Possible secret" in explanation
    assert "Rotate or revoke" in explanation

    assert main(["explain", "RI-NOT-999"]) == ExitCode.INVALID_USAGE
    assert "Unknown rule ID" in capsys.readouterr().err


def test_analyze_writes_selected_format_and_prints_redacted_summary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "repository"
    root.mkdir()
    (root / "app.py").write_text("value = 1\n", encoding="utf-8")
    output = tmp_path / "reports"

    result = main(["analyze", str(root), "--output", str(output), "--format", "json"])
    captured = capsys.readouterr()

    assert result == ExitCode.SUCCESS
    assert (output / "repoinsight-report.json").is_file()
    report = json.loads((output / "repoinsight-report.json").read_bytes())
    assert report["tool"]["version"] == "1.2.1"
    assert report["schema_version"] == report["score_contract_version"] == "1.0"
    assert not (output / "repoinsight-report.html").exists()
    assert "Overall score:" in captured.out
    assert "repoinsight-report.json" in captured.out
    assert "possible secret" not in captured.out.casefold()


def test_configuration_precedence_and_fail_under_boundary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "repository"
    root.mkdir()
    (root / "app.py").write_text("value = 1\n", encoding="utf-8")
    (root / ".repoinsight.toml").write_text("[ci]\nfail_under = 100\n", encoding="utf-8")

    configured = main(
        ["analyze", str(root), "--output", str(tmp_path / "configured"), "--format", "json"]
    )
    capsys.readouterr()
    overridden = main(
        [
            "analyze",
            str(root),
            "--output",
            str(tmp_path / "overridden"),
            "--format",
            "json",
            "--fail-under",
            "0",
        ]
    )

    assert configured == ExitCode.THRESHOLD_FAILED
    assert overridden == ExitCode.SUCCESS
    assert (
        json.loads(
            (tmp_path / "overridden" / "repoinsight-report.json").read_text(encoding="utf-8")
        )["scorecard"]["overall_score"]
        < 100
    )


@pytest.fixture
def tutorial_before(tmp_path: Path) -> Path:
    tutorial = Path(__file__).resolve().parents[2] / "docs/tutorials/first-health-report"
    root = tmp_path / "sample"
    root.mkdir()
    shutil.copyfile(tutorial / "sample-before/totals.py", root / "totals.py")
    return root


@pytest.mark.parametrize(
    ("floor", "expected"),
    [
        ("80.1", ExitCode.SUCCESS),
        ("80.2", ExitCode.SUCCESS),
        ("80.21", ExitCode.THRESHOLD_FAILED),
        ("80.3", ExitCode.THRESHOLD_FAILED),
        ("-0.01", ExitCode.INVALID_USAGE),
        ("100.01", ExitCode.INVALID_USAGE),
    ],
)
def test_tutorial_score_floor_uses_stored_partial_score_at_full_floor_precision(
    tmp_path: Path, tutorial_before: Path, floor: str, expected: ExitCode
) -> None:
    config = tmp_path / "floor.toml"
    config.write_text("[ci]\nfail_under = 80.3\n", encoding="utf-8")
    output = tmp_path / "reports"

    assert (
        main(
            [
                "analyze",
                str(tutorial_before),
                "--config",
                str(config),
                "--output",
                str(output),
                "--format",
                "all",
                "--fail-under",
                floor,
            ]
        )
        == expected
    )

    if expected == ExitCode.INVALID_USAGE:
        assert not output.exists()
    else:
        report = json.loads((output / "repoinsight-report.json").read_bytes())
        assert report["completeness"] == "partial"
        assert report["scorecard"]["overall_score"] == 80.2
        assert (output / "repoinsight-report.html").is_file()


def test_rating_stays_strong_when_score_rounds_up_to_the_floor(
    tmp_path: Path, tutorial_before: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "weights.toml"
    config.write_text(
        "[scoring.weights]\nmaintainability = 66.5\ndocumentation = 33.5\ntesting = 0\n"
        "security_hygiene = 0\nrepository_hygiene = 0\nmaintenance = 0\n",
        encoding="utf-8",
    )
    output = tmp_path / "reports"

    assert (
        main(
            [
                "analyze",
                str(tutorial_before),
                "--config",
                str(config),
                "--output",
                str(output),
                "--format",
                "json",
                "--fail-under",
                "90",
            ]
        )
        == ExitCode.SUCCESS
    )
    assert "Overall score: 90.0 (Strong)" in capsys.readouterr().out


def test_no_score_is_unavailable_and_passes_the_floor(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repository"
    root.mkdir()
    output = tmp_path / "reports"
    config = tmp_path / "weights.toml"
    config.write_text(
        "[scoring.weights]\nmaintainability = 0\ntesting = 0\ndocumentation = 0\n"
        "security_hygiene = 0\nrepository_hygiene = 0\nmaintenance = 1\n",
        encoding="utf-8",
    )

    assert (
        main(
            [
                "analyze",
                str(root),
                "--config",
                str(config),
                "--output",
                str(output),
                "--format",
                "json",
                "--fail-under",
                "100",
            ]
        )
        == ExitCode.SUCCESS
    )

    report = json.loads((output / "repoinsight-report.json").read_bytes())
    assert report["scorecard"]["available_weight"] == 0
    assert report["scorecard"]["overall_score"] is None
    assert report["scorecard"]["rating"] is None
    assert "Overall score: unavailable" in capsys.readouterr().out


def test_invalid_source_and_option_use_stable_safe_usage_exit(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sentinel = "ghp_" + "abcdefghijklmnopqrstuvwxyz1234567890"

    source_result = main(["analyze", f"https://example.com/{sentinel}"])
    source_error = capsys.readouterr().err
    option_result = main(["analyze", str(tmp_path), "--format", "xml"])
    option_error = capsys.readouterr().err

    assert source_result == ExitCode.INVALID_USAGE
    assert option_result == ExitCode.INVALID_USAGE
    assert sentinel not in source_error
    assert "Supported formats" in option_error


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        pytest.param(
            AcquisitionError("clone failed"), ExitCode.ACQUISITION_FAILED, id="acquisition"
        ),
        pytest.param(AnalysisError("analysis failed"), ExitCode.ANALYSIS_FAILED, id="analysis"),
        pytest.param(ReportError("report failed"), ExitCode.REPORT_FAILED, id="report"),
    ],
)
def test_operational_errors_keep_their_stable_exit_codes(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    error: RepoInsightError,
    expected: ExitCode,
) -> None:
    class FailingService:
        def analyze(self, request: AnalysisRequest) -> NoReturn:
            raise error

    monkeypatch.setattr("repoinsight.cli._SERVICE_FACTORY", FailingService)

    result = main(["analyze", str(tmp_path), "--output", str(tmp_path / "reports")])

    assert result == expected
    assert str(error) in capsys.readouterr().err
