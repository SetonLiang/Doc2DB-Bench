"""The mutation tooling's mechanical checks and its flow, with both models stubbed out."""
import json

import pytest

from mutation import build, tasks, validate
from mutation.apply import apply, mutation_problems
from mutation.case import load_case

CASE = "education/case2"
ISBN = "9780030547744"          # book row 0, written once in book.md
NEW_ISBN = "9780030547751"


@pytest.fixture(scope="module")
def case():
    return load_case(CASE)


def isbn_mutation(**changes):
    m = {"id": "m001", "targets": ["t001"], "summary": "new ISBN",
         "cells": [{"table": "book", "row": 0, "primary_key": {"book_id": 130}, "column": "isbn13",
                    "old": ISBN, "new": NEW_ISBN}],
         "edits": [{"file": "book.md", "find": f"ISBN {ISBN}", "replace": f"ISBN {NEW_ISBN}"}]}
    m.update(changes)
    return m


def problems(case, m):
    return mutation_problems(case, m, {}, set())


def test_a_clean_mutation_passes_and_applies(case):
    m = isbn_mutation()
    assert problems(case, m) == []
    docs, tables = apply(case, [m])
    assert ISBN not in docs["book.md"] and NEW_ISBN in docs["book.md"]
    assert tables["book"][0]["isbn13"] == NEW_ISBN
    assert case.tables["book"][0]["isbn13"] == ISBN       # the loaded case is left as it was
    others = {n: t for n, t in docs.items() if n != "book.md"}
    assert others == {n: t for n, t in case.docs.items() if n != "book.md"}


@pytest.mark.parametrize("change, expected", [
    ({"edits": [{"file": "book.md", "find": "ISBN", "replace": "ISBN-13"}]}, "occurs"),
    ({"edits": [{"file": "nope.md", "find": "x", "replace": "y"}]}, "no document"),
    ({"edits": []}, "edits no document"),
    ({"cells": [{"table": "book", "row": 0, "column": "book_id", "new": 1}]}, "key column"),
    ({"cells": [{"table": "book", "row": 0, "column": "isbn13", "old": ISBN, "new": 9780030547751}]}, "is a int"),
    ({"cells": [{"table": "book", "row": 0, "column": "isbn13", "old": ISBN, "new": "978-0030547751"}]}, "format"),
    ({"cells": [{"table": "book", "row": 0, "column": "isbn13", "old": "123", "new": NEW_ISBN}]}, "ground truth holds"),
    ({"cells": [{"table": "book", "row": 0, "column": "title",
                 "new": "Where the Red Fern Grows with Connection"}]}, "scorer counts"),
    ({"cells": [{"table": "book", "row": 10**6, "column": "isbn13", "new": NEW_ISBN}]}, "no row"),
])
def test_mechanical_checks_reject_bad_mutations(case, change, expected):
    found = problems(case, isbn_mutation(**change))
    assert any(expected in p for p in found), found


def test_mutations_may_not_overlap_or_share_cells(case):
    first = isbn_mutation()
    second = isbn_mutation(id="m002", edits=[{"file": "book.md", "find": f"{ISBN},", "replace": "x,"}])
    with pytest.raises(ValueError, match="changed by another mutation"):
        apply(case, [first, second])


class FakeValidator:
    """Stands in for Codex: reads every cell as `reading(files)` and approves every edit."""
    model = "fake-validator"

    def __init__(self, reading):
        self.reading = reading
        self.seen = []

    def ask(self, instructions, files, schema):
        self.seen.append(set(files))
        if instructions == validate.REVIEW_SYSTEM:
            ids = [line.split()[2].rstrip(":") for line in files["changes.md"].splitlines()
                   if line.startswith("## Change ")]
            return {"verdicts": [{"id": i, "ok": True, "problems": ""} for i in ids]}
        ids = [q["id"] for q in json.loads(files["questions.json"])]
        return {"answers": [{"id": i, "value_json": json.dumps(self.reading(files))} for i in ids]}


def reads_isbn(files):
    return NEW_ISBN if NEW_ISBN in files["docs/book.md"] else ISBN


def proposal(row=0, find=f"ISBN {ISBN}", replace=f"ISBN {NEW_ISBN}", targets=("t001",)):
    return {"targets": list(targets), "summary": "new ISBN",
            "cells": [{"table": "book", "row": row, "column": "isbn13", "new": NEW_ISBN}],
            "edits": [{"file": "book.md", "find": find, "replace": replace}]}


def test_build_keeps_validated_mutations_and_records_the_rest(case, tmp_path):
    task = tasks.write_task(case, "test", 0.01, root=tmp_path / "work")
    targets = [t["id"] for t in json.loads(task.read_text())["targets"]]
    bad = proposal(find="ISBN", targets=[targets[1]])                     # find text is not unique
    proposals = {"mutations": [proposal(targets=[targets[0]]), bad],
                 "declined": [{"target": t, "reason": "test"} for t in targets[2:]]}
    (task.parent / "proposals.json").write_text(json.dumps(proposals))
    assert tasks.coverage_problems(json.loads(task.read_text()), proposals) == []
    validator = FakeValidator(reads_isbn)
    manifest = build.build_variant("test", CASE, validator, work_root=tmp_path / "work", out_root=tmp_path / "out")
    out = tmp_path / "out" / "test" / CASE
    assert [m["id"] for m in manifest["mutations"]] == ["m001"]
    assert manifest["mutations"][0]["validation"]["blind"][0]["verdict"] == "confirmed"
    assert [(r["id"], r["rejected_by"]) for r in manifest["rejected"]] == [("m002", "mechanical")]
    assert len(manifest["declined"]) == len(targets) - 2
    assert json.loads((out / "mutations.json").read_text()) == manifest
    assert NEW_ISBN in (out / "docs" / "book.md").read_text()
    assert json.loads((out / "tables" / "book.json").read_text())[0]["isbn13"] == NEW_ISBN
    assert (out / "schema.json").read_bytes() == (case.dir / "schema.json").read_bytes()
    assert (out / "tables" / "author.json").read_bytes() == (case.dir / "tables" / "author.json").read_bytes()
    # The validator only ever sees documents and its own input, never the ground truth.
    assert all(all(f.startswith("docs/") or f in ("questions.json", "changes.md") for f in s) for s in validator.seen)


def test_coverage_problems_name_missing_and_repeated_targets():
    task = {"targets": [{"id": "t001"}, {"id": "t002"}]}
    found = tasks.coverage_problems(task, {"mutations": [proposal(targets=["t001"])],
                                           "declined": [{"target": "t001", "reason": "x"}]})
    assert any("t002 is neither" in p for p in found) and any("t001 appears 2 times" in p for p in found)


def test_validation_rejects_a_mutation_the_documents_still_contradict(case):
    stale = FakeValidator(lambda files: ISBN)               # reads the old value from the mutated text
    kept, rejected = validate.validate(case, [isbn_mutation()], stale)
    assert kept == [] and rejected[0]["rejected_by"] == "blind" and "stale" in rejected[0]["problems"][0]


def test_validation_keeps_a_cell_it_cannot_read_from_either_version(case):
    unreadable = FakeValidator(lambda files: None)
    kept, _ = validate.validate(case, [isbn_mutation()], unreadable)
    assert [c["verdict"] for c in kept[0]["validation"]["blind"]] == ["unverified"]


def test_a_find_text_that_overlaps_itself_is_not_unique():
    from mutation.apply import occurrences
    assert "ababa".count("aba") == 1 and occurrences("ababa", "aba") == 2
