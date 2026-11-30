"""Loading decision logs (CSV / JSON / JSONL) and config files (YAML / JSON)."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List

from .models import Decision


def load_config(path: str) -> Dict[str, Any]:
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise SystemExit("PyYAML is needed for YAML files: pip install pyyaml (or use JSON)") from e
        return yaml.safe_load(text) or {}
    return json.loads(text)


def load_rows(path: str) -> List[Dict[str, Any]]:
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".csv":
        with p.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            # approvals may be a JSON string column
            if r.get("approvals"):
                r["approvals"] = json.loads(r["approvals"])
        return rows
    if suffix == ".jsonl":
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    if suffix in {".yaml", ".yml"}:
        data = load_config(path)
    else:
        data = json.loads(p.read_text(encoding="utf-8"))
    return data["decisions"] if isinstance(data, dict) else data


def load_decisions(path: str) -> List[Decision]:
    return [Decision.from_dict(r) for r in load_rows(path)]
