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
