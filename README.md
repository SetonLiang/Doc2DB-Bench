<img src="assets/logo2-title.png" alt="Doc2DB-Bench" width="120" align="left"><div align="center"><h1>Beyond Tables: Doc2DB-Bench for Relationally Faithful Document-to-Database Construction</h1></div>


<div align="center">

[![arXiv](https://img.shields.io/badge/arXiv-2608.08459-red)](https://arxiv.org/abs/2608.08459)
[![Dataset](https://img.shields.io/badge/Dataset-203%20Documents-green)](./dataset)
[![Python](https://img.shields.io/badge/Python-3.11.10-3776AB.svg?style=flat)](https://www.python.org/downloads/release/python-31110/)

</div>

## 👀Overview

$\color{#2F5F8F}\mathbf{Doc2DB{-}Bench}$ is a benchmark for evaluating **document-to-database construction** rather than flat document-to-table extraction. It targets realistic settings where long documents must be converted into normalized relational databases with entity identities, keys, cross-table links, and integrity constraints.

The benchmark is built with a controllable **DB2Doc reverse-synthesis** pipeline grounded in real relational databases, and it is organized by a two-pillar capability taxonomy covering both **intra-table extraction** and **inter-table relational reasoning**. The current release contains **203 long-document instances** across **42 schemas** and **7 domains**, with **110 entity tables**, **122 relationship tables**, **7,530 rows**, and **42,292 cells**. Two of the cases, `medical/case2` and `medical/case3`, share one database (the same schema and ground truth) rendered in two different document styles, so the 42 cases cover 41 distinct databases; the table, row and cell counts include both.

<p align="center">
  <img src="assets/dataset.png" alt="Dataset statistics across domains and schemas." />
</p>

### ❓Why Doc2DB-Bench

Most existing document extraction benchmarks stop at a single flattened table. That is insufficient for downstream systems that need:

- normalized schemas instead of denormalized records
- stable entity identities and keys
- relation tables and foreign-key alignment
- global consistency across multiple tables
- database-level validation rather than isolated cell matching

Doc2DB-Bench is designed to measure exactly those requirements.

### ✨Benchmark Highlights

- **Beyond single-table extraction**: evaluates full relational database reconstruction.
- **Fine-grained capability design**: separates local value extraction from cross-table reasoning.
- **Controllable synthesis**: generates benchmark instances from real databases while controlling capability coverage.
- **Database-level evaluation**: measures entity integrity and relational fidelity together.
- **Authenticity checks**: synthesized documents are validated against real-world references for realism.

<p align="center">
  <img src="assets/comparison.png" alt="Comparison with prior benchmarks." />
</p>

## 📰News

`[2026-07-28]` 🔥The code and benchmark are releasing. If you encounter any issues, please feel free to contact us.

## 🧱Capability Taxonomy

<p align="center">
  <img src="assets/taxonomy.png" alt="Doc2DB-Bench capability taxonomy." />
</p>

Doc2DB-Bench is organized around two top-level capability pillars.

### 1. Intra-Table Capabilities

These cover cell-level extraction and transformation within a table, including value normalization, semantic alignment, inference, disambiguation, and factual faithfulness.

### 2. Inter-Table Capabilities

These cover database-specific reasoning across tables, including:

- identity resolution
- relationship linking
- multi-hop composition
- dynamic change reasoning
- integrity constraint preservation

This split is central to both dataset construction and evaluation.

## 🏗️DB2Doc Reverse-Synthesis Pipeline

<p align="center">
  <img src="assets/framework.png" alt="Overview of the benchmark construction framework." />
</p>

The benchmark instances are generated from real databases through a controllable reverse pipeline. At a high level, the process is:

1. assign capabilities to schema fields and relations
2. collect or refine supporting evidence
3. serialize evidence into document writing units
4. generate long-form documents
5. validate the generated documents against the source database

This pipeline is implemented in [`data_construction/`](./data_construction/), where the codebase provides preprocessing, synthesis, validation, OCR utilities, and runtime configuration.



## 🏆Leaderboard

<p align="center">
  <img src="assets/leaderboard.png" alt="Overall benchmark results across evaluated models." />
</p>


The paper evaluates a range of proprietary and open-source LLMs on Doc2DB-Bench.

**Which protocol these numbers use.** The leaderboard is produced by [`evaluation/result.ipynb`](./evaluation/result.ipynb), which averages `pipeline-oracle` runs of the cascade baseline. In that mode, the model is shown the ground-truth entity tables (identifiers included) while it extracts the relationship tables. To evaluate your own system, use `pipeline` mode, which reads only the documents and the schema. The scorer accepts any consistent numbering for identifiers the documents never state, so a system doesn't need to guess the original IDs ([how identifiers are scored](./evaluation/README.md#how-identifiers-are-scored)). The published leaderboard used `pipeline-oracle` and scored identifiers literally, so its numbers are not directly comparable. See [evaluation modes](./evaluation/README.md#evaluation-modes).

### Main findings

- **GPT-5.4** achieves the best overall F1 and the best LLM-based consistency score reported in the paper.
- **Claude-opus-4-6** shows the strongest entity-level F1.
- **GPT-5.4** also achieves the best relation-level F1, indicating stronger global alignment and relational reasoning.
- Proprietary reasoning-oriented models consistently outperform smaller or less reasoning-focused open models on this benchmark.

> The core takeaway is that **relational reasoning remains the main bottleneck**: relation extraction is substantially harder than entity extraction, even when entity tables are provided under oracle settings.


<p align="center">
  <img src="assets/capability.png" alt="Fine-grained capability-level performance breakdown." />
</p>

### Capability Findings

- Capability-annotated documents are consistently harder than unlabeled ones, especially at the entity level.
- **GPT-5.4** performs best across the fine-grained capability categories.
- Implicit evidence aggregation and multi-step structural reasoning create the largest gaps between strong and weak models.
- Integrity-constraint verification remains weak across models, especially for referential integrity and mutual exclusion.


## 🗂️Repository Structure

```text
Doc2DB-Bench/
├── README.md
├── app.py
├── assets/
├── dataset/
├── dataset-variants/
├── llm/
├── mutation/
├── data_construction/
│   ├── README.md
│   ├── README_ZH.md
│   ├── run_demo.py
│   ├── ocr.py
│   └── src/
└── evaluation/
    ├── README.md
    ├── README_ZH.md
    ├── test_dataset_evaluate.py
    ├── llm_evaluate_cascade.py
    ├── docetl_evaluate.py
    ├── langchain_evaluate.py
    └── langextract_evaluate.py
```

`app.py` is a Streamlit interface for alternative document-generation strategies whose code (`data_construction/src/baseline/`) is not included in this release, so it stops with a message at start-up.

## 🧩What Each Module Does

1. [`data_construction/`](./data_construction/): Implements the benchmark construction pipeline:

- preprocess Spider / BIRD databases
- assign capability labels
- refine evidence
- serialize writing tasks
- generate long-form documents
- validate document-to-database faithfulness
- run OCR for reference documents

See [`data_construction/README.md`](./data_construction/README.md) for the detailed pipeline, configuration, supported input formats, and scripts.

2. [`evaluation/`](./evaluation/): Implements structured extraction baselines and evaluation:

- run extraction baselines
- score outputs against ground-truth database tables
- produce fine-grained analysis notebooks

See [`evaluation/README.md`](./evaluation/README.md) for baseline usage, metric definitions, output files, and notebook-based analysis.

3. [`mutation/`](./mutation/): Makes the mutated variants in [`dataset-variants/`](./dataset-variants/): copies of `dataset/` in which some facts were changed in the documents and the ground truth together, to measure how sensitive a system is to such changes. Every evaluation script runs on a variant through `--dataset-dir`. See [`mutation/README.md`](./mutation/README.md) for how the mutations were written and validated.

## 🚀Getting Started

If you want to work from the benchmark implementation, the practical entry points are:

1. read [`data_construction/README.md`](./data_construction/README.md) to understand the DB2Doc synthesis pipeline
2. read [`evaluation/README.md`](./evaluation/README.md) to understand the extraction baselines and evaluation workflow

### Running the tests

```
pip install -r requirements-dev.txt
pytest            # fast suite, a few seconds, no API keys
pytest -m slow    # also scores the ground truth of all 42 cases against itself (~4 min)
```

A bug fix starts with a failing test in `tests/`.

## 🤝Acknowledgement

We thank the teams behind [Spider](https://yale-lily.github.io/spider) and [BIRD](https://bird-bench.github.io/) for providing the source datasets used in this work.

## 📝Citation

If you find this repository useful, please cite:

```bibtex
@article{liang2026beyond,
  title={Beyond Tables: Doc2DB-Bench for Relationally Faithful Document-to-Database Construction},
  author={Liang, Zhuowen and Zhang, Zhengxuan and Wang, Jiayang and Chen, Jiazhuo and Tang, Nan},
  journal={arXiv preprint arXiv:2608.08459},
  year={2026}
}
```


<!-- ## Paper and Assets -->
<!-- - Paper PDF: [`doc2db-bench.pdf`](./doc2db-bench.pdf) -->
<!-- - OpenReview: <https://openreview.net/forum?id=faECRsdRav> -->
<!-- - arXiv: <https://arxiv.org/abs/2603.29232> -->
<!-- - Model: <https://huggingface.co/SetonLiang2/LiteCoST/> -->
