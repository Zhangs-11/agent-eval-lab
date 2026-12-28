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
