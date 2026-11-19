// src/lib/sdk.js
import { host, haptic, useQuery, useQueryClient, ROUTES_AREA, SIDEBAR_NAV_AREA, SandboxedFrame } from "@hermes/plugin-sdk";
import { useState, useEffect } from "react";
import { jsx, jsxs } from "react/jsx-runtime";
var CTX = null;
var KEY = ["cockpit", "list"];
var OPEN = /* @__PURE__ */ new Set(["pending", "endorsed", "held", "returned", "posted"]);
var POLL_MS = 1e4;
var h = (tag, props, ...children) => children.length > 1 ? jsxs(tag, { ...props, children }) : jsx(tag, { ...props, children: children[0] });
var sub = { color: "var(--ui-text-tertiary)" };
var mono = { fontFamily: "var(--ui-font-mono, ui-monospace, SFMono-Regular, Menlo, monospace)" };
var stroke = "var(--ui-stroke-secondary)";
function ClearableTextarea(props) {
  const has = Boolean(props.value && String(props.value).length);
  const clear = () => {
    if (props.onChange) props.onChange({ target: { value: "" } });
  };
  return h(
    "div",
    { className: "relative min-w-0 w-full" },
    h("textarea", { ...props, className: (props.className || "") + " w-full", style: { ...props.style || {}, paddingRight: "1.6rem" } }),
    has ? h("button", { type: "button", tabIndex: -1, onMouseDown: (e) => e.preventDefault(), onClick: clear, title: "clear", className: "absolute right-1 top-1 rounded px-1 leading-4 text-xs", style: { color: "var(--ui-text-tertiary)", background: "rgba(127,127,127,.15)" } }, "\u2715") : null
  );
}
var btn = (label, onClick, extra = {}) => h("button", {
  type: "button",
  onClick: (e) => {
    e.stopPropagation();
    haptic("tap");
    onClick();
  },
  className: "rounded border px-2 py-0.5 text-xs hover:bg-(--ui-bg-hover,rgba(127,127,127,.12))",
  style: { borderColor: extra.accent ? "var(--ui-accent)" : stroke, color: extra.danger ? "var(--ui-danger, #d33)" : extra.accent ? "var(--ui-accent)" : "var(--ui-text-secondary)", ...extra.style || {} },
  title: extra.title || ""
}, label);
var selectBox = (value, onChange, options, extra = {}) => h("select", { value, onChange: (e) => onChange(e.target.value), className: "cockpit-input", ...extra }, ...options.map(([v, l]) => h("option", { key: v, value: v }, l)));
var seg = (active, id, label, set) => h("button", {
  type: "button",
  onClick: () => set(id),
  className: "px-2 py-0.5 text-xs rounded",
  style: { background: active === id ? "var(--ui-accent)" : "transparent", color: active === id ? "var(--ui-on-accent, #fff)" : "var(--ui-text-secondary)" }
}, label);
var CSS = `
.cockpit-spin{display:inline-block;animation:cockpitSpin 1s linear infinite}@keyframes cockpitSpin{to{transform:rotate(360deg)}}
@keyframes cockpitPulse{0%{opacity:.9;r:inherit}50%{opacity:.25}100%{opacity:.9}}.cockpit-glow{animation:cockpitPulse 1.8s ease-in-out infinite}
[data-plugin-root='cockpit'] button,[data-plugin-root='cockpit'] .select-none,[data-plugin-root='cockpit'] .cockpit-row{-webkit-user-select:none;user-select:none}
.cockpit-brief{display:grid;grid-template-columns:6.5rem 1fr;gap:.45rem .9rem;align-items:start;font-size:.8rem;line-height:1.45}
.cockpit-brief .k{font-size:.6875rem;text-transform:uppercase;letter-spacing:.04em;color:var(--ui-accent);font-weight:600;padding-top:.15rem}
.cockpit-brief .v{min-width:0}.cockpit-brief .v .t{margin:0}.cockpit-brief ul{list-style:disc;padding-left:1.1rem;margin:.15rem 0 0}.cockpit-brief li{margin:.15rem 0}.cockpit-brief li+li{padding-top:.1rem}
.cockpit-brief .k:nth-of-type(n+2){border-top:1px solid var(--ui-stroke-secondary);padding-top:.5rem}.cockpit-brief .v:nth-of-type(n+2){border-top:1px solid var(--ui-stroke-secondary);padding-top:.45rem}
.cockpit-section{display:flex;flex-direction:column;gap:.5rem}
.cockpit-row{transition:background .08s}.cockpit-row:hover{background:rgba(127,127,127,.09)!important}.cockpit-head{font-size:.6875rem;text-transform:uppercase;letter-spacing:.04em;color:var(--ui-text-tertiary)}
.cockpit-md{font-size:.8rem;line-height:1.5;min-width:0;max-width:100%;overflow-wrap:anywhere}.cockpit-md img{max-width:100%}.cockpit-table{max-width:100%;overflow-x:auto;margin:.5em 0;padding-bottom:2px}.cockpit-table table{margin:0;width:max-content;max-width:none}
/* horizontal scrollers (markdown and ADF tables, grid tables, the board's lanes, code blocks, panes): a thin rounded bar in the host's
   tertiary tone that stays visible while the content is wider \u2014 the ::-webkit-scrollbar styling makes Chromium draw a classic bar
   instead of macOS's overlay one that hides until you scroll (the standard scrollbar-* properties would switch that styling off) */
.cockpit-table::-webkit-scrollbar,.cockpit-scroll::-webkit-scrollbar,.cockpit-kb-lanes::-webkit-scrollbar,.cockpit-md pre::-webkit-scrollbar{height:8px;width:8px}
.cockpit-table::-webkit-scrollbar-track,.cockpit-scroll::-webkit-scrollbar-track,.cockpit-kb-lanes::-webkit-scrollbar-track,.cockpit-md pre::-webkit-scrollbar-track{background:color-mix(in srgb,var(--ui-text-tertiary) 10%,transparent);border-radius:999px}
.cockpit-table::-webkit-scrollbar-thumb,.cockpit-scroll::-webkit-scrollbar-thumb,.cockpit-kb-lanes::-webkit-scrollbar-thumb,.cockpit-md pre::-webkit-scrollbar-thumb{background:color-mix(in srgb,var(--ui-text-tertiary) 50%,transparent);border-radius:999px;border:2px solid transparent;background-clip:padding-box}
.cockpit-table::-webkit-scrollbar-thumb:hover,.cockpit-scroll::-webkit-scrollbar-thumb:hover,.cockpit-kb-lanes::-webkit-scrollbar-thumb:hover,.cockpit-md pre::-webkit-scrollbar-thumb:hover{background:color-mix(in srgb,var(--ui-text-tertiary) 75%,transparent)}
.cockpit-table::-webkit-scrollbar-corner,.cockpit-scroll::-webkit-scrollbar-corner{background:transparent}
.cockpit-scroll{overflow-x:auto}
/* tracker document preview (render.render_adf): panels, collapsed expands and status lozenges in the tracker's colours */
.cockpit-doc .cockpit-doc-panel{display:flex;gap:.5rem;align-items:flex-start;border-radius:.375rem;padding:.5rem .625rem;margin:.375rem 0;border:1px solid transparent}.cockpit-doc .cockpit-doc-panel p{margin:0}
.cockpit-doc-info{background:color-mix(in srgb,#388bfd 12%,transparent);border-color:color-mix(in srgb,#388bfd 35%,transparent)!important}.cockpit-doc-note{background:color-mix(in srgb,#a78bfa 12%,transparent);border-color:color-mix(in srgb,#a78bfa 35%,transparent)!important}
.cockpit-doc-warning{background:color-mix(in srgb,#e2a400 14%,transparent);border-color:color-mix(in srgb,#e2a400 40%,transparent)!important}.cockpit-doc-error{background:color-mix(in srgb,#f85149 13%,transparent);border-color:color-mix(in srgb,#f85149 40%,transparent)!important}
.cockpit-doc-success{background:color-mix(in srgb,#2a9d5c 14%,transparent);border-color:color-mix(in srgb,#2a9d5c 40%,transparent)!important}
.cockpit-doc-expand{border:1px solid var(--ui-stroke-tertiary,var(--ui-stroke-secondary));border-radius:.375rem;padding:.25rem .5rem;margin:.375rem 0}.cockpit-doc-expand>summary{cursor:pointer;font-weight:500}.cockpit-doc-expand[open]>summary{margin-bottom:.25rem}
.cockpit-doc-status{display:inline-block;border-radius:.1875rem;padding:0 .3rem;font-size:.6875rem;font-weight:700;letter-spacing:.02em}.cockpit-doc-s-neutral{background:rgba(127,127,127,.2)}.cockpit-doc-s-purple{background:color-mix(in srgb,#a78bfa 25%,transparent);color:#a78bfa}
.cockpit-doc-s-blue{background:color-mix(in srgb,#388bfd 22%,transparent);color:#58a6ff}.cockpit-doc-s-red{background:color-mix(in srgb,#f85149 22%,transparent);color:#f85149}.cockpit-doc-s-yellow{background:color-mix(in srgb,#e2a400 25%,transparent);color:#c98a00}.cockpit-doc-s-green{background:color-mix(in srgb,#2a9d5c 22%,transparent);color:#2a9d5c}
.cockpit-doc-date,.cockpit-doc-mention,.cockpit-doc-media{border-radius:.1875rem;padding:0 .25rem;background:rgba(127,127,127,.15);font-size:.75rem}.cockpit-doc-tasks{list-style:none;padding-left:.5rem}
.cockpit-brief .v{overflow-wrap:anywhere}.cockpit-brief .v pre,.cockpit-brief .v code{white-space:pre-wrap}.cockpit-md h1,.cockpit-md h2,.cockpit-md h3,.cockpit-md h4{font-weight:600;margin:.9em 0 .35em}.cockpit-md h1{font-size:1.05rem}.cockpit-md h2{font-size:.95rem}.cockpit-md h3{font-size:.875rem}
.cockpit-md p{margin:.4em 0}.cockpit-md ul,.cockpit-md ol{padding-left:1.4em;margin:.4em 0}.cockpit-md ul{list-style:disc}.cockpit-md ol{list-style:decimal}.cockpit-md li{margin:.15em 0}
.cockpit-md code{font-family:var(--ui-font-mono,ui-monospace,Menlo,monospace);font-size:.75rem;background:rgba(127,127,127,.14);padding:.05em .3em;border-radius:3px}
.cockpit-md pre{background:rgba(127,127,127,.1);border:1px solid var(--ui-stroke-secondary);border-radius:4px;padding:.5em .7em;overflow:auto;margin:.5em 0}.cockpit-md pre code{background:none;padding:0}
.cockpit-md blockquote{border-left:3px solid var(--ui-stroke-secondary);margin:.5em 0;padding:.1em .8em;color:var(--ui-text-secondary)}.cockpit-md a{color:var(--ui-accent);text-decoration:underline}
.cockpit-md table{border-collapse:collapse;margin:.5em 0;font-size:.75rem}.cockpit-md th,.cockpit-md td{border:1px solid var(--ui-stroke-secondary);padding:.2em .5em;text-align:left}.cockpit-md th{font-weight:600}.cockpit-md hr{border:0;border-top:1px solid var(--ui-stroke-secondary);margin:.8em 0}
.cockpit-diff{font-family:var(--ui-font-mono,ui-monospace,Menlo,monospace);font-size:.72rem;line-height:1.35}.cockpit-diff .f{border:1px solid var(--ui-stroke-secondary);border-radius:4px;margin:.4em 0;overflow:hidden}
.cockpit-diff .fh{display:flex;gap:.6em;align-items:center;padding:.3em .6em;background:rgba(127,127,127,.1);cursor:pointer;font-weight:600}.cockpit-diff .fh .n{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cockpit-diff .l{display:grid;grid-template-columns:3.2em 3.2em 1fr;white-space:pre;overflow-x:auto}.cockpit-diff .l .no{text-align:right;padding:0 .4em;color:var(--ui-text-quaternary);user-select:none}
.cockpit-diff .l.a{background:rgba(46,160,67,.16)}.cockpit-diff .l.d{background:rgba(248,81,73,.16)}.cockpit-diff .l.hk{background:rgba(56,139,253,.12);color:var(--ui-text-secondary)}.cockpit-diff .l .t{padding:0 .5em}
.cockpit-diff .l.a .t::before{content:'+';color:#2ea043;margin-right:.3em}.cockpit-diff .l.d .t::before{content:'-';color:#f85149;margin-right:.3em}.cockpit-diff .l.c .t::before{content:' ';margin-right:.3em}
/* Board: the host kanban column and card chrome, read-only */
.cockpit-kb-lanes{display:flex;flex:1;min-height:0;gap:.5rem;overflow-x:auto;padding:.25rem 1rem .75rem}
.cockpit-kb-col{display:flex;flex-direction:column;height:100%;width:16rem;flex-shrink:0;border-radius:.5rem;padding:.5rem;background:color-mix(in srgb,var(--ui-bg-quinary,rgba(127,127,127,.14)) 50%,transparent);transition:background-color .15s}
.cockpit-kb-colhead{display:flex;height:1.25rem;align-items:center;gap:.375rem;padding:0 .25rem;margin-bottom:.375rem}
.cockpit-kb-dot{width:.375rem;height:.375rem;border-radius:9999px;flex-shrink:0}
.cockpit-kb-collabel{font-size:.6875rem;font-weight:500;text-transform:uppercase;letter-spacing:.025em;color:var(--ui-text-tertiary)}
.cockpit-kb-count,.cockpit-kb-age,.cockpit-kb-id{font-size:.625rem;font-variant-numeric:tabular-nums;color:var(--ui-text-quaternary)}
.cockpit-kb-body{position:relative;display:flex;min-height:0;flex:1;flex-direction:column;gap:.5rem;overflow-y:auto;overflow-x:hidden;padding:2px}
.cockpit-kb-empty{pointer-events:none;position:absolute;inset:0;display:grid;place-items:center;font-size:.6875rem;color:var(--ui-text-quaternary)}
.cockpit-kb-card{position:relative;display:flex;flex-direction:column;gap:.5rem;border-radius:.375rem;border:1px solid var(--ui-stroke-tertiary,var(--ui-stroke-secondary));border-left-width:2px;background:var(--ui-bg-elevated);padding:.625rem;cursor:pointer;animation:cockpitKbIn .18s ease-out;transition:background-color .15s,border-color .15s,transform .15s,box-shadow .15s,opacity .18s}
.cockpit-kb-card:hover{background:color-mix(in srgb,var(--ui-accent) 6%,var(--ui-bg-elevated));transform:translateY(-1px);box-shadow:0 2px 10px rgba(0,0,0,.18)}
.cockpit-kb-card.sel{border-color:var(--ui-accent);background:color-mix(in srgb,var(--ui-accent) 7%,transparent)}
.cockpit-kb-card.closed{opacity:.72}.cockpit-kb-card.closed:hover{opacity:1}
.cockpit-kb-card.out{animation:cockpitKbOut .2s ease-in forwards;pointer-events:none}
/* Done: one stacked card per ticket; two offset layers drawn with box-shadow (the card's own surface and stroke), lifted on hover */
.cockpit-kb-stackwrap{display:flex;flex-shrink:0;flex-direction:column;gap:.375rem;margin-bottom:6px}.cockpit-kb-stackwrap.out{animation:cockpitKbOut .2s ease-in forwards;pointer-events:none}
.cockpit-kb-stack{box-shadow:0 3px 0 -1px var(--ui-bg-elevated),0 3px 0 0 var(--ui-stroke-tertiary,var(--ui-stroke-secondary)),0 6px 0 -2px var(--ui-bg-elevated),0 6px 0 -1px var(--ui-stroke-tertiary,var(--ui-stroke-secondary))}
.cockpit-kb-stack:hover{box-shadow:0 3px 0 -1px var(--ui-bg-elevated),0 3px 0 0 var(--ui-stroke-secondary),0 6px 0 -2px var(--ui-bg-elevated),0 6px 0 -1px var(--ui-stroke-secondary),0 2px 10px rgba(0,0,0,.18)}
.cockpit-kb-stack.open{box-shadow:none;opacity:1}.cockpit-kb-stackn{border-radius:999px;padding:0 .375rem;font-size:.625rem;color:var(--ui-text-secondary);background:color-mix(in srgb,var(--ui-text-tertiary) 14%,transparent)}
.cockpit-kb-stackbody{display:flex;flex-direction:column;gap:.375rem;margin-left:.5rem;padding-left:.5rem;border-left:1px dashed var(--ui-stroke-secondary)}
@keyframes cockpitKbIn{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
@keyframes cockpitKbOut{to{opacity:0;transform:translateY(-4px)}}
.cockpit-kb-title{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:.8125rem;font-weight:500;line-height:1.375}
.cockpit-kb-sum{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:.6875rem;line-height:1.375;color:var(--ui-text-tertiary)}
.cockpit-kb-line{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:.6875rem;line-height:1.375}
.cockpit-kb-foot{display:flex;align-items:center;gap:.5rem;white-space:nowrap;font-size:.625rem;color:var(--ui-text-tertiary)}
.cockpit-kb-ticket{font-size:.625rem;color:var(--ui-accent);background:color-mix(in srgb,var(--ui-accent) 12%,transparent);border-radius:.25rem;padding:.05rem .35rem;white-space:nowrap}
.cockpit-cap{font-size:.5625rem;line-height:1rem;font-weight:600;letter-spacing:.02em;border:1px solid;border-radius:999px;padding:0 .4rem;white-space:nowrap;font-variant-numeric:tabular-nums}
.cockpit-kb-flow{font-size:.5625rem;line-height:1rem;color:var(--ui-text-tertiary);background:color-mix(in srgb,var(--ui-text-tertiary) 12%,transparent);border-radius:.25rem;padding:0 .3rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:5.5rem;flex:0 1 auto}
.cockpit-kb-sub{font-size:.625rem;font-weight:500;text-transform:uppercase;letter-spacing:.025em}
.cockpit-kb-status{display:inline-flex;align-items:center;gap:.375rem;border-radius:.25rem;padding:.2rem .5rem;font-size:.6875rem;font-weight:600;text-transform:uppercase;letter-spacing:.025em;white-space:nowrap}
.cockpit-kb-lane{display:inline-flex;min-width:0;align-items:center;gap:.25rem;border-radius:9999px;padding:.1rem .45rem .1rem .1rem;font-size:.625rem;font-weight:500}
.cockpit-kb-ava{display:grid;place-items:center;flex-shrink:0;border-radius:9999px;font-size:.5625rem;font-weight:600}
.cockpit-kb-more{flex-shrink:0;border-radius:.375rem;border:1px dashed var(--ui-stroke-secondary);padding:.375rem;font-size:.6875rem;color:var(--ui-text-tertiary);transition:color .15s,border-color .15s,background-color .15s}
.cockpit-kb-more:hover{border-color:var(--ui-text-quaternary);background:var(--chrome-action-hover,rgba(127,127,127,.12));color:var(--ui-text-primary,inherit)}
.cockpit-kb-filter{display:flex;flex-wrap:wrap;align-items:center;gap:.375rem;padding:.375rem .75rem;border-bottom:1px solid var(--ui-stroke-secondary)}
.cockpit-kb-total{border-radius:9999px;background:var(--ui-bg-quaternary,rgba(127,127,127,.18));padding:1px .375rem;font-size:.625rem;font-variant-numeric:tabular-nums;color:var(--ui-text-tertiary)}
.cockpit-kb-chip{border-radius:9999px;border:1px solid;padding:.05rem .5rem;font-size:.6875rem;transition:background-color .15s,color .15s,border-color .15s}
.cockpit-kb-input{min-width:14rem}
@property --cockpit-kb-arc{syntax:'<angle>';inherits:false;initial-value:0deg}
.cockpit-kb-arc{pointer-events:none;position:absolute;inset:-1px;border-radius:inherit;padding:1.5px;background:conic-gradient(from var(--cockpit-kb-arc),transparent 0deg,var(--cockpit-kb-tone,var(--ui-stroke-primary)) 55deg,transparent 110deg);-webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask-composite:exclude;animation:cockpitKbArc 2.2s linear infinite}
.cockpit-kb-arc.stale{--cockpit-kb-tone:#fbbf24;animation-duration:6s}
@keyframes cockpitKbArc{to{--cockpit-kb-arc:360deg}}
.cockpit-input{border:1px solid var(--ui-stroke-secondary);border-radius:4px;background:var(--ui-bg-elevated,transparent);color:var(--ui-text-primary);padding:.1rem .4rem;font-size:.75rem}
/* the picker's open list is drawn by the system unless its options are given the theme's colours */
select.cockpit-input{color-scheme:light dark}
select.cockpit-input option{background:var(--ui-bg-elevated,Canvas);color:var(--ui-text-primary,CanvasText)}
`;
var fmtDur = (s) => {
  if (s == null || isNaN(s) || s < 0) return "\u2013";
  s = Math.round(s);
  if (s < 60) return `${s}s`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m`;
  const hh = Math.floor(m / 60);
  const mm = m % 60;
  if (hh < 24) return `${hh}h ${String(mm).padStart(2, "0")}m`;
  const d = Math.floor(hh / 24);
  return `${d}d ${hh % 24}h`;
};
var toMs = (v) => {
  if (v === null || v === void 0 || v === "") return NaN;
  const n = typeof v === "number" ? v : /^\d+(\.\d+)?$/.test(String(v)) ? Number(v) : NaN;
  return Number.isNaN(n) ? new Date(v).getTime() : n < 1e12 ? n * 1e3 : n;
};
var ago = (iso) => {
  if (!iso) return "";
  const s = Math.max(0, (Date.now() - toMs(iso)) / 1e3);
  return s < 3600 ? `${Math.round(s / 60)} min` : s < 86400 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} d`;
};
var REPEATABLE = /* @__PURE__ */ new Set(["/chat-open", "/chat-write", "/chat-resize", "/chat-end", "/open-file", "/open-ide", "/fetch", "/platform-seen", "/pr-seen", "/sweep", "/digest", "/pr-scan", "/platform-scan", "/verify", "/ack", "/bumps-dismiss", "/ci-dismiss", "/vault-reveal"]);
var inflight = /* @__PURE__ */ new Map();
var COOLDOWN_MS = 2e3;
var post = (path, body) => {
  if (REPEATABLE.has(path)) return CTX.rest(path, { method: "POST", body });
  const key = path + JSON.stringify(body ?? {});
  if (inflight.has(key)) return Promise.reject(new Error(`${path.slice(1)}: already running \u2014 wait for it to finish`));
  const p = CTX.rest(path, { method: "POST", body });
  inflight.set(key, p);
  p.then(() => setTimeout(() => inflight.delete(key), COOLDOWN_MS), () => inflight.delete(key));
  return p;
};
var isWeb = (url) => {
  try {
    const u = new URL(String(url == null ? "" : url));
    return (u.protocol === "http:" || u.protocol === "https:") && Boolean(u.host);
  } catch (e) {
    return false;
  }
};
var openWeb = (url) => {
  if (!isWeb(url)) return false;
  CTX.os.openExternal(String(url));
  return true;
};
var openIde = async (body) => {
  try {
    const r = await post("/open-ide", body);
    host.notify({ kind: "info", message: r.out || "IDE opened" });
  } catch (e) {
    host.notifyError(e, "open IDE failed");
  }
};
var openFile = async (path) => {
  try {
    await post("/open-file", { path });
  } catch (e) {
    host.notifyError(e, "open file failed");
  }
};
var prButtons = (prs) => (prs || []).length ? h("span", { className: "flex flex-wrap items-center gap-1" }, ...prs.map((p) => h(
  "button",
  {
    key: p.repo + p.number,
    type: "button",
    onClick: (e) => {
      e.stopPropagation();
      haptic("tap");
      openWeb(p.url);
    },
    title: `${p.title || ""}
${p.url}`,
    className: "rounded border px-2 py-0.5 text-xs whitespace-nowrap",
    style: { borderColor: p.merged ? "var(--ui-text-quaternary)" : p.approvals && p.approvals.length ? "var(--ui-success, #2a9d5c)" : stroke, color: p.merged ? "var(--ui-text-tertiary)" : "var(--ui-text-secondary)" }
  },
  `${p.repo} #${p.number} \u2197`,
  p.role === "reviewer" ? h("span", { style: sub }, p.my_threads ? ` \xB7 you review \xB7 ${p.my_threads.resolved}/${p.my_threads.total} resolved` : " \xB7 you review") : null,
  p.merged ? h("span", { style: sub }, " merged") : p.approvals && p.approvals.length ? h("span", { style: { color: "var(--ui-success, #2a9d5c)" } }, " \u{1F44D}") : null,
  p.new_count ? h("span", { className: "ml-1 rounded px-1", style: { background: "var(--ui-warning, #c98a00)", color: "#fff" } }, `${p.new_count} new`) : null
))) : null;
var prList = (prs) => {
  const open = (prs || []).filter((p) => !p.closed);
  const shut = (prs || []).filter((p) => p.closed);
  return open.length || shut.length ? h(
    "span",
    { className: "flex flex-wrap items-center gap-1" },
    prButtons(open),
    shut.length ? h("details", { className: "text-xs" }, h("summary", { className: "cursor-pointer", style: sub }, `closed (${shut.length})`), prButtons(shut)) : null
  ) : null;
};
var useList = () => useQuery({ queryKey: KEY, queryFn: () => CTX.rest("/list"), refetchInterval: POLL_MS, retry: 1 });
var thead = (cols, labels) => h("div", { className: "cockpit-head grid items-center gap-2 px-3 py-1 border-b leading-4", style: { gridTemplateColumns: cols, borderColor: stroke } }, ...labels.map((l, i) => h("div", { key: i, className: typeof l === "string" && l.startsWith(">") ? "text-right" : "" }, typeof l === "string" ? l.replace(/^>/, "") : l)));
var trow = (cols, { key, onClick, selected, title, children }) => h("div", { key, onClick, title, className: "cockpit-row grid items-center gap-2 px-3 py-1.5 text-xs border-b" + (onClick ? " cursor-pointer" : ""), style: { gridTemplateColumns: cols, borderColor: stroke, background: selected ? "var(--ui-bg-selected, rgba(127,127,127,.15))" : "transparent" } }, ...children);
var closeBtn = (onClose) => h("button", { type: "button", onClick: () => {
  haptic("tap");
  onClose();
}, title: "close (Esc)", className: "cockpit-head rounded px-1.5 leading-4", style: { background: "rgba(127,127,127,.12)" } }, "\u2715 close");
function Pane({ onClose, children }) {
  useEffect(() => {
    const k = (e) => {
      if (e.key === "Escape" && !window.__cockpitModalOpen) onClose();
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return h(
    "div",
    { className: "min-w-0 flex-1 flex flex-col", style: { minHeight: 0 } },
    h("div", { className: "cockpit-head flex items-center justify-end px-3 py-1 border-b leading-4", style: { borderColor: stroke } }, closeBtn(onClose)),
    h("div", { className: "cockpit-scroll min-h-0 flex-1 overflow-auto flex flex-col" }, children)
  );
}
function SplitList({ cols, labels, rows, renderRow, selected, onSelect, onClose, empty, detail, detailWidth, footer }) {
  const close = onClose || (() => onSelect(null));
  return h(
    "div",
    { className: "flex min-h-0 flex-1" },
    h(
      "div",
      { className: "cockpit-scroll flex min-w-0 flex-col overflow-auto", style: { flex: selected ? `0 0 ${detailWidth || "46%"}` : "1 1 auto", borderRight: selected ? `1px solid ${stroke}` : "none" } },
      thead(cols, labels),
      rows.length ? rows.map((r) => renderRow(r)) : h("div", { className: "p-6 text-center text-xs", style: sub }, empty),
      footer ? h("div", { className: "cockpit-footer", style: { marginTop: "auto", paddingTop: "2rem" } }, footer) : null
    ),
    selected ? h(Pane, { onClose: close }, detail) : null
  );
}
var detailHead = (title, status, right) => h("div", { className: "flex items-baseline gap-2" }, h("div", { className: "font-medium text-sm" }, title), status ? h("div", { className: "text-xs", style: { color: status.color } }, status.text) : null, right ? h("div", { className: "ml-auto text-xs", style: sub }, right) : null);
var tabs = (tab, setTab, items) => h("div", { className: "flex items-center gap-1 self-start rounded border p-0.5", style: { borderColor: stroke } }, ...items.filter(Boolean).map(([id, label]) => seg(tab, id, label, setTab)));
function BriefGrid({ fields }) {
  return h("div", { className: "cockpit-brief" }, ...fields.filter((f) => f.text || f.items && f.items.length).flatMap((f, i) => [
    h("div", { key: "k" + i, className: "k" }, f.label),
    h("div", { key: "v" + i, className: "v" }, f.text ? h("div", { className: "t", style: f.color ? { color: f.color } : {} }, f.text) : null, f.items && f.items.length ? h("ul", null, ...f.items.map((it, j) => h("li", { key: j }, it))) : null)
  ]));
}
function Section({ title, open: initial = false, color, extra, children }) {
  const [open, setOpen] = useState(Boolean(initial));
  return h(
    "div",
    { className: "rounded border", style: { borderColor: color || stroke } },
    h(
      "div",
      { className: "flex items-center gap-2 px-2 py-1 cursor-pointer select-none", onClick: () => setOpen(!open), style: { background: "rgba(127,127,127,.06)" } },
      h("span", { style: sub }, open ? "\u25BE" : "\u25B8"),
      h("span", { className: "font-medium", style: color ? { color } : {} }, title),
      extra ? h("span", { className: "ml-auto flex gap-1", onClick: (e) => e.stopPropagation() }, extra) : null
    ),
    open ? h("div", { className: "px-2.5 py-2 cockpit-section" }, children) : null
  );
}
function setCTX(ctx) {
  CTX = ctx;
}
var gateOf = () => "gatekeeper";
var endorserOf = (r) => r && r.endorsed && r.endorsed.by || "gatekeeper";

// src/app.js
import { useState as useState20, useEffect as useEffect12 } from "react";

// src/lib/packwords.js
var RUN_NAMES = { title: "Test Run", results: "test-results.md", evidence: "evidences", plan: "test-scenarios.md" };
var runNames = (names) => ({ ...RUN_NAMES, ...Object.fromEntries(Object.entries(names || {}).filter(([k, v]) => k in RUN_NAMES && typeof v === "string" && v)) });
var escapeRe = (s) => String(s).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
var evidenceRel = (rel, evidence) => String(rel).replace(new RegExp("^\\.?\\/?" + escapeRe(evidence) + "\\/"), "");
var HINTS = {
  "bumps_tab": "Bumps \u2192 reviewer (organize-bumps on a repo)",
  "review": "The reviewer checks each PR head out in a worktree, runs your pr-review skill (review \u2192 judge \u2192 moderate) against the real code, leaves the findings on the card and writes one review intent per PR. You publish them from the Outbox; nothing reaches the forge before that.",
  "bumps": "Tick the repos. Per repo a reviewer card lists its open dependency-bot pull requests and asks you which (the skill's batch confirmation); then per PR: tracker ticket, retarget onto the base branch, rebase, the push (dependency-bot branches only), and the approval once CI is green \u2014 every write comes back here for you to publish. The weekday scan offers the candidates in the Inbox by itself.",
  "rereview": "the reviewer lane runs your pr-review skill's open verify on your threads (sufficient / insufficient / deferred), reviews only the diff since your last review with local-review and finding-moderation, and writes one review intent for your publish",
  "bumps_start": "Nothing has started. Pick the batch and Start: a reviewer card runs the organize-bumps skill (tracker ticket, retarget onto the base branch, rebase, the push, the approval once CI is green), every write comes back here for you to publish. Dismiss what a colleague takes."
};
var hintsOf = (hints) => ({ ...HINTS, ...Object.fromEntries(Object.entries(hints || {}).filter(([k, v]) => k in HINTS && typeof v === "string" && v)) });
var LANES_BEFORE = ["intake", "orchestrator", "worker-1", "worker-2", "worker-3", "tester-1", "tester-2", "tester-3", "reviewer", "gatekeeper", "analyst", "claude", "advisor", "default"];
var AFTER_KIND = { orchestrator: "intake", claude: "analyst" };
var ROOT_PROFILE = "default";
var kindOf = (lane) => String(lane).replace(/-\d+$/, "");
function laneOrder(seats) {
  if (!Array.isArray(seats) || !seats.length) return LANES_BEFORE;
  const out = seats.filter((s) => typeof s === "string" && s);
  for (const [name, kind] of Object.entries(AFTER_KIND)) {
    if (out.includes(name)) continue;
    let at = -1;
    out.forEach((s, i) => {
      if (kindOf(s) === kind) at = i;
    });
    if (at < 0) at = kind === "intake" ? -1 : out.length - 1 - (out.includes("advisor") ? 1 : 0);
    out.splice(at + 1, 0, name);
  }
  if (!out.includes(ROOT_PROFILE)) out.push(ROOT_PROFILE);
  return out;
}
var sortLanes = (names, seats) => {
  const order = laneOrder(seats);
  return [...names].sort((a, b) => (order.indexOf(a) + 1 || order.length + 1) - (order.indexOf(b) + 1 || order.length + 1) || a.localeCompare(b));
};

// src/views/inbox.js
import { useState as useState13, useEffect as useEffect8 } from "react";

// src/lib/markdown.js
import { useState as useState2, useEffect as useEffect2, useMemo } from "react";
var useMermaidUrl = () => {
  const q2 = useQuery({ queryKey: ["cockpit", "repos"], queryFn: () => CTX.rest("/repos"), refetchInterval: POLL_MS * 6, retry: 0 });
  return q2.data && q2.data.mermaid_url || "";
};
var mermaidPage = (url, id, source, pad, size, dark) => `<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;padding:${pad}px;background:transparent;color:#ddd;font:${size}px -apple-system,system-ui,sans-serif}.mermaid{display:flex;justify-content:center}svg{max-width:100%;height:auto}pre{white-space:pre-wrap}</style></head><body>` + (url ? `<pre class="mermaid">${source.replace(/</g, "&lt;")}</pre>
<script type="module">
import mermaid from ${JSON.stringify(url)};
const post = (m) => parent.postMessage(Object.assign({ cockpitMermaid: ${JSON.stringify(id)} }, m), '*');
try { mermaid.initialize({ startOnLoad: false, theme: ${dark ? "'dark'" : "'default'"}, securityLevel: 'strict', flowchart: { useMaxWidth: true, htmlLabels: true }, sequence: { useMaxWidth: true } });
  await mermaid.run({ querySelector: '.mermaid' }); post({ height: document.body.scrollHeight });
  new ResizeObserver(() => post({ height: document.body.scrollHeight })).observe(document.body);
} catch (e) { post({ error: String(e && e.message || e), height: document.body.scrollHeight }) }
<\/script>` : `<pre>${source.replace(/</g, "&lt;")}</pre>`) + "</body></html>";
var unescapeHtml = (t) => t.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
var escapeHtml = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
var MERMAID_RE = /<pre><code class="language-mermaid">([\s\S]*?)<\/code><\/pre>/g;
var mermaidSeq = 0;
function MermaidModal({ source, onClose }) {
  useEffect2(() => {
    window.__cockpitModalOpen = true;
    return () => {
      window.__cockpitModalOpen = false;
    };
  }, []);
  const [id] = useState2(() => "mmf" + ++mermaidSeq);
  const [height, setHeight] = useState2(400);
  const url = useMermaidUrl();
  useEffect2(() => {
    const onMsg = (e) => {
      const d = e.data || {};
      if (d.cockpitMermaid !== id) return;
      if (d.height) setHeight(Math.max(300, Math.ceil(d.height) + 24));
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, [id]);
  const page = mermaidPage(url, id, source, 12, 14, true);
  const src = "data:text/html;charset=utf-8," + encodeURIComponent(page);
  return h(
    "div",
    { onClick: onClose, style: { position: "fixed", inset: 0, zIndex: 1e3, background: "rgba(0,0,0,.72)", display: "flex", alignItems: "center", justifyContent: "center", padding: "2vh 2vw" } },
    h(
      "div",
      { onClick: (e) => e.stopPropagation(), className: "rounded-lg border flex flex-col", style: { borderColor: stroke, background: "var(--ui-bg-elevated, #1e1e1e)", width: "96vw", height: "96vh", overflow: "hidden" } },
      h("div", { className: "flex items-center gap-2 px-3 py-1.5 text-xs", style: { borderBottom: `1px solid ${stroke}` } }, h("span", { className: "font-medium" }, "Diagram"), h("span", { style: sub }, "Esc or click outside to close"), h("span", { className: "ml-auto" }, btn("\u2715 close", onClose))),
      h("div", { style: { flex: 1, overflow: "auto" } }, h(SandboxedFrame, { src, title: "diagram full " + id, style: { width: "100%", height: height + "px", border: 0, display: "block" } }))
    )
  );
}
function MermaidFrame({ source }) {
  const [id] = useState2(() => "mm" + ++mermaidSeq);
  const [height, setHeight] = useState2(220);
  const [err, setErr] = useState2(null);
  const url = useMermaidUrl();
  useEffect2(() => {
    const onMsg = (e) => {
      const d = e.data || {};
      if (d.cockpitMermaid !== id) return;
      if (d.error) setErr(d.error);
      else if (d.height) setHeight(Math.min(900, Math.max(80, Math.ceil(d.height) + 16)));
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, [id]);
  const dark = (getComputedStyle(document.documentElement).colorScheme || "").includes("dark") || true;
  const page = mermaidPage(url, id, source, 6, 12, dark);
  const src = "data:text/html;charset=utf-8," + encodeURIComponent(page);
  const [full, setFull] = useState2(false);
  useEffect2(() => {
    if (!full) return;
    const k = (e) => {
      if (e.key === "Escape") setFull(false);
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [full]);
  return h(
    "div",
    { className: "my-1 rounded border relative", style: { borderColor: stroke, background: "rgba(127,127,127,.06)" } },
    h("button", { type: "button", onClick: () => setFull(true), title: "full screen (Esc closes)", className: "absolute right-1 top-1 rounded px-1.5 text-xs", style: { background: "rgba(127,127,127,.25)", zIndex: 2 } }, "\u2922"),
    full ? h(MermaidModal, { source, onClose: () => setFull(false) }) : null,
    h(SandboxedFrame, { src, title: "diagram " + id, style: { width: "100%", height: height + "px", border: 0, display: "block" } }),
    err ? h("details", { className: "px-2 pb-1 text-[0.6875rem]", style: { color: "var(--ui-danger, #d33)" } }, h("summary", { className: "cursor-pointer" }, "diagram did not render: " + err.slice(0, 120)), h("pre", { className: "whitespace-pre-wrap", style: mono }, source)) : null
  );
}
function RichMd({ html, className, style }) {
  const parts = useMemo(() => {
    const out = [];
    let last = 0;
    let m;
    MERMAID_RE.lastIndex = 0;
    while (m = MERMAID_RE.exec(html || "")) {
      if (m.index > last) out.push({ html: html.slice(last, m.index) });
      out.push({ mermaid: unescapeHtml(m[1]) });
      last = m.index + m[0].length;
    }
    if (last < (html || "").length) out.push({ html: html.slice(last) });
    return out;
  }, [html]);
  return h("div", { className: "cockpit-md " + (className || ""), style }, ...parts.map((p, i) => p.mermaid != null ? h(MermaidFrame, { key: i, source: p.mermaid }) : h("div", { key: i, dangerouslySetInnerHTML: { __html: p.html } })));
}

// src/lib/diff.js
import { useState as useState3, useMemo as useMemo2 } from "react";
function parseDiff(text) {
  const files = [];
  let f = null, oldN = 0, newN = 0;
  for (const line of (text || "").split("\n")) {
    if (line.startsWith("diff --git ")) {
      const m = /^diff --git a\/(.+?) b\/(.+)$/.exec(line);
      f = { path: m ? m[2] : line.slice(11), old: m ? m[1] : "", lines: [], add: 0, del: 0, kind: "" };
      files.push(f);
      continue;
    }
    if (!f) continue;
    if (line.startsWith("new file")) {
      f.kind = "added";
      continue;
    }
    if (line.startsWith("deleted file")) {
      f.kind = "deleted";
      continue;
    }
    if (line.startsWith("rename ") || line.startsWith("similarity ")) {
      f.kind = "renamed";
      continue;
    }
    if (line.startsWith("index ") || line.startsWith("--- ") || line.startsWith("+++ ") || line.startsWith("Binary ")) {
      if (line.startsWith("Binary ")) f.lines.push({ k: "hk", t: line });
      continue;
    }
    if (line.startsWith("@@")) {
      const m = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(line);
      oldN = m ? +m[1] : 0;
      newN = m ? +m[2] : 0;
      f.lines.push({ k: "hk", t: line });
      continue;
    }
    if (line.startsWith("+")) {
      f.add++;
      f.lines.push({ k: "a", n: newN++, t: line.slice(1) });
      continue;
    }
    if (line.startsWith("-")) {
      f.del++;
      f.lines.push({ k: "d", o: oldN++, t: line.slice(1) });
      continue;
    }
    if (line.startsWith("\\")) continue;
    f.lines.push({ k: "c", o: oldN++, n: newN++, t: line.slice(1) });
  }
  return files;
}
var TEST_PATH = /(^|\/)(tests?|__tests__|__mocks__|spec|specs|cypress|fixtures|__snapshots__|testing)\/|\.(test|spec|cy)\.[jt]sx?$|Test\.php$|\.snap$|\/factories\/|\/seeders\/|\/stories\//;
var isTestFile = (path) => TEST_PATH.test(path || "");
function DiffFile({ f, repoDir, ticket, startOpen }) {
  const [open, setOpen] = useState3(startOpen && !isTestFile(f.path));
  const kind = f.kind ? ` \xB7 ${f.kind}` : "";
  return h(
    "div",
    { className: "f" },
    h(
      "div",
      { className: "fh", onClick: () => setOpen(!open) },
      h("span", null, open ? "\u25BE" : "\u25B8"),
      h("span", { className: "n", title: f.path }, f.path + kind + (isTestFile(f.path) ? " \xB7 test" : "")),
      h("span", { style: { color: "#2ea043" } }, `+${f.add}`),
      h("span", { style: { color: "#f85149" } }, `\u2212${f.del}`),
      repoDir ? btn("open", () => openIde({ ticket, file: `${repoDir}/${f.path}` }), { title: "open this file in the ticket workspace" }) : null
    ),
    open ? h("div", null, ...f.lines.map((l, i) => h(
      "div",
      { key: i, className: "l " + l.k },
      h("span", { className: "no" }, l.k === "hk" ? "" : l.o ?? ""),
      h("span", { className: "no" }, l.k === "hk" ? "" : l.n ?? ""),
      h("span", { className: "t" }, l.t)
    ))) : null
  );
}
var baseCommits = (data) => data.commits_base || data.commits_rc || [];
function DiffView({ data, onFetch }) {
  const codeFirst = (fs) => [...fs.filter((f) => !isTestFile(f.path)), ...fs.filter((f) => isTestFile(f.path))];
  const files = useMemo2(() => codeFirst(parseDiff(data.diff)), [data.diff]);
  const unc = useMemo2(() => codeFirst(parseDiff(data.uncommitted_diff)), [data.uncommitted_diff]);
  const many = files.filter((f) => !isTestFile(f.path)).length > 25;
  const origin = data.mode === "origin" || data.mode === "rebase" || data.mode === "change";
  const dropped = data.dropped || [];
  return h(
    "div",
    { className: "cockpit-diff flex flex-col gap-2" },
    data.rebase ? h(
      "div",
      { className: "rounded border p-2 text-xs flex flex-col gap-1", style: { borderColor: "var(--ui-accent)" } },
      h("div", { className: "font-medium" }, `Rebase only \xB7 ${data.rebase.proof}`),
      h("div", { style: sub }, "What the push changes is the base, not the patches. Commits that move under the branch (other people's work already on the base branch):"),
      h("pre", { className: "whitespace-pre-wrap text-xs", style: mono }, data.rebase.base_log || "(none)"),
      h("details", null, h("summary", { className: "cursor-pointer", style: sub }, 'git range-diff (every row should read "=" : identical patch)'), h("pre", { className: "whitespace-pre-wrap text-xs", style: mono }, data.rebase.range_diff))
    ) : null,
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2 text-xs", style: sub },
      h("span", null, `${data.repo} \xB7 ${data.range} \xB7 ${files.length} files`),
      origin ? h(
        "span",
        { style: { color: data.remote_exists ? data.fast_forward ? "var(--ui-success, #2a9d5c)" : "var(--ui-warning, #c98a00)" : "var(--ui-text-tertiary)" } },
        data.mode === "change" ? "\xB7 only this ticket's change on top of the rebase step" : data.remote_exists ? data.fast_forward ? "\xB7 fast-forward: origin keeps every commit it has" : "\xB7 NOT a fast-forward: a force push rewrites origin" : "\xB7 branch not known locally"
      ) : null,
      origin ? h("span", null, `\xB7 origin as of ${data.last_fetch ? new Date(data.last_fetch).toLocaleString([], { dateStyle: "short", timeStyle: "short" }) : "unknown"}`) : null,
      origin && onFetch ? btn("Refresh from origin", onFetch, { title: "git fetch origin <branch> \u2014 a read; nothing is pushed" }) : null
    ),
    origin && data.note ? h("div", { className: "text-xs", style: sub }, data.note) : null,
    origin && dropped.length ? (() => {
      const st = (x) => typeof x === "string" ? "lost" : x.state || (x.replaced ? "replaced" : "lost");
      const line = (x) => typeof x === "string" ? x : x.line;
      const lost = dropped.filter((x) => st(x) === "lost");
      const rewritten = dropped.filter((x) => st(x) === "rewritten");
      const replaced = dropped.filter((x) => st(x) === "replaced");
      return h(
        "div",
        { className: "flex flex-col gap-1" },
        lost.length ? h(
          "div",
          { className: "rounded border p-2 text-xs", style: { borderColor: "var(--ui-danger, #d33)" } },
          h("div", { className: "font-medium", style: { color: "var(--ui-danger, #d33)" } }, `${lost.length} commit(s) on origin that no local commit carries \u2014 a force push LOSES them`),
          h("pre", { className: "whitespace-pre-wrap text-xs", style: mono }, lost.map(line).join("\n"))
        ) : null,
        rewritten.length ? h(
          "div",
          { className: "rounded border p-2 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)" } },
          h("div", { className: "font-medium", style: { color: "var(--ui-warning, #c98a00)" } }, `${rewritten.length} commit(s) on origin rewritten with changed content (a fixup squashed into them) \u2014 see "the change" for what changed`),
          h("pre", { className: "whitespace-pre-wrap text-xs", style: { ...mono, ...sub } }, rewritten.map(line).join("\n"))
        ) : null,
        replaced.length ? h(
          "div",
          { className: "rounded border p-2 text-xs", style: { borderColor: stroke } },
          h("div", { className: "font-medium", style: sub }, `${replaced.length} commit(s) on origin replaced by equivalents with the same patch (new base) \u2014 nothing is lost`),
          h("pre", { className: "whitespace-pre-wrap text-xs", style: { ...mono, ...sub } }, replaced.map(line).join("\n"))
        ) : null
      );
    })() : null,
    data.mode === "change" && data.range_diff ? h("details", { className: "text-xs" }, h("summary", { className: "cursor-pointer", style: sub }, "per-commit range-diff: rebase step \u2192 this push (which commits changed, and how)"), h("pre", { className: "whitespace-pre-wrap text-xs", style: mono }, data.range_diff)) : null,
    origin ? h("div", { className: "text-xs font-medium" }, data.mode === "change" ? `The branch's commits after this push (${(data.commits || []).length}); the file diff below is only what changed since the rebase step` : `This branch's own commits the push adds to origin (${(data.commits || []).length})`) : null,
    data.commits && data.commits.length ? h("pre", { className: "whitespace-pre-wrap text-xs", style: mono }, data.commits.join("\n")) : origin && data.remote_exists ? h("div", { className: "text-xs", style: sub }, "None: origin already has every own commit.") : null,
    origin && baseCommits(data).length ? h("div", null, h("div", { className: "text-xs font-medium", style: sub }, `Commits that arrive under the branch from the base branch through the rebase (${baseCommits(data).length}) \u2014 not this ticket's work`), h("pre", { className: "whitespace-pre-wrap text-xs", style: { ...mono, ...sub } }, baseCommits(data).join("\n"))) : null,
    data.mode === "origin" && data.remote_exists ? h("div", { className: "text-xs", style: sub }, "The file diff below is origin's tip \u2192 the local tip: everything the force push changes on the branch.") : null,
    data.stat ? h("pre", { className: "whitespace-pre-wrap text-xs", style: { ...mono, ...sub } }, data.stat) : null,
    ...files.flatMap((f, i) => [
      isTestFile(f.path) && (i === 0 || !isTestFile(files[i - 1].path)) ? h("div", { key: "tests-divider", className: "mt-1 text-xs", style: sub }, `tests (${files.length - i} file(s), collapsed)`) : null,
      h(DiffFile, { key: f.path, f, repoDir: data.repo_dir, ticket: data.ticket, startOpen: !many })
    ]),
    !files.length && !origin ? h("div", { className: "text-xs", style: sub }, "No committed changes in this range.") : null,
    data.uncommitted_status ? h(
      "div",
      { className: "mt-2" },
      h("div", { className: "text-xs font-medium", style: { color: "var(--ui-warning, #c98a00)" } }, `Uncommitted in the worktree (${data.uncommitted_status.split("\n").length} entries) \u2014 ${data.intent ? "not part of the intent" : "not committed or pushed yet"}`),
      h("pre", { className: "whitespace-pre-wrap text-xs", style: { ...mono, ...sub } }, data.uncommitted_status),
      ...unc.map((f) => h(DiffFile, { key: "u" + f.path, f, repoDir: data.repo_dir, ticket: data.ticket, startOpen: !data.intent }))
    ) : null
  );
}
function DiffPanel({ params, defaultMode, chained, rebaseOnly }) {
  const [mode, setMode] = useState3(defaultMode || "base");
  const qc = useQueryClient();
  const qs = Object.entries({ ...params, mode }).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  const q2 = useQuery({ queryKey: ["cockpit", "diff", qs], queryFn: () => CTX.rest("/diff?" + qs), staleTime: 15e3, retry: 0 });
  const fetchOrigin = async () => {
    const d = q2.data;
    if (!d) return;
    const branch = (d.remote || "").replace(/^origin\//, "");
    try {
      const r = await post("/fetch", { ticket: d.ticket, repo: d.repo, branch });
      host.notify({ kind: "info", message: r.out || "fetched" });
      qc.invalidateQueries({ queryKey: ["cockpit", "diff"] });
    } catch (e) {
      host.notifyError(e, "fetch failed");
    }
  };
  const toggle = h(
    "div",
    { className: "flex items-center gap-1 self-start rounded border p-0.5", style: { borderColor: stroke } },
    chained ? seg(mode, "change", "the change (this push adds, rebase excluded)", setMode) : seg(mode, "origin", rebaseOnly ? "origin \u2192 local (the rebase)" : "origin \u2192 local (what the push overwrites)", setMode),
    seg(mode, "base", "vs base (what the whole branch changes)", setMode),
    chained ? seg(mode, "rebase", "the rebase (what the base branch brings under the branch)", setMode) : null
  );
  if (q2.isLoading) return h("div", { className: "flex flex-col gap-2" }, toggle, h("div", { className: "text-xs p-2", style: sub }, "computing diff"));
  if (q2.error) return h("div", { className: "flex flex-col gap-2" }, toggle, h("div", { className: "text-xs p-2", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error)));
  return h("div", { className: "flex flex-col gap-2" }, toggle, h(DiffView, { data: q2.data, onFetch: mode === "origin" || mode === "rebase" ? fetchOrigin : null }));
}

// src/views/outbox.js
import { useState as useState9, useEffect as useEffect6 } from "react";

// src/views/qa.js
import { useState as useState4, useEffect as useEffect3 } from "react";
var fmtSize = (n) => n > 1e6 ? (n / 1e6).toFixed(1) + " MB" : n > 1e3 ? Math.round(n / 1e3) + " KB" : n + " B";
var verdictMark = (v) => v === "pass" ? { t: "\u2705 pass", c: "var(--ui-success, #2a9d5c)" } : v === "fail" ? { t: "\u274C fail", c: "var(--ui-danger, #d33)" } : v === "warn" ? { t: "\u26A0 partial", c: "var(--ui-warning, #c98a00)" } : { t: v, c: "var(--ui-text-tertiary)" };
var blobCache = /* @__PURE__ */ new Map();
async function mediaUrl(path) {
  if (blobCache.has(path)) return blobCache.get(path);
  const f = await CTX.rest("/qa-file?path=" + encodeURIComponent(path));
  if (f.kind !== "media") return f;
  const bin = atob(f.b64);
  const arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([arr], { type: f.mime }));
  const v = { kind: "media", url, mime: f.mime, size: f.size };
  blobCache.set(path, v);
  return v;
}
function Viewer({ file, onClose }) {
  const [data, setData] = useState4(null);
  const [err, setErr] = useState4(null);
  useEffect3(() => {
    setData(null);
    setErr(null);
    mediaUrl(file.path).then(setData).catch((e) => setErr(String(e.message || e)));
  }, [file.path]);
  const body = err ? h("div", { className: "text-xs", style: { color: "var(--ui-danger, #d33)" } }, err) : !data ? h("div", { className: "text-xs", style: sub }, "loading") : data.kind === "media" && data.mime.startsWith("image/") ? h("img", { src: data.url, style: { maxWidth: "100%", maxHeight: "70vh", objectFit: "contain", border: `1px solid ${stroke}`, borderRadius: 4 } }) : data.kind === "media" && data.mime.startsWith("video/") ? h("video", { src: data.url, controls: true, autoPlay: false, style: { maxWidth: "100%", maxHeight: "70vh", border: `1px solid ${stroke}`, borderRadius: 4 } }) : data.kind === "media" ? h("iframe", { src: data.url, title: file.rel, style: { width: "100%", height: "70vh", border: `1px solid ${stroke}`, borderRadius: 4 } }) : data.html ? h(RichMd, { className: "rounded border px-3 py-1", style: { borderColor: stroke }, html: data.html }) : h("pre", { className: "whitespace-pre-wrap rounded border p-2 text-xs", style: { ...mono, borderColor: stroke, maxHeight: "70vh", overflow: "auto" } }, data.text);
  return h(
    "div",
    { className: "flex flex-col gap-1 rounded border p-2", style: { borderColor: "var(--ui-accent)" } },
    h(
      "div",
      { className: "flex items-center gap-2 text-xs" },
      h("span", { className: "font-medium truncate", style: mono, title: file.path }, file.rel || file.path.split("/").slice(-2).join("/")),
      h("span", { style: sub }, fmtSize(file.size || 0)),
      h("span", { className: "ml-auto flex gap-1" }, btn("Reveal", () => CTX.os.revealPath(file.path)), btn("Open", () => openFile(file.path)), btn("\u2715", onClose))
    ),
    body
  );
}
function Run({ run, ticket, onView, selected, names }) {
  const [open, setOpen] = useState4(true);
  const named = runNames(names);
  const r = run.results;
  const byRel = Object.fromEntries(run.files.map((f) => [f.rel, f]));
  const resolve = (rel) => {
    const k = evidenceRel(rel, named.evidence);
    if (byRel[k]) return byRel[k];
    const pre = k.replace(/\*.*$/, "");
    const hit = run.files.find((f) => f.rel.startsWith(pre) || f.rel.split("/").pop().startsWith(pre));
    return hit || { path: run.dir + "/" + rel.replace(/^\.?\//, ""), rel: k, kind: "other", size: 0 };
  };
  const counts = r ? { pass: r.rows.filter((x) => x.verdict === "pass").length, fail: r.rows.filter((x) => x.verdict === "fail").length, warn: r.rows.filter((x) => x.verdict === "warn").length } : null;
  const media = run.files.filter((f) => f.kind === "image" || f.kind === "video" || f.kind === "pdf");
  return h(
    "div",
    { className: "rounded border", style: { borderColor: stroke } },
    h(
      "div",
      { className: "flex items-center gap-2 px-2 py-1 text-xs cursor-pointer", onClick: () => setOpen(!open), style: { background: "rgba(127,127,127,.08)" } },
      h("span", null, open ? "\u25BE" : "\u25B8"),
      h("span", { className: "font-medium" }, run.name.replace("test_run_", named.title + " ")),
      r ? h("span", { style: sub, title: r.date_detail || "" }, r.date || "") : h("span", { style: sub }, "no " + named.results),
      counts ? h(Counts, { c: counts, total: r.rows.length }) : null,
      h("span", { className: "ml-auto", style: sub }, `${run.files.length} files \xB7 ${media.length} media`),
      btn("Reveal", () => CTX.os.revealPath(run.dir)),
      btn("Open", () => openFile(run.dir + "/" + named.results))
    ),
    open ? h(
      "div",
      { className: "flex flex-col gap-2 p-2" },
      r && (r.meta.Environment || r.meta["Under test"]) ? h(
        "div",
        { className: "text-xs flex flex-col gap-0.5" },
        r.meta["Under test"] ? h("div", null, h("span", { style: sub }, "under test: "), r.meta["Under test"]) : null,
        r.meta.Environment ? h("div", null, h("span", { style: sub }, "environment: "), r.meta.Environment) : null,
        r.meta["Cypress gate"] ? h("div", null, h("span", { style: sub }, "cypress gate: "), r.meta["Cypress gate"]) : null
      ) : null,
      r && r.rows.length ? h(
        "div",
        { className: "grid gap-x-2 gap-y-1 text-xs", style: { gridTemplateColumns: "1.5rem 1fr 5rem minmax(10rem, 1fr)" } },
        h("div", { style: sub }, "#"),
        h("div", { style: sub }, "scenario"),
        h("div", { style: sub }, "result"),
        h("div", { style: sub }, "evidence"),
        ...r.rows.flatMap((row) => {
          const m = verdictMark(row.verdict);
          return [
            h("div", { key: "n" + row.n, style: mono }, row.n),
            h("div", { key: "s" + row.n, title: row.note }, row.scenario, row.note ? h("span", { style: sub }, " \u2014 " + row.note) : null),
            h("div", { key: "r" + row.n, style: { color: m.c } }, m.t),
            h("div", { key: "e" + row.n, className: "flex flex-wrap gap-1" }, ...row.evidence.map((e) => {
              const f = resolve(e.rel);
              const active = selected && selected.path === f.path;
              return h("button", { key: e.rel, type: "button", onClick: () => onView(f), title: f.path, className: "rounded border px-1 text-[0.6875rem]", style: { borderColor: active ? "var(--ui-accent)" : stroke, color: f.kind === "image" ? "var(--ui-accent)" : f.kind === "video" ? "var(--ui-success, #2a9d5c)" : "var(--ui-text-secondary)" } }, (f.kind === "image" ? "\u{1F5BC} " : f.kind === "video" ? "\u25B6 " : f.kind === "pdf" ? "\u{1F4C4} " : "") + e.label);
            }))
          ];
        })
      ) : null,
      media.length ? h("div", { className: "flex flex-wrap gap-1 text-xs" }, h("span", { style: sub }, "all media:"), ...media.map((f) => h("button", { key: f.rel, type: "button", onClick: () => onView(f), title: `${f.rel} \xB7 ${fmtSize(f.size)}`, className: "rounded border px-1 text-[0.6875rem]", style: { borderColor: selected && selected.path === f.path ? "var(--ui-accent)" : stroke } }, (f.kind === "image" ? "\u{1F5BC} " : f.kind === "video" ? "\u25B6 " : "\u{1F4C4} ") + f.rel.split("/").pop()))) : null,
      run.readme ? h(RichMd, { className: "text-xs", html: run.readme }) : null,
      r ? Object.entries(r.sections).map(([k, html]) => h("details", { key: k, className: "text-xs" }, h("summary", { className: "cursor-pointer", style: sub }, k), h(RichMd, { className: "pl-2", html }))) : null
    ) : null
  );
}
function Evidence({ ticket }) {
  const q2 = useQuery({ queryKey: ["cockpit", "qa", ticket], queryFn: () => CTX.rest("/qa?ticket=" + encodeURIComponent(ticket)), refetchInterval: 3e4, retry: 1 });
  const [file, setFile] = useState4(null);
  if (q2.isLoading) return h("div", { className: "p-2 text-xs", style: sub }, "loading evidence");
  if (q2.error) return h("div", { className: "p-2 text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  const d = q2.data;
  if (!d.dir) return h("div", { className: "p-2 text-xs", style: sub }, `No qa/${ticket} folder yet: the tester lane has not run a plan for this ticket.`);
  return h(
    "div",
    { className: "flex flex-col gap-2" },
    h(
      "div",
      { className: "text-xs flex items-center gap-2" },
      h("span", { style: sub }, d.dir),
      btn("Reveal", () => CTX.os.revealPath(d.dir)),
      d.scenarios ? h("details", { className: "ml-auto" }, h("summary", { className: "cursor-pointer", style: sub }, `test plan (${runNames(d.names).plan})`), h(RichMd, { className: "rounded border px-3 py-1 mt-1", style: { borderColor: stroke }, html: d.scenarios })) : null
    ),
    file ? h(Viewer, { file, onClose: () => setFile(null) }) : null,
    ...d.runs.map((run) => h(Run, { key: run.name, run, ticket, onView: setFile, selected: file, names: d.names })),
    !d.runs.length ? h("div", { className: "text-xs", style: sub }, "No test runs yet.") : null,
    d.review.length ? h("div", { className: "text-xs flex flex-wrap gap-1 items-center" }, h("span", { style: sub }, "review files:"), ...d.review.map((f) => h("button", { key: f.rel, type: "button", onClick: () => setFile(f), className: "rounded border px-1 text-[0.6875rem]", style: { borderColor: stroke } }, f.rel))) : null
  );
}
var QA_COLS = "6rem 3.5rem 4.5rem 6.5rem 1fr 4rem";
function Counts({ c, total }) {
  const cell = (n, glyph, color) => h("div", { className: "text-right whitespace-nowrap", style: { color: n ? color : "var(--ui-text-quaternary)", fontVariantNumeric: "tabular-nums" } }, n ? `${n} ${glyph}` : "\u2013");
  return h(
    "div",
    { className: "grid gap-x-3", style: { gridTemplateColumns: "3rem 3rem 3rem 3.5rem" } },
    cell(c.pass || 0, "\u2705", "var(--ui-success, #2a9d5c)"),
    cell(c.fail || 0, "\u274C", "var(--ui-danger, #d33)"),
    cell(c.warn || 0, "\u26A0", "var(--ui-warning, #c98a00)"),
    h("div", { className: "text-right whitespace-nowrap", style: { ...sub, fontVariantNumeric: "tabular-nums" } }, total ? `of ${total}` : "\u2013")
  );
}
function QaIndex() {
  const q2 = useQuery({ queryKey: ["cockpit", "qa", ""], queryFn: () => CTX.rest("/qa"), refetchInterval: 6e4, retry: 1 });
  const [selected, setSelected] = useState4(null);
  if (q2.isLoading) return h("div", { className: "p-3 text-xs", style: sub }, "loading");
  if (q2.error) return h("div", { className: "p-3 text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  return h(SplitList, {
    cols: QA_COLS,
    labels: ["ticket", ">runs", "last run", "date", h("div", { className: "grid gap-x-3", style: { gridTemplateColumns: "3rem 3rem 3rem 3.5rem" } }, h("div", { className: "text-right" }, "pass"), h("div", { className: "text-right" }, "fail"), h("div", { className: "text-right" }, "partial"), h("div", { className: "text-right" }, "total")), ">age"],
    rows: q2.data.tickets,
    selected,
    onSelect: setSelected,
    empty: "No test runs under qa/.",
    renderRow: (t) => trow(QA_COLS, { key: t.ticket, onClick: () => setSelected(selected === t.ticket ? null : t.ticket), selected: selected === t.ticket, children: [
      h("div", { key: "t", className: "font-medium truncate" }, (t.ticket || "").toUpperCase()),
      h("div", { key: "r", className: "text-right", style: mono }, t.runs || 0),
      h("div", { key: "l", style: mono }, (t.last_run || "").replace("test_run_", "#")),
      h("div", { key: "d", className: "truncate", style: sub, title: t.date_detail || t.date }, t.date || "\u2013"),
      h("div", { key: "s" }, h(Counts, { c: t.counts || {}, total: t.scenarios })),
      h("div", { key: "a", className: "text-right truncate", style: sub }, t.mtime ? ago(new Date(t.mtime * 1e3).toISOString()) : "")
    ] }),
    detail: selected ? h("div", { className: "flex flex-col gap-3 p-3" }, detailHead(selected.toUpperCase(), null, "test runs and evidence"), h(Evidence, { ticket: selected })) : null
  });
}

// src/views/demo.js
import { useState as useState7 } from "react";

// src/views/chat.js
import { useState as useState5, useEffect as useEffect4, useRef, useMemo as useMemo3 } from "react";
var termSeq = 0;
function TerminalModal({ ticket, from, card, onClose }) {
  useEffect4(() => {
    window.__cockpitModalOpen = true;
    return () => {
      window.__cockpitModalOpen = false;
    };
  }, []);
  const [id] = useState5(() => "tm" + ++termSeq);
  const frame = useRef(null);
  const [state, setState] = useState5({ phase: "opening" });
  const [confirmReset, setConfirmReset] = useState5(false);
  const off = useRef(0);
  const ready = useRef(false);
  const size = useRef(null);
  const send = (msg) => {
    const w = frame.current && frame.current.contentWindow;
    if (w) w.postMessage(Object.assign({ cockpitTerm: id }, msg), "*");
  };
  const open = async (reset) => {
    setState({ phase: "opening" });
    try {
      const sz = size.current || { cols: 120, rows: 36 };
      const r = await post("/chat-open", { ticket, from: from || void 0, card: card || void 0, reset: Boolean(reset), cols: sz.cols, rows: sz.rows });
      off.current = r.offset || 0;
      setState({ phase: "open", ...r });
      if (ready.current) send({ type: "data", b64: r.replay || "", clear: true });
      if (size.current) {
        try {
          await post("/chat-resize", { ticket, cols: size.current.cols, rows: size.current.rows });
        } catch (err) {
        }
      }
    } catch (e) {
      setState({ phase: "error", error: String(e.message || e) });
    }
  };
  useEffect4(() => {
    open(false);
  }, [ticket]);
  useEffect4(() => {
    const onMsg = async (e) => {
      const d = e.data || {};
      if (d.cockpitTerm !== id) return;
      if (d.type === "ready") {
        ready.current = true;
        if (state.phase === "open") {
          const r = await CTX.rest(`/chat-read?ticket=${encodeURIComponent(ticket)}&offset=0`);
          off.current = r.offset;
          send({ type: "data", b64: r.data || "", clear: true });
        }
      } else if (d.type === "input") {
        try {
          await post("/chat-write", { ticket, data: d.b64 });
        } catch (err) {
          setState((s) => ({ ...s, phase: "error", error: String(err.message || err) }));
        }
      } else if (d.type === "resize") {
        size.current = { cols: d.cols, rows: d.rows };
        try {
          await post("/chat-resize", { ticket, cols: d.cols, rows: d.rows });
        } catch (err) {
        }
      }
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, [id, ticket, state.phase]);
  useEffect4(() => {
    if (state.phase !== "open") return;
    let stop = false;
    const tick = async () => {
      if (stop) return;
      try {
        const r = await CTX.rest(`/chat-read?ticket=${encodeURIComponent(ticket)}&offset=${off.current}`);
        if (stop) return;
        if (r.gone) {
          setState((s) => ({ ...s, phase: "ended" }));
          return;
        }
        if (r.data) {
          off.current = r.offset;
          if (ready.current) send({ type: "data", b64: r.data });
        }
        if (!r.alive) {
          setState((s) => ({ ...s, phase: "ended" }));
          return;
        }
      } catch (e) {
      }
      setTimeout(tick, 120);
    };
    tick();
    return () => {
      stop = true;
    };
  }, [state.phase, ticket]);
  useEffect4(() => {
    const k = (e) => {
      if (e.key === "Escape" && e.target === document.body) onClose();
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  const page = `<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/css/xterm.css"><style>html,body{margin:0;height:100%;background:#0d1117;overflow:hidden}#t{position:absolute;inset:0;padding:6px}</style></head><body><div id="t"></div>
<script src="https://cdn.jsdelivr.net/npm/@xterm/xterm@5.5.0/lib/xterm.js"><\/script><script src="https://cdn.jsdelivr.net/npm/@xterm/addon-fit@0.10.0/lib/addon-fit.js"><\/script>
<script>
const ID = ${JSON.stringify(id)}; const post = (m) => parent.postMessage(Object.assign({ cockpitTerm: ID }, m), '*');
const enc = (s) => { const b = new TextEncoder().encode(s); let x = ''; for (const c of b) x += String.fromCharCode(c); return btoa(x) };
const dec = (b64) => { const bin = atob(b64); const a = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i); return a };
const term = new Terminal({ cursorBlink: true, fontSize: 13, fontFamily: 'Menlo, ui-monospace, monospace', theme: { background: '#0d1117', foreground: '#d0d7de', cursor: '#58a6ff' }, scrollback: 20000, allowProposedApi: true });
const fit = new FitAddon.FitAddon(); term.loadAddon(fit); term.open(document.getElementById('t')); fit.fit(); term.focus();
term.onData((d) => post({ type: 'input', b64: enc(d) }));
const sendSize = () => post({ type: 'resize', cols: term.cols, rows: term.rows });
new ResizeObserver(() => { try { fit.fit(); sendSize() } catch (e) {} }).observe(document.getElementById('t'));
window.addEventListener('message', (e) => { const d = e.data || {}; if (d.cockpitTerm !== ID) return; if (d.type === 'data') { if (d.clear) term.reset(); term.write(dec(d.b64)) } if (d.type === 'focus') term.focus() });
post({ type: 'ready' }); sendSize();
<\/script></body></html>`;
  const src = useMemo3(() => "data:text/html;charset=utf-8," + encodeURIComponent(page), [id]);
  const st = state;
  return h(
    "div",
    { onClick: onClose, style: { position: "fixed", inset: 0, zIndex: 1e3, background: "rgba(0,0,0,.72)", display: "flex", alignItems: "center", justifyContent: "center", padding: "2vh 2vw" } },
    h(
      "div",
      { onClick: (e) => {
        e.stopPropagation();
        send({ type: "focus" });
      }, className: "rounded-lg border flex flex-col", style: { borderColor: stroke, background: "#0d1117", width: "96vw", height: "96vh", overflow: "hidden" } },
      h(
        "div",
        { className: "flex items-center gap-2 px-3 py-1.5 text-xs", style: { borderBottom: `1px solid ${stroke}`, background: "var(--ui-bg-elevated, #1e1e1e)" } },
        h("span", { className: "font-medium" }, ticket === "own" ? "coding tool \xB7 yours" : `${ticket} \xB7 coding tool`),
        st.session ? h("span", { style: mono, title: "your session for this ticket; it persists until the flow ends" }, st.session.slice(0, 8)) : null,
        st.forked_from ? h("span", { style: sub }, `forked from the run ${st.forked_from.slice(0, 8)}`) : st.cwd ? h("span", { style: { ...mono, ...sub }, title: st.cwd }, st.cwd) : null,
        st.phase === "open" ? h("span", { style: { color: st.alive ? "var(--ui-success, #2a9d5c)" : "var(--ui-warning, #c98a00)" } }, st.attached ? "\u25CF re-attached" : "\u25CF started") : st.phase === "ended" ? h("span", { style: { color: "var(--ui-warning, #c98a00)" } }, "the process ended \xB7 open again to resume") : st.phase === "error" ? h("span", { style: { color: "var(--ui-danger, #d33)" } }, st.error) : h("span", { style: sub }, "opening"),
        h(
          "span",
          { className: "ml-auto flex items-center gap-1" },
          st.phase === "ended" ? btn("Resume", () => open(false), { accent: true }) : null,
          confirmReset ? h("span", { className: "flex items-center gap-1" }, h("span", { style: { color: "var(--ui-warning, #c98a00)" } }, "start a new chat from the latest run? this one stays on disk"), btn("Yes", () => {
            setConfirmReset(false);
            open(true);
          }, { danger: true }), btn("No", () => setConfirmReset(false))) : btn("Start over from latest run", () => setConfirmReset(true), { title: "fork a fresh chat from the latest run of this ticket; the current conversation stays on disk" }),
          btn("End process", async () => {
            try {
              await post("/chat-end", { ticket });
              setState((s) => ({ ...s, phase: "ended" }));
            } catch (e) {
            }
          }, { title: "stop the terminal process; the conversation stays and resumes next time" }),
          btn("\u2715 close", onClose, { title: "hide the terminal; the chat keeps running" })
        )
      ),
      h("div", { style: { flex: 1, minHeight: 0 } }, h(SandboxedFrame, { ref: frame, src, title: "chat " + ticket, style: { width: "100%", height: "100%", border: 0, display: "block" } }))
    )
  );
}
function ChatButton({ ticket, from, card, label }) {
  const [open, setOpen] = useState5(false);
  const q2 = useQuery({ queryKey: ["cockpit", "chat-state", ticket, card || ""], queryFn: () => CTX.rest("/chat-state?ticket=" + encodeURIComponent(ticket) + (card ? "&card=" + encodeURIComponent(card) : "")), refetchInterval: 15e3, retry: 0, enabled: Boolean(ticket) });
  if (!ticket) return null;
  const st = q2.data || {};
  const best = st.best || {};
  const text = label || (st.exists ? st.running ? "\u25CF Chat" : "Chat" : "Chat");
  const title = ticket === "own" ? "your own coding tool in the workspace, like one started in a shell: outside every flow, one conversation that persists and resumes here" : st.exists ? `your session ${(st.session || "").slice(0, 8)} (${st.forked_source ? "forked from " + st.forked_source : "fresh"}), since ${st.created ? ago(st.created) + " ago" : ""}` : best.session ? `opens an interactive coding tool forked from ${best.source} (${best.session.slice(0, 8)}, its full context); the chat persists until the flow ends` : `opens a fresh interactive coding tool in ${best.cwd || "the ticket folder"}; the chat persists until the flow ends`;
  return h(
    "span",
    null,
    btn(text, () => setOpen(true), { accent: !st.exists, title }),
    open ? h(TerminalModal, { ticket, from, card, onClose: () => setOpen(false) }) : null
  );
}

// src/lib/secret.js
import { useState as useState6, useEffect as useEffect5, useRef as useRef2 } from "react";
var copy = async (text, what) => {
  try {
    await CTX.os.writeClipboard(text);
    host.notify({ kind: "info", message: `${what} copied` });
  } catch (e) {
    host.notifyError(e, "copy failed");
  }
};
var copyBtn = (text, what) => h("button", { type: "button", onClick: (e) => {
  e.stopPropagation();
  copy(text, what);
}, title: `copy ${what}`, className: "rounded px-1.5 py-0.5 text-[0.6875rem]", style: { border: `1px solid ${stroke}`, color: "var(--ui-accent)" } }, "\u29C9 copy");
function CredRows({ username, password }) {
  const [show, setShow] = useState6(false);
  return h(
    "div",
    { className: "grid items-center gap-x-3 gap-y-1", style: { gridTemplateColumns: "6rem 1fr auto" } },
    h("span", { style: sub }, "username"),
    h("span", { style: mono }, username),
    copyBtn(username, "username"),
    h("span", { style: sub }, "password"),
    h("span", { style: mono }, show ? password : "\u2022".repeat(12), " ", h("button", { type: "button", onClick: () => setShow(!show), className: "text-[0.6875rem]", style: { color: "var(--ui-text-tertiary)" } }, show ? "hide" : "show")),
    copyBtn(password, "password")
  );
}
var POOL = { letters: "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ", digits: "23456789", symbols: "!@#$%^&*-_=+?" };
var genPassword = (length = 20, symbols = true) => {
  const pools = [POOL.letters, POOL.digits, ...symbols ? [POOL.symbols] : []];
  const all = pools.join("");
  const pick = (set) => {
    const b = new Uint32Array(1);
    const max = Math.floor(4294967296 / set.length) * set.length;
    do {
      crypto.getRandomValues(b);
    } while (b[0] >= max);
    return set[b[0] % set.length];
  };
  const out = pools.map(pick);
  while (out.length < length) out.push(pick(all));
  for (let i = out.length - 1; i > 0; i--) {
    const r = new Uint32Array(1);
    crypto.getRandomValues(r);
    const k = r[0] % (i + 1);
    [out[i], out[k]] = [out[k], out[i]];
  }
  return out.join("");
};
function SecretField({ label, reveal, disabled, why, multiline, card }) {
  const [value, setValue] = useState6(null);
  const [busy, setBusy] = useState6(false);
  const timer = useRef2(null);
  const hide = () => {
    clearTimeout(timer.current);
    setValue(null);
  };
  useEffect5(() => hide, []);
  const open = async (keep) => {
    if (busy) return null;
    setBusy(true);
    try {
      const r = await reveal();
      if (keep) {
        setValue(r.value);
        clearTimeout(timer.current);
        timer.current = setTimeout(hide, (r.expires_in || 30) * 1e3);
      }
      return r.value;
    } catch (e) {
      host.notifyError(e, `${label} could not be shown`);
      return null;
    } finally {
      setBusy(false);
    }
  };
  const copyIt = async () => {
    const v = value !== null ? value : await open(false);
    if (v !== null && v !== void 0) await copy(v, label);
  };
  const off = Boolean(disabled);
  const small = { color: "var(--ui-text-tertiary)" };
  return h(
    "div",
    { className: "flex items-start gap-2" },
    value !== null ? h("span", { style: { ...mono, whiteSpace: multiline ? "pre-wrap" : "normal", wordBreak: "break-all" } }, value) : busy && card ? h("span", { style: { color: "var(--ui-warning, #c98a00)" } }, "touch your security key if it blinks\u2026") : h("span", { style: mono }, "\u2022".repeat(12)),
    h("button", { type: "button", disabled: off || busy, title: off ? why : "", onClick: () => value !== null ? hide() : open(true), className: "text-[0.6875rem] disabled:opacity-40", style: small }, value !== null ? "hide" : "show"),
    h("button", { type: "button", disabled: off || busy, title: off ? why : `copy ${label}`, onClick: copyIt, className: "rounded px-1.5 py-0.5 text-[0.6875rem] disabled:opacity-40", style: { border: `1px solid ${stroke}`, color: "var(--ui-accent)" } }, "\u29C9 copy")
  );
}

// src/views/demo.js
function StagingDemo({ d }) {
  const open = (url) => openWeb(url);
  const steps = d.steps || [];
  const apps = d.apps || [];
  return h(
    Section,
    { title: "Demo \xB7 staging", open: steps.length > 0, extra: (d.links || []).slice(0, 2).map((l) => h("button", { key: l.url, type: "button", onClick: () => open(l.url), title: l.url, className: "rounded px-1.5 py-0.5 text-[0.6875rem]", style: { border: `1px solid ${stroke}`, color: "var(--ui-accent)" } }, "open " + (l.label || "link"))) },
    h(
      "div",
      { className: "cockpit-staging flex flex-col gap-3 text-xs" },
      apps.length ? h("div", { className: "flex flex-wrap gap-3" }, ...apps.map((a) => h("span", { key: a.name, className: "flex items-center gap-1" }, h("span", { style: { color: a.up ? "var(--ui-success, #2a9d5c)" : "var(--ui-text-quaternary)" } }, a.up ? "\u25CF" : "\u25CB"), a.name))) : null,
      (d.links || []).length ? h(
        "div",
        { className: "grid items-center gap-x-3 gap-y-1", style: { gridTemplateColumns: "12rem 1fr auto" } },
        ...d.links.flatMap((l) => [h("span", { key: l.url + "l" }, l.label), h("a", { key: l.url + "u", href: l.url, onClick: (e) => {
          e.preventDefault();
          open(l.url);
        }, className: "truncate", style: { ...mono, color: "var(--ui-accent)" } }, l.url), h("span", { key: l.url + "c", className: "flex justify-end" }, copyBtn(l.url, "link"))])
      ) : h("div", { style: sub }, "no link recorded yet"),
      steps.length ? h(
        "div",
        { className: "flex flex-col gap-1 rounded border px-2.5 py-2", style: { borderColor: "var(--ui-warning, #c98a00)" } },
        h("div", { className: "cockpit-head", style: { color: "var(--ui-warning, #c98a00)" } }, "your steps"),
        h("ol", { className: "list-decimal pl-5 flex flex-col gap-0.5" }, ...steps.map((s, i) => h("li", { key: i }, s)))
      ) : null,
      h(
        "div",
        { className: "flex flex-col gap-1 rounded border px-2.5 py-2", style: { borderColor: stroke } },
        h("div", { className: "cockpit-head" }, "login on staging (the test account)"),
        d.login ? h(CredRows, { username: d.login.username, password: d.login.password }) : h("div", { style: { color: "var(--ui-warning, #c98a00)" } }, d.login_error || "no login"),
        h("div", { style: sub }, "One browser session is shared across these origins. A staging test account only.")
      ),
      d.notes ? h("div", { style: sub }, d.notes) : null
    )
  );
}
function SessionCard({ ticket }) {
  const q2 = useQuery({ queryKey: ["cockpit", "session-card", ticket], queryFn: () => CTX.rest("/session-card?ticket=" + encodeURIComponent(ticket)), refetchInterval: 2e4, retry: 0, enabled: Boolean(ticket) });
  const [pick, setPick] = useState7("");
  const [cred, setCred] = useState7(null);
  const [busy, setBusy] = useState7(false);
  const d = q2.data;
  if (!ticket || !d || !d.open) return null;
  const label = pick || d.default;
  const chosen = (d.logins || []).find((l) => l.label === label);
  const held = d.current && chosen && d.current.username === chosen.user ? { username: d.current.username, password: d.current.password } : null;
  const shown = cred && cred.label === label ? cred : held;
  const get = async () => {
    if (!chosen) return;
    setBusy(true);
    try {
      const r = await post("/session-login", { ticket, slot: d.slot, user: chosen.user });
      setCred({ label, username: r.user, password: r.password });
    } catch (e) {
      host.notifyError(e, "login failed");
    } finally {
      setBusy(false);
    }
  };
  const open = (url) => openWeb(url);
  return h(
    Section,
    { title: `Manual session \xB7 slot ${d.slot}`, open: true },
    h(
      "div",
      { className: "flex flex-col gap-3 text-xs", "data-session-card": d.slot },
      h(
        "div",
        { className: "grid items-center gap-x-3 gap-y-1", style: { gridTemplateColumns: "9rem 1fr auto" } },
        ...(d.apps || []).flatMap((a) => [
          h("span", { key: a.name + "n" }, a.name),
          h("a", { key: a.name + "u", href: a.url, onClick: (e) => {
            e.preventDefault();
            open(a.url);
          }, className: "truncate", style: { ...mono, color: "var(--ui-accent)" } }, a.url),
          h("span", { key: a.name + "b", className: "flex justify-end" }, copyBtn(a.url, a.name + " URL"))
        ])
      ),
      (d.logins || []).length ? h(
        "div",
        { className: "flex flex-col gap-1 rounded border px-2.5 py-2", style: { borderColor: stroke } },
        h(
          "div",
          { className: "flex items-center gap-2" },
          h("span", { className: "cockpit-head" }, "login on the slot"),
          selectBox(label, setPick, d.logins.map((l) => [l.label, `${l.label} \xB7 ${l.user}`])),
          h("span", { className: "ml-auto" }, btn(busy ? "working\u2026" : "Get password", get, { title: "set a password for this user on the slot database only" }))
        ),
        shown ? h(CredRows, { username: shown.username, password: shown.password }) : h("div", { style: sub }, "no password yet for this user: Get password")
      ) : null
    )
  );
}
function DemoSection({ ticket }) {
  const qc = useQueryClient();
  const q2 = useQuery({ queryKey: ["cockpit", "demo", ticket], queryFn: () => CTX.rest("/demo?ticket=" + encodeURIComponent(ticket)), refetchInterval: 2e4, retry: 0, enabled: Boolean(ticket) });
  const [busy, setBusy] = useState7("");
  const d = q2.data;
  if (ticket && d && d.env === "staging") return h(StagingDemo, { d });
  if (!ticket || !d || !d.slot) return null;
  const refresh = () => qc.invalidateQueries({ queryKey: ["cockpit", "demo", ticket] });
  const open = (url) => openWeb(url);
  const upApps = (d.apps || []).filter((a) => a.up && a.name !== "API");
  const act = async (key, path, body, msg) => {
    setBusy(key);
    try {
      const r = await post(path, body);
      host.notify({ kind: "success", message: msg || r && r.out || "done" });
      refresh();
    } catch (e) {
      host.notifyError(e, "failed");
    } finally {
      setBusy("");
    }
  };
  const login = d.login;
  return h(
    Section,
    { title: `Demo \xB7 slot ${d.slot}`, extra: upApps.map((a) => h("button", { key: a.name, type: "button", onClick: () => open(a.url), title: a.url, className: "rounded px-1.5 py-0.5 text-[0.6875rem]", style: { border: `1px solid ${stroke}`, color: "var(--ui-accent)" } }, a.name + " \u2197")) },
    h(
      "div",
      { className: "flex flex-col gap-3 text-xs" },
      h(
        "div",
        { className: "grid items-center gap-x-3 gap-y-1", style: { gridTemplateColumns: "9rem 1fr auto" } },
        ...(d.apps || []).flatMap((a) => [
          h("span", { key: a.name + "n", className: "flex items-center gap-1.5" }, h("span", { style: { color: a.up ? "var(--ui-success, #2a9d5c)" : "var(--ui-text-quaternary)" } }, a.up ? "\u25CF" : "\u25CB"), a.name),
          a.up ? h("a", { key: a.name + "u", href: a.url, onClick: (e) => {
            e.preventDefault();
            open(a.url);
          }, className: "truncate", style: { ...mono, color: "var(--ui-accent)" } }, a.url) : h("span", { key: a.name + "u", className: "truncate", style: { ...mono, color: "var(--ui-text-tertiary)" } }, a.url),
          h("span", { key: a.name + "b", className: "flex justify-end gap-1" }, a.up ? copyBtn(a.url, a.name + " URL") : a.name === "API" ? h("span", { style: sub }, "slot stack down") : a.worktree ? btn(busy === a.repo ? "starting\u2026" : "Start", () => act(a.repo, "/demo-start", { ticket, repo: a.repo, slot: d.slot }, `${a.name} starting on slot ${d.slot} (about a minute)`), { title: `cockpit slot start ${d.slot} ${a.repo}` }) : h("span", { style: sub }, "no worktree"))
        ])
      ),
      h(
        "div",
        { className: "flex flex-col gap-1 rounded border px-2.5 py-2", style: { borderColor: stroke } },
        h("div", { className: "cockpit-head" }, "login on the slot (its own data copy)"),
        login ? h(CredRows, { username: login.username, password: login.password }) : h("div", { style: { color: "var(--ui-warning, #c98a00)" } }, d.login_error || "no login yet"),
        login && login.twofa ? h("div", { style: { color: "var(--ui-warning, #c98a00)" } }, "This user has 2FA enabled: the login asks for a code.") : null,
        h(
          "div",
          { className: "flex items-center gap-2", style: sub },
          login && login.set_at ? h("span", null, `set ${ago(login.set_at)} ago on slot ${d.slot}; a slot reset restores the original`) : null,
          h("span", { className: "ml-auto" }, btn(busy === "login" ? "working\u2026" : "New password", () => act("login", "/demo-login", { ticket, user: login && login.username || d.account || "", slot: d.slot }, "new demo password set on the slot"), { title: "set a fresh password for this user on the slot database only" }))
        )
      ),
      (d.links || []).length ? h(
        "div",
        { className: "flex flex-col gap-1" },
        h("div", { className: "cockpit-head" }, "where to look (recorded by the lanes)"),
        ...d.links.map((l, i) => h("div", { key: i, className: "flex items-center gap-2" }, h("a", { href: l.url, onClick: (e) => {
          e.preventDefault();
          open(l.url);
        }, style: { color: "var(--ui-accent)" } }, l.label + " \u2197"), h("span", { className: "truncate", style: { ...mono, ...sub } }, l.url)))
      ) : null,
      d.notes ? h("div", { style: sub }, d.notes) : null
    )
  );
}
var ticketOf = (title) => ((title || "").match(/^\s*([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)/) || [])[1] || "";
var intentCard = (r) => r && r.card_id && /^t_[0-9a-f]+$/.test(r.card_id) ? r.card_id : void 0;
function TicketTools({ ticket, card, part }) {
  if (!ticket) return null;
  if (part === "chat") return h(
    "div",
    { className: "flex flex-wrap items-center gap-2" },
    h(ChatButton, { ticket, card }),
    btn("Open IDE", () => openIde({ ticket }), { title: "the IDE on the ticket's worktrees: every repo of this ticket, bound to its slot" }),
    h("span", { className: "text-xs", style: sub }, `${ticket}${card ? " \xB7 " + card : ""}`)
  );
  return h("div", { className: "flex flex-col gap-3" }, h(SessionCard, { ticket }), h(DemoSection, { ticket }));
}

// src/views/decide.js
import { useState as useState8 } from "react";
var WARN = "var(--ui-warning, #c98a00)";
var decisionText = (hold, choice, note) => {
  const answer = [choice, (note || "").trim()].filter(Boolean).join(" \u2014 ");
  return [`Decision on "${(hold.ask || "").trim()}": ${answer}`, hold.rework ? `Also, from the gatekeeper's hold:
${hold.rework.trim()}` : ""].filter(Boolean).join("\n\n");
};
var afterNote = (r) => ["push-branch", "pr-patch-apply", "open-pr"].includes(r.type) ? "a tester and a reviewer check the result, then the gatekeeper again" : "the gatekeeper checks the result again";
function DecidePanel({ r, onDone }) {
  const hold = r.hold || {};
  const options = hold.options || [];
  const hh = r.hold_html || {};
  const [choice, setChoice] = useState8("");
  const [note, setNote] = useState8("");
  const [busy, setBusy] = useState8(false);
  const ready = Boolean(choice || note.trim());
  const send = async () => {
    if (!ready || busy) return;
    haptic("tap");
    setBusy(true);
    try {
      const res = await post("/return", { id: r.id, instruction: decisionText(hold, choice, note) });
      host.notify({ kind: "success", title: `${r.id}: decision sent to ${r.created_by || "the lane"}`, message: res.out });
      if (onDone) onDone();
    } catch (e) {
      host.notifyError(e, "sending the decision failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "cockpit-decide rounded border px-2.5 py-2 text-xs flex flex-col gap-2", style: { borderColor: WARN, background: "rgba(201,138,0,.07)" } },
    // talk it through first: Chat, attached to the session of the lane that wrote this intent
    h(TicketTools, { ticket: r.ticket, card: intentCard(r), part: "chat" }),
    h("div", { className: "cockpit-head", style: { color: WARN } }, "Your decision"),
    // the gatekeeper writes its ask and reason in markdown; the backend renders them (hold_html), older rows show the text
    hh.ask ? h(RichMd, { className: "font-medium", html: hh.ask }) : h("div", { className: "font-medium whitespace-pre-wrap" }, hold.ask),
    hold.reason ? h("div", { style: sub, className: "flex gap-1" }, h("span", null, "The gatekeeper:"), hh.reason ? h(RichMd, { html: hh.reason }) : h("span", null, hold.reason)) : null,
    options.length ? h("div", { className: "flex flex-col gap-1", role: "radiogroup" }, ...options.map((o, i) => h(
      "label",
      { key: i, className: "cockpit-decide-opt flex cursor-pointer items-start gap-1.5 rounded border px-2 py-1", style: { borderColor: choice === o ? "var(--ui-accent)" : stroke } },
      h("input", { type: "radio", name: "cockpit-decide-" + r.id, checked: choice === o, onChange: () => setChoice(o), className: "mt-0.5" }),
      h("span", null, o)
    ))) : null,
    h(ClearableTextarea, {
      value: note,
      onChange: (e) => setNote(e.target.value),
      rows: 2,
      placeholder: options.length ? "optional: a note for the lane" : "your answer, in a line",
      className: "min-w-0 rounded border bg-transparent px-1.5 py-0.5",
      style: { borderColor: stroke },
      onKeyDown: (e) => {
        if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send();
      }
    }),
    hold.rework ? h(Section, { title: "What the lane also does after your answer" }, hh.rework ? h(RichMd, { html: hh.rework }) : h("div", { className: "whitespace-pre-wrap" }, hold.rework)) : null,
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2" },
      h("button", { type: "button", disabled: !ready || busy, onClick: send, className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "working" : "Send decision (\u2318\u21B5)"),
      h("span", { style: sub }, `It goes back to ${r.created_by || "the lane"} with the rework; ${afterNote(r)}. Nothing leaves the machine.`)
    )
  );
}

// src/views/outbox.js
var waitsText = (w) => w.id === "CI" ? `CI ${w.status}` : `${String(w.id).split("/").pop()} (${w.status})`;
function statusMark(r) {
  if (r.status === "endorsed" && r.waits) return { text: `\u22EF next after ${waitsText(r.waits)}`, color: "var(--ui-text-tertiary)" };
  if (r.status === "endorsed") return { text: "\u2713 endorsed", color: "var(--ui-success, #2a9d5c)" };
  if (r.status === "held") return { text: "\u23F8 held", color: "var(--ui-warning, #c98a00)" };
  if (r.type === "ticket-done" && r.status === "pending") return { text: "\u{1F3C1} awaiting your ack", color: "var(--ui-accent)" };
  if (r.status === "pending") return { text: `\xB7 waiting for ${gateOf(r)}`, color: "var(--ui-text-tertiary)" };
  if (r.status === "returned") return { text: "\u21A9 back in the pipeline", color: "var(--ui-accent)" };
  if (r.status === "posted") return { text: "\u25D4 posted \xB7 check on the forge", color: "var(--ui-warning, #c98a00)" };
  if (r.status === "acknowledged") return { text: "\u{1F3C1} done, acknowledged", color: "var(--ui-text-quaternary)" };
  if (r.status === "reopened") return { text: "\u21BB reopened", color: "var(--ui-text-quaternary)" };
  if (r.status.startsWith("published")) return { text: "\u2197 published", color: "var(--ui-text-quaternary)" };
  return { text: r.status, color: "var(--ui-text-quaternary)" };
}
var rebaseBadge = (r) => r.type === "push-branch" && r.payload && r.payload.rebase_only ? h("span", { className: "ml-1 rounded px-1 text-[0.6875rem] font-medium align-middle whitespace-nowrap", style: { background: "rgba(56,139,253,.18)", color: "var(--ui-accent)", border: "1px solid var(--ui-accent)" }, title: "rebase only: same patches, new base \u2014 CI watch ignores it; publish it before the content push" }, "\u27F3 rebase") : r.type === "push-branch" && r.payload && r.payload.after ? h("span", { className: "ml-1 rounded px-1 text-[0.6875rem] align-middle whitespace-nowrap", style: { background: "rgba(56,139,253,.12)", color: "var(--ui-accent)" }, title: "two steps in one publish: " + r.payload.after + " (rebase only) then this change" + (r.chain ? " \xB7 step 1 is " + r.chain.step1_status : "") }, "\u27F3 rebase + change" + (r.chain && r.chain.step1_status !== "endorsed" && !String(r.chain.step1_status).startsWith("published") ? " \xB7 step 1 " + r.chain.step1_status : "")) : null;
var riskColor = (risk) => ({ low: "var(--ui-success, #2a9d5c)", medium: "var(--ui-warning, #c98a00)", high: "var(--ui-danger, #d33)" })[risk] || "var(--ui-text-tertiary)";
var publishLine = (r) => `cockpit publish --id ${r.id}`;
var uploadFiles = async (ticket, fileList, setFiles) => {
  for (const f of Array.from(fileList || [])) {
    try {
      const b64 = await new Promise((res, rej) => {
        const r = new FileReader();
        r.onload = () => res(String(r.result).split(",")[1] || "");
        r.onerror = rej;
        r.readAsDataURL(f);
      });
      const out = await post("/upload", { ticket, name: f.name || "pasted-" + Date.now() + ".png", b64 });
      setFiles((xs) => [...xs, { name: f.name || out.path.split("/").pop(), path: out.path, size: out.size }]);
    } catch (e) {
      host.notifyError(e, "upload failed: " + (f.name || "file"));
    }
  }
};
function Attach({ ticket, files, setFiles }) {
  return h(
    "div",
    { className: "flex flex-wrap items-center gap-1 text-xs" },
    h(
      "label",
      { className: "rounded border px-2 py-0.5 cursor-pointer", style: { borderColor: stroke, color: "var(--ui-text-secondary)" } },
      "\u{1F4CE} Attach files",
      h("input", { type: "file", multiple: true, style: { display: "none" }, onChange: (e) => {
        uploadFiles(ticket, e.target.files, setFiles);
        e.target.value = "";
      } })
    ),
    h("span", { style: sub }, files.length ? "" : "screenshots, recordings, logs \u2014 or paste an image into the text box"),
    ...files.map((f) => h("span", { key: f.path, className: "rounded border px-1", style: { borderColor: stroke }, title: f.path }, f.name, " ", h("button", { type: "button", onClick: () => setFiles(files.filter((x) => x.path !== f.path)), style: sub }, "\u2715")))
  );
}
var onPasteImages = (ticket, setFiles) => (e) => {
  const items = Array.from(e.clipboardData?.items || []).filter((i) => i.kind === "file");
  if (items.length) {
    e.preventDefault();
    uploadFiles(ticket, items.map((i) => i.getAsFile()), setFiles);
  }
};
function ReworkForm({ ticket, repos, delivered, onDone }) {
  const can = delivered || repos;
  const [prompt, setPrompt] = useState9("");
  const [chosen, setChosen] = useState9(can);
  const [busy, setBusy] = useState9(false);
  const qc = useQueryClient();
  const go = async () => {
    if (!prompt.trim() || !chosen.length || busy) return;
    setBusy(true);
    try {
      const r = await post("/kickoff", { ticket, mode: "rework", prompt, repos: chosen });
      host.notify({ kind: "success", title: `${ticket} rework queued`, message: r.out });
      qc.invalidateQueries({ queryKey: ["cockpit"] });
      onDone && onDone();
    } catch (e) {
      host.notifyError(e, "rework failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex flex-col gap-2 rounded border p-2 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)" } },
    h("div", { className: "font-medium" }, `Rework ${ticket}: what is missing`),
    h("div", { style: sub }, "Goes straight to the worker on the branch, with a tester and a reviewer behind it; the push comes back as an Outbox row and updates the PR. For a change of plan use Reopen instead."),
    repos.length > 1 ? h("div", { className: "flex flex-wrap gap-2" }, ...repos.map((r) => h("label", { key: r, className: "flex items-center gap-1", style: can.includes(r) ? {} : sub, title: can.includes(r) ? "" : "nothing delivered here: no PR, no commits of its own" }, h("input", { type: "checkbox", disabled: !can.includes(r), checked: chosen.includes(r), onChange: (e) => setChosen(e.target.checked ? [...chosen, r] : chosen.filter((x) => x !== r)) }), can.includes(r) ? r : `${r} (nothing delivered)`))) : null,
    h(ClearableTextarea, { value: prompt, onChange: (e) => setPrompt(e.target.value), rows: 4, autoFocus: true, placeholder: "e.g. CS: slides.js:1045 uses if/else \u2014 the code-style rule asks for early returns and guard clauses", className: "rounded border bg-transparent px-1.5 py-1", style: { borderColor: stroke } }),
    h("div", { className: "flex gap-1.5" }, h("button", { type: "button", disabled: busy || !prompt.trim() || !chosen.length, onClick: go, className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-warning, #c98a00)", color: "#fff" } }, busy ? "working" : `Rework ${chosen.join(", ") || "\u2026"}`), btn("Cancel", () => onDone && onDone()))
  );
}
function ReopenForm({ ticket, onDone, title, initial }) {
  const [prompt, setPrompt] = useState9(initial && initial.prompt || "");
  const [files, setFiles] = useState9(initial && initial.files || []);
  const [busy, setBusy] = useState9(false);
  const qc = useQueryClient();
  const go = async () => {
    if (!prompt.trim() || busy) return;
    setBusy(true);
    try {
      const r = await post("/reopen-flow", { ticket, prompt, evidence: files.map((f) => f.path), title, ...initial && initial.from_answer ? { from_answer: initial.from_answer } : {} });
      host.notify({ kind: "success", title: `${ticket} reopened`, message: r.out });
      qc.invalidateQueries({ queryKey: ["cockpit"] });
      onDone && onDone();
    } catch (e) {
      host.notifyError(e, "reopen failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex flex-col gap-2 rounded border p-2 text-xs", style: { borderColor: "var(--ui-accent)" } },
    h("div", { className: "font-medium" }, `Reopen ${ticket} with new details`),
    h("div", { style: sub }, "What is wrong or what should happen now. Intake reads the existing evidence and receipts, reproduces, proposes a plan on a card and waits for your go. Nothing starts before that."),
    h(ClearableTextarea, {
      value: prompt,
      onChange: (e) => setPrompt(e.target.value),
      rows: 5,
      autoFocus: true,
      placeholder: "e.g. After the release the divider is still white on page 2 when the page background is an image. Steps: <how to see it>. Expected: <what should happen>",
      onPaste: onPasteImages(ticket, setFiles),
      className: "rounded border bg-transparent px-1.5 py-1",
      style: { borderColor: stroke }
    }),
    h(Attach, { ticket, files, setFiles }),
    h("div", { className: "flex gap-1.5" }, h("button", { type: "button", disabled: busy || !prompt.trim(), onClick: go, className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "working" : "Reopen \u2192 intake proposes, I confirm"), btn("Cancel", () => onDone && onDone()))
  );
}
var ciMark = (ci) => !ci ? null : ci.state === "none" ? { t: "no CI", c: "var(--ui-text-tertiary)" } : ci.state === "green" ? { t: "\u2713 green", c: "var(--ui-success, #2a9d5c)" } : ci.state === "failed" ? { t: ci.handled ? "\u2717 failed \xB7 analysed" : ci.analysing ? "\u2717 failed \xB7 analysing" : "\u2717 failed", c: ci.handled ? "var(--ui-text-tertiary)" : ci.analysing ? "var(--ui-warning, #c98a00)" : "var(--ui-danger, #d33)" } : { t: "\u25CF running", c: "var(--ui-warning, #c98a00)" };
function PrBox({ pr, ticket, repo, refresh }) {
  const [busy, setBusy] = useState9(false);
  const treat = async () => {
    setBusy(true);
    try {
      const res = await post("/pr-treat", { ticket, repo, number: pr.number });
      host.notify({ kind: "success", title: `${ticket} ${repo}#${pr.number}`, message: `comments sent to a worker (card ${res.card_id})` });
      refresh();
    } catch (e) {
      host.notifyError(e, "treat failed");
    } finally {
      setBusy(false);
    }
  };
  const color = pr.new_count ? "var(--ui-warning, #c98a00)" : stroke;
  return h(
    "div",
    { className: "rounded border p-2 text-xs flex flex-col gap-1", style: { borderColor: color } },
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("div", { className: "font-medium" }, pr.role === "reviewer" ? `PR #${pr.number} by ${pr.author} \xB7 you reviewed it \xB7 ${pr.my_threads ? `${pr.my_threads.resolved}/${pr.my_threads.total} of your threads resolved, ${pr.my_threads.replied} replied` : ""} \xB7 ${pr.merged ? "merged: your review is closed" : pr.state} \xB7 checked ${ago(pr.last_check)} ago` : `PR #${pr.number} \xB7 ${pr.merged ? "merged" : pr.state} \xB7 ${pr.total} comment(s) on the PR \xB7 checked ${ago(pr.last_check)} ago`),
      h("a", { href: pr.url, onClick: (e) => {
        e.preventDefault();
        openWeb(pr.url);
      }, style: { color: "var(--ui-accent)" } }, "open on the forge"),
      copyBtn(pr.url, "PR link"),
      pr.new_count && pr.role !== "reviewer" ? h(
        "div",
        { className: "ml-auto flex gap-1" },
        btn(busy ? "working" : `Treat ${pr.new_count} new comment(s) in the pipeline`, treat, { accent: true, title: "a card for the ticket's lane: same worktree/branch, everything done so far is kept; the lane fixes or replies and amends the intents" }),
        btn("Mark as seen", async () => {
          setBusy(true);
          try {
            const res = await post("/pr-seen", { ticket, repo, number: pr.number });
            host.notify({ kind: "info", message: res.out });
            refresh();
          } catch (e) {
            host.notifyError(e, "failed");
          } finally {
            setBusy(false);
          }
        }, { title: "you handled them yourself on the forge: advance the baseline, no card" }),
        btn("Forget", async () => {
          setBusy(true);
          try {
            await post("/pr-forget", { ticket, repo, number: pr.number });
            host.notify({ kind: "info", message: "watch file removed" });
            refresh();
          } catch (e) {
            host.notifyError(e, "failed");
          } finally {
            setBusy(false);
          }
        }, { title: "delete this pull request's watch file" })
      ) : pr.role === "reviewer" && !pr.merged ? h("div", { className: "ml-auto" }, btn("Re-review what changed", async () => {
        setBusy(true);
        try {
          const res = await post("/pr-rereview", { ticket, repo, number: pr.number });
          host.notify({ kind: "success", message: res.out });
          refresh();
        } catch (e) {
          host.notifyError(e, "failed");
        } finally {
          setBusy(false);
        }
      }, { accent: true, title: "the author says it is addressed: verify your threads and review only the diff since your last review" })) : null
    ),
    pr.new_count ? h("div", { style: { color } }, pr.role === "reviewer" ? "The author moved on your threads:" : `${pr.new_count} comment(s) arrived after the pipeline's last pass:`) : h("div", { style: sub }, pr.role === "reviewer" ? "No answers to your review yet." : "Nothing new since the pipeline last worked on it."),
    ...(pr.new || []).map((c) => h(
      "div",
      { key: c.id, className: "rounded border p-1.5", style: { borderColor: stroke } },
      h("div", { className: "flex gap-2", style: sub }, h("span", { className: "font-medium", style: { color: "var(--ui-text-secondary)" } }, c.author), h("span", null, c.kind), c.path ? h("span", { style: mono }, `${c.path}:${c.line || ""}`) : null, h("span", { className: "ml-auto" }, ago(c.at) + " ago")),
      c.html ? h(RichMd, { html: c.html }) : h("div", { className: "whitespace-pre-wrap" }, (c.body || "").slice(0, 600))
    )),
    // comments that ask for nothing the team's way (no tag, no suggestion, no change requested): not work, still visible
    (pr.skipped || []).length && pr.role !== "reviewer" ? h(
      Section,
      { title: `Skipped \xB7 ${pr.skipped.length} comment(s) that ask for nothing (no tag, no change requested)` },
      ...pr.skipped.map((c) => h(
        "div",
        { key: c.id, className: "cockpit-skipped rounded border p-1.5", style: { borderColor: stroke } },
        h("div", { className: "flex gap-2", style: sub }, h("span", { className: "font-medium" }, c.author), h("span", null, c.kind), h("span", null, c.why)),
        c.html ? h(RichMd, { html: c.html, style: sub }) : c.body ? h("div", { className: "whitespace-pre-wrap", style: sub }, c.body) : null
      ))
    ) : null
  );
}
function CiOverride({ r, onDone }) {
  const [open, setOpen] = useState9(false);
  const [reason, setReason] = useState9("");
  const [busy, setBusy] = useState9(false);
  if (!r.ci_override_allowed || !OPEN.has(r.status)) return null;
  const given = r.ci_override && r.payload && r.ci_override.sha === (r.payload.sha || "") ? r.ci_override : null;
  if (given) return h("div", { className: "text-xs", "data-ci-override": "given", style: { color: "var(--ui-warning, #c98a00)" } }, `CI overridden by you ${given.time ? ago(given.time) + " ago" : ""}: ${given.reason}`);
  const go = async () => {
    setBusy(true);
    try {
      await post("/ci-override", { id: r.id, reason });
      host.notify({ kind: "info", message: "CI overridden for this approval" });
      setOpen(false);
      onDone();
    } catch (e) {
      host.notifyError(e, "override failed");
    } finally {
      setBusy(false);
    }
  };
  if (!open) return h("div", { className: "text-xs" }, btn("Approve despite CI\u2026", () => setOpen(true), { title: "skip the green-CI wait for this approval at this commit; recorded with your reason" }));
  return h(
    "div",
    { className: "flex flex-col gap-1 rounded border p-2 text-xs", "data-ci-override": "ask", style: { borderColor: "var(--ui-warning, #c98a00)" } },
    h("div", null, "This approval will not wait for green CI at this commit. Say why (it is kept on the intent):"),
    h("textarea", { value: reason, onChange: (e) => setReason(e.target.value), rows: 2, className: "rounded border px-1", style: { borderColor: stroke } }),
    h("div", { className: "flex gap-1.5" }, btn(busy ? "working\u2026" : "Override CI", go, { accent: true, disabled: !reason.trim() || busy }), btn("Cancel", () => setOpen(false)))
  );
}
function SubmitReviewForm({ r, busy, setBusy, onDone }) {
  const [event, setEvent] = useState9(r.review && r.review.proposed_event || r.payload && r.payload.event || "COMMENT");
  const [summary, setSummary] = useState9(r.file_contents && r.file_contents.body_file || "");
  const go = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await post("/publish", { id: r.id, confirm: r.id, event, summary });
      host.notify({ kind: "success", title: "Review published", message: res.out.slice(0, 400) });
      onDone();
    } catch (e) {
      host.notifyError(e, "publish failed");
    } finally {
      setBusy(false);
    }
  };
  const opt = (v, label) => h("label", { className: "flex items-center gap-1 cursor-pointer" }, h("input", { type: "radio", name: "ev", checked: event === v, onChange: () => setEvent(v) }), label);
  return h(
    "div",
    { className: "flex flex-col gap-2 rounded border p-2 text-xs", style: { borderColor: "var(--ui-success, #2a9d5c)" } },
    h("div", { className: "font-medium" }, `Publish the pending review on ${r.target}`),
    h("div", { style: sub }, "The inline comments are already on the forge as pending. This submits them with the verdict and the summary below; the author is notified at that moment."),
    h("div", { className: "flex gap-4" }, opt("REQUEST_CHANGES", "Request changes"), opt("COMMENT", "Comment"), opt("APPROVE", "Approve")),
    event === "APPROVE" ? h("div", { style: { color: "var(--ui-warning, #c98a00)" } }, "Approve is yours alone: the lane proposed " + (r.review && r.review.proposed_event || r.payload && r.payload.event || "a verdict") + ".") : null,
    h(ClearableTextarea, { value: summary, onChange: (e) => setSummary(e.target.value), rows: 10, className: "rounded border bg-transparent px-2 py-1", style: { ...mono, borderColor: stroke } }),
    h(
      "div",
      { className: "flex gap-1.5" },
      h("button", { type: "button", disabled: busy, onClick: go, className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" } }, busy ? "working" : `Publish as ${event.replace("_", " ").toLowerCase()}`),
      btn("Cancel", onDone)
    )
  );
}
var OUTBOX_COLS = "6rem 9.5rem minmax(12rem, 1fr) 4.5rem 15.5rem 6.5rem 5.5rem 4rem";
var COMPACT_COLS = "5.5rem 8.5rem minmax(8rem, 1fr) 9rem";
var LABELS = { full: ["ticket", "status", "target", "risk", "type", "PR", "CI", ">age"], compact: ["ticket", "status", "target", "type"] };
var pickCells = (cells, compact) => {
  const o = [cells[0], cells[4], cells[2], cells[3], cells[1], cells[5], cells[6], cells[7]];
  return compact ? [o[0], o[1], o[2], o[4]] : o;
};
var typeColor = (t) => t === "ticket-done" ? "var(--ui-success, #2a9d5c)" : t === "push-branch" || t === "open-pr" || t === "pr-edit" || t === "pr-patch-apply" ? "var(--ui-accent)" : t === "pr-comment" || t === "pr-review-submit" ? "#a78bfa" : t.startsWith("jira") ? "#22d3ee" : t === "ci-rerun" || t === "ci-dispatch" ? "var(--ui-warning, #c98a00)" : "var(--ui-text-secondary)";
var typeCell = (r, extra) => h("div", { key: "ty", className: "whitespace-nowrap overflow-hidden font-medium", style: { color: typeColor(r.type) }, title: r.skills && !r.skills.ok ? "produced without skill " + r.skills.missing.join(", ") : "" }, extra || r.type, rebaseBadge(r), r.skills && !r.skills.ok ? h("span", { style: { color: "var(--ui-danger, #d33)" } }, " \u25CF") : null);
var prCell = (r) => h(
  "div",
  { key: "pr", className: "flex gap-1 items-center whitespace-nowrap overflow-hidden", title: r && r.pr ? `${r.pr.url} \xB7 ${r.pr.new_count} comment(s) ahead of the pipeline` : "" },
  r && r.pr ? h("span", { style: sub }, r.pr.merged ? "merged" : `#${r.pr.number}`) : h("span", { style: sub }, "\u2013"),
  r && r.pr && !r.pr.merged && r.pr.approvals && r.pr.approvals.length ? h("span", { style: { color: "var(--ui-success, #2a9d5c)" }, title: "approved by " + r.pr.approvals.map((a) => a.author).join(", ") }, "\u{1F44D}") : null,
  r && r.pr && r.pr.new_count ? h("span", { className: "rounded px-1", style: { background: "var(--ui-warning, #c98a00)", color: "#fff" } }, `${r.pr.new_count} new`) : null
);
var ciCell = (r) => {
  const ci = ciMark(r && r.ci);
  return h("div", { key: "ci", className: "whitespace-nowrap overflow-hidden", title: r && r.ci ? `CI on ${r.ci.branch} @ ${r.ci.sha}: ${r.ci.summary}` : "" }, ci ? h("span", { style: { color: ci.c } }, ci.t) : h("span", { style: sub }, "\u2013"));
};
function Row({ r, selected, onSelect, compact }) {
  const m = statusMark(r);
  return trow(compact ? COMPACT_COLS : OUTBOX_COLS, { key: r.id, onClick: () => onSelect(r.id), selected, title: r.payload && r.payload.rebase_only ? "rebase only" : void 0, children: pickCells([
    h("div", { key: "t", className: "truncate font-medium" }, r.ticket),
    typeCell(r),
    h("div", { key: "tg", className: "truncate", title: r.summary }, r.target),
    h("div", { key: "r", style: { color: riskColor(r.risk) } }, r.risk),
    h("div", { key: "s", className: "truncate", style: { color: m.color } }, m.text),
    prCell(r),
    ciCell(r),
    h("div", { key: "a", className: "truncate text-right", style: sub, title: r.created_by }, ago(r.created_at))
  ], compact) });
}
var sourceKind = (path) => /\.json$/i.test(path || "") ? "JSON" : /\.md$/i.test(path || "") ? "Markdown" : "Source";
var prettySource = (source, kind) => {
  if (kind !== "JSON") return source;
  try {
    return JSON.stringify(JSON.parse(source), null, 2);
  } catch (e) {
    return source;
  }
};
function LeavesBody({ html, source, path }) {
  const [view, setView] = useState9("preview");
  const kind = sourceKind(path);
  const raw = h("pre", { className: "cockpit-source whitespace-pre-wrap text-xs", style: mono }, prettySource(source, kind));
  if (!html) return raw;
  return h(
    "div",
    { className: "flex flex-col gap-2" },
    h("div", { className: "flex items-center gap-1 self-start rounded border p-0.5", style: { borderColor: stroke } }, seg(view, "preview", "Preview", setView), seg(view, "source", kind, setView)),
    view === "preview" ? h(RichMd, { html }) : raw
  );
}
function Detail({ id }) {
  const qc = useQueryClient();
  const q2 = useQuery({ queryKey: ["cockpit", "intent", id], queryFn: () => CTX.rest("/intent?id=" + encodeURIComponent(id)), refetchInterval: POLL_MS, retry: 1 });
  const [tab, setTab] = useState9("intent");
  const [ask, setAsk] = useState9(null);
  const [toWorker, setToWorker] = useState9(false);
  const [reason, setReason] = useState9("");
  const [busy, setBusy] = useState9(false);
  const [files, setFiles] = useState9([]);
  useEffect6(() => {
    setAsk(null);
    setReason("");
    setTab("intent");
  }, [id]);
  useEffect6(() => {
    setFiles([]);
  }, [id, ask]);
  if (q2.isLoading) return h("div", { className: "p-3 text-xs", style: sub }, "loading");
  if (q2.error) return h("div", { className: "p-3 text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  const r = q2.data;
  const p = r.payload || {};
  const m = statusMark(r);
  const refresh = () => qc.invalidateQueries({ queryKey: ["cockpit"] });
  const act = async (path, body, okMsg) => {
    setBusy(true);
    try {
      const res = await post(path, body);
      host.notify({ kind: "success", message: okMsg || res && res.out || "done" });
      setAsk(null);
      setReason("");
      refresh();
    } catch (e) {
      host.notifyError(e, "cockpit outbox: action failed");
    } finally {
      setBusy(false);
    }
  };
  const copy2 = async () => {
    await CTX.os.writeClipboard(publishLine(r));
    host.notify({ kind: "info", message: "Copied for your shell: " + publishLine(r) });
  };
  const kv = (k, v) => v ? h("div", { className: "flex gap-2 text-xs" }, h("div", { className: "w-20 shrink-0", style: sub }, k), h("div", { className: "min-w-0 break-words", style: mono }, v)) : null;
  const canAct = OPEN.has(r.status) && r.type !== "ticket-done";
  const note = r.type === "infra-note" && Boolean(r.payload) && Boolean(r.payload.repo && r.payload.branch && r.payload.patch_file);
  const proposesApprove = r.type === "pr-review-submit" && r.status !== "posted" && Boolean(r.payload) && r.payload.event === "APPROVE";
  const confirmable = canAct && r.status === "held" && Boolean(r.hold) && r.hold.waits === "human" && !r.hold.ask;
  const hasRepo = Boolean(p.repo);
  const isDone = r.type === "ticket-done";
  return h(
    "div",
    { className: "flex h-full flex-col gap-3 overflow-auto p-3" },
    h(
      "div",
      { className: "flex items-baseline gap-2" },
      h("div", { className: "font-medium text-sm" }, r.digest_no ? `#${r.digest_no} \xB7 ` : "", r.ticket, " \xB7 ", r.type, rebaseBadge(r)),
      h("div", { className: "text-xs", style: { color: m.color } }, m.text),
      h("div", { className: "ml-auto text-xs", style: sub }, `${r.created_by || ""} \xB7 ${ago(r.created_at)} ago`)
    ),
    h("div", { className: "text-xs" }, r.summary),
    r.chain && r.chain.role === "content" ? h(
      "div",
      { className: "rounded border px-2 py-1 text-xs flex flex-col gap-0.5", style: { borderColor: "var(--ui-accent)" } },
      h("div", { className: "font-medium" }, "Two steps, one publish"),
      h("div", null, h("span", { style: { color: String(r.chain.step1_status).startsWith("published") || r.chain.step1_status === "endorsed" ? "var(--ui-success, #2a9d5c)" : "var(--ui-warning, #c98a00)" } }, `1 \xB7 ${r.chain.step1_status}`), h("span", { style: sub }, r.chain.step1_rebase === false ? ` ${r.chain.step1_type} \xB7 ${r.chain.step1}` : ` \u27F3 rebase only \xB7 ${r.chain.step1} \xB7 ${r.chain.step1_proof || ""}`)),
      h("div", null, h("span", { style: { color: r.status === "endorsed" ? "var(--ui-success, #2a9d5c)" : "var(--ui-warning, #c98a00)" } }, `2 \xB7 ${r.status}`), h("span", { style: sub }, ` \u2192 the change (this intent): ${r.target}`)),
      !(String(r.chain.step1_status).startsWith("published") || r.chain.step1_status === "endorsed") ? h("div", { style: { color: "var(--ui-warning, #c98a00)" } }, "step 1 is not endorsed yet: the gatekeeper must endorse both before Publish") : null
    ) : null,
    r.waits ? h(
      "div",
      { className: "rounded border px-2 py-1 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)" }, "data-waits": r.waits.id },
      h("span", { className: "font-medium" }, "A stage of a sequence: "),
      r.waits.id === "CI" ? `offered once CI at its commit is green (CI ${r.waits.status}).` : `offered once ${r.waits.id} (${r.waits.type}) is out; it is ${r.waits.status}.`
    ) : null,
    r.stale_days ? h(
      "div",
      { className: "rounded border px-2 py-1.5 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)" } },
      h("span", { className: "font-medium", style: { color: "var(--ui-warning, #c98a00)" } }, "Stale"),
      ` pending for ${r.stale_days} days and nothing has touched it. It has no card on the Board: drop it if nobody will act on it.`
    ) : null,
    r.stale_head ? h(
      "div",
      { className: "flex flex-wrap items-center gap-2 rounded border px-2 py-1.5 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)" } },
      h("span", null, h("span", { className: "font-medium", style: { color: "var(--ui-warning, #c98a00)" } }, "PR head moved"), ` after this review was written: reviewed ${r.stale_head.reviewed}, now ${r.stale_head.now}. cockpit publish refuses it because line comments would mis-anchor.`),
      h("button", { type: "button", disabled: busy, onClick: () => {
        haptic("tap");
        setBusy(true);
        post("/pr-rereview", { ticket: r.ticket, repo: p.repo, number: p.number, supersede: r.id }).then((res) => {
          host.notify({ kind: "success", title: `${r.ticket} re-review at ${r.stale_head.now}`, message: res.out });
          refresh();
        }).catch((e) => host.notifyError(e, "re-review failed")).finally(() => setBusy(false));
      }, className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-accent)", color: "#fff" }, title: "the reviewer lane re-verifies this review's findings at the new head and writes a fresh review intent; this one is dropped as superseded" }, busy ? "working" : "\u21BB Re-review at the new head"),
      btn("Diff since the reviewed head", () => setTab("diff"), { title: "what the author pushed after the review" })
    ) : null,
    r.status === "held" && r.hold && r.hold.ask ? h(DecidePanel, { r, onDone: refresh }) : null,
    isDone ? h(
      "div",
      { className: "flex flex-wrap items-center gap-1.5" },
      r.status === "pending" ? h("button", { type: "button", disabled: busy, onClick: () => {
        haptic("tap");
        setAsk(ask === "ack" ? null : "ack");
      }, className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" }, title: "Only you can do this: the ticket is merged, released and really done in dev. Nothing is published." }, "\u{1F3C1} Confirm done") : null,
      r.status !== "reopened" ? btn("Reopen with details", () => setAsk(ask === "reopen" ? null : "reopen"), { accent: true, title: "restart the flow on this ticket with your prompt and evidence; intake proposes and waits for your go" }) : null,
      r.pr ? h("a", { href: r.pr.url, onClick: (e) => {
        e.preventDefault();
        openWeb(r.pr.url);
      }, className: "text-xs", style: { color: "var(--ui-accent)" } }, "PR on the forge") : null,
      r.pr ? copyBtn(r.pr.url, "PR link") : null,
      btn("Reveal", () => CTX.os.revealPath(r.path))
    ) : null,
    ask === "ack" ? h(
      "div",
      { className: "flex items-center gap-2 rounded border p-2 text-xs", style: { borderColor: "var(--ui-success, #2a9d5c)" } },
      h("span", null, `Confirm ${r.ticket} is done in dev? This only records your acknowledgement locally.`),
      h("button", { type: "button", disabled: busy, onClick: () => act("/ack", { id: r.id, confirm: r.id }, "Acknowledged " + r.ticket), className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" } }, busy ? "working" : "Yes, done"),
      btn("Cancel", () => setAsk(null))
    ) : null,
    ask === "reopen" ? h(ReopenForm, { ticket: r.ticket, onDone: () => setAsk(null) }) : null,
    !isDone ? h(
      "div",
      { className: "flex flex-wrap items-center gap-1.5" },
      r.type === "pr-review-submit" && r.status === "posted" ? h("button", { type: "button", disabled: busy, onClick: () => {
        haptic("tap");
        setAsk(ask === "submit" ? null : "submit");
      }, className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" }, title: "stage 2: submit the pending review with the verdict and a summary you confirm" }, "\u2713 Publish review") : null,
      r.type === "pr-review-submit" && r.status === "posted" && r.review ? h("a", { href: r.review.url, onClick: (e) => {
        e.preventDefault();
        openWeb(r.review.url);
      }, className: "text-xs", style: { color: "var(--ui-accent)" } }, "check it on the forge") : null,
      r.type === "pr-review-submit" && r.status === "posted" ? btn("Discard pending review", () => setAsk(ask === "discard" ? null : "discard"), { danger: true, title: "delete the pending review on the forge; the intent goes back to endorsed (send it back with notes, or post again)" }) : null,
      // a hold that asks nothing is yours to confirm: that is the pane's first button, where Publish is once it is confirmed
      // (a greyed Publish beside a small Confirm read as "nothing to do here")
      confirmable ? h("button", {
        type: "button",
        disabled: busy,
        "data-step": "confirm",
        onClick: () => act("/confirm", { id: r.id }, "Confirmed " + r.id + " \u2014 publish it when you are ready"),
        className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40",
        style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" },
        title: `You checked it: ${r.hold.reason || "what the gatekeeper held it for"}. Endorse it as yours; Publish is the next step.`
      }, "Confirm") : null,
      // an infrastructure note with a patch: applying it is yours (it becomes your commit and a push for the gate)
      canAct && note ? h("button", {
        type: "button",
        disabled: busy,
        "data-step": "apply-note",
        onClick: () => {
          haptic("tap");
          setAsk(ask === "apply" ? null : "apply");
        },
        className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40",
        style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" },
        title: "commit this patch on the ticket's checkout as yours and file its push"
      }, "Apply patch") : null,
      canAct && r.status !== "posted" && !confirmable && r.type !== "infra-note" ? h("button", {
        type: "button",
        disabled: r.status !== "endorsed" || busy || Boolean(r.stale_head) || Boolean(r.waits) || r.chain && r.chain.role === "content" && !(r.chain.step1_status === "endorsed" || String(r.chain.step1_status).startsWith("published")),
        onClick: () => {
          haptic("tap");
          setAsk("publish");
        },
        className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40",
        style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" },
        title: r.waits ? "A later stage: it is offered once the stage before it is out" : r.status === "endorsed" ? "Publish this intent now (cockpit publish --id <intent>). You confirm on the next step." : "Needs the gatekeeper's endorsement first (Inbox \u2192 Gate tools \u2192 Sweep now)"
      }, r.chain && r.chain.role === "content" ? r.chain.step1_rebase === false ? `\u2713 Publish both (${r.chain.step1_type}, then ${r.type})` : "\u2713 Publish both (rebase, then change)" : r.type === "pr-review-submit" ? "\u2713 Post as pending review" : "\u2713 Publish") : null,
      canAct ? btn("Copy publish line", copy2, { title: publishLine(r) + "  \u2014 the same thing from your own shell" }) : null,
      btn("Open intent file", () => openIde({ id: r.id, file: r.path }), { title: r.path }),
      btn("Reveal", () => CTX.os.revealPath(r.path), { title: "show in Finder" }),
      canAct ? h("span", { className: "mx-1", style: sub }, "|") : null,
      canAct ? btn("Verify sha", async () => {
        setBusy(true);
        try {
          const res = await post("/verify", { id: r.id });
          if (res && res.ok === false) host.notifyError(new Error((res.problems || ["not verified"]).join(" \xB7 ")), "verify: not ok");
          else host.notify({ kind: "success", message: res && res.out || "verified" });
        } catch (e) {
          host.notifyError(e, "cockpit outbox: action failed");
        } finally {
          setBusy(false);
        }
      }, { title: "cockpit outbox verify: intent sha vs the worktree HEAD" }) : null,
      // git could not be read when the intent was written: read it again, with what goes out left as it is
      canAct && r.payload && r.payload.probe_error && ["pending", "held", "endorsed"].includes(r.status) ? btn("Re-probe", () => act("/reprobe", { id: r.id }, "Git read again for " + r.id + " \u2014 it is back with the gatekeeper"), { accent: true, title: `git could not be read when this intent was written (${r.payload.probe_error}): read it again; what goes out is not changed` }) : null,
      canAct && r.status !== "returned" ? btn("Send back", () => {
        setAsk("return");
        if (r.hold && r.hold.rework) setReason((r.hold.ask ? `Decision: 

` : "") + r.hold.rework);
      }, { accent: true, title: "tell the lane what to change; it reworks on the same branch and amends this intent" }) : null,
      // a hold that waits on you and asks nothing (commits by another author, say): you check it, then confirm it as yours;
      // Publish is then your next step, and nothing publishes it for you
      canAct && r.status !== "held" ? btn("Hold", () => setAsk("hold")) : null,
      canAct ? btn("Drop", () => setAsk("drop"), { danger: true }) : null
    ) : null,
    h(CiOverride, { r, onDone: refresh }),
    ask === "submit" ? h(SubmitReviewForm, { r, busy, setBusy, onDone: () => {
      setAsk(null);
      refresh();
    } }) : null,
    ask === "discard" ? h(
      "div",
      { className: "flex items-center gap-2 rounded border p-2 text-xs", style: { borderColor: "var(--ui-danger, #d33)" } },
      h("span", null, "Delete the pending review on the forge? The findings stay in the intent; you can send it back with notes and post again."),
      h("button", { type: "button", disabled: busy, onClick: () => act("/review-discard", { id: r.id, confirm: r.id }, "pending review discarded"), className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-danger, #d33)", color: "#fff" } }, busy ? "working" : "Discard"),
      btn("Cancel", () => setAsk(null))
    ) : null,
    ask === "apply" ? h(
      "div",
      { className: "flex flex-col gap-2 rounded border p-2 text-xs", style: { borderColor: "var(--ui-success, #2a9d5c)" } },
      h("div", { className: "font-medium" }, `Apply ${r.payload.patch_file} in ${r.payload.repo} on ${r.payload.branch}?`),
      h("div", { style: sub }, `It is committed there as your commit, and its push is filed for the gatekeeper and your Publish. ${r.created_by || "The lane"} wrote the patch and could not write these files itself. Read the patch first: this is the approval of that one diff.`),
      h(
        "div",
        { className: "flex items-center gap-1.5" },
        h("button", { type: "button", disabled: busy, onClick: () => {
          haptic("tap");
          act("/apply-note", { id: r.id, confirm: r.id }, "Applied " + r.id + " \u2014 its push comes to the Inbox");
        }, className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" } }, busy ? "working" : "Apply now"),
        btn("Open the patch", () => openIde({ id: r.id, file: r.payload.patch_file }), { title: r.payload.patch_file }),
        btn("Cancel", () => setAsk(null))
      )
    ) : null,
    ask === "publish" ? h(
      "div",
      { className: "flex flex-col gap-2 rounded border p-2 text-xs", style: { borderColor: "var(--ui-success, #2a9d5c)" } },
      h("div", { className: "font-medium" }, r.chain && r.chain.role === "content" ? r.chain.step1_rebase === false ? `Publish the pair: 1 \xB7 ${r.chain.step1_type} (${r.chain.step1}) then 2 \xB7 ${r.type} ${r.target}?` : `Publish the pair: 1 \xB7 rebase only (${r.chain.step1}) then 2 \xB7 ${r.target}?` : r.type === "pr-review-submit" ? proposesApprove ? `Post the review on ${r.target} as PENDING, with the verdict the lane proposed: APPROVE? Approving is yours alone: you confirm the verdict when you publish it (stage 2). Only you can see it until then.` : `Post the review on ${r.target} as PENDING? Only you can see it there; nobody is notified until you publish it (stage 2).` : `Publish ${r.type} \u2192 ${r.target}?`),
      h("div", { style: sub }, `Runs as you: ${publishLine(r)}. Endorsed by ${endorserOf(r)} ${r.endorsed ? ago(r.endorsed.time) + " ago, risk " + r.endorsed.risk : ""}. cockpit publish re-checks the sha against the worktree before anything leaves.`),
      r.pr && r.pr.new_count ? h("div", { style: { color: "var(--ui-warning, #c98a00)" } }, `Note: ${r.pr.new_count} PR comment(s) arrived after the pipeline's pass \u2014 treat them first if they change this.`) : null,
      h(
        "div",
        { className: "flex items-center gap-1.5" },
        h("button", { type: "button", disabled: busy, onClick: () => {
          haptic("tap");
          act("/publish", proposesApprove ? { id: r.id, confirm: r.id, approve: true } : { id: r.id, confirm: r.id }, "Published " + r.id);
        }, className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" } }, busy ? "working" : "Publish now"),
        btn("Dry run", async () => {
          setBusy(true);
          try {
            const res = await post("/publish", { id: r.id, dry_run: true });
            host.notify({ kind: "info", message: res.out, title: "Dry run" });
          } catch (e) {
            host.notifyError(e, "dry run failed");
          } finally {
            setBusy(false);
          }
        }, { title: "cockpit publish --dry-run: shows what would happen, nothing leaves" }),
        btn("Cancel", () => setAsk(null))
      )
    ) : null,
    ask && ask !== "publish" && ask !== "apply" ? h(
      "div",
      { className: "flex items-center gap-2 rounded border p-2 text-xs", style: { borderColor: stroke } },
      h("span", null, ask === "hold" ? "Hold \u2014 why?" : ask === "return" ? `Send back to ${r.created_by || "the lane"} \u2014 what should change?` : "Drop this intent (the lane keeps its work; nothing is deleted). Note:"),
      ask === "return" ? h(
        "div",
        { className: "flex min-w-0 flex-1 flex-col gap-1" },
        h(ClearableTextarea, {
          value: reason,
          onChange: (e) => setReason(e.target.value),
          autoFocus: true,
          rows: 3,
          placeholder: "e.g. make the comment more concise: two sentences, no restating the diff",
          onPaste: onPasteImages(r.ticket, setFiles),
          className: "min-w-0 rounded border bg-transparent px-1.5 py-0.5",
          style: { borderColor: stroke },
          onKeyDown: (e) => {
            if (e.key === "Escape") setAsk(null);
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && reason.trim()) act("/return", { id: r.id, instruction: reason, evidence: files.map((f) => f.path), ...toWorker ? { assignee: "worker" } : {} });
          }
        }),
        h(Attach, { ticket: r.ticket, files, setFiles }),
        // a lane that does not write code (a reviewer, the gatekeeper) cannot make a code change: a worker takes the card
        h(
          "label",
          { className: "flex items-center gap-1.5", style: sub, title: "a free worker makes the change on the ticket's checkout and files its push; the lane that wrote this intent then redoes it" },
          h("input", { type: "checkbox", checked: toWorker, onChange: (e) => setToWorker(e.target.checked) }),
          "it needs a code change: send it to a worker"
        )
      ) : h("input", {
        value: reason,
        onChange: (e) => setReason(e.target.value),
        autoFocus: true,
        placeholder: ask === "hold" ? "reason (required)" : "optional note",
        className: "min-w-0 flex-1 rounded border bg-transparent px-1.5 py-0.5",
        style: { borderColor: stroke },
        onKeyDown: (e) => {
          if (e.key === "Escape") setAsk(null);
        }
      }),
      btn(busy ? "working" : ask === "hold" ? "Hold" : ask === "return" ? "Send back (\u2318\u21B5)" : "Drop", () => {
        if (busy) return;
        if (ask === "return") {
          if (!reason.trim()) return;
          act("/return", { id: r.id, instruction: reason, evidence: files.map((f) => f.path), ...toWorker ? { assignee: "worker" } : {} });
          return;
        }
        if (ask === "hold" && !reason.trim()) return;
        act(ask === "hold" ? "/hold" : "/drop", ask === "hold" ? { id: r.id, reason } : { id: r.id, note: reason });
      }, { danger: ask === "drop", accent: ask === "return" }),
      btn("Cancel", () => setAsk(null))
    ) : null,
    // the busy reader's version, always open: what leaves · why · checked · touches
    // a held intent with a question has its chat inside the decision form, above the question: one chat per pane
    r.status === "held" && r.hold && r.hold.ask ? null : h(TicketTools, { ticket: r.ticket, card: intentCard(r), part: "chat" }),
    h(Section, { title: "Brief", open: true, color: "var(--ui-accent)" }, h(RichMd, { html: r.brief || "" })),
    h(TicketTools, { ticket: r.ticket, card: intentCard(r), part: "demo" }),
    // what leaves the machine is never collapsed: the exact text the publish sends
    r.outgoing && r.file_contents && r.file_contents[r.outgoing] != null ? h(
      Section,
      { title: `What leaves \xB7 ${(r.files[r.outgoing] || "").split("/").slice(-2).join("/")}`, open: true, color: "var(--ui-success, #2a9d5c)", extra: btn("open", () => openFile(r.files[r.outgoing]), { title: r.files[r.outgoing] }) },
      (r.file_truncated || []).includes(r.outgoing) ? h("div", { className: "text-xs", style: { color: "var(--ui-danger, #d33)" } }, "This body is larger than the Cockpit shows (2 MB): open the file to read all of it.") : null,
      h(LeavesBody, { html: r.file_html && r.file_html[r.outgoing], source: r.file_contents[r.outgoing], path: r.files[r.outgoing] })
    ) : null,
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2" },
      h("div", { className: "flex items-center gap-1 rounded border p-0.5", style: { borderColor: stroke } }, seg(tab, "intent", "Intent", setTab), hasRepo ? seg(tab, "diff", r.type === "pr-patch-apply" ? "Diff (what gets pushed)" : r.type === "push-branch" ? "Diff (what gets pushed)" : "Diff (worktree vs the base branch)", setTab) : null, seg(tab, "evidence", "Evidence (QA runs)", setTab)),
      prButtons(r.prs)
    ),
    tab === "evidence" ? h(Evidence, { ticket: r.ticket }) : tab === "diff" ? h(DiffPanel, { params: { id: r.id }, defaultMode: r.type === "pr-patch-apply" ? "origin" : r.type === "push-branch" ? r.chain && r.chain.role === "content" ? "change" : "origin" : "base", chained: Boolean(r.chain && r.chain.role === "content"), rebaseOnly: Boolean(p.rebase_only) }) : h(
      "div",
      { className: "flex flex-col gap-2" },
      // PR and CI stay open only while something there needs you (new comments, a failed run)
      r.pr || r.ci ? h(
        Section,
        { title: "PR \xB7 CI" + (r.pr && r.pr.new_count ? ` \xB7 ${r.pr.new_count} new comment(s)` : "") + (r.ci ? ` \xB7 CI ${r.ci.state}` : ""), open: Boolean(r.pr && r.pr.new_count || r.ci && r.ci.state === "failed" && !r.ci.handled), color: r.pr && r.pr.new_count || r.ci && r.ci.state === "failed" && !r.ci.handled ? "var(--ui-warning, #c98a00)" : void 0 },
        r.pr ? h(PrBox, { pr: r.pr, ticket: r.ticket, repo: p.repo, refresh }) : null,
        r.ci ? h(
          "div",
          { className: "rounded border p-2 text-xs flex flex-col gap-1", style: { borderColor: ciMark(r.ci).c } },
          h(
            "div",
            { className: "flex items-center gap-2" },
            h("div", { className: "font-medium" }, `CI on ${r.ci.branch || ""} @ ${r.ci.sha}: ${r.ci.summary} \xB7 checked ${ago(r.ci.last_check)} ago`),
            r.ci.state === "failed" ? h(
              "span",
              { className: "ml-auto flex items-center gap-1" },
              r.ci.handled ? h("span", { style: sub }, r.ci.dismissed ? "dismissed" : "analysed") : btn("Dismiss", () => act("/ci-dismiss", { ticket: r.ticket, repo: r.ci.repo || p.repo, sha: r.ci.sha }, "CI failure dismissed"), { title: "drop it from the Inbox (you dealt with it, or it does not matter)" }),
              btn("Forget", () => act("/ci-forget", { ticket: r.ticket, sha: r.ci.sha }, "CI state forgotten"), { title: "delete this sha's check-watch state" })
            ) : null
          ),
          ...r.ci.runs.map((x) => h("div", { key: x.id, className: "flex gap-2" }, h("span", { style: { color: x.conclusion === "success" ? "var(--ui-success, #2a9d5c)" : x.status !== "completed" ? "var(--ui-warning, #c98a00)" : "var(--ui-danger, #d33)" } }, x.conclusion || x.status), h("a", { href: x.url, onClick: (e) => {
            e.preventDefault();
            openWeb(x.url);
          }, style: { color: "var(--ui-accent)" } }, `${x.workflow} / ${x.name}`), r.ci.cards[String(x.id)] ? h("span", { style: sub }, `\u2192 analyst card ${r.ci.cards[String(x.id)]}`) : null))
        ) : null
      ) : null,
      h(
        Section,
        { title: `${r.endorsed && r.endorsed.by || "gatekeeper"} check \xB7 ` + (r.endorsed ? `endorsed, risk ${r.endorsed.risk}` : r.hold ? "held" : r.status), color: r.hold ? "var(--ui-warning, #c98a00)" : void 0 },
        // the gatekeeper's notes, its hold and the return's instruction are markdown; the backend renders them (*_html), older rows show the text
        r.endorsed ? h("div", { className: "rounded border p-2 text-xs", style: { borderColor: "var(--ui-success, #2a9d5c)" } }, h("div", { className: "font-medium" }, `${endorserOf(r)} endorsed \xB7 risk ${r.endorsed.risk} \xB7 ${ago(r.endorsed.time)} ago`), r.endorsed_html && r.endorsed_html.notes ? h(RichMd, { html: r.endorsed_html.notes }) : h("div", null, r.endorsed.notes || "")) : null,
        r.hold ? h("div", { className: "rounded border p-2 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)" } }, h("div", { className: "font-medium" }, "Held"), r.hold_html && r.hold_html.reason ? h(RichMd, { html: r.hold_html.reason }) : h("div", null, r.hold.reason)) : null,
        r.receipt ? h(
          "div",
          { className: "rounded border p-2 text-xs", style: { borderColor: stroke } },
          h("div", { className: "font-medium" }, `Published ${ago(r.receipt.time)} ago`),
          r.receipt.url ? h("a", { href: r.receipt.url, onClick: (e) => {
            e.preventDefault();
            openWeb(r.receipt.url);
          }, style: { color: "var(--ui-accent)" } }, r.receipt.url) : null,
          r.receipt.output ? h("pre", { className: "whitespace-pre-wrap", style: { ...mono, ...sub } }, String(r.receipt.output).slice(0, 600)) : null
        ) : null,
        r.returned ? h(
          "div",
          { className: "rounded border p-2 text-xs", style: { borderColor: "var(--ui-accent)" } },
          h("div", { className: "font-medium" }, `Sent back to ${r.returned.lane} \xB7 ${ago(r.returned.time)} ago${r.returned.card ? " \xB7 card " + r.returned.card : ""}${r.returned.resolved ? " \xB7 reworked " + ago(r.returned.resolved) + " ago" : " \xB7 rework pending"}`),
          r.returned_html && r.returned_html.instruction ? h(RichMd, { html: r.returned_html.instruction }) : h("div", { className: "whitespace-pre-wrap" }, r.returned.instruction)
        ) : null,
        r.skills && r.skills.required && r.skills.required.length ? h(
          "div",
          { className: "text-xs flex gap-2 items-center" },
          h("span", { style: sub }, "produced with skills:"),
          h("span", { style: mono }, r.skills.loaded ? r.skills.loaded.join(", ") || "(none)" : "(no run log)"),
          r.skills.ok ? h("span", { style: { color: "var(--ui-success, #2a9d5c)" } }, "\u2713 " + r.skills.required.join(", ")) : h("span", { className: "rounded px-1", style: { background: "var(--ui-danger, #d33)", color: "#fff" } }, "missing " + r.skills.missing.join(", ") + " \u2014 hold / send back")
        ) : null,
        !r.endorsed && !r.hold && !r.receipt && !r.returned && !(r.skills && r.skills.required && r.skills.required.length) ? h("div", { style: sub }, "nothing recorded yet") : null
      ),
      h(
        Section,
        { title: "Details" + (p.commits && p.commits.length ? ` \xB7 ${p.commits.length} commit(s)` : "") + (p.files && p.files.length ? ` \xB7 ${p.files.length} file(s)` : "") },
        h(
          "div",
          { className: "flex flex-col gap-1" },
          kv("intent", r.id),
          kv("card", r.card_id),
          kv("repo", p.repo),
          kv("branch", p.branch ? `${p.branch}${p.publish_as && p.publish_as !== p.branch ? " \u2192 " + p.publish_as : ""}` : null),
          kv("base", p.base),
          kv("sha", p.sha),
          p.rebase_only ? kv("rebase", `only \u2014 ${p.rebase_proof || ""}`) : null,
          p.after ? kv("after", p.after + " (lease = its sha)") : null,
          kv("PR", p.number ? `#${p.number} ${p.event || ""}` : null),
          r.type === "pr-comment" ? kv("posts as", p.in_reply_to ? `reply in review thread ${p.in_reply_to}${p.react ? " \xB7 \u{1F44D}" : ""}${p.resolve ? " \xB7 resolves " + (p.thread || "?") : ""}` : "top-level PR comment") : null,
          kv("issue", p.issue),
          kv("title", p.title),
          kv("diff", p.diffstat)
        ),
        p.commits && p.commits.length ? h("div", null, h("div", { className: "text-xs font-medium" }, "Commits"), h("pre", { className: "whitespace-pre-wrap text-xs", style: mono }, p.commits.join("\n"))) : null,
        p.files && p.files.length ? h("div", null, h("div", { className: "text-xs font-medium" }, `Files (${p.files.length})`), h("pre", { className: "whitespace-pre-wrap text-xs", style: mono }, p.files.join("\n"))) : null
      ),
      ...Object.entries(r.file_contents || {}).filter(([k]) => k !== r.outgoing).map(([k, text]) => h(
        Section,
        { key: k, title: `${k.replace("_file", "")} \xB7 ${r.files[k].split("/").slice(-2).join("/")}`, extra: btn("open", () => openFile(r.files[k]), { title: r.files[k] }) },
        r.file_html && r.file_html[k] ? h(RichMd, { html: r.file_html[k] }) : h("pre", { className: "whitespace-pre-wrap text-xs", style: mono }, text)
      )),
      r.history && r.history.length || r.log && r.log.length ? h(
        Section,
        { title: "History \xB7 log" },
        r.history && r.history.length ? h("div", { className: "text-xs", style: sub }, r.history.map((x) => `${x.event} ${ago(x.time)} ago${x.card ? " (" + x.card + ")" : ""}`).join(" \xB7 ")) : null,
        r.log && r.log.length ? h("pre", { className: "whitespace-pre-wrap text-xs", style: { ...mono, ...sub } }, r.log.join("\n")) : null
      ) : null
    )
  );
}

// src/views/settings.js
import { useState as useState10 } from "react";
var SEATS = [["slots", "Agent slots", "a worker and a tester per slot (the slot stacks exist for three)"], ["intake", "Intake seats", "Dev kickoffs: intake reproduces and proposes"], ["reviewer", "Reviewer seats", "Review and Bump"], ["analyst", "Analyst seats", "Question"]];
var num = (v) => v === "" || v == null ? "" : Number(v);
var box = (title, ...kids) => h("div", { className: "flex flex-col gap-1 rounded border px-3 py-2", style: { borderColor: stroke } }, h("div", { className: "cockpit-head mb-1" }, title), ...kids);
function PluginUpdate() {
  const qc = useQueryClient();
  const q2 = useQuery({ queryKey: ["cockpit", "update"], queryFn: () => CTX.rest("/update"), refetchInterval: 6e4, retry: 0 });
  const [busy, setBusy] = useState10("");
  const [last, setLast] = useState10(null);
  const act = async (key, path, title) => {
    setBusy(key);
    try {
      const r2 = await post(path, {});
      if (key === "apply") setLast(r2);
      host.notify({ kind: "success", title, message: r2.out || (r2.remote && r2.remote.behind ? `${r2.remote.behind} commit(s) behind` : "up to date") });
      qc.invalidateQueries({ queryKey: ["cockpit"] });
    } catch (e) {
      host.notifyError(e, title + " failed");
    } finally {
      setBusy("");
    }
  };
  if (q2.error) return box("Plugin update", h("div", { style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error)));
  const d = q2.data || {};
  const i = d.installed || {};
  const r = d.remote || {};
  const behind = r.behind == null ? null : Number(r.behind);
  const state = d.error ? ["not a git checkout", "var(--ui-warning, #c98a00)"] : d.dirty ? ["local edits in the checkout: update refused until they are committed or stashed", "var(--ui-warning, #c98a00)"] : behind == null ? [r.error ? `last check failed: ${r.error}` : "not checked yet", sub.color] : behind > 0 ? [`${behind} commit(s) behind origin/${r.branch || i.branch || ""} (${r.short || ""})`, "var(--ui-accent)"] : ["up to date", "var(--ui-success, #2a9d5c)"];
  return box(
    "Plugin update (this cockpit against its repository)",
    h(
      "div",
      { className: "grid items-center gap-x-3 gap-y-1", style: { gridTemplateColumns: "7rem 1fr" } },
      h("span", { style: sub }, "installed"),
      h("span", null, h("span", { style: mono }, i.short || "?"), i.subject ? ` \xB7 ${i.subject}` : "", i.date ? h("span", { style: sub }, ` \xB7 ${ago(i.date)} ago \xB7 ${i.branch || ""}`) : null),
      h("span", { style: sub }, "repository"),
      h("span", { style: { color: state[1] } }, state[0], r.checked_at ? h("span", { style: sub }, ` \xB7 checked ${ago(new Date(r.checked_at * 1e3).toISOString())} ago`) : null),
      d.desktop_stale ? h("span", { style: sub }, "Desktop") : null,
      d.desktop_stale ? h("span", { style: { color: "var(--ui-warning, #c98a00)" } }, d.desktop_stale) : null
    ),
    h(
      "div",
      { className: "flex items-center gap-2 pt-1" },
      btn(busy === "check" ? "Checking\u2026" : "Check now", () => act("check", "/update-check", "update check"), { disabled: Boolean(busy), title: "git fetch origin and count the commits the checkout is behind (housekeeping does this hourly)" }),
      h("button", {
        type: "button",
        disabled: Boolean(busy) || d.dirty || Boolean(d.error) || !behind,
        onClick: () => act("apply", "/update-apply", "cockpit update"),
        className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40",
        style: { background: "var(--ui-accent)", color: "#fff" },
        title: "fast-forward to origin, refresh the kernel dependencies when they changed, drop stale bytecode, bump the Desktop bundle time, record the revision with Hermes, restart the gateway (it drains running jobs first)"
      }, busy === "apply" ? "Updating\u2026" : "Update now"),
      h("span", { style: sub }, "after an update: the gateway restarts by itself; the rest is one line for your shell, shown here once the update ran")
    ),
    last ? h(
      "div",
      { className: "flex flex-col gap-0.5 pt-1" },
      h("div", { style: { color: "var(--ui-success, #2a9d5c)" } }, last.out),
      ...(last.commits || []).map((line) => h("div", { key: line, style: { ...mono, ...sub } }, line)),
      last.hermes_record ? h("div", { style: sub }, `Hermes's install record: ${last.hermes_record}`) : null,
      h(NextLine, { next: last.next })
    ) : null
  );
}
function NextLine({ next }) {
  const steps = next && next.steps || [];
  if (!steps.length) return null;
  return h(
    "div",
    { className: "flex flex-col gap-1 pt-1", "data-next-line": "1" },
    h("div", { className: "font-medium" }, "Now run, in your shell:"),
    h(
      "div",
      { className: "flex items-start gap-2" },
      h("code", { className: "rounded px-1.5 py-0.5 whitespace-pre-wrap break-all", style: { ...mono, background: "rgba(127,127,127,.12)" } }, next.line),
      copyBtn(next.line, "the line to run after the update")
    ),
    h("div", { style: sub }, steps.map((s) => s.what).join(" \u2192 "))
  );
}
function Settings() {
  const q2 = useQuery({ queryKey: ["cockpit", "settings"], queryFn: () => CTX.rest("/settings"), refetchInterval: (d2) => d2 && d2.apply && d2.apply.running ? 2e3 : 2e4, retry: 1 });
  const qc = useQueryClient();
  const [edit, setForm] = useState10(null);
  const [busy, setBusy] = useState10(false);
  const [gcOut, setGcOut] = useState10(null);
  if (q2.error) return h("div", { className: "p-3 text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  if (q2.isLoading || !q2.data) return h("div", { className: "p-3 text-xs", style: sub }, "loading");
  const d = q2.data;
  const b = d.budget || {};
  const lim = d.limits || {};
  const form = edit || d.settings;
  const set = (path, v) => {
    const f = structuredClone(form);
    const [a, k] = path.split(".");
    if (k) f[a][k] = v;
    else f[a] = v;
    setForm(f);
  };
  const act = async (path, body, title) => {
    setBusy(true);
    try {
      const r = await post(path, body);
      host.notify({ kind: "success", title, message: r.out });
      qc.invalidateQueries({ queryKey: ["cockpit"] });
    } catch (e) {
      host.notifyError(e, title + " failed");
    } finally {
      setBusy(false);
    }
  };
  const field = (path, value, props = {}) => h("input", { type: "number", value: value ?? "", onChange: (e) => set(path, num(e.target.value)), className: "w-20 rounded border bg-transparent px-1.5 py-0.5 text-right", style: { borderColor: stroke, fontVariantNumeric: "tabular-nums" }, ...props });
  const row = (label, hint, input) => h("div", { className: "grid items-center gap-3 py-1", style: { gridTemplateColumns: "11rem 6rem 1fr" } }, h("div", { className: "font-medium" }, label), input, h("div", { style: sub }, hint));
  const bar = (pct, cap) => h("div", { className: "h-2 rounded", style: { background: "rgba(127,127,127,.18)" } }, h("div", { className: "h-2 rounded", style: { width: Math.min(100, pct) + "%", background: pct >= (cap || 100) ? "var(--ui-danger, #d33)" : pct >= (cap || 100) * 0.8 ? "var(--ui-warning, #c98a00)" : "var(--ui-success, #2a9d5c)" } }));
  const monthPct = b.cap_usd ? 100 * b.month_usd / b.cap_usd : 0;
  const w = b.window;
  const dirty = JSON.stringify(form) !== JSON.stringify(d.settings);
  const g = d.worktree_gc || {};
  const gl = g.last || {};
  const gcForm = form.worktree_gc || { enabled: false, days: 14 };
  const gcRun = async (dry) => {
    setBusy(true);
    try {
      const r = await post("/worktree-gc", { dry_run: dry, days: gcForm.days });
      setGcOut(r.lines || []);
      host.notify({ kind: "success", title: dry ? "worktree gc preview" : "worktree gc", message: r.out });
      qc.invalidateQueries({ queryKey: ["cockpit"] });
    } catch (e) {
      host.notifyError(e, "worktree gc failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-3 text-xs" },
    b.over ? h("div", { className: "rounded border px-3 py-2", style: { borderColor: "var(--ui-danger, #d33)", color: "var(--ui-danger, #d33)" } }, `Over budget: no new kickoff starts \u2014 ${b.why}`) : null,
    box(
      "Seats per flow (the capacity pills count them; anything queued is a taken seat)",
      ...SEATS.map(([k, label, hint]) => row(label, `${hint} \xB7 ${(lim[k] || [1, 5]).join("\u2013")}`, field(`seats.${k}`, form.seats[k], { min: (lim[k] || [1])[0], max: (lim[k] || [1, 5])[1], step: 1 })))
    ),
    box(
      "Budget (stops new kickoffs; the lanes already running finish)",
      row("Monthly cap, $", `the Hermes stack's list-price estimate this month (the Usage page): \u2248$${(b.month_usd || 0).toFixed(2)}${b.cap_usd ? ` of $${b.cap_usd.toFixed(2)}` : " \xB7 0 = no cap"}`, field("budget.monthly_usd", form.budget.monthly_usd, { min: 0, step: 10 })),
      b.cap_usd ? bar(monthPct, 100) : null,
      row("Plan window ceiling, %", w ? `the fullest provider plan window: ${w.name} ${w.used}% used, resets in ${w.resets_in}` : (b.unmetered || []).length && !b.error ? `no plan windows: Hermes reads none for ${b.unmetered.join(", ")} (not metered)` : "the provider plan windows (hermes usage) could not be read", field("budget.plan_window_max_pct", form.budget.plan_window_max_pct, { min: 1, max: 100, step: 5 })),
      w ? bar(w.used, form.budget.plan_window_max_pct) : null,
      (b.ignored || []).length ? h("div", { style: sub }, `not counted: ${b.ignored.join(", ")} \u2014 no Hermes lane runs that model (the lanes run ${(b.families || []).join(", ") || "\u2026"})`) : null
    ),
    box("External browser", row("Lend it for, hours", "how long a test kickoff keeps the external browser (your Chrome) when you tick it on the kickoff; only that test uses it, and its failure videos come from cockpit record", field("shared_chrome_hours", form.shared_chrome_hours, { min: 0.25, max: 24, step: 0.5 }))),
    box(
      "Worktrees (a daily pass removes the ticket folders under wt/ nothing touched for a while; off by default)",
      row(
        "Remove stale worktrees",
        "a folder goes only when nothing under it was touched, no slot or open card holds the ticket, no process runs inside it, every checkout is clean and its commits are on a remote; branches stay",
        h("input", { type: "checkbox", checked: Boolean(gcForm.enabled), onChange: (e) => set("worktree_gc.enabled", e.target.checked), className: "justify-self-start", "data-worktree-gc": "1" })
      ),
      row("Untouched for, days", `the age a folder must have before it goes \xB7 ${(lim.worktree_gc_days || [1, 365]).join("\u2013")}`, field("worktree_gc.days", gcForm.days, { min: (lim.worktree_gc_days || [1])[0], max: (lim.worktree_gc_days || [1, 365])[1], step: 1 })),
      h(
        "div",
        { className: "flex items-center gap-2 pt-1" },
        btn("Preview", () => gcRun(true), { disabled: busy, title: "list what a pass would remove now, with the reason every other folder stays (cockpit worktree gc --dry-run)" }),
        btn("Run now", () => gcRun(false), { disabled: busy, title: "one pass now, whatever the switch says (cockpit worktree gc)" }),
        h("span", { style: sub }, gl.ran_at ? `last pass ${ago(new Date(gl.ran_at * 1e3).toISOString())} ago: ${gl.summary || ""}` : "no automatic pass yet")
      ),
      gcOut ? h("pre", { className: "whitespace-pre-wrap pt-1", style: { ...mono, ...sub } }, gcOut.join("\n")) : null
    ),
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("button", { type: "button", disabled: busy || !dirty, onClick: () => act("/settings", { settings: form }, "settings").then(() => setForm(null)), className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, "Save"),
      dirty ? btn("Discard", () => setForm(null)) : null,
      d.missing_lanes && d.missing_lanes.length ? h(
        "span",
        { className: "flex items-center gap-2" },
        h("span", { style: { color: "var(--ui-warning, #c98a00)" } }, `no profile yet for ${d.missing_lanes.join(", ")}`),
        btn(d.apply.running ? "Applying\u2026" : "Apply profiles", () => act("/settings-apply", {}, "cockpit setup apply"), { disabled: busy || d.apply.running, title: "cockpit setup apply: creates the lanes the seats ask for (about a minute)" })
      ) : null,
      d.apply.running ? h("span", { style: sub }, "cockpit setup apply running\u2026") : null
    ),
    d.apply.log ? h("details", null, h("summary", { className: "cursor-pointer", style: sub }, `last apply${d.apply.rc != null ? ` (exit ${d.apply.rc})` : ""}`), h("pre", { className: "whitespace-pre-wrap", style: mono }, d.apply.log)) : null,
    h("div", { style: sub }, `Stored in ${d.path || "hermes/watch/settings.json"}. A seat taken away keeps its profile; nothing gives it cards.`),
    h(PluginUpdate)
  );
}

// src/views/advisories.js
import { useState as useState12 } from "react";

// src/views/live.js
import { useState as useState11, useEffect as useEffect7 } from "react";
var clockOf = (ts2, digits = 8) => {
  const text = String(ts2 || "");
  const d = new Date(text);
  if (Number.isNaN(d.getTime()) || !/(Z|[+-]\d\d:?\d\d)$/i.test(text)) return text.slice(11, 11 + digits);
  return [d.getHours(), d.getMinutes(), d.getSeconds()].map((n) => String(n).padStart(2, "0")).join(":").slice(0, digits);
};
var LIVE_COLS = "1rem 5.5rem 1fr 4rem";
var ENTRY_COLOR = { prompt: "var(--ui-accent)", text: "var(--ui-text-primary, inherit)", tool_use: "var(--ui-text-secondary)", tool_result: "var(--ui-text-tertiary)", thinking: "var(--ui-text-quaternary)", result: "var(--ui-success, #2a9d5c)", system: "var(--ui-text-quaternary)" };
var errText = (e) => String(e && (e.detail || e.message) || e || "request failed").slice(0, 300);
var StreamError = ({ err }) => err ? h("span", { className: "truncate", style: { color: "var(--ui-danger, #d33)", maxWidth: "60%" }, title: err }, "\u26A0 backend error, retrying: " + err) : null;
function TranscriptEntry({ e, showThinking }) {
  const [open, setOpen] = useState11(false);
  if (e.kind === "thinking" && !showThinking) return null;
  const lane = e.src === "hermes" && e.who ? e.who + " " : e.src === "claude" && e.who === "advisor" ? "advisor " : "";
  const head = lane + (e.kind === "prompt" ? "\u203A prompt" : e.kind === "text" ? "\u25C6 " + (e.model ? e.model.replace("claude-", "") : "says") : e.kind === "tool_use" ? "\u2699 " + (e.name || "tool") : e.kind === "tool_result" ? (e.error ? "\u2717 " : "\u21B3 ") + (e.name || "result") : e.kind === "result" ? "\u25A0 result" : e.kind === "thinking" ? "\u2234 thinking" : "\xB7 " + e.kind);
  const long = (e.text || "").length > 700 || e.kind === "tool_result" || e.kind === "tool_use";
  const rendered = (e.kind === "text" || e.kind === "prompt" || e.kind === "result") && e.html;
  const body = e.kind === "tool_use" ? open ? e.input : e.summary : long && !open ? (e.text || "").slice(0, e.kind === "tool_result" ? 240 : 700) + (e.text && e.text.length > 240 ? " [more]" : "") : e.text;
  const meta = e.kind === "result" ? h("div", { className: "text-[0.6875rem]", style: sub }, `${e.turns || "?"} turns${e.cost != null ? " \xB7 $" + Number(e.cost).toFixed(3) : ""}${e.duration ? " \xB7 " + Math.round(e.duration / 1e3) + "s" : ""}`) : null;
  return h(
    "div",
    { className: "grid gap-2 py-1 border-b", style: { gridTemplateColumns: "7.5rem 1fr", borderColor: "rgba(127,127,127,.12)", opacity: e.side ? 0.85 : 1 } },
    h("div", { className: "text-[0.6875rem] truncate", style: { color: ENTRY_COLOR[e.kind] || sub.color, paddingLeft: e.side ? ".75rem" : 0 }, title: (e.agent ? "subagent " + e.agent + " \xB7 " : "") + (e.ts || "") }, (e.side ? "\u21B3 " : "") + head, e.ts ? h("div", { style: { color: "var(--ui-text-quaternary)" } }, (e.ticket ? e.ticket + " \xB7 " : "") + clockOf(e.ts)) : null),
    rendered && (!long || open || e.kind !== "prompt") ? h("div", { className: "min-w-0" }, h(RichMd, { className: "rounded px-2", style: { background: e.kind === "prompt" ? "rgba(56,139,253,.08)" : "transparent", borderLeft: e.kind === "prompt" ? "2px solid var(--ui-accent)" : "none" }, html: e.html }), meta) : h("div", { className: "min-w-0" }, h("pre", { className: "whitespace-pre-wrap text-xs cursor-pointer rounded px-2", style: { ...mono, color: ENTRY_COLOR[e.kind] || "inherit", margin: 0, background: e.kind === "tool_result" ? "rgba(127,127,127,.06)" : "transparent" }, onClick: () => setOpen(!open), title: long ? "click to expand / collapse" : "" }, body), meta)
  );
}
function Transcript({ path }) {
  const [err, setErr] = useState11("");
  const [entries, setEntries] = useState11([]);
  const [off, setOff] = useState11(-1);
  const [running, setRunning] = useState11(false);
  const [follow, setFollow] = useState11(true);
  const [showThinking, setShowThinking] = useState11(false);
  const boxRef = { current: null };
  useEffect7(() => {
    setEntries([]);
    setOff(-1);
    setRunning(true);
  }, [path]);
  useEffect7(() => {
    let stop = false;
    let timer = null;
    const tick = async () => {
      try {
        const r = await CTX.rest(`/coding-tail?path=${encodeURIComponent(path)}&offset=${off}`);
        if (stop) return;
        setErr("");
        if (r.entries.length) setEntries((xs) => [...xs, ...r.entries].slice(-2500));
        setOff(r.offset);
        setRunning(r.running);
        timer = setTimeout(tick, r.running ? 2e3 : 8e3);
      } catch (e) {
        if (!stop) {
          setErr(errText(e));
          timer = setTimeout(tick, 8e3);
        }
      }
    };
    tick();
    return () => {
      stop = true;
      if (timer) clearTimeout(timer);
    };
  }, [path, off]);
  useEffect7(() => {
    if (follow && boxRef.current) boxRef.current.scrollTop = boxRef.current.scrollHeight;
  });
  return h(
    "div",
    { className: "flex h-full flex-col gap-1" },
    h(
      "div",
      { className: "flex items-center gap-2 text-xs" },
      h("span", { style: { color: running ? "var(--ui-success, #2a9d5c)" : sub.color } }, running ? "\u25CF live" : "\u25CB finished"),
      h(StreamError, { err }),
      h("span", { style: sub }, `${entries.length} entries`),
      h("label", { className: "ml-auto flex items-center gap-1 cursor-pointer", style: sub }, h("input", { type: "checkbox", checked: follow, onChange: (e) => setFollow(e.target.checked) }), "follow"),
      h("label", { className: "flex items-center gap-1 cursor-pointer", style: sub }, h("input", { type: "checkbox", checked: showThinking, onChange: (e) => setShowThinking(e.target.checked) }), "thinking"),
      btn("Reveal", () => CTX.os.revealPath(path))
    ),
    h(
      "div",
      { ref: (el) => {
        boxRef.current = el;
      }, className: "flex-1 overflow-auto rounded border px-2", style: { borderColor: stroke, minHeight: 0 }, onScroll: (e) => {
        const el = e.target;
        const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
        if (!atBottom && follow) setFollow(false);
      } },
      ...entries.map((e, i) => h(TranscriptEntry, { key: i, e, showThinking })),
      !entries.length ? h("div", { className: "p-3 text-xs", style: sub }, "waiting for the first lines") : null
    )
  );
}
function LaneStream({ card }) {
  const [err, setErr] = useState11("");
  const [entries, setEntries] = useState11([]);
  const [last, setLast] = useState11("");
  const [running, setRunning] = useState11(false);
  const [follow, setFollow] = useState11(true);
  const boxRef = { current: null };
  useEffect7(() => {
    setEntries([]);
    setLast("");
  }, [card]);
  useEffect7(() => {
    let stop = false;
    let timer = null;
    const tick = async () => {
      try {
        const r = await CTX.rest(`/lane-stream?card=${encodeURIComponent(card)}&since=${encodeURIComponent(last)}`);
        if (stop) return;
        setErr("");
        if (r.entries.length) {
          setEntries((xs) => [...xs, ...r.entries].slice(-1500));
          setLast(r.last || last);
        }
        setRunning(r.running);
        timer = setTimeout(tick, r.running ? 2500 : 1e4);
      } catch (e) {
        if (!stop) {
          setErr(errText(e));
          timer = setTimeout(tick, 1e4);
        }
      }
    };
    tick();
    return () => {
      stop = true;
      if (timer) clearTimeout(timer);
    };
  }, [card, last]);
  useEffect7(() => {
    if (follow && boxRef.current) boxRef.current.scrollTop = boxRef.current.scrollHeight;
  });
  return h(
    "div",
    { className: "flex h-full flex-col gap-1" },
    h("div", { className: "flex items-center gap-2 text-xs" }, h("span", { style: { color: running ? "var(--ui-success, #2a9d5c)" : sub.color } }, running ? "\u25CF live" : "\u25CB finished"), h(StreamError, { err }), h("span", { style: sub }, `${entries.length} entries`), h("label", { className: "ml-auto flex items-center gap-1 cursor-pointer", style: sub }, h("input", { type: "checkbox", checked: follow, onChange: (e) => setFollow(e.target.checked) }), "follow")),
    h(
      "div",
      { ref: (el) => {
        boxRef.current = el;
      }, className: "flex-1 overflow-auto rounded border px-2", style: { borderColor: stroke, minHeight: 0 }, onScroll: (e) => {
        const el = e.target;
        if (el.scrollHeight - el.scrollTop - el.clientHeight > 40 && follow) setFollow(false);
      } },
      ...entries.map((e, i) => h(TranscriptEntry, { key: i, e, showThinking: false })),
      !entries.length ? h("div", { className: "p-3 text-xs", style: sub }, "no conversation recorded for this card yet") : null
    )
  );
}
function LaneLog({ path }) {
  const [err, setErr] = useState11("");
  const [text, setText] = useState11("");
  const [off, setOff] = useState11(-1);
  const [running, setRunning] = useState11(true);
  const [follow, setFollow] = useState11(true);
  const boxRef = { current: null };
  useEffect7(() => {
    setText("");
    setOff(-1);
    setRunning(true);
  }, [path]);
  useEffect7(() => {
    let stop = false;
    let timer = null;
    const tick = async () => {
      try {
        const r = await CTX.rest(`/lane-tail?path=${encodeURIComponent(path)}&offset=${off}`);
        if (stop) return;
        setErr("");
        if (r.text) setText((t) => (t + r.text).slice(-4e5));
        setOff(r.offset);
        setRunning(r.running);
        timer = setTimeout(tick, r.running ? 2e3 : 8e3);
      } catch (e) {
        if (!stop) {
          setErr(errText(e));
          timer = setTimeout(tick, 8e3);
        }
      }
    };
    tick();
    return () => {
      stop = true;
      if (timer) clearTimeout(timer);
    };
  }, [path, off]);
  useEffect7(() => {
    if (follow && boxRef.current) boxRef.current.scrollTop = boxRef.current.scrollHeight;
  });
  return h(
    "div",
    { className: "flex h-full flex-col gap-1" },
    h("div", { className: "flex items-center gap-2 text-xs" }, h("span", { style: { color: running ? "var(--ui-success, #2a9d5c)" : sub.color } }, running ? "\u25CF live" : "\u25CB finished"), h(StreamError, { err }), h("label", { className: "ml-auto flex items-center gap-1 cursor-pointer", style: sub }, h("input", { type: "checkbox", checked: follow, onChange: (e) => setFollow(e.target.checked) }), "follow"), btn("Reveal", () => CTX.os.revealPath(path))),
    h("pre", { ref: (el) => {
      boxRef.current = el;
    }, className: "flex-1 overflow-auto whitespace-pre-wrap rounded border p-2 text-xs", style: { ...mono, borderColor: stroke, minHeight: 0 }, onScroll: (e) => {
      const el = e.target;
      if (el.scrollHeight - el.scrollTop - el.clientHeight > 40 && follow) setFollow(false);
    } }, text || "waiting")
  );
}
var perLane = (entries, n) => {
  const seen = {};
  const kept = [];
  for (let i = entries.length - 1; i >= 0; i--) {
    const w = entries[i].who || "";
    seen[w] = (seen[w] || 0) + 1;
    if (seen[w] <= n) kept.push(entries[i]);
  }
  return kept.reverse();
};
function JobStream({ ticket }) {
  const [err, setErr] = useState11("");
  const [entries, setEntries] = useState11([]);
  const [last, setLast] = useState11("");
  const [running, setRunning] = useState11(false);
  const [follow, setFollow] = useState11(true);
  const [who, setWho] = useState11("all");
  const [offered, setOffered] = useState11([]);
  const [seats, setSeats] = useState11(null);
  const boxRef = { current: null };
  useEffect7(() => {
    setEntries([]);
    setLast("");
    setOffered([]);
  }, [ticket]);
  useEffect7(() => {
    let stop = false;
    let timer = null;
    const tick = async () => {
      try {
        const r = await CTX.rest(`/job-stream?ticket=${encodeURIComponent(ticket)}&since=${encodeURIComponent(last)}`);
        if (stop) return;
        setErr("");
        if (r.entries.length) {
          setEntries((xs) => perLane([...xs, ...r.entries], r.per_lane || 300));
          setLast(r.last || last);
        }
        if (r.lanes) setOffered(r.lanes);
        if (r.lane_order) setSeats(r.lane_order);
        setRunning(r.running);
        timer = setTimeout(tick, r.running ? 3e3 : 1e4);
      } catch (e) {
        if (!stop) {
          setErr(errText(e));
          timer = setTimeout(tick, 1e4);
        }
      }
    };
    tick();
    return () => {
      stop = true;
      if (timer) clearTimeout(timer);
    };
  }, [ticket, last]);
  useEffect7(() => {
    if (follow && boxRef.current) boxRef.current.scrollTop = boxRef.current.scrollHeight;
  });
  const lanes = sortLanes([...new Set([...offered, ...entries.map((e) => e.who)].filter(Boolean))], seats);
  const shown = entries.filter((e) => who === "all" || e.who === who);
  const kindColor = (e) => e.src === "board" ? e.kind === "blocked" || e.kind === "gave_up" || e.kind === "protocol_violation" ? "var(--ui-danger, #d33)" : e.kind === "completed" || e.kind === "review_requested" ? "var(--ui-success, #2a9d5c)" : "var(--ui-text-secondary)" : ENTRY_COLOR[e.kind] || sub.color;
  return h(
    "div",
    { className: "flex h-full flex-col gap-1" },
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2 text-xs" },
      h("span", { style: { color: running ? "var(--ui-success, #2a9d5c)" : sub.color } }, running ? "\u25CF a lane is working" : "\u25CB idle"),
      h(StreamError, { err }),
      h("span", { style: sub }, `${shown.length} events`),
      h("div", { className: "flex items-center gap-1 rounded border p-0.5", style: { borderColor: stroke } }, seg(who, "all", "all lanes", setWho), ...lanes.map((l) => seg(who, l, l, setWho))),
      h("label", { className: "ml-auto flex items-center gap-1 cursor-pointer", style: sub }, h("input", { type: "checkbox", checked: follow, onChange: (e) => setFollow(e.target.checked) }), "follow")
    ),
    h(
      "div",
      { ref: (el) => {
        boxRef.current = el;
      }, className: "flex-1 overflow-auto rounded border px-2", style: { borderColor: stroke, minHeight: 0 }, onScroll: (e) => {
        const el = e.target;
        if (el.scrollHeight - el.scrollTop - el.clientHeight > 40 && follow) setFollow(false);
      } },
      ...shown.map((e, i) => e.src !== "board" ? h(TranscriptEntry, { key: i, e, showThinking: false }) : h(
        "div",
        { key: i, className: "grid gap-2 py-1 border-b", style: { gridTemplateColumns: "7.5rem 1fr", borderColor: "rgba(127,127,127,.12)" } },
        h("div", { className: "text-[0.6875rem]", style: { color: kindColor(e) }, title: e.card }, `\u25A3 ${e.who || "board"}`, h("div", { style: { color: "var(--ui-text-quaternary)" } }, (e.ticket ? e.ticket + " \xB7 " : "") + clockOf(e.ts))),
        h("div", { className: "min-w-0 text-xs" }, h("span", { style: { color: kindColor(e) } }, e.kind.replace(/_/g, " ")), h("span", { style: sub }, ` \xB7 ${e.title}`), e.html ? h(RichMd, { className: "rounded px-2", html: e.html }) : null)
      )),
      !shown.length ? h("div", { className: "p-3 text-xs", style: sub }, "nothing yet for this job") : null
    )
  );
}
function Live() {
  const [sub2, setSub2] = useState11("all");
  const [scope, setScope] = useState11("pipeline");
  const jobs = useQuery({ queryKey: ["cockpit", "jobs"], queryFn: () => CTX.rest("/jobs"), refetchInterval: 1e4, retry: 1 });
  const lanes = useQuery({ queryKey: ["cockpit", "lane-runs"], queryFn: () => CTX.rest("/lane-runs"), refetchInterval: 5e3, retry: 1, enabled: sub2 === "hermes" });
  const cc = useQuery({ queryKey: ["cockpit", "coding-sessions", scope], queryFn: () => CTX.rest("/coding-sessions?scope=" + scope), refetchInterval: 5e3, retry: 1, enabled: sub2 === "claude" });
  const [job, setJob] = useState11("all");
  const [sel, setSel] = useState11(null);
  const jobList = jobs.data && jobs.data.jobs || [];
  const activeJob = job;
  const dot = (on) => h("span", { style: { color: on ? "var(--ui-success, #2a9d5c)" : "var(--ui-text-quaternary)" } }, on ? "\u25CF" : "\u25CB");
  const whenOf = (mtime) => {
    const n = Number(mtime);
    if (!Number.isFinite(n) || n <= 0) return "";
    const d = new Date(n * 1e3);
    if (Number.isNaN(d.getTime())) return "";
    return ago(d.toISOString());
  };
  const row = (key, on, who, what, when, item) => trow(LIVE_COLS, { key, onClick: () => setSel(sel && sel.path === item.path ? null : item), selected: sel && sel.path === item.path, children: [h("div", { key: "d" }, dot(on)), h("div", { key: "w", className: "truncate", style: mono }, who), h("div", { key: "t", className: "truncate", title: what }, what), h("div", { key: "a", className: "text-right truncate", style: sub }, when)] });
  const bar = h(
    "div",
    { className: "flex items-center gap-3 px-3 py-1.5 border-b text-xs", style: { borderColor: stroke } },
    h("div", { className: "flex items-center gap-1 rounded border p-0.5", style: { borderColor: stroke } }, seg(sub2, "all", "All (one job, every lane)", setSub2), seg(sub2, "hermes", "Hermes (lane runs)", setSub2), seg(sub2, "claude", "coding tool (transcripts)", setSub2)),
    sub2 === "all" ? h("div", { className: "flex items-center gap-1" }, h("span", { style: sub }, "job:"), selectBox(activeJob || "all", setJob, [["all", `all jobs (${jobList.length})`], ...jobList.map((j) => [j.ticket, `${j.ticket} \xB7 ${ago(j.last)} ago`])], { style: mono })) : null,
    sub2 === "claude" ? h("div", { className: "ml-auto flex items-center gap-1 rounded border p-0.5", style: { borderColor: stroke } }, seg(scope, "pipeline", "pipeline", setScope), seg(scope, "all", "all sessions", setScope)) : null
  );
  if (sub2 === "all") return h("div", { className: "flex min-h-0 flex-1 flex-col" }, bar, jobList.length || activeJob !== "all" ? h("div", { className: "min-h-0 flex-1 p-3" }, h(JobStream, { ticket: activeJob })) : h("div", { className: "p-6 text-center text-xs", style: sub }, "No job on the board yet. Kick one off from the Inbox."));
  const laneRows = lanes.data && lanes.data.runs || [];
  const ccRows = cc.data && cc.data.sessions || [];
  const list = sub2 === "hermes" ? h(
    "div",
    { className: "cockpit-scroll flex min-w-0 flex-col overflow-auto", style: { flex: sel ? "0 0 40%" : "1 1 auto", borderRight: sel ? `1px solid ${stroke}` : "none" } },
    thead(LIVE_COLS, ["", "lane", "card (run log)", ">age"]),
    ...laneRows.map((r) => row("l" + (r.card || r.lane || ""), r.running, r.assignee || r.lane || "?", `${r.title || r.card || ""} \xB7 ${r.status || ""}`, whenOf(r.mtime), { kind: "lane", path: r.path || "", card: r.card || "", label: r.title || r.card || "", transcript: r.transcript || "" })),
    !laneRows.length ? h("div", { className: "p-3 text-xs", style: sub }, "no lane runs yet") : null
  ) : h(
    "div",
    { className: "cockpit-scroll flex min-w-0 flex-col overflow-auto", style: { flex: sel ? "0 0 40%" : "1 1 auto", borderRight: sel ? `1px solid ${stroke}` : "none" } },
    thead(LIVE_COLS, ["", "ticket", "session (first prompt)", ">age"]),
    ...ccRows.flatMap((s) => [
      row("c" + s.id, s.running, s.ticket || (s.dir || "").split("-").slice(-2).join("-"), (s.prompt || "(no prompt yet)").replace(/\s+/g, " "), whenOf(s.mtime), { kind: "claude", path: s.path, label: s.id, ticket: s.ticket || "", session: s.id }),
      ...(s.subagents || []).map((a) => trow(LIVE_COLS, { key: "a" + a.name, onClick: () => setSel(sel && sel.path === a.path ? null : { kind: "claude", path: a.path, label: a.name }), selected: sel && sel.path === a.path, children: [h("div", { key: "d" }, ""), h("div", { key: "w", style: { ...mono, ...sub } }, "\u21B3 advisor"), h("div", { key: "t", className: "truncate", style: sub }, a.name), h("div", { key: "a", className: "text-right", style: sub }, whenOf(a.mtime))] }))
    ]),
    !ccRows.length ? h("div", { className: "p-3 text-xs", style: sub }, scope === "pipeline" ? "No coding tool sessions in the worktrees yet (worker runs persist them from now on)." : "No sessions.") : null
  );
  return h("div", { className: "flex min-h-0 flex-1 flex-col" }, bar, h(
    "div",
    { className: "flex min-h-0 flex-1" },
    list,
    sel ? h(Pane, { onClose: () => setSel(null) }, h(LaneDetail, { sel })) : null
  ));
}
function LaneDetail({ sel }) {
  const [raw, setRaw] = useState11(null);
  useEffect7(() => setRaw(null), [sel.card]);
  const mode = raw === "transcript" || raw === null && sel.transcript ? "transcript" : raw === true ? "raw" : "conv";
  if (sel.kind !== "lane") return h(
    "div",
    { className: "min-w-0 flex-1 flex flex-col gap-2 p-3", style: { minHeight: 0 } },
    detailHead(sel.label, null, "coding tool transcript"),
    sel.ticket && sel.session ? h("div", { className: "flex items-center gap-2 text-xs" }, h(ChatButton, { ticket: sel.ticket, from: sel.session }), h("span", { style: sub }, "an interactive coding tool with this run's context; one chat per ticket, kept until the flow ends")) : null,
    h(Transcript, { path: sel.path })
  );
  return h(
    "div",
    { className: "min-w-0 flex-1 flex flex-col gap-2 p-3", style: { minHeight: 0 } },
    h("div", { className: "flex items-baseline gap-2" }, h("div", { className: "font-medium text-sm" }, sel.label), h("div", { className: "ml-auto flex items-center gap-1 rounded border p-0.5", style: { borderColor: stroke } }, sel.transcript ? seg(mode, "transcript", "agent session", () => setRaw("transcript")) : null, seg(mode, "conv", "conversation", () => setRaw(false)), seg(mode, "raw", "raw run log", () => setRaw(true)))),
    mode === "transcript" ? h(Transcript, { path: sel.transcript }) : mode === "raw" ? h(LaneLog, { path: sel.path }) : h(LaneStream, { card: sel.card })
  );
}

// src/views/advisories.js
var DANGER = "var(--ui-danger, #d33)";
var WARN2 = "var(--ui-warning, #c98a00)";
var ACCENT = "var(--ui-accent)";
var QUIET = "var(--ui-text-tertiary)";
var severityColor = (a) => a.severity === "critical" || a.exploited ? DANGER : a.severity === "high" ? WARN2 : a.severity === "medium" ? ACCENT : QUIET;
var prodHits = (a) => (a.hits || []).filter((x) => x.production);
var hitNames = (a, n = 3) => {
  const hs = [...prodHits(a), ...(a.hits || []).filter((x) => !x.production)].slice(0, n).map((x) => `${x.name}${x.version ? " " + x.version : ""}`);
  const rest = (a.hits || []).length - hs.length;
  return hs.join(", ") + (rest > 0 ? ` +${rest}` : "");
};
var fixText = (a) => {
  const f = a.fix || {};
  return f.time ? `fix ${ago(f.time)} ago` : f.versions && f.versions.length ? `fixed in ${f.versions.join(", ")}` : "";
};
var fixLine = (a) => {
  const f = a.fix || {};
  return f.time ? `fix expected ${String(f.time).replace("T", " ").slice(0, 16)}${f.versions && f.versions.length ? " \xB7 " + f.versions.join(", ") : ""}` : f.versions && f.versions.length ? `fixed in ${f.versions.join(", ")}` : "no fix known yet";
};
var alertable = (a) => Boolean(a && a.alert && !a.acknowledged);
var advisoryWhat = (a) => {
  const fx = fixText(a);
  return `${a.severity || "unknown"} ${a.exploited ? "exploited " : ""}advisory: ${a.title || a.id} \u2014 hits ${hitNames({ ...a, hits: prodHits(a) }, 3) || "none in production"}${fx ? " \xB7 " + fx : ""}`;
};
var sourcesHealth = (sources) => Object.entries(sources || {}).map(([n, s]) => s && s.ok ? `${n} ok ${s.checked ? clockOf(s.checked, 5) : ""}`.trim() : `${n} failed: ${s && s.error || "no answer"}`).join(" \xB7 ");
var bumpPill = (p) => h("button", {
  key: `${p.repo}#${p.number}`,
  type: "button",
  title: `${p.repo}#${p.number} \xB7 ${p.title || ""}${p.covers && p.covers.length ? " \xB7 " + p.covers.join(", ") : ""}`,
  onClick: (e) => {
    e.stopPropagation();
    if (p.url) openWeb(p.url);
  },
  className: "rounded px-1 text-[0.6875rem] whitespace-nowrap",
  style: { border: `1px solid ${ACCENT}`, color: ACCENT, background: "rgba(56,139,253,.08)" }
}, `\u{1F916} #${p.number}`);
function AdvisoryRow({ a, selected, onClick }) {
  const color = severityColor(a);
  return h(
    "div",
    { onClick, "data-advisory": a.id, className: "flex items-center gap-2 px-3 py-0.5 border-b text-xs cursor-pointer", style: { borderColor: stroke, background: selected ? "rgba(56,139,253,.10)" : void 0 } },
    h("span", { className: "rounded px-1 text-[0.6875rem] font-medium whitespace-nowrap", style: { border: `1px solid ${color}`, color } }, a.severity || "unknown"),
    a.exploited ? h("span", { title: "exploited in the wild" }, "\u26A1") : null,
    h("span", { className: "whitespace-nowrap", style: sub }, a.status || "candidate"),
    h("span", { className: "truncate", title: a.title || "" }, h("span", { style: mono }, a.id), " ", a.title || ""),
    h("span", { className: "truncate", style: sub, title: hitNames(a, 12) }, hitNames({ ...a, hits: prodHits(a) }, 2) || "no production hit"),
    ...(a.bump_prs || []).map(bumpPill),
    a.acknowledged ? h("span", { className: "whitespace-nowrap", style: sub, title: a.acknowledged.note || "" }, "ack") : null,
    h("span", { className: "ml-auto whitespace-nowrap", style: sub }, a.last_seen ? ago(a.last_seen) + " ago" : "")
  );
}
function AdvisoryPanel({ a, onDone }) {
  const [note, setNote] = useState12("");
  const [busy, setBusy] = useState12(false);
  const act = async (path, body, msg) => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await post(path, body);
      host.notify({ kind: "success", title: msg, message: r.out });
      onDone();
    } catch (e) {
      host.notifyError(e, "failed");
    } finally {
      setBusy(false);
    }
  };
  const color = severityColor(a);
  const hits = a.hits || [];
  const head = `${a.severity || "unknown"}${a.cvss != null ? " \xB7 cvss " + a.cvss : ""}${a.exploited ? " \xB7 exploited in the wild" : ""}${a.trust === "low" ? " \xB7 low trust" : ""}${a.last_seen ? " \xB7 seen " + ago(a.last_seen) + " ago" : ""}`;
  const cols = { gridTemplateColumns: "1fr 7rem 9rem 1fr 7rem" };
  return h(
    "div",
    { className: "flex flex-col gap-2 p-3 text-xs" },
    detailHead(a.id, { text: a.status || "candidate", color }, head),
    h("div", { className: "font-medium" }, a.title || ""),
    a.summary ? h("div", { className: "whitespace-pre-wrap" }, a.summary) : h("div", { style: sub }, "(no summary)"),
    h(
      "div",
      { className: "overflow-auto rounded border", style: { borderColor: stroke } },
      h("div", { className: "cockpit-head grid gap-2 px-2 py-1 border-b", style: { ...cols, borderColor: stroke } }, h("span", null, "component"), h("span", null, "version"), h("span", null, "repo"), h("span", null, "where"), h("span", null, "fixed in")),
      ...hits.length ? hits.map((x, i) => h(
        "div",
        { key: i, className: "grid gap-2 px-2 py-0.5 items-center", style: { ...cols, opacity: x.production ? 1 : 0.7 } },
        h("span", { className: "truncate", title: `${x.kind || ""} ${x.ecosystem || ""}`.trim() }, x.production ? h("span", { className: "font-medium" }, x.name) : x.name, h("span", { style: sub }, x.production ? " \xB7 production" : " \xB7 dev")),
        h("span", { style: mono }, x.version || "\u2013", x.version_checked === false ? h("span", { style: sub, title: "matched by name: the version could not be checked" }, " ?") : null),
        h("span", { className: "truncate", style: mono }, x.repo || ""),
        h("span", { className: "truncate", style: sub, title: x.where || "" }, x.where || ""),
        h("span", { style: mono }, x.fixed_in || "\u2013")
      )) : [h("div", { key: "none", className: "px-2 py-1", style: sub }, "no component of the stack matched (a name-only candidate)")]
    ),
    h("div", null, h("span", { style: sub }, "fix: "), fixLine(a)),
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2" },
      h("span", { style: sub }, "sources: "),
      (a.via || [a.source]).filter(Boolean).join(", "),
      ...Array.isArray(a.sources) ? a.sources.filter((s) => s && s.url).map((s) => h("a", { key: s.url, href: s.url, title: s.url, onClick: (e) => {
        e.preventDefault();
        openWeb(s.url);
      }, style: { color: ACCENT } }, s.name || s.url)) : [],
      a.url ? h("a", { href: a.url, onClick: (e) => {
        e.preventDefault();
        openWeb(a.url);
      }, style: { color: ACCENT } }, "open the advisory") : null
    ),
    a.bump_prs && a.bump_prs.length ? h("div", { className: "flex flex-wrap items-center gap-1" }, h("span", { style: sub }, "bump PR(s) in flight: "), ...a.bump_prs.map(bumpPill)) : null,
    a.acknowledged ? h(
      "div",
      { className: "flex flex-col gap-1 rounded border p-2", style: { borderColor: stroke } },
      h("div", null, h("span", { style: sub }, `acknowledged ${a.acknowledged.time ? ago(a.acknowledged.time) + " ago" : ""}: `), a.acknowledged.note || "(no note)"),
      h("div", null, btn("Unacknowledge", () => act("/advisory-unack", { id: a.id }, `${a.id}: unacknowledged`), { disabled: busy, title: "an alert comes back to the Inbox" }))
    ) : h(
      "div",
      { className: "flex flex-col gap-1" },
      h(ClearableTextarea, { value: note, onChange: (e) => setNote(e.target.value), rows: 2, placeholder: "why this is fine, or what was done (kept with the advisory)", className: "rounded border bg-transparent px-1.5 py-1 text-xs", style: { borderColor: stroke } }),
      h(
        "div",
        { className: "flex items-center gap-2" },
        btn(busy ? "working" : "Acknowledge", () => act("/advisory-ack", { id: a.id, note }, `${a.id} acknowledged`), { accent: true, disabled: busy, title: "the row leaves the Inbox; the Platform tab keeps it with your note" }),
        h("button", { type: "button", disabled: busy, onClick: () => act("/advisory-card", { id: a.id }, `${a.id}: analyst card made`), className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40", style: { background: ACCENT, color: "#fff" }, title: "an analyst assesses it: reachable in the stack, on production, the fix; the verdict lands as a card comment" }, busy ? "working" : "Make an analyst card"),
        h("span", { style: sub }, "One card per advisory while it is open.")
      )
    )
  );
}
function AdvisoriesTab({ data, onDone }) {
  const [sel, setSel] = useState12(null);
  const advs = data && data.advisories || [];
  const picked = sel ? advs.find((a) => a.id === sel) : null;
  const comps = Object.entries((data && data.manifest || {}).components || {}).map(([k, n]) => `${n} ${k}`).join(" \xB7 ");
  return h(
    "div",
    { className: "flex min-h-0 flex-1" },
    h(
      "div",
      { className: "flex min-w-0 flex-1 flex-col overflow-auto" },
      h("div", { className: "px-3 py-1 text-xs border-b", style: { ...sub, borderColor: stroke } }, `${advs.length} advisor${advs.length === 1 ? "y" : "ies"} \xB7 ${data && data.time ? "scanned " + ago(data.time) + " ago" : "never scanned"} \xB7 stack: ${comps || "no manifest yet"} \xB7 ${sourcesHealth(data && data.sources) || "no source has run"}`),
      ...advs.length ? advs.map((a) => h(AdvisoryRow, { key: a.id, a, selected: sel === a.id, onClick: () => setSel(sel === a.id ? null : a.id) })) : [h("div", { key: "none", className: "p-3 text-xs", style: sub }, "no advisory touches the stack")]
    ),
    picked ? h("div", { className: "overflow-auto", style: { width: "34rem", borderLeft: `1px solid ${stroke}` } }, h(AdvisoryPanel, { a: picked, onDone: () => {
      setSel(null);
      onDone && onDone();
    } })) : null
  );
}

// src/views/inbox.js
function FileButtons({ files }) {
  const [file, setFile] = useState13(null);
  const media = files.filter((f) => f.kind === "image" || f.kind === "video" || f.kind === "pdf");
  const rest = files.filter((f) => !(f.kind === "image" || f.kind === "video" || f.kind === "pdf"));
  const fileBtn = (f) => h("button", {
    key: f.path,
    type: "button",
    onClick: () => setFile(file && file.path === f.path ? null : f),
    title: `${f.rel} \xB7 ${fmtSize(f.size || 0)}`,
    className: "rounded border px-1 text-[0.6875rem]",
    style: { borderColor: file && file.path === f.path ? "var(--ui-accent)" : stroke, color: f.kind === "image" ? "var(--ui-accent)" : f.kind === "video" ? "var(--ui-success, #2a9d5c)" : "var(--ui-text-secondary)" }
  }, (f.kind === "image" ? "\u{1F5BC} " : f.kind === "video" ? "\u25B6 " : f.kind === "pdf" ? "\u{1F4C4} " : "") + f.rel.split("/").pop());
  return h("div", { className: "flex flex-col gap-1" }, h("div", { className: "flex flex-wrap gap-1" }, ...media.map(fileBtn), ...rest.map(fileBtn)), file ? h(Viewer, { file, onClose: () => setFile(null) }) : null);
}
function CardView({ c }) {
  const a = c.attachments || { docs: [], dirs: [], files: [], brief: null };
  const docs = a.docs || [];
  const dirs = a.dirs || [];
  const files = a.files || [];
  const comments = c.comments || [];
  const events = c.events || [];
  return h(
    "div",
    { className: "flex flex-col gap-2 text-xs" },
    h("div", { className: "flex flex-wrap items-center gap-2" }, (c.prs || []).length ? h("span", { className: "flex items-center gap-2" }, h("span", { style: sub }, "PRs:"), prList(c.prs)) : null),
    h("div", { className: "flex flex-wrap gap-2", style: sub }, h("span", null, c.status), h("span", null, c.assignee), c.created ? h("span", null, "created " + ago(c.created) + " ago") : null, c.skills ? h("span", null, "skills " + (Array.isArray(c.skills) ? c.skills.join(", ") : c.skills)) : null, c.workspace ? h("span", { style: mono }, c.workspace) : null),
    // the only section open by default: issue · fix · ruled out · changes, in platform words
    h(TicketTools, { ticket: ticketOf(c.title), card: c.id, part: "chat" }),
    h(Section, { title: "Brief", open: true, color: "var(--ui-accent)" }, a.brief ? h(RichMd, { html: a.brief }) : h("div", { style: sub }, "no Brief on this card yet (the plan format asks the lane for one: issue \xB7 fix \xB7 ruled out \xB7 changes)")),
    h(TicketTools, { ticket: ticketOf(c.title), card: c.id, part: "demo" }),
    // a card that works in a ticket worktree: the patch to review, uncommitted changes included, and the IDE on it
    c.worktree ? h(Section, { title: `Diff \xB7 ${c.worktree.repo} worktree (vs origin, the uncommitted patch included)`, extra: btn("Open IDE", () => openIde({ ticket: c.worktree.ticket }), { title: "VS Code on the ticket workspace" }) }, h(DiffPanel, { params: { ticket: c.worktree.ticket, repo: c.worktree.repo }, defaultMode: "origin" })) : null,
    ...docs.map((d) => h(Section, { key: d.path, title: `Plan \xB7 ${(d.rel || "").split("/").slice(-2).join("/")}`, extra: btn("Open", () => openFile(d.path)) }, h(RichMd, { html: d.html }))),
    ...dirs.map((d) => h(Section, { key: d.path, title: `Evidence \xB7 ${(d.rel || "").split("/").slice(-2).join("/")} (${(d.files || []).length} files)`, extra: btn("Reveal", () => CTX.os.revealPath(d.path)) }, h(FileButtons, { files: d.files || [] }))),
    files.length ? h(Section, { title: `Files (${files.length})` }, h(FileButtons, { files })) : null,
    h(Section, { title: "Card body" }, h(RichMd, { html: c.body_html })),
    c.result_html ? h(Section, { title: "Result", color: "var(--ui-success, #2a9d5c)" }, h(RichMd, { html: c.result_html })) : null,
    c.error ? h("div", { className: "rounded border px-2 py-1", style: { borderColor: "var(--ui-danger, #d33)", color: "var(--ui-danger, #d33)" } }, String(c.error).slice(0, 600)) : null,
    comments.length ? h(Section, { title: `Comments (${comments.length})` }, ...comments.map((m, i) => h("div", { key: i, className: "rounded border px-2.5 py-1.5", style: { borderColor: stroke } }, h("div", { style: sub }, `${m.author} \xB7 ${m.ts ? ago(m.ts) + " ago" : ""}`), h(RichMd, { className: "", html: m.html })))) : null,
    events.length ? h("div", { style: sub }, "events: " + events.map((e) => `${e.kind} ${ago(e.ts)}`).join(" \xB7 ")) : null
  );
}
var CRED = /^CREDENTIALS NEEDED\s*·\s*(\S+)\s*·\s*([^\s·]+)\s*(?:·\s*([\s\S]*))?$/;
var credentialAsk = (q2) => {
  const m = CRED.exec((q2 || "").trim());
  if (!m || !String(m[2]).includes("@")) return null;
  return { email: m[2], why: (m[3] || "").trim() };
};
function CredentialsForm({ c, ask, refresh }) {
  const [email, setEmail] = useState13(ask.email);
  const [pw, setPw] = useState13("");
  const [key, setKey] = useState13("");
  const [busy, setBusy] = useState13(false);
  const twoFactor = /^2FA\b/i.test(ask.why || "");
  const ok = Boolean(email.trim() && pw);
  const save = async () => {
    if (!ok || busy) return;
    setBusy(true);
    try {
      const r = await post("/staging-credentials", { id: c.id, email: email.trim(), password: pw, otp: key.replace(/\s+/g, "") || void 0 });
      host.notify({ kind: "success", title: `${c.ticket || c.id}: staging login stored`, message: r.out });
      refresh();
    } catch (e) {
      host.notifyError(e, "storing the login failed");
    } finally {
      setPw("");
      setKey("");
      setBusy(false);
    }
  };
  const field = (props) => h("input", { ...props, className: "w-full rounded border bg-transparent px-2 py-1 text-xs", style: { borderColor: stroke } });
  return h(
    "div",
    { className: "cockpit-creds mt-2 flex flex-col gap-2 rounded-md border px-3 py-2 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)", background: "rgba(201,138,0,.07)" } },
    h("div", { className: "cockpit-head", style: { color: "var(--ui-warning, #c98a00)" } }, "staging login needed"),
    ask.why ? h("div", null, ask.why) : null,
    h("label", { className: "flex flex-col gap-0.5" }, h("span", { style: sub }, "test account (email)"), field({ type: "email", value: email, onChange: (e) => setEmail(e.target.value), autoComplete: "off", spellCheck: false })),
    h("label", { className: "flex flex-col gap-0.5" }, h("span", { style: sub }, "password"), field({ type: "password", value: pw, onChange: (e) => setPw(e.target.value), autoComplete: "new-password", autoFocus: true, onKeyDown: (e) => {
      if (e.key === "Enter") save();
    } })),
    h(
      "label",
      { className: "flex flex-col gap-0.5" },
      h("span", { style: sub }, twoFactor ? "authenticator key (the 2FA secret, not a code)" : "authenticator key (optional: only for a login with 2FA)"),
      field({ type: "password", value: key, onChange: (e) => setKey(e.target.value), autoComplete: "off", spellCheck: false, autoFocus: twoFactor })
    ),
    h("div", { style: sub }, `Stored only in this lane's Hermes vault, bound to ${ask.origin || "the origin in the pack"}. The lane fills it without seeing it; it never reaches the board or a log. Use a staging test account only.`),
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("button", { type: "button", disabled: !ok || busy, onClick: save, className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "working" : "Save to vault & resume"),
      btn("Stop", async () => {
        try {
          await post("/answer", { id: c.id, text: "stop: no staging login; I will take it from here." });
          refresh();
        } catch (e) {
          host.notifyError(e, "stop failed");
        }
      }, { danger: true, title: "closes the card; nothing re-runs" })
    )
  );
}
function PackAskForm({ c, refresh }) {
  const ask = c.pack_ask;
  const [busy, setBusy] = useState13(false);
  const [reason, setReason] = useState13("");
  const act = async (fn, done) => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await fn();
      host.notify({ kind: "success", title: `${c.ticket || c.id}: ${done}`, message: r.out });
      refresh();
    } catch (e) {
      host.notifyError(e, `${ask.name} failed`);
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "mt-2 flex flex-col gap-2 rounded-md border px-3 py-2 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)", background: "rgba(201,138,0,.07)" } },
    h("div", { className: "cockpit-head", style: { color: "var(--ui-warning, #c98a00)" } }, `${c.assignee || "the lane"} asks: ${ask.name}`),
    h("input", { value: reason, onChange: (e) => setReason(e.target.value), placeholder: "reason for a denial (optional)", className: "w-full rounded border bg-transparent px-2 py-1 text-xs", style: { borderColor: stroke } }),
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("button", { type: "button", disabled: busy, onClick: () => act(() => post("/ask-approve", { id: c.id }), "approved"), className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-warning, #c98a00)", color: "#fff" } }, busy ? "working" : ask.label),
      btn("Deny", () => act(() => post("/answer", { id: c.id, text: ask.deny + (reason.trim() ? " \u2014 " + reason.trim() : "") }), "denied"), { disabled: busy })
    )
  );
}
var notReady = (c) => (c.not_ready || []).length > 0;
var onlyShots = (c) => notReady(c) && c.not_ready.every((r) => String(r).endsWith("\xB7screenshot"));
var rowsOf = (c) => c.not_ready.map((r) => String(r).replace(/·.*$/, ""));
var SEND_BACK_GRACE_S = 120;
var ROW_TONE = { info: "var(--ui-accent)", ok: "var(--ui-success, #2a9d5c)", warn: "var(--ui-warning, #c98a00)", danger: "var(--ui-danger, #d33)" };
function BlockedCard({ c, refresh }) {
  const [text, setText] = useState13("");
  const [busy, setBusy] = useState13(false);
  const cq = useQuery({ queryKey: ["cockpit", "card-detail", c.id], queryFn: () => CTX.rest("/card-detail?id=" + c.id), retry: 0 });
  const send = async (t) => {
    const msg = (t || text).trim();
    if (!msg || busy) return;
    setBusy(true);
    try {
      const r = await post("/answer", { id: c.id, text: msg });
      host.notify({ kind: "success", title: `${c.ticket || c.id} answered`, message: r.out });
      setText("");
      refresh();
    } catch (e) {
      host.notifyError(e, "answer failed");
    } finally {
      setBusy(false);
    }
  };
  const primary = (label, onClick, extra = {}) => h("button", { type: "button", disabled: busy || extra.disabled, onClick, title: extra.title || "", className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: extra.bg || "var(--ui-accent)", color: "#fff" } }, label);
  return h(
    "div",
    { className: "flex h-full min-h-0 flex-col" },
    // scrolling part: the question, then the card
    h(
      "div",
      { className: "min-h-0 flex-1 overflow-auto flex flex-col gap-3 pr-1" },
      c.question ? h(
        "div",
        { className: "rounded-md border px-3 py-2 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)", background: "rgba(201,138,0,.07)" } },
        h("div", { className: "cockpit-head mb-1", style: { color: "var(--ui-warning, #c98a00)" } }, `${c.assignee} asks`),
        // the short question when the backend found one; a backend without it sends the block reason as before
        c.ask_html ? h(RichMd, { html: c.ask_html, className: "leading-relaxed" }) : c.question_html ? h(RichMd, { html: c.question_html, className: "leading-relaxed" }) : h("div", { className: "whitespace-pre-wrap leading-relaxed" }, c.question)
      ) : null,
      // What the answer decides: the lane's report, open and rendered, right under its question — not folded into
      // the card's comments, where the reader had to go and find the plan they were approving.
      // the platform's card: a Section, open, the way the card view's Brief and Plan read
      c.report_html ? h(
        "div",
        { "data-report": "1", className: "text-xs" },
        h(Section, { title: `${c.assignee} reports`, open: true, color: "var(--ui-accent)" }, h(RichMd, { html: c.report_html, className: "leading-relaxed" }))
      ) : null,
      notReady(c) ? h(
        "div",
        { className: "rounded-md border px-3 py-2 text-xs", style: { borderColor: "var(--ui-danger, #d33)" } },
        h("div", { className: "cockpit-head mb-1", style: { color: "var(--ui-danger, #d33)" } }, "not ready for your review"),
        h("div", { className: "mb-2" }, c.not_ready.includes("(no results table)") ? "No results table was found for this run (a table with a Result column)." : onlyShots(c) ? `Rows ${rowsOf(c).join(", ")} passed but link no screenshot of the verified state (text evidence only).` : `Rows ${rowsOf(c).join(", ")} are still blocked, not run or waiting for your result, so the run is not finished.`),
        h(
          "div",
          { className: "flex flex-wrap items-center gap-2" },
          primary(onlyShots(c) ? "Send back: take the screenshots" : "Send back: finish those rows", () => send(onlyShots(c) ? `take the screenshots of rows ${rowsOf(c).join(", ")} first (a screenshot from your browser_exec session, copied to evidences/), then ask for the review again` : `finish rows ${rowsOf(c).join(", ")} first: a run with blocked or not-run rows is not finished, so it is not ready for review`), { bg: "var(--ui-danger, #d33)" }),
          onlyShots(c) ? primary("go without screenshots", () => send("go without screenshots: the text evidence is accepted for this run"), { title: "accept this run as it is: the text evidence stands for these rows, the results post may follow", bg: "var(--ui-success, #2a9d5c)" }) : null
        )
      ) : null,
      h("div", { className: "rounded-md border px-3 py-2", style: { borderColor: stroke } }, h("div", { className: "cockpit-head mb-1" }, "the card"), cq.data ? h(CardView, { c: cq.data }) : h("div", { className: "text-xs", style: sub }, "loading the card"))
    ),
    // answer bar: pinned to the bottom of the pane (a staging login request gets the masked form instead)
    credentialAsk(c.question) ? h(CredentialsForm, { c, ask: credentialAsk(c.question), refresh }) : c.pack_ask && c.pack_ask.name ? h(PackAskForm, { c, refresh }) : h(
      "div",
      { className: "mt-2 flex flex-col gap-2 rounded-md border px-3 py-2", style: { borderColor: "var(--ui-accent)", background: "rgba(56,139,253,.06)" } },
      h("div", { className: "cockpit-head" }, "your answer"),
      h(ClearableTextarea, { value: text, onChange: (e) => setText(e.target.value), rows: 3, placeholder: "go \xB7 go with changes: <what to change> \xB7 the information the lane asked for \xB7 stop (closes the card)", className: "w-full rounded border bg-transparent px-2 py-1.5 text-xs", style: { borderColor: stroke, resize: "vertical" }, onKeyDown: (e) => {
        if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) send();
      } }),
      h(
        "div",
        { className: "flex items-center gap-2" },
        notReady(c) ? null : primary("go", () => send("go"), { title: "the plan is approved: start", bg: "var(--ui-success, #2a9d5c)" }),
        // an unfinished run cannot be accepted
        primary("stop", () => send("stop: do not continue; I will take it from here."), { title: "closes the card; nothing re-runs", bg: "var(--ui-danger, #d33)" }),
        btn("Archive card", async () => {
          try {
            await post("/card-archive", { id: c.id });
            host.notify({ kind: "info", message: `${c.id} archived` });
            refresh();
          } catch (e) {
            host.notifyError(e, "archive failed");
          }
        }, { title: "nothing left to do here: drop it from the board" }),
        h("span", { className: "ml-auto text-[0.6875rem]", style: sub }, "\u2318\u21B5"),
        primary(busy ? "working" : "Answer & resume", () => send(), { disabled: !text.trim() })
      )
    )
  );
}
function PrDiffPanel({ ticket, pr }) {
  const [mode, setMode] = useState13("since");
  const qs = `ticket=${encodeURIComponent(ticket)}&repo=${encodeURIComponent(pr.repo)}&number=${pr.number}&mode=${mode}`;
  const q2 = useQuery({ queryKey: ["cockpit", "pr-diff", qs], queryFn: () => CTX.rest("/pr-diff?" + qs), staleTime: 6e4, retry: 0 });
  const sr = pr.since_review || {};
  const toggle = h(
    "div",
    { className: "flex items-center gap-1 self-start rounded border p-0.5", style: { borderColor: stroke } },
    seg(mode, "since", `since your review (what the author pushed${sr.commits ? `, ${sr.commits} commit(s)` : ""})`, setMode),
    seg(mode, "full", `vs ${pr.base || "the base branch"} (what the whole PR changes)`, setMode)
  );
  if (q2.isLoading) return h("div", { className: "flex flex-col gap-2" }, toggle, h("div", { className: "text-xs", style: sub }, "reading the diff from the forge\u2026"));
  if (q2.error) return h("div", { className: "flex flex-col gap-2" }, toggle, h("div", { className: "text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error)));
  return h(
    "div",
    { className: "flex flex-col gap-2" },
    toggle,
    q2.data && q2.data.note ? h("div", { className: "rounded border px-2 py-1 text-xs", style: { borderColor: "var(--ui-warning, #c98a00)" } }, q2.data.note) : null,
    q2.data && mode === "since" && !(q2.data.commits || []).length && !(q2.data.diff || "").trim() ? h("div", { className: "text-xs", style: sub }, "Nothing pushed since your review: the head is still what you reviewed.") : null,
    q2.data ? h(DiffView, { data: q2.data }) : null
  );
}
var useHints = () => hintsOf((useQuery({ queryKey: ["cockpit", "repos"], queryFn: () => CTX.rest("/repos"), refetchInterval: POLL_MS * 6, retry: 0 }).data || {}).hints);
function ReReviewPanel({ ticket, pr, onDone }) {
  const hints = useHints();
  const [note, setNote] = useState13("");
  const [busy, setBusy] = useState13(false);
  const [tab, setTab] = useState13("review");
  useEffect8(() => {
    setTab("review");
  }, [ticket, pr.repo, pr.number]);
  const mt = pr.my_threads || {};
  const sr = pr.since_review || {};
  const go = async () => {
    setBusy(true);
    try {
      const r = await post("/pr-rereview", { ticket, repo: pr.repo, number: pr.number, note });
      host.notify({ kind: "success", title: `${ticket} re-review started`, message: r.out });
      onDone();
    } catch (e) {
      host.notifyError(e, "re-review failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex flex-col gap-3 p-3 text-xs" },
    detailHead(`${ticket} \xB7 ${pr.repo} #${pr.number}`, { text: "you review \xB7 still open", color: "var(--ui-accent)" }, pr.my_review_state && pr.my_review_state !== "none" ? "your last review: " + pr.my_review_state.toLowerCase().replace("_", " ") : "no review submitted yet"),
    h("div", { className: "flex items-center gap-2" }, prButtons([pr])),
    h("div", { className: "flex items-center gap-1 self-start rounded border p-0.5", style: { borderColor: stroke } }, seg(tab, "review", "Review", setTab), seg(tab, "diff", "Diff (the PR since your review / vs the base branch)", setTab)),
    tab === "diff" ? h(PrDiffPanel, { ticket, pr }) : h(
      "div",
      { className: "flex flex-col gap-3" },
      h(TicketTools, { ticket, part: "chat" }),
      (() => {
        const quiet = pr.last_activity ? (Date.now() - toMs(pr.last_activity)) / 6e4 : null;
        const verdict = pr.re_requested ? ["The author re-requested your review: good time.", "var(--ui-success, #2a9d5c)"] : mt.total && mt.resolved === mt.total ? ["All your threads are resolved: good time.", "var(--ui-success, #2a9d5c)"] : quiet != null && quiet < 60 && (mt.replied || sr.commits) ? ["The author moved in the last hour: probably still patching.", "var(--ui-warning, #c98a00)"] : ["No signal that the author is done; re-review when you want a look anyway.", "var(--ui-text-tertiary)"];
        return h(Section, { title: "Brief", open: true, color: "var(--ui-accent)" }, h(BriefGrid, { fields: [
          { label: "Timing", text: verdict[0], color: verdict[1] },
          { label: "Your threads", text: `${mt.total || 0} opened \xB7 ${mt.resolved || 0} resolved \xB7 ${mt.replied || 0} replied by the author` },
          { label: "Since review", text: sr.commits ? `${sr.commits} commit(s), ${sr.files != null ? sr.files : "?"} file(s) changed${sr.last_push ? ", last push " + ago(sr.last_push) + " ago" : ""}` : "nothing pushed" },
          { label: "Last activity", text: pr.last_activity ? ago(pr.last_activity) + " ago" : "\u2013" },
          { label: "Re-review does", text: hints.rereview }
        ] }));
      })(),
      h(TicketTools, { ticket, part: "demo" }),
      (pr.replies || []).length ? h(Section, { title: `The author's replies in your threads (${pr.replies.length})` }, ...pr.replies.map((c, i) => h("div", { key: i, className: "rounded border px-2 py-1", style: { borderColor: stroke } }, h("div", { style: sub }, `${c.author || ""} \xB7 ${c.at ? ago(c.at) + " ago" : ""}`), c.html ? h(RichMd, { html: c.html }) : h("div", { className: "whitespace-pre-wrap" }, (c.body || c.text || "").slice(0, 1200))))) : null,
      h(ClearableTextarea, { value: note, onChange: (e) => setNote(e.target.value), rows: 3, placeholder: "optional note for the reviewer, e.g. the author says everything is addressed; focus on thread 2 and the new migration", className: "rounded border bg-transparent px-2 py-1", style: { borderColor: stroke } }),
      h("div", { className: "flex gap-1.5" }, h("button", { type: "button", disabled: busy, onClick: go, className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "working" : "Re-review what changed"), btn("Open PR", () => openWeb(pr.url)))
    )
  );
}
var GOOD = "var(--ui-success, #2a9d5c)";
var prKey = (r) => {
  const p = r && r.payload || {};
  const n = p.number || r && r.pr && r.pr.number;
  return p.repo && n ? `${p.repo}#${n}` : "";
};
function afterShort(after) {
  const parts = String(after || "").split("/");
  const tail = parts.length > 1 ? parts[1] : parts[0];
  return String(tail || "").slice(0, 3);
}
function groupByPr(items) {
  const groups = /* @__PURE__ */ new Map();
  const out = [];
  for (const it of items) {
    const k = it.row ? prKey(it.row) : "";
    if (!k) {
      out.push(it);
      continue;
    }
    if (!groups.has(k)) {
      const g = { pr: k, ticket: it.ticket, members: [] };
      groups.set(k, g);
      out.push(g);
    }
    groups.get(k).members.push(it);
  }
  return out.map((g) => {
    if (!g.members) return g;
    if (g.members.length === 1) return g.members[0];
    const m = g.members;
    const lead = m.find((x) => x.color !== GOOD) || m[0];
    const counts = m.reduce((a, x) => ({ ...a, [x.row.type]: (a[x.row.type] || 0) + 1 }), {});
    const types = Object.entries(counts).map(([t, n]) => n > 1 ? `${n} ${t}` : t).join(", ");
    return {
      key: "g" + g.ticket + g.pr,
      icon: lead.icon,
      ticket: g.ticket,
      what: `${g.pr} \u2014 ${m.length} items (${types}) \u2014 ${lead.what.split(" \u2014 ").slice(1).join(" \u2014 ")}`,
      action: [...new Set(m.flatMap((x) => x.action.split(" / ")))].join(" / "),
      ts: m.map((x) => x.ts || "").sort().pop(),
      color: lead.color,
      group: { pr: g.pr, members: m }
    };
  });
}
function PrGroupPanel({ g, ticket, goOutbox, onDone }) {
  const [busy, setBusy] = useState13(false);
  const [ask, setAsk] = useState13(false);
  const [rework, setRework] = useState13(false);
  const members = [...g.members].sort((a, b) => (a.row.order ?? 99) - (b.row.order ?? 99));
  const ready = members.filter((x) => x.action === "publish" && x.row.status === "endorsed" && !x.row.stale_head);
  const publishAll = async () => {
    setBusy(true);
    let done = 0;
    try {
      for (const x of ready) {
        const r = await post("/publish", { id: x.row.id, confirm: x.row.id });
        if (r && r.receipt && r.receipt.ok === false) throw new Error(r.receipt.error || "refused");
        done += 1;
        host.notify({ kind: "success", title: `Published ${x.row.id}`, message: r.out });
      }
      onDone();
    } catch (e) {
      host.notifyError(e, `publishing stopped after ${done} of ${ready.length}`);
    } finally {
      setBusy(false);
      setAsk(false);
    }
  };
  return h(
    "div",
    { className: "cockpit-prgroup flex h-full min-h-0 flex-col gap-2 overflow-auto p-3" },
    detailHead(`${ticket} \xB7 ${g.pr}`, { text: `${members.length} items on this PR`, color: "var(--ui-accent)" }, ""),
    h(TicketTools, { ticket, part: "chat" }),
    h("div", { className: "flex items-center gap-2" }, btn(rework ? "Close" : "Rework", () => setRework(!rework), { title: "something is missing on this PR: tell the worker; tester and reviewer follow, the push updates the PR" })),
    rework ? h(ReworkForm, { ticket, repos: [String(g.pr).split("#")[0]], onDone: () => setRework(false) }) : null,
    ...members.map((x) => h(
      "div",
      { key: x.key, className: "rounded border px-2.5 py-1.5 text-xs flex flex-col gap-1", style: { borderColor: stroke } },
      h(
        "div",
        { className: "flex items-center gap-2" },
        h("span", { className: "font-medium", style: { color: x.color } }, x.action),
        h("span", { style: mono }, x.row.id),
        h(
          "span",
          { className: "ml-auto flex items-center gap-1.5" },
          memberStep(x) ? h("button", { type: "button", "data-step": memberStep(x).step, onClick: () => goOutbox(x.row.id), className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: memberStep(x).color, color: "#fff" }, title: memberStep(x).title }, memberStep(x).label) : null,
          btn("Open the intent", () => goOutbox(x.row.id), { title: "the intent with its Brief, what leaves, the gatekeeper check and the diffs" })
        )
      ),
      h("div", { style: sub }, x.what.split(" \u2014 ").slice(1).join(" \u2014 "))
    )),
    ready.length ? ask ? h(
      "div",
      { className: "flex flex-col gap-2 rounded border p-2 text-xs", style: { borderColor: GOOD } },
      h("div", { className: "font-medium" }, `Publish ${ready.length} item(s) in this order: ${ready.map((x) => x.row.id).join(" \u2192 ")}?`),
      h("div", { style: sub }, "Each runs cockpit publish as you, one after the other; it stops at the first refusal. The sha is re-checked before anything leaves."),
      h("div", { className: "flex items-center gap-1.5" }, h("button", { type: "button", disabled: busy, onClick: publishAll, className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: GOOD, color: "#fff" } }, busy ? "working" : "Publish now"), btn("Cancel", () => setAsk(false)))
    ) : h("div", null, h("button", { type: "button", onClick: () => setAsk(true), className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: GOOD, color: "#fff" } }, `\u2713 Publish ${ready.length} in order (${ready.map((x) => x.row.type).join(" \u2192 ")})`)) : h("div", { style: sub }, "Nothing on this PR is ready to publish yet: open an item for its own action."),
    h(TicketTools, { ticket, part: "demo" })
  );
}
function memberStep(x) {
  const r = x.row || {};
  if (r.type === "pr-review-submit" && r.status === "posted") return { step: "publish-review", label: "\u2713 Publish review\u2026", color: GOOD, title: "stage 2: submit the pending review with the verdict and a summary you confirm (or discard it) on its own pane" };
  if (r.status === "held") return { step: "decide", label: "Decide\u2026", color: "var(--ui-warning, #c98a00)", title: "the gatekeeper holds it with one question for you: answer it on its own pane" };
  return null;
}
var stillOpen = (r) => OPEN.has(r.status) || r.status === "published" && (r.type === "push-branch" || r.type === "pr-patch-apply") && r.ci && (r.ci.state === "running" || r.ci.state === "failed" && !r.ci.handled);
var DAY = 864e5;
var GROUPS = [["flight", "In flight", "at the gate or in the pipeline: the gatekeeper's, a lane's, or publishing with the row it follows \u2014 not yours yet"], ["advisories", "Advisories", "every advisory the stack watch knows, the backlog included \u2014 the alerts are your rows above; a \u{1F916} pill means a bump PR already covers it"], ["published", "Published today", "what left the machine in the last 24 h; search for older ones"], ["dropped", "Dropped", ""]];
function itemRow(it, selected, onClick, compact) {
  const r = it.row || it.group && it.group.members[0].row || null;
  const kind = it.group ? it.group.members.map((x) => x.row.type).filter((v, k, a) => a.indexOf(v) === k).join(" + ") : it.card ? `card \xB7 ${it.card.assignee}` : it.rereview ? "pr-review" : it.watcher ? "watcher" : it.bumps ? "dependency" : r ? r.type : "";
  return trow(compact ? COMPACT_COLS : OUTBOX_COLS, { key: it.key, onClick, selected, children: pickCells([
    h("div", { key: "t", className: "truncate font-medium" }, it.ticket),
    r && !it.group ? typeCell(r) : h("div", { key: "ty", className: "whitespace-nowrap overflow-hidden font-medium", style: { color: r ? typeColor(r.type) : it.color } }, kind),
    h("div", { key: "tg", className: "truncate", title: it.what }, it.what),
    h("div", { key: "r", style: { color: riskColor(r && r.risk) } }, r && r.risk ? r.risk : "\u2013"),
    h("div", { key: "s", className: "truncate font-medium", style: { color: it.color }, title: it.icon + " " + it.action }, `${it.icon} ${it.action}`),
    prCell(r),
    ciCell(r),
    h("div", { key: "a", className: "truncate text-right", style: sub }, it.ts ? ago(it.ts) : "")
  ], compact) });
}
function BumpsPanel({ repo, prs, onDone, release }) {
  const hints = useHints();
  const [chosen, setChosen] = useState13(prs.map((p) => p.number));
  const [note, setNote] = useState13("");
  const [busy, setBusy] = useState13(false);
  const act = async (path, body, msg) => {
    setBusy(true);
    try {
      const r = await post(path, body);
      host.notify({ kind: "success", title: msg, message: r.out });
      onDone();
    } catch (e) {
      host.notifyError(e, "failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex flex-col gap-3 p-3 text-xs" },
    detailHead(`${repo} \xB7 dependency bumps`, { text: `${prs.length} open bump PR(s)`, color: "var(--ui-accent)" }, "found by cockpit bumps, read-only"),
    h("div", { className: "flex flex-wrap items-center gap-1" }, ...prs.map((p) => h("button", { key: p.number, type: "button", onClick: () => openWeb(p.url), title: `${p.title}
${p.url}`, className: "rounded border px-2 py-0.5 text-xs whitespace-nowrap", style: { borderColor: stroke } }, `#${p.number} \u2197 `, h("span", { style: sub }, p.title.length > 48 ? p.title.slice(0, 47) + "\u2026" : p.title)))),
    h("div", { style: sub }, hints.bumps_start),
    h("div", { className: "flex flex-col gap-1" }, ...prs.map((p) => h(
      "label",
      { key: p.number, className: "flex items-center gap-2" },
      h("input", { type: "checkbox", checked: chosen.includes(p.number), onChange: (e) => setChosen(e.target.checked ? [...chosen, p.number] : chosen.filter((n) => n !== p.number)) }),
      h("a", { href: p.url, onClick: (e) => {
        e.preventDefault();
        openWeb(p.url);
      }, style: mono }, `#${p.number}`),
      h("span", null, p.title),
      h("span", { style: sub }, p.head)
    ))),
    h(ClearableTextarea, { value: note, onChange: (e) => setNote(e.target.value), rows: 2, placeholder: "optional: a note for the lane (skip the major bump, \u2026)", className: "rounded border bg-transparent px-1.5 py-1", style: { borderColor: stroke } }),
    h(
      "div",
      { className: "flex gap-1.5" },
      release ? btn("Release selected", () => act("/bumps-release", { repo, numbers: chosen }, `${repo}: released`), { title: "return the selected pull requests to the candidates", disabled: busy || !chosen.length }) : h("button", { type: "button", disabled: busy || !chosen.length, onClick: () => act("/kickoff", { mode: "bumps", repo, prs: chosen, prompt: note }, `${repo}: bumps started`), className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "working" : `Start ${chosen.length} PR(s)`),
      release ? null : btn("Dismiss selected", () => act("/bumps-dismiss", { repo, numbers: chosen }, `${repo}: dismissed`), { title: "hidden until the PR's head moves (a new bump)", disabled: busy || !chosen.length })
    )
  );
}
function StandupPanel({ d, onDone }) {
  const [text, setText] = useState13(d.note || d.draft || "");
  const [busy, setBusy] = useState13(false);
  useEffect8(() => {
    setText(d.note || d.draft || "");
  }, [d.day, d.drafted_at, d.note, d.draft]);
  const act = async (path, body, msg) => {
    setBusy(true);
    try {
      const r = await post(path, body);
      host.notify({ kind: "success", title: msg, message: r.out });
      onDone();
    } catch (e) {
      host.notifyError(e, "standup failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex h-full min-h-0 flex-col gap-2 p-3 text-xs" },
    detailHead(`standup \xB7 ${d.day}`, { text: `${d.items} item(s) \xB7 draft`, color: "var(--ui-accent)" }, `since ${(d.since || "").replace("T", " ").slice(0, 16)} \xB7 drafted ${d.drafted_at ? ago(d.drafted_at) + " ago" : ""}`),
    h("div", { style: sub }, `What left the machine since ${(d.since || "").replace("T", " ").slice(0, 16) || "the window start"}, from the outbox receipts, the PR watch and the test runs. Edit freely; Update rebuilds it from the records (your edits go); Confirm sends exactly this text.`),
    h(Section, { title: "Preview", open: true }, h(RichMd, { html: d.markdown_html || "" })),
    h(ClearableTextarea, { value: text, onChange: (e) => setText(e.target.value), rows: 12, className: "w-full rounded border bg-transparent px-2 py-1.5 text-xs", style: { borderColor: stroke, resize: "vertical", fontFamily: "var(--ui-font-mono, ui-monospace, Menlo, monospace)" } }),
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("button", { type: "button", disabled: busy || !text.trim(), onClick: () => act("/standup-confirm", { day: d.day, text }, "standup sent"), className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" }, title: "sends this text through the pack notify command and closes the row" }, busy ? "working" : "Confirm & send"),
      btn("Update", () => act("/standup-update", {}, "standup drafted again"), { title: "draft again from the records, up to this minute (edits are lost)", disabled: busy })
    )
  );
}
function RefusalPanel({ r, onDone }) {
  const [note, setNote] = useState13("");
  const [busy, setBusy] = useState13(false);
  const act = async (path, msg) => {
    setBusy(true);
    try {
      const x = await post(path, { key: r.key, note });
      host.notify({ kind: "success", title: msg, message: x.out });
      onDone();
    } catch (e) {
      host.notifyError(e, msg + " failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex flex-col gap-2 p-3 text-xs" },
    detailHead(`${r.ticket} \xB7 ${r.type} refused`, { text: "refused \xB7 nothing went out", color: "var(--ui-danger, #d33)" }, r.time),
    r.reason_html ? h(RichMd, { className: "rounded border px-2 py-1.5", style: { borderColor: "var(--ui-danger, #d33)" }, html: r.reason_html }) : h("div", { className: "rounded border px-2 py-1.5 whitespace-pre-wrap", style: { borderColor: "var(--ui-danger, #d33)" } }, r.reason),
    h("div", { style: sub }, `${r.card_lane || r.lane} tried it on card ${r.card || "?"} (${r.card_title || "?"}), which ended ${r.card_status || ""} without fixing it${r.intent ? `; intent ${r.intent}` : ""}. Nothing reached the forge or tracker.`),
    h(ClearableTextarea, { value: note, onChange: (e) => setNote(e.target.value), rows: 3, placeholder: "optional: your decision or a hint for the lane", className: "w-full rounded border bg-transparent px-2 py-1 text-xs", style: { borderColor: stroke } }),
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("button", { type: "button", disabled: busy, onClick: () => act("/refusal-send-back", `${r.ticket}: sent back`), className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" }, title: "a card to the same kind of lane with the refusal and your note: it fixes the cause and makes the act again, or asks you one question" }, "Send back to the lane"),
      btn("Dismiss", () => act("/refusal-dismiss", `${r.ticket}: dismissed`), { disabled: busy, title: "it is fine as it is: the row leaves (a new refusal brings it back)" })
    )
  );
}
function PrivilegedPanel({ row, onDone, card = null, openCard = null }) {
  const [busy, setBusy] = useState13(false);
  const act = async (path) => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await post(path, { card: row.card || "", lane: row.lane || "" });
      host.notify({ kind: "success", title: row.card || "privileged login", message: r.out });
      onDone();
    } catch (e) {
      host.notifyError(e, "privileged login");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex flex-col gap-2 p-3 text-xs" },
    detailHead(card ? `${card.ticket || row.card} \xB7 ${card.assignee}` : row.card || "privileged login", { text: "needs a decision", color: "var(--ui-warning, #c98a00)" }, row.summary || ""),
    h("div", { className: "whitespace-pre-wrap" }, row.reason || ""),
    card ? h("div", { style: sub }, `The card ${card.id} is blocked on this request. Approve lends the login for the step named and resumes the card; Deny leaves the card blocked with your refusal.`) : null,
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2" },
      h("button", { type: "button", disabled: busy, onClick: () => act("/privileged-approve"), className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-success, #2a9d5c)", color: "#fff" } }, "Approve this step"),
      h("button", { type: "button", disabled: busy, onClick: () => act("/privileged-deny"), className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-danger, #d33)", color: "#fff" } }, "Deny"),
      openCard ? btn("Answer the card instead", openCard, { title: "the card's own pane: a free answer, stop, or archive" }) : null
    )
  );
}
var TICKET_KEY = /^[A-Z][A-Z0-9]*(-[A-Z0-9]+)+$/;
function TrackerNotePanel({ n, onDone }) {
  const [busy, setBusy] = useState13(false);
  const dismiss = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await post("/tracker-note-dismiss", { id: n.id });
      host.notify({ kind: "info", title: `${n.ticket}: note dismissed`, message: r.out || "" });
      onDone();
    } catch (e) {
      host.notifyError(e, "dismiss failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex h-full min-h-0 flex-col gap-2 overflow-auto p-3 text-xs", "data-tracker-note": n.id },
    detailHead(`${n.ticket} \xB7 Jira comment ${n.kind === "edited" ? "edited" : "added"}`, { text: "for your information", color: "var(--ui-accent)" }, `${n.author || "someone"}${n.at ? " \xB7 " + ago(n.at) + " ago" : ""}`),
    h("div", { style: sub }, `${n.kind === "edited" ? "An existing comment was edited" : "A comment was added"} while the ticket's done row waited for you. Nothing runs on it; read it, then dismiss.`),
    h(
      "div",
      { className: "rounded-md border px-3 py-2", style: { borderColor: "var(--ui-accent)", background: "rgba(56,139,253,.06)" } },
      n.text_html ? h(RichMd, { html: n.text_html, className: "leading-relaxed" }) : h("div", { className: "whitespace-pre-wrap" }, n.text || "")
    ),
    h(
      "div",
      { className: "flex items-center gap-2" },
      n.url ? btn("Open in Jira", () => openWeb(n.url), { accent: true, title: n.url }) : null,
      n.url ? copyBtn(n.url, "Jira link") : null,
      h("button", { type: "button", disabled: busy, onClick: dismiss, className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "working" : "Dismiss")
    )
  );
}
function AnswerPanel({ a, onDone }) {
  const [busy, setBusy] = useState13(false);
  const [ask, setAsk] = useState13(a.followup_text || "");
  const [edit, setEdit] = useState13(false);
  const [kickTicket, setKickTicket] = useState13(a.ticket || "");
  const qc = useQueryClient();
  const refs = a.references || [];
  const paths = refs.map((f) => f.rel || f.path);
  const prompt = a.reopen_prompt || a.summary || "";
  const act = async (fn, done) => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await fn();
      host.notify({ kind: "success", title: `${a.ticket}: ${done}`, message: r && r.out || "" });
      qc.invalidateQueries({ queryKey: ["cockpit"] });
      onDone();
    } catch (e) {
      host.notifyError(e, `${done} failed`);
    } finally {
      setBusy(false);
    }
  };
  const primary = (label, onClick, extra = {}) => h("button", { type: "button", disabled: busy || extra.disabled, onClick, title: extra.title || "", className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: extra.bg || "var(--ui-accent)", color: "#fff" } }, label);
  const key = kickTicket.trim().toUpperCase();
  return h(
    "div",
    { className: "flex h-full min-h-0 flex-col gap-2 overflow-auto p-3 text-xs", "data-answer": a.card },
    detailHead(`${a.ticket} \xB7 ${a.lane || a.mode} answered`, { text: "answer \xB7 use it or dismiss", color: "var(--ui-accent)" }, a.card),
    a.follows ? h("div", { style: sub }, `follow-up to card ${a.follows}`) : null,
    h(
      "div",
      { className: "rounded-md border px-3 py-2", style: { borderColor: "var(--ui-accent)", background: "rgba(56,139,253,.06)" } },
      h("div", { className: "cockpit-head mb-1" }, "the answer"),
      a.summary_html ? h(RichMd, { html: a.summary_html, className: "leading-relaxed" }) : h("div", { style: sub }, "the card ended without a summary; the files below are the answer")
    ),
    refs.length ? h(
      "div",
      { className: "flex flex-col gap-1" },
      h("div", { className: "cockpit-head" }, `References (${refs.length})`),
      h("div", { className: "flex flex-wrap gap-1" }, ...refs.map((f) => h(
        "span",
        { key: f.path, className: "flex items-center gap-1 rounded border px-1", style: { borderColor: stroke, ...f.shared ? { borderStyle: "dashed" } : {} }, title: f.shared ? `${f.rel || f.path} \xB7 the ticket's file: a later card rewrote it, so it is listed here as shared` : f.rel || f.path, "data-shared": f.shared ? "1" : void 0 },
        h("button", { type: "button", onClick: () => openFile(f.path), style: { color: "var(--ui-accent)" } }, f.name),
        f.shared ? h("span", { style: sub }, "shared") : null,
        copyBtn(f.rel || f.path, "path")
      )))
    ) : h("div", { style: sub }, "no file under qa/ was written by this card"),
    a.report_html ? h(Section, { title: `Report \xB7 ${a.report_name || ""}` }, h(RichMd, { html: a.report_html, className: "leading-relaxed" })) : null,
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2" },
      primary("Reopen with this", () => act(() => post("/reopen-flow", { ticket: a.ticket, prompt, evidence: paths, from_answer: a.card }), "reopened"), { title: "intake reads the answer and its files, proposes, and waits for your go; the ticket-done row, if any, leaves" }),
      h("a", { href: "#", onClick: (e) => {
        e.preventDefault();
        setEdit(!edit);
      }, style: sub }, edit ? "close the form" : "edit first"),
      (a.rework_repos || []).length ? primary("Rework with this", () => act(() => post("/kickoff", { ticket: a.ticket, mode: "rework", prompt, repos: a.rework_repos, evidence: paths, from_answer: a.card }), "rework queued"), { bg: "var(--ui-warning, #c98a00)", title: `straight to the worker on ${a.rework_repos.join(", ")}, with a tester and a reviewer behind it` }) : null,
      btn("Dismiss", () => act(() => post("/answer-dismiss", { card: a.card }), "answer dismissed"), { disabled: busy, title: "read; the row leaves (the card stays on the Board)" })
    ),
    edit ? h(ReopenForm, { ticket: a.ticket, initial: { prompt, files: refs.map((f) => ({ name: f.name, path: f.rel || f.path })), from_answer: a.card }, onDone: () => {
      setEdit(false);
      onDone();
    } }) : null,
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("input", { value: kickTicket, onChange: (e) => setKickTicket(e.target.value), placeholder: "TASK-1", className: "w-32 rounded border bg-transparent px-1.5 py-0.5", style: { ...mono, borderColor: stroke } }),
      btn("Kick off with this", () => act(() => post("/kickoff", { ticket: key, mode: "intake", prompt, evidence: paths, from_answer: a.card }), `${key} \u2192 intake`), { disabled: busy || !TICKET_KEY.test(key), title: "intake on this ticket, or another one, with the answer and its files as the evidence" })
    ),
    h(
      "div",
      { className: "flex flex-col gap-1 rounded-md border px-3 py-2", style: { borderColor: stroke } },
      h("div", { className: "cockpit-head" }, "ask a follow-up (a patch plan is the preset)"),
      h(ClearableTextarea, { value: ask, onChange: (e) => setAsk(e.target.value), rows: 4, className: "w-full rounded border bg-transparent px-2 py-1 text-xs", style: { borderColor: stroke, resize: "vertical" } }),
      h("div", { className: "flex items-center gap-2" }, primary("Ask for a patch plan", () => act(() => post("/answer-followup", { card: a.card, prompt: ask }), "follow-up asked"), { disabled: !ask.trim(), title: "a new card of the same lane with the references; its answer comes back here as a row of its own" }))
    )
  );
}
function Inbox({ rows, refresh, openAll }) {
  const q2 = useQuery({ queryKey: ["cockpit", "needs-you"], queryFn: () => CTX.rest("/needs-you"), refetchInterval: POLL_MS, retry: 1 });
  const bq = useQuery({ queryKey: ["cockpit", "bumps"], queryFn: () => CTX.rest("/bumps"), refetchInterval: POLL_MS * 6, retry: 0 });
  const rfq = useQuery({ queryKey: ["cockpit", "refusals"], queryFn: () => CTX.rest("/refusals"), refetchInterval: POLL_MS * 2, retry: 0 });
  const aq = useQuery({ queryKey: ["cockpit", "advisories"], queryFn: () => CTX.rest("/advisories"), refetchInterval: POLL_MS * 6, retry: 0 });
  const stq = useQuery({ queryKey: ["cockpit", "standup"], queryFn: () => CTX.rest("/standup"), refetchInterval: POLL_MS * 6, retry: 0 });
  const sq = useQuery({ queryKey: ["cockpit", "sweep-state"], queryFn: () => CTX.rest("/sweep-state"), refetchInterval: POLL_MS, retry: 1 });
  const sweep = sq.data;
  const [sel, setSel] = useState13(null);
  const [open, setOpenRaw] = useState13(() => openAll ? { flight: true, advisories: true, published: true, dropped: true } : CTX.storage.get("groups1", {}));
  const setOpen = (g, v) => {
    const n = { ...open, [g]: v };
    setOpenRaw(n);
    CTX.storage.set("groups1", n);
  };
  const [search, setSearch] = useState13("");
  const [security, setSecurityRaw] = useState13(() => Boolean(CTX.storage.get("showSecurity", false)));
  const setSecurity = (v) => {
    setSecurityRaw(v);
    CTX.storage.set("showSecurity", v);
  };
  const alerts = (aq.data && aq.data.advisories || []).filter(alertable);
  const cards = q2.data && q2.data.cards || [];
  const items = [];
  const privileged = q2.data && q2.data.privileged || [];
  const lendAsked = new Set(privileged.map((p) => p.card).filter(Boolean));
  for (const c of cards.filter((x) => (x.status === "blocked" || x.status === "triage") && !x.waits_publish && !lendAsked.has(x.id) && !(notReady(x) && !x.parked && Date.now() / 1e3 - (x.blocked_at || 0) < SEND_BACK_GRACE_S))) items.push({ key: "b" + c.id, icon: "\u2753", ticket: c.ticket || "", what: `${c.assignee}${c.status === "triage" ? " (asked twice)" : ""} asks: ${(c.question || c.block_reason || c.title).replace(/\s+/g, " ").slice(0, 140)}`, action: notReady(c) ? "send back" : credentialAsk(c.question) ? "staging login" : "answer", ts: c.created_at ? new Date(c.created_at * 1e3).toISOString() : null, color: "var(--ui-warning, #c98a00)", card: c });
  for (const a of q2.data && q2.data.answers || []) items.push({ key: "ans" + a.card, icon: "\u{1F4A1}", ticket: a.ticket || "", what: `${a.lane || a.mode || "the analyst"} answered: ${(a.summary || (a.references || []).map((f) => f.name).join(", ") || a.title || "").replace(/\s+/g, " ").slice(0, 140)}`, action: "use answer", ts: a.completed || null, color: "var(--ui-accent)", answer: a });
  for (const n of q2.data && q2.data.tracker_notes || []) items.push({ key: "tn" + n.id, icon: "\u{1F4AC}", ticket: n.ticket || "", what: `Jira comment ${n.kind === "edited" ? "edited" : "added"} by ${n.author || "someone"} while the done row waits: ${(n.text || "").replace(/\s+/g, " ").slice(0, 140)}`, action: "read", ts: n.at || null, color: "var(--ui-accent)", note: n });
  const seenPr = /* @__PURE__ */ new Set();
  const seenCi = /* @__PURE__ */ new Set();
  for (const r of rows) {
    const stepOneNeedsYou = r.status === "held" && !(r.hold && r.hold.waits === "lane") || r.status === "posted";
    if (r.chain && r.chain.followed_by && !stepOneNeedsYou) continue;
    const second = r.chain && r.chain.pair ? rows.find((x) => x.id === r.chain.pair) : null;
    if (second && second.status === "endorsed" && !second.waits && !second.stale_head && !stepOneNeedsYou) continue;
    const stepReady = !(r.chain && r.chain.role === "content") || r.chain.step1_status === "endorsed" || String(r.chain.step1_status).startsWith("published");
    const reasons = [];
    if (r.type === "ticket-done" && r.status === "pending") reasons.push({ icon: "\u{1F3C1}", text: "PR merged, nothing open \u2014 confirm done or reopen", action: "confirm done", ts: r.created_at, color: "var(--ui-accent)" });
    if (r.stale_head) reasons.push({ icon: "\u21BB", text: `PR head moved after this review was written (${r.stale_head.reviewed} \u2192 ${r.stale_head.now}): publish would mis-anchor \u2014 re-review at the new head`, action: "re-review", ts: r.endorsed ? r.endorsed.time : r.created_at, color: "var(--ui-warning, #c98a00)" });
    else if (r.type === "infra-note") {
      if (OPEN.has(r.status) && r.payload && r.payload.repo && r.payload.branch && r.payload.patch_file) reasons.push({ icon: "\u{1FA79}", text: `${r.created_by || "a lane"} left a patch it may not write itself (${r.payload.patch_file.split("/").pop()}) \u2014 apply it as your commit`, action: "apply patch", ts: r.created_at, color: "var(--ui-accent)" });
    } else if (r.status === "endorsed" && r.type !== "ticket-done" && stepReady && !r.waits) reasons.push({ icon: "\u2713", text: `endorsed by ${endorserOf(r)}${r.endorsed && r.endorsed.notes ? ": " + r.endorsed.notes.slice(0, 90) : ""}`, action: "publish", ts: r.endorsed ? r.endorsed.time : r.created_at, color: "var(--ui-success, #2a9d5c)" });
    if (r.status === "posted") reasons.push({ icon: "\u25D4", text: `pending review on the forge (${r.review && r.review.proposed_event ? r.review.proposed_event : "verdict"}) \u2014 look at the PR page, then publish or discard`, action: "publish review", ts: r.review && r.review.posted_at, color: "var(--ui-warning, #c98a00)" });
    const heldInTurn = !(r.waits && !(r.hold && r.hold.ask));
    if (r.status === "held" && !(r.hold && r.hold.waits === "lane") && heldInTurn) reasons.push({ icon: "\u23F8", text: r.hold && r.hold.ask ? `the gatekeeper asks: ${r.hold.ask.slice(0, 160)}` : `held by the gatekeeper: ${(r.hold && r.hold.reason || "").slice(0, 120)}`, action: r.hold && r.hold.ask ? "decide" : "resolve hold", ts: r.hold && r.hold.time, color: "var(--ui-warning, #c98a00)" });
    if (r.ci && r.ci.state === "failed" && !r.ci.handled && !r.ci.analysing && !seenCi.has(r.ticket + r.ci.sha)) {
      seenCi.add(r.ticket + r.ci.sha);
      reasons.push({ icon: "\u2717", text: `CI failed on ${r.ci.branch} @ ${r.ci.sha}: ${r.ci.summary} \u2014 no analyst card could be created; dismiss or diagnose by hand`, action: "diagnose", ts: r.ci.last_check, color: "var(--ui-danger, #d33)" });
    }
    const reviewer = r.pr && r.pr.role === "reviewer";
    if (r.pr && !reviewer && !r.pr.merged && r.pr.approvals && r.pr.approvals.length && !seenPr.has("appr" + r.ticket + r.pr.number)) {
      seenPr.add("appr" + r.ticket + r.pr.number);
      reasons.push({ icon: "\u{1F44D}", text: `PR #${r.pr.number} approved by ${r.pr.approvals.map((a) => a.author).join(", ")} \u2014 merge when you are ready; the final ack follows the merge`, action: "merge", ts: r.pr.approvals[r.pr.approvals.length - 1].at, color: "var(--ui-success, #2a9d5c)" });
    }
    if (r.pr && r.pr.new_count && !seenPr.has(r.ticket + r.pr.number)) {
      seenPr.add(r.ticket + r.pr.number);
      if (reviewer) {
      } else reasons.push({ icon: "\u{1F4AC}", text: `${r.pr.new_count} new PR comment(s) on #${r.pr.number} since the pipeline's pass`, action: "treat comments", ts: r.pr.new[0] && r.pr.new[0].at, color: "var(--ui-warning, #c98a00)" });
    }
    if (!reasons.length) continue;
    const first = reasons[0];
    items.push({ key: "i" + r.id, icon: reasons.map((x) => x.icon).join(""), ticket: r.ticket, what: `${r.target}${r.payload && r.payload.rebase_only ? " \u27F3 REBASE ONLY" : r.payload && r.payload.after ? " \u2192 after " + afterShort(r.payload.after) : ""} \u2014 ` + reasons.map((x) => x.text).join(" \xB7 "), action: reasons.map((x) => x.action).join(" / "), ts: reasons.map((x) => x.ts || "").sort().pop(), color: first.color, intent: r.id, row: r, decide: reasons.some((x) => x.action === "decide") ? r : null });
  }
  const doneFirst = (it) => /confirm done/.test(it.action || "") ? 0 : 1;
  items.splice(0, items.length, ...groupByPr(items));
  items.sort((a, b) => doneFirst(a) - doneFirst(b) || (b.ts || "").localeCompare(a.ts || ""));
  const running = cards.filter((c) => ["in_progress", "running", "claimed", "review"].includes(c.status));
  const seenRr = /* @__PURE__ */ new Set();
  const openCards = new Set(cards.map((c) => c.id));
  for (const r of rows) for (const p of r.halted ? [] : r.prs || []) {
    if (p.role !== "reviewer" || p.merged || p.state !== "open" || p.my_review_state === "APPROVED" || seenRr.has(r.ticket + p.number)) continue;
    if (p.rereview && openCards.has(p.rereview.card)) {
      seenRr.add(r.ticket + p.number);
      continue;
    }
    if (rows.some((x) => x.ticket === r.ticket && x.type === "pr-review-submit" && OPEN.has(x.status) && x.payload && String(x.payload.number) === String(p.number))) {
      seenRr.add(r.ticket + p.number);
      continue;
    }
    seenRr.add(r.ticket + p.number);
    const mt = p.my_threads || {};
    const sr = p.since_review || {};
    const quiet = p.last_activity ? (Date.now() - toMs(p.last_activity)) / 6e4 : null;
    const ready = p.rereview_ready !== void 0 ? Boolean(p.rereview_ready) : p.re_requested || mt.total && mt.resolved === mt.total || quiet != null && quiet > 120 && (mt.replied || sr.commits);
    if (!ready && !(mt.replied || sr.commits || p.re_requested)) continue;
    items.push({ key: "rr" + r.ticket + p.number, icon: "\u{1F50E}", ticket: r.ticket, what: `review in progress: ${p.repo} #${p.number} by ${r.pr && r.pr.author || "the author"} \u2014 ${mt.resolved || 0}/${mt.total || 0} of your threads resolved, ${mt.replied || 0} replied${sr.commits ? `, ${sr.commits} commit(s) since your review` : ", nothing pushed since"}${p.last_activity ? ` \xB7 last activity ${ago(p.last_activity)} ago` : ""}${p.re_requested ? " \xB7 AUTHOR RE-REQUESTED YOUR REVIEW" : ""}${ready ? "" : " \xB7 the author is still on it: the re-review starts by itself after two quiet hours"}`, action: "re-review", ts: p.last_activity || null, color: ready ? "var(--ui-accent)" : "var(--ui-text-tertiary)", rereview: { ticket: r.ticket, pr: p } });
  }
  for (const r of rfq.data && rfq.data.refusals || []) items.push({ key: "rf" + r.key, icon: "\u26D4", ticket: r.ticket, what: `${r.type} refused for ${r.ticket} and nothing fixed it: ${r.reason}`, action: "refused", ts: r.time, color: "var(--ui-danger, #d33)", refusal: r });
  const su = stq.data || {};
  if (su.day && su.status === "draft") items.push({ key: "standup" + su.day, icon: "\u{1F4DD}", ticket: "standup", what: `standup note for ${su.day}: ${su.items} item(s) since ${(su.since || "").replace("T", " ").slice(5, 16)} \u2014 review, then Confirm sends it`, action: "confirm standup", ts: su.drafted_at, color: "var(--ui-accent)", standup: su });
  for (const [repo, prs] of Object.entries(bq.data && bq.data.repos || {})) {
    if (!prs || !prs.length) continue;
    items.push({ key: "bumps" + repo, icon: "\u{1F4E6}", ticket: "bumps", what: `${repo}: ${prs.length} open bump PR(s) \u2014 ${prs.map((p) => `#${p.number} ${p.title}`).join(" \xB7 ")}`, action: "start bumps", ts: bq.data.time, color: "var(--ui-accent)", bumps: { repo, prs } });
  }
  for (const [repo, prs] of Object.entries(bq.data && bq.data.started || {})) {
    if (!prs || !prs.length) continue;
    items.push({ key: "bumpheld" + repo, icon: "\u{1F4E6}", ticket: "bumps", what: `${repo}: ${prs.length} bump PR(s) in progress \u2014 release returns them to the candidates`, action: "release bumps", ts: bq.data.time, color: "var(--ui-accent)", bumps: { repo, prs, release: true } });
  }
  for (const a of security ? alerts : []) items.push({ key: "adv" + a.id, icon: "\u{1F6E1}", ticket: "platform", what: advisoryWhat(a), action: "advisory", ts: a.last_seen, color: severityColor(a), advisory: a });
  for (const m of q2.data && q2.data.merge_ready || []) items.push({
    key: `merge:${m.repo}#${m.number}`,
    icon: "\u{1F44D}",
    ticket: m.tickets[0] || "platform",
    what: `${m.repo.split(".")[0]} #${m.number} is ready to merge (${m.tickets.join(", ")}) \u2014 merge when you are ready; the final ack follows the merge`,
    action: "merge",
    ts: "",
    color: "var(--ui-success, #2a9d5c)",
    merge: m
  });
  for (const w of (q2.data && q2.data.watchers || []).filter((w2) => !w2.ok)) items.push(w.update ? { key: "w" + w.name, icon: "\u2B06", ticket: "platform", what: w.reason, action: "update", ts: "", color: "var(--ui-accent)", watcher: w } : w.restart ? { key: "w" + w.name, icon: "\u21BB", ticket: "platform", what: w.reason, action: "restart needed", ts: w.last_error || w.last_ok, color: "var(--ui-accent)", watcher: w } : { key: "w" + w.name, icon: "\u26A0", ticket: "platform", what: `watcher ${w.name}: ${w.reason || "is not running properly"} \u2014 ${w.fails} failure(s) in a row, last success ${w.last_ok ? ago(w.last_ok) + " ago" : "never"}`, action: "fix watcher", ts: w.last_error || w.last_ok, color: "var(--ui-danger, #d33)", watcher: w });
  const yours = new Set(items.flatMap((it) => it.group ? it.group.members.map((x) => x.row.id) : it.intent ? [it.intent] : []));
  const digestOrder = (a, b) => (a.type === "ticket-done" ? 0 : 1) - (b.type === "ticket-done" ? 0 : 1) || (a.digest_no || 999) - (b.digest_no || 999) || a.id.localeCompare(b.id);
  const leftAt = (r) => r.receipt && r.receipt.time || r.created_at || "";
  const flight = rows.filter((r) => !yours.has(r.id) && stillOpen(r)).sort(digestOrder);
  const published = rows.filter((r) => !yours.has(r.id) && !stillOpen(r) && r.status !== "dropped").sort((a, b) => leftAt(b).localeCompare(leftAt(a)));
  const needle = search.trim().toLowerCase();
  const shown = needle ? published.filter((r) => `${r.ticket} ${r.type} ${r.target} ${r.id}`.toLowerCase().includes(needle)) : published.filter((r) => Date.now() - new Date(leftAt(r)).getTime() < DAY);
  const dropped = rows.filter((r) => !yours.has(r.id) && r.status === "dropped").sort((a, b) => leftAt(b).localeCompare(leftAt(a)));
  const advs = aq.data && aq.data.advisories || [];
  const groupRows = { flight, advisories: advs, published: shown, dropped };
  const counts = { flight: flight.length, advisories: advs.length, published: needle ? `${shown.length} of ${published.length}` : `${shown.length} today \xB7 ${published.length} in all`, dropped: dropped.length };
  const openIntent = (id) => setSel(sel && sel.intent === id ? null : { key: "o" + id, intent: id });
  for (const p of q2.data && q2.data.plugins || []) items.push({ key: "pl" + p.plugin + p.id, icon: p.icon || "\u2022", ticket: p.plugin, what: p.what, action: p.action_label || (p.detail ? "read" : "open"), ts: p.at ? new Date(p.at * 1e3).toISOString() : null, color: ROW_TONE[p.tone] || ROW_TONE.info, href: p.href || "", detail: p.detail || null, plugin: p.plugin, id: p.id, pticket: p.ticket || "", orphan: Boolean(p.orphan) });
  for (const p of privileged) {
    const c = cards.find((x) => x.id === p.card) || null;
    items.push({
      key: "priv" + (p.card || p.reason),
      icon: "\u{1F511}",
      ticket: c && c.ticket || p.card || "login",
      what: `${c ? c.assignee + " asks: " : ""}${(p.reason || "privileged login").replace(/\s+/g, " ").slice(0, 140)}`,
      action: "approve or deny",
      ts: c && c.created_at ? new Date(c.created_at * 1e3).toISOString() : null,
      color: "var(--ui-warning, #c98a00)",
      privileged: p,
      lendCard: c
    });
  }
  useEffect8(() => {
    if (typeof window === "undefined" || !window.location) return void 0;
    const follow = () => {
      const asked = /(?:^|[#&])plugin=([^&]+)/.exec(window.location.hash || "");
      if (!asked) return;
      let want = "";
      try {
        want = decodeURIComponent(asked[1]);
      } catch {
        want = asked[1];
      }
      const [plugin, ...rest] = want.split("/");
      const id = rest.join("/");
      const found = items.find((it) => it.plugin === plugin && it.id === id);
      if (found) setSel(found);
    };
    follow();
    if (!window.addEventListener) return void 0;
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, [items.length]);
  const pick = (it) => {
    if (it.href !== void 0 && !it.card && !it.detail) {
      if (it.href) host.navigate(it.href);
      else if (it.plugin) setSel(sel && sel.key === it.key ? null : it);
      return;
    }
    if (it.card || it.detail || it.watcher || it.rereview || it.decide || it.group || it.bumps || it.standup || it.refusal || it.privileged || it.advisory || it.answer || it.note || it.merge) setSel(sel && sel.key === it.key ? null : it);
    else if (it.intent) openIntent(it.intent);
  };
  const header = (k, title, hint) => h(
    "div",
    { key: "h" + k, onClick: () => setOpen(k, !open[k]), className: "cockpit-group flex items-center gap-2 px-3 py-1 border-b text-xs cursor-pointer select-none", style: { borderColor: stroke, background: "rgba(127,127,127,.06)" } },
    h("span", { style: sub }, open[k] ? "\u25BE" : "\u25B8"),
    h("span", { className: "font-medium" }, `${title} \xB7 ${counts[k]}`),
    hint ? h("span", { className: "truncate", style: sub }, hint) : null,
    k === "published" && open[k] ? h("input", { value: search, onClick: (e) => e.stopPropagation(), onChange: (e) => setSearch(e.target.value), placeholder: "search all published: ticket, type, target", className: "ml-auto w-64 rounded border bg-transparent px-1.5 py-0.5", style: { borderColor: stroke } }) : null
  );
  const compact = Boolean(sel);
  const pickAdvisory = (a) => {
    const it = { key: "adv" + a.id, advisory: a };
    setSel(sel && sel.key === it.key ? null : it);
  };
  const gate = GROUPS.filter(([k]) => security || k !== "advisories").flatMap(([k, title, hint]) => [header(k, title, hint), ...open[k] ? k === "advisories" ? groupRows[k].map((a) => h(AdvisoryRow, { key: "adv" + a.id, a, selected: sel && sel.key === "adv" + a.id, onClick: () => pickAdvisory(a) })) : groupRows[k].map((r) => h(Row, { key: "o" + r.id, r, selected: sel && sel.intent === r.id, onSelect: openIntent, compact })) : []]);
  return h(
    "div",
    { className: "flex min-h-0 flex-1 flex-col" },
    // one line over your rows: how many and what they ask (the first action of each row), then the security box
    h(
      "div",
      { className: "flex items-center gap-3 px-3 py-1 text-xs border-b", "data-inbox-summary": items.length, style: { ...sub, borderColor: stroke } },
      h("span", null, items.length ? `${items.length} for you: ` + Object.entries(items.reduce((tally, it) => {
        const what = String(it.action || "look").split(" / ")[0];
        tally[what] = (tally[what] || 0) + 1;
        return tally;
      }, {})).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([what, n]) => `${n} ${what}`).join(" \xB7 ") : "nothing for you"),
      h(
        "label",
        { className: "ml-auto flex items-center gap-1.5 cursor-pointer select-none", "data-security-toggle": security ? "on" : "off" },
        h("input", { type: "checkbox", checked: security, onChange: (e) => setSecurity(e.target.checked) }),
        `Show security advisories${alerts.length ? ` (${alerts.length} alert${alerts.length === 1 ? "" : "s"})` : ""}`
      )
    ),
    running.length || sweep && (sweep.running || sweep.requested) ? h("div", { className: "px-3 py-1 text-xs border-b", style: { ...sub, borderColor: stroke } }, "working now: " + [...running.map((c) => `${c.ticket || ""} ${c.assignee} (${c.status.replace("_", " ")})`), ...sweep && sweep.running ? ["gatekeeper sweep (endorsing)"] : sweep && sweep.requested ? ["gatekeeper sweep queued"] : []].join(" \xB7 ")) : null,
    h(SplitList, {
      cols: compact ? COMPACT_COLS : OUTBOX_COLS,
      labels: compact ? LABELS.compact : LABELS.full,
      rows: items,
      selected: sel,
      onSelect: pick,
      onClose: () => setSel(null),
      empty: "Nothing for you. The lanes are either working or idle.",
      detailWidth: "46%",
      footer: gate,
      renderRow: (it) => itemRow(it, sel && sel.key === it.key, () => pick(it), compact),
      detail: sel && sel.group ? h(PrGroupPanel, { g: sel.group, ticket: sel.ticket, goOutbox: openIntent, onDone: () => {
        refresh();
        setSel(null);
      } }) : sel && sel.decide ? h(
        "div",
        { className: "flex h-full min-h-0 flex-col gap-2 overflow-auto p-3" },
        detailHead(`${sel.decide.ticket} \xB7 ${sel.decide.type}`, { text: "held \xB7 your decision", color: "var(--ui-warning, #c98a00)" }, sel.decide.id),
        h(DecidePanel, { r: sel.decide, onDone: () => {
          refresh();
          setSel(null);
        } }),
        h(TicketTools, { ticket: sel.decide.ticket, card: intentCard(sel.decide), part: "demo" }),
        h("div", null, btn("Open the intent", () => openIntent(sel.decide.id), { title: "the full intent: Brief, what leaves, the gatekeeper check, diffs" }))
      ) : sel && sel.bumps ? h(BumpsPanel, { repo: sel.bumps.repo, prs: sel.bumps.prs, release: sel.bumps.release, onDone: () => {
        refresh();
        setSel(null);
      } }) : sel && sel.refusal ? h(RefusalPanel, { r: sel.refusal, onDone: () => {
        rfq.refetch && rfq.refetch();
        refresh();
        setSel(null);
      } }) : sel && sel.standup ? h(StandupPanel, { d: sel.standup, onDone: () => {
        stq.refetch && stq.refetch();
        refresh();
        setSel(null);
      } }) : sel && sel.rereview ? h(ReReviewPanel, { ticket: sel.rereview.ticket, pr: sel.rereview.pr, onDone: () => {
        refresh();
        setSel(null);
      } }) : sel && sel.watcher ? sel.watcher.update ? h(UpdatePanel, { w: sel.watcher }) : h(WatcherPanel, { w: sel.watcher }) : sel && sel.merge ? h(MergePanel, { m: sel.merge }) : sel && sel.advisory ? h(AdvisoryPanel, { a: sel.advisory, onDone: () => {
        aq.refetch && aq.refetch();
        refresh();
        setSel(null);
      } }) : sel && sel.privileged ? h(PrivilegedPanel, { row: sel.privileged, card: sel.lendCard || null, openCard: sel.lendCard ? () => setSel({ key: "b" + sel.lendCard.id, card: sel.lendCard }) : null, onDone: () => {
        q2.refetch && q2.refetch();
        refresh();
        setSel(null);
      } }) : sel && sel.answer ? h(AnswerPanel, { a: sel.answer, onDone: () => {
        q2.refetch && q2.refetch();
        refresh();
        setSel(null);
      } }) : sel && sel.note ? h(TrackerNotePanel, { n: sel.note, onDone: () => {
        q2.refetch && q2.refetch();
        refresh();
        setSel(null);
      } }) : sel && sel.card ? h("div", { className: "flex h-full min-h-0 flex-col gap-2 p-3" }, detailHead(sel.card.title, { text: "blocked \xB7 needs your answer", color: "var(--ui-warning, #c98a00)" }, sel.card.id), h(BlockedCard, { c: sel.card, refresh: () => {
        refresh();
        setSel(null);
      } })) : sel && (sel.detail || sel.plugin) ? h(PluginPanel, { row: sel, onDone: () => {
        q2.refetch && q2.refetch();
        refresh();
        setSel(null);
      } }) : sel && sel.intent ? h(Detail, { id: sel.intent }) : null
    })
  );
}
function MergePanel({ m }) {
  return h(
    "div",
    { className: "flex flex-col gap-2 p-3 text-xs" },
    detailHead(`${m.repo} #${m.number}`, { text: "ready to merge", color: "var(--ui-success, #2a9d5c)" }, m.plugin ? `from ${m.plugin}` : ""),
    m.title ? h("div", { className: "font-medium" }, m.title) : null,
    h("div", null, `Tickets: ${m.tickets.join(", ")}`),
    // the link beside its button: where the desktop cannot open a browser (WSL without Windows interop), it can be pasted
    h(
      "div",
      { className: "flex items-center gap-2" },
      m.url ? btn("Open the PR", () => openWeb(m.url), { accent: true, title: m.url }) : null,
      m.url ? copyBtn(m.url, "PR link") : null
    ),
    h("div", { style: sub }, "Merge it on the forge when you are ready. The row leaves once the watch sees it merged; each of its tickets then gets its ticket-done row for your ack.")
  );
}
function PluginPanel({ row, initialDone = {}, onDone = null }) {
  const d = row.detail || {};
  const fields = (d.fields || []).filter((f) => f && f.label);
  const [done, setDone] = useState13(initialDone);
  const [busy, setBusy] = useState13(null);
  const pressed = [.../* @__PURE__ */ new Set([...done[row.id] || [], ...row.queued || [], ...d.pressed || []])];
  const actions = (d.actions || []).filter((a) => a && a.label);
  const act = async (a, i) => {
    const key = `${row.id}:${i}`;
    if (busy === key) return;
    setBusy(key);
    try {
      const r = await post("/plugin-act", { plugin: row.plugin, id: row.id, index: i });
      setDone((was) => ({ ...was, [row.id]: [...was[row.id] || [], i] }));
      if (r.applied) {
        if (r.ok === false) host.notifyError(new Error(r.out || "refused"), a.label);
        else host.notify({ kind: "success", title: a.label, message: r.out || "done" });
        if (onDone) onDone();
        return;
      }
      host.notify({ kind: "info", title: a.label, message: r.already ? `already queued for ${row.plugin}` : `queued for ${row.plugin} \u2014 it applies on the next pass` });
    } catch (e) {
      host.notifyError(e, `${a.label}: not queued`);
    } finally {
      setBusy(null);
    }
  };
  const dismiss = async () => {
    try {
      await post("/plugin-row-dismiss", { plugin: row.plugin, id: row.id });
      host.notify({ kind: "success", message: "row dismissed" });
      if (onDone) onDone();
    } catch (e) {
      host.notifyError(e, "Dismiss: not done");
    }
  };
  return h(
    "div",
    { className: "flex h-full min-h-0 flex-col gap-2 overflow-auto p-3 text-xs", "data-plugin-detail": row.plugin || "" },
    detailHead(d.title || row.what || row.plugin, d.status && d.status.text ? { text: d.status.text, color: d.status.color || row.color } : null, row.plugin || ""),
    row.pticket ? h(TicketTools, { ticket: row.pticket, part: "chat" }) : null,
    // a plugin writes its brief and what it said in markdown; the backend renders them (brief_html, said_html)
    d.brief ? d.brief_html ? h(RichMd, { html: d.brief_html }) : h("div", null, d.brief) : null,
    fields.length ? h(BriefGrid, { fields }) : null,
    // what came of the last press, written by the plugin on the row the button is on: a request it
    // refused has to be readable here, or pressing again is the only way to find out it was refused
    d.said ? h(
      "div",
      {
        "data-said": "1",
        className: "rounded px-2 py-1",
        style: { background: "rgba(127,127,127,.12)", color: /^refused/.test(d.said) ? "var(--ui-danger, #d33)" : "var(--ui-text-secondary)" }
      },
      d.said_html ? h(RichMd, { html: d.said_html }) : d.said
    ) : null,
    actions.length ? h(
      "div",
      { className: "flex flex-wrap items-center gap-2" },
      ...actions.map((a, i) => h(
        "span",
        {
          key: i,
          title: a.hint || "",
          "data-act": a.act ? String(i) : void 0,
          "data-act-queued": pressed.includes(i) ? String(i) : void 0
        },
        pressed.includes(i) ? h("span", { style: sub }, `${a.label} \xB7 queued`) : busy === `${row.id}:${i}` ? h("span", { style: sub }, `${a.label} \xB7 sending`) : btn(
          a.label,
          () => {
            if (a.act) act(a, i);
            else if (a.href) host.navigate(a.href);
          },
          { accent: i === 0, danger: Boolean(a.danger) }
        )
      ))
    ) : null,
    d.footer ? h("div", { style: sub }, d.footer) : null,
    !row.detail && !row.orphan ? h("div", { "data-row-plain": "1", style: sub }, `${row.plugin || "The plugin"} gave this row no page and no detail: it takes the row away when the matter is settled.`) : null,
    row.orphan ? h(
      "div",
      { "data-row-orphan": "1", className: "flex flex-wrap items-center gap-2" },
      h("span", { style: sub }, `${row.plugin || "The plugin"} is not installed any more, so nothing will take this row away.`),
      btn("Dismiss", dismiss, { danger: true, title: "remove this row from the Inbox" })
    ) : null
  );
}
function UpdatePanel({ w }) {
  const [busy, setBusy] = useState13(false);
  const [last, setLast] = useState13(null);
  const apply = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await post("/update-apply", {});
      setLast(r);
      host.notify({ kind: "success", title: "cockpit update", message: r.out || "updated" });
    } catch (e) {
      host.notifyError(e, "cockpit update failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex flex-col gap-2 p-3 text-xs" },
    detailHead("cockpit update", { text: "update available", color: "var(--ui-accent)" }, ""),
    h("div", null, w.reason),
    h("div", { className: "flex items-center gap-2" }, h("button", {
      type: "button",
      disabled: busy,
      onClick: apply,
      className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40",
      style: { background: "var(--ui-accent)", color: "#fff" }
    }, busy ? "updating" : "Update now")),
    last ? h("div", { style: { color: "var(--ui-success, #2a9d5c)" } }, last.out) : null,
    last ? h(NextLine, { next: last.next }) : null
  );
}
function WatcherPanel({ w }) {
  const [running, setRunning] = useState13(false);
  const run = async () => {
    if (running) return;
    setRunning(true);
    try {
      const r = await post("/watcher-run", { name: w.name });
      host.notify({ kind: "info", title: `watcher ${w.name}`, message: r.out });
    } catch (e) {
      host.notifyError(e, `${w.name}: run failed to start`);
    } finally {
      setRunning(false);
    }
  };
  const counts = `${w.fails} failure(s) in a row${w.last_error ? ` \xB7 last failed ${ago(w.last_error)} ago` : ""} \xB7 last success ${w.last_ok ? ago(w.last_ok) + " ago" : "never"}`;
  if (w.restart) return h(
    "div",
    { className: "flex flex-col gap-2 p-3 text-xs" },
    detailHead(w.name, { text: "restart needed", color: "var(--ui-accent)" }, ""),
    h("div", { className: "font-medium" }, w.reason),
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("code", { className: "rounded px-1.5 py-0.5", style: { ...mono, background: "rgba(127,127,127,.12)" } }, w.restart),
      copyBtn(w.restart, "restart command")
    ),
    h("div", { style: sub }, "Nothing is broken: the running dashboard still serves the code it loaded. The row leaves once the restart loads the new code.")
  );
  return h(
    "div",
    { className: "flex flex-col gap-2 p-3 text-xs" },
    detailHead("watcher " + w.name, { text: "failing", color: "var(--ui-danger, #d33)" }, w.last_ok || "no success yet"),
    h("div", { className: "font-medium", style: { color: "var(--ui-danger, #d33)" } }, w.reason || "not running properly"),
    h("div", { style: sub }, counts),
    h(
      "div",
      { className: "flex items-center gap-2" },
      running ? h("span", { style: sub }, "Running\u2026") : btn("Run now", run, { accent: true, title: "run the watcher's cron script now; the row leaves on its next successful run" }),
      h("span", { style: sub }, "The cron keeps running on its schedule. A network failure is tried again after two minutes by itself; anything else, fix the cause and Run now.")
    ),
    w.error ? h(Section, { title: "Stack trace", open: false, extra: copyBtn(w.error, "stack trace") }, h("pre", { className: "whitespace-pre-wrap", style: mono }, w.error)) : h("div", { style: sub }, "(no output recorded)")
  );
}

// src/views/tickets.js
import { useState as useState14, useEffect as useEffect9 } from "react";
function PlanView({ path, sections }) {
  const q2 = useQuery({ queryKey: ["cockpit", "plan", path], queryFn: () => CTX.rest("/qa-file?path=" + encodeURIComponent(path)), refetchInterval: 2e4, retry: 1 });
  if (q2.isLoading) return h("div", { className: "text-xs", style: sub }, "loading");
  if (q2.error) return h("div", { className: "text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  const stages = ["Decision", "Worker plan", "Delivered", "Tested", "Reviewed"];
  const done = (st) => sections.some((x) => x.toLowerCase().startsWith(st.toLowerCase()));
  return h(
    "div",
    { className: "flex flex-col gap-2" },
    h("div", { className: "flex flex-wrap items-center gap-2 text-xs" }, h("span", { style: sub }, "trail:"), ...stages.map((st) => h("span", { key: st, className: "rounded px-1.5", style: { background: done(st) ? "rgba(42,157,92,.18)" : "rgba(127,127,127,.12)", color: done(st) ? "var(--ui-success, #2a9d5c)" : "var(--ui-text-tertiary)" } }, (done(st) ? "\u2713 " : "\xB7 ") + st)), h("span", { className: "ml-auto flex gap-1" }, btn("Open", () => openFile(path)), btn("Reveal", () => CTX.os.revealPath(path)))),
    h(RichMd, { className: "rounded border px-3 py-1", style: { borderColor: stroke }, html: q2.data.html || "<pre>" + escapeHtml(q2.data.text || "") + "</pre>" })
  );
}
var TICKET_COLS = "9rem 6rem 8rem 5rem 5.5rem 1fr 4rem 7rem 4rem";
var phaseColor = (p) => p === "blocked" ? "var(--ui-danger, #d33)" : p === "running" || p === "in review" ? "var(--ui-accent)" : p === "at the gate" ? "var(--ui-success, #2a9d5c)" : p === "manual session" ? "var(--ui-warning, #c98a00)" : p.startsWith("done (unpushed") ? "var(--ui-warning, #c98a00)" : "var(--ui-text-tertiary)";
function TicketDetail({ ticket, refresh }) {
  const q2 = useQuery({ queryKey: ["cockpit", "ticket", ticket], queryFn: () => CTX.rest("/ticket?ticket=" + encodeURIComponent(ticket)), refetchInterval: 15e3, retry: 1 });
  const [tab, setTab] = useState14("overview");
  const [ask, setAsk] = useState14(null);
  const [force, setForce] = useState14(false);
  const [busy, setBusy] = useState14(false);
  const [note, setNote] = useState14("");
  const [slot, setSlot] = useState14("auto");
  const [cardId, setCardId] = useState14(null);
  const cq = useQuery({ queryKey: ["cockpit", "card-detail", cardId], queryFn: () => CTX.rest("/card-detail?id=" + cardId), enabled: Boolean(cardId), retry: 0 });
  useEffect9(() => {
    setTab("overview");
    setAsk(null);
    setCardId(null);
  }, [ticket]);
  if (q2.isLoading) return h("div", { className: "p-3 text-xs", style: sub }, "loading");
  if (q2.error) return h("div", { className: "p-3 text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  const t = q2.data;
  const act = async (path, body, okTitle) => {
    setBusy(true);
    try {
      const r = await post(path, body);
      host.notify({ kind: "success", title: okTitle, message: (r.out || "").slice(0, 600) });
      setAsk(null);
      refresh();
    } catch (e) {
      host.notifyError(e, okTitle + " failed");
    } finally {
      setBusy(false);
    }
  };
  const unpushed = (t.worktrees || []).filter((w) => w.unpushed).map((w) => `${w.repo} ${w.branch} (${w.unpushed})`);
  const human = t.slot && t.slot.owner === "human";
  const halted = t.halted;
  return h(
    "div",
    { className: "flex h-full flex-col gap-3 overflow-auto p-3" },
    detailHead(t.ticket, { text: halted ? "HALTED" : t.phase, color: halted ? "var(--ui-danger, #d33)" : phaseColor(t.phase) }, (halted ? `halted ${ago(halted.time)} ago${halted.note ? " \xB7 " + halted.note : ""} \xB7 ` : "") + (t.slot ? `slot ${t.slot.slot} \xB7 ${t.slot.owner.replace("lane:", "")}` : "no slot")),
    t.summary || t.plan_line ? h("div", { className: "text-xs", style: sub }, [t.summary, t.plan_line].filter(Boolean).join(" \xB7 ")) : null,
    (t.prs || []).length ? h("div", { className: "flex items-center gap-2 text-xs" }, h("span", { style: sub }, "PRs:"), prList(t.prs)) : null,
    h(
      "div",
      { className: "flex flex-wrap items-center gap-1.5" },
      (t.worktrees || []).length ? btn("Open IDE", () => openIde({ ticket: t.ticket }), { accent: true, title: "VS Code on the ticket workspace" }) : null,
      !human ? h("span", { className: "flex items-center gap-1" }, btn("Manual session", () => setAsk(ask === "session" ? null : "session"), { title: "take a slot yourself: stack + worktrees + own Chrome + VS Code; the lanes keep off it" })) : null,
      human ? btn("Close session", () => act("/session", { action: "close", slot: t.slot.slot }, "session closed"), { title: `cockpit session close ${t.slot.slot}` }) : null,
      human && !halted ? btn("Hand off to the lanes", () => act("/session", { action: "handoff", slot: t.slot.slot, ticket: t.ticket }, "handed off"), { title: "worker-N continues on this slot" }) : null,
      h("span", { className: "mx-1", style: sub }, "|"),
      halted ? btn("Resume", () => act("/ticket-resume", { ticket: t.ticket }, `${t.ticket} resumed`), { accent: true, title: "lift the halt: creators may start again; the closed cards stay closed \u2014 Reopen or Rework to continue" }) : btn("Halt", () => setAsk(ask === "halt" ? null : "halt"), { danger: true, title: "STOP everything on this ticket now: open cards closed (a running worker killed), intents at the gate held, nothing starts until Resume. Local only." }),
      (t.worktrees || []).length && !halted ? btn("Rework", () => setAsk(ask === "rework" ? null : "rework"), { title: "something is missing on the delivered PR: a worker card on the branch, tester and reviewer behind it" }) : null,
      !halted ? btn("Reopen", () => setAsk(ask === "reopen" ? null : "reopen"), { title: "restart the flow with your prompt and evidence; intake proposes and waits for your go" }) : null,
      btn("Archive", () => setAsk(ask === "archive" ? null : "archive"), { title: "local only: cards archived, worktrees removed, slot freed; keeps outbox + qa + branches" }),
      btn("Delete", () => setAsk(ask === "delete" ? null : "delete"), { danger: true, title: "local only: archive + outbox/qa folders + local branches" }),
      btn("Reveal qa", () => CTX.os.revealPath(t.qa && t.qa.dir ? t.qa.dir : t.worktrees && t.worktrees[0] ? t.worktrees[0].dir : ""))
    ),
    ask === "session" ? h(
      "div",
      { className: "flex items-center gap-2 rounded border p-2 text-xs", style: { borderColor: stroke } },
      h("span", null, "Open a manual session on slot"),
      selectBox(slot, setSlot, ["auto", "1", "2", "3"].map((v) => [v, v])),
      h("span", { style: sub }, "(stack from the golden dump, worktrees, own Chrome, VS Code; takes ~1 min)"),
      h("button", { type: "button", disabled: busy, onClick: () => act("/session", { action: "open", ticket: t.ticket, slot }, "manual session open"), className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "working" : "Open"),
      btn("Cancel", () => setAsk(null))
    ) : null,
    ask === "halt" ? h(
      "div",
      { className: "flex flex-col gap-1 rounded border p-2 text-xs", style: { borderColor: "var(--ui-danger, #d33)" } },
      h("div", { className: "font-medium" }, `Halt ${t.ticket}: stop everything on it now`),
      h("div", { style: sub }, `Closes ${t.cards_open} open card(s) (a running worker is reclaimed: SIGTERM, then SIGKILL), holds ${t.intents_open} intent(s) at the gate for your decision, and marks the ticket so no card, rework, reopen or PR treatment can start until you press Resume. Worktrees, slot, outbox/${t.ticket} and qa/${t.ticket} stay. Nothing leaves this machine.`),
      h("input", { value: note, onChange: (e) => setNote(e.target.value), placeholder: "optional: why (goes on the cards and in the log)", className: "rounded border bg-transparent px-1.5 py-0.5", style: { borderColor: stroke } }),
      h("div", { className: "flex gap-1.5" }, h("button", { type: "button", disabled: busy, onClick: () => act("/ticket-halt", { ticket: t.ticket, confirm: t.ticket, note }, `${t.ticket} halted`), className: "rounded px-2.5 py-0.5 text-xs font-medium", style: { background: "var(--ui-danger, #d33)", color: "#fff" } }, busy ? "working" : "Halt now"), btn("Cancel", () => setAsk(null)))
    ) : null,
    ask === "reopen" ? h(ReopenForm, { ticket: t.ticket, onDone: () => setAsk(null) }) : null,
    ask === "rework" ? h(ReworkForm, { ticket: t.ticket, repos: (t.worktrees || []).map((w) => w.repo), delivered: (t.worktrees || []).filter((w) => w.unpushed || (t.prs || []).some((p) => p.repo === w.repo && p.state === "open")).map((w) => w.repo), onDone: () => setAsk(null) }) : null,
    ask === "archive" || ask === "delete" ? h(
      "div",
      { className: "flex flex-col gap-1 rounded border p-2 text-xs", style: { borderColor: ask === "delete" ? "var(--ui-danger, #d33)" : stroke } },
      h("div", { className: "font-medium" }, ask === "archive" ? `Archive ${t.ticket} on this machine` : `Delete everything local for ${t.ticket}`),
      h("div", { style: sub }, ask === "archive" ? `Archives ${t.cards_open} open card(s), removes ${(t.worktrees || []).length} worktree(s), frees slot ${t.slot ? t.slot.slot : "\u2013"}. Keeps outbox/${t.ticket}, qa/${t.ticket} and the local branches. Nothing leaves this machine.` : `Everything in Archive, plus outbox/${t.ticket} (${t.intents_total} intents), qa/${t.ticket} (${t.qa && t.qa.runs ? t.qa.runs + " runs" : "nothing"}) and the local branches. Origin, the forge, tracker are not touched.`),
      human ? h("div", { style: { color: "var(--ui-warning, #c98a00)" } }, `Slot ${t.slot.slot} is a manual session: close it first.`) : null,
      unpushed.length ? h("div", { style: { color: "var(--ui-warning, #c98a00)" } }, `Commits not on origin: ${unpushed.join(", ")}. ` + (ask === "delete" ? "Those branches are kept unless you tick force." : "Archive keeps the branches.")) : null,
      ask === "delete" && unpushed.length ? h("label", { className: "flex items-center gap-1" }, h("input", { type: "checkbox", checked: force, onChange: (e) => setForce(e.target.checked) }), "also delete the local branches with unpushed commits (irreversible)") : null,
      h("div", { className: "flex gap-1.5" }, h("button", { type: "button", disabled: busy || human, onClick: () => act(ask === "archive" ? "/ticket-archive" : "/ticket-delete", { ticket: t.ticket, confirm: t.ticket, force: ask === "delete" && force }, `${t.ticket} ${ask}d`), className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40", style: { background: ask === "delete" ? "var(--ui-danger, #d33)" : "var(--ui-accent)", color: "#fff" } }, busy ? "working" : ask === "archive" ? "Archive now" : "Delete now"), btn("Cancel", () => setAsk(null)))
    ) : null,
    tabs(tab, setTab, [["overview", "Overview"], t.qa && t.qa.plan ? ["plan", "Plan"] : null, (t.worktrees || []).length ? ["diff", "Diff"] : null, ["evidence", "Evidence (QA runs)"]]),
    tab === "plan" ? h(PlanView, { path: t.qa.plan, sections: t.qa.plan_sections || [] }) : tab === "evidence" ? h(Evidence, { ticket: t.ticket }) : tab === "diff" ? h("div", { className: "flex flex-col gap-3" }, ...(t.worktrees || []).map((w) => h("div", { key: w.repo }, h("div", { className: "text-xs font-medium mb-1" }, `${w.repo} \xB7 ${w.branch}`), h(DiffPanel, { params: { ticket: t.ticket, repo: w.repo }, defaultMode: "origin" })))) : h(
      "div",
      { className: "flex flex-col gap-2 text-xs" },
      h(TicketTools, { ticket: t.ticket, part: "chat" }),
      h(Section, { title: "Brief", open: true, color: "var(--ui-accent)" }, t.brief ? h(RichMd, { html: t.brief }) : h("div", { style: sub }, t.qa && t.qa.plan ? "the plan has no Brief section (older plan format)" : "no plan yet: intake has not had its go")),
      h(TicketTools, { ticket: t.ticket, part: "demo" }),
      (t.plan_parts || []).length ? h(
        Section,
        { title: `Plan trail \xB7 ${(t.plan_parts || []).map((x) => x.title).join(" \xB7 ")}`, extra: btn("Open plan", () => openFile(t.qa.plan)) },
        ...(t.plan_parts || []).map((part) => h(Section, { key: part.title, title: part.title }, h(RichMd, { html: part.html })))
      ) : null,
      h(
        Section,
        { title: `Cards (${t.cards_total})` },
        h("div", { style: sub, className: "mb-1" }, "click one to read its comments and result"),
        ...(t.card_list || []).slice().reverse().map((c) => h("div", { key: c.id, className: "flex gap-2 cursor-pointer cockpit-row rounded px-1", onClick: () => setCardId(cardId === c.id ? null : c.id), style: { background: cardId === c.id ? "var(--ui-bg-selected, rgba(127,127,127,.15))" : "transparent" } }, h("span", { style: { color: c.status === "blocked" ? "var(--ui-danger, #d33)" : c.status === "done" ? "var(--ui-success, #2a9d5c)" : c.status === "archived" ? "var(--ui-text-quaternary)" : "var(--ui-accent)", minWidth: "5rem" } }, c.status), h("span", { style: { ...mono, ...sub } }, c.id), h("span", { className: "truncate" }, c.title), h("span", { style: sub }, c.assignee))),
        !(t.card_list || []).length ? h("div", { style: sub }, "none") : null,
        cardId ? h("div", { className: "rounded border p-2 mt-1", style: { borderColor: stroke, maxHeight: "55vh", overflow: "auto" } }, cq.data ? h(CardView, { c: cq.data }) : h("div", { style: sub }, "loading")) : null
      ),
      h(Section, { title: `Outbox (${t.intents_total})` }, ...(t.intent_list || []).map((i) => h("div", { key: i.id, className: "flex gap-2" }, h("span", { style: { minWidth: "5rem", color: i.status === "endorsed" ? "var(--ui-success, #2a9d5c)" : i.status === "pending" ? "var(--ui-text-tertiary)" : "var(--ui-text-quaternary)" } }, i.status), h("span", { style: mono }, i.id), h("span", { style: sub }, i.type))), !(t.intent_list || []).length ? h("div", { style: sub }, "none") : null),
      h(Section, { title: "Worktrees" + (unpushed.length ? ` \xB7 ${unpushed.length} with unpushed commits` : "") }, ...(t.worktrees || []).map((w) => h("div", { key: w.repo, className: "flex gap-2" }, h("span", { style: mono }, w.repo), h("span", { style: mono }, w.branch), h("span", { style: { color: w.unpushed ? "var(--ui-accent)" : "var(--ui-text-tertiary)" } }, `${w.unpushed} unpushed`), h("span", { style: { color: w.dirty ? "var(--ui-warning, #c98a00)" : "var(--ui-text-tertiary)" } }, `${w.dirty} dirty`), h("span", { style: sub }, w.dir))), !(t.worktrees || []).length ? h("div", { style: sub }, "none") : null),
      t.qa && t.qa.dir ? h("div", { style: sub }, `QA: ${t.qa.runs} run(s), ${Math.round(t.qa.size / 1e3)} KB \xB7 ${t.qa.dir}`) : null
    )
  );
}
function Tickets() {
  const q2 = useQuery({ queryKey: ["cockpit", "tickets"], queryFn: () => CTX.rest("/tickets"), refetchInterval: 3e4, retry: 1 });
  const qc = useQueryClient();
  const [selected, setSelected] = useState14(null);
  const [showAll, setShowAll] = useState14(false);
  if (q2.isLoading) return h("div", { className: "p-3 text-xs", style: sub }, "loading");
  if (q2.error) return h("div", { className: "p-3 text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  const all = q2.data.tickets || [];
  const rows = showAll ? all : all.filter((t) => t.phase !== "evidence only");
  const refresh = () => qc.invalidateQueries({ queryKey: ["cockpit"] });
  return h(SplitList, {
    cols: TICKET_COLS,
    labels: ["ticket", "flow", "status", "cards", ">duration", "worktrees (unpushed\u2191 dirty\u270E)", "slot", "outbox \xB7 qa", h("label", { className: "flex items-center justify-end gap-1 cursor-pointer normal-case tracking-normal", title: "tickets that only have evidence folders" }, h("input", { type: "checkbox", checked: showAll, onChange: (e) => setShowAll(e.target.checked) }), "all")],
    rows,
    selected,
    onSelect: setSelected,
    empty: "No tickets in flight on this machine.",
    renderRow: (t) => {
      const ic = t.intents || {};
      const cc = t.cards || {};
      return trow(TICKET_COLS, { key: t.ticket, onClick: () => setSelected(selected === t.ticket ? null : t.ticket), selected: selected === t.ticket, children: [
        h("div", { key: "t", className: "font-medium truncate", title: t.summary || "" }, t.ticket, t.summary ? h("span", { className: "font-normal", style: sub }, " " + t.summary) : null),
        h("div", { key: "f", className: "truncate", style: sub, title: (t.flows || []).length > 1 ? "flows, in order: " + t.flows.join(" \u2192 ") : "the flow the ticket came from" }, t.flow ? t.flow + ((t.flows || []).length > 1 ? ` +${t.flows.length - 1}` : "") : "\u2013"),
        h("div", { key: "p", className: "truncate", style: { color: phaseColor(t.phase) } }, t.phase),
        h("div", { key: "c", title: Object.entries(cc).map(([k, v]) => `${k}: ${v}`).join(", ") }, t.cards_total ? `${t.cards_open}/${t.cards_total}` + (cc.blocked ? " \u26A0" : "") : "\u2013"),
        h("div", { key: "d", className: "text-right", style: { fontVariantNumeric: "tabular-nums", color: t.cards_open ? "var(--ui-accent)" : void 0 }, title: t.started ? `${t.cards_open ? "running" : "ran"} since ${t.started.replace("T", " ").slice(0, 16)}${t.ended ? " until " + t.ended.replace("T", " ").slice(0, 16) : ""} \xB7 the lanes' run time ${fmtDur(t.run_s)}` : "no card yet" }, t.started ? fmtDur(t.duration_s) : "\u2013"),
        h("div", { key: "w", className: "truncate" }, (t.worktrees || []).length ? (t.worktrees || []).map((w) => h("span", { key: w.repo, className: "mr-2" }, h("span", { style: mono }, w.repo), h("span", { style: { color: w.unpushed ? "var(--ui-accent)" : "var(--ui-text-tertiary)" } }, ` ${w.unpushed}\u2191`), w.dirty ? h("span", { style: { color: "var(--ui-warning, #c98a00)" } }, ` ${w.dirty}\u270E`) : null)) : h("span", { style: sub }, "\u2013")),
        h("div", { key: "s", style: sub }, t.slot ? `${t.slot.slot} ${t.slot.owner === "human" ? "\u{1F464}" : ""}` : "\u2013"),
        h("div", { key: "o", className: "truncate", title: "outbox open/total \xB7 endorsed \u2713 \xB7 published \u2197 \xB7 qa runs" }, t.intents_total ? `${t.intents_open}/${t.intents_total}` + (ic.endorsed ? ` ${ic.endorsed}\u2713` : "") + (ic.published ? ` ${ic.published}\u2197` : "") : "\u2013", h("span", { style: sub }, t.qa && t.qa.runs ? ` \xB7 qa ${t.qa.runs}` : "")),
        h("div", { key: "a", className: "text-right truncate", style: sub }, t.last_card ? ago(t.last_card) : "")
      ] });
    },
    detail: selected ? h(TicketDetail, { ticket: selected, refresh }) : null
  });
}

// src/views/usage.js
import { useState as useState15 } from "react";
var fmtN = (n) => n >= 1e9 ? (n / 1e9).toFixed(2) + "B" : n >= 1e6 ? (n / 1e6).toFixed(n >= 1e8 ? 0 : n >= 1e7 ? 1 : 2) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n || 0);
var fmt$ = (c) => c ? "$" + c.toFixed(2) : "\u2013";
var USAGE_COLS = "1fr 4rem 5rem 5rem 5rem 5.5rem 5rem 5.5rem 4.5rem";
var PERIOD_LABEL = { today: "today", week: "last 7 days", month: "last 30 days", all: "all time" };
var VERDICT_COLOR = { ahead: "var(--ui-warning, #c98a00)", on: "var(--ui-success, #2a9d5c)", behind: "var(--ui-accent)" };
var pctOf = (x) => x == null ? "\u2013" : Math.round(x * 100) + "%";
function PaceBar({ w, target }) {
  const clamp = (x) => Math.max(0, Math.min(100, x || 0));
  return h(
    "div",
    { className: "flex flex-col gap-1 text-xs" },
    h(
      "div",
      { className: "grid items-center gap-3", style: { gridTemplateColumns: "9rem 1fr 11rem" } },
      h("div", { className: "truncate", style: sub }, w.name),
      h(
        "div",
        { className: "relative h-2.5 rounded", style: { background: "rgba(127,127,127,.18)" }, title: `used ${w.used}% \xB7 ideal by now ${w.ideal}% \xB7 target ${target}%` },
        h("div", { className: "h-2.5 rounded", style: { width: clamp(w.used) + "%", background: VERDICT_COLOR[w.verdict] || "var(--ui-accent)" } }),
        h("div", { className: "cockpit-pace-ideal absolute", title: `ideal by now: ${w.ideal}%`, style: { left: clamp(w.ideal) + "%", top: "-3px", bottom: "-3px", width: "2px", background: "var(--ui-text-primary, #222)" } }),
        h("div", { className: "cockpit-pace-target absolute", title: `target: ${target}%`, style: { left: clamp(target) + "%", top: "-4px", bottom: "-4px", borderLeft: "2px dashed var(--ui-danger, #d33)" } })
      ),
      h("div", { className: "text-right whitespace-nowrap", style: { fontVariantNumeric: "tabular-nums" } }, h("span", { className: "font-medium" }, `${w.used}%`), h("span", { style: sub }, ` \xB7 ideal ${w.ideal}% \xB7 ${w.verdict}`))
    ),
    h("div", { style: sub }, w.sentence || "")
  );
}
function PacePanel() {
  const [round, setRound] = useState15(0);
  const q2 = useQuery({ queryKey: ["cockpit", "pace", round], queryFn: () => CTX.rest(round ? "/pace?fresh=1" : "/pace"), refetchInterval: 3e5, retry: 1 });
  const p = q2.data;
  if (!p || !p.target_pct) return null;
  const inp = p.inputs || {};
  const e = p.efficiency || {};
  const fact = (label, value) => h("div", { className: "flex gap-1" }, h("span", { style: sub }, label + ":"), h("span", { style: { fontVariantNumeric: "tabular-nums" } }, value));
  return h(
    "div",
    { className: "flex flex-col gap-2 rounded border px-3 py-2", style: { borderColor: stroke } },
    h(
      "div",
      { className: "flex items-center gap-3" },
      h("div", { className: "cockpit-head" }, `plan pace${p.provider ? " \xB7 " + p.provider : ""}`),
      h("span", { className: "text-xs", style: sub }, "insight only: nothing here holds or starts a card"),
      h("span", { className: "ml-auto" }, btn("Recalculate", () => setRound((r) => r + 1), { title: "read the plan again now, skipping the five-minute cache" }))
    ),
    p.error ? h("div", { className: "text-xs", style: { color: "var(--ui-warning, #c98a00)" } }, `${p.stale ? "last good reading shown; " : ""}${p.error}`) : null,
    ...(p.windows || []).map((w) => h(PaceBar, { key: w.name, w, target: p.target_pct })),
    p.binding ? h("div", { className: "text-xs font-medium" }, `${p.binding} binds: ${p.verdict === "ahead" ? "ahead of pace" : p.verdict === "behind" ? "behind pace (unused capacity)" : "on pace"}`) : null,
    h(
      "div",
      { className: "flex flex-wrap gap-x-4 gap-y-1 text-xs" },
      fact("target (quota ceiling)", `${p.target_pct}%`),
      fact("active hours", inp.schedule || "all hours"),
      fact("peak hours", inp.peak_hours || "not counted"),
      fact("on-pace band", `\xB1${inp.band || 3} points`),
      fact("read at", (p.read_at || "").slice(0, 16).replace("T", " ") + (p.stale ? " (stale)" : ""))
    ),
    h(
      "div",
      { className: "flex flex-wrap gap-x-4 gap-y-1 text-xs" },
      fact("tokens this week", fmtN(e.tokens || 0)),
      fact("tokens per card run", e.tokens_per_run == null ? "\u2013" : fmtN(e.tokens_per_run)),
      fact("card runs that failed or were retried", pctOf(e.wasted_share)),
      fact("Opus share of tokens", pctOf(e.opus_share)),
      fact("cache reads in input", pctOf(e.cache_read_share))
    )
  );
}
function Usage() {
  const [period, setPeriod] = useState15("week");
  const [by, setBy] = useState15("who");
  const [stackOnly, setStackOnlyRaw] = useState15(() => CTX.storage.get("usageStackOnly", true));
  const setStackOnly = (v) => {
    setStackOnlyRaw(v);
    CTX.storage.set("usageStackOnly", v);
  };
  const scope = stackOnly ? "hermes" : "all";
  const q2 = useQuery({ queryKey: ["cockpit", "usage", period, by, scope], queryFn: () => CTX.rest(`/usage?period=${period}&by=${by}&scope=${scope}`), refetchInterval: 6e4, retry: 1 });
  if (q2.isLoading) return h("div", { className: "p-3 text-xs", style: sub }, "adding up every session");
  if (q2.error) return h("div", { className: "p-3 text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  const d = q2.data;
  const T = d.totals || {};
  const periodOf = (k) => T[k] || { total: 0, sessions: 0, cost: 0, output: 0, cache_read: 0 };
  const num2 = (n, cls) => h("div", { className: "text-right " + (cls || ""), style: { fontVariantNumeric: "tabular-nums" } }, n);
  const bar = (w) => h(
    "div",
    { className: "grid items-center gap-3 text-xs", style: { gridTemplateColumns: "9rem 1fr 5rem 10rem" } },
    h("div", { className: "truncate", style: sub }, w.name),
    h("div", { className: "h-2 rounded", style: { background: "rgba(127,127,127,.18)" } }, h("div", { className: "h-2 rounded", style: { width: w.used + "%", background: w.used > 85 ? "var(--ui-danger, #d33)" : w.used > 60 ? "var(--ui-warning, #c98a00)" : "var(--ui-success, #2a9d5c)" } })),
    h("div", { className: "text-right whitespace-nowrap font-medium", style: { fontVariantNumeric: "tabular-nums" } }, `${w.used}% used`),
    h("div", { className: "text-right whitespace-nowrap", style: { ...sub, fontVariantNumeric: "tabular-nums" }, title: "resets at " + w.resets_at }, `resets in ${w.resets_in}`)
  );
  const periodCell = (k, label) => h(
    "div",
    { className: "rounded border px-3 py-2 text-xs cursor-pointer", onClick: () => setPeriod(k), style: { borderColor: period === k ? "var(--ui-accent)" : stroke, background: period === k ? "rgba(56,139,253,.06)" : "transparent" } },
    h("div", { className: "cockpit-head" }, label),
    h("div", { className: "text-sm font-medium", style: { fontVariantNumeric: "tabular-nums" } }, fmtN(periodOf(k).total) + " tokens"),
    h("div", { style: sub }, `${periodOf(k).sessions} sessions \xB7 est ${fmt$(periodOf(k).cost)} \xB7 ${fmtN(periodOf(k).output)} out \xB7 ${fmtN(periodOf(k).cache_read)} cached`)
  );
  const sp = d.split || { hermes: 0, outside: 0, hermes_pct: 0, total: 0, hermes_sessions: 0, outside_sessions: 0 };
  const pct = sp.hermes_pct || 0;
  const periodLabel = PERIOD_LABEL[period] || period;
  const seg2 = (label, color, value, p) => h("span", { className: "flex items-center gap-1 whitespace-nowrap" }, h("span", { className: "inline-block h-2 w-2 rounded-sm", style: { background: color } }), h("span", { style: sub }, label), h("span", { className: "font-medium", style: { fontVariantNumeric: "tabular-nums" } }, `${p}%`), h("span", { style: { ...sub, fontVariantNumeric: "tabular-nums" } }, `\xB7 ${fmtN(value)}`));
  const splitBar = h(
    "div",
    { className: "flex flex-col gap-1 rounded border px-3 py-2", style: { borderColor: stroke } },
    h("div", { className: "flex items-center gap-3" }, h("div", { className: "cockpit-head" }, `where the tokens went \xB7 ${periodLabel}`), h("div", { className: "ml-auto flex items-center gap-4 text-xs" }, seg2("Hermes stack", "var(--ui-accent)", sp.hermes, pct), seg2("outside (your coding tool)", "rgba(127,127,127,.55)", sp.outside, Math.round((100 - pct) * 10) / 10), h("span", { style: { ...sub, fontVariantNumeric: "tabular-nums" } }, `${fmtN(sp.total)} total`))),
    h(
      "div",
      { className: "flex h-2.5 w-full overflow-hidden rounded", style: { background: "rgba(127,127,127,.18)" } },
      h("div", { className: "h-2.5", style: { width: pct + "%", background: "var(--ui-accent)" }, title: `Hermes stack: ${fmtN(sp.hermes)} tokens in ${sp.hermes_sessions} sessions` }),
      h("div", { className: "h-2.5", style: { width: 100 - pct + "%", background: "rgba(127,127,127,.55)" }, title: `outside Hermes: ${fmtN(sp.outside)} tokens in ${sp.outside_sessions} sessions` })
    )
  );
  return h(
    "div",
    { className: "flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-3" },
    h(
      "div",
      { className: "flex items-center gap-3 text-xs" },
      h("label", { className: "flex items-center gap-1 cursor-pointer" }, h("input", { type: "checkbox", checked: stackOnly, onChange: (e) => setStackOnly(e.target.checked) }), "Hermes stack only"),
      h("span", { style: sub }, stackOnly ? "the numbers below count the lanes, the concierge and the lanes' coding tool runs; your own coding tool sessions are left out" : "the numbers below count everything, your own coding tool sessions included")
    ),
    (d.windows || []).length ? h("div", { className: "flex flex-col gap-1 rounded border px-3 py-2", style: { borderColor: stroke } }, h("div", { className: "cockpit-head" }, "provider plan windows"), ...(d.windows || []).map((w) => bar(w))) : null,
    h(PacePanel, {}),
    h("div", { className: "flex flex-col gap-1 rounded border px-3 py-2", style: { borderColor: stroke } }, h("div", { className: "cockpit-head" }, "providers"), ...(d.providers || []).map((p) => h(
      "div",
      { key: p.provider, className: "flex items-center gap-3 text-xs" },
      h("span", { className: "font-medium" }, p.provider),
      h("span", { style: sub }, `${p.turns || 0} turns \xB7 ${fmtDur(p.time || 0)}`),
      p.cost == null ? null : h("span", { style: sub }, (p.approximate ? "\u2248 " : "") + fmt$(p.cost)),
      p.plan_window ? h("span", { style: sub }, `window ${p.plan_window}`) : null
    ))),
    stackOnly ? null : splitBar,
    h("div", { className: "grid gap-2", style: { gridTemplateColumns: "repeat(4, 1fr)" } }, periodCell("today", "today"), periodCell("week", "last 7 days"), periodCell("month", "last 30 days"), periodCell("all", "all time")),
    h("div", { className: "flex items-center gap-2 text-xs" }, h("span", { style: sub }, `${PERIOD_LABEL[period] || period}, by`), tabs(by, setBy, [["who", "lane"], ["ticket", "origin"], ["day", "day"], ["model", "model"]]), h("span", { className: "ml-auto", style: sub }, d.note)),
    h(
      "div",
      { className: "cockpit-scroll rounded border", style: { borderColor: stroke } },
      thead(USAGE_COLS, [by === "who" ? "lane / source" : by === "ticket" ? "origin (ticket or where it came from)" : by, ">sessions", ">time", ">input", ">output", ">cache read", ">cache write", ">total", ">est cost (\u2248 list price)"]),
      ...(d.groups || []).map((g) => trow(USAGE_COLS, { key: g.key, children: [h("div", { key: "k", className: "truncate font-medium", style: by === "model" ? mono : {} }, g.key), num2(g.sessions), h("div", { key: "d", className: "text-right", style: { fontVariantNumeric: "tabular-nums" }, title: "running time of the sessions (start to end, or to the last activity)" }, fmtDur(g.seconds)), num2(fmtN(g.input)), num2(fmtN(g.output)), num2(fmtN(g.cache_read)), num2(fmtN(g.cache_write)), num2(fmtN(g.total), "font-medium"), num2(fmt$(g.cost))] })),
      !(d.groups || []).length ? h("div", { className: "p-4 text-center text-xs", style: sub }, "nothing in this period") : null
    ),
    h(
      "details",
      { className: "text-xs" },
      h("summary", { className: "cursor-pointer", style: sub }, `recent sessions in this period (${(d.recent || []).length})`),
      h(
        "div",
        { className: "cockpit-scroll mt-1 rounded border", style: { borderColor: stroke } },
        thead("8rem 7rem 6rem 1fr 5rem 6rem 5rem", ["when", "who", "ticket", "session", ">time", ">tokens", ">est"]),
        ...(d.recent || []).map((r, i) => trow("8rem 7rem 6rem 1fr 5rem 6rem 5rem", { key: i, children: [h("div", { key: "w", style: sub }, r.when ? r.when.slice(5, 16).replace("T", " ") : ""), h("div", { key: "o", style: mono }, r.who), h("div", { key: "t" }, r.ticket || ""), h("div", { key: "d", className: "text-right", style: { fontVariantNumeric: "tabular-nums" } }, fmtDur(r.seconds)), h("div", { key: "s", className: "truncate", title: r.title }, r.title), num2(fmtN(r.input + r.output + r.cache_read + r.cache_write)), num2((r.estimate ? "\u2248" : "") + fmt$(r.cost))] }))
      )
    )
  );
}

// src/views/vault.js
import { useState as useState17 } from "react";

// src/views/vault-record.js
import { useState as useState16 } from "react";
var KIND_FIELDS = {
  login: [["title", "Title (optional)", "text"], ["origin", "Website (URL)", "url"], ["email", "Username", "text"], ["secret", "Password", "secret"], ["otp", "Authenticator key (2FA, optional)", "secret"], ["lane", "Lane that fills it (optional)", "text"]],
  key: [["title", "Name", "text"], ["origin", "Service (URL, optional)", "url"], ["secret", "Key or token", "secret"]],
  note: [["title", "Title", "text"], ["secret", "Note", "area"]]
};
var NEEDS = { login: ["origin", "email"], key: ["title"], note: ["title"] };
function RecordForm({ vault, kinds, record, placed, onDone, onCancel }) {
  const editing = Boolean(record);
  const [kind, setKind] = useState16(record ? record.kind : "login");
  const [f, setF] = useState16(() => ({ title: record?.title || "", origin: record?.origin || "", email: record?.email || "", lane: record?.lane || "", tags: (record?.tags || []).join(", "), secret: "", otp: "", notes: "" }));
  const [notesTouched, setNotesTouched] = useState16(false);
  const [busy, setBusy] = useState16(false);
  const qc = useQueryClient();
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));
  const missing = NEEDS[kind].filter((k) => !String(f[k] || "").trim());
  const ok = missing.length === 0 && (editing || kind !== "note" || f.secret.trim() || f.notes.trim());
  const loadNotes = async () => {
    try {
      const r = await post("/vault-reveal", { vault, id: record.id, field: "notes" });
      set("notes", r.value || "");
      setNotesTouched(true);
    } catch (e) {
      host.notifyError(e, "notes could not be loaded");
    }
  };
  const save = async () => {
    if (!ok || busy) return;
    setBusy(true);
    const body = { vault, kind, title: f.title, origin: f.origin, email: f.email, tags: f.tags, ...placed && kind === "login" ? { lane: f.lane } : {} };
    if (editing) body.id = record.id;
    if (f.secret) body.secret = f.secret;
    if (f.otp) body.otp = f.otp.replace(/\s+/g, "");
    if (notesTouched) body.notes = f.notes;
    try {
      const r = await post("/vault-save", body);
      host.notify({ kind: "success", title: "Vault", message: r.out });
      qc.invalidateQueries({ queryKey: ["cockpit"] });
      onDone(r.id);
    } catch (e) {
      host.notifyError(e, "saving failed");
    } finally {
      setF((p) => ({ ...p, secret: "", otp: "" }));
      setBusy(false);
    }
  };
  const input = (props) => h("input", { ...props, className: "w-full rounded border bg-transparent px-2 py-1 text-xs", style: { borderColor: stroke } });
  const field = ([k, label, type]) => h(
    "label",
    { key: k, className: "flex flex-col gap-0.5" },
    h("span", { style: sub }, label + (editing && type === "secret" ? " \u2014 blank keeps it" : "")),
    type === "area" ? h(ClearableTextarea, { rows: 6, value: f[k], onChange: (e) => set(k, e.target.value), autoComplete: "off", spellCheck: false, className: "rounded border bg-transparent px-2 py-1 text-xs", style: { borderColor: stroke } }) : h(
      "div",
      { className: "flex items-center gap-1" },
      input({ type: type === "secret" ? "password" : type === "url" ? "url" : "text", value: f[k], onChange: (e) => set(k, e.target.value), autoComplete: type === "secret" ? "new-password" : "off", spellCheck: false }),
      k === "secret" && kind === "login" ? btn("Generate", () => set("secret", genPassword()), { title: "a random 20-character password" }) : null
    )
  );
  return h(
    "div",
    { className: "cockpit-vault-form flex flex-col gap-2 p-3 text-xs" },
    h("div", { className: "cockpit-head" }, editing ? `Change ${record.title}` : "New record"),
    editing ? null : h("div", { className: "flex items-center gap-1" }, ...(kinds || []).map((k) => btn(k.label, () => setKind(k.name), { accent: kind === k.name }))),
    ...KIND_FIELDS[kind].filter(([k]) => k !== "lane" || placed).map(field),
    h("label", { className: "flex flex-col gap-0.5" }, h("span", { style: sub }, "Tags (comma separated)"), input({ type: "text", value: f.tags, onChange: (e) => set("tags", e.target.value), autoComplete: "off" })),
    kind === "note" ? null : h(
      "label",
      { className: "flex flex-col gap-0.5" },
      h("span", { className: "flex items-center gap-2", style: sub }, "Notes", editing && record.has_notes && !notesTouched ? btn("Load current notes", loadNotes, { title: "opens the stored notes (the reveal is logged)" }) : null, editing && record.has_notes && !notesTouched ? h("span", null, "blank keeps them") : null),
      h(ClearableTextarea, { rows: 3, value: f.notes, onChange: (e) => {
        set("notes", e.target.value);
        setNotesTouched(true);
      }, spellCheck: false, className: "rounded border bg-transparent px-2 py-1 text-xs", style: { borderColor: stroke } })
    ),
    h("div", { style: sub }, "Sealed to the vault key on this machine. The secret is never shown in a list and is cleared from this form after saving."),
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("button", { type: "button", disabled: !ok || busy, onClick: save, className: "rounded px-3 py-1 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "working" : editing ? "Save changes" : "Add to vault"),
      btn("Cancel", onCancel)
    )
  );
}

// src/views/vault.js
var DANGER2 = "var(--ui-danger, #d33)";
var COLS = "5.5rem minmax(0,1.4fr) minmax(0,1.4fr) minmax(0,1fr) 4rem";
var q = (o) => Object.entries(o).filter(([, v]) => v).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
function Danger({ label, what, explain, run }) {
  const [ask, setAsk] = useState17(false);
  if (!ask) return btn(label, () => setAsk(true), { danger: true });
  return h(
    "div",
    { className: "flex flex-col gap-1 rounded border px-2 py-1.5 text-xs", style: { borderColor: DANGER2 } },
    h("div", null, explain),
    h(
      "div",
      { className: "flex items-center gap-2" },
      h("button", { type: "button", onClick: () => {
        setAsk(false);
        run();
      }, className: "rounded px-2 py-0.5 text-xs font-medium", style: { background: DANGER2, color: "#fff" } }, `Delete ${what} now`),
      btn("Cancel", () => setAsk(false))
    )
  );
}
function RecordDetail({ vault, id, state, vaults, placed, onEdit, onGone }) {
  const qc = useQueryClient();
  const d = useQuery({ queryKey: ["cockpit", "vault-record", vault, id], queryFn: () => CTX.rest(`/vault-record?${q({ vault, id })}`), retry: 0 });
  const [to, setTo] = useState17("");
  if (d.error) return h("div", { className: "p-3 text-xs", style: { color: DANGER2 } }, String(d.error.message || d.error));
  if (!d.data) return h("div", { className: "p-3 text-xs", style: sub }, "loading");
  const r = d.data.record;
  const kind = (state.kinds || []).find((k) => k.name === r.kind) || { label: r.kind, secret_label: "secret" };
  const refresh = () => qc.invalidateQueries({ queryKey: ["cockpit"] });
  const reveal = (field, index) => () => post("/vault-reveal", { vault, id, field, ...index === void 0 ? {} : { index } });
  const act = async (path, body, title, gone) => {
    try {
      const x = await post(path, body);
      host.notify({ kind: "success", title, message: x.out });
      refresh();
      if (gone) onGone();
    } catch (e) {
      host.notifyError(e, `${title} failed`);
    }
  };
  const off = state.locked;
  const why = state.reason;
  const card = (state.key || {}).needs === "card";
  const SF = (props) => h(SecretField, { ...props, disabled: off, why, card });
  const row = (label, value) => [h("span", { key: "l" + label, style: sub }, label), value];
  const rows = [
    ...row("type", h("span", null, kind.label)),
    ...r.origin ? row(r.kind === "login" ? "website" : "service", h("span", { className: "flex items-center gap-2" }, h("span", { style: mono }, r.origin), copyBtn(r.origin, "website"))) : [],
    ...r.email ? row("username", h("span", { className: "flex items-center gap-2" }, h("span", { style: mono }, r.email), copyBtn(r.email, "username"))) : [],
    ...r.has_secret ? row(kind.secret_label, SF({ label: kind.secret_label, reveal: reveal("secret"), multiline: r.kind === "note" })) : [],
    ...r.two_factor ? row("2FA code", SF({ label: "2FA code", reveal: reveal("code") })) : [],
    ...r.two_factor ? row("2FA key", SF({ label: "2FA key", reveal: reveal("otp") })) : [],
    ...r.has_notes ? row("notes", SF({ label: "notes", reveal: reveal("notes"), multiline: true })) : [],
    ...r.lane ? row("lane", h("span", null, r.lane)) : [],
    ...row("tags", r.tags && r.tags.length ? h("span", { className: "flex flex-wrap gap-1" }, ...r.tags.map((t) => h("span", { key: t, className: "rounded border px-1.5", style: { borderColor: stroke } }, t))) : h("span", { style: sub }, "none")),
    ...row("changed", h("span", { style: sub }, `${ago(r.updated)} ago \xB7 created ${ago(r.created)} ago`))
  ];
  const others = vaults.filter((v) => v.name !== vault);
  return h(
    "div",
    { className: "flex flex-col gap-2 p-3 text-xs" },
    detailHead(r.title, null, vault),
    off ? h("div", { style: { color: "var(--ui-warning, #c98a00)" } }, why) : null,
    h("div", { className: "grid items-center gap-x-3 gap-y-1.5", style: { gridTemplateColumns: "6rem 1fr" } }, ...rows),
    placed ? h(Section, { title: `On seats (${d.data.seats.length})`, open: true }, d.data.seats.length ? h("div", { className: "flex flex-col gap-0.5" }, ...d.data.seats.map((s) => h("div", { key: s.lane + s.kind }, `${s.lane} \xB7 ${s.kind === "shared" ? "shared" : "its own login"}`)), h("div", { style: sub }, "Cockpit keeps these copies in step when you save, move or delete.")) : h("div", { style: sub }, "no seat holds a copy")) : null,
    r.history.length ? h(Section, { title: `Previous passwords (${r.history.length})` }, h("div", { className: "flex flex-col gap-1" }, ...r.history.map((x, i) => h("div", { key: i, className: "flex items-center gap-3" }, h("span", { style: sub }, `replaced ${ago(x.until)} ago`), SF({ label: "old password", reveal: reveal("history", i) }))).reverse())) : null,
    d.data.audit.length ? h(Section, { title: "Activity" }, h("div", { className: "flex flex-col gap-0.5" }, ...d.data.audit.map((a, i) => h("div", { key: i, style: sub }, `${ago(a.at)} ago \xB7 ${a.act}${a.field ? " " + a.field : ""}`)))) : null,
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2 pt-1" },
      btn("Edit", onEdit, { accent: true }),
      others.length ? h(
        "span",
        { className: "flex items-center gap-1" },
        selectBox(to, setTo, [["", "Move to\u2026"], ...others.map((v) => [v.name, v.title])]),
        to ? btn("Move", () => act("/vault-move", { vault, id, to }, "Move", true)) : null
      ) : null,
      h(Danger, { label: "Delete", what: r.title, explain: `${r.title} is removed from this vault${placed ? " and from every seat that holds it" : ""}. Its old passwords go with it.`, run: () => act("/vault-record-delete", { vault, id, confirm: id }, "Delete", true) })
    )
  );
}
var KEY_TEXT = { "": "vault key open on this machine", passphrase: "vault key locked", card: "vault key on a security key", elsewhere: "private key not on this machine", unsealed: "vault not sealed" };
function KeyBar({ state, refresh }) {
  const key = state.key || {};
  const [open, setOpen] = useState17(false);
  const [secret, setSecret] = useState17("");
  const [busy, setBusy] = useState17(false);
  const unlock = async () => {
    if (!secret || busy) return;
    setBusy(true);
    try {
      const r = await CTX.rest("/vault-unlock", { method: "POST", body: { secret } });
      host.notify({ kind: "success", title: "Vault", message: r.out });
      setOpen(false);
      refresh();
    } catch (e) {
      host.notifyError(e, "unlock failed");
    } finally {
      setSecret("");
      setBusy(false);
    }
  };
  const act = async (path, title) => {
    try {
      const r = await post(path, {});
      host.notify({ kind: "info", title: "Vault", message: r.out });
      refresh();
    } catch (e) {
      host.notifyError(e, `${title} failed`);
    }
  };
  const mins = (s) => s >= 60 ? `${Math.round(s / 60)} min` : `${s}s`;
  const canUnlock = key.needs === "passphrase" || key.needs === "card";
  const color = key.needs === "" ? "var(--ui-success, #2a9d5c)" : key.needs === "card" ? "var(--ui-text-secondary)" : "var(--ui-warning, #c98a00)";
  return h(
    "div",
    { className: "cockpit-vault-key flex flex-wrap items-center gap-2 border-b px-3 py-1 text-[0.6875rem]", style: { borderColor: stroke } },
    h("span", { style: { color } }, key.needs === "" && key.protected ? "vault key unlocked" : KEY_TEXT[key.needs] ?? ""),
    state.reason ? h("span", { style: sub }, state.reason) : null,
    key.protected && key.ttl && key.ttl.idle ? h("span", { style: sub }, `gpg-agent keeps an unlock ${mins(key.ttl.idle)} after last use, ${mins(key.ttl.max)} at most`) : null,
    h(
      "span",
      { className: "ml-auto flex items-center gap-1" },
      canUnlock && !open ? btn(key.needs === "card" ? "Enter PIN" : "Unlock", () => setOpen(true), { accent: true, title: "handed to gpg once; gpg-agent caches it, cockpit keeps nothing. In a terminal: cockpit vault unlock" }) : null,
      key.protected && key.cached || key.needs === "card" ? btn("Lock", () => act("/vault-lock", "lock"), { title: "gpg-agent forgets the passphrase (a security key asks for its PIN again)" }) : null,
      key.needs === "" || key.needs === "card" ? btn("Re-read vault", () => act("/vault-reindex", "re-read"), { title: "open every file and rebuild the list (a security key may want one touch per file)" }) : null
    ),
    open ? h(
      "div",
      { className: "flex w-full items-center gap-2 pt-1" },
      h("input", {
        type: "password",
        value: secret,
        onChange: (e) => setSecret(e.target.value),
        onKeyDown: (e) => {
          if (e.key === "Enter") unlock();
        },
        autoComplete: "off",
        autoFocus: true,
        spellCheck: false,
        placeholder: key.needs === "card" ? "security key PIN" : "vault key passphrase",
        className: "w-64 rounded border bg-transparent px-2 py-0.5 text-xs",
        style: { borderColor: stroke }
      }),
      h("button", { type: "button", disabled: !secret || busy, onClick: unlock, className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? key.needs === "card" ? "touch your key if it blinks\u2026" : "working" : "Unlock"),
      btn("Cancel", () => {
        setSecret("");
        setOpen(false);
      })
    ) : null
  );
}
function VaultRail({ vaults, vault, setVault, refresh }) {
  const [adding, setAdding] = useState17(false);
  const [name, setName] = useState17("");
  const [renaming, setRenaming] = useState17(false);
  const [to, setTo] = useState17("");
  const act = async (path, body, title) => {
    try {
      const x = await post(path, body);
      host.notify({ kind: "success", title, message: x.out });
      refresh();
      return true;
    } catch (e) {
      host.notifyError(e, `${title} failed`);
      return false;
    }
  };
  const current = vaults.find((v) => v.name === vault);
  const input = (value, set, go) => h("input", { value, onChange: (e) => set(e.target.value), onKeyDown: (e) => {
    if (e.key === "Enter") go();
  }, autoFocus: true, className: "w-full rounded border bg-transparent px-1.5 py-0.5 text-xs", style: { borderColor: stroke } });
  return h(
    "div",
    { className: "flex w-52 shrink-0 flex-col gap-1 border-r p-2 text-xs", style: { borderColor: stroke } },
    h("div", { className: "cockpit-head" }, "Vaults"),
    ...vaults.map((v) => h(
      "div",
      { key: v.name, onClick: () => setVault(v.name), className: "cockpit-row flex cursor-pointer items-center gap-2 rounded px-2 py-1", style: { background: v.name === vault ? "var(--ui-bg-selected, rgba(127,127,127,.15))" : "transparent" } },
      h("span", { className: "min-w-0 flex-1 truncate", title: v.name }, v.title),
      v.builtin ? h("span", { style: sub, title: "named by the pack; cannot be renamed or deleted" }, "\u{1F512}") : null,
      h("span", { style: sub }, v.count)
    )),
    adding ? h("div", { className: "flex flex-col gap-1" }, input(name, setName, async () => {
      if (await act("/vault-create", { name }, "New vault")) {
        setVault(name);
        setAdding(false);
        setName("");
      }
    }), h("div", { style: sub }, "letters, digits, - and _"), btn("Cancel", () => setAdding(false))) : btn("+ New vault", () => setAdding(true)),
    current && !current.builtin ? h(
      "div",
      { className: "mt-2 flex flex-col gap-1 border-t pt-2", style: { borderColor: stroke } },
      renaming ? h("div", { className: "flex flex-col gap-1" }, input(to, setTo, async () => {
        if (await act("/vault-rename", { name: vault, to }, "Rename")) {
          setVault(to);
          setRenaming(false);
        }
      }), btn("Cancel", () => setRenaming(false))) : btn("Rename vault", () => {
        setTo(vault);
        setRenaming(true);
      }),
      h(Danger, { label: "Delete vault", what: current.title, explain: current.count ? `${current.title} holds ${current.count} record${current.count === 1 ? "" : "s"}. Deleting the vault removes them all.` : `${current.title} is empty.`, run: async () => {
        if (await act("/vault-delete", { name: vault, confirm: vault, force: current.count > 0 }, "Delete vault")) setVault("");
      } })
    ) : null
  );
}
function Vault() {
  const qc = useQueryClient();
  const vq = useQuery({ queryKey: ["cockpit", "vaults"], queryFn: () => CTX.rest("/vaults"), refetchInterval: 2e4, retry: 1 });
  const [vault, setVaultRaw] = useState17(() => CTX.storage.get("vault.current", ""));
  const setVault = (v) => {
    setVaultRaw(v);
    CTX.storage.set("vault.current", v);
    setSel(null);
    setMode(null);
  };
  const [query, setQuery] = useState17("");
  const [kind, setKind] = useState17("");
  const [tag, setTag] = useState17("");
  const [sel, setSel] = useState17(null);
  const [mode, setMode] = useState17(null);
  const vaults = vq.data && vq.data.vaults || [];
  const active = vaults.find((v) => v.name === vault) || vaults[0];
  const name = active ? active.name : "";
  const rq = useQuery({ queryKey: ["cockpit", "vault-records", name, query, kind, tag], queryFn: () => CTX.rest(`/vault-records?${q({ vault: name, q: query, kind, tag })}`), enabled: Boolean(name), refetchInterval: 2e4, retry: 1 });
  const refresh = () => qc.invalidateQueries({ queryKey: ["cockpit"] });
  if (vq.error) return h("div", { className: "p-3 text-xs", style: { color: DANGER2 } }, String(vq.error.message || vq.error));
  if (!vq.data) return h("div", { className: "p-3 text-xs", style: sub }, "loading");
  const state = vq.data;
  const records = rq.data && rq.data.records || [];
  const tags = rq.data && rq.data.tags || [];
  const rec = records.find((r) => r.id === sel);
  const kinds = state.kinds || [];
  const detail = mode === "new" ? h(RecordForm, { key: "new", vault: name, kinds, placed: active.placed, onDone: (id) => {
    setMode(null);
    setSel(id);
  }, onCancel: () => setMode(null) }) : mode === "edit" && rec ? h(RecordForm, { key: rec.id, vault: name, kinds, record: rec, placed: active.placed, onDone: () => setMode(null), onCancel: () => setMode(null) }) : sel ? h(RecordDetail, { key: sel, vault: name, id: sel, state, vaults, placed: active.placed, onEdit: () => setMode("edit"), onGone: () => setSel(null) }) : null;
  const label = (k) => (kinds.find((x) => x.name === k) || { label: k }).label;
  return h(
    "div",
    { className: "flex min-h-0 flex-1", "data-vault": "1" },
    h(VaultRail, { vaults, vault: name, setVault, refresh }),
    h(
      "div",
      { className: "flex min-h-0 min-w-0 flex-1 flex-col" },
      h(KeyBar, { state, refresh }),
      state.legacy ? h("div", { className: "px-3 py-1 text-[0.6875rem]", style: { color: "var(--ui-warning, #c98a00)" } }, "Your logins are still in the older single-file store. Re-read vault moves them into the vaults (the lanes read the same logins afterwards).") : null,
      rq.data && rq.data.unread ? h("div", { className: "px-3 py-1 text-[0.6875rem]", style: sub }, `${rq.data.unread} file${rq.data.unread === 1 ? "" : "s"} in this vault not read yet: unlock, or Re-read vault, to list ${rq.data.unread === 1 ? "it" : "them"}.`) : null,
      h(
        "div",
        { className: "flex flex-wrap items-center gap-2 border-b px-3 py-1.5", style: { borderColor: stroke } },
        h("input", { value: query, onChange: (e) => setQuery(e.target.value), placeholder: "Search title, website, username, tag", className: "w-64 rounded border bg-transparent px-2 py-0.5 text-xs", style: { borderColor: stroke } }),
        h("div", { className: "flex items-center gap-1 rounded border p-0.5", style: { borderColor: stroke } }, seg(kind, "", "All", setKind), ...kinds.map((k) => seg(kind, k.name, k.label, setKind))),
        tags.length ? selectBox(tag, setTag, [["", "Any tag"], ...tags.map((t) => [t, t])]) : null,
        h("div", { className: "ml-auto" }, btn("+ New record", () => {
          setSel(null);
          setMode("new");
        }, { accent: true }))
      ),
      h(SplitList, {
        cols: COLS,
        labels: ["type", "title", "username / website", "tags", ">changed"],
        rows: records,
        selected: sel || mode,
        onSelect: (v) => {
          setSel(v);
          setMode(null);
        },
        onClose: () => {
          setSel(null);
          setMode(null);
        },
        detailWidth: "52%",
        empty: query || kind || tag ? "no record matches" : `${active ? active.title : "this vault"} is empty \u2014 add the first record`,
        renderRow: (r) => trow(COLS, { key: r.id, onClick: () => {
          setSel(r.id);
          setMode(null);
        }, selected: r.id === sel, children: [
          h("span", { style: sub }, label(r.kind)),
          h("span", { className: "truncate font-medium" }, r.title),
          h("span", { className: "truncate", style: mono }, r.email || r.origin || ""),
          h("span", { className: "truncate", style: sub }, (r.tags || []).join(", ")),
          h("span", { className: "text-right", style: sub }, ago(r.updated))
        ] }),
        detail
      })
    )
  );
}

// src/views/platform.js
import { useState as useState18, useEffect as useEffect10, useMemo as useMemo4, useRef as useRef3 } from "react";
var RANGE_LABEL = { 1: "24 h", 7: "1 week", 14: "2 weeks", 30: "1 month" };
function changeLabel(c) {
  if (c && typeof c.verdict === "string" && String(c.verdict).trim()) return c.verdict;
  if (c && c.verdict && c.verdict.user_change) return c.verdict.user_change;
  return c && c.title || "";
}
function fileOf(f) {
  if (typeof f === "string") return f;
  return f && (f.path || f.filename) || "";
}
var STATUS_MARK = { explained: ["\u25CF changed a user flow", "var(--ui-accent)"], pending: ["\u25D4 analyst reading", "var(--ui-warning, #c98a00)"], unmapped: ["? unmapped area", "var(--ui-warning, #c98a00)"], noise: ["\xB7 no flow change", "var(--ui-text-tertiary)"], skipped: ["\xB7 skipped", "var(--ui-text-quaternary)"] };
function ChangeModal({ repo, number, byId, onClose, onSeen, onUnseen }) {
  useEffect10(() => {
    window.__cockpitModalOpen = true;
    return () => {
      window.__cockpitModalOpen = false;
    };
  }, []);
  const qc = useQueryClient();
  const q2 = useQuery({ queryKey: ["cockpit", "platform-change", repo, number], queryFn: () => CTX.rest(`/platform-change?repo=${encodeURIComponent(repo)}&number=${number}`), retry: 0 });
  const c = q2.data;
  const verdictText = c && typeof c.verdict === "string" ? c.verdict : "";
  const [text, setText] = useState18(verdictText);
  const [busy, setBusy] = useState18(false);
  useEffect10(() => {
    const k = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  useEffect10(() => {
    setText(verdictText);
  }, [verdictText]);
  const v = c && c.verdict && typeof c.verdict === "object" ? c.verdict : {};
  const saveVerdict = async () => {
    setBusy(true);
    try {
      await post("/platform-verdict", { repo, number, text });
      qc.invalidateQueries({ queryKey: ["cockpit", "platform-change", repo, number] });
      qc.invalidateQueries({ queryKey: ["cockpit", "platform"] });
    } catch (e) {
      host.notifyError(e, "verdict failed");
    } finally {
      setBusy(false);
    }
  };
  const title = (id) => byId[id] && byId[id].title || id;
  return h(
    "div",
    { onClick: onClose, style: { position: "fixed", inset: 0, zIndex: 1e3, background: "rgba(0,0,0,.72)", display: "flex", alignItems: "center", justifyContent: "center", padding: "3vh 3vw" } },
    h(
      "div",
      { onClick: (e) => e.stopPropagation(), className: "rounded-lg border flex flex-col text-xs", style: { borderColor: stroke, background: "var(--ui-bg-elevated, #1e1e1e)", width: "94vw", height: "94vh", overflow: "hidden" } },
      h(
        "div",
        { className: "flex items-center gap-2 px-3 py-1.5", style: { borderBottom: `1px solid ${stroke}` } },
        h("span", { className: "font-medium text-sm" }, `${repo} #${number}`),
        c ? h("span", { className: "truncate" }, c.title) : null,
        c ? h("span", { style: sub }, `${c.author} \xB7 merged ${ago(c.merged_at)} ago`) : null,
        h("span", { className: "ml-auto flex items-center gap-1" }, c ? btn("PR on the forge", () => openWeb(c.url)) : null, c && !c.seen ? btn("Mark as seen", onSeen, { accent: true }) : null, c && c.seen ? btn("Undo seen", onUnseen) : null, btn("\u2715 close", onClose))
      ),
      h(
        "div",
        { className: "flex-1 overflow-auto p-3 flex flex-col gap-2" },
        !c ? h("div", { style: sub }, q2.error ? String(q2.error.message || q2.error) : "loading") : [
          h(Section, { key: "b", title: "Brief", open: true, color: "var(--ui-accent)" }, typeof c.verdict === "string" ? h(BriefGrid, { fields: [
            { label: "Verdict", text: c.verdict },
            { label: "Status", text: (STATUS_MARK[c.status] || [c.status])[0], color: (STATUS_MARK[c.status] || [])[1] },
            { label: "Areas", items: (c.nodes || []).map(title) }
          ] }) : c.verdict ? h(BriefGrid, { fields: [
            { label: "User change", text: v.user_change },
            { label: "Flow changed", text: v.flow_changed ? "yes" : "no: behaviour kept (refactor, copy, style or tooling)", color: v.flow_changed ? "var(--ui-accent)" : "var(--ui-text-tertiary)" },
            { label: "Areas", items: (c.nodes || []).map(title) },
            { label: "Risk", text: v.risk, color: v.risk === "high" ? "var(--ui-danger, #d33)" : v.risk === "medium" ? "var(--ui-warning, #c98a00)" : void 0 },
            { label: "Why it matters", text: v.why_it_matters },
            { label: "Look at", items: v.notes || [] }
          ] }) : h(BriefGrid, { fields: [
            { label: "Status", text: (STATUS_MARK[c.status] || [c.status])[0] + (c.reason ? " \xB7 " + c.reason : ""), color: (STATUS_MARK[c.status] || [])[1] },
            { label: "Areas", items: (c.nodes || []).map(title) },
            { label: "Files", text: `${c.files_n || (c.files || []).length} files \xB7 ${(c.functional || []).length} functional` + ((c.unmapped || []).length ? ` \xB7 ${c.unmapped.length} unmapped` : "") },
            c.card ? { label: "Analyst", text: `card ${c.card} is reading the diff` } : { label: "", text: "" }
          ] })),
          h(
            "div",
            { key: "verdict", className: "flex flex-col gap-1" },
            h("div", { className: "cockpit-head" }, "Analyst verdict"),
            h("textarea", { value: text, onChange: (e) => setText(e.target.value), rows: 3, className: "rounded border bg-transparent px-2 py-1", style: { borderColor: stroke, resize: "vertical" } }),
            h("div", null, h("button", { type: "button", disabled: busy || !String(text).trim(), onClick: saveVerdict, className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "saving\u2026" : "Save verdict"))
          ),
          h(Section, { key: "f", title: `Files by area (${(c.functional || []).length} functional of ${(c.files || []).length})` }, h("div", { className: "flex flex-col gap-0.5" }, ...(c.files || []).map((f) => {
            const path = fileOf(f);
            const row = typeof f === "string" ? {} : f || {};
            const ids = (c.attribution || {})[path];
            const fn = (c.functional || []).includes(path);
            return h("div", { key: path, className: "flex gap-2" }, h("span", { style: { ...mono, color: fn ? void 0 : "var(--ui-text-quaternary)" } }, path), row.add == null ? null : h("span", { style: { color: "#2ea043" } }, `+${row.add}`), row.del_ == null ? null : h("span", { style: { color: "#f85149" } }, `\u2212${row.del_}`), h("span", { style: sub }, fn ? ids && ids.length ? ids.map(title).join(", ") : "unmapped" : "not functional"));
          }))),
          h(Section, { key: "d", title: "PR description" }, h(RichMd, { html: c.body_html })),
          h(Section, { key: "x", title: "Diff (from the forge)" }, c.diff && c.diff.diff ? h(DiffView, { data: c.diff }) : h("div", { style: sub }, c.diff && c.diff.note || "no diff"))
        ]
      )
    )
  );
}
function layoutMap(nodes) {
  const W = 1200, H = 820, cx = W / 2, cy = H / 2;
  const areas = nodes.filter((n) => n.kind === "area");
  const comps = nodes.filter((n) => n.kind === "component");
  const pos = {};
  comps.forEach((c, i) => {
    const a = -Math.PI / 2 + i * 2 * Math.PI / Math.max(1, comps.length);
    const r = comps.length > 12 ? 150 : 125;
    pos[c.id] = { x: cx + r * Math.cos(a), y: cy + r * Math.sin(a), a };
  });
  areas.forEach((ar, i) => {
    const a = -Math.PI / 2 + i * 2 * Math.PI / Math.max(1, areas.length);
    const R = 300;
    pos[ar.id] = { x: cx + R * Math.cos(a), y: cy + R * Math.sin(a), a };
    const fs = nodes.filter((n) => n.parent === ar.id);
    const spread = Math.min(0.5, 0.075 * fs.length);
    const r2 = R + 92;
    fs.forEach((f, j) => {
      const t = fs.length === 1 ? a : a - spread + j * (2 * spread) / (fs.length - 1);
      pos[f.id] = { x: cx + r2 * Math.cos(t), y: cy + r2 * Math.sin(t), a: t };
    });
  });
  return { W, H, pos };
}
function MapGraph({ nodes, byId, counts, inherited, onPick, picked }) {
  const { W, H, pos } = useMemo4(() => layoutMap(nodes), [nodes]);
  const [hover, setHover] = useState18(null);
  const [vb, setVb] = useState18({ x: 0, y: 0, w: W, h: H });
  const drag = useRef3(null);
  const unseen = (id) => ((counts[id] || {}).unseen || 0) + ((inherited[id] || {}).unseen || 0);
  const total = (id) => ((counts[id] || {}).total || 0) + ((inherited[id] || {}).total || 0);
  const edges = [];
  for (const n of nodes) {
    if (n.kind === "feature") {
      edges.push({ a: n.parent, b: n.id, kind: "spoke" });
      for (const dep of n.depends || []) if (pos[dep]) edges.push({ a: n.id, b: dep, kind: "dep" });
    }
  }
  const focus = hover || picked;
  const related = new Set(focus ? [focus, ...edges.filter((e) => e.a === focus || e.b === focus).flatMap((e) => [e.a, e.b])] : []);
  const lit = (id) => !focus || related.has(id);
  const onWheel = (e) => {
    e.preventDefault();
    const k = e.deltaY > 0 ? 1.12 : 1 / 1.12;
    const r = e.currentTarget.getBoundingClientRect();
    const mx = vb.x + (e.clientX - r.left) / r.width * vb.w, my = vb.y + (e.clientY - r.top) / r.height * vb.h;
    const w = Math.min(W * 2, Math.max(W / 4, vb.w * k)), h2 = w * H / W;
    setVb({ x: mx - (mx - vb.x) * w / vb.w, y: my - (my - vb.y) * h2 / vb.h, w, h: h2 });
  };
  const onDown = (e) => {
    drag.current = { x: e.clientX, y: e.clientY, vb };
  };
  const onMove = (e) => {
    if (!drag.current) return;
    const r = e.currentTarget.getBoundingClientRect();
    const dx = (e.clientX - drag.current.x) / r.width * drag.current.vb.w, dy = (e.clientY - drag.current.y) / r.height * drag.current.vb.h;
    setVb({ ...drag.current.vb, x: drag.current.vb.x - dx, y: drag.current.vb.y - dy });
  };
  const onUp = () => {
    drag.current = null;
  };
  const zoom = W / vb.w;
  const label = (n, p, size, dy, always) => always || zoom > 1.6 || related.has(n.id) ? h("text", { x: p.x, y: p.y + dy, textAnchor: "middle", fontSize: size, fill: "var(--ui-text-primary, #ddd)", style: { pointerEvents: "none", opacity: lit(n.id) ? 1 : 0.25 } }, n.title.length > 30 && size < 12 ? n.title.slice(0, 28) + "\u2026" : n.title) : null;
  const glow = (p, r, id) => unseen(id) ? [h("circle", { key: "g" + id, cx: p.x, cy: p.y, r: r + 5, fill: "none", stroke: "var(--ui-accent)", strokeWidth: 2, className: "cockpit-glow" }), h("circle", { key: "h" + id, cx: p.x, cy: p.y, r: r + 2, fill: "var(--ui-accent)", opacity: 0.18 })] : null;
  const badge = (p, r, id) => unseen(id) ? h("g", { key: "b" + id }, h("circle", { cx: p.x + r * 0.8, cy: p.y - r * 0.8, r: 8, fill: "var(--ui-accent)" }), h("text", { x: p.x + r * 0.8, y: p.y - r * 0.8 + 3.5, textAnchor: "middle", fontSize: 10, fontWeight: 700, fill: "#fff", style: { pointerEvents: "none" } }, unseen(id))) : null;
  const shape = (n) => {
    const p = pos[n.id];
    if (!p) return null;
    const r = n.kind === "area" ? 26 : n.kind === "component" ? 15 : total(n.id) ? 7 : 5.5;
    const fill = n.kind === "area" ? "var(--ui-bg-elevated, #22272e)" : n.kind === "component" ? "rgba(201,138,0,.22)" : total(n.id) ? "var(--ui-accent)" : "rgba(127,127,127,.45)";
    const stroke2 = n.kind === "area" ? "var(--ui-accent)" : n.kind === "component" ? "var(--ui-warning, #c98a00)" : "rgba(127,127,127,.6)";
    return h(
      "g",
      { key: n.id, style: { cursor: "pointer", opacity: lit(n.id) ? 1 : 0.22, transition: "opacity .15s" }, onMouseEnter: () => setHover(n.id), onMouseLeave: () => setHover(null), onClick: (e) => {
        e.stopPropagation();
        onPick(n.id);
      } },
      glow(p, r, n.id),
      n.kind === "component" ? h("rect", { x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r, rx: 5, fill, stroke: stroke2, strokeWidth: 1.5, transform: `rotate(45 ${p.x} ${p.y})` }) : h("circle", { cx: p.x, cy: p.y, r, fill, stroke: stroke2, strokeWidth: n.kind === "area" ? 2 : 1.2 }),
      n.kind === "area" ? h("text", { x: p.x, y: p.y + 4, textAnchor: "middle", fontSize: 11, fontWeight: 600, fill: "var(--ui-text-primary, #ddd)", style: { pointerEvents: "none" } }, n.title.split(" (")[0]) : null,
      n.kind === "component" ? label(n, p, 9.5, r + 12, true) : null,
      n.kind === "feature" ? label(n, p, 8.5, -(r + 4), total(n.id) > 0) : null,
      badge(p, r, n.id)
    );
  };
  return h(
    "div",
    { className: "relative h-full w-full", style: { background: "radial-gradient(ellipse at center, rgba(56,139,253,.07), transparent 60%)" } },
    h(
      "svg",
      { viewBox: `${vb.x} ${vb.y} ${vb.w} ${vb.h}`, style: { width: "100%", height: "100%", display: "block", cursor: drag.current ? "grabbing" : "grab" }, onWheel, onMouseDown: onDown, onMouseMove: onMove, onMouseUp: onUp, onMouseLeave: onUp, onClick: () => onPick(null) },
      h("defs", null, h("filter", { id: "ppsoft" }, h("feGaussianBlur", { stdDeviation: 1.2 }))),
      h("circle", { cx: W / 2, cy: H / 2, r: 300, fill: "none", stroke: "rgba(127,127,127,.15)", strokeDasharray: "3 5" }),
      h("circle", { cx: W / 2, cy: H / 2, r: nodes.filter((n) => n.kind === "component").length > 12 ? 150 : 125, fill: "none", stroke: "rgba(201,138,0,.18)", strokeDasharray: "3 5" }),
      ...edges.map((e, i) => {
        const a = pos[e.a], b = pos[e.b];
        if (!a || !b) return null;
        const on = focus && (e.a === focus || e.b === focus);
        return h("line", { key: i, x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke: on ? "var(--ui-accent)" : e.kind === "dep" ? "rgba(201,138,0,.55)" : "rgba(127,127,127,.5)", strokeWidth: on ? 1.6 : e.kind === "dep" ? 0.6 : 0.8, opacity: on ? 0.95 : focus ? 0.06 : e.kind === "dep" ? 0.22 : 0.35 });
      }),
      ...nodes.filter((n) => n.kind === "feature").map(shape),
      ...nodes.filter((n) => n.kind === "component").map(shape),
      ...nodes.filter((n) => n.kind === "area").map(shape)
    ),
    h(
      "div",
      { className: "absolute left-2 bottom-2 flex items-center gap-3 text-[0.6875rem]", style: sub },
      h("span", null, h("span", { style: { color: "var(--ui-accent)" } }, "\u25CF"), " area"),
      h("span", null, h("span", { style: { color: "var(--ui-warning, #c98a00)" } }, "\u25C6"), " cross-cutting component"),
      h("span", null, "\xB7 feature"),
      h("span", null, h("span", { style: { color: "var(--ui-accent)" } }, "\u25CE"), " unread changes"),
      h("span", null, "wheel zooms \xB7 drag pans \xB7 hover shows relations")
    )
  );
}
function MapPopover({ node, byId, changes, onDetails, onClose, onOpenChange, onRead, base = "the base branch" }) {
  const title = (id) => byId[id] && byId[id].title || id;
  const unread = changes.filter((c) => !c.seen && c.status !== "skipped");
  return h(
    "div",
    { className: "absolute rounded-lg border text-xs flex flex-col gap-2 p-3", style: { right: "1rem", top: "1rem", width: "26rem", maxHeight: "calc(100% - 2rem)", overflow: "auto", background: "var(--ui-bg-elevated, #1e1e1e)", borderColor: "var(--ui-accent)", boxShadow: "0 8px 30px rgba(0,0,0,.45)" }, onClick: (e) => e.stopPropagation() },
    h(
      "div",
      { className: "flex items-start gap-2" },
      h("div", { className: "min-w-0 flex-1" }, h("div", { className: "font-medium text-sm leading-tight" }, node.title), h("div", { className: "cockpit-head" }, node.kind + (unread.length ? ` \xB7 ${unread.length} unread` : ""))),
      h(
        "span",
        { className: "flex items-center gap-1 shrink-0" },
        unread.length ? h("button", { type: "button", onClick: () => onRead(unread), title: `mark the ${unread.length} unread change(s) of this node as read`, className: "rounded px-1.5 py-0.5 text-xs", style: { border: `1px solid ${stroke}`, color: "var(--ui-accent)" } }, "\u2713 read") : null,
        h("button", { type: "button", onClick: onDetails, title: "select it in the map column and open the full view", className: "rounded px-2 py-0.5 text-xs font-medium", style: { background: "var(--ui-accent)", color: "#fff" } }, "Details"),
        closeBtn(onClose)
      )
    ),
    h(BriefGrid, { fields: [
      { label: node.kind === "feature" ? "User does" : "Summary", text: node.user || node.summary },
      { label: "HLD role", text: node.hld },
      { label: node.kind === "component" ? "Used by" : "Depends on", items: (node.kind === "component" ? node.used_by : node.depends || []).map(title) }
    ] }),
    changes.length ? h(
      "div",
      { className: "flex flex-col gap-1" },
      h("div", { className: "cockpit-head" }, `changes on ${base} (${changes.length})`),
      ...changes.slice(0, 8).map((c) => h(
        "div",
        { key: c.repo + c.number, className: "flex items-center gap-2 cockpit-row rounded px-1 cursor-pointer", onClick: () => onOpenChange(c) },
        !c.seen && c.status !== "skipped" ? h("span", { style: { color: "var(--ui-accent)" } }, "\u25CF") : h("span", { style: sub }, "\xB7"),
        h("span", { style: mono }, `${c.repo} #${c.number}`),
        h("span", { className: "truncate", title: c.title }, changeLabel(c)),
        h("span", { className: "ml-auto whitespace-nowrap", style: { color: (STATUS_MARK[c.status] || [])[1] } }, (STATUS_MARK[c.status] || [c.status])[0])
      )),
      changes.length > 8 ? h("div", { style: sub }, `\u2026 ${changes.length - 8} more in Details`) : null
    ) : h("div", { style: sub }, `no changes on ${base} in this window`)
  );
}
function AnchorsCard({ node, root, days, base = "the base branch" }) {
  const [tab, setTab] = useState18("anchors");
  return h(
    "div",
    { className: "flex flex-col gap-2" },
    h("div", { className: "flex items-center gap-1 self-start rounded border p-0.5", style: { borderColor: stroke } }, seg(tab, "anchors", "Anchors", setTab), seg(tab, "diff", `Diff on ${base} (${RANGE_LABEL[days] || days + " days"})`, setTab)),
    tab === "anchors" ? h("div", { className: "flex flex-col gap-1" }, ...node.anchors.map((a, i) => h("div", { key: i }, h("div", { className: "font-medium", style: mono }, a.repo), ...a.paths.map((pth) => h("div", { key: pth, className: "flex items-center gap-2 pl-2" }, h("span", { style: mono }, pth), btn("Reveal", () => CTX.os.revealPath(`${root}/${a.repo}/${pth.replace(/\*.*$/, "")}`)))), a.key && a.key.length ? h("div", { className: "pl-2", style: sub }, "key: " + a.key.join(", ")) : null))) : h(NodeDiff, { id: node.id, days, base })
  );
}
function NodeDiff({ id, days, base = "the base branch" }) {
  const q2 = useQuery({ queryKey: ["cockpit", "platform-node-diff", id, days], queryFn: () => CTX.rest(`/platform-node-diff?id=${encodeURIComponent(id)}&days=${days}`), staleTime: 3e5, retry: 0 });
  if (q2.isLoading) return h("div", { className: "text-xs", style: sub }, `fetching origin/${base} and reading the diff under the anchors\u2026`);
  if (q2.error) return h("div", { className: "text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  const repos = q2.data && q2.data.repos || [];
  return h("div", { className: "flex flex-col gap-3" }, ...repos.map((r) => h(
    "div",
    { key: r.repo, className: "flex flex-col gap-1" },
    h("div", { className: "text-xs font-medium", style: mono }, r.repo),
    r.error ? h("div", { className: "text-xs", style: { color: "var(--ui-warning, #c98a00)" } }, r.error) : (r.commits || []).length || r.diff ? h(DiffView, { data: r }) : h("div", { className: "text-xs", style: sub }, "nothing changed under these anchors in the window")
  )));
}
function Platform() {
  const qc = useQueryClient();
  const [days, setDaysRaw] = useState18(() => {
    try {
      return Number(CTX.storage.get("platformDays", 1)) || 1;
    } catch (e) {
      return 1;
    }
  });
  const setDays = (v) => {
    setDaysRaw(v);
    try {
      CTX.storage.set("platformDays", v);
    } catch (e) {
    }
  };
  const q2 = useQuery({ queryKey: ["cockpit", "platform", days], queryFn: () => CTX.rest("/platform?days=" + days), refetchInterval: 3e4, retry: 1 });
  const aq = useQuery({ queryKey: ["cockpit", "advisories"], queryFn: () => CTX.rest("/advisories"), refetchInterval: 18e4, retry: 0 });
  const [sel, setSel] = useState18(null);
  const [picked, setPicked] = useState18(null);
  const [mode, setMode] = useState18("tree");
  const [showAll, setShowAll] = useState18(false);
  const [openChange, setOpenChange] = useState18(null);
  const [busy, setBusy] = useState18(false);
  useEffect10(() => {
    const k = (e) => {
      if (e.key === "Escape" && !window.__cockpitModalOpen && picked) setPicked(null);
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [picked]);
  const [collapsed, setCollapsed] = useState18(() => {
    try {
      return new Set(CTX.storage.get("platformCollapsed", []));
    } catch (e) {
      return /* @__PURE__ */ new Set();
    }
  });
  if (q2.isLoading) return h("div", { className: "p-3 text-xs", style: sub }, "loading");
  if (q2.error) return h("div", { className: "p-3 text-xs", style: { color: "var(--ui-danger, #d33)" } }, String(q2.error.message || q2.error));
  const d = q2.data;
  const base = d.base || "the base branch";
  const map = d.map && !Array.isArray(d.map) ? d.map : { nodes: [] };
  const nodes = map.nodes || [];
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const counts = d.counts || {};
  const inh = d.inherited && !Array.isArray(d.inherited) ? d.inherited : {};
  const areas = nodes.filter((n) => n.kind === "area");
  const comps = nodes.filter((n) => n.kind === "component");
  const refresh = () => qc.invalidateQueries({ queryKey: ["cockpit", "platform"] });
  const toggle = (id) => {
    const n = new Set(collapsed);
    n.has(id) ? n.delete(id) : n.add(id);
    setCollapsed(n);
    try {
      CTX.storage.set("platformCollapsed", [...n]);
    } catch (e) {
    }
  };
  const badge = (id) => {
    const a = counts[id] || { total: 0, unseen: 0 };
    const b = inh[id] || { total: 0, unseen: 0 };
    const unseen = a.unseen + (b.unseen || 0);
    const total = a.total + (b.total || 0);
    return total ? h("span", { className: "ml-auto flex items-center gap-1" }, unseen ? h("span", { className: "rounded-full px-1.5 text-[0.6875rem] font-medium", style: { background: "var(--ui-accent)", color: "#fff" } }, unseen) : null, h("span", { className: "text-[0.6875rem]", style: sub }, `${total}`)) : null;
  };
  const nodeRow = (n, depth) => h(
    "div",
    { key: n.id, className: "flex items-center gap-1.5 cockpit-row rounded px-1 py-0.5 cursor-pointer", onClick: () => {
      setSel(n.id);
      setMode("tree");
    }, style: { paddingLeft: `${depth * 1.1 + 0.25}rem`, background: sel === n.id ? "var(--ui-bg-selected, rgba(127,127,127,.15))" : "transparent" } },
    n.kind !== "feature" ? h("span", { onClick: (e) => {
      e.stopPropagation();
      toggle(n.id);
    }, style: sub }, collapsed.has(n.id) ? "\u25B8" : "\u25BE") : h("span", { style: { color: "var(--ui-text-quaternary)" } }, "\xB7"),
    h("span", { className: n.kind === "feature" ? "" : "font-medium" }, n.title),
    badge(n.id)
  );
  const tree = h(
    "div",
    { className: "flex flex-col text-xs" },
    ...areas.flatMap((a) => [nodeRow(a, 0), ...collapsed.has(a.id) ? [] : nodes.filter((n) => n.parent === a.id).map((f) => nodeRow(f, 1))]),
    comps.length ? nodeRow({ id: "components", kind: "area", title: "Cross-cutting components" }, 0) : null,
    ...collapsed.has("components") ? [] : comps.map((c) => nodeRow(c, 1))
  );
  const cutoff = new Date(Date.now() - days * 864e5).toISOString();
  const inWindow = (d.changes || []).filter((c) => (c.merged_at || "") >= cutoff);
  const unseenN = inWindow.filter((c) => c.status !== "skipped" && !c.seen).length;
  const relevant = inWindow.filter((c) => showAll || c.status !== "skipped");
  const changeRow = (c) => {
    const m = STATUS_MARK[c.status] || [c.status, void 0];
    return h(
      "div",
      { key: c.repo + c.number, className: "grid gap-2 cockpit-row rounded px-1 py-0.5 cursor-pointer items-center", style: { gridTemplateColumns: "5.5rem 9rem 1fr 10rem 6rem", opacity: c.seen && c.status !== "pending" ? 0.75 : 1 }, onClick: () => setOpenChange({ repo: c.repo, number: c.number }) },
      h("span", { style: sub }, (c.merged_at || "").slice(5, 16).replace("T", " ")),
      h("span", { style: mono }, `${c.repo} #${c.number}`),
      h("span", { className: "truncate", title: c.title }, !c.seen && c.status !== "skipped" ? h("span", { style: { color: "var(--ui-accent)" } }, "\u25CF ") : null, changeLabel(c)),
      h("span", { className: "truncate", style: sub }, (c.nodes || []).map((id) => byId[id] && byId[id].title || id).join(", ") || c.reason || ""),
      h("span", { className: "flex items-center gap-1", style: { color: m[1] } }, m[0], !c.seen && c.status !== "skipped" ? h("button", { type: "button", onClick: (e) => {
        e.stopPropagation();
        markRead([c]);
      }, title: "mark as read", className: "rounded px-1 text-[0.6875rem]", style: { border: `1px solid ${stroke}`, color: "var(--ui-accent)" } }, "\u2713") : null, c.seen ? h("button", { type: "button", onClick: (e) => {
        e.stopPropagation();
        markUnread([c]);
      }, title: "undo seen", className: "rounded px-1 text-[0.6875rem]", style: { border: `1px solid ${stroke}` } }, "undo") : null)
    );
  };
  const markRead = async (cs) => {
    try {
      for (const c of cs) await post("/platform-seen", { repo: c.repo, number: c.number });
      refresh();
    } catch (e) {
      host.notifyError(e, "failed");
    }
  };
  const markUnread = async (cs) => {
    try {
      for (const c of cs) await post("/platform-unseen", { repo: c.repo, number: c.number });
      refresh();
    } catch (e) {
      host.notifyError(e, "undo seen failed");
    }
  };
  const node = sel ? byId[sel] : null;
  const changesOf = (n) => n ? inWindow.filter((c) => (c.nodes || []).includes(n.id) || n.kind === "feature" && (c.nodes || []).some((id) => (n.depends || []).includes(id)) || n.kind === "area" && (c.nodes || []).some((id) => byId[id] && byId[id].parent === n.id)).filter((c) => c.status !== "skipped") : [];
  const nodeChanges = node ? inWindow.filter((c) => (c.nodes || []).includes(node.id) || node.kind === "feature" && (c.nodes || []).some((id) => (node.depends || []).includes(id)) || node.kind === "area" && (c.nodes || []).some((id) => byId[id] && byId[id].parent === node.id)) : [];
  const detail = node ? h(
    "div",
    { className: "flex flex-col gap-2 p-3 text-xs" },
    detailHead(node.title, { text: node.kind, color: "var(--ui-accent)" }, node.parent && byId[node.parent] ? byId[node.parent].title : node.kind === "component" ? "cross-cutting" : ""),
    h(Section, { title: "Brief", open: true, color: "var(--ui-accent)" }, h(BriefGrid, { fields: [
      { label: node.kind === "feature" ? "User does" : "Summary", text: node.user || node.summary },
      { label: "HLD role", text: node.hld },
      { label: "LLD", text: node.lld },
      { label: node.kind === "component" ? "Used by" : "Depends on", items: (node.kind === "component" ? node.used_by : node.depends || []).map((id) => byId[id] && byId[id].title || id) }
    ] })),
    (node.anchors || []).length ? h(Section, { title: `Code anchors (${node.anchors.reduce((n, a) => n + a.paths.length, 0)})`, open: true }, h(AnchorsCard, { node, root: d.root, days, base })) : null,
    node.kind === "area" ? h(Section, { title: `Features (${nodes.filter((n) => n.parent === node.id).length})`, open: true }, ...nodes.filter((n) => n.parent === node.id).map((f) => h("div", { key: f.id, className: "flex gap-2 cockpit-row rounded px-1 cursor-pointer", onClick: () => setSel(f.id) }, h("span", { className: "font-medium" }, f.title), h("span", { className: "truncate", style: sub }, f.user)))) : null,
    h(Section, { title: `Changes on ${base} (${nodeChanges.length} in the last ${RANGE_LABEL[days] || days + " days"})`, open: true, extra: (() => {
      const unread = nodeChanges.filter((c) => !c.seen && c.status !== "skipped");
      return unread.length ? h("button", { type: "button", onClick: () => markRead(unread), title: `mark the ${unread.length} unread change(s) of this node as read`, className: "rounded px-1.5 py-0.5 text-xs", style: { border: `1px solid ${stroke}`, color: "var(--ui-accent)" } }, `\u2713 read (${unread.length})`) : null;
    })() }, nodeChanges.length ? h("div", { className: "flex flex-col" }, ...nodeChanges.map(changeRow)) : h("div", { style: sub }, "nothing landed here in this window"))
  ) : null;
  const pickedNode = picked ? byId[picked] : null;
  const canvas = h(
    "div",
    { className: "relative min-w-0 flex-1 min-h-0" },
    h(MapGraph, { nodes, byId, counts, inherited: inh, picked, onPick: (id) => setPicked(id && byId[id] ? id : null) }),
    pickedNode ? h(MapPopover, { node: pickedNode, byId, changes: changesOf(pickedNode), base, onClose: () => setPicked(null), onDetails: () => {
      setSel(pickedNode.id);
      setPicked(null);
    }, onOpenChange: (c) => setOpenChange({ repo: c.repo, number: c.number }), onRead: markRead }) : null
  );
  const feed = h(
    "div",
    { className: "flex flex-col gap-1 p-3 text-xs" },
    h("div", { className: "grid gap-2 cockpit-head px-1", style: { gridTemplateColumns: "5.5rem 9rem 1fr 10rem 6rem" } }, h("span", null, "merged"), h("span", null, "PR"), h("span", null, "title"), h("span", null, "areas"), h("span", null, "verdict")),
    ...relevant.length ? relevant.map(changeRow) : [h("div", { style: sub }, inWindow.length ? 'nothing relevant in this window (tick "include skipped" to see the rest)' : `nothing landed on ${base} in this window: widen it, or Scan now`)]
  );
  const lastScan = Object.values(d.state || {}).map((s) => s.last_scan).filter(Boolean).sort().pop();
  return h(
    "div",
    { className: "flex min-h-0 flex-1 flex-col" },
    h(
      "div",
      { className: "flex items-center gap-2 px-3 py-1.5 text-xs", style: { borderBottom: `1px solid ${stroke}` } },
      h("div", { className: "flex items-center gap-1 rounded border p-0.5", style: { borderColor: stroke } }, seg(mode, "tree", "Map", setMode), seg(mode, "feed", `Feed \xB7 ${unseenN} unread`, setMode), seg(mode, "advisories", `Advisories \xB7 ${(aq.data && aq.data.advisories || []).filter((a) => a.alert && !a.acknowledged).length} alert(s)`, setMode)),
      h("div", { className: "flex items-center gap-1 rounded border p-0.5", style: { borderColor: stroke }, title: "window for badges, the feed and each node's changes" }, ...[1, 7, 14, 30].map((v) => seg(days, v, RANGE_LABEL[v], setDays))),
      mode === "feed" ? h("label", { className: "flex items-center gap-1 cursor-pointer" }, h("input", { type: "checkbox", checked: showAll, onChange: (e) => setShowAll(e.target.checked) }), "include skipped") : null,
      h("span", { className: "ml-auto", style: sub }, lastScan ? `last scan ${ago(lastScan)} ago \xB7 map built ${d.map.built ? ago(d.map.built) + " ago" : "never"}` : "never scanned"),
      btn(busy ? "scanning\u2026" : "Scan now", async () => {
        setBusy(true);
        try {
          const r = await post("/platform-scan", { days: 7 });
          host.notify({ kind: "info", title: `${r.base || base} scan`, message: (r.out || "").slice(-600) });
          refresh();
        } catch (e) {
          host.notifyError(e, "scan failed");
        } finally {
          setBusy(false);
        }
      }, { title: `reads of merged pull requests on ${base}; an analyst card for the ones that need a verdict` }),
      btn("Mark all seen", async () => {
        try {
          await post("/platform-seen", { all: true });
          refresh();
        } catch (e) {
          host.notifyError(e, "failed");
        }
      })
    ),
    mode === "advisories" ? h(AdvisoriesTab, { data: aq.data, onDone: () => aq.refetch && aq.refetch() }) : h(
      "div",
      { className: "flex min-h-0 flex-1" },
      h("div", { className: "overflow-auto p-2", style: { width: "22rem", minWidth: "18rem", borderRight: `1px solid ${stroke}` } }, nodes.length ? tree : h("div", { className: "text-xs", style: sub }, d.hint || "no platform map yet. Ask the platform-map skill to write platform/map.yaml, then Scan now")),
      mode === "feed" ? h(Pane, { onClose: () => setMode("tree") }, feed) : node ? h(Pane, { onClose: () => setSel(null) }, detail) : canvas
    ),
    openChange ? h(ChangeModal, { repo: openChange.repo, number: openChange.number, byId, onClose: () => setOpenChange(null), onSeen: async () => {
      try {
        await post("/platform-seen", openChange);
        qc.invalidateQueries({ queryKey: ["cockpit", "platform-change", openChange.repo, openChange.number] });
        refresh();
      } catch (e) {
        host.notifyError(e, "failed");
      }
    }, onUnseen: async () => {
      try {
        await post("/platform-unseen", openChange);
        qc.invalidateQueries({ queryKey: ["cockpit", "platform-change", openChange.repo, openChange.number] });
        refresh();
      } catch (e) {
        host.notifyError(e, "undo seen failed");
      }
    } }) : null
  );
}

// src/views/board.js
import { useState as useState19, useEffect as useEffect11, useMemo as useMemo5, useRef as useRef4 } from "react";
var TONE = { triage: "var(--ui-text-tertiary)", todo: "var(--ui-text-secondary)", ready: "#60a5fa", claimed: "#34d399", in_progress: "#34d399", running: "#34d399", review: "#fbbf24", blocked: "#f87171", done: "var(--ui-text-tertiary)", archived: "var(--ui-text-quaternary)", cancelled: "var(--ui-text-quaternary)" };
var tone = (status) => TONE[status] || "var(--ui-text-secondary)";
var STATUS_LABEL = { in_progress: "in progress" };
var statusLabel = (s) => STATUS_LABEL[s] || (s || "").replace(/_/g, " ");
var COLUMNS = [
  { id: "triage", title: "Triage", statuses: ["triage"] },
  { id: "todo", title: "To do", statuses: ["todo"] },
  { id: "ready", title: "Ready", statuses: ["ready"] },
  { id: "running", title: "Running", statuses: ["claimed", "in_progress", "running"] },
  { id: "review", title: "Review", statuses: ["review"] },
  { id: "blocked", title: "Blocked", statuses: ["blocked"] },
  { id: "done", title: "Done", statuses: ["done", "archived", "cancelled"], closed: true }
];
var LANE_HUES = [[/^intake/, "#a78bfa"], [/^worker/, "#60a5fa"], [/^tester/, "#34d399"], [/^reviewer/, "#fbbf24"], [/^gatekeeper/, "#f87171"], [/^analyst/, "#22d3ee"]];
var laneHue = (lane) => (LANE_HUES.find(([re]) => re.test(lane || "")) || [null, "var(--ui-text-secondary)"])[1];
var initials = (name) => {
  const p = String(name || "").trim().split(/[\s_\-./]+/).filter(Boolean);
  return `${(p[0] || "?")[0]}${p[1] ? p[1][0] : ""}`.toUpperCase();
};
var WARN3 = "var(--ui-warning, #c98a00)";
var DANGER3 = "var(--ui-danger, #d33)";
var NONE = [];
var ts = (iso) => iso ? new Date(iso).getTime() : 0;
var bareTitle = (c) => {
  const t = (c.title || "").trim();
  const k = c.ticket;
  if (!k) return t || c.id;
  const m = t.match(new RegExp("^" + k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s*[:\\-\u2013\u2014]?\\s*", "i"));
  return (m ? t.slice(m[0].length) : t) || t || c.id;
};
var firstLine = (s) => (String(s || "").split("\n").find((l) => l.trim()) || "").trim();
var elapsed = (iso) => {
  const s = Math.max(0, (Date.now() - ts(iso)) / 1e3);
  return s < 60 ? `${Math.round(s)}s` : s < 3600 ? `${Math.round(s / 60)}m` : s < 86400 ? `${Math.round(s / 3600)}h` : `${Math.round(s / 86400)}d`;
};
function useTick(on) {
  const [, force] = useState19(0);
  useEffect11(() => {
    if (!on) return;
    const id = window.setInterval(() => force((n) => n + 1), 5e3);
    return () => window.clearInterval(id);
  }, [on]);
}
function useLeaving(cards) {
  const prev = useRef4(/* @__PURE__ */ new Map());
  const [ghosts, setGhosts] = useState19([]);
  useEffect11(() => {
    const now = new Map(cards.map((c) => [c.id, c]));
    const gone = [...prev.current.values()].filter((c) => !now.has(c.id));
    prev.current = now;
    if (!gone.length) return;
    setGhosts((g) => [...g.filter((x) => !gone.some((c) => c.id === x.id)), ...gone]);
    window.setTimeout(() => setGhosts((g) => g.filter((x) => !gone.some((c) => c.id === x.id))), 220);
  }, [cards]);
  return ghosts.filter((g) => !cards.some((c) => c.id === g.id));
}
var ticketChip = (ticket) => ticket ? h("span", { className: "cockpit-kb-ticket", style: mono }, ticket) : null;
var ENV = { "test\xB7local": "local", "test\xB7staging": "stg" };
var flowPill = (flow) => flow && flow !== "card" ? h("span", { className: "cockpit-kb-flow", title: ENV[flow] ? `test on ${flow === "test\xB7staging" ? "staging" : "the local slot"}` : "flow: " + flow }, ENV[flow] || flow) : null;
var statusChip = (status) => h("span", { className: "cockpit-kb-status", style: { color: tone(status), background: `color-mix(in srgb, ${tone(status)} 15%, transparent)` } }, h("span", { className: "cockpit-kb-dot", style: { background: tone(status) } }), statusLabel(status));
var laneBadge = (lane, size) => {
  if (!lane) return null;
  const hue = laneHue(lane);
  return h("span", { className: "cockpit-kb-lane", title: `lane ${lane}`, style: { color: hue, background: `color-mix(in srgb, ${hue} 14%, transparent)` } }, h("span", { className: "cockpit-kb-ava", style: { background: `color-mix(in srgb, ${hue} 22%, transparent)`, width: size || "1rem", height: size || "1rem" } }, initials(lane)), h("span", { className: "truncate" }, lane));
};
function RunClock({ card }) {
  useTick(Boolean(card.alive));
  const since = card.started || card.heartbeat || card.created;
  return since ? h("span", { className: "shrink-0 font-medium", style: { color: TONE.running }, title: `working since ${ago(since)} ago \xB7 heartbeat ${card.heartbeat ? ago(card.heartbeat) + " ago" : "none"}` }, `working \xB7 ${elapsed(since)}`) : null;
}
function Card({ c, column, selected, onOpen, leaving }) {
  const t = tone(c.status);
  const working = ["claimed", "in_progress", "running"].includes(c.status);
  const arc = working && c.alive ? "live" : working && c.heartbeat && !c.alive ? "stale" : null;
  const last = c.last_comment && firstLine(c.last_comment.text);
  return h(
    "div",
    { className: "cockpit-kb-card" + (selected ? " sel" : "") + (leaving ? " out" : "") + (column.closed ? " closed" : ""), onClick: () => onOpen(c.id), title: c.title || c.id, style: { "--cockpit-kb-tone": t, borderLeftColor: t } },
    arc && !selected ? h("span", { "aria-hidden": true, className: "cockpit-kb-arc" + (arc === "stale" ? " stale" : "") }) : null,
    h("div", { className: "flex items-center gap-1.5 min-w-0" }, ticketChip(c.ticket), flowPill(c.flow), column.statuses.length > 1 ? h("span", { className: "cockpit-kb-sub", style: { color: t } }, statusLabel(c.status)) : null, h("span", { className: "ml-auto cockpit-kb-age" }, c.created ? ago(c.created) : "")),
    h("div", { className: "cockpit-kb-title" }, bareTitle(c)),
    c.status === "blocked" && c.question ? h("div", { className: "cockpit-kb-sum", style: { color: WARN3 } }, c.question) : null,
    c.error ? h("div", { className: "cockpit-kb-line", style: { color: DANGER3 } }, c.error) : null,
    last ? h("div", { className: "cockpit-kb-line", style: sub }, `${c.last_comment.author}: ${last}`) : null,
    h(
      "div",
      { className: "cockpit-kb-foot" },
      laneBadge(c.lane),
      arc === "live" ? h(RunClock, { card: c }) : arc === "stale" ? h("span", { className: "shrink-0 font-medium", style: { color: "#fbbf24" }, title: `last heartbeat ${ago(c.heartbeat)} ago` }, "no heartbeat") : null,
      h(
        "div",
        { className: "ml-auto flex min-w-0 shrink items-center gap-2" },
        c.runs > 1 ? h("span", { title: `${c.runs} runs` }, `\u21BB ${c.runs}`) : null,
        c.completed && column.closed ? h("span", { className: "cockpit-kb-age", title: "completed" }, ago(c.completed)) : null,
        h("span", { className: "cockpit-kb-id truncate", style: mono }, String(c.id).replace(/^t_/, "").slice(0, 6))
      )
    )
  );
}
var RECENT_HOURS = 24;
var splitDone = (cards, activity, now = Date.now(), hours = RECENT_HOURS, live = {}) => {
  const recent = (c) => {
    if ((live || {})[c.ticket]) return true;
    const at = ts((activity || {})[c.ticket]);
    return at > 0 && now - at < hours * 36e5;
  };
  return { recent: cards.filter(recent), hidden: cards.filter((c) => !recent(c)) };
};
var WAITS = { work: "in work", publish: "awaiting publish", merge: "awaiting merge", confirm: "awaiting your confirm", release: "in a running release" };
var waitsLine = (whys) => (whys || []).map((w) => WAITS[w] || w).join(" \xB7 ");
var stackByTicket = (cards) => {
  const units = [];
  const byTicket = /* @__PURE__ */ new Map();
  for (const c of cards) {
    if (!c.ticket) {
      units.push(c);
      continue;
    }
    if (!byTicket.has(c.ticket)) {
      const u = { id: "stack:" + c.ticket, stack: true, ticket: c.ticket, cards: [] };
      byTicket.set(c.ticket, u);
      units.push(u);
    }
    byTicket.get(c.ticket).cards.push(c);
  }
  return units;
};
function Stack({ s, title, waits, column, selected, onOpen, leaving }) {
  const holds = s.cards.some((c) => c.id === selected);
  const [open, setOpen] = useState19(false);
  const top = s.cards[0];
  const lanes = [...new Set(s.cards.map((c) => c.lane).filter(Boolean))];
  const t = tone("done");
  return h(
    "div",
    { className: "cockpit-kb-stackwrap" + (leaving ? " out" : "") },
    h(
      "div",
      { className: "cockpit-kb-card closed cockpit-kb-stack" + (open || holds ? " open" : ""), onClick: () => setOpen(!open), title: `${s.ticket}: ${title || bareTitle(top)} \xB7 ${s.cards.length} done card${s.cards.length === 1 ? "" : "s"}, newest: ${bareTitle(top)} \u2014 click to ${open ? "fold" : "open"}`, style: { "--cockpit-kb-tone": t, borderLeftColor: t } },
      h("div", { className: "flex items-center gap-1.5 min-w-0" }, ticketChip(s.ticket), h("span", { className: "cockpit-kb-stackn" }, `${s.cards.length} card${s.cards.length === 1 ? "" : "s"}`), h("span", { className: "ml-auto cockpit-kb-age" }, top.completed ? ago(top.completed) : "")),
      h("div", { className: "cockpit-kb-title" }, title || bareTitle(top)),
      waits ? h("div", { className: "cockpit-kb-sub", "data-waits": waits, style: { color: "var(--ui-warning, #c98a00)" } }, waits) : null,
      h(
        "div",
        { className: "cockpit-kb-foot" },
        ...lanes.slice(0, 4).map((l) => h("span", { key: l }, laneBadge(l))),
        lanes.length > 4 ? h("span", { style: sub }, `+${lanes.length - 4}`) : null,
        h("span", { className: "ml-auto cockpit-kb-age" }, open || holds ? "\u25BE fold" : "\u25B8 open")
      )
    ),
    open || holds ? h("div", { className: "cockpit-kb-stackbody" }, ...s.cards.map((c) => h(Card, { key: c.id, c, column, selected: c.id === selected, onOpen }))) : null
  );
}
var Unit = ({ u, titles, live, column, selected, onOpen, leaving }) => u.stack ? h(Stack, { s: u, title: (titles || {})[u.ticket], waits: waitsLine((live || {})[u.ticket]), column, selected, onOpen, leaving }) : h(Card, { c: u, column, selected: !leaving && u.id === selected, onOpen, leaving });
function Column({ column, cards, activity, titles, live, selected, onOpen, recentHours }) {
  const [showDone, setShowDone] = useState19(false);
  const { recent, hidden } = column.closed ? splitDone(cards, activity, Date.now(), recentHours || RECENT_HOURS, live) : { recent: cards, hidden: NONE };
  const visible = !column.closed || showDone ? cards : recent;
  const shown = useMemo5(() => column.closed ? stackByTicket(visible) : visible, [column.closed, visible]);
  const hiddenUnits = column.closed ? stackByTicket(hidden).length : 0;
  const ghosts = useLeaving(shown);
  const t = tone(column.id === "done" ? "done" : column.statuses[0]);
  return h(
    "div",
    { className: "cockpit-kb-col" },
    h("header", { className: "cockpit-kb-colhead" }, h("span", { className: "cockpit-kb-dot", style: { background: t } }), h("span", { className: "cockpit-kb-collabel" }, column.title), h("span", { className: "cockpit-kb-count" }, cards.length)),
    h(
      "div",
      { className: "cockpit-kb-body" },
      ...shown.map((u) => h(Unit, { key: u.id, u, titles, live, column, selected, onOpen })),
      ...ghosts.map((u) => h(Unit, { key: u.id, u, titles, live, column, selected, onOpen, leaving: true })),
      !cards.length ? h("div", { className: "cockpit-kb-empty" }, "empty") : null,
      column.closed && hiddenUnits ? h("button", { type: "button", className: "cockpit-kb-more", onClick: () => setShowDone(!showDone) }, showDone ? "hide done" : `show ${hiddenUnits} done`) : null
    )
  );
}
function WaitingPane({ card }) {
  const said = { now: "for you now", later: "a later stage", gate: "with the gatekeeper", lane: "back with a lane", stale: "stale" };
  return h(
    "div",
    { className: "flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-3" },
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2" },
      statusChip(card.status),
      ticketChip(card.ticket),
      h("div", { className: "font-medium text-sm min-w-0" }, "outbox items, no lane at work"),
      h("div", { className: "ml-auto flex items-center gap-1.5" }, btn("Open the Inbox", () => host.navigate("/cockpit"), { accent: true, title: "publish, confirm or decide them there" }))
    ),
    h("div", { className: "text-xs", style: sub }, card.question),
    h("div", { className: "flex flex-col gap-0.5 text-xs" }, ...(card.items || []).map((it) => h(
      "div",
      { key: it.id, className: "flex gap-2" },
      h("span", { style: { minWidth: "9rem" } }, said[it.when] || it.when),
      h("span", { style: sub }, it.status),
      h("span", null, it.id)
    )))
  );
}
function CardPane({ card, refresh }) {
  if (card.yours) return h(WaitingPane, { card });
  return h(LaneCardPane, { card, refresh });
}
function LaneCardPane({ card, refresh }) {
  const blocked = card.status === "blocked";
  const cq = useQuery({ queryKey: ["cockpit", "card-detail", card.id], queryFn: () => CTX.rest("/card-detail?id=" + card.id), enabled: !blocked, refetchInterval: 15e3, retry: 0 });
  return h(
    "div",
    { className: "flex min-h-0 flex-1 flex-col gap-2 p-3" },
    h(
      "div",
      { className: "flex flex-wrap items-center gap-2" },
      statusChip(card.status),
      ticketChip(card.ticket),
      flowPill(card.flow),
      h("div", { className: "font-medium text-sm min-w-0" }, bareTitle(card)),
      laneBadge(card.lane),
      h("div", { className: "ml-auto flex items-center gap-1.5" }, btn("Open in Kanban", () => host.navigate("/kanban"), { title: "the host Kanban page: drag, assign, edit" }))
    ),
    h(
      "div",
      { className: "flex flex-wrap gap-2 text-xs", style: sub },
      card.created ? h("span", null, "created " + ago(card.created) + " ago") : null,
      card.started ? h("span", null, "started " + ago(card.started) + " ago") : null,
      card.completed ? h("span", null, "completed " + ago(card.completed) + " ago") : null,
      card.heartbeat ? h("span", { style: { color: card.alive ? TONE.running : "inherit" } }, (card.alive ? "alive \xB7 heartbeat " : "last heartbeat ") + ago(card.heartbeat) + " ago") : null,
      card.runs ? h("span", null, `${card.runs} run${card.runs === 1 ? "" : "s"}`) : null,
      card.skills ? h("span", null, "skills " + (Array.isArray(card.skills) ? card.skills.join(", ") : card.skills)) : null
    ),
    h(
      "div",
      { className: "min-h-0 flex-1 " + (blocked ? "flex flex-col" : "overflow-auto") },
      blocked ? h(BlockedCard, { c: { ...card, assignee: card.lane }, refresh }) : cq.data ? h(CardView, { c: cq.data }) : cq.error ? h("div", { className: "text-xs", style: { color: DANGER3 } }, String(cq.error.message || cq.error)) : h("div", { className: "text-xs", style: sub }, "loading the card")
    )
  );
}
function Board() {
  const q2 = useQuery({ queryKey: ["cockpit", "board"], queryFn: () => CTX.rest("/board"), refetchInterval: 5e3, retry: 1 });
  const qc = useQueryClient();
  const [lanes, setLanesRaw] = useState19(() => {
    const v = CTX.storage.get("boardLanes", []);
    return Array.isArray(v) ? v : [];
  });
  const setLanes = (v) => {
    setLanesRaw(v);
    CTX.storage.set("boardLanes", v);
  };
  const [text, setText] = useState19("");
  const [selected, setSelected] = useState19(null);
  const cards = q2.data && q2.data.cards || [];
  const allLanes = useMemo5(() => [.../* @__PURE__ */ new Set([...q2.data && q2.data.lanes || [], ...lanes])].sort(), [q2.data, lanes]);
  const needle = text.trim().toLowerCase();
  const keep = (c) => (!lanes.length || lanes.includes(c.lane)) && (!needle || `${c.ticket} ${c.title} ${c.id} ${c.lane} ${c.question || ""} ${c.error || ""}`.toLowerCase().includes(needle));
  const byColumn = useMemo5(() => COLUMNS.map((col) => [col, cards.filter((c) => col.statuses.includes(c.status) && keep(c)).sort((a, b) => col.closed ? ts(b.completed || b.created) - ts(a.completed || a.created) : ts(b.created) - ts(a.created))]), [cards, lanes, needle]);
  const open = byColumn.filter(([col]) => !col.closed).reduce((n, [, cs]) => n + cs.length, 0);
  const closed = byColumn.filter(([col]) => col.closed).reduce((n, [, cs]) => n + cs.length, 0);
  const unmatched = cards.filter((c) => !COLUMNS.some((col) => col.statuses.includes(c.status))).length;
  const current = selected ? cards.find((c) => c.id === selected) : null;
  useEffect11(() => {
    if (selected && q2.data && !current) setSelected(null);
  }, [selected, q2.data, current]);
  const refresh = () => qc.invalidateQueries({ queryKey: ["cockpit"] });
  const toggleLane = (l) => setLanes(lanes.includes(l) ? lanes.filter((x) => x !== l) : [...lanes, l]);
  const laneChip = (l) => {
    const on = lanes.includes(l);
    const hue = laneHue(l);
    return h("button", { key: l, type: "button", onClick: () => toggleLane(l), className: "cockpit-kb-chip", style: on ? { color: hue, borderColor: hue, background: `color-mix(in srgb, ${hue} 14%, transparent)` } : { color: "var(--ui-text-secondary)", borderColor: stroke } }, l);
  };
  const filterRow = h(
    "div",
    { className: "cockpit-kb-filter" },
    h("span", { className: "cockpit-kb-total" }, open),
    h("span", { className: "text-xs", style: sub }, `open \xB7 ${closed} done`),
    unmatched ? h("span", { className: "text-xs", style: sub }, `\xB7 ${unmatched} other`) : null,
    h("span", { className: "mx-1", style: sub }, "|"),
    ...allLanes.map(laneChip),
    lanes.length ? btn("all lanes", () => setLanes([]), { title: "clear the lane filter" }) : null,
    h("input", { value: text, onChange: (e) => setText(e.target.value), placeholder: "filter: ticket, title, lane, question", className: "cockpit-kb-input ml-auto rounded border bg-transparent px-1.5 py-0.5 text-xs", style: { borderColor: stroke } })
  );
  const strip = q2.error && !q2.data ? h("div", { className: "p-3 text-xs", style: { color: DANGER3 } }, String(q2.error.message || q2.error)) : !q2.data ? h("div", { className: "p-6 text-center text-xs", style: sub }, "loading the board") : h("div", { className: "cockpit-kb-lanes" }, ...byColumn.map(([col, cs]) => h(Column, { key: col.id, column: col, cards: cs, activity: q2.data && q2.data.ticket_activity, titles: q2.data && q2.data.ticket_titles, live: q2.data && q2.data.live, recentHours: q2.data && q2.data.recent_hours, selected, onOpen: (id) => setSelected(id === selected ? null : id) })));
  return h(
    "div",
    { className: "cockpit-kb flex min-h-0 flex-1" },
    h("div", { className: "flex min-w-0 flex-col", style: { flex: current ? "0 0 54%" : "1 1 auto", borderRight: current ? `1px solid ${stroke}` : "none", minHeight: 0 } }, filterRow, strip),
    current ? h(Pane, { onClose: () => setSelected(null) }, h(CardPane, { key: current.id, card: current, refresh })) : null
  );
}

// src/app.js
function useRepoInfo() {
  const q2 = useQuery({ queryKey: ["cockpit", "repos"], queryFn: () => CTX.rest("/repos"), refetchInterval: POLL_MS * 6, retry: 0 });
  return q2.data || {};
}
var localKey = (project) => `${project || "KEY"}-LOCAL-7`;
var TONE2 = { ok: "var(--ui-success, #2a9d5c)", warn: "var(--ui-warning, #c98a00)", danger: "var(--ui-danger, #d33)" };
function useCapacity() {
  return useQuery({ queryKey: ["cockpit", "capacity"], queryFn: () => CTX.rest("/capacity"), refetchInterval: POLL_MS, retry: 0 });
}
function CapacityPills() {
  const q2 = useCapacity();
  const flows = q2.data && q2.data.flows || [];
  return h(
    "div",
    { className: "flex items-center gap-1" },
    ...flows.map((c) => {
      const color = TONE2[c.tone] || "var(--ui-text-tertiary)";
      return h("span", { key: c.key, className: "cockpit-cap", title: c.why, style: { color, borderColor: color, background: `color-mix(in srgb, ${color} 12%, transparent)` } }, `${c.label} ${c.free}`);
    })
  );
}
function PluginPages() {
  const q2 = useQuery({ queryKey: ["cockpit", "plugin-pages"], queryFn: () => CTX.rest("/plugin-pages"), refetchInterval: POLL_MS * 30, retry: 0 });
  const pages = q2.data && q2.data.pages || [];
  if (!pages.length) return null;
  return h(
    "span",
    { className: "flex items-center gap-1" },
    ...pages.map((page) => h(
      "span",
      { key: page.plugin, "data-plugin-page": page.plugin },
      btn(`${page.label} \u2197`, () => host.navigate(page.path), { title: `${page.label} (${page.path})` })
    ))
  );
}
var capFree = (flows, mode, slotted) => {
  const f = (flows || []).find((x) => x.key === (mode === "intake" || mode === "rework" ? "dev" : mode === "test" ? "test" : ""));
  if (!f) return null;
  const n = mode === "test" && slotted ? f.local : f.free;
  return n <= 0 ? { label: f.label + (mode === "test" && slotted ? " on a local slot" : ""), why: f.why } : null;
};
var KICKOFF_TABS = [["intake", "Ticket \u2192 intake (plan, then your go)"], ["test", "Test \u2192 tester (plan, your go, run, your review, post)"], ["review", "PR review \u2192 reviewer (review intents to publish)"], ["bumps", HINTS.bumps_tab], ["analyst", "Question \u2192 analyst"]];
var kickoffTabs = (hints) => KICKOFF_TABS.map(([mode, label]) => [mode, mode === "bumps" ? hintsOf(hints).bumps_tab : label]);
function KickoffForm({ onDone, initialMode = "intake" }) {
  const info = useRepoInfo();
  const REPOS = info.repos || [];
  const PROJECT = info.project;
  const [ticket, setTicket] = useState20("");
  const [prompt, setPrompt] = useState20("");
  const [files, setFiles] = useState20([]);
  const [busy, setBusy] = useState20(false);
  const [mode, setMode] = useState20(initialMode);
  const [pickedEnv, setEnv] = useState20("");
  const [chrome, setChrome] = useState20(false);
  const scq = useQuery({ queryKey: ["cockpit", "shared-chrome"], queryFn: () => CTX.rest("/shared-chrome"), refetchInterval: POLL_MS * 2, retry: 0 });
  const lent = scq.data && scq.data.ticket ? scq.data : null;
  const [repos, setRepos] = useState20([]);
  const qc = useQueryClient();
  const key = ticket.trim().toUpperCase();
  const mq = useQuery({ queryKey: ["cockpit", "kickoff-modes"], queryFn: () => CTX.rest("/kickoff-modes"), staleTime: POLL_MS * 6, retry: 0 });
  const added = (mq.data && mq.data.modes || []).filter((m) => m.owner);
  const plugged = added.find((m) => m.mode === mode);
  const cq = useCapacity();
  const envs = cq.data && cq.data.environments || [];
  const env = pickedEnv || (envs.find((e) => !e.slot) || envs[0] || { name: "" }).name;
  const slotted = Boolean((envs.find((e) => e.name === env) || {}).slot);
  const full = capFree(cq.data && cq.data.flows, mode, slotted);
  const ok = (mode === "bumps" ? repos.length > 0 : /^[A-Z][A-Z0-9]*(-[A-Z0-9]+)+$/.test(key)) && !full;
  const go = async () => {
    if (!ok || busy) return;
    setBusy(true);
    try {
      const r = await post("/kickoff", mode === "bumps" ? { mode, repos, prompt } : { ticket: key, prompt, mode, evidence: files.map((f) => f.path), ...mode === "test" ? { env } : {}, ...mode === "test" && chrome ? { chrome: true } : {} });
      host.notify({ kind: "success", title: `${mode === "bumps" ? repos.join(", ") : key} \u2192 ${mode}${mode === "test" ? " on " + env : ""}`, message: r.out });
      qc.invalidateQueries({ queryKey: ["cockpit"] });
      onDone();
    } catch (e) {
      host.notifyError(e, "kickoff failed");
    } finally {
      setBusy(false);
    }
  };
  return h(
    "div",
    { className: "flex flex-col gap-2 border-b px-3 py-2 text-xs", style: { borderColor: "var(--ui-accent)" } },
    h("div", { className: "flex items-center gap-2" }, h("div", { className: "font-medium" }, "Kick off"), tabs(mode, setMode, [...kickoffTabs(info.hints), ...added.map((m) => [m.mode, m.label])])),
    mode === "test" ? h("div", { className: "flex items-center gap-2" }, h("span", { style: sub }, "where"), tabs(env, setEnv, envs.map((e) => [e.name, e.slot ? `${e.name} (a slot of this machine)` : `${e.name} (test accounts)`]))) : null,
    h("div", { style: sub }, mode === "intake" ? 'A tracker key is enough: intake reads the ticket, reproduces on a free slot, proposes the plan on a card and asks you "go?" here. For an issue without a ticket, pick a key like ' + localKey(PROJECT) + " and describe it; intake proposes the ticket too." : mode === "test" ? !slotted ? 'A tester stakes out the Test Run comment (init), writes the plan and asks you "go?". After your go it runs on staging with the test accounts in its vault (it never sees a password; a failed login asks you here in a masked form). Every run comes back for your review with its results and evidence (failures recorded on video); only after you accept does the post wait in the Outbox for you to publish. Nothing destructive, nothing outside the test accounts; the test data it creates is kept as the reference and the evidence.' : `A tester stakes out the Test Run comment (init), writes the plan and asks you "go?". After your go it runs on its local slot (the ticket's worktree branches when there are any, else the base branch). Every run comes back for your review with its results and evidence (failures recorded on video); only after you accept does the post wait in the Outbox for you to publish. The test data it creates is kept as the reference and the evidence.` : mode === "review" ? hintsOf(info.hints).review : mode === "bumps" ? hintsOf(info.hints).bumps : plugged ? plugged.text || plugged.label : "The analyst answers with evidence from code, staging and logs (read-only). Its answer and the files it wrote come to the Inbox as a row: reopen, rework or kick off with them in one click, ask for a patch plan, or dismiss."),
    h(
      "div",
      { className: "flex gap-2" },
      mode === "bumps" ? h("div", { className: "flex flex-wrap items-center gap-2 text-xs" }, ...REPOS.map((r) => h("label", { key: r, className: "flex items-center gap-1" }, h("input", { type: "checkbox", checked: repos.includes(r), onChange: (e) => setRepos(e.target.checked ? [...repos, r] : repos.filter((x) => x !== r)) }), r))) : h("input", { value: ticket, onChange: (e) => setTicket(e.target.value), placeholder: "TASK-13200", autoFocus: true, className: "w-32 rounded border bg-transparent px-1.5 py-0.5", style: { ...mono, borderColor: ok || !ticket ? stroke : "var(--ui-danger, #d33)" } }),
      h(ClearableTextarea, { value: prompt, onChange: (e) => setPrompt(e.target.value), rows: 2, placeholder: mode === "intake" ? "optional: what you already know, constraints, where to look, what not to touch" : mode === "test" ? "optional: scope, ACs to cover, test data to use, what not to touch" : mode === "review" ? 'optional note for the reviewer (e.g. focus on the PDF path; "findings only" to skip the intents)' : "your question", onPaste: ok ? onPasteImages(key, setFiles) : void 0, className: "min-w-0 flex-1 rounded border bg-transparent px-1.5 py-0.5", style: { borderColor: stroke } })
    ),
    mode === "test" ? h(
      "label",
      { className: "flex items-center gap-1.5", title: "this test kickoff drives the external browser (Chrome on its DevTools port, through Chrome MCP) for a few hours (Settings) instead of the built-in one; every other flow, and every supervisor card, runs on the built-in browser" },
      h("input", { type: "checkbox", checked: chrome, disabled: Boolean(lent && lent.ticket !== key), onChange: (e) => setChrome(e.target.checked) }),
      "use the external browser (my Chrome) for this test",
      lent ? h("span", { style: sub }, ` \xB7 lent to ${lent.ticket} until ${new Date(lent.until * 1e3).toTimeString().slice(0, 5)} `, h("a", { href: "#", onClick: async (e) => {
        e.preventDefault();
        try {
          await post("/shared-chrome-release", {});
          scq.refetch && scq.refetch();
        } catch (err) {
          host.notifyError(err, "release failed");
        }
      } }, "release")) : null
    ) : null,
    ok && mode !== "bumps" ? h(Attach, { ticket: key, files, setFiles }) : null,
    full ? h("div", { className: "rounded border px-2 py-1 text-xs", style: { borderColor: "var(--ui-danger, #d33)", color: "var(--ui-danger, #d33)" }, title: full.why }, `No capacity for ${full.label} right now: ${full.why}`) : null,
    h("div", { className: "flex gap-1.5" }, h("button", { type: "button", disabled: busy || !ok || mode === "analyst" && !prompt.trim(), onClick: go, className: "rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40", style: { background: "var(--ui-accent)", color: "#fff" } }, busy ? "working" : mode === "intake" ? "Hand to intake" : mode === "test" ? `Hand to a tester (${env})` : mode === "review" ? "Ask for the review" : "Ask the analyst"), btn("Cancel", onDone))
  );
}
function OutboxPage({ initialView, openGroups } = {}) {
  const q2 = useList();
  const asksInbox = () => {
    try {
      return /(?:^|[#&])plugin=/.test((window.location || {}).hash || "");
    } catch {
      return false;
    }
  };
  const [view, setViewRaw] = useState20(() => {
    if (asksInbox()) return "inbox";
    const v = initialView ?? CTX.storage.get("view3", "inbox");
    return v === "outbox" ? "inbox" : v;
  });
  const setView = (v) => {
    setViewRaw(v);
    CTX.storage.set("view3", v);
  };
  const [kick, setKick] = useState20(false);
  const [tools, setTools] = useState20(false);
  useEffect12(() => {
    if (typeof window === "undefined" || !window.addEventListener) return void 0;
    const follow = () => {
      if (asksInbox()) setView("inbox");
    };
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  const qc = useQueryClient();
  const allRows = q2.data && q2.data.rows || [];
  const refresh = () => qc.invalidateQueries({ queryKey: ["cockpit"] });
  const renumber = async () => {
    try {
      await post("/digest");
      host.notify({ kind: "info", message: "Digest renumbered" });
      refresh();
    } catch (e) {
      host.notifyError(e, "renumber failed");
    }
  };
  const sweep = async () => {
    try {
      const r = await post("/sweep");
      host.notify({ kind: "info", title: "Gatekeeper", message: r.out });
    } catch (e) {
      host.notifyError(e, "sweep failed");
    }
  };
  const toolbar = h(
    "div",
    { className: "flex items-center gap-3 px-3 py-2 border-b", style: { borderColor: stroke } },
    h("div", { className: "flex items-center gap-1 rounded border p-0.5", style: { borderColor: stroke } }, seg(view, "inbox", "Inbox", setView), seg(view, "board", "Board", setView), seg(view, "live", "Live", setView), seg(view, "worktrees", "Tickets", setView), seg(view, "qa", "QA evidence", setView), seg(view, "platform", "Platform", setView), seg(view, "usage", "Usage", setView), seg(view, "vault", "Vault", setView), seg(view, "settings", "Settings", setView)),
    h(PluginPages, {}),
    view === "inbox" || view === "board" ? null : view === "qa" ? h("div", { className: "text-xs", style: sub }, "every ticket with test runs under qa/") : view === "live" ? h("div", { className: "text-xs", style: sub }, "the bots at work: lane run logs and coding tool transcripts, following the tail") : view === "usage" ? h("div", { className: "text-xs", style: sub }, "tokens and estimated cost: every lane and every coding tool run, against the plan windows") : view === "platform" ? h("div", { className: "text-xs", style: sub }, "what the platform does, down to the code; what landed on the base branch per area, explained") : view === "vault" ? h("div", { className: "text-xs", style: sub }, "vaults and the logins, keys and notes they hold; values open only when you ask") : h("div", { className: "text-xs", style: sub }, "every ticket this machine holds"),
    h(
      "div",
      { className: "ml-auto flex items-center gap-1.5" },
      h(CapacityPills, {}),
      btn(kick ? "Close" : "+ Kick off", () => setKick(!kick), { accent: !kick, title: 'a ticket key (or a described issue) \u2192 intake proposes a plan and asks you "go?" here' }),
      h(ChatButton, { ticket: "own", label: "Chat" }),
      // your own coding tool: the workspace, outside every flow
      view === "inbox" ? btn(tools ? "Gate tools \u25BE" : "Gate tools \u25B8", () => setTools(!tools), { title: "sweep, renumber, rescan" }) : null,
      view === "inbox" && tools ? btn("Sweep now", sweep, { title: "ask the gatekeeper to endorse or hold the pending intents now (sweeps also start by themselves when an intent is written)" }) : null,
      view === "inbox" && tools ? btn("Renumber", renumber, { title: 'cockpit outbox digest: refreshes the #-numbers that "publish 1-3" uses' }) : null,
      view === "inbox" && tools ? btn("Rescan PRs", async () => {
        try {
          await post("/pr-scan");
          host.notify({ kind: "info", message: "PRs rescanned" });
          refresh();
        } catch (e) {
          host.notifyError(e, "rescan failed");
        }
      }, { title: "cockpit watch-pr scan now (the cron does it every 5 min)" }) : null
    )
  );
  return h(
    "div",
    { className: "flex h-full flex-col text-sm", "data-selectable-text": "true", "data-plugin-root": "cockpit" },
    toolbar,
    kick ? h(KickoffForm, { onDone: () => setKick(false) }) : null,
    // Hermes's gateway sometimes stops answering for a few seconds (busy starting lane workers): that is not a plugin
    // that is missing, so it reads as a quiet retry over the last data, not as a red setup hint.
    q2.error ? q2.data || /ticket bootstrap|Timed out connecting|ECONNREFUSED|ECONNRESET/i.test(String(q2.error.message || q2.error)) ? h("div", { className: "px-3 py-1 text-[0.6875rem]", "data-reconnecting": "1", style: { color: "var(--ui-text-tertiary)" } }, "Hermes did not answer for a moment \u2014 retrying" + (q2.data ? "; the last data is shown" : "")) : h("div", { className: "p-3 text-xs", style: { color: "var(--ui-danger, #d33)" } }, "Backend not reachable: ", String(q2.error.message || q2.error), " \u2014 is cockpit in plugins.enabled (~/.hermes/config.yaml)? cockpit setup apply does that.") : null,
    view === "usage" ? h(Usage, {}) : view === "vault" ? h(Vault, {}) : view === "settings" ? h(Settings, {}) : view === "platform" ? h(Platform, {}) : view === "live" ? h(Live, {}) : view === "qa" ? h(QaIndex, {}) : view === "board" ? h(Board, {}) : view === "worktrees" ? h(Tickets, {}) : h(Inbox, { rows: allRows, refresh, openAll: openGroups }),
    h(
      "div",
      { className: "border-t px-3 py-1 text-[0.6875rem]", style: { ...sub, borderColor: stroke } },
      "Inbox = your to-do, then the gate under it (in flight \xB7 published \xB7 dropped: the gatekeeper endorses, you publish) \xB7 Live = the bots at work \xB7 Kanban page = the big picture."
    )
  );
}
function Chip() {
  const q2 = useList();
  const nq = useQuery({ queryKey: ["cockpit", "needs-you"], queryFn: () => CTX.rest("/needs-you"), refetchInterval: POLL_MS, retry: 1 });
  const aq = useQuery({ queryKey: ["cockpit", "advisories"], queryFn: () => CTX.rest("/advisories"), refetchInterval: POLL_MS * 6, retry: 0 });
  const rows = q2.data && q2.data.rows || [];
  const endorsedIds = rows.filter((r) => r.status === "endorsed" && r.type !== "ticket-done" && !r.waits).map((r) => r.id);
  const prNew = rows.filter((r) => r.pr && r.pr.new_count && r.pr.role !== "reviewer").map((r) => `${r.ticket}#${r.pr.number}:${r.pr.new.map((c) => c.id).join("+")}`);
  const reReq = [...new Set(rows.flatMap((r) => (r.prs || []).filter((p) => p.role === "reviewer" && !p.merged && (p.re_requested || p.my_threads && p.my_threads.total && p.my_threads.resolved === p.my_threads.total)).map((p) => `${r.ticket}#${p.number}:${p.re_requested ? "req" : "resolved"}`)))];
  const ciFail = rows.filter((r) => r.ci && r.ci.state === "failed" && !r.ci.handled && !r.ci.analysing).map((r) => `${r.ticket}:${r.ci.sha}`);
  const acks = rows.filter((r) => r.type === "ticket-done" && r.status === "pending").map((r) => r.id);
  const posted = rows.filter((r) => r.status === "posted").map((r) => r.id);
  const approved = [...new Set(rows.filter((r) => r.pr && !r.pr.merged && r.pr.approvals && r.pr.approvals.length).map((r) => `${r.ticket}#${r.pr.number}`))];
  const watchersBad = (nq.data && nq.data.watchers || []).filter((w) => !w.ok).map((w) => w.name);
  const blocked = (nq.data && nq.data.cards || []).filter((c) => c.status === "blocked" || c.status === "triage").map((c) => c.id);
  const advisories = CTX.storage.get("showSecurity", false) ? (aq.data && aq.data.advisories || []).filter((a) => a.alert && !a.acknowledged).map((a) => a.id) : [];
  const watch = (key, ids, title, body) => useEffect12(() => {
    if (!q2.data) return;
    const seen = new Set(CTX.storage.get(key, []));
    const fresh = ids.filter((x) => !seen.has(x));
    if (fresh.length) CTX.os.notify({ title, body: body(fresh), activate: true, onActivate: () => host.navigate("/cockpit") });
    CTX.storage.set(key, ids);
  }, [ids.join(",")]);
  watch("seenEndorsed", endorsedIds, "Outbox: endorsed, waiting for you", (f) => f.join(", "));
  watch("seenPrNew", prNew, "PR comments ahead of the pipeline", (f) => f.map((k) => k.split(":")[0]).join(", "));
  watch("seenCiFail", ciFail, "CI failed", (f) => f.map((k) => k.split(":")[0]).join(", ") + " \u2014 the analyst is diagnosing");
  watch("seenAcks", acks, "Ticket done: your final ack", (f) => f.join(", "));
  watch("seenPosted", posted, "Pending review posted: check it on the forge, then publish", (f) => f.join(", "));
  watch("seenApproved", approved, "PR approved: merge when ready", (f) => f.join(", "));
  watch("seenReReq", reReq, "A PR you review is ready for re-review", (f) => f.map((k) => k.split(":")[0]).join(", "));
  watch("seenWatchers", watchersBad, "A watcher is failing", (f) => f.join(", "));
  watch("seenBlocked", blocked, "A lane needs your answer", (f) => `${f.length} blocked card(s) \u2014 answer in the Outbox`);
  watch("seenAdvisories", advisories, "Stack advisory: a component we run is vulnerable", (f) => f.join(", "));
  const open = q2.data && q2.data.counts ? (q2.data.counts.pending || 0) + (q2.data.counts.endorsed || 0) + (q2.data.counts.held || 0) + (q2.data.counts.returned || 0) : 0;
  const needs = endorsedIds.length + blocked.length + acks.length + ciFail.length + prNew.length + posted.length + approved.length + watchersBad.length + reReq.length + advisories.length;
  if (!q2.data) return null;
  return h("button", {
    type: "button",
    onClick: () => {
      haptic("tap");
      host.navigate("/cockpit");
    },
    className: "px-1.5 text-[0.6875rem]",
    title: `outbox: ${open} open \xB7 needs you: ${endorsedIds.length} to publish, ${blocked.length} questions, ${acks.length} acks, ${ciFail.length} CI failures, ${prNew.length} PRs with new comments, ${advisories.length} advisories`,
    style: { color: needs ? blocked.length || ciFail.length ? "var(--ui-warning, #c98a00)" : "var(--ui-success, #2a9d5c)" : "var(--ui-text-tertiary)" }
  }, needs ? `cockpit \xB7 ${needs} need you` : `cockpit \xB7 ${open} at the gate`);
}

// src/lib/overrides.js
var OVERRIDES = {
  // Hermes hides Appearance → Translucency on Linux, taking window opacity for a no-op there, but WSLg applies it: the
  // default intensity 29 leaves the window see-through, with no setting to turn it off.
  "opaque-window": {
    key: "hermes.desktop.translucency.v2",
    value: { mode: "clear", base: { intensity: 0 }, light: { intensity: 0 }, dark: { intensity: 0 } }
  }
};
var RELOADED = "cockpit.desktop-overrides.reloaded";
function applyOverrides(names, storage) {
  let changed = false;
  for (const name of names || []) {
    const entry = OVERRIDES[name];
    if (!entry) continue;
    const want = JSON.stringify(entry.value);
    try {
      if (storage.getItem(entry.key) === want) continue;
      storage.setItem(entry.key, want);
      changed = storage.getItem(entry.key) === want || changed;
    } catch (e) {
    }
  }
  return changed;
}
async function startOverrides(rest, win = window, tries = 5, waitMs = 1e4) {
  for (let attempt = 0; attempt < tries; attempt++) {
    try {
      const { overrides } = await rest("/desktop-overrides");
      if (!applyOverrides(overrides, win.localStorage)) return false;
      if (win.sessionStorage.getItem(RELOADED)) return false;
      win.sessionStorage.setItem(RELOADED, "1");
      win.location.reload();
      return true;
    } catch (e) {
      await new Promise((resolve) => setTimeout(resolve, waitMs));
    }
  }
  return false;
}

// src/index.js
var index_default = {
  id: "cockpit",
  name: "Cockpit",
  defaultEnabled: true,
  register(ctx) {
    setCTX(ctx);
    const style = document.createElement("style");
    style.setAttribute("data-plugin", "cockpit");
    style.textContent = CSS;
    document.head.appendChild(style);
    ctx.onDispose(() => style.remove());
    ctx.registerMany([
      { id: "page", area: ROUTES_AREA, data: { path: "/cockpit" }, render: () => jsx(OutboxPage, {}) },
      { id: "nav", area: SIDEBAR_NAV_AREA, order: 61, data: { path: "/cockpit", label: "Cockpit", codicon: "dashboard" } },
      { id: "chip", area: "statusBar.right", order: 120, render: () => jsx(Chip, {}) }
    ]);
    startOverrides((path) => ctx.rest(path)).catch(() => {
    });
  }
};
export {
  index_default as default
};
