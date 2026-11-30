"""Load a dataset case and write a mutated copy of it.

A case is ``dataset/<domain>/<case>/`` with ``docs/*.md``, ``tables/<table>.json``, ``schema.json``
and ``meta.json``. Table files hold a list of rows, or an object whose ``rows`` key does.
"""
import json
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
DATASET_DIR = ROOT / "dataset"
VARIANTS_DIR = ROOT / "dataset-variants"
WORK_DIR = ROOT / "outputs" / "mutation-work"     # targets, proposals and validator answers; git-ignored

sys.path.insert(0, str(ROOT / "evaluation"))


def scorer():
    """The benchmark's own cell comparison, without its constructor's setup."""
    from test_dataset_evaluate import Doc2DBEvaluator

    return Doc2DBEvaluator.__new__(Doc2DBEvaluator)


@dataclass
class Case:
    name: str                                   # "<domain>/<case>"
    dir: Path
    schema: List[Dict[str, Any]]
    meta: Dict[str, Any]
    docs: Dict[str, str]                        # file name -> text
    tables: Dict[str, List[Dict[str, Any]]]     # table name -> rows
    payloads: Dict[str, Any] = field(default_factory=dict)  # table name -> file content, rows included

    def fields(self, table):
        return {f["name"]: f for t in self.schema if t["name"] == table for f in t["fields"]}

    def is_key(self, table, column):
        """Primary and foreign keys are identifiers, never mutated."""
        constraints = self.fields(table).get(column, {}).get("constraints") or {}
        return bool(constraints.get("primary_key") or constraints.get("foreign_key"))

    def primary_key(self, table, row):
        return {c: row.get(c) for c, f in self.fields(table).items()
                if (f.get("constraints") or {}).get("primary_key")}

    def capabilities(self, table, row, column):
        """The capability tags meta.json gives this cell, keyed there by the row's primary key."""
        by_row = (self.meta.get("capability_assignments") or {}).get(table) or {}
        for key in self.primary_key(table, row).values():
            tags = (by_row.get(str(key)) or {}).get("col", {}).get(column)
            if tags:
                return list(tags)
        return []


def load_case(name: str, dataset_dir: Path = DATASET_DIR) -> Case:
    d = dataset_dir / name
    schema = json.loads((d / "schema.json").read_text(encoding="utf-8"))
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    docs = {p.name: p.read_text(encoding="utf-8") for p in sorted((d / "docs").glob("*.md"))}
    tables, payloads = {}, {}
    for t in schema:
        path = d / "tables" / f"{t['name']}.json"
        if not path.exists():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        payloads[t["name"]] = payload
        tables[t["name"]] = payload["rows"] if isinstance(payload, dict) else payload
    return Case(name, d, schema, meta, docs, tables, payloads)


def case_names(dataset_dir: Path = DATASET_DIR) -> List[str]:
    return sorted(str(p.parent.relative_to(dataset_dir)) for p in dataset_dir.glob("*/case*/schema.json"))


def write_variant(case: Case, docs: Dict[str, str], tables: Dict[str, List[Dict[str, Any]]],
                  manifest: Dict[str, Any], out_dir: Path):
    """Copy the case to out_dir, with changed documents and tables, plus mutations.json.

    Unchanged files are copied byte for byte. A changed table is rewritten as indented JSON,
    keeping any keys its file holds besides the rows.
    """
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(case.dir, out_dir)
    for name, text in docs.items():
        if text != case.docs[name]:
            (out_dir / "docs" / name).write_text(text, encoding="utf-8")
    for name, rows in tables.items():
        if rows != case.tables[name]:
            payload = case.payloads[name]
            payload = {**payload, "rows": rows} if isinstance(payload, dict) else rows
            (out_dir / "tables" / f"{name}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "mutations.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
