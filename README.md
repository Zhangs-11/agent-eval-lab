# agent-eval-lab

[简体中文](README.md) | [English](README.en.md)

[![CI](https://github.com/Zhangs-11/agent-eval-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/Zhangs-11/agent-eval-lab/actions/workflows/ci.yml)

纯 Python 标准库离线评测对比工具，用于批量对比两批真实 Codex JSONL 运行轨迹的工具失败率、重复调用、耗时、Token 消耗与外部判定完成率，并生成自包含、不含任何对话内容的 HTML 对比报告。

## 核心能力

- **零外部依赖、完全离线**：仅使用 Python 3.10+ 标准库，生成的 HTML 内联 CSS 与 SVG 图表，不引用外部字体、脚本或图片。
- **兼容真实 Codex JSONL 轨迹**：自动识别 Codex 会话滚动日志（`response_item` / `event_msg`）与 `codex exec --json` 事件流（`item.*` / `turn.completed`）。
- **核心评测指标**：工具调用总数、失败次数与失败率、精确重复与连续重试次数、运行耗时（均值 / P50 / P90）、Token 分项统计（Input / Cached / Output / Reasoning 与缓存命中率）。
- **外部判定完成率**：支持读取 JSON / JSONL / CSV / TSV 外部评测结果，计算完成率及同任务 ID 配对矩阵（Improved / Regressed / Both Pass / Both Fail）。
- **隐私安全报告**：解析阶段即丢弃对话正文、提示词、推理文本、命令内容与输出文本，仅以参数哈希判定重复调用，HTML 与 JSON 报告中不包含对话内容与本机绝对路径；可选 `--anonymize` 进一步匿名化运行 ID。

## 安装与运行

```bash
pip install -e .
agent-eval-lab ./runs/baseline ./runs/candidate \
  --label-a Baseline --label-b Candidate \
  --verdicts-a ./verdicts/baseline.csv --verdicts-b ./verdicts/candidate.csv \
  -o ./report.html --json-out ./summary.json
```

也可不安装直接以模块运行：

```bash
PYTHONPATH=src python3 -m agent_eval_lab ./runs/baseline ./runs/candidate -o ./report.html
```

运行测试前，用 `export LOCAL_TRACE=/path/to/session.jsonl` 指定一份本地会话。未设置时测试会跳过。报告和导出的正文可能含有个人信息，请保留在本机并人工检查。

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## 外部判定文件格式

支持分别传入 `--verdicts-a` / `--verdicts-b`，或通过 `--verdicts` 传入包含 `batch` 字段（匹配 `a`/`b` 或对应标签名）的合并文件：

- **CSV / TSV**：需包含 ID 列（`run_id` / `task_id` / `id` / `file` 等）与结果列（`passed` / `status` / `verdict` / `success` 等）。
- **JSON**：支持 `{id: true/false}`、`{id: {"passed": true}}` 或记录数组 `[{"task_id": "...", "passed": true}]`。
- **JSONL**：每行一条与 JSON 记录数组相同结构的对象。

---

## English Overview

`agent-eval-lab` is a zero-dependency, offline Python standard-library CLI that compares two batches of real Codex JSONL trajectories across tool failures, exact/consecutive tool repeats, wall-clock duration, token usage (including cache hit rate), and optional external pass/fail verdicts. It outputs a self-contained HTML comparison report with inline SVG charts and strictly excludes conversation text, prompts, commands, tool outputs, and host paths.

## English Usage

```bash
pip install -e .

# Compare two directories (or single .jsonl files)
agent-eval-lab ./runs/baseline ./runs/candidate -o ./report.html

# Include external verdicts, JSON export, and anonymized run IDs
agent-eval-lab ./runs/baseline ./runs/candidate \
  --label-a Baseline --label-b Candidate \
  --verdicts ./verdicts.csv \
  --anonymize --json-out ./summary.json -o ./report.html
```

Key options:
- `--label-a`, `--label-b`: Display names for each batch (default: `Batch A`, `Batch B`).
- `--verdicts`: Combined CSV/TSV/JSON/JSONL verdict file containing a `batch` column (`a`/`b` or batch label).
- `--verdicts-a`, `--verdicts-b`: Per-batch verdict files.
- `--anonymize`: Replace run IDs with synthetic identifiers (`pair-001`, `a-001`, `b-001`) after pairing and verdict matching.
- `--strict`: Fail immediately if any JSONL line cannot be parsed.

## Limitations

- **Duration telemetry**: `codex exec --json` streams may omit per-event timestamps; runs without timestamps or explicit duration fields are reported as `N/A` rather than estimated.
- **Repeat heuristic**: Exact repeats match identical `(tool, canonical_args)` hashes within a run; intentional re-checks (such as re-running a test suite after an edit) count toward total repeats, while back-to-back loops are separately tracked as consecutive repeats.
- **Failure detection**: Relies on structured `exit_code`, `status`, `error`/`is_error` fields, and standard Codex shell exit-code headers; custom tools returning non-standard prose errors without error metadata may not be flagged.
- **No semantic grading**: Task completion is never inferred from dialogue text and requires external verdicts.
