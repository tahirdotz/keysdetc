"""Agent configuration (agent.yaml). Every field has a safe default."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Optional

import yaml


def default_data_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "KeySDetc"
    return Path.home() / ".keysdetc"


@dataclass
class AgentConfig:
    server_url: str = ""                 # empty = local-only mode (nothing is uploaded)
    enrollment_code: str = ""            # this person's one-time code from the PoC admin
    tls_verify: object = True            # True | False | path to a CA bundle (internal CA)
    upload_interval_s: int = 180
    upload_batch: int = 200
    max_buffered_chunks: int = 50_000

    event_format: str = "bag"            # "bag" (private, default) | "ordered" (see README warning)
    chunk_min_records: int = 64
    burst_gap_ms: int = 1500
    min_burst_keys: int = 15

    password_probe_interval_ms: int = 250
    unknown_password_policy: str = "drop"   # what to do when UI Automation cannot answer
    rehook_interval_s: int = 60             # re-install the hook so we stay ahead of IMEs; 0 = off

    data_dir: str = ""
    categories_file: str = ""
    study_url: str = ""
    study_token_file: str = ""
    study_ca_bundle: object = True
    v2_database_url: str = ""

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir) if self.data_dir else default_data_dir()

    def _resolve_paths(self, base: Path) -> None:
        """Paths in agent.yaml may use %ENV% variables and may be relative to agent.yaml itself."""
        def fix(v: str) -> str:
            v = os.path.expandvars(os.path.expanduser(v))
            return v if os.path.isabs(v) else str(base / v)

        if isinstance(self.tls_verify, str):
            self.tls_verify = fix(self.tls_verify)
        if isinstance(self.study_ca_bundle, str):
            self.study_ca_bundle = fix(self.study_ca_bundle)
        for name in ("data_dir", "categories_file", "study_token_file"):
            v = getattr(self, name)
            if v:
                setattr(self, name, fix(v))

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AgentConfig":
        candidates = [path] if path else [
            Path(sys.argv[0]).resolve().parent / "agent.yaml",
            default_data_dir() / "agent.yaml",
        ]
        for p in candidates:
            if p and p.exists():
                raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                known = {f.name for f in fields(cls)}
                unknown = set(raw) - known
                if unknown:
                    raise ValueError(f"{p}: unknown setting(s) {sorted(unknown)}")
                cfg = cls(**raw)
                cfg._resolve_paths(p.resolve().parent)
                return cfg
        return cls()
