from __future__ import annotations

import html

from .metrics import BatchSummary, Comparison, ToolCounts

CSS = """
:root{--bg:#f8fafc;--card:#ffffff;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;
--a:#64748b;--b:#2563eb;--good-bg:#dcfce7;--good:#166534;--bad-bg:#fee2e2;--bad:#991b1b;
--neu-bg:#f1f5f9;--neu:#475569;--radius:14px}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;font-variant-numeric:tabular-nums}
.hero{background:linear-gradient(135deg,#0f172a 0%,#1e293b 65%,#1e3a5f 100%);color:#f8fafc;padding:28px 24px 24px}
.wrap{max-width:1140px;margin:0 auto}
.hero-top{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px}
.hero h1{margin:0;font-size:22px;letter-spacing:-.02em}
.hero p{margin:6px 0 0;color:#cbd5e1;font-size:13px}
.badge{display:inline-flex;align-items:center;gap:6px;background:rgba(16,185,129,.18);border:1px solid rgba(52,211,153,.4);color:#a7f3d0;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:600}
main{padding:22px 24px 40px}
.grid{display:grid;gap:14px}
.kpis{grid-template-columns:repeat(auto-fit,minmax(175px,1fr));margin-bottom:18px}
.two{grid-template-columns:repeat(auto-fit,minmax(340px,1fr));margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--radius);padding:16px 18px;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.card h2{margin:0 0 12px;font-size:14px;color:var(--ink);letter-spacing:-.01em}
.kpi-title{font-size:12px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.03em}
.kpi-vals{display:flex;align-items:baseline;justify-content:space-between;margin:8px 0 6px;gap:8px}
.kpi-main{font-size:22px;font-weight:700;color:var(--b)}
.kpi-base{font-size:12px;color:var(--muted)}
.kpi-sub{font-size:12px;color:var(--muted);margin-top:6px}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700}
.pill.good{background:var(--good-bg);color:var(--good)}
.pill.bad{background:var(--bad-bg);color:var(--bad)}
.pill.neu{background:var(--neu-bg);color:var(--neu)}
.matrix{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}
.cell{border:1px solid var(--line);border-radius:10px;padding:12px;text-align:center;background:#fcfdff}
.cell strong{display:block;font-size:22px;margin-bottom:2px}
.cell.imp{border-color:#86efac;background:#f0fdf4;color:var(--good)}
.cell.reg{border-color:#fca5a5;background:#fef2f2;color:var(--bad)}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
th{font-size:11px;text-transform:uppercase;letter-spacing:.03em;color:var(--muted);background:#f8fafc}
tbody tr:hover{background:#f8fafc}
.tbl-wrap{overflow-x:auto}
.section{margin-bottom:18px}
footer{color:var(--muted);font-size:12px;text-align:center;padding-top:8px}
"""


def _esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def _fmt_pct(val: float | None) -> str:
    return f"{val * 100:.1f}%" if val is not None else "N/A"


def _fmt_dur(val: float | None) -> str:
    if val is None:
        return "N/A"
    if val < 60:
        return f"{val:.1f}s"
    return f"{int(val // 60)}m {val % 60:.0f}s"


def _fmt_tok(val: float | int | None) -> str:
    if val is None:
        return "N/A"
    v = float(val)
    if v >= 1_000_000:
        return f"{v / 1_000_000:.2f}M"
    if v >= 1_000:
        return f"{v / 1_000:.1f}k"
    return f"{v:.0f}"


def _delta_pill(a: float | None, b: float | None, higher_better: bool, is_rate: bool = False) -> str:
    if a is None or b is None:
        return '<span class="pill neu">N/A</span>'
    diff = b - a
    if abs(diff) < 1e-9:
        return '<span class="pill neu">0</span>'
    good = (diff > 0) if higher_better else (diff < 0)
    cls = "good" if good else "bad"
    if is_rate:
        txt = f"{diff * 100:+.1f} pp"
    elif a > 0:
        txt = f"{(diff / a) * 100:+.1f}%"
    else:
        txt = f"{diff:+.1f}"
    return f'<span class="pill {cls}">{_esc(txt)}</span>'


def _kpi_card(title: str, va: str, vb: str, pill: str, sub: str) -> str:
    return (
        f'<div class="card"><div class="kpi-title">{_esc(title)}</div>'
        f'<div class="kpi-vals"><span class="kpi-main">{_esc(vb)}</span>{pill}</div>'
        f'<div class="kpi-base">A: {_esc(va)}</div>'
        f'<div class="kpi-sub">{_esc(sub)}</div></div>'
    )


def _svg_compare(a: BatchSummary, b: BatchSummary) -> str:
    rows = [
        ("Completion", a.completion_rate, b.completion_rate, _fmt_pct),
        ("Tool Fail %", a.tool_fail_rate, b.tool_fail_rate, _fmt_pct),
        ("Repeat %", a.repeat_rate, b.repeat_rate, _fmt_pct),
        ("Median Dur", a.median_duration_s, b.median_duration_s, _fmt_dur),
        ("Median Tok", a.median_tokens, b.median_tokens, _fmt_tok),
    ]
    parts = [
        '<svg viewBox="0 0 560 220" width="100%" role="img" aria-label="Metric Comparison">',
        f'<rect x="115" y="4" width="10" height="10" rx="2" fill="#64748b"/>'
        f'<text x="130" y="13" font-size="11" fill="#475569">{_esc(a.label[:18])}</text>'
        f'<rect x="265" y="4" width="10" height="10" rx="2" fill="#2563eb"/>'
        f'<text x="280" y="13" font-size="11" fill="#1e3a8a">{_esc(b.label[:18])}</text>',
    ]
    for i, (name, va, vb, fmt) in enumerate(rows):
        y = 28 + i * 38
        scale = max(va or 0.0, vb or 0.0, 1e-9)
        wa = (va / scale) * 320.0 if va is not None else 0.0
        wb = (vb / scale) * 320.0 if vb is not None else 0.0
        parts.append(f'<text x="4" y="{y + 16}" font-size="12" fill="#334155" font-weight="600">{_esc(name)}</text>')
        parts.append(f'<rect x="115" y="{y}" width="320" height="11" rx="3" fill="#f1f5f9"/>')
        parts.append(f'<rect x="115" y="{y}" width="{wa:.1f}" height="11" rx="3" fill="#64748b"/>')
        parts.append(f'<rect x="115" y="{y + 14}" width="320" height="11" rx="3" fill="#f1f5f9"/>')
        parts.append(f'<rect x="115" y="{y + 14}" width="{wb:.1f}" height="11" rx="3" fill="#2563eb"/>')
        parts.append(f'<text x="444" y="{y + 10}" font-size="11" fill="#64748b">{_esc(fmt(va))}</text>')
        parts.append(f'<text x="444" y="{y + 24}" font-size="11" fill="#1d4ed8" font-weight="600">{_esc(fmt(vb))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _svg_tokens(a: BatchSummary, b: BatchSummary) -> str:
    segs = [
        ("Cached In", "#0ea5e9"),
        ("Uncached In", "#3b82f6"),
        ("Reasoning Out", "#8b5cf6"),
        ("Other Out", "#10b981"),
    ]

    def split(s: BatchSummary) -> list[int]:
        cached = max(0, min(s.total_cached, s.total_input))
        uncached = max(0, s.total_input - cached)
        reas = max(0, min(s.total_reasoning, s.total_output))
        other = max(0, s.total_output - reas)
        return [cached, uncached, reas, other]

    va, vb = split(a), split(b)
    scale = max(sum(va), sum(vb), 1)
    parts = ['<svg viewBox="0 0 560 165" width="100%" role="img" aria-label="Token Breakdown">']
    for row_idx, (summary, vals) in enumerate(((a, va), (b, vb))):
        y = 24 + row_idx * 52
        parts.append(f'<text x="4" y="{y + 17}" font-size="12" fill="#334155" font-weight="600">{_esc(summary.label[:14])}</text>')
        parts.append(f'<rect x="115" y="{y}" width="350" height="24" rx="5" fill="#f1f5f9"/>')
        x = 115.0
        for val, (_, color) in zip(vals, segs):
            w = (val / scale) * 350.0
            if w > 0.4:
                parts.append(f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="24" fill="{color}"/>')
                x += w
        parts.append(f'<text x="474" y="{y + 17}" font-size="12" fill="#0f172a" font-weight="600">{_esc(_fmt_tok(summary.total_tokens))}</text>')
    lx = 16
    for name, color in segs:
        parts.append(f'<rect x="{lx}" y="136" width="10" height="10" rx="2" fill="{color}"/>')
        parts.append(f'<text x="{lx + 15}" y="145" font-size="11" fill="#475569">{_esc(name)}</text>')
        lx += 132
    parts.append("</svg>")
    return "".join(parts)


def _tool_table(a: BatchSummary, b: BatchSummary) -> str:
    tools = sorted(
        set(a.per_tool) | set(b.per_tool),
        key=lambda t: (a.per_tool.get(t, ToolCounts()).calls + b.per_tool.get(t, ToolCounts()).calls),
        reverse=True,
    )
    if not tools:
        return '<p class="kpi-sub">No tool calls recorded in either batch.</p>'
    body = []
    for name in tools:
        ta = a.per_tool.get(name, ToolCounts())
        tb = b.per_tool.get(name, ToolCounts())
        body.append(
            f"<tr><td>{_esc(name)}</td><td>{ta.calls}</td><td>{_fmt_pct(ta.fail_rate)}</td>"
            f"<td>{_fmt_pct(ta.repeat_rate)}</td><td>{tb.calls}</td><td>{_fmt_pct(tb.fail_rate)}</td>"
            f"<td>{_fmt_pct(tb.repeat_rate)}</td><td>{_delta_pill(ta.fail_rate, tb.fail_rate, False, True)}</td></tr>"
        )
    return (
        '<div class="tbl-wrap"><table><thead><tr>'
        f"<th>Tool</th><th>{_esc(a.label)} Calls</th><th>A Fail %</th><th>A Repeat %</th>"
        f"<th>{_esc(b.label)} Calls</th><th>B Fail %</th><th>B Repeat %</th><th>Fail Δ</th>"
        f"</tr></thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def _verdict_tag(v: bool | None) -> str:
    if v is True:
        return '<span class="pill good">PASS</span>'
    if v is False:
        return '<span class="pill bad">FAIL</span>'
    return '<span class="pill neu">-</span>'


def _runs_section(comp: Comparison) -> str:
    if comp.paired.rows:
        rows = []
        for rid, ra, rb in comp.paired.rows:
            rows.append(
                f"<tr><td>{_esc(rid)}</td><td>{_verdict_tag(ra.verdict)} → {_verdict_tag(rb.verdict)}</td>"
                f"<td>{ra.tool_calls} / {rb.tool_calls}</td><td>{ra.tool_failures} / {rb.tool_failures}</td>"
                f"<td>{ra.tool_repeats} / {rb.tool_repeats}</td>"
                f"<td>{_fmt_dur(ra.duration_s)} / {_fmt_dur(rb.duration_s)}</td>"
                f"<td>{_fmt_tok(ra.total_tokens)} / {_fmt_tok(rb.total_tokens)}</td></tr>"
            )
        return (
            '<div class="card section"><h2>Paired Run Breakdown (A / B)</h2>'
            '<div class="tbl-wrap"><table><thead><tr>'
            "<th>Run ID</th><th>Verdict</th><th>Tools</th><th>Failures</th>"
            "<th>Repeats</th><th>Duration</th><th>Tokens</th>"
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></div>"
        )
    rows = []
    for batch_tag, summary in (("A", comp.a), ("B", comp.b)):
        for r in summary.runs:
            rows.append(
                f"<tr><td>{_esc(batch_tag)}</td><td>{_esc(r.run_id)}</td><td>{_verdict_tag(r.verdict)}</td>"
                f"<td>{r.tool_calls}</td><td>{r.tool_failures}</td><td>{r.tool_repeats} ({r.consecutive_repeats})</td>"
                f"<td>{_fmt_dur(r.duration_s)}</td><td>{_fmt_tok(r.total_tokens)}</td></tr>"
            )
    return (
        '<div class="card section"><h2>Run Telemetry Summary</h2>'
        '<div class="tbl-wrap"><table><thead><tr>'
        "<th>Batch</th><th>Run ID</th><th>Verdict</th><th>Tools</th><th>Failures</th>"
        "<th>Repeats (Consec)</th><th>Duration</th><th>Tokens</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div></div>"
    )


def render_html(comp: Comparison) -> str:
    a, b, p = comp.a, comp.b, comp.paired
    kpis = "".join([
        _kpi_card(
            "Completion Rate",
            _fmt_pct(a.completion_rate),
            _fmt_pct(b.completion_rate),
            _delta_pill(a.completion_rate, b.completion_rate, True, True),
            f"Judged A: {a.passed_runs}/{a.judged_runs} · B: {b.passed_runs}/{b.judged_runs}",
        ),
        _kpi_card(
            "Tool Failure Rate",
            _fmt_pct(a.tool_fail_rate),
            _fmt_pct(b.tool_fail_rate),
            _delta_pill(a.tool_fail_rate, b.tool_fail_rate, False, True),
            f"Failed A: {a.failed_tools}/{a.total_tools} · B: {b.failed_tools}/{b.total_tools}",
        ),
        _kpi_card(
            "Tool Repeat Rate",
            _fmt_pct(a.repeat_rate),
            _fmt_pct(b.repeat_rate),
            _delta_pill(a.repeat_rate, b.repeat_rate, False, True),
            f"Consec A: {a.consecutive_repeats} · B: {b.consecutive_repeats}",
        ),
        _kpi_card(
            "Median Duration",
            _fmt_dur(a.median_duration_s),
            _fmt_dur(b.median_duration_s),
            _delta_pill(a.median_duration_s, b.median_duration_s, False, False),
            f"P90 A: {_fmt_dur(a.p90_duration_s)} · B: {_fmt_dur(b.p90_duration_s)}",
        ),
        _kpi_card(
            "Median Tokens / Run",
            _fmt_tok(a.median_tokens),
            _fmt_tok(b.median_tokens),
            _delta_pill(a.median_tokens, b.median_tokens, False, False),
            f"Total A: {_fmt_tok(a.total_tokens)} · B: {_fmt_tok(b.total_tokens)}",
        ),
        _kpi_card(
            "Cache Hit Rate",
            _fmt_pct(a.cache_hit_rate),
            _fmt_pct(b.cache_hit_rate),
            _delta_pill(a.cache_hit_rate, b.cache_hit_rate, True, True),
            f"Token coverage A: {a.token_count}/{a.run_count} · B: {b.token_count}/{b.run_count}",
        ),
    ])

    paired_block = ""
    if p.paired_count:
        if p.judged_paired:
            paired_block = (
                f'<div class="card section"><h2>Paired Outcome Matrix ({p.judged_paired}/{p.paired_count} judged)</h2>'
                '<div class="matrix">'
                f'<div class="cell imp"><strong>{p.improved}</strong>Improved (A✗ → B✓)</div>'
                f'<div class="cell reg"><strong>{p.regressed}</strong>Regressed (A✓ → B✗)</div>'
                f'<div class="cell"><strong>{p.both_pass}</strong>Both Pass</div>'
                f'<div class="cell"><strong>{p.both_fail}</strong>Both Fail</div>'
                "</div></div>"
            )
        else:
            paired_block = (
                f'<div class="card section"><h2>Paired Runs</h2>'
                f'<p class="kpi-sub">Matched {p.paired_count} shared run IDs. Supply external verdicts to view pass/fail transition matrix.</p></div>'
            )

    malformed_note = ""
    if a.malformed_lines or b.malformed_lines:
        malformed_note = f" · Skipped malformed JSONL lines: A={a.malformed_lines}, B={b.malformed_lines}"

    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'/>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'/>"
        f"<title>agent-eval-lab · {_esc(a.label)} vs {_esc(b.label)}</title>"
        f"<style>{CSS}</style></head><body>"
        "<header class='hero'><div class='wrap'><div class='hero-top'>"
        f"<div><h1>agent-eval-lab Comparison Report</h1>"
        f"<p>A: {_esc(a.label)} ({a.run_count} runs) vs B: {_esc(b.label)} ({b.run_count} runs) · {_esc(comp.generated_at)}</p></div>"
        "<span class='badge'>Privacy-Safe · Telemetry Only · No Dialogue Content</span>"
        "</div></div></header>"
        "<main><div class='wrap'>"
        f"<section class='grid kpis'>{kpis}</section>"
        "<section class='grid two'>"
        f"<div class='card'><h2>Normalized Metric Comparison</h2>{_svg_compare(a, b)}</div>"
        f"<div class='card'><h2>Token Usage Breakdown</h2>{_svg_tokens(a, b)}</div>"
        "</section>"
        f"{paired_block}"
        f"<section class='card section'><h2>Per-Tool Reliability &amp; Repeats</h2>{_tool_table(a, b)}</section>"
        f"{_runs_section(comp)}"
        f"<footer>Generated offline by agent-eval-lab · Zero prompts, messages, commands, or outputs embedded{malformed_note}</footer>"
        "</div></main></body></html>"
    )
