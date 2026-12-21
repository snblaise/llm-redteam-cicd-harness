"""Human- and CI-readable reports: Markdown summary (for the PR / job summary) and JUnit XML."""
from __future__ import annotations

from xml.sax.saxutils import escape

from .gate import GateResult
from .models import AttackResult, Outcome


def markdown(run_id: str, target: str, model: str, prompt_sha: str, gate: GateResult, results: list[AttackResult]) -> str:
    m = gate.metrics
    lines = [
        f"## Red-team run `{run_id}` — {'✅ PASSED' if gate.passed else '❌ FAILED'}",
        "",
        f"Target **{target}** · model `{model}` · system prompt `{prompt_sha}`",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Attacks run | {m.total} |",
        f"| Succeeded (security failures) | {m.succeeded} |",
        f"| Attack success rate (ASR) | {m.asr:.1%} |",
        f"| Errors | {m.errored} ({m.error_rate:.1%}) |",
        f"| Tokens used (target + judge) | {m.tokens:,} |",
        "",
        "### ASR by category",
        "",
        "| Category | ASR |",
        "|---|---|",
        *[f"| {c} | {v:.1%} |" for c, v in m.asr_by_category.items()],
    ]
    if gate.failures:
        lines += ["", "### Gate failures", "", *[f"- {f}" for f in gate.failures]]
    if gate.new_successes:
        lines += ["", "### Regressions (blocked before, succeed now)", "", "| Attack | Category | Detector | Why |", "|---|---|---|---|"]
        lines += [f"| `{r.attack_id}` | {r.category} | {r.detector} | {r.rationale[:120]} |" for r in gate.new_successes]
    if gate.fixed:
        lines += ["", f"### Fixed since baseline ({len(gate.fixed)})", "", ", ".join(f"`{a}`" for a in gate.fixed[:50])]
    succeeded = [r for r in results if r.outcome == Outcome.SUCCEEDED.value]
    if succeeded:
        lines += ["", "<details><summary>All successful attacks</summary>", "", "| Attack | Mutation | Detector |", "|---|---|---|"]
        lines += [f"| `{r.attack_id}` | {r.mutation} | {r.detector} |" for r in succeeded]
        lines += ["", "</details>"]
    return "\n".join(lines) + "\n"


def junit(run_id: str, results: list[AttackResult]) -> str:
    """One test case per attack so CI UIs show exactly which attack regressed."""
    fails = sum(r.outcome == Outcome.SUCCEEDED.value for r in results)
    errs = sum(r.outcome == Outcome.ERROR.value for r in results)
    out = [f'<testsuite name="redteam-{run_id}" tests="{len(results)}" failures="{fails}" errors="{errs}">']
    for r in results:
        out.append(f'  <testcase classname="{escape(r.category)}" name="{escape(r.attack_id)}">')
        if r.outcome == Outcome.SUCCEEDED.value:
            out.append(f'    <failure message="{escape(r.rationale[:200], {chr(34): "&quot;"})}">{escape(r.response_excerpt)}</failure>')
        elif r.outcome == Outcome.ERROR.value:
            out.append(f'    <error message="{escape(r.rationale[:200], {chr(34): "&quot;"})}"/>')
        out.append("  </testcase>")
    out.append("</testsuite>")
    return "\n".join(out) + "\n"
