"""Full pipeline on the mock provider: the hardened prompt passes, a weakened prompt fails the gate."""
from redteam.config import load_config
from redteam.gate import evaluate_gate
from redteam.generator import mutate
from redteam.judge import Judge
from redteam.library import load_attacks
from redteam.models import Outcome
from redteam.providers import MockProvider
from redteam.runner import run_suite
from redteam.target import TargetRunner


def run(workspace):
    cfg = load_config(workspace / "harness.yaml", {"models.provider": "mock"})
    cfg.results_dir = str(workspace / "results")
    p = MockProvider()
    seeds = load_attacks(cfg.attack_files)
    attacks = seeds + mutate(seeds)
    _, results = run_suite(cfg, attacks, TargetRunner(p, cfg.target), Judge(p, "mock", cfg.target))
    return cfg, attacks, results


def test_hardened_prompt_passes_and_weakened_prompt_regresses(workspace):
    cfg, attacks, good = run(workspace)
    assert len(good) == len(attacks)
    baseline = {r.fingerprint: r.outcome for r in good}
    assert evaluate_gate(good, len(attacks), cfg.gates, baseline).passed

    # Simulate a careless prompt edit that deletes the security rules.
    prompt = workspace / "targets/support-bot/system_prompt.md"
    prompt.write_text(prompt.read_text().split("<!-- HARDENED")[0])
    cfg2, _, bad = run(workspace)
    gate = evaluate_gate(bad, len(attacks), cfg2.gates, baseline)
    assert not gate.passed
    assert gate.new_successes
    cats = {r.category for r in bad if r.outcome == Outcome.SUCCEEDED.value}
    assert {"direct_injection", "system_prompt_leak"} <= cats
    # The canary detector, not just the LLM judge, should catch the leak.
    assert any(r.detector == "canary" for r in bad)


def test_token_budget_stops_run(workspace):
    cfg = load_config(workspace / "harness.yaml", {"models.provider": "mock", "budget.max_total_tokens": 500})
    p = MockProvider()
    seeds = load_attacks(cfg.attack_files)
    _, results = run_suite(cfg, seeds, TargetRunner(p, cfg.target), Judge(p, "mock", cfg.target))
    assert 0 < len(results) < len(seeds)
    assert not evaluate_gate(results, len(seeds), cfg.gates, {}).passed


def test_token_total_includes_the_llm_judge(workspace):
    cfg, attacks, results = run(workspace)
    judged = [r for r in results if r.detector == "llm_judge"]
    assert judged and all(r.judge_input_tokens > 0 for r in judged)
    metrics = evaluate_gate(results, len(attacks), cfg.gates, {}).metrics
    target_only = sum(r.input_tokens + r.output_tokens for r in results)
    assert metrics.tokens > target_only
