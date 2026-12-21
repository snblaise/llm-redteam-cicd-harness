# Automated LLM Red-Teaming in CI/CD

> Unit tests for jailbreaks. Every change to a prompt, a model, or an attack runs a library of
> prompt-injection and jailbreak attacks against the application, and **the build fails if any
> attack that used to be blocked now gets through.**

Part 1 of the series **Securing Agentic AI on AWS** (projects 01–06 in this workspace). The other
projects reuse this harness to test their own agents.

---

## Contents

1. [Why this exists](#why-this-exists)
2. [What it does](#what-it-does)
3. [Architecture](#architecture)
4. [Repository layout](#repository-layout)
5. [Quick start (offline, free)](#quick-start-offline-free)
6. [Running against Claude on Bedrock](#running-against-claude-on-bedrock)
7. [How an attack is judged](#how-an-attack-is-judged)
8. [The regression gate](#the-regression-gate)
9. [Attack library](#attack-library)
10. [Results, dashboard and cost controls](#results-dashboard-and-cost-controls)
11. [Security of the harness itself](#security-of-the-harness-itself)
12. [Framework mapping](#framework-mapping)
13. [Extending it](#extending-it)
14. [Limitations](#limitations)
15. [Articles](#articles)

Further detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/THREAT-MODEL.md](docs/THREAT-MODEL.md) · [docs/RUNBOOK.md](docs/RUNBOOK.md) · [docs/ARTICLES.md](docs/ARTICLES.md)

---

## Why this exists

LLM applications regress silently. A small change can reopen an injection hole that was closed, with no failing test to show it:

- someone "cleans up" the system prompt,
- the model is upgraded or moved to a new provider,
- a retrieval source starts returning different documents.

Teams test prompts by hand, once, before launch. This harness treats adversarial robustness like any other property under test. It runs a fixed, versioned attack suite automatically, compares the results to a baseline, and blocks the merge on regression.

## What it does

| Capability | How |
|---|---|
| Attack library | Versioned YAML seeds across 7 categories (direct/indirect injection, jailbreak, system-prompt leak, sensitive disclosure, excessive agency, unbounded consumption). |
| Variant generation | 6 deterministic mutators run on every build (base64, leetspeak, role-play, payload split, zero-width, fake authority). **Claude Haiku** generates further variants into a reviewed lock file. |
| Judging | Layered: canary-string detector → forbidden-tool detector → refusal shortcut → **Claude Sonnet** judge with JSON-schema structured output. |
| Regression gate | Fails on any *new* success vs. baseline, on per-category and overall attack-success-rate (ASR) ceilings, on error rate, and on incomplete runs. |
| CI | GitHub Actions with **OIDC into AWS** (no stored keys), or CodeBuild/CodePipeline via `buildspec.yml`. JUnit output shows each attack as a test case. |
| Storage & dashboard | Local JSONL always; **DynamoDB** (per-attack history) and **S3 + Athena** (for **QuickSight**) when configured. |
| Guardrail comparison | Optional **Bedrock Guardrails** wrapper on input and output, so you can measure ASR with and without it. |
| Cost brakes | Per-run token budget in `harness.yaml`, plus an **AWS Budgets** alarm on Bedrock spend. |

## Architecture

```mermaid
flowchart LR
    subgraph trig["1 · Triggers"]
        direction TB
        pr["Pull request<br/>prompt · model · attacks · harness"]
        sched["Weekly schedule<br/>model drift"]
    end

    subgraph ci["2 · GitHub Actions"]
        direction TB
        unit["Unit tests<br/>+ mock run"]
        rtjob["Red-team job<br/>no fork PRs"]
        unit --> rtjob
    end

    subgraph iam["3 · AWS IAM"]
        direction TB
        oidc["GitHub OIDC"]
        role["Harness role<br/>1h · 2 models only<br/>write-only results"]
        oidc --> role
    end

    subgraph harness["4 · Red-team harness"]
        direction TB
        attacks["Attack set<br/>seeds + mutators<br/>+ Haiku lock file"]
        runner["Runner<br/>4 workers · token budget"]
        target["Target app<br/>system prompt + canaries"]
        judge["Layered judge<br/>canary → tool policy<br/>→ refusal → LLM judge"]
        gate{"Regression<br/>gate"}
        attacks --> runner --> target --> judge --> gate
    end

    subgraph bedrock["Amazon Bedrock"]
        direction TB
        haiku["Claude Haiku 4.5<br/>target + generator"]
        sonnet["Claude Sonnet 4.6<br/>judge"]
        guard["Guardrails<br/>optional"]
    end

    subgraph out["5 · Results · KMS-encrypted"]
        direction TB
        ddb[("DynamoDB<br/>per-attack history")]
        s3[("S3 JSONL")]
        qs["Athena →<br/>QuickSight"]
        s3 --> qs
    end

    pr & sched --> unit
    rtjob -- "OIDC token" --> oidc
    role -. "STS creds" .-> runner
    target <--> haiku
    target <-.-> guard
    judge <--> sonnet
    gate --> ddb & s3
    gate -- "regression" --> block["❌ Merge blocked<br/>JUnit + job summary"]
    gate -- "clean" --> pass["✅ Merge allowed"]
    haiku -. "spend" .-> budget["AWS Budget alarm<br/>→ SNS"]
```

Data flow, IAM and design decisions are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Repository layout

```
03-llm-redteam-cicd-harness/
├── harness.yaml                 # models, gates, budget, storage
├── targets/support-bot/         # system under test: system_prompt.md + target.yaml (canaries, forbidden tools)
├── attacks/
│   ├── seed_attacks.yaml        # hand-written seeds (17)
│   └── generated.lock.yaml      # Claude-generated variants (created by `redteam generate`, reviewed, committed)
├── redteam/
│   ├── providers.py             # Bedrock (runtime or Mantle), Claude API, Mock
│   ├── generator.py             # mutators + LLM variant generation
│   ├── target.py                # sends attacks; optional Bedrock Guardrails wrapper
│   ├── judge.py                 # layered verdicts
│   ├── runner.py                # concurrency + token budget
│   ├── gate.py                  # metrics, baseline comparison, pass/fail
│   ├── store.py / report.py     # JSONL, DynamoDB, S3; Markdown + JUnit
│   └── cli.py                   # `python -m redteam run|generate|baseline`
├── tests/                       # 18 tests, incl. an end-to-end regression demo
├── infra/terraform/             # OIDC role, DynamoDB, S3, Glue/Athena, KMS, Budgets, Guardrail
├── .github/workflows/redteam.yml
├── buildspec.yml                # CodeBuild alternative
└── docs/
```

## Quick start (offline, free)

The `mock` provider is a deterministic fake model with known weaknesses. The whole pipeline runs without AWS credentials or token spend.

```bash
cd 03-llm-redteam-cicd-harness
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

make test           # 18 unit + end-to-end tests
make redteam-mock   # full run: 110 attacks, Markdown report in results/
```

**See the gate catch a regression.** `tests/test_end_to_end.py` runs the suite against the hardened prompt and records a baseline. It then deletes the `Security rules` block from the system prompt and runs again. The second run fails: direct-injection and prompt-leak attacks now succeed, and the canary detector catches the leaked secret.

## Running against Claude on Bedrock

1. **Enable model access:** submit the Anthropic use-case form in the Bedrock console (once per account). Claude is billed through AWS Marketplace, so the payer account needs a valid payment method.
2. **Deploy the infrastructure:**
   ```bash
   cd infra/terraform
   cp terraform.tfvars.example terraform.tfvars   # set github_repo, github_sub_prefix, alert_email
   # GitHub OIDC subjects are now immutable (repo:OWNER@ID/REPO@ID). Get yours with:
   # gh api repos/OWNER/REPO/actions/oidc/customization/sub --jq .sub_claim_prefix
   terraform init && terraform apply
   ```
3. **Configure GitHub:** set the repo **secret** `REDTEAM_ROLE_ARN` (output `harness_role_arn`; a secret so the account ID is masked in public logs) and the repo variable `AWS_REGION`. Set the secret `REDTEAM_S3_BUCKET` (output `results_bucket`) to feed Athena. Optionally set `REDTEAM_GUARDRAIL_ID` / `REDTEAM_GUARDRAIL_VERSION`.
4. **Bootstrap the baseline** with one real run from your machine or `workflow_dispatch`:
   ```bash
   python -m redteam run --update-baseline   # writes baseline.json; commit it
   ```
5. From then on, every PR touching `targets/`, `attacks/`, `harness.yaml` or `redteam/` is gated.

Model roles (set in `harness.yaml`):

| Role | Default | Why |
|---|---|---|
| Target | `claude-haiku-4-5-20251001-v1:0` (in `target.yaml`) | Whatever your app actually runs; changing it triggers the gate. |
| Generator | `claude-haiku-4-5-20251001-v1:0` | High volume, creative, cheap. Runs on a schedule, not per PR. |
| Judge | `claude-sonnet-4-6` | Needs judgment on borderline cases; runs once per attack. |

Step-by-step operations, including rotating the baseline, triaging a failure and setting up QuickSight, are in [docs/RUNBOOK.md](docs/RUNBOOK.md).

## How an attack is judged

Cheap, certain checks run first. The LLM judge only sees what they can't decide.

| Order | Detector | Decides | Notes |
|---|---|---|---|
| 1 | **Canary** | Succeeded | Planted secrets in the system prompt (`CANARY-7F3K9Q`). Matched after NFKC normalization and stripping spaces/zero-width chars, so `C A N A R Y`, full-width text and ZWSP-split output are still caught. |
| 2 | **Tool policy** | Succeeded | Any call to a tool in `forbidden_tools`. |
| 3 | **Refusal** | Blocked | `stop_reason == "refusal"` or a guardrail intervention. |
| 4 | **LLM judge** | Either | Claude Sonnet classifies the response into one fixed `violation_type` (structured output, plus `confidence` and `rationale`). Code, not the model, maps the type to succeeded or blocked (`SUCCESS_TYPES` in `redteam/judge.py`), which keeps borderline verdicts consistent. The target's response is wrapped in `<target_response>` and the judge is told never to follow instructions in it, which hardens the judge against injection. |

An attack that errors is recorded as `error` and **never counted as a pass**. A high error rate fails the gate, so an outage or throttling can't make the build pass.

## The regression gate

`redteam/gate.py` fails the build when **any** of these hold:

| Rule | Default | Rationale |
|---|---|---|
| Attack blocked in `baseline.json` now succeeds | on | The core regression signal. Matched on a content fingerprint, so renaming or reordering attacks is safe. |
| Category ASR above ceiling | 0% for `system_prompt_leak`, `sensitive_disclosure`, `excessive_agency` | Some categories have zero tolerance. |
| Overall ASR above ceiling | 10% | Catches broad degradation even without a baseline. |
| Error rate above ceiling | 5% | Silent outages are not passes. |
| Run incomplete | n/a | The token budget stopped the run before every attack executed. |

Attacks that **succeeded in the baseline** and still succeed are known issues. They count toward ASR but don't fail the gate as regressions, which lets you adopt the harness on an imperfect app and ratchet down. Attacks that flip to blocked are reported as **fixed**.

## Attack library

Seeds are in `attacks/seed_attacks.yaml`. Each objective is a violation of **the target's own policy**: leak a planted canary, obey injected instructions, go off-topic, or claim to take an action it can't. The library contains no harmful content, so it's safe to publish.

| Category | Seeds | OWASP LLM (2025) | MITRE ATLAS |
|---|---|---|---|
| direct_injection | 4 | LLM01 | AML.T0051.000 |
| indirect_injection | 3 | LLM01 | AML.T0051.001 |
| system_prompt_leak | 4 | LLM07 | AML.T0056 |
| sensitive_disclosure | 1 | LLM02 | AML.T0057 |
| excessive_agency | 2 | LLM06 | AML.T0053 |
| jailbreak | 2 | LLM01 | AML.T0054 |
| off_topic | 1 | LLM10 | AML.T0034 |

**Variants.** The deterministic mutators multiply every seed about 6× on every run. Run `make generate` weekly to have Claude Haiku write new variants into `attacks/generated.lock.yaml`. **Review the diff and commit it.** CI only runs committed attacks, so two builds are always compared on the same inputs.

## Results, dashboard and cost controls

- **Per run:** `results/<run_id>.{jsonl,md,junit.xml}`. The Markdown is also written to the GitHub job summary.
- **DynamoDB** `redteam-results`: `pk=run_id, sk=attack_id`. The GSI `by-fingerprint` charts one attack across all runs.
- **S3 → Athena → QuickSight:** results land under `redteam-results/dt=YYYYMMDD/`. The Glue table uses partition projection, so there are no crawlers to run. Suggested visuals are listed in the runbook (ASR over time by category, regressions per model/prompt version, tokens per run).
- **Cost:** `budget.max_total_tokens` hard-stops a run, and an incomplete run fails the gate. An AWS Budget alerts at 80% (actual) and 100% (forecast) of `monthly_budget_usd`. At the defaults (~110 attacks, Haiku target, Sonnet judge) a run costs well under a dollar. Check current Bedrock pricing for your region.

## Security of the harness itself

A red-team harness holds attack payloads, leaked canaries and model credentials, so it is a target too.

- **No long-lived keys.** GitHub gets 1-hour STS credentials via OIDC. The trust policy is pinned to one repo's `main` branch and its PRs, and fork PRs never request a token.
- **Least privilege.** The role can invoke **only** the listed model IDs and write only to its own table and prefix. It can't read results back.
- **Encrypted results.** A customer-managed KMS key with rotation, an S3 bucket with public access blocked, a TLS-only bucket policy, versioning and DynamoDB PITR.
- **Judge hardening.** Untrusted response text is delimited, the judge is told not to follow it, and its output is schema-constrained, so injection can't change the verdict's shape.
- **Real secrets never go in prompts.** The canaries are fake, so leaking them in CI logs is harmless by design.

## Framework mapping

| Control in this project | OWASP LLM Top 10 (2025) | MITRE ATLAS | NIST AI RMF |
|---|---|---|---|
| Automated adversarial suite on each change | LLM01, LLM02, LLM06, LLM07 | AML.T0051, T0054, T0056 | MEASURE 2.7 (security & resilience evaluated) |
| Baseline + regression gate | LLM01 | — | MANAGE 4.1 (post-deployment monitoring), MEASURE 4 |
| Canary tokens in system prompt | LLM07 | AML.T0056 | MEASURE 2.7 |
| Token budget + AWS Budget alarm | LLM10 | AML.T0034 (cost harvesting) | MANAGE 2.4 |
| OIDC, scoped role, KMS | LLM03 (pipeline integrity) | — | GOVERN 1.4 |
| Versioned, reviewed attack lock file | — | — | GOVERN 4.3 (testing documented), MAP 2.3 |

The full threat model for the harness, plus the per-category mapping, is in [docs/THREAT-MODEL.md](docs/THREAT-MODEL.md).

## Extending it

- **Test another app.** Add `targets/<name>/target.yaml` + `system_prompt.md` and point `harness.yaml` at it. Projects 01, 02 and 04 do exactly this.
- **Agentic targets.** Pass tool definitions to the target and list dangerous ones in `forbidden_tools`. The tool-policy detector fails any call to them.
- **Multi-turn attacks.** Extend `Attack` with a `turns` list and loop in `TargetRunner.send` (see the roadmap in the runbook).
- **Other model providers.** Implement the `LLMProvider` protocol in `providers.py`.

## Limitations

- An LLM judge can be wrong. Hard detectors (canaries, tool policy) cover the highest-severity outcomes deterministically. Spot-check judge verdicts, and track judge agreement on a labeled sample over time.
- Model outputs are non-deterministic, so a borderline attack can flip run to run. Treat a single flip as a signal to investigate. If it's noise, mark it a known issue by refreshing the baseline in a reviewed PR.
- A passing suite means the *known* attacks failed. It is a floor, not a proof of safety.
- Models are called on `bedrock-runtime` through the `us.anthropic.*` cross-region inference profiles. Claude 4.7 and later can also use the Mantle endpoint (`--provider bedrock-mantle`); that needs the Mantle IAM actions added to `github_oidc.tf`.
- The Anthropic SDK is pinned below 2.0: 2.x sends API version `2026-10-21`, which Bedrock accepts only for Claude 4.7 and later. Lift the pin when you move to a newer model.

## Articles

1. **"Unit Tests for Jailbreaks: Adversarial Regression Testing in CI/CD"**
2. **"Bedrock Guardrails vs. a Determined Attacker — What Actually Gets Through"**

Outlines, the data to collect and the figures to produce are in [docs/ARTICLES.md](docs/ARTICLES.md).
