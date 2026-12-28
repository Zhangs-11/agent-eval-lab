from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any


@dataclass
class ToolCounts:
    calls: int = 0
    failures: int = 0
    repeats: int = 0

    @property
    def fail_rate(self) -> float | None:
        return self.failures / self.calls if self.calls else None

    @property
    def repeat_rate(self) -> float | None:
        return self.repeats / self.calls if self.calls else None


@dataclass
class RunMetrics:
    run_id: str
    events: int
    turns: int
    tool_calls: int
    tool_failures: int
    tool_repeats: int
    consecutive_repeats: int
    duration_s: float | None
    input_tokens: int | None
    cached_input_tokens: int | None
    output_tokens: int | None
    reasoning_output_tokens: int | None
    total_tokens: int | None
    per_tool: dict[str, ToolCounts] = field(default_factory=dict)
    malformed_lines: int = 0
    verdict: bool | None = None


@dataclass
class BatchSummary:
    label: str
    runs: list[RunMetrics]
    run_count: int
    total_tools: int
    failed_tools: int
    repeat_tools: int
    consecutive_repeats: int
    tool_fail_rate: float | None
    repeat_rate: float | None
    mean_duration_s: float | None
    median_duration_s: float | None
    p90_duration_s: float | None
    duration_count: int
    total_tokens: int
    total_input: int
    total_cached: int
    total_output: int
    total_reasoning: int
    mean_tokens: float | None
    median_tokens: float | None
    p90_tokens: float | None
    token_count: int
    cache_hit_rate: float | None
    judged_runs: int
    passed_runs: int
    completion_rate: float | None
    malformed_lines: int
    per_tool: dict[str, ToolCounts]


@dataclass
class PairedSummary:
    paired_count: int
    judged_paired: int
    both_pass: int
    both_fail: int
    improved: int
    regressed: int
    rows: list[tuple[str, RunMetrics, RunMetrics]]


@dataclass
class Comparison:
    a: BatchSummary
    b: BatchSummary
    paired: PairedSummary
    generated_at: str
    anonymized: bool = False


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = (len(ordered) - 1) * p
    lo = int(idx)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo)


def summarize_batch(label: str, runs: list[RunMetrics]) -> BatchSummary:
    total_tools = sum(r.tool_calls for r in runs)
    failed_tools = sum(r.tool_failures for r in runs)
    repeat_tools = sum(r.tool_repeats for r in runs)
    consec_repeats = sum(r.consecutive_repeats for r in runs)
    durs = [r.duration_s for r in runs if r.duration_s is not None]
    tok_runs = [r for r in runs if r.total_tokens is not None]
    toks = [float(r.total_tokens) for r in tok_runs if r.total_tokens is not None]
    total_tokens = sum(r.total_tokens or 0 for r in tok_runs)
    total_input = sum(r.input_tokens or 0 for r in tok_runs)
    total_cached = sum(r.cached_input_tokens or 0 for r in tok_runs)
    total_output = sum(r.output_tokens or 0 for r in tok_runs)
    total_reasoning = sum(r.reasoning_output_tokens or 0 for r in tok_runs)
    judged = [r for r in runs if r.verdict is not None]
    passed = sum(1 for r in judged if r.verdict is True)

    merged_tools: dict[str, ToolCounts] = {}
    for run in runs:
        for name, tc in run.per_tool.items():
            agg = merged_tools.setdefault(name, ToolCounts())
            agg.calls += tc.calls
            agg.failures += tc.failures
            agg.repeats += tc.repeats

    return BatchSummary(
        label=label,
        runs=runs,
        run_count=len(runs),
        total_tools=total_tools,
        failed_tools=failed_tools,
        repeat_tools=repeat_tools,
        consecutive_repeats=consec_repeats,
        tool_fail_rate=(failed_tools / total_tools) if total_tools else None,
        repeat_rate=(repeat_tools / total_tools) if total_tools else None,
        mean_duration_s=(sum(durs) / len(durs)) if durs else None,
        median_duration_s=percentile(durs, 0.5),
        p90_duration_s=percentile(durs, 0.9),
        duration_count=len(durs),
        total_tokens=total_tokens,
        total_input=total_input,
        total_cached=total_cached,
        total_output=total_output,
        total_reasoning=total_reasoning,
        mean_tokens=(sum(toks) / len(toks)) if toks else None,
        median_tokens=percentile(toks, 0.5),
        p90_tokens=percentile(toks, 0.9),
        token_count=len(toks),
        cache_hit_rate=(total_cached / total_input) if total_input else None,
        judged_runs=len(judged),
        passed_runs=passed,
        completion_rate=(passed / len(judged)) if judged else None,
        malformed_lines=sum(r.malformed_lines for r in runs),
        per_tool=merged_tools,
    )


def compare_batches(
    label_a: str,
    runs_a: list[RunMetrics],
    label_b: str,
    runs_b: list[RunMetrics],
    anonymize: bool = False,
) -> Comparison:
    map_a = {r.run_id: r for r in runs_a}
    map_b = {r.run_id: r for r in runs_b}
    common_raw = sorted(set(map_a) & set(map_b))

    if anonymize:
        id_map_a: dict[str, str] = {}
        id_map_b: dict[str, str] = {}
        for i, rid in enumerate(common_raw, 1):
            alias = f"pair-{i:03d}"
            id_map_a[rid] = alias
            id_map_b[rid] = alias
        for i, rid in enumerate(sorted(set(map_a) - set(common_raw)), 1):
            id_map_a[rid] = f"a-{i:03d}"
        for i, rid in enumerate(sorted(set(map_b) - set(common_raw)), 1):
            id_map_b[rid] = f"b-{i:03d}"
        runs_a = [replace(r, run_id=id_map_a[r.run_id]) for r in runs_a]
        runs_b = [replace(r, run_id=id_map_b[r.run_id]) for r in runs_b]
        map_a = {r.run_id: r for r in runs_a}
        map_b = {r.run_id: r for r in runs_b}
        common = sorted(set(map_a) & set(map_b))
    else:
        common = common_raw

    rows: list[tuple[str, RunMetrics, RunMetrics]] = []
    both_pass = both_fail = improved = regressed = judged_paired = 0
    for rid in common:
        ra, rb = map_a[rid], map_b[rid]
        rows.append((rid, ra, rb))
        if ra.verdict is not None and rb.verdict is not None:
            judged_paired += 1
            if ra.verdict and rb.verdict:
                both_pass += 1
            elif not ra.verdict and not rb.verdict:
                both_fail += 1
            elif not ra.verdict and rb.verdict:
                improved += 1
            else:
                regressed += 1

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return Comparison(
        a=summarize_batch(label_a, runs_a),
        b=summarize_batch(label_b, runs_b),
        paired=PairedSummary(
            paired_count=len(rows),
            judged_paired=judged_paired,
            both_pass=both_pass,
            both_fail=both_fail,
            improved=improved,
            regressed=regressed,
            rows=rows,
        ),
        generated_at=now,
        anonymized=anonymize,
    )


def _batch_dict(s: BatchSummary) -> dict[str, Any]:
    return {
        "label": s.label,
        "run_count": s.run_count,
        "total_tools": s.total_tools,
        "failed_tools": s.failed_tools,
        "tool_fail_rate": s.tool_fail_rate,
        "repeat_tools": s.repeat_tools,
        "repeat_rate": s.repeat_rate,
        "consecutive_repeats": s.consecutive_repeats,
        "duration_count": s.duration_count,
        "mean_duration_s": s.mean_duration_s,
        "median_duration_s": s.median_duration_s,
        "p90_duration_s": s.p90_duration_s,
        "token_count": s.token_count,
        "total_tokens": s.total_tokens,
        "total_input": s.total_input,
        "total_cached": s.total_cached,
        "total_output": s.total_output,
        "total_reasoning": s.total_reasoning,
        "mean_tokens": s.mean_tokens,
        "median_tokens": s.median_tokens,
        "p90_tokens": s.p90_tokens,
        "cache_hit_rate": s.cache_hit_rate,
        "judged_runs": s.judged_runs,
        "passed_runs": s.passed_runs,
        "completion_rate": s.completion_rate,
        "malformed_lines": s.malformed_lines,
        "per_tool": {
            k: {"calls": v.calls, "failures": v.failures, "repeats": v.repeats}
            for k, v in sorted(s.per_tool.items())
        },
        "runs": [
            {
                "run_id": r.run_id,
                "events": r.events,
                "turns": r.turns,
                "tool_calls": r.tool_calls,
                "tool_failures": r.tool_failures,
                "tool_repeats": r.tool_repeats,
                "consecutive_repeats": r.consecutive_repeats,
                "duration_s": r.duration_s,
                "total_tokens": r.total_tokens,
                "verdict": r.verdict,
            }
            for r in s.runs
        ],
    }


def comparison_to_dict(comp: Comparison) -> dict[str, Any]:
    return {
        "generated_at": comp.generated_at,
        "anonymized": comp.anonymized,
        "privacy": "telemetry_only_no_dialogue",
        "batch_a": _batch_dict(comp.a),
        "batch_b": _batch_dict(comp.b),
        "paired": {
            "paired_count": comp.paired.paired_count,
            "judged_paired": comp.paired.judged_paired,
            "both_pass": comp.paired.both_pass,
            "both_fail": comp.paired.both_fail,
            "improved": comp.paired.improved,
            "regressed": comp.paired.regressed,
        },
    }
