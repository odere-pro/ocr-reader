"""The dashboard's stylesheet: inline, so the page loads nothing else."""

from __future__ import annotations

CSS = """
:root{--bg:#f7f7f5;--card:#fff;--fg:#1d1d1b;--muted:#6b6b66;--line:#e3e2dd;--accent:#2f6fde;--ok:#2e8b57;
--warn:#c98a00;--bad:#c4443b;--north:#2f6fde;--input:#00a3a3;--counter:#a0288f;--info:#2f6fde;--onlv:#fff;
--warnink:#7a5400;--mono:ui-monospace,SFMono-Regular,Menlo,monospace}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--card:#1e1e1c;--fg:#ecebe6;--muted:#9a998f;--line:#33322e;
--accent:#6d9cf0;--ok:#5cbf86;--warn:#e0b040;--bad:#e5736a;--north:#4f86e8;--input:#12aa9a;--counter:#c03d9d;
--info:#8db4f5;
--onlv:#141413;--warnink:#e0b040}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,-apple-system,
"Segoe UI",sans-serif}header{display:flex;gap:20px;align-items:center;padding:14px 24px;border-bottom:1px solid
var(--line)}header b{font-size:16px}header a{color:var(--muted);text-decoration:none}header a:hover{color:var(--fg)}
main{padding:20px 24px;max-width:1280px;margin:auto}h2{font-size:15px;margin:28px 0 10px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px}.tile{background:var(--card);
border:1px solid var(--line);border-radius:8px;padding:12px 14px}.tile .v{font-size:24px;font-weight:600}
.tile .k{color:var(--muted);font-size:12px}.grid{display:grid;
grid-template-columns:repeat(auto-fit,minmax(min(100%,480px),1fr));gap:16px}.card{background:var(--card);
border:1px solid var(--line);border-radius:8px;padding:12px;position:relative;margin-bottom:16px}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;
font-size:13px}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--muted);font-weight:500}td.num{text-align:right;font-variant-numeric:tabular-nums}
.ok{color:var(--ok)}.needs_review{color:var(--warn)}.failed{color:var(--bad)}a{color:var(--accent)}
pre{font:12px/1.4 var(--mono);background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px;
overflow:auto;max-height:520px}textarea{width:100%;height:140px;font:13px var(--mono);background:var(--card);
color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:10px}button{margin-top:8px;padding:6px 14px;
border-radius:6px;border:1px solid var(--accent);background:var(--accent);color:#fff;cursor:pointer}
.north{--kind:var(--north)}.input{--kind:var(--input)}.counter{--kind:var(--counter)}.neutral{--kind:var(--muted)}
.tiles{margin-bottom:24px}.tile{border-left:4px solid var(--kind,var(--line));position:relative}
.tile .v,.tile .k{display:block}
.tile.north{border-width:2px 2px 2px 8px;border-color:var(--kind);min-width:260px}.tile.north .v{font-size:38px}
.card.north,.card.input,.card.counter,.card.neutral{border-top:4px solid var(--kind)}.card h2{margin-top:0}
h2.kind::before,.dot{content:"";display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--kind);
margin-right:6px}.legend{display:flex;flex-wrap:wrap;gap:8px 20px;margin:0}.dot{margin-right:6px}
.tip{cursor:help;border-radius:4px}a.tip{position:relative;cursor:pointer}.legend .tip,h2 .tip{position:relative}
.tt{display:none;position:absolute;z-index:20;left:0;top:100%;width:max-content;max-width:min(260px,70vw);
background:var(--fg);color:var(--bg);font:12px/1.4 system-ui,sans-serif;text-align:left;white-space:normal;
padding:8px 10px;
border-radius:6px;box-shadow:0 4px 16px #0005;}.tile .tt{max-width:none;width:auto;right:0}
.tip:hover>.tt,.tip:focus-visible>.tt,label.f:hover>.tt,label.f:focus-within>.tt{display:block}
th .tt{position:fixed;left:auto;top:auto}th:nth-last-child(-n+3) .tt{translate:-70% 0}
.filters{position:relative;display:flex;flex-wrap:wrap;gap:10px;align-items:end;margin-bottom:12px}label.f{position:relative;
display:grid;
gap:3px;font-size:12px;color:var(--muted)}label.f .tt{top:100%;max-width:100%}.filters input,.filters select{
font:13px system-ui,sans-serif;color:var(--fg);background:var(--card);border:1px solid var(--line);border-radius:6px;
padding:6px 8px;height:32px;max-width:200px}.filters button{margin:0;height:32px}.filters>a{line-height:32px}
.pager{display:flex;flex-wrap:wrap;gap:16px;align-items:center}.off{color:var(--muted);opacity:.6}
.lv{display:inline-block;padding:0 8px;border-radius:10px;font-size:12px;font-weight:600;
border:1px solid currentColor}
.lv-info{color:var(--info)}.lv-warning{color:var(--warnink);background:color-mix(in srgb,var(--warn) 18%,transparent)}
.lv-error{color:var(--bad);background:color-mix(in srgb,var(--bad) 14%,transparent)}
.lv-critical{color:var(--onlv);background:var(--bad);border-color:var(--bad)}
.events tr{position:relative}.events tr:hover td{background:color-mix(in srgb,var(--accent) 8%,transparent)}
.events td a{position:relative;z-index:1}button.open{all:unset;cursor:pointer;color:var(--accent)}
button.open::after{content:"";position:absolute;inset:0}
button.open:focus-visible::after{outline:2px solid var(--accent)}
.popup{width:min(860px,94vw);max-height:86vh;overflow:auto;margin:auto;padding:18px 20px;background:var(--card);
color:var(--fg);border:1px solid var(--line);border-radius:10px;box-shadow:0 12px 48px #0006}.popup::backdrop{
background:#0006}.popup h3{margin:0 0 10px;font-size:16px}.popup dl{display:grid;grid-template-columns:auto 1fr;
gap:2px 12px;margin:0 0 12px;font-size:13px}.popup dt{color:var(--muted)}.popup dd{margin:0}.close{float:right;
margin:0}
.json{font-size:13px;white-space:pre-wrap;overflow-wrap:anywhere}.popup .json{background:var(--bg);margin:0;
max-height:none}
.jk{color:var(--jk)}.js{color:var(--js)}.jd{color:var(--jd)}.jn{color:var(--jn)}
:root{--jk:#1f4fa8;--js:#17663c;--jd:#8a4b00;--jn:#8a1f7c}
@media (prefers-color-scheme:dark){:root{--jk:#8db4f5;--js:#7fd3a3;--jd:#f0b36b;--jn:#e29bd6}}
.fit th,.fit td{white-space:normal;overflow-wrap:anywhere;vertical-align:top}.fit th{overflow-wrap:normal}
.fit td.num{white-space:nowrap;overflow-wrap:normal}.fit button{margin:0;padding:2px 10px}
@media (max-width:900px){.fit th,.fit td{padding:4px}.fit th,.fit td.num{white-space:normal;overflow-wrap:anywhere}}
progress{max-width:100%;accent-color:var(--accent);width:120px;vertical-align:middle}.st-running{color:var(--ok)}
.st-cancelling{color:var(--muted)}.st-stalled{color:var(--warnink);font-weight:600}header{flex-wrap:wrap}
.muted{color:var(--muted)}.err{color:var(--bad)}svg text{fill:var(--muted);font-size:11px}
"""
