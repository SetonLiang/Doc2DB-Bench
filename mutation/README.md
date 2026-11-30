# Mutated variants of the dataset

`dataset-variants/<variant>/` holds copies of `dataset/` in which some facts were changed, in the
documents and the ground truth together. A system that reads the documents should get the new
values; one that relies on memory of the original data, or on the original documents, gets them
wrong. Evaluating a model on the original and on each variant shows how sensitive it is to such
changes.

Each variant has the same layout as `dataset/`, so every evaluation script runs on it unchanged.

## Running the variants

Run a model on the original dataset and on each variant with the same settings, keeping each run's
output in its own folder. From `evaluation/` (see [evaluation/README.md](../evaluation/README.md)
for the scripts and their options):

```bash
MODEL=gpt-4o
for DATA in dataset dataset-variants/variant-1 dataset-variants/variant-2 dataset-variants/variant-3; do
    OUT=../outputs/llm-$(basename $DATA)
    python llm_evaluate_cascade.py --eval-mode pipeline --model $MODEL \
        --dataset-dir ../$DATA --output-dir $OUT
    python test_dataset_evaluate.py --evaluate-only --model $MODEL \
        --dataset-dir ../$DATA --output-dir $OUT
done
```

Give the extraction and the scorer the same `--dataset-dir`: the scorer must compare against the
variant's ground truth, not the original's. Any other method (`docetl_evaluate.py`,
`langchain_evaluate.py`, `langextract_evaluate.py`, or your own system) works the same way: point
it at a variant's folder, then score its outputs against that folder.

Then average each run over the 42 cases and compare (`leaderboard.py` counts a missing or failed
case as 0):

```bash
python - <<'PY'
from pathlib import Path
from leaderboard import case_scores, mean_scores

model = "gpt-4o"
for data in ["dataset", "dataset-variants/variant-1", "dataset-variants/variant-2", "dataset-variants/variant-3"]:
    rows = case_scores(model, mode="only", eval_mode="pipeline",
                       output_dir=Path("../outputs") / f"llm-{Path(data).name}", dataset_dir=Path("..") / data)
    scores = mean_scores(rows)
    print(f"{data:28} cell_f1={scores['cell_f1']:.3f}  entity_f1={scores['entity_f1']:.3f}  "
          f"relation_f1={scores['relation_f1']:.3f}")
PY
```

`mode="only"` is the cascade baseline's file naming; backend runs of `test_dataset_evaluate.py` use
`single` or `multi`. Pass the `eval_mode` the run used (`pipeline`, `pipeline-oracle` or `oracle`).

Model output varies from run to run, so run the original dataset at least twice. A variant's drop
means something only if it is larger than the gap between two runs of the original.

To see what a model did with the changed values, read the case's `mutations.json`: each kept
mutation lists its cells as `table`, `row` (the 0-based position in that table's file),
`primary_key`, `column`, `old` and `new`. Look those cells up in the model's extracted tables. A
model that outputs `old` on a variant is answering from the original data, not from the documents
it was given.

## What a variant changes

For each case and variant, a seeded sample of about 10% of the cells that hold a value and are not
keys is targeted. For each target, the new value is chosen and the documents edited so they state
it, in every place and form the documents gave the old one: other formats, units, arithmetic and
rules from which it was derived, distractors, repeated mentions. A change keeps the original's
difficulty (a value derived by arithmetic is still derived by arithmetic) and may change other
cells that depend on the value. Primary and foreign keys never change, so row identities and links
are the original's. A target that can't be changed cleanly is declined.

Each case's `mutations.json` records every kept mutation (its cells, old and new values, the exact
document edits, and how it was validated), every rejected mutation with the reason, and every
declined target.

## What the three variants hold

Each variant targeted 2,686 cells across the 42 cases.

| | variant-1 | variant-2 | variant-3 |
|---|---|---|---|
| mutations kept | 1,832 | 1,918 | 1,903 |
| ground-truth cells changed | 2,050 | 2,130 | 2,185 |
| mutations rejected by validation | 240 | 248 | 259 |
| targets declined | 507 | 428 | 407 |

Of the 6,365 changed cells in kept mutations, the blind reading confirmed 6,107 and could not read
258 from either version of the documents (unverified).

Most declined targets could not be changed cleanly: a rule that also sets other records' values
determines them, the documents never give them, or the value names the record throughout the documents.

## How mutations are made and checked

1. `python -m mutation tasks --variants variant-1 variant-2 variant-3` writes the targets for each
   case and variant to `outputs/mutation-work/<variant>/<domain>/<case>/task.json`.
2. A Claude Code subagent per case and variant writes `proposals.json` beside it, following
   [INSTRUCTIONS.md](INSTRUCTIONS.md), and runs `python -m mutation check <variant> <case>` until it
   passes. The mechanical checks (`apply.py`): each edit's find text occurs exactly once in its
   document, no edits overlap, no two mutations change the same cell, keys are untouched, a new value
   keeps the old one's type and format, and the benchmark's scorer does not count the new value as a
   match for the old one.
3. `python -m mutation build <variant> <case>...` validates the mutations with Codex (`codex exec`,
   read-only, in a folder holding only the files given to it) and writes the variant (`validate.py`):
   - **Blind reading.** Codex fills in every changed cell from the mutated documents, without being
     told anything changed, and again from the original documents as a control. A mutation is
     rejected if a cell still reads as the old value, or reads correctly from the original but not
     as the new value from the mutated documents. A cell Codex can't read from either is recorded as
     unverified.
   - **Edit review.** Codex sees each edit before and after in context, with any place the old value
     is still written, searches the mutated documents for anything else supporting the old value,
     and approves or rejects the change.

   After rejected mutations are dropped, the blind reading is repeated until no more fail.

`tests/test_variants.py` replays every `mutations.json` on `dataset/` and requires the result to
equal the variant exactly, so a later fix to `dataset/` that touches a mutated cell or edited text
shows up as a failing test: rebuild the affected variant cases.

`python -m mutation status` shows progress and per-variant counts.
