"""categories.yaml rule engine: (process name, window title) -> category."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import yaml

from ..common.zones import CATEGORIES, DEFAULT_CATEGORY

BUNDLED = Path(__file__).with_name("categories.yaml")


@dataclass(frozen=True)
class _Rule:
    category: str
    processes: frozenset
    title: Optional[re.Pattern]


class Categorizer:
    def __init__(self, cfg: dict) -> None:
        browsers = [p.lower() for p in cfg.get("browsers", [])]
        self.excluded = frozenset(p.lower() for p in cfg.get("excluded_processes", []))
        rx = cfg.get("sensitive_title_regex")
        self.sensitive_title = re.compile(rx) if rx else None
        self.rules: list[_Rule] = []
        for i, r in enumerate(cfg.get("rules", [])):
            cat = r.get("category")
            if cat not in CATEGORIES:
                raise ValueError(f"categories.yaml rule {i}: unknown category {cat!r}; allowed: {CATEGORIES}")
            procs = r.get("processes", [])
            procs = browsers if procs == "@browsers" else [p.lower() for p in procs]
            if not procs:
                raise ValueError(f"categories.yaml rule {i}: no processes")
            title = re.compile(r["title_regex"]) if r.get("title_regex") else None
            self.rules.append(_Rule(cat, frozenset(procs), title))

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "Categorizer":
        with open(path or BUNDLED, "r", encoding="utf-8") as f:
            return cls(yaml.safe_load(f) or {})

    def classify(self, process: str, title: str) -> tuple[str, bool]:
        """Returns (category, excluded). Unknown apps -> ("other", False)."""
        proc = (process or "").lower()
        title = title or ""
        category = DEFAULT_CATEGORY
        for r in self.rules:
            if proc in r.processes and (r.title is None or r.title.search(title)):
                category = r.category
                break
        excluded = proc in self.excluded or bool(
            self.sensitive_title and self.sensitive_title.search(title)
        )
        return category, excluded
