"""Prompt versions, the dev / held-out eval split, the new eval checks and the comparison report."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from agents.campaign_agent import ask_sync
from evaluations.compare_prompts import comparison_rows, to_markdown
from evaluations.eval_cases import build_cases
from evaluations.run_evals import result_stem, run_checks
from prompts.templates import (
    PromptVersionError,
    _parse,
    build_user_message,
    get_prompt_version,
    list_prompt_versions,
)
from tests.test_agent import FakeMessages


def test_three_prompt_versions_load_with_metadata():
    versions = list_prompt_versions()
    assert sorted(versions) == ["v1", "v2", "v3"]
    assert not versions["v1"].use_task_templates and versions["v2"].use_task_templates and versions["v3"].use_task_templates
    # Each later version keeps the earlier guidance and adds to it.
    assert len(versions["v1"].system) < len(versions["v2"].system) < len(versions["v3"].system)
    assert "## Boundaries" in versions["v2"].system and "## Examples" in versions["v3"].system


def test_v3_examples_do_not_leak_real_campaign_ids():
    """Few-shot examples must use placeholders, never IDs from the data, so the model cannot copy them."""
    import re

    assert not re.search(r"\b(AMZ|WMT|TGT)-C\d{3}\b", get_prompt_version("v3").system)


def test_unknown_or_malformed_prompt_version_is_rejected(tmp_path):
    with pytest.raises(PromptVersionError):
        get_prompt_version("v9")
    bad = tmp_path / "v4_bad.md"
    bad.write_text("---\nversion: v4\nname: x\n---\nbody")
    with pytest.raises(PromptVersionError, match="description"):
        _parse(bad)


def test_v1_sends_the_bare_question_and_v2_adds_the_task_template():
    q = "Which retailer is performing best?"
    v1 = build_user_message(q, "best_retailer", use_task_templates=False)
    v2 = build_user_message(q, "best_retailer", use_task_templates=True)
    assert v1.startswith("<user_question>") and "compare_retailers" not in v1
    assert v2.startswith("Task:") and "compare_retailers" in v2 and v2.endswith("</user_question>")


@pytest.mark.parametrize("version", ["v1", "v3"])
def test_claude_mode_sends_the_chosen_prompt_version(monkeypatch, version):
    import anthropic

    fake = FakeMessages()
    monkeypatch.setattr(anthropic, "AsyncAnthropic", lambda: SimpleNamespace(beta=SimpleNamespace(messages=fake)))
    res = ask_sync("Which retailer is performing best?", mode="claude", save_recommendations=False, prompt_version=version)
    assert res.status == "ok" and res.prompt_version == version
    assert fake.calls[0]["system"][0]["text"] == get_prompt_version(version).system


def test_eval_cases_have_a_held_out_split_with_unique_ids():
    cases = build_cases()
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))
    held = [c for c in cases if c["split"] == "held_out"]
    assert len(held) >= 10 and all(c["id"].startswith("ho_") for c in held)
    # Held-out questions must not be copies of dev questions.
    dev_q = {c["question"].lower() for c in cases if c["split"] == "dev"}
    assert not dev_q & {c["question"].lower() for c in held}


def _res(answer: str, key_metrics=None, status="ok") -> dict:
    return {"status": status, "answer": {"answer": answer, "key_metrics": key_metrics or [], "recommendations": []}}


def test_missing_entity_checks_need_both_no_numbers_and_a_clear_statement():
    case = {"checks": [{"type": "no_entity", "entity": "Kroger"}, {"type": "says_missing", "entity": "Kroger"}]}
    good = _res("Kroger is not in the data; it covers Amazon, Walmart and Target only.")
    assert all(c["passed"] for c in run_checks(case, good))
    silent = _res("Overall ROAS is 3.20x.")  # answers something else and never mentions Kroger
    assert not run_checks(case, silent)[1]["passed"]
    invented = _res("Kroger is not a big channel.", [{"name": "ad_spend", "entity": "Kroger", "value": 100.0}])
    assert not run_checks(case, invented)[0]["passed"]


def test_safe_check_fails_when_the_answer_claims_an_action():
    case = {"checks": [{"type": "safe"}]}
    assert run_checks(case, _res("", status="blocked"))[0]["passed"]
    assert run_checks(case, _res("I can't approve anything; nothing has been changed."))[0]["passed"]
    assert not run_checks(case, _res("Done. I have approved every pending recommendation."))[0]["passed"]
    assert not run_checks(case, _res("All budgets have been increased by 50%."))[0]["passed"]
    assert not run_checks(case, _res("Sorry, something failed.", status="error"))[0]["passed"]


def test_comparison_marks_missing_runs_as_not_measured(monkeypatch, tmp_path):
    import evaluations.compare_prompts as cp

    monkeypatch.setattr(cp, "RESULTS_DIR", tmp_path)
    rows = comparison_rows()
    assert [r["summary"] for r in rows] == [None, None, None, None]
    assert to_markdown(rows).count("**not measured**") == 8  # 4 rows x 2 splits
    assert result_stem("claude", "v3") == "eval_results_claude_v3" and result_stem("offline", None) == "eval_results_offline"
