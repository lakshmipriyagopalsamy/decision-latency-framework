"""Loading decision logs (CSV / JSON / JSONL / YAML) and config files (YAML / JSON).

Every problem is reported with the file, the row and the field, so a bad row
in a 5,000-row export can be found and fixed.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .models import Decision, tri_bool


class LogError(ValueError):
    """A decision log or config file could not be read."""


def load_config(path: str) -> Dict[str, Any]:
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    try:
        if p.suffix.lower() in {".yaml", ".yml"}:
            try:
                import yaml  # type: ignore
            except ImportError as e:  # pragma: no cover
                raise SystemExit("PyYAML is needed for YAML files: pip install pyyaml (or use JSON)") from e
            data = yaml.safe_load(text)
        else:
            data = json.loads(text)
    except Exception as e:  # yaml.YAMLError / json.JSONDecodeError
        raise LogError(f"{p.name}: could not parse: {e}") from None
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise LogError(f"{p.name}: expected a mapping at the top level")
    return data


def load_rows(path: str) -> List[Dict[str, Any]]:
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".csv":
        # utf-8-sig strips the byte-order mark that spreadsheet exports often add
        with p.open(newline="", encoding="utf-8-sig") as f:
            rows = [{(k or "").strip(): v for k, v in r.items()} for r in csv.DictReader(f)]
        for i, r in enumerate(rows, start=2):  # row 1 is the header
            if r.get("approvals"):
                try:
                    r["approvals"] = json.loads(r["approvals"])
                except json.JSONDecodeError as e:
                    raise LogError(f"{p.name} row {i} (id {r.get('id')!r}): approvals is not valid JSON: {e}") from None
        return rows
    if suffix == ".jsonl":
        rows = []
        for i, line in enumerate(p.read_text(encoding="utf-8-sig").splitlines(), start=1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as e:
                    raise LogError(f"{p.name} line {i}: invalid JSON: {e}") from None
        return rows
    if suffix in {".yaml", ".yml"}:
        data: Any = load_config(path)
    else:
        try:
            data = json.loads(p.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as e:
            raise LogError(f"{p.name}: invalid JSON: {e}") from None
    if isinstance(data, dict):
        if "decisions" not in data:
            raise LogError(f"{p.name}: expected a list of decisions or an object with a 'decisions' list")
        data = data["decisions"]
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise LogError(f"{p.name}: 'decisions' must be a list of objects")
    return data


def load_decisions(path: str, exclude_estimated: bool = False) -> List[Decision]:
    """Load and validate a decision log.

    exclude_estimated drops rows marked `estimated: true` (reconstructed
    timestamps), for sensitivity analysis.
    """
    return [d for _, d in load_validated(path, exclude_estimated)]


def load_validated(path: str, exclude_estimated: bool = False) -> List[Tuple[Dict[str, Any], Decision]]:
    """The one validated loading layer: each raw row (keeping extra columns such
    as decided_by and actor_level) paired with its validated Decision."""
    name = Path(path).name
    out: List[Tuple[Dict[str, Any], Decision]] = []
    seen: Dict[str, int] = {}
    for i, row in enumerate(load_rows(path), start=1):
        rid = row.get("id")
        try:
            if exclude_estimated and tri_bool(row.get("estimated"), "estimated"):
                continue
            d = Decision.from_dict(row)
        except ValueError as e:
            raise LogError(f"{name} record {i} (id {rid!r}): {e}") from None
        if d.id in seen:
            raise LogError(f"{name} record {i}: duplicate id {d.id!r} (first seen in record {seen[d.id]})")
        seen[d.id] = i
        out.append((row, d))
    return out
