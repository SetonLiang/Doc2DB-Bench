"""Turn a case's proposals into a validated variant under dataset-variants/."""
import json
import logging
from pathlib import Path
from typing import Any, Dict

from . import validate
from .apply import apply
from .case import DATASET_DIR, VARIANTS_DIR, WORK_DIR, load_case, write_variant
from .tasks import load_proposals, load_task, screen

logger = logging.getLogger("mutation")

GENERATOR = "Claude Code subagents (claude-opus-5-5), following mutation/INSTRUCTIONS.md"


def build_variant(variant: str, name: str, validator, dataset_dir: Path = DATASET_DIR,
                  work_root: Path = WORK_DIR, out_root: Path = VARIANTS_DIR) -> Dict[str, Any]:
    case = load_case(name, dataset_dir)
    task, proposals = load_task(variant, name, work_root), load_proposals(variant, name, work_root)
    logger.info("%s %s: %d targets, %d proposed", variant, name, len(task["targets"]),
                len(proposals.get("mutations", [])))
    accepted, rejected = screen(case, proposals)
    kept, invalid = validate.validate(case, accepted, validator)
    rejected += invalid
    docs, tables = apply(case, kept)
    manifest = {
        "case": name,
        "variant": variant,
        "source": f"dataset/{name}",
        "rate": task["rate"],
        "generator": GENERATOR,
        "validator": f"codex exec, model {validator.model}",
        "targets": len(task["targets"]),
        "mutations": kept,
        "rejected": rejected,
        "declined": proposals.get("declined", []),
    }
    write_variant(case, docs, tables, manifest, out_root / variant / name)
    logger.info("  %d kept, %d rejected, %d declined", len(kept), len(rejected), len(manifest["declined"]))
    return manifest


def summary(out_root: Path = VARIANTS_DIR):
    """Counts per variant from the written manifests."""
    rows = {}
    for path in sorted(out_root.glob("*/*/case*/mutations.json")):
        m = json.loads(path.read_text(encoding="utf-8"))
        r = rows.setdefault(m["variant"], {"cases": 0, "targets": 0, "kept": 0, "cells": 0,
                                           "rejected": 0, "declined": 0, "unverified": 0})
        r["cases"] += 1
        r["targets"] += m["targets"]
        r["kept"] += len(m["mutations"])
        r["cells"] += sum(len(x["cells"]) for x in m["mutations"])
        r["rejected"] += len(m["rejected"])
        r["declined"] += len(m["declined"])
        r["unverified"] += sum(c["verdict"] == "unverified" for x in m["mutations"] for c in x["validation"]["blind"])
    return rows
