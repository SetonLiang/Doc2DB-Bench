"""Targets for each case and variant, and the proposals written for them.

``task.json`` lists a seeded sample of a case's cells (about ``rate`` of those that hold a value and
are not keys). Whoever writes the mutations (see INSTRUCTIONS.md) answers with ``proposals.json``
in the same folder; ``check`` reports everything about it that the mechanical checks reject.
"""
import importlib.util
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .apply import accept, mutation_problems
from .case import ROOT, WORK_DIR, Case


def capability_definitions() -> Dict[str, str]:
    # Loaded from its file: importing the data_construction package pulls in the whole pipeline.
    spec = importlib.util.spec_from_file_location(
        "capabilities", ROOT / "data_construction" / "src" / "capabilities.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.SHORT_CAPABILITY_DEFINITIONS


def work_dir(variant: str, name: str, root: Path = WORK_DIR) -> Path:
    return root / variant / name


def select_targets(case: Case, variant: str, rate: float) -> List[Dict[str, Any]]:
    """A seeded sample of the case's non-null, non-key cells, ordered by table and row."""
    cells = [(t, i, c) for t, rows in case.tables.items() for i, r in enumerate(rows)
             for c, v in r.items() if v is not None and c in case.fields(t) and not case.is_key(t, c)]
    rng = random.Random(f"{variant}:{case.name}")
    picked = sorted(rng.sample(cells, max(1, round(rate * len(cells)))) if cells else [],
                    key=lambda x: (list(case.tables).index(x[0]), x[1], x[2]))
    return [{"id": f"t{n + 1:03d}", "table": t, "row": i, "column": c, "value": case.tables[t][i][c],
             "capabilities": case.capabilities(t, case.tables[t][i], c), "record": case.tables[t][i]}
            for n, (t, i, c) in enumerate(picked)]


def write_task(case: Case, variant: str, rate: float, root: Path = WORK_DIR) -> Path:
    d = work_dir(variant, case.name, root)
    d.mkdir(parents=True, exist_ok=True)
    targets = select_targets(case, variant, rate)
    tags = {tag for t in targets for tag in t["capabilities"]}
    task = {"case": case.name, "variant": variant, "rate": rate,
            "instructions": "mutation/INSTRUCTIONS.md", "case_dir": f"dataset/{case.name}",
            "capability_glossary": {k: v for k, v in capability_definitions().items() if k in tags},
            "targets": targets}
    (d / "task.json").write_text(json.dumps(task, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return d / "task.json"


def load_task(variant: str, name: str, root: Path = WORK_DIR) -> Dict[str, Any]:
    return json.loads((work_dir(variant, name, root) / "task.json").read_text(encoding="utf-8"))


def load_proposals(variant: str, name: str, root: Path = WORK_DIR) -> Dict[str, Any]:
    return json.loads((work_dir(variant, name, root) / "proposals.json").read_text(encoding="utf-8"))


def to_mutation(case: Case, raw, n: int) -> Dict[str, Any]:
    """A proposed mutation, numbered, with the old values and row keys filled in from the ground truth."""
    cells = []
    for c in raw.get("cells", []):
        rows = case.tables.get(c.get("table")) or []
        row = rows[c["row"]] if isinstance(c.get("row"), int) and 0 <= c["row"] < len(rows) else {}
        cells.append({"table": c.get("table"), "row": c.get("row"),
                      "primary_key": case.primary_key(c.get("table"), row) if row else {},
                      "column": c.get("column"), "old": row.get(c.get("column")), "new": c.get("new")})
    return {"id": f"m{n:03d}", "targets": raw.get("targets", []), "summary": raw.get("summary", ""),
            "cells": cells, "edits": raw.get("edits", [])}


def _shape_problems(raw) -> List[str]:
    problems = []
    for key in ("targets", "summary", "cells", "edits"):
        if key not in raw:
            problems.append(f"missing {key!r}")
    for c in raw.get("cells", []):
        missing = {"table", "row", "column", "new"} - set(c)
        if missing:
            problems.append(f"a cell lacks {sorted(missing)}")
    for e in raw.get("edits", []):
        missing = {"file", "find", "replace"} - set(e)
        if missing:
            problems.append(f"an edit lacks {sorted(missing)}")
    return problems


def screen(case: Case, proposals) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Proposals in file order, split into mechanically sound mutations and rejected ones."""
    accepted, rejected = [], []
    taken_spans, taken_cells = {}, set()
    for n, raw in enumerate(proposals.get("mutations", []), 1):
        problems = _shape_problems(raw)
        m = to_mutation(case, raw, n)
        if not problems:
            problems = mutation_problems(case, m, taken_spans, taken_cells)
        if problems:
            rejected.append({**m, "rejected_by": "mechanical", "problems": problems})
        else:
            accept(case, m, taken_spans, taken_cells)
            accepted.append(m)
    return accepted, rejected


def coverage_problems(task, proposals) -> List[str]:
    ids = [t["id"] for t in task["targets"]]
    covered = [t for m in proposals.get("mutations", []) for t in m.get("targets", [])] + \
              [d.get("target") for d in proposals.get("declined", [])]
    problems = [f"target {t} is neither in a mutation nor declined" for t in ids if t not in covered]
    problems += [f"target {t} appears {covered.count(t)} times" for t in sorted(set(covered)) if covered.count(t) > 1]
    problems += [f"unknown target {t}" for t in sorted(set(covered) - set(ids))]
    return problems
