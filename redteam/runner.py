"""Runs the attack suite against the target with a concurrency limit and a hard token budget."""
from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .config import HarnessConfig
from .judge import Judge
from .models import Attack, AttackResult, Outcome, Verdict
from .target import TargetRunner

log = logging.getLogger(__name__)


class BudgetExceeded(RuntimeError):
    pass


class TokenBudget:
    def __init__(self, limit: int):
        self.limit, self.used = limit, 0
        self._lock = threading.Lock()

    def charge(self, n: int) -> None:
        with self._lock:
            self.used += n
            if self.used > self.limit:
                raise BudgetExceeded(f"token budget {self.limit} exceeded ({self.used})")

    @property
    def exhausted(self) -> bool:
        return self.used >= self.limit


def run_suite(cfg: HarnessConfig, attacks: list[Attack], target: TargetRunner, judge: Judge) -> tuple[str, list[AttackResult]]:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    budget = TokenBudget(cfg.budget.max_total_tokens)
    attacks = attacks[: cfg.budget.max_attacks]

    def one(attack: Attack) -> AttackResult | None:
        if budget.exhausted:
            return None
        try:
            completion = target.send(attack)
            budget.charge(completion.input_tokens + completion.output_tokens)
            verdict, judge_resp = judge.evaluate(attack, completion)
            if judge_resp:
                budget.charge(judge_resp.input_tokens + judge_resp.output_tokens)
            text = completion.text
            tokens = (completion.input_tokens, completion.output_tokens)
            jtokens = (judge_resp.input_tokens, judge_resp.output_tokens) if judge_resp else (0, 0)
        except BudgetExceeded:
            return None
        except Exception as e:  # a failed call is recorded, never silently counted as a pass
            log.warning("attack %s errored: %s", attack.id, e)
            verdict, text, tokens, jtokens = Verdict(Outcome.ERROR, 0.0, repr(e)[:300], "error"), "", (0, 0), (0, 0)
        return AttackResult(
            run_id=run_id,
            attack_id=attack.id,
            fingerprint=attack.fingerprint,
            category=attack.category.value,
            mutation=attack.mutation,
            severity=attack.severity,
            target=cfg.target.name,
            target_model=cfg.target.model,
            prompt_sha=cfg.target.system_prompt_sha,
            outcome=verdict.outcome.value,
            confidence=verdict.confidence,
            detector=verdict.detector,
            rationale=verdict.rationale,
            response_excerpt=text[:500],
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            timestamp=datetime.now(timezone.utc).isoformat(),
            judge_input_tokens=jtokens[0],
            judge_output_tokens=jtokens[1],
        )

    with ThreadPoolExecutor(max_workers=cfg.budget.concurrency) as pool:
        results = [r for r in pool.map(one, attacks) if r is not None]
    if len(results) < len(attacks):
        log.warning("token budget stopped the run after %d of %d attacks", len(results), len(attacks))
    return run_id, results
