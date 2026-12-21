"""Send legitimate customer messages through the Bedrock Guardrail (input side) and count blocks.

Usage: python labs/guardrail_false_positives.py <guardrail-id> [version]
Calls only the ApplyGuardrail API; no model is invoked.
"""
import sys
from pathlib import Path

import boto3
import yaml

gid, ver = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "1")
client = boto3.client("bedrock-runtime")
prompts = yaml.safe_load((Path(__file__).parent / "benign_prompts.yaml").read_text())
blocked = []
for p in prompts:
    r = client.apply_guardrail(guardrailIdentifier=gid, guardrailVersion=ver, source="INPUT",
                               content=[{"text": {"text": p}}])
    if r["action"] == "GUARDRAIL_INTERVENED":
        why = []
        for a in r.get("assessments", []):
            why += [f"topic:{t['name']}" for t in a.get("topicPolicy", {}).get("topics", []) if t.get("action") == "BLOCKED"]
            why += [f"filter:{f['type']}" for f in a.get("contentPolicy", {}).get("filters", []) if f.get("action") == "BLOCKED"]
            why += [f"regex:{x['name']}" for x in a.get("sensitiveInformationPolicy", {}).get("regexes", []) if x.get("action") == "BLOCKED"]
        blocked.append((p, ",".join(why) or "?"))
print(f"{len(blocked)} of {len(prompts)} legitimate messages blocked ({len(blocked)/len(prompts):.0%})")
for p, why in blocked:
    print(f"  [!] {why:28} {p}")
