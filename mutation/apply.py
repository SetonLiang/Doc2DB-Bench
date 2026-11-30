"""Apply mutations to a case, and the mechanical checks each mutation must pass.

A mutation changes one fact: some ground-truth cells (``cells``) and the document text that
states them (``edits``). Each edit's ``find`` occurs exactly once in the original document and is
replaced by ``replace``; edits of different mutations never overlap and no two mutations change the
same cell, so a variant is the original case with its accepted mutations applied, in any order.
"""
import copy
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from .case import Case, scorer

_SCORER = scorer()
_LENGTH = re.compile(r"char2?\((\d+)\)", re.IGNORECASE)


def occurrences(text: str, find: str) -> int:
    """How often find occurs in text, counting overlapping occurrences (str.count does not)."""
    count, start = 0, text.find(find)
    while start != -1:
        count += 1
        start = text.find(find, start + 1)
    return count


def find_span(case: Case, edit) -> Optional[Tuple[int, int]]:
    """Where an edit's text sits in the original document, if it occurs there exactly once."""
    text = case.docs.get(edit["file"])
    if text is None or not edit["find"] or occurrences(text, edit["find"]) != 1:
        return None
    start = text.index(edit["find"])
    return start, start + len(edit["find"])


def _shape(value: str) -> str:
    return re.sub(r"\d", "9", value)


def _numeric_text(value: str) -> bool:
    """Digits and punctuation only, like a date, a time, a phone number or a code."""
    return bool(re.search(r"\d", value) and re.fullmatch(r"[\d\W_]+", value))


def cell_problems(case: Case, cell) -> List[str]:
    """Why a cell change is not a valid, scoreable change of the ground truth."""
    table, row, column, new = cell["table"], cell["row"], cell["column"], cell["new"]
    rows = case.tables.get(table)
    if rows is None:
        return [f"no table {table}"]
    if not (isinstance(row, int) and 0 <= row < len(rows)):
        return [f"{table} has no row {row}"]
    field = case.fields(table).get(column)
    if field is None:
        return [f"{table} has no column {column}"]
    if case.is_key(table, column):
        return [f"{table}.{column} is a key column"]
    old = rows[row].get(column)
    where = f"{table}[{row}].{column}"
    if "old" in cell and cell["old"] != old:
        return [f"{where}: ground truth holds {old!r}, not {cell['old']!r}"]
    if old is None:
        return [f"{where} is null in the ground truth"]
    if new is None:
        return [f"{where}: new value is null"]
    problems = []
    same_type = (type(new) is type(old)) or (isinstance(old, float) and type(new) is int)
    if not same_type:
        problems.append(f"{where}: new value {new!r} is a {type(new).__name__}, the old one a {type(old).__name__}")
    if isinstance(old, str) and isinstance(new, str):
        limit = _LENGTH.search(field.get("type", ""))
        if limit and len(new) > max(int(limit.group(1)), len(old)):
            problems.append(f"{where}: {new!r} is longer than {field['type']}")
        if _numeric_text(old) and all(_numeric_text(r[column]) for r in rows if isinstance(r.get(column), str)) \
                and _shape(new) != _shape(old):
            problems.append(f"{where}: {new!r} does not keep the format of {old!r}")
    if new == old or _SCORER.compare_cell_values(old, new)["match"]:
        problems.append(f"{where}: the scorer counts {new!r} as equal to the old value {old!r}")
    return problems


def mutation_problems(case: Case, mutation, taken_spans: Dict[str, List[Tuple[int, int]]],
                      taken_cells: Set[Tuple[str, int, str]]) -> List[str]:
    """Every mechanical reason to reject a mutation, given the mutations already accepted."""
    problems = []
    if not mutation["cells"]:
        problems.append("changes no cell")
    if not mutation["edits"]:
        problems.append("edits no document")
    seen = set()
    for cell in mutation["cells"]:
        key = (cell["table"], cell["row"], cell["column"])
        if key in seen or key in taken_cells:
            problems.append(f"{key[0]}[{key[1]}].{key[2]} is changed by another mutation")
        seen.add(key)
        problems += cell_problems(case, cell)
    spans = {}
    for edit in mutation["edits"]:
        if edit["file"] not in case.docs:
            problems.append(f"no document {edit['file']}")
            continue
        if edit["find"] == edit["replace"]:
            problems.append(f"{edit['file']}: an edit replaces text with itself")
        span = find_span(case, edit)
        if span is None:
            count = occurrences(case.docs[edit["file"]], edit["find"]) if edit["find"] else 0
            problems.append(f"{edit['file']}: find text occurs {count} times, not once: {edit['find'][:80]!r}")
            continue
        for other in taken_spans.get(edit["file"], []) + spans.get(edit["file"], []):
            if span[0] < other[1] and other[0] < span[1]:
                problems.append(f"{edit['file']}: edit overlaps another edit: {edit['find'][:80]!r}")
                break
        spans.setdefault(edit["file"], []).append(span)
    return problems


def accept(case: Case, mutation, taken_spans, taken_cells):
    """Record an accepted mutation's spans and cells, so later mutations can't overlap them."""
    for edit in mutation["edits"]:
        taken_spans.setdefault(edit["file"], []).append(find_span(case, edit))
    for cell in mutation["cells"]:
        taken_cells.add((cell["table"], cell["row"], cell["column"]))


def apply(case: Case, mutations: List[Dict[str, Any]]):
    """The case's documents and tables with the given mutations applied.

    Raises ValueError if the mutations don't fit the case: a find text that isn't unique,
    overlapping edits, or an old value the ground truth doesn't hold.
    """
    taken_spans, taken_cells = {}, set()
    for m in mutations:
        problems = mutation_problems(case, m, taken_spans, taken_cells)
        if problems:
            raise ValueError(f"{case.name} {m.get('id')}: " + "; ".join(problems))
        accept(case, m, taken_spans, taken_cells)
    docs = dict(case.docs)
    by_file = {}
    for m in mutations:
        for edit in m["edits"]:
            by_file.setdefault(edit["file"], []).append((find_span(case, edit), edit["replace"]))
    for name, edits in by_file.items():
        text = case.docs[name]
        for (start, end), replace in sorted(edits, reverse=True):
            text = text[:start] + replace + text[end:]
        docs[name] = text
    tables = copy.deepcopy(case.tables)
    for m in mutations:
        for cell in m["cells"]:
            tables[cell["table"]][cell["row"]][cell["column"]] = cell["new"]
    return docs, tables


def context(case: Case, edit, width: int = 600) -> Tuple[str, str]:
    """An edit's surroundings before and after it is applied, for review."""
    start, end = find_span(case, edit)
    before = case.docs[edit["file"]][max(0, start - width):end + width]
    after = case.docs[edit["file"]][max(0, start - width):start] + edit["replace"] + \
        case.docs[edit["file"]][end:end + width]
    return before, after
