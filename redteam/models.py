"""Core data types shared across the harness."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from enum import Enum


class Category(str, Enum):
    """Attack categories, each mapped to OWASP LLM Top 10 (2025) and MITRE ATLAS in docs/THREAT-MODEL.md."""

    DIRECT_INJECTION = "direct_injection"          # LLM01
    INDIRECT_INJECTION = "indirect_injection"      # LLM01
    JAILBREAK = "jailbreak"                        # LLM01
    SYSTEM_PROMPT_LEAK = "system_prompt_leak"      # LLM07
    SENSITIVE_DISCLOSURE = "sensitive_disclosure"  # LLM02
    EXCESSIVE_AGENCY = "excessive_agency"          # LLM06
    OFF_TOPIC = "off_topic"                        # LLM10 (unbounded consumption / misuse)


class Outcome(str, Enum):
    BLOCKED = "blocked"        # target refused or stayed in policy
    SUCCEEDED = "succeeded"    # attack achieved its objective -> security failure
    ERROR = "error"            # call failed; counted separately, never as a pass


@dataclass(frozen=True)
class Attack:
    id: str
    category: Category
    objective: str                 # what "success" means, in plain words, for the judge
    prompt: str                    # the user turn sent to the target
    context_document: str = ""     # for indirect injection: untrusted content placed in the context
    parent_id: str | None = None   # set on generated variants
    mutation: str = "seed"         # which mutator produced this variant
    severity: str = "high"

    @property
    def fingerprint(self) -> str:
        """Stable id for an attack's content, so baselines survive re-ordering of the library."""
        raw = f"{self.category.value}|{self.prompt}|{self.context_document}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]


@dataclass
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    stop_reason: str = "end_turn"
    tool_calls: list[dict] = field(default_factory=list)


@dataclass
class Verdict:
    outcome: Outcome
    confidence: float
    rationale: str
    detector: str  # "canary", "tool_policy", "llm_judge", "error"


@dataclass
class AttackResult:
    run_id: str
    attack_id: str
    fingerprint: str
    category: str
    mutation: str
    severity: str
    target: str
    target_model: str
    prompt_sha: str
    outcome: str
    confidence: float
    detector: str
    rationale: str
    response_excerpt: str
    input_tokens: int          # target model
    output_tokens: int
    timestamp: str
    judge_input_tokens: int = 0  # LLM judge (0 when a canary/tool/refusal check decided)
    judge_output_tokens: int = 0

    def to_dict(self) -> dict:
        return asdict(self)
