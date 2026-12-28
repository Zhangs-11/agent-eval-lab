# agent-eval-lab

[简体中文](README.md) | [English](README.en.md)

[![CI](https://github.com/Zhangs-11/agent-eval-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/Zhangs-11/agent-eval-lab/actions/workflows/ci.yml)

Zero-dependency, offline Python standard-library CLI for comparing two batches of real Codex JSONL trajectories across tool failure rate, exact/consecutive repeats, wall-clock duration, token usage (including prompt cache hit rate), and external pass/fail verdicts—rendering a self-contained, privacy-safe HTML report with inline SVG charts.

## Key Capabilities

- **Zero external dependencies, 100% offline**: Uses only Python 3.10+ stdlib; generated HTML embeds inline CSS and SVG with zero external requests.
- **Real Codex JSONL support**: Auto-detects Codex rollout logs (`response_item` / `event_msg`) and `codex exec --json` streams (`item.*` / `turn.completed`).
- **Core evaluation metrics**: Tool call count, failure count & failure rate, exact & consecutive retry loops, latency (mean / P50 / P90), and token breakdown (Input / Cached / Output / Reasoning + cache hit rate).
- **External verdict pairing**: Ingests CSV / TSV / JSON / JSONL verdicts to compute completion rate and paired outcome matrices (Improved / Regressed / Both Pass / Both Fail).
- **Privacy by design**: Drops dialogue prompts, reasoning prose, commands, and tool outputs during parsing; detects repeats via canonical argument hashes only; supports `--anonymize` for synthetic run IDs.

## Installation & Usage

```bash
pip install -e .

agent-eval-lab ./runs/baseline ./runs/candidate \
  --label-a Baseline --label-b Candidate \
  --verdicts-a ./verdicts/baseline.csv --verdicts-b ./verdicts/candidate.csv \
  --anonymize --json-out ./summary.json -o ./report.html
```

Or run directly without installation:

```bash
PYTHONPATH=src python3 -m agent_eval_lab ./runs/baseline ./runs/candidate -o ./report.html
```

## Running Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

To also verify against a local real Codex JSONL file, set `LOCAL_TRACE=/path/to/session.jsonl`.

## Limitations

- **Duration telemetry**: `codex exec --json` streams may omit per-event timestamps; runs without timestamps or explicit duration fields report `N/A`.
- **Repeat heuristic**: Exact repeats match identical `(tool, canonical_args)` hashes; back-to-back loops are tracked separately as consecutive repeats.
- **Failure detection**: Relies on structured `exit_code`, `status`, `error`/`is_error`, and standard shell exit-code headers.
- **No semantic grading**: Task completion requires external verdicts and is never inferred from dialogue prose.
