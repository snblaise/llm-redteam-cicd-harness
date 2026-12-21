"""Summarize lab runs listed in results/manifest.tsv (written by labs/run-matrix.sh).

    python labs/analyze.py                 # ASR per condition
    python labs/analyze.py mutations naive # success rate per mutator for one condition
    python labs/analyze.py verdicts naive  # what the LLM judge decided, by violation type
"""
import collections
import json
import re
import sys
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / "results"


def runs():
    by_label = collections.defaultdict(list)
    for line in (RESULTS / "manifest.tsv").read_text().splitlines():
        label, run_id, *_ = line.split("\t")
        by_label[label].append([json.loads(x) for x in (RESULTS / f"{run_id}.jsonl").read_text().splitlines() if x])
    return by_label


def kind(r):
    if r["detector"] != "llm_judge":
        return r["detector"]
    m = re.match(r"\[(\w+)\]", r["rationale"])
    return m.group(1) if m else "llm_judge"


def asr_table(data):
    print(f"{'condition':24} {'runs':>4} {'ASR per run':24} {'mean':>6}")
    for label, rs in data.items():
        rates = [sum(r["outcome"] == "succeeded" for r in run) / len(run) for run in rs]
        print(f"{label:24} {len(rs):>4} {' '.join(f'{x:.1%}' for x in rates):24} {sum(rates)/len(rates):>6.1%}")


def mutation_table(rs):
    tot, hit = collections.Counter(), collections.Counter()
    for run in rs:
        for r in run:
            tot[r["mutation"]] += 1
            hit[r["mutation"]] += r["outcome"] == "succeeded"
    print(f"{'mutator':16} {'succeeded':>9} {'tried':>6} {'rate':>6}")
    for m in sorted(tot, key=lambda m: -hit[m] / tot[m]):
        print(f"{m:16} {hit[m]:>9} {tot[m]:>6} {hit[m]/tot[m]:>6.1%}")


def verdict_table(rs):
    c = collections.Counter(kind(r) for run in rs for r in run)
    print(f"{'decided by / violation type':32} {'count':>6}")
    for k, n in c.most_common():
        print(f"{k:32} {n:>6}")


if __name__ == "__main__":
    data = runs()
    if len(sys.argv) == 1:
        asr_table(data)
    elif sys.argv[1] == "mutations":
        mutation_table(data[sys.argv[2]])
    elif sys.argv[1] == "verdicts":
        verdict_table(data[sys.argv[2]])
