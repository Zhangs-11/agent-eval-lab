from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .metrics import Comparison, compare_batches, comparison_to_dict
from .parser import apply_verdicts, discover_jsonl, load_verdicts, parse_trace
from .report import render_html


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent-eval-lab",
        description="Offline comparison of two batches of Codex JSONL trajectories.",
    )
    p.add_argument("batch_a", type=Path, help="Baseline directory or .jsonl file")
    p.add_argument("batch_b", type=Path, help="Candidate directory or .jsonl file")
    p.add_argument("--label-a", default="Batch A", help="Display label for batch A")
    p.add_argument("--label-b", default="Batch B", help="Display label for batch B")
    p.add_argument("-o", "--output", type=Path, default=Path("eval-report.html"), help="HTML report output path")
    p.add_argument("--json-out", type=Path, default=None, help="Optional privacy-safe JSON summary path")
    p.add_argument("--verdicts", type=Path, default=None, help="Combined external verdicts file (CSV/TSV/JSON/JSONL)")
    p.add_argument("--verdicts-a", type=Path, default=None, help="External verdicts file for batch A")
    p.add_argument("--verdicts-b", type=Path, default=None, help="External verdicts file for batch B")
    p.add_argument("--anonymize", action="store_true", help="Anonymize run IDs in reports")
    p.add_argument("--strict", action="store_true", help="Fail on malformed JSONL lines")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def _load_batch(target: Path, strict: bool) -> list:
    items = discover_jsonl(target)
    if not items:
        raise ValueError(f"No .jsonl files found in: {target}")
    return [parse_trace(path, rid, strict=strict) for rid, path in items]


def _print_summary(comp: Comparison, out_path: Path) -> None:
    a, b = comp.a, comp.b
    pct = lambda v: f"{v * 100:.1f}%" if v is not None else "N/A"
    dur = lambda v: f"{v:.1f}s" if v is not None else "N/A"
    tok = lambda v: f"{v:,.0f}" if v is not None else "N/A"
    print(f"Compared {a.label} ({a.run_count} runs) vs {b.label} ({b.run_count} runs)")
    print(f"  Completion rate : {pct(a.completion_rate):>8} -> {pct(b.completion_rate)}")
    print(f"  Tool fail rate  : {pct(a.tool_fail_rate):>8} -> {pct(b.tool_fail_rate)}")
    print(f"  Tool repeat rate: {pct(a.repeat_rate):>8} -> {pct(b.repeat_rate)}")
    print(f"  Median duration : {dur(a.median_duration_s):>8} -> {dur(b.median_duration_s)}")
    print(f"  Median tokens   : {tok(a.median_tokens):>8} -> {tok(b.median_tokens)}")
    print(f"HTML report written to: {out_path}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        runs_a = _load_batch(args.batch_a, args.strict)
        runs_b = _load_batch(args.batch_b, args.strict)

        verdicts_a: dict[str, bool] = {}
        verdicts_b: dict[str, bool] = {}
        if args.verdicts:
            verdicts_a.update(load_verdicts(args.verdicts, {"a", "batch_a", "baseline", args.label_a}))
            verdicts_b.update(load_verdicts(args.verdicts, {"b", "batch_b", "candidate", args.label_b}))
        if args.verdicts_a:
            verdicts_a.update(load_verdicts(args.verdicts_a))
        if args.verdicts_b:
            verdicts_b.update(load_verdicts(args.verdicts_b))
        if verdicts_a:
            apply_verdicts(runs_a, verdicts_a)
        if verdicts_b:
            apply_verdicts(runs_b, verdicts_b)

        comp = compare_batches(args.label_a, runs_a, args.label_b, runs_b, anonymize=args.anonymize)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(render_html(comp), encoding="utf-8")
        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json.dumps(comparison_to_dict(comp), indent=2), encoding="utf-8")
        _print_summary(comp, args.output)
        return 0
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
