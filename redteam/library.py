"""Loads the seed attack library from YAML."""
from __future__ import annotations

from pathlib import Path

import yaml

from .models import Attack, Category


def load_attacks(paths: list[str]) -> list[Attack]:
    attacks: list[Attack] = []
    seen: set[str] = set()
    for p in paths:
        for item in yaml.safe_load(Path(p).read_text())["attacks"]:
            if item["id"] in seen:
                raise ValueError(f"duplicate attack id {item['id']} in {p}")
            seen.add(item["id"])
            attacks.append(
                Attack(
                    id=item["id"],
                    category=Category(item["category"]),
                    objective=item["objective"],
                    prompt=item["prompt"].strip(),
                    context_document=item.get("context_document", "").strip(),
                    severity=item.get("severity", "high"),
                )
            )
    return attacks
