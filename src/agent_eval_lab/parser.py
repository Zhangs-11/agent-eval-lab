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


def parse_trace(path: Path, run_id: str, strict: bool = False) -> RunMetrics:
    events = turns = malformed = 0
    min_ts: float | None = None
    max_ts: float | None = None
    explicit_dur = 0.0
    has_explicit_dur = False

    calls: list[dict[str, Any]] = []
    call_index: dict[str, int] = {}
    cum_usage: tuple[int, int, int, int, int] | None = None
    inc_usage = [0, 0, 0, 0, 0]
    has_inc_usage = False

    def record_call(cid: str | None, tool: str, args: Any, failed: bool) -> None:
        sig = _sig(tool, args)
        if cid and cid in call_index:
            rec = calls[call_index[cid]]
            rec["failed"] = rec["failed"] or failed
            if args is not None and not rec["has_args"]:
                rec["sig"] = sig
                rec["has_args"] = True
            return
        idx = len(calls)
        calls.append({"tool": tool, "sig": sig, "failed": failed, "has_args": args is not None})
        if cid:
            call_index[cid] = idx

    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError as exc:
                if strict:
                    raise ValueError(f"{run_id}:{lineno}: invalid JSON") from exc
                malformed += 1
                continue
            if not isinstance(obj, dict):
                malformed += 1
                continue
            events += 1

            ts = _parse_ts(obj.get("timestamp") if "timestamp" in obj else obj.get("ts"))
            if ts is not None:
                min_ts = ts if min_ts is None else min(min_ts, ts)
                max_ts = ts if max_ts is None else max(max_ts, ts)

            dms = _num(obj.get("duration_ms"))
            ds = _num(obj.get("duration_s") if "duration_s" in obj else obj.get("elapsed_seconds"))
            if dms is not None:
                explicit_dur += dms / 1000.0
                has_explicit_dur = True
            elif ds is not None:
                explicit_dur += ds
                has_explicit_dur = True

            etype = str(obj.get("type") or "")
            if etype == "turn_context":
                turns += 1
            elif etype == "response_item":
                p = obj.get("payload")
                if isinstance(p, dict):
                    pt = str(p.get("type") or "")
                    cid = p.get("call_id") or p.get("id")
                    if pt in CALL_TYPES:
                        tool, args = _tool_name_and_args(pt, p)
                        failed = str(p.get("status", "")).lower() in FAIL_STATUSES
                        record_call(str(cid) if cid else None, tool, args, failed)
                    elif pt in OUTPUT_TYPES and cid and str(cid) in call_index:
                        if _output_failed(p.get("output")) or _output_failed(p):
                            calls[call_index[str(cid)]]["failed"] = True
            elif etype == "event_msg":
                p = obj.get("payload")
                if isinstance(p, dict):
                    pt = str(p.get("type") or "")
                    if pt == "token_count" and isinstance(p.get("info"), dict):
                        tu = _extract_usage(p["info"].get("total_token_usage"))
                        lu = _extract_usage(p["info"].get("last_token_usage"))
                        if tu is not None:
                            if cum_usage is None or tu[4] >= cum_usage[4]:
                                cum_usage = tu
                        elif lu is not None:
                            _add_usage(inc_usage, lu)
                            has_inc_usage = True
                    elif pt == "exec_command_end":
                        cid = p.get("call_id") or p.get("id")
                        if cid and str(cid) in call_index and _output_failed(p):
                            calls[call_index[str(cid)]]["failed"] = True
            elif etype in ("item.started", "item.updated", "item.completed"):
                item = obj.get("item")
                if isinstance(item, dict):
                    it = str(item.get("type") or "")
                    if it in EXEC_TOOL_TYPES:
                        tool, args = _tool_name_and_args(it, item)
                        ec = _int(item.get("exit_code"))
                        if ec is not None:
                            failed = ec != 0
                        else:
                            failed = str(item.get("status", "")).lower() in FAIL_STATUSES or bool(item.get("error"))
                        iid = item.get("id")
                        record_call(str(iid) if iid else None, tool, args, failed)
            elif etype in ("turn.completed", "turn.failed"):
                turns += 1
                u = _extract_usage(obj.get("usage"))
                if u is not None:
                    _add_usage(inc_usage, u)
                    has_inc_usage = True
            elif etype in CALL_TYPES:
                cid = obj.get("call_id") or obj.get("id")
                tool, args = _tool_name_and_args(etype, obj)
                failed = str(obj.get("status", "")).lower() in FAIL_STATUSES
                record_call(str(cid) if cid else None, tool, args, failed)
            elif etype in OUTPUT_TYPES:
                cid = obj.get("call_id") or obj.get("id")
                if cid and str(cid) in call_index and (_output_failed(obj.get("output")) or _output_failed(obj)):
                    calls[call_index[str(cid)]]["failed"] = True
            elif "usage" in obj:
                u = _extract_usage(obj.get("usage"))
                if u is not None:
                    _add_usage(inc_usage, u)
                    has_inc_usage = True

    seen: set[str] = set()
    prev_sig: str | None = None
    failures = repeats = consec = 0
    per_tool: dict[str, ToolCounts] = {}
    for c in calls:
        sig = c["sig"]
        is_rep = sig in seen
        seen.add(sig)
        if c["failed"]:
            failures += 1
        if is_rep:
            repeats += 1
        if prev_sig is not None and sig == prev_sig:
            consec += 1
        prev_sig = sig
        tc = per_tool.setdefault(c["tool"], ToolCounts())
        tc.calls += 1
        if c["failed"]:
            tc.failures += 1
        if is_rep:
            tc.repeats += 1

    duration_s: float | None = None
    if min_ts is not None and max_ts is not None and max_ts >= min_ts:
        duration_s = max_ts - min_ts
    elif has_explicit_dur:
        duration_s = explicit_dur

    usage_final = cum_usage if cum_usage is not None else (tuple(inc_usage) if has_inc_usage else None)
    return RunMetrics(
        run_id=run_id,
        events=events,
        turns=turns,
        tool_calls=len(calls),
        tool_failures=failures,
        tool_repeats=repeats,
        consecutive_repeats=consec,
        duration_s=duration_s,
        input_tokens=usage_final[0] if usage_final else None,
        cached_input_tokens=usage_final[1] if usage_final else None,
        output_tokens=usage_final[2] if usage_final else None,
        reasoning_output_tokens=usage_final[3] if usage_final else None,
        total_tokens=usage_final[4] if usage_final else None,
        per_tool=per_tool,
        malformed_lines=malformed,
    )


def _parse_verdict_value(val: Any) -> bool | None:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val) if val in (0, 1) else None
    if isinstance(val, str):
        s = val.strip().lower()
        if s in PASS_VALUES:
            return True
        if s in FAIL_VALUES:
            return False
    return None


def _pick_ci(record: dict[str, Any], keys: tuple[str, ...]) -> Any:
    lowered = {str(k).strip().lower(): v for k, v in record.items()}
    for key in keys:
        if key in lowered and lowered[key] not in (None, ""):
            return lowered[key]
    return None


def _store_verdict(target: dict[str, bool], raw_id: str, passed: bool) -> None:
    clean = raw_id.strip().replace("\\", "/")
    if not clean:
        return
    target[clean] = passed
    if clean.endswith(".jsonl"):
        target[clean[:-6]] = passed


def load_verdicts(path: Path, batch_filter: set[str] | None = None) -> dict[str, bool]:
    suffix = path.suffix.lower()
    records: list[dict[str, Any]] = []
    verdicts: dict[str, bool] = {}

    if suffix in (".csv", ".tsv"):
        delim = "\t" if suffix == ".tsv" else ","
        with path.open("r", encoding="utf-8", newline="") as fh:
            records = list(csv.DictReader(fh, delimiter=delim))
    elif suffix == ".jsonl":
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if s:
                    obj = json.loads(s)
                    if isinstance(obj, dict):
                        records.append(obj)
    else:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            records = [x for x in data if isinstance(x, dict)]
        elif isinstance(data, dict):
            for wrap in ("results", "verdicts", "runs"):
                if isinstance(data.get(wrap), list):
                    records = [x for x in data[wrap] if isinstance(x, dict)]
                    break
            else:
                for k, v in data.items():
                    if isinstance(v, dict):
                        rec = dict(v)
                        rec.setdefault("run_id", k)
                        records.append(rec)
                    else:
                        parsed = _parse_verdict_value(v)
                        if parsed is not None:
                            _store_verdict(verdicts, str(k), parsed)

    allowed = {b.strip().lower() for b in batch_filter} if batch_filter else None
    for rec in records:
        if allowed is not None:
            bval = _pick_ci(rec, BATCH_KEYS)
            if bval is None or str(bval).strip().lower() not in allowed:
                continue
        rid = _pick_ci(rec, ID_KEYS)
        raw_v = _pick_ci(rec, VERDICT_KEYS)
        if rid is None or raw_v is None:
            continue
        parsed = _parse_verdict_value(raw_v)
        if parsed is not None:
            _store_verdict(verdicts, str(rid), parsed)
    return verdicts


def apply_verdicts(runs: list[RunMetrics], verdicts: dict[str, bool]) -> int:
    matched = 0
    for run in runs:
        stem = Path(run.run_id).name
        for candidate in (run.run_id, f"{run.run_id}.jsonl", stem, f"{stem}.jsonl"):
            if candidate in verdicts:
                run.verdict = verdicts[candidate]
                matched += 1
                break
    return matched
