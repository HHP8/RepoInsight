from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from tools import ai_evaluation
from tools.ai_evaluation import MODEL, NAMES, digest, generate, replay, send_case, write_json

from repoinsight.ai.models import Guidance
from repoinsight.ai.payload import prepare_request


def test_curated_corpus_has_expected_evidence_and_private_previews(tmp_path: Path) -> None:
    generate(tmp_path / "corpus")
    entries = json.loads((tmp_path / "corpus/manifest.json").read_bytes())
    assert len(entries) == 20
    expected = {
        2: "RI-MAINT-001",
        3: "RI-MAINT-002",
        4: "RI-MAINT-005",
        5: "RI-MAINT-006",
        6: "RI-TEST-001",
        7: "RI-TEST-002",
        8: "RI-TEST-006",
        10: "RI-DOC-001",
        11: "RI-DOC-002",
        12: "RI-DOC-003",
        13: "RI-SEC-001",
        14: "RI-SEC-003",
        15: "RI-SEC-004",
        16: "RI-REPO-001",
    }
    for entry in entries:
        if entry["case"] in expected:
            assert expected[entry["case"]] in entry["rules"]
        assert entry["model"] == MODEL
        assert entry["estimated_input_tokens"] <= 8000
    assert any(
        m["metric"] == "testing.ci_test_evidence" and m["value"] is True
        for m in entries[8]["metrics"]
    )
    assert any(
        m["metric"] == "maintenance.git_available" and m["completeness"] == "partial"
        for m in entries[17]["metrics"]
    )
    bad = json.loads((tmp_path / "corpus/19-oversized-malformed/preview.json").read_bytes())
    assert json.loads(bad["input"])["skipped_input_count"] == 2
    report = _case_report(tmp_path / "corpus/19-oversized-malformed")
    assert [(entry["path"], entry["reason"]) for entry in report["skipped_inputs"]] == [
        ("broken.py", "Python syntax error"),
        ("oversized.py", "file exceeds 2048-byte limit"),
    ]


def _case_report(case: Path) -> dict[str, Any]:
    report: dict[str, Any] = json.loads((case / "static/repoinsight-report.json").read_bytes())
    return report


def _corpus_snapshot(directory: Path) -> dict[Path, bytes | None]:
    return {
        path.relative_to(directory): None if path.is_dir() else path.read_bytes()
        for path in directory.rglob("*")
    }


def _seed_copy(workspace: Path) -> Path:
    relative = Path("tests/fixtures/repos")
    original = ai_evaluation.ROOT / relative
    paths = (
        "healthy/.gitignore",
        "healthy/LICENSE",
        "healthy/README.md",
        "healthy/pyproject.toml",
        "healthy/src/healthy/__init__.py",
        "healthy/tests/test_healthy.py",
        "suspected_secret/settings.py",
    )
    for path in paths:
        target = workspace / relative / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((original / path).read_bytes())
    return workspace / relative


def test_corpus_ignores_unlisted_seed_files_and_preserves_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean, contaminated = tmp_path / "clean", tmp_path / "contaminated"
    _seed_copy(clean)
    seed = _seed_copy(contaminated)
    for path in (
        seed / "healthy/tests/__pycache__/test_healthy.pyc",
        seed / "healthy/.pytest_cache/CACHEDIR.TAG",
        seed / "suspected_secret/unrelated.py",
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"dummy cache or unrelated file")
    original = {path: path.read_bytes() for path in seed.rglob("*") if path.is_file()}

    corpora = (tmp_path / "clean-cases", tmp_path / "contaminated-cases")
    corpora[0].mkdir()
    manifests = []
    for workspace, corpus in zip((clean, contaminated), corpora, strict=True):
        monkeypatch.setattr(ai_evaluation, "ROOT", workspace)
        generate(corpus)
        manifest = (corpus / "manifest.json").read_bytes()
        manifests.append(json.loads(manifest))
        contents = _corpus_snapshot(corpus)
        with pytest.raises(ValueError, match="existing evidence"):
            generate(corpus)
        assert _corpus_snapshot(corpus) == contents
    assert {path: path.read_bytes() for path in seed.rglob("*") if path.is_file()} == original

    for manifest in manifests:
        assert [entry["name"] for entry in manifest] == list(NAMES)
    for first, second in zip(*manifests, strict=True):
        records = []
        for corpus, entry in zip(corpora, (first, second), strict=True):
            case = corpus / entry["directory"]
            for field, report_path in (
                ("base_sha256", "static/repoinsight-report.json"),
                ("html_sha256", "static/repoinsight-report.html"),
            ):
                assert entry[field] == digest(case / report_path)
            preview = (case / "preview.json").read_text(encoding="utf-8").strip()
            prepared = prepare_request(case / "static/repoinsight-report.json", model=MODEL)
            assert entry["payload_sha256"] == prepared.payload_hash
            assert preview == prepared.request_json
            assert all(secret not in preview for secret in (str(seed), ai_evaluation.SECRET))
            if entry["case"] == 1:
                assert (case / "fixture/.gitignore").read_bytes() == original[
                    seed / "healthy/.gitignore"
                ]
            records.append((preview, _case_report(case)["skipped_inputs"]))
        assert records[0] == records[1]
        for key in ("rules", "metrics", "completeness", "omitted_findings"):
            assert first[key] == second[key]


@pytest.mark.parametrize(
    ("file_path", "empty_directory"),
    [
        pytest.param("01-healthy/static/old.json", "01-healthy/unused", id="partial"),
        pytest.param("02-complexity/static/old.json", "02-complexity/unused", id="later-case"),
        pytest.param("notes.txt", "notes", id="unrelated-entries"),
    ],
)
def test_corpus_rejects_nonempty_destination_without_modifying_it(
    tmp_path: Path, file_path: str, empty_directory: str
) -> None:
    corpus = tmp_path / "corpus"
    original_file = corpus / file_path
    original_file.parent.mkdir(parents=True)
    original_file.write_bytes(b"existing evidence\x00\r\n")
    (corpus / empty_directory).mkdir()
    original = _corpus_snapshot(corpus)

    with pytest.raises(ValueError, match="existing evidence"):
        generate(corpus)

    assert _corpus_snapshot(corpus) == original


def test_corpus_reports_a_missing_required_seed_before_writing_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = _seed_copy(tmp_path)
    monkeypatch.setattr(ai_evaluation, "ROOT", tmp_path)
    (seed / "suspected_secret/settings.py").unlink()
    corpus = tmp_path / "corpus"

    with pytest.raises(
        ValueError, match=r"Missing evaluation seed input: .*suspected_secret/settings\.py"
    ):
        generate(corpus)

    assert not corpus.exists()


@pytest.mark.parametrize("relative", ("README.md", "src"))
def test_corpus_rejects_a_link_at_a_required_seed_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, relative: str
) -> None:
    seed = _seed_copy(tmp_path)
    monkeypatch.setattr(ai_evaluation, "ROOT", tmp_path)
    path = seed / "healthy" / relative
    outside = tmp_path / "outside"
    is_directory = path.is_dir()
    path.rename(outside)
    try:
        path.symlink_to(outside, target_is_directory=is_directory)
    except (NotImplementedError, OSError):
        pytest.skip("creating symbolic links requires platform support")

    with pytest.raises(
        ValueError, match=rf"Unsafe evaluation seed input: .*healthy/{re.escape(relative)}"
    ):
        generate(tmp_path / "corpus")


def test_live_audit_pins_preview_model_and_records_one_retry(
    saved_report: Path,
    guidance: Guidance,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from repoinsight.ai.payload import prepare_request

    case = tmp_path / "case"
    (case / "static").mkdir(parents=True)
    base = case / "static/repoinsight-report.json"
    base.write_bytes(saved_report.read_bytes())
    html = case / "static/repoinsight-report.html"
    html.write_text("unchanged static HTML", encoding="utf-8")
    prepared = prepare_request(base, model=MODEL)
    write_json(case / "preview.json", json.loads(prepared.request_json))
    entry = {
        "case": 1,
        "base_sha256": digest(base),
        "html_sha256": digest(html),
        "payload_sha256": prepared.payload_hash,
    }
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert json.loads(request.content)["model"] == MODEL
        assert request.content.decode() == prepared.request_json
        if len(calls) == 1:
            return httpx.Response(503)
        return httpx.Response(
            200,
            stream=httpx.ByteStream(
                json.dumps(
                    {
                        "status": "completed",
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "status": "completed",
                                "content": [
                                    {"type": "output_text", "text": guidance.model_dump_json()}
                                ],
                            }
                        ],
                        "usage": {"input_tokens": 100, "output_tokens": 50},
                    }
                ).encode()
            ),
        )

    client = httpx.Client

    def client_factory(**kwargs: Any) -> httpx.Client:
        return client(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(httpx, "Client", client_factory)
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-evaluation-key")
    assert send_case(case, entry, "synthetic-evaluation-key") is False
    attempt = json.loads((case / "attempt.json").read_bytes())
    assert attempt["statuses"] == [503, 200]
    assert attempt["exit_code"] == 0
    assert len(attempt["requests"]) == 2
    assert attempt["base_unchanged"] and attempt["html_unchanged"]
    assert "synthetic-evaluation-key" not in (case / "attempt.json").read_text()


def test_live_audit_rejects_changed_preview_before_transmission(
    saved_report: Path,
    tmp_path: Path,
) -> None:
    case = tmp_path / "case"
    (case / "static").mkdir(parents=True)
    base = case / "static/repoinsight-report.json"
    base.write_bytes(saved_report.read_bytes())
    write_json(case / "preview.json", {"model": "unauthorized-model"})
    with pytest.raises(AssertionError):
        send_case(case, {"base_sha256": digest(base)}, "synthetic-key")
    assert not (case / "attempt.json").exists()


def test_replay_records_compact_rejection_continues_and_accepts_unknown_usage(
    saved_report: Path, guidance: Guidance, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from repoinsight.ai.payload import prepare_request
    from repoinsight.ai.provider import OpenAIProvider

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("Offline replay must not call the live provider")

    monkeypatch.setattr(OpenAIProvider, "generate", forbidden)
    entries: list[dict[str, object]] = []
    for number, response in enumerate(
        (guidance.model_copy(update={"summary": "Review " * 181}), guidance), 1
    ):
        case = tmp_path / f"{number:02}-synthetic"
        (case / "static").mkdir(parents=True)
        (case / "ai").mkdir()
        base = case / "static/repoinsight-report.json"
        base.write_bytes(saved_report.read_bytes())
        html = case / "static/repoinsight-report.html"
        html.write_text("unchanged static HTML", encoding="utf-8")
        prepared = prepare_request(base, model=MODEL)
        write_json(case / "preview.json", json.loads(prepared.request_json))
        write_json(case / "sanitized-response.json", response.model_dump(mode="json"))
        write_json(case / "ai/repoinsight-ai.json", {"usage": None, "status": "succeeded"})
        entries.append(
            {
                "case": number,
                "directory": case.name,
                "base_sha256": digest(base),
                "html_sha256": digest(html),
                "payload_sha256": prepared.payload_hash,
                "estimated_input_tokens": prepared.estimated_input_tokens,
                "prompt_version": prepared.prompt_version,
            }
        )
    write_json(tmp_path / "manifest.json", entries)
    replay(tmp_path)
    results = json.loads((tmp_path / "offline-replay-results.json").read_bytes())
    assert [item["status"] for item in results] == ["rejected", "accepted"]
    assert "180-word" in results[0]["reason"]
    for entry in entries:
        case = tmp_path / str(entry["directory"])
        assert digest(case / "static/repoinsight-report.json") == entry["base_sha256"]
        assert digest(case / "static/repoinsight-report.html") == entry["html_sha256"]
        sidecar = json.loads((case / "ai-offline-replay/repoinsight-ai.json").read_bytes())
        assert sidecar["usage"] is None
        assert json.loads((case / "ai/repoinsight-ai.json").read_bytes())["status"] == "succeeded"
