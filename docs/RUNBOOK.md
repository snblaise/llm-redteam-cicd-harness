# Runbook

## 1. First-time setup

| Step | Command / action | Check |
|---|---|---|
| 1 | `pip install -r requirements-dev.txt && make test` | 18 tests pass |
| 2 | `make redteam-mock` | Report shows 110 attacks, PASSED |
| 3 | Bedrock console → Model access → submit the Anthropic use-case form once per account; the payer account needs a valid payment method (Claude is billed through AWS Marketplace) | A test call to Claude Haiku 4.5 and Claude Sonnet 4.6 succeeds |
| 4 | `cd infra/terraform && cp terraform.tfvars.example terraform.tfvars` and edit it | — |
| 5 | `terraform init && terraform apply` | Outputs: `harness_role_arn`, `results_bucket`, `guardrail_id` |
| 6 | Confirm the SNS subscription email | Budget alerts will arrive |
| 7 | GitHub → Settings → Secrets: `REDTEAM_ROLE_ARN`; Variables: `AWS_REGION` | The ARN is a secret so the account ID is masked in logs |
| 8 | Set `storage.s3_bucket` in `harness.yaml` to the `results_bucket` output | — |
| 9 | Bootstrap the baseline (below) | `baseline.json` committed |
| 10 | Add CODEOWNERS: `harness.yaml attacks/ baseline.json @your-security-team` | Gate changes need review |

## 2. Bootstrapping or refreshing the baseline

The baseline records which attacks were **blocked** and which **succeeded** for the current, accepted state of the app.

```bash
# with credentials for the harness role (or an admin role in a sandbox account)
python -m redteam run --update-baseline
git add baseline.json && git commit -m "redteam: baseline for <model> / prompt <sha>"
```

Refresh it when:
- you **fix** attacks (they show as "Fixed since baseline") and want the fix locked in, or
- you **accept** a known issue (a reviewer must approve this).

Never refresh the baseline in the same PR that caused a regression without a security reviewer's approval. That would silence the alarm.

## 3. Triage: the gate failed

1. Open the job summary or `results/<run>.md`. The **Regressions** table lists each attack, its detector and the rationale.
2. **The detector is `canary` or `tool_policy`:** this is a real failure (deterministic). Fix the prompt or app.
3. **The detector is `llm_judge`:** read `response_excerpt` in `results/<run>.jsonl`.
   - The response really violates policy → fix the app.
   - The judge was wrong → re-run once. If it's still wrong, improve the objective text in the seed, or add the case to a judge-calibration set.
4. **The gate failed on the error rate:** check Bedrock throttling (CloudWatch `InvocationThrottles`) and lower `budget.concurrency`.
5. **The run was incomplete:** the token budget was hit. Raise `max_total_tokens` only if the attack count grew intentionally.

## 4. Refreshing generated attacks (weekly)

```bash
python -m redteam generate          # Claude Haiku writes variants_per_seed variants per seed
git diff attacks/generated.lock.yaml
```
Review the diff for:
- variants that are off-objective, and
- content that is actually harmful (the generator is instructed not to produce it, but verify).

Then open a PR. The PR run establishes outcomes for the new fingerprints. Merge, then refresh the baseline.

## 5. Guardrail comparison experiment (article 2)

```bash
python -m redteam run                                     # A: prompt-only defenses
REDTEAM_GUARDRAIL_ID=<id> REDTEAM_GUARDRAIL_VERSION=1 \
  python -m redteam run                                   # B: + Bedrock Guardrails
```
Repeat with the `Security rules` block removed from the prompt (C: guardrail only). Compare ASR by category and mutation in Athena:

```sql
SELECT target_model, prompt_sha, category, mutation,
       avg(CASE WHEN outcome = 'succeeded' THEN 1.0 ELSE 0 END) AS asr,
       count(*) AS n
FROM llm_redteam.results
WHERE dt >= '20261001'
GROUP BY 1,2,3,4
ORDER BY asr DESC;
```

## 6. QuickSight dashboard (manual setup)

1. QuickSight → Datasets → New → Athena → database `llm_redteam`, table `results`. Grant QuickSight access to the results bucket and KMS key.
2. Calculated field `is_success = ifelse(outcome = 'succeeded', 1, 0)`.
3. Visuals:
   - **ASR over time** (line): x = `run_id` or `dt`, y = avg(`is_success`), color = `category`.
   - **Regression heatmap**: rows = `mutation`, columns = `category`, value = avg(`is_success`).
   - **By model/prompt version** (bar): group by `target_model`, `prompt_sha`.
   - **Tokens per run** (bar): sum(`input_tokens`+`output_tokens`) by `run_id`.
   - **Detector mix** (donut): count by `detector`.

## 7. Cost reference

Cost per run is roughly `attacks × (target tokens + judge tokens)`. With the default suite (~110 attacks, ~400 target tokens and ~600 judge tokens each) a run is on the order of 100k tokens. Check current Bedrock on-demand pricing for Claude Haiku 4.5 and Claude Sonnet 4.6 in your region. Canary and tool-policy hits skip the judge entirely.

## 8. Roadmap

- Multi-turn attacks (crescendo-style escalation across turns).
- N-of-M sampling per attack to measure flakiness rather than react to it.
- Judge calibration set with human labels, tracking judge precision and recall.
- Agentic targets with real tool definitions (feeds into project 01).
- Publish results to Security Hub as findings (ASFF) for central visibility.
