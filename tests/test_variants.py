"""Each mutated variant is exactly its source case with its recorded, validated mutations applied.

Replaying a variant's mutations.json on dataset/ must reproduce its documents byte for byte and
its tables value for value, so a variant can't drift from the ground truth it was made from
(a later fix to dataset/ that touches a mutated cell or edited text fails here).
"""
import json
from pathlib import Path

import pytest

from mutation.apply import apply
from mutation.case import DATASET_DIR, VARIANTS_DIR, case_names, load_case

CASES = case_names()
VARIANT_CASES = sorted(str(p.parent.relative_to(VARIANTS_DIR))
                       for p in VARIANTS_DIR.glob("*/*/case*/mutations.json"))


def split(variant_case):
    variant, name = variant_case.split("/", 1)
    return VARIANTS_DIR / variant / name, name


@pytest.mark.parametrize("variant", sorted(p.name for p in VARIANTS_DIR.glob("*") if p.is_dir()))
def test_every_variant_covers_every_case(variant):
    assert case_names(VARIANTS_DIR / variant) == CASES


@pytest.mark.parametrize("variant_case", VARIANT_CASES)
def test_variant_is_its_source_with_its_mutations_applied(variant_case):
    out, name = split(variant_case)
    manifest = json.loads((out / "mutations.json").read_text(encoding="utf-8"))
    source = load_case(name)
    docs, tables = apply(source, manifest["mutations"])
    variant = load_case(name, out.parents[1])
    assert variant.docs == docs
    assert variant.tables == tables
    for f in ("schema.json", "meta.json"):
        assert (out / f).read_bytes() == (DATASET_DIR / name / f).read_bytes()
    assert sorted(p.name for p in (out / "tables").iterdir()) == \
        sorted(p.name for p in (DATASET_DIR / name / "tables").iterdir())


@pytest.mark.parametrize("variant_case", VARIANT_CASES)
def test_every_kept_mutation_passed_validation(variant_case):
    out, _ = split(variant_case)
    for m in json.loads((out / "mutations.json").read_text(encoding="utf-8"))["mutations"]:
        assert m["validation"]["review"]["ok"], m["id"]
        assert all(c["verdict"] in ("confirmed", "unverified") for c in m["validation"]["blind"]), m["id"]
