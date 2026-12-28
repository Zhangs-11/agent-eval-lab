from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .metrics import RunMetrics, ToolCounts

FAIL_STATUSES = {"failed", "error", "errored", "timeout", "timed_out", "cancelled", "rejected"}
PASS_VALUES = {"1", "true", "pass", "passed", "ok", "success", "succeeded", "completed", "complete", "yes", "resolved"}
FAIL_VALUES = {"0", "false", "fail", "failed", "error", "incomplete", "no", "unresolved", "timeout"}
ID_KEYS = ("run_id", "task_id", "trace_id", "id", "name", "file", "filename", "session_id")
VERDICT_KEYS = ("passed", "pass", "completed", "complete", "success", "succeeded", "resolved", "status", "verdict", "outcome", "result")
BATCH_KEYS = ("batch", "group", "arm", "variant", "label", "side")
CALL_TYPES = {"function_call", "custom_tool_call", "local_shell_call", "web_search_call"}
OUTPUT_TYPES = {"function_call_output", "custom_tool_call_output", "local_shell_call_output"}
EXEC_TOOL_TYPES = {"command_execution", "mcp_tool_call", "file_change", "web_search", "function_call", "custom_tool_call"}

FRAC_RE = re.compile(r"(\.\d{6})\d+")
EXIT_RE = re.compile(r"(?:^|\n)\s*(?:Exit code|Process exited with code):\s*(-?\d+)", re.IGNORECASE)
ERR_RE = re.compile(
    r"(?:^|\n)\s*(?:error:|execution error:|apply_patch verification failed|tool call failed|command failed|sandbox denied)",
    re.IGNORECASE,
)


def _num(val: Any) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    return None


def _int(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    if isinstance(val, float) and val.is_integer():
        return int(val)
    return None


def _parse_ts(val: Any) -> float | None:
    n = _num(val)
    if n is not None:
        if n > 1e12:
            return n / 1000.0
        return n if n > 1e9 else None
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        s = FRAC_RE.sub(r"\1", s)
        try:
            return datetime.fromisoformat(s).timestamp()
        except ValueError:
            return None
    return None


def _sig(tool: str, args: Any) -> str:
    norm = args
    if isinstance(args, str):
        stripped = args.strip()
        try:
            norm = json.loads(stripped)
        except ValueError:
            norm = stripped
    encoded = json.dumps(norm, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(f"{tool}\0{encoded}".encode("utf-8", "ignore")).hexdigest()[:16]


def _output_failed(output: Any) -> bool:
    if isinstance(output, dict):
        if output.get("is_error") is True:
            return True
        if str(output.get("status", "")).lower() in FAIL_STATUSES:
            return True
        ec = _int(output.get("exit_code"))
        if ec is None and isinstance(output.get("metadata"), dict):
            ec = _int(output["metadata"].get("exit_code"))
        if ec is not None:
            return ec != 0
        if output.get("error"):
            return True
        inner = output.get("output")
        return _output_failed(inner) if isinstance(inner, (str, dict)) else False
    if isinstance(output, str):
        s = output.strip()
        if not s:
            return False
        if s.startswith("{"):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, dict):
                    return _output_failed(parsed)
            except ValueError:
                pass
        match = EXIT_RE.search(s)
        if match:
            return int(match.group(1)) != 0
        return bool(ERR_RE.search(s))
    return False


def _extract_usage(obj: Any) -> tuple[int, int, int, int, int] | None:
    if not isinstance(obj, dict):
        return None
    inp = _int(obj.get("input_tokens"))
    out = _int(obj.get("output_tokens"))
    tot = _int(obj.get("total_tokens"))
    if inp is None and out is None and tot is None:
        return None
    inp_v = inp or 0
    out_v = out or 0
    in_det = obj.get("input_tokens_details") if isinstance(obj.get("input_tokens_details"), dict) else {}
    out_det = obj.get("output_tokens_details") if isinstance(obj.get("output_tokens_details"), dict) else {}
    cached = _int(obj.get("cached_input_tokens"))
    if cached is None:
        cached = _int(in_det.get("cached_tokens")) or 0
    reas = _int(obj.get("reasoning_output_tokens"))
    if reas is None:
        reas = _int(out_det.get("reasoning_tokens")) or 0
    tot_v = tot if tot is not None else (inp_v + out_v)
    return (inp_v, cached, out_v, reas, tot_v)


def _add_usage(base: list[int], delta: tuple[int, int, int, int, int]) -> None:
    for i in range(5):
        base[i] += delta[i]


def _tool_name_and_args(kind: str, item: dict[str, Any]) -> tuple[str, Any]:
    if kind == "mcp_tool_call":
        srv = item.get("server") or "mcp"
        tool = item.get("tool") or item.get("name") or "call"
        return f"mcp:{srv}/{tool}", item.get("arguments")
    name = str(item.get("name") or kind)
    for key in ("arguments", "input", "command", "action", "changes", "query"):
        if key in item and item[key] is not None:
            return name, item[key]
    return name, None


def discover_jsonl(target: Path) -> list[tuple[str, Path]]:
    if target.is_file():
        return [(target.stem, target)]
    if target.is_dir():
        files = sorted(p for p in target.rglob("*.jsonl") if p.is_file())
        return [(p.relative_to(target).with_suffix("").as_posix(), p) for p in files]
    raise FileNotFoundError(f"Input path does not exist: {target}")
