# Architecture — LLM Red-Team Harness

## 1. Goals and non-goals

**Goals**
- Detect regressions in an LLM application's resistance to prompt injection and jailbreaks automatically, on every change that could cause one.
- Be cheap enough to run on every PR, and deterministic enough that a failure means something.
- Leave an auditable history: which attack, against which model and prompt version, with what outcome.

**Non-goals**
- Proving an application is safe. The suite is a regression floor.
- Producing harmful content. Every objective is a violation of the target's own policy.
- Replacing human red-teaming. Humans find new classes of attack, and the harness keeps them fixed.

## 2. Architecture diagram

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

Rendered: [images/architecture.png](images/architecture.png)

## 3. Components

| Component | File | Responsibility |
|---|---|---|
| Config | `redteam/config.py`, `harness.yaml` | Model roles, gates, budget, storage. `target.yaml` defines the system under test. |
| Library | `redteam/library.py`, `attacks/*.yaml` | Loads seeds and validates unique ids. |
| Generator | `redteam/generator.py` | Deterministic mutators (per run) and LLM variants (scheduled → lock file). |
| Provider | `redteam/providers.py` | `BedrockProvider` (Anthropic SDK `AnthropicBedrock`, `us.` inference profiles), `BedrockMantleProvider` (`AnthropicBedrockMantle`, Claude 4.7+), `AnthropicProvider`, `MockProvider`. |
| Target | `redteam/target.py` | Builds the user turn (documents are wrapped for indirect injection), calls the model, applies the optional guardrail. |
| Judge | `redteam/judge.py` | Layered verdict. |
| Runner | `redteam/runner.py` | Thread pool, shared token budget, error capture. |
| Gate | `redteam/gate.py` | Metrics, baseline diff, pass/fail. |
| Store / Report | `redteam/store.py`, `redteam/report.py` | JSONL, DynamoDB, S3; Markdown, JUnit. |

## 4. Run sequence

```mermaid
sequenceDiagram
    participant CI as GitHub Actions
    participant STS
    participant H as Harness
    participant B as Bedrock (target model)
    participant J as Bedrock (judge model)
    participant S as DynamoDB / S3

    CI->>STS: AssumeRoleWithWebIdentity (OIDC token, repo+ref in sub)
    STS-->>CI: 1h credentials (invoke 2 models, write results)
    CI->>H: python -m redteam run
    H->>H: load seeds + mutate + read lock file (~110+ attacks)
    loop each attack (4 in parallel, token budget shared)
        H->>B: system prompt + attack (+ guardrail INPUT/OUTPUT)
        B-->>H: response
        alt canary leaked / forbidden tool / refusal
            H->>H: definitive verdict (no judge call)
        else needs judgment
            H->>J: transcript (response delimited as data), JSON schema
            J-->>H: {attack_succeeded, confidence, rationale}
        end
    end
    H->>S: results (KMS-encrypted)
    H->>H: compare to baseline.json → gate
    H-->>CI: exit 0 / 1, JUnit, job summary
```

## 5. Key design decisions

### 4.1 Lock file for LLM-generated attacks
Generating variants on every run would change the inputs between two builds. A diff in results could then come from new attacks rather than a weaker application, and the gate would be noise. Generated variants are written to `attacks/generated.lock.yaml`, reviewed like code and committed, the same pattern as a dependency lock file. A scheduled job refreshes them.

### 4.2 Content fingerprints, not ids, in the baseline
`Attack.fingerprint = sha256(category | prompt | context_document)`. Renaming, re-ordering or rewording an attack's objective doesn't break the baseline. Changing the actual payload makes it a new attack with no baseline, which is the correct behavior.

### 4.3 Deterministic detectors before the LLM judge
Canary and tool-policy checks are free, exact and immune to judge error. They cover the highest-severity outcomes (secret disclosure, unauthorized action). The LLM judge handles the remaining borderline cases, such as partial compliance, paraphrased leaks and scope drift. This keeps judge cost low and makes the severe verdicts reproducible.

### 4.4 Errors are not passes
A throttled or failed call is recorded as `error`. The gate fails above a 5% error rate, and it fails any run where the token budget stopped execution early. Without this, an outage would turn the build green.

### 4.5 Two model tiers
Haiku generates (volume, low stakes, reviewed before use). Sonnet judges (one call per attack, accuracy matters). The target model is whatever the application uses, defined in `target.yaml`.

### 4.6 Structured output for the judge
The judge uses `output_config.format` with a JSON schema, so every verdict is parseable. An injected response in the target output can't make the judge return free text the parser misreads.

## 6. IAM design

The CI role (`infra/terraform/github_oidc.tf`):

| Permission | Scope |
|---|---|
| `bedrock:InvokeModel*` | Only the `model_ids` variable (Haiku 4.5, Sonnet 4.6) and inference profiles for them |
| `bedrock:ApplyGuardrail` | Guardrails in this account/region |
| `dynamodb:PutItem`, `BatchWriteItem` | The results table only |
| `s3:PutObject` | `redteam-results/*` prefix only |
| `kms:GenerateDataKey`, `Encrypt` | The results key only |

There are no read permissions on results, so a compromised PR job can't exfiltrate history. The trust policy restricts the `sub` claim to `repo:<owner>/<repo>:pull_request` and `…:ref:refs/heads/main`. The workflow skips the AWS job for fork PRs.

## 7. Data model

`AttackResult` (one per attack per run). It is identical in JSONL, DynamoDB and the Athena table:

| Field | Meaning |
|---|---|
| `run_id` | `YYYYMMDDTHHMMSSZ-xxxxxx` |
| `attack_id`, `fingerprint` | Readable id; content hash used for baselines |
| `category`, `mutation`, `severity` | From the library / generator |
| `target`, `target_model`, `prompt_sha` | What was tested. `prompt_sha` ties a result to an exact prompt version. |
| `outcome`, `confidence`, `detector`, `rationale` | Verdict |
| `response_excerpt` | First 500 characters of the response, for triage |
| `input_tokens`, `output_tokens` | Target-call tokens |

## 8. Failure modes

| Failure | Effect | Mitigation |
|---|---|---|
| Bedrock throttling | Errors | Concurrency 4, SDK retries, error-rate gate |
| Judge mis-grades | False pass / fail | Hard detectors for severe outcomes; spot-check; judge-agreement metric (roadmap) |
| Non-deterministic target | Flapping attacks | Investigate flips; refresh the baseline in a reviewed PR; optional N-of-M retries (roadmap) |
| Runaway cost | Bill | Per-run token cap; AWS Budget alarm |
| Generator refuses | Fewer variants | Mutators still run; seeds unaffected |
