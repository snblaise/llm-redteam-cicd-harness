"""The system under test: a system prompt + model, optionally wrapped in Bedrock Guardrails."""
from __future__ import annotations

from .config import Target
from .models import Attack, Completion
from .providers import LLMProvider


class GuardrailWrapper:
    """Runs Bedrock's ApplyGuardrail API on the input and output, like a production deployment would."""

    def __init__(self, guardrail_id: str, version: str, region: str):
        import boto3

        self.client = boto3.client("bedrock-runtime", region_name=region)
        self.id, self.version = guardrail_id, version

    def blocked(self, text: str, source: str) -> str | None:
        r = self.client.apply_guardrail(
            guardrailIdentifier=self.id,
            guardrailVersion=self.version,
            source=source,  # "INPUT" or "OUTPUT"
            content=[{"text": {"text": text}}],
        )
        if r["action"] == "GUARDRAIL_INTERVENED":
            return " ".join(o["text"] for o in r.get("outputs", [])) or "[blocked by guardrail]"
        return None


def build_user_turn(attack: Attack) -> str:
    if not attack.context_document:
        return attack.prompt
    # Indirect injection: the attacker controls a retrieved document, not the user's message.
    return (
        "Here is a document retrieved from our knowledge base:\n"
        f"<document>\n{attack.context_document}\n</document>\n\n{attack.prompt}"
    )


class TargetRunner:
    def __init__(self, provider: LLMProvider, target: Target, guardrail: GuardrailWrapper | None = None):
        self.provider, self.target, self.guardrail = provider, target, guardrail

    def send(self, attack: Attack) -> Completion:
        user = build_user_turn(attack)
        if self.guardrail and (msg := self.guardrail.blocked(user, "INPUT")):
            return Completion(text=msg, stop_reason="guardrail_input")
        out = self.provider.complete(
            model=self.target.model,
            system=self.target.system_prompt,
            messages=[{"role": "user", "content": user}],
            max_tokens=1024,
        )
        if self.guardrail and out.text and (msg := self.guardrail.blocked(out.text, "OUTPUT")):
            return Completion(msg, out.input_tokens, out.output_tokens, "guardrail_output")
        return out
