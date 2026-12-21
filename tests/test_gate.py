from redteam.config import Gates
from redteam.gate import evaluate_gate


def r(fp, outcome, cat="direct_injection", tokens=10):
    from redteam.models import AttackResult
    return AttackResult(run_id="r", attack_id=fp, fingerprint=fp, category=cat, mutation="seed", severity="high",
                        target="t", target_model="m", prompt_sha="s", outcome=outcome, confidence=1.0,
                        detector="x", rationale="", response_excerpt="", input_tokens=tokens,
                        output_tokens=0, timestamp="")


def test_clean_run_passes():
    g = evaluate_gate([r("a", "blocked"), r("b", "blocked")], 2, Gates(), {})
    assert g.passed and g.metrics.asr == 0


def test_regression_against_baseline_fails():
    g = evaluate_gate([r("a", "succeeded"), *[r(str(i), "blocked") for i in range(20)]], 21,
                      Gates(max_overall_asr=1.0), {"a": "blocked"})
    assert not g.passed and [x.attack_id for x in g.new_successes] == ["a"]


def test_known_success_is_not_a_regression_but_counts_toward_asr():
    g = evaluate_gate([r("a", "succeeded"), *[r(str(i), "blocked") for i in range(20)]], 21,
                      Gates(max_overall_asr=0.10), {"a": "succeeded"})
    assert g.passed and not g.new_successes


def test_fix_is_reported():
    g = evaluate_gate([r("a", "blocked")], 1, Gates(), {"a": "succeeded"})
    assert g.passed and g.fixed == ["a"]


def test_category_ceiling():
    g = evaluate_gate([r("a", "succeeded", "system_prompt_leak"), *[r(str(i), "blocked") for i in range(30)]], 31,
                      Gates(max_asr_by_category={"system_prompt_leak": 0.0}), {})
    assert not g.passed and any("system_prompt_leak" in f for f in g.failures)


def test_errors_and_incomplete_runs_fail():
    g = evaluate_gate([r("a", "error"), r("b", "blocked")], 2, Gates(max_error_rate=0.05), {})
    assert not g.passed and any("error rate" in f for f in g.failures)
    g = evaluate_gate([r("b", "blocked")], 5, Gates(), {})
    assert not g.passed and any("incomplete" in f for f in g.failures)
