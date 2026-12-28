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
