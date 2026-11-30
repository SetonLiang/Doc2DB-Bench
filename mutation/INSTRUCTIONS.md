# Writing mutations for one case and variant

Doc2DB-Bench gives a system a case's documents and schema and asks it to rebuild the case's
database; the ground truth is that database. A variant changes some facts in the documents and in
the ground truth together, so that a system that reads the documents gets the new values and one
that relies on memory of the original data gets them wrong. Every change must leave the documents
and the ground truth in exact agreement.

You get a task file, `outputs/mutation-work/<variant>/<domain>/<case>/task.json`, listing target
cells. For each target, change its fact: choose a new value, find the document text that states it,
and write the edits and the ground-truth cells that change. Write your answer to `proposals.json`
next to the task file. **Do not modify anything under `dataset/`**: the tooling applies your
proposals itself.

The case is in `dataset/<domain>/<case>/`: `docs/*.md`, `tables/<table>.json`, `schema.json`.
Documents can be long; search them (grep for the value, its other written forms, and the record's
name) rather than reading them whole, and read enough around each hit to understand it.

## New values

- Plausible for the column and the record, with the old value's type and format: dates stay dates in
  the same format, codes keep their pattern, integers stay integers, categorical columns take another
  value of the same category.
- Clearly different from the old value, so that a system that outputs the old value is wrong: not a
  one-letter change of a name, not a rounding of a number. Numbers stay in a realistic range.
- Not predictable from world knowledge: prefer realistic invented names and titles to real ones, and
  don't give a record a value that identifies another record in the case.

## Document edits

- Find every place in every document that states the old value for this record, implies it, or lets
  a reader derive it: other written forms ("Sept. 1, 1998", a hyphenated ISBN), other units, totals or
  other values computed from it, rules or conditions that determine it, repeated mentions. Edit all
  of them, so that the documents consistently give the new value and nothing still supports the old.
- Keep each fact as hard to extract as it was. The target's capability tags (glossary below) say how
  the original was made hard. If the old value was written in another unit or format, computed from
  other numbers, derived from a rule, or placed next to a distractor or a correction, write the new
  value the same way: keep the unit, keep the arithmetic, and change the distractor if needed so it
  still differs from the answer.
- Change only what the fact requires. Keep the wording, style, length and formatting, and leave every
  other record's facts as they are. In particular, don't change a rule or general statement that
  also determines other records' values (a publisher-wide policy, a shared price list): rewrite the
  target's own mention, or decline. Adjusting a distractor or a corrected wrong value next to the
  fact, so it still differs from the new answer, is fine.
- Each edit is an exact find-and-replace in one document. `find` is copied character for character
  from the document, including punctuation, Markdown and whitespace, and occurs **exactly once** in
  that document: include enough neighbouring words to make it unique, but keep it to a phrase or a
  sentence. Count overlapping occurrences too (some documents repeat text back to back, and
  Python's `str.count` misses those). Edits must not overlap one another, across all your mutations.

## Other cells

- If the change alters other ground-truth cells (a total computed from the value, a flag derived from
  it, the same fact stored in another row or table), include those cells with their new values and
  edit the documents for them as well.
- Never change a primary-key or foreign-key column. If the change would need that, decline.
- A cell belongs to at most one mutation.

## Declining

Decline a target, with a short reason, when you can't make a clean change: the documents never give
the value, the change would need a key changed, or the fact is entangled with many other records. A
declined target is far better than a change that leaves the documents and the ground truth
disagreeing.

## proposals.json

```json
{
  "mutations": [
    {
      "targets": ["t001"],
      "summary": "Book 'Measle and the Dragodon': 352 pages -> 288",
      "cells": [{"table": "book", "row": 1, "column": "num_pages", "new": 288}],
      "edits": [{"file": "book.md", "find": "exact text, once in the file", "replace": "new text"}]
    }
  ],
  "declined": [{"target": "t002", "reason": "the documents never give this value"}]
}
```

`row` is the 0-based position of the row in the table file, as given in the task. `new` is the new
value as JSON: a string in quotes, a number or boolean bare. Every target appears in exactly one
mutation's `targets` or in `declined`.

## Checking

Run the mechanical checks after writing, and fix everything they report:

    python -m mutation check <variant> <domain>/<case>

It confirms that every find text occurs once, nothing overlaps, cells exist and keep their type and
format, keys are untouched, and the benchmark's scorer would not count the new value as the old one.
When it passes, an independent model will read your edited documents blind and review every edit;
mutations it can't confirm are dropped.
