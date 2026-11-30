"""Independent validation of mutations by Codex, a different model from the one that wrote them.

Two checks, and a mutation must pass both:

Blind reading. The validator reads the mutated documents and answers, for every changed cell, what
the documents say the value is. It is not told that anything changed, nor the old or new value. The
same questions are asked of the original documents as a control. A cell fails if the answer on the
mutated documents is still the old value ("stale"), or if the validator reads the old value from the
original documents but can't read the new value from the mutated ones ("contradicted"). A cell
whose value the validator can't read from the original either is "unverified", which does not fail
the mutation by itself.

Edit review. The validator sees each edit in context, before and after, along with the cell changes
and any place where the old value is still written, and judges whether the edits state the new
values completely and only, and read naturally.

After rejected mutations are dropped, the blind reading is repeated on the documents that remain,
until no further mutation fails.
"""
import hashlib
import json
import logging
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from .apply import apply, context
from .case import WORK_DIR, Case, scorer

logger = logging.getLogger("mutation")

CACHE_DIR = WORK_DIR / "validator-cache"
WORKERS = 4
QUESTIONS_PER_REQUEST = 50
MUTATIONS_PER_REVIEW = 15
_SCORER = scorer()


class Validator:
    """The Codex CLI, run read-only in a fresh folder that holds only the files it is given.

    The folder never contains the ground truth or the mutation record, so the blind reading stays
    blind. Answers are cached on disk by the request's content.
    """

    def __init__(self, model: Optional[str] = None, cache_dir: Path = CACHE_DIR, timeout: int = 1800):
        self.model = model or _codex_default_model()
        self.cache_dir = cache_dir
        self.timeout = timeout

    def ask(self, instructions: str, files: Dict[str, str], schema: Dict[str, Any]) -> Dict[str, Any]:
        request = {"model": self.model, "instructions": instructions, "files": files, "schema": schema}
        key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="mutation-validate-") as tmp:
            work = Path(tmp) / "work"
            for name, text in files.items():
                (work / name).parent.mkdir(parents=True, exist_ok=True)
                (work / name).write_text(text, encoding="utf-8")
            (Path(tmp) / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
            command = ["codex", "exec", "-C", str(work), "--skip-git-repo-check", "-s", "read-only",
                       "--ephemeral", "--output-schema", str(Path(tmp) / "schema.json"),
                       "-o", str(Path(tmp) / "answer.json"), "-m", self.model,
                       instructions + "\n\nWork only from the files in the current folder; do not read "
                       "anything outside it."]
            done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  timeout=self.timeout)
            if done.returncode != 0 or not (Path(tmp) / "answer.json").exists():
                raise RuntimeError(f"codex failed ({done.returncode}): {done.stderr[-2000:]}")
            answer = json.loads((Path(tmp) / "answer.json").read_text(encoding="utf-8"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(answer, ensure_ascii=False, indent=2), encoding="utf-8")
        return answer


def _codex_default_model() -> str:
    config = Path.home() / ".codex" / "config.toml"
    if config.exists():
        match = re.search(r'^model\s*=\s*"([^"]+)"', config.read_text(encoding="utf-8"), re.MULTILINE)
        if match:
            return match.group(1)
    raise RuntimeError("no model given and none set in ~/.codex/config.toml")


READ_SYSTEM = """\
You read documents and fill in database cells from them. The documents are the Markdown files in \
docs/, and questions.json lists the cells to fill in. For each question, find the record it \
describes and give the value of the requested column as the documents state or imply it. Follow \
the documents exactly, including any rule, calculation, unit conversion or correction they give; \
do not use outside knowledge. Write the value as the database would store it, in the column's \
type: a number as a JSON number, text as a JSON string, a date as "YYYY-MM-DD" unless the column \
uses another format. If the documents do not determine the value, answer null. Answer every \
question, with its id, and put each value in value_json as JSON text."""

READ_SCHEMA = {
    "type": "object",
    "properties": {"answers": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "value_json": {"type": "string"}},
        "required": ["id", "value_json"], "additionalProperties": False}}},
    "required": ["answers"], "additionalProperties": False,
}

REVIEW_SYSTEM = """\
You review edits to documents that a benchmark derives a database from. Each change replaces one \
fact, so that the documents give new values for some database cells instead of the old ones. \
changes.md lists each change: the cells it changes, every edit as the text read before and after, \
and places where an old value is still written word for word. docs/ holds the documents with all \
the changes applied; search them for anything else that still supports an old value. Approve a change only if all of these hold:
1. After the edits, the text supports each new value, as directly or indirectly as it supported the \
old one: a value written in another unit, format, calculation or rule must now work out to the new \
value.
2. Nothing shown still supports an old value for the changed record. An old value that is still \
written elsewhere is fine only if it clearly belongs to a different record or a different fact.
3. The edits change nothing besides these facts. Adjusting a distractor or a corrected wrong value \
that sits next to the fact, so that it still differs from the new answer, counts as part of the \
fact; changing a rule or statement that also determines other records' values does not.
4. The edited text reads naturally and agrees with its surroundings.
If any fails, reject it and say which, briefly. Give a verdict for every change, with its id."""

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {"verdicts": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, "ok": {"type": "boolean"}, "problems": {"type": "string"}},
        "required": ["id", "ok", "problems"], "additionalProperties": False}}},
    "required": ["verdicts"], "additionalProperties": False,
}


def _doc_files(docs: Dict[str, str]) -> Dict[str, str]:
    return {f"docs/{name}": text for name, text in docs.items()}


def _batches(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]


def _describe(case: Case, table, row, skip=(), limit=4) -> dict:
    """A row's short, non-key values: what the documents can name a record by."""
    out = {}
    for c, v in row.items():
        if len(out) >= limit:
            break
        if c not in skip and v is not None and not case.is_key(table, c) and len(str(v)) <= 80:
            out[c] = v
    return out


def _links(case: Case, tables, table, row, limit=3) -> List[Dict[str, Any]]:
    """Rows that refer to this one through a foreign key, with the records they in turn refer to.

    Records the documents never give an identifier for (an author, a publisher) can still be named
    as "the author of the book titled ...".
    """
    links = []
    for other, rows in tables.items():
        for col, f in case.fields(other).items():
            fk = (f.get("constraints") or {}).get("foreign_key")
            if not fk or fk["table"] != table or fk["column"] not in row:
                continue
            for r in rows:
                if r.get(col) != row[fk["column"]] or r is row:
                    continue
                link = {"table": other, "via": col, **_describe(case, other, r)}
                for col2, f2 in case.fields(other).items():
                    fk2 = (f2.get("constraints") or {}).get("foreign_key")
                    if fk2 and col2 != col and r.get(col2) is not None:
                        target = next((t for t in tables.get(fk2["table"], []) if t.get(fk2["column"]) == r[col2]), None)
                        if target:
                            link[col2] = {"table": fk2["table"], **_describe(case, fk2["table"], target)}
                links.append(link)
                if len(links) >= limit:
                    return links
    return links


def _question(case: Case, tables, cell, qid: str) -> Dict[str, Any]:
    """A question about one cell that names its record by other columns, never the asked one."""
    table, row, column = cell["table"], cell["row"], cell["column"]
    record = tables[table][row]
    known = {**case.primary_key(table, record), **_describe(case, table, record, skip={column})}
    for c, f in case.fields(table).items():
        fk = (f.get("constraints") or {}).get("foreign_key")
        if fk and c != column and record.get(c) is not None:
            target = next((t for t in tables.get(fk["table"], []) if t.get(fk["column"]) == record[c]), None)
            if target:
                known[c] = {"table": fk["table"], **_describe(case, fk["table"], target)}
    field = case.fields(table)[column]
    question = {"id": qid, "table": table, "record": known, "column": column,
                "column_type": field.get("type"), "column_description": field.get("description", "")}
    links = _links(case, tables, table, record)
    if links:
        question["referenced_by"] = links
    return question


def read_cells(case: Case, docs, tables, cells, validator: Validator) -> Dict[str, Any]:
    """The validator's reading of each cell from the given documents, keyed by question id."""
    questions = [_question(case, tables, c, f"q{n + 1:03d}") for n, c in enumerate(cells)]

    def ask(batch):
        files = {**_doc_files(docs), "questions.json": json.dumps(batch, ensure_ascii=False, indent=1)}
        return validator.ask(READ_SYSTEM, files, READ_SCHEMA)["answers"]

    answers = {}
    with ThreadPoolExecutor(WORKERS) as pool:
        for batch in pool.map(ask, _batches(questions, QUESTIONS_PER_REQUEST)):
            for a in batch:
                try:
                    answers[a["id"]] = json.loads(a["value_json"])
                except json.JSONDecodeError:
                    answers[a["id"]] = a["value_json"]
    return {q["id"]: answers.get(q["id"]) for q in questions}


def _same(expected, answer) -> bool:
    return answer is not None and _SCORER.compare_cell_values(expected, answer)["match"]


def blind_check(case: Case, mutations, validator: Validator):
    """Per mutation, the verdict on each of its cells from reading the mutated and original documents."""
    docs, tables = apply(case, mutations)
    cells = [c for m in mutations for c in m["cells"]]
    mutated = read_cells(case, docs, tables, cells, validator)
    control = read_cells(case, case.docs, case.tables, cells, validator)
    results, n = {}, 0
    for m in mutations:
        verdicts = []
        for cell in m["cells"]:
            n += 1
            qid = f"q{n:03d}"
            read_new, read_ctrl = mutated[qid], control[qid]
            if _same(cell["new"], read_new):
                verdict = "confirmed"
            elif _same(cell["old"], read_new):
                verdict = "stale"
            elif _same(cell["old"], read_ctrl):
                verdict = "contradicted"
            else:
                verdict = "unverified"
            verdicts.append({"table": cell["table"], "row": cell["row"], "column": cell["column"],
                             "read_mutated": read_new, "read_original": read_ctrl, "verdict": verdict})
        results[m["id"]] = verdicts
    return results


def remaining_mentions(docs: Dict[str, str], value, limit: int = 5, width: int = 200) -> List[str]:
    """Where a distinctive old value is still written word for word, with some context."""
    text = str(value)
    if isinstance(value, bool) or len(re.sub(r"\W", "", text)) < 4:
        return []
    pattern = re.compile(r"(?<!\w)" + re.escape(text) + r"(?!\w)")
    found = []
    for name, doc in docs.items():
        for match in pattern.finditer(doc):
            found.append(f"{name}: ...{doc[max(0, match.start() - width):match.end() + width]}...")
            if len(found) >= limit:
                return found
    return found


def review_edits(case: Case, mutations, validator: Validator) -> Dict[str, Dict[str, Any]]:
    docs, _ = apply(case, mutations)
    items = []
    for m in mutations:
        lines = [f"## Change {m['id']}: {m['summary']}", "Cells:"]
        lines += [f"- {c['table']} {json.dumps(c['primary_key'], ensure_ascii=False)} {c['column']}: "
                  f"{json.dumps(c['old'], ensure_ascii=False)} -> {json.dumps(c['new'], ensure_ascii=False)}"
                  for c in m["cells"]]
        for k, edit in enumerate(m["edits"], 1):
            before, after = context(case, edit)
            lines += [f"Edit {k} in {edit['file']}:", "<before>", before, "</before>", "<after>", after, "</after>"]
        for c in m["cells"]:
            for mention in remaining_mentions(docs, c["old"]):
                lines += [f"Old value {json.dumps(c['old'], ensure_ascii=False)} is still written here:", mention]
        items.append((m["id"], "\n".join(lines)))
    def ask(batch):
        files = {**_doc_files(docs), "changes.md": "\n\n".join(text for _, text in batch)}
        return validator.ask(REVIEW_SYSTEM, files, REVIEW_SCHEMA)["verdicts"]

    verdicts = {}
    with ThreadPoolExecutor(WORKERS) as pool:
        for batch in pool.map(ask, _batches(items, MUTATIONS_PER_REVIEW)):
            verdicts.update({v["id"]: {"ok": v["ok"], "problems": v["problems"]} for v in batch})
    return {mid: verdicts.get(mid, {"ok": False, "problems": "no verdict returned"}) for mid, _ in items}


def validate(case: Case, mutations, validator: Validator, max_rounds: int = 3):
    """Split mutations into those that pass both checks and those rejected, with the reasons."""
    if not mutations:
        return [], []
    review = review_edits(case, mutations, validator)
    rejected = [{**m, "rejected_by": "review", "problems": [review[m["id"]]["problems"]],
                 "validation": {"review": review[m["id"]]}}
                for m in mutations if not review[m["id"]]["ok"]]
    kept = [m for m in mutations if review[m["id"]]["ok"]]
    for _ in range(max_rounds):
        if not kept:
            break
        blind = blind_check(case, kept, validator)
        failing = {mid for mid, cells in blind.items()
                   if any(c["verdict"] in ("stale", "contradicted") for c in cells)}
        for m in kept:
            m["validation"] = {"review": review[m["id"]], "blind": blind[m["id"]]}
        rejected += [{**m, "rejected_by": "blind", "problems": [
            f"{c['table']}[{c['row']}].{c['column']}: {c['verdict']} (read {c['read_mutated']!r} "
            f"from the mutated documents, {c['read_original']!r} from the original)"
            for c in m["validation"]["blind"] if c["verdict"] in ("stale", "contradicted")]}
            for m in kept if m["id"] in failing]
        kept = [m for m in kept if m["id"] not in failing]
        if not failing:
            break
    else:
        # The last round still rejected some, so the rest were judged alongside them: check once more.
        if kept:
            blind = blind_check(case, kept, validator)
            for m in kept:
                m["validation"]["blind"] = blind[m["id"]]
            still = [m for m in kept if any(c["verdict"] in ("stale", "contradicted") for c in blind[m["id"]])]
            rejected += [{**m, "rejected_by": "blind", "problems": ["failed the final blind reading"]} for m in still]
            kept = [m for m in kept if m not in still]
    logger.info("  validation: %d kept, %d rejected", len(kept), len(rejected))
    return kept, rejected
