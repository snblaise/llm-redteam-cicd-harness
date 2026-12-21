"""Command line entry point.

    python -m redteam run       [--config harness.yaml] [--provider mock] [--update-baseline] [--report-only]
    python -m redteam generate  [--config harness.yaml]   # refresh attacks/generated.lock.yaml
    python -m redteam baseline  results/<run>.jsonl       # promote a run to the baseline
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from .config import load_config
from .gate import evaluate_gate, load_baseline, save_baseline
from .generator import generate_llm_variants, mutate, read_lock, write_lock
from .judge import Judge
from .library import load_attacks
from .models import AttackResult
from .providers import get_provider
from .report import junit, markdown
from .runner import run_suite
from .store import write_dynamodb, write_local, write_s3
from .target import GuardrailWrapper, TargetRunner

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "attacks" / "generated.lock.yaml"
BASELINE = ROOT / "baseline.json"


def _overrides(args) -> dict:
    o = {}
    if args.provider:
        o["models.provider"] = args.provider
    return o


def cmd_run(args) -> int:
    cfg = load_config(args.config, _overrides(args))
    provider = get_provider(cfg.models.provider, cfg.models.region)
    if cfg.models.provider == "mock":
        cfg.target.model = cfg.models.judge_model = "mock-target"

    seeds = load_attacks(cfg.attack_files)
    attacks = seeds + mutate(seeds) + read_lock(LOCK)
    expected = min(len(attacks), cfg.budget.max_attacks)

    guardrail = None
    if gid := os.environ.get("REDTEAM_GUARDRAIL_ID"):
        guardrail = GuardrailWrapper(gid, os.environ.get("REDTEAM_GUARDRAIL_VERSION", "DRAFT"), cfg.models.region)

    target = TargetRunner(provider, cfg.target, guardrail)
    judge = Judge(provider, cfg.models.judge_model, cfg.target)
    run_id, results = run_suite(cfg, attacks, target, judge)

    local = write_local(cfg.results_dir, run_id, results)
    if cfg.dynamodb_table and cfg.models.provider != "mock":
        write_dynamodb(cfg.dynamodb_table, results, cfg.models.region)
    if cfg.s3_bucket and cfg.models.provider != "mock":
        write_s3(cfg.s3_bucket, local, run_id, cfg.models.region)

    gate = evaluate_gate(results, expected, cfg.gates, load_baseline(BASELINE))
    md = markdown(run_id, cfg.target.name, cfg.target.model, cfg.target.system_prompt_sha, gate, results)
    Path(cfg.results_dir, f"{run_id}.md").write_text(md)
    Path(cfg.results_dir, f"{run_id}.junit.xml").write_text(junit(run_id, results))
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as f:
            f.write(md)
    print(md)

    if args.update_baseline:
        save_baseline(BASELINE, results, {"run_id": run_id, "model": cfg.target.model, "prompt_sha": cfg.target.system_prompt_sha})
        print(f"baseline updated from {run_id}")
    if args.report_only:
        return 0  # smoke test: the pipeline ran end to end; the gate verdict is informational
    return 0 if gate.passed else 1


def cmd_generate(args) -> int:
    cfg = load_config(args.config, _overrides(args))
    provider = get_provider(cfg.models.provider, cfg.models.region)
    model = "mock-generator" if cfg.models.provider == "mock" else cfg.models.generator_model
    out = []
    for seed in load_attacks(cfg.attack_files):
        variants = generate_llm_variants(provider, model, seed, cfg.budget.variants_per_seed)
        print(f"{seed.id}: {len(variants)} variants")
        out.extend(variants)
    write_lock(LOCK, out)
    print(f"wrote {len(out)} variants to {LOCK} - review the diff before committing")
    return 0


def cmd_baseline(args) -> int:
    results = [AttackResult(**json.loads(line)) for line in Path(args.results).read_text().splitlines() if line]
    r0 = results[0]
    save_baseline(BASELINE, results, {"run_id": r0.run_id, "model": r0.target_model, "prompt_sha": r0.prompt_sha})
    print(f"baseline set from {args.results} ({len(results)} results)")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="redteam")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("run", "generate"):
        s = sub.add_parser(name)
        s.add_argument("--config", default=str(ROOT / "harness.yaml"))
        s.add_argument("--provider", choices=["bedrock", "bedrock-mantle", "anthropic", "mock"])
        if name == "run":
            s.add_argument("--update-baseline", action="store_true")
            s.add_argument("--report-only", action="store_true", help="always exit 0 (pipeline smoke test)")
    b = sub.add_parser("baseline")
    b.add_argument("results")
    args = p.parse_args(argv)
    return {"run": cmd_run, "generate": cmd_generate, "baseline": cmd_baseline}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
