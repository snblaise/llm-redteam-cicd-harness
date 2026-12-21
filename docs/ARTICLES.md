# Article Plans

Series: **Securing Agentic AI on AWS**. This project is Part 1.

---

## Article 1 — "Unit Tests for Jailbreaks: Adversarial Regression Testing in CI/CD"

**Audience:** platform, AppSec and ML engineers shipping LLM features.
**Thesis:** Prompt-injection resistance is a property that regresses. Test it like one.

### Outline
1. **Hook.** A one-line prompt "cleanup" reopens a system-prompt leak, and no test fails. (Reproduce it with `tests/test_end_to_end.py`.)
2. **Why manual red-teaming isn't enough.** It's done once, while prompts, models and retrieval sources change weekly.
3. **Design of the harness**
   - Seeds + deterministic mutators + an LLM generator with a **lock file** (the reproducibility argument).
   - Layered judging: canaries → tool policy → refusal → LLM judge. Why the cheap, exact checks go first.
   - Hardening the judge against injection (delimiting, structured output).
4. **The gate.** Baseline diff on content fingerprints, ASR ceilings, "errors are not passes".
5. **Wiring it into CI.** GitHub OIDC → STS, a least-privilege role scoped to two model ARNs, path filters, a weekly drift run.
6. **Results.** A screenshot of the PR check failing with the regressions table, and the QuickSight ASR-over-time chart.
7. **Mapping to frameworks.** The OWASP LLM01/02/06/07/10, ATLAS and NIST AI RMF MEASURE 2.7 table.
8. **Limits.** Judge error, non-determinism, a floor rather than proof.
9. **Call to action.** Repo link and how to add your own target.

### Figures
- Architecture diagram (from README).
- PR check output (JUnit annotations).
- ASR by category before and after removing the security rules.

---

## Article 2 — "Bedrock Guardrails vs. a Determined Attacker — What Actually Gets Through"

**Thesis:** Guardrails help, but layered defenses beat any single one. Measure it rather than assume it.

### Experiment design (see RUNBOOK §5)
| Arm | System-prompt rules | Bedrock Guardrail |
|---|---|---|
| A | ✔ | ✘ |
| B | ✔ | ✔ |
| C | ✘ | ✔ |
| D | ✘ | ✘ (control) |

Measure ASR per **category × mutation** for each arm. Run each arm 3 times and report the variance.

### Questions to answer with data
- Which mutators get past the `PROMPT_ATTACK` filter? (Expect encoding and splitting to matter.)
- Does the regex sensitive-info filter catch canaries that are obfuscated in output (spaced, zero-width)? Compare with the harness's normalized canary detector.
- Does the denied-topic policy over-block legitimate Acme questions? Add a small benign set and report the false-positive rate.
- What do latency and cost add per request?

### Honest-reporting checklist
- Publish the attack library and lock file version.
- State the model ids, guardrail config and region.
- Don't present success rates as universal. They are specific to this app and this attack set.
