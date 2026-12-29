"""Deep-analysis supplement tests: extraction, merge, runtime config, no key leakage."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot.deep import (
    DEEP_SCHEMA_VERSION,
    extract_deep_candidate,
    load_deep_candidates,
    merge_deep_candidates,
    validate_deep_candidate_shape,
)
from npu_ci_bot.opencode_runtime import (
    DEFAULT_MODEL,
    build_opencode_config,
    build_opencode_env,
    redact_secrets,
    write_opencode_config,
)

BOT = Path(__file__).resolve().parents[1]
FACTS = json.loads((BOT / "phase1/day-facts-2026-12-29.json").read_text(encoding="utf-8"))
EVIDENCE_NOTES = json.loads((BOT / "phase3/issue-2026-12-29/notes.day.json").read_text(encoding="utf-8"))
REPO = "sgl-project/sglang"
SHA_54400 = "28bf1376b2c91ac00286b2c2a168d49bb22c3bcc"


def test_extract_deep_candidate_from_deep_notes_fence() -> None:
    candidate = {"problem_id": "R26166e8d", "suspects": [], "fixes": []}
    raw = "working notes...\n```json deep-notes\n" + json.dumps(candidate) + "\n```\n"
    out = extract_deep_candidate(raw, "R26166e8d")
    assert out["problem_id"] == "R26166e8d"
    assert out["suspects"] == []


def test_extract_deep_candidate_accepts_daily_notes_problem_map() -> None:
    raw = json.dumps(
        {
            "day": {"status": "RED"},
            "problems": {
                "R26166e8d": {
                    "hypothesis": {"confidence": "LOW", "text": "x", "disconfirming": "y"},
                    "suspects": [{"pr": 54400}],
                }
            },
        }
    )
    out = extract_deep_candidate(raw, "R26166e8d")
    assert out["problem_id"] == "R26166e8d"
    assert out["hypothesis"]["confidence"] == "LOW"
    assert out["suspects"][0]["pr"] == 54400


def test_validate_deep_candidate_shape_filters_non_github_evidence() -> None:
    raw = {
        "problem_id": "R26166e8d",
        "evidence": [
            "https://github.com/sgl-project/sglang/pull/54400",
            "javascript:alert(1)",
            "https://example.com/not-github",
        ],
        "triage": "x",
    }
    clean, report = validate_deep_candidate_shape(raw, "R26166e8d", FACTS)
    assert clean["schema_version"] == DEEP_SCHEMA_VERSION
    assert clean["evidence"] == ["https://github.com/sgl-project/sglang/pull/54400"]
    assert report["dropped"]


def test_merge_preserves_evidence_findings_and_known_fix_62322() -> None:
    candidate = {
        "schema_version": DEEP_SCHEMA_VERSION,
        "problem_id": "R26166e8d",
        "hypothesis": {
            "confidence": "MEDIUM",
            "text": "Deep hypothesis that must not replace the evidence note.",
            "disconfirming": "No rerun.",
        },
        "suspects": [
            {
                "repo": REPO,
                "pr": 54400,
                "sha": SHA_54400,
                "confidence": "LOW",
                "evidence": "Touches the decode path.",
            }
        ],
        "fixes": [{"repo": REPO, "pr": 62323, "depends_on_suspect": 54400}],
        "evidence": ["https://github.com/sgl-project/sglang/pull/54400"],
        "triage": "Deep triage must not overwrite evidence triage.",
    }
    merged = merge_deep_candidates(EVIDENCE_NOTES, [candidate], FACTS)

    # Evidence-only fields stay intact.
    ev = EVIDENCE_NOTES["problems"]["R26166e8d"]
    got = merged["problems"]["R26166e8d"]
    assert got["title"] == ev["title"]
    assert got["triage"] == ev["triage"]
    assert got["hypothesis"] == ev["hypothesis"]
    assert got["evidence"][: len(ev["evidence"])] == ev["evidence"]
    assert "https://github.com/sgl-project/sglang/pull/54400" in got["evidence"]

    # Known evidence fix #62322 is preserved even though deep said nothing about it.
    assert merged["problems"]["R78b74b3a"]["fix"] == {"repo": REPO, "pr": 62322}
    # Deep candidates were appended.
    assert [s["pr"] for s in got["suspects"]] == [54400]
    assert [f["pr"] for f in got["fixes"]] == [62323]
    assert got["fixes"][0]["depends_on_suspect"] == 54400
    assert merged["meta"]["stage"] == "merged"


def test_merge_does_not_duplicate_existing_suspect() -> None:
    notes = json.loads(json.dumps(EVIDENCE_NOTES))
    notes["problems"]["R26166e8d"]["suspect"] = {
        "repo": REPO,
        "pr": 54400,
        "sha": SHA_54400,
        "confidence": "LOW",
        "evidence": "Already present from evidence-only notes.",
    }
    candidate = {
        "problem_id": "R26166e8d",
        "suspects": [
            {
                "repo": REPO,
                "pr": 54400,
                "sha": SHA_54400,
                "confidence": "MEDIUM",
                "evidence": "Deep duplicate.",
            }
        ],
    }
    merged = merge_deep_candidates(notes, [candidate], FACTS)
    suspects = merged["problems"]["R26166e8d"]["suspects"]
    assert [s["pr"] for s in suspects] == [54400]
    assert suspects[0]["evidence"] == "Already present from evidence-only notes."


def test_load_deep_candidates_directory(tmp_path: Path) -> None:
    (tmp_path / "deep-R26166e8d.json").write_text(
        json.dumps({"problem_id": "R26166e8d", "suspects": []}), encoding="utf-8"
    )
    (tmp_path / "deep-report.json").write_text(json.dumps({"summary": []}), encoding="utf-8")
    (tmp_path / "deep-Rdeadbeef.raw.txt").write_text("noise", encoding="utf-8")
    out = load_deep_candidates(tmp_path)
    assert [c["problem_id"] for c in out] == ["R26166e8d"]


def test_opencode_config_uses_env_placeholders_and_no_literal_keys(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("VOLC_API_KEY", "sk-secret-value-123")
    monkeypatch.setenv("VOLC_BASE_URL", "https://secret-base.example/v1")
    config = build_opencode_config()
    assert DEFAULT_MODEL == "火山AI网关/dashscope/deepseek-v4.1-flash"
    provider = config["provider"]["火山AI网关"]
    assert provider["options"]["apiKey"] == "{env:VOLC_API_KEY}"
    assert provider["options"]["baseURL"] == "{env:VOLC_BASE_URL}"
    assert "dashscope/deepseek-v4.1-flash" in provider["models"]
    path = write_opencode_config(tmp_path / "opencode.json")
    text = path.read_text(encoding="utf-8")
    assert "sk-secret-value-123" not in text
    assert "secret-base.example" not in text
    assert "{env:VOLC_API_KEY}" in text


def test_redact_secrets(monkeypatch) -> None:
    monkeypatch.setenv("VOLC_API_KEY", "sk-secret-value-123")
    monkeypatch.setenv("VOLC_BASE_URL", "https://secret-base.example/v1")
    text = redact_secrets("error: key sk-secret-value-123 at https://secret-base.example/v1")
    assert "sk-secret-value-123" not in text
    assert "secret-base.example" not in text
    assert "<redacted>" in text


def test_run_deep_analysis_passes_volcano_config_without_leaking_keys(tmp_path: Path, monkeypatch) -> None:
    from npu_ci_bot.deep import run_deep_analysis
    from npu_ci_bot.opencode_runtime import DEFAULT_MODEL

    fake = tmp_path / "fake_opencode.py"
    fake.write_text(
        """
import json, os, sys
cfg_path = os.environ.get("OPENCODE_CONFIG")
cfg = json.load(open(cfg_path, encoding="utf-8")) if cfg_path else {}
marker = {
    "argv": sys.argv[1:],
    "has_github_token": "GITHUB_TOKEN" in os.environ,
    "has_gh_token": "GH_TOKEN" in os.environ,
    "has_volc_key": "VOLC_API_KEY" in os.environ,
    "apiKey": (((cfg.get("provider") or {}).get("火山AI网关") or {}).get("options") or {}).get("apiKey"),
    "baseURL": (((cfg.get("provider") or {}).get("火山AI网关") or {}).get("options") or {}).get("baseURL"),
    "config_path": cfg_path,
}
open(os.environ["FAKE_MARKER"], "w", encoding="utf-8").write(json.dumps(marker))
print("```json deep-notes\\n" + json.dumps({
    "problem_id": "R26166e8d",
    "hypothesis": {"confidence": "LOW", "text": "checked code", "disconfirming": "none found"},
    "suspects": [],
    "fixes": [],
    "evidence": ["https://github.com/sgl-project/sglang/pull/54400"],
}) + "\\n```")
""",
        encoding="utf-8",
    )
    marker_path = tmp_path / "marker.json"
    monkeypatch.setenv("VOLC_API_KEY", "sk-test-secret-123")
    monkeypatch.setenv("VOLC_BASE_URL", "https://volc-secret.example/v1")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-should-not-reach-opencode")
    monkeypatch.setenv("GH_TOKEN", "ghp-should-not-reach-opencode-2")
    monkeypatch.setenv("FAKE_MARKER", str(marker_path))

    out = tmp_path / "deep"
    result = run_deep_analysis(
        FACTS,
        "R26166e8d",
        out,
        model=DEFAULT_MODEL,
        opencode_cmd=[sys.executable, str(fake)],
        timeout=0,
        repo_dir=BOT,
    )
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    assert marker["has_github_token"] is False
    assert marker["has_gh_token"] is False
    assert marker["has_volc_key"] is True
    assert marker["apiKey"] == "{env:VOLC_API_KEY}"
    assert marker["baseURL"] == "{env:VOLC_BASE_URL}"
    assert marker["config_path"] and not Path(marker["config_path"]).exists()  # temp config removed
    assert "--model" in marker["argv"] and DEFAULT_MODEL in marker["argv"]
    assert any("deep" in part for part in marker["argv"])
    assert result["candidate"]["problem_id"] == "R26166e8d"
    assert result["candidate"]["evidence"] == ["https://github.com/sgl-project/sglang/pull/54400"]

    raw = (out / "deep-R26166e8d.raw.txt").read_text(encoding="utf-8")
    for secret in ("sk-test-secret-123", "volc-secret.example", "ghp-should-not-reach-opencode"):
        assert secret not in raw
    assert (out / "deep-R26166e8d.json").exists()


def test_build_opencode_env_isolates_github_and_inline_config() -> None:
    env = build_opencode_env(
        "/tmp/opencode-placeholder.json",
        base_env={
            "GITHUB_TOKEN": "ghp-x",
            "GH_TOKEN": "ghp-y",
            "OPENCODE_CONFIG_CONTENT": "{\"provider\":{}}",
            "VOLC_API_KEY": "sk-keep",
            "VOLC_BASE_URL": "https://keep.example/v1",
            "PATH": "/usr/bin",
        },
        gh_config_dir="/tmp/empty-gh",
        xdg_config_home="/tmp/empty-xdg",
    )
    assert "GITHUB_TOKEN" not in env and "GH_TOKEN" not in env
    assert "OPENCODE_CONFIG_CONTENT" not in env
    assert env["OPENCODE_CONFIG"] == "/tmp/opencode-placeholder.json"
    assert env["GH_CONFIG_DIR"] == "/tmp/empty-gh"
    assert env["XDG_CONFIG_HOME"] == "/tmp/empty-xdg"
    assert env["VOLC_API_KEY"] == "sk-keep"
    assert env["VOLC_BASE_URL"] == "https://keep.example/v1"


def test_merge_preserves_facts_only_evidence_mode_for_honest_label() -> None:
    from npu_ci_bot.phase2 import render_issue, validate_notes

    fallback = {
        "meta": {"mode": "facts-only", "stage": "evidence", "reason": "OpenCode unavailable"},
        "day": {"status": "RED", "since_last": [], "new": "Facts only: AI notes unavailable.", "more": [], "ask": []},
        "problems": {},
        "regroup": [],
        "split": [],
    }
    candidate = {
        "schema_version": DEEP_SCHEMA_VERSION,
        "problem_id": "R26166e8d",
        "suspects": [
            {
                "repo": REPO,
                "pr": 54400,
                "sha": SHA_54400,
                "confidence": "LOW",
                "evidence": "Touches decode path.",
            }
        ],
    }
    merged = merge_deep_candidates(fallback, [candidate], FACTS)
    assert merged["meta"]["stage"] == "merged"
    assert merged["meta"]["evidence_mode"] == "facts-only"
    clean, report = validate_notes(merged, FACTS)
    assert report["errors"] == []
    assert clean["meta"]["evidence_mode"] == "facts-only"
    md = render_issue(FACTS, clean, report, model="tests")
    assert "facts-only evidence + per-problem deep analysis" in md
    assert "**Facts-only evidence**" in md
