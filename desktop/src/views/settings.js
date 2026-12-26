// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later

// The Settings page: the seats of every flow and the budget that stops new kickoffs (cockpitlib.settings, hermes/watch/settings.json).
// Everything reads from here: the capacity pills and the kickoff refusal, the lane choosers, cockpit setup apply for the profiles.
// Then the daily pass over stale worktrees (cockpitlib.cleanup, worktree_gc: off by default; Preview and Run now run it by hand).
// Below them: the plugin against its own repository (cockpitlib.self_update): what is installed, whether the repository is ahead, Update.
import { useState } from 'react'
import { host, useQuery, useQueryClient, CTX, h, sub, mono, stroke, btn, ago, postShared, selectBox } from '../lib/sdk.js'
import { InPack, usePack, usePacks, useSelected, scopeOf } from '../lib/pack.js'
import { copyBtn } from '../lib/secret.js'

const SEATS = [['slots', 'Agent slots', 'a worker and a tester per slot (each needs a slot stack of its pack)'], ['intake', 'Intake seats', 'Dev kickoffs: intake reproduces and proposes'], ['reviewer', 'Reviewer seats', 'Review and Bump'], ['analyst', 'Analyst seats', 'Question']]
const num = (v) => (v === '' || v == null ? '' : Number(v))
const box = (title, ...kids) => h('div', { className: 'flex flex-col gap-1 rounded border px-3 py-2', style: { borderColor: stroke } }, h('div', { className: 'cockpit-head mb-1' }, title), ...kids)

// the plugin's own update: installed commit, the last check against origin, Check now / Update now; the gateway restarts by itself,
// the Desktop needs its own restart when the UI changed (the dashboard-restart row in the Inbox says so too)
function PluginUpdate() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['cockpit', 'update'], queryFn: () => CTX.rest('/update'), refetchInterval: 60000, retry: 0 })
  const [busy, setBusy] = useState(''); const [last, setLast] = useState(null)
  const act = async (key, path, title) => {
    setBusy(key)
    try { const r = await postShared(path, {}); if (key === 'apply') setLast(r); host.notify({ kind: 'success', title, message: r.out || (r.remote && r.remote.behind ? `${r.remote.behind} commit(s) behind` : 'up to date') }); qc.invalidateQueries({ queryKey: ['cockpit'] }) }
    catch (e) { host.notifyError(e, title + ' failed') } finally { setBusy('') }
  }
  if (q.error) return box('Plugin update', h('div', { style: { color: 'var(--ui-danger, #d33)' } }, String(q.error.message || q.error)))
  const d = q.data || {}; const i = d.installed || {}; const r = d.remote || {}
  const behind = r.behind == null ? null : Number(r.behind)
  const state = d.error ? ['not a git checkout', 'var(--ui-warning, #c98a00)'] : d.dirty ? ['local edits in the checkout: update refused until they are committed or stashed', 'var(--ui-warning, #c98a00)']
    : behind == null ? [r.error ? `last check failed: ${r.error}` : 'not checked yet', sub.color] : behind > 0 ? [`${behind} commit(s) behind origin/${r.branch || i.branch || ''} (${r.short || ''})`, 'var(--ui-accent)'] : ['up to date', 'var(--ui-success, #2a9d5c)']
  return box('Plugin update (this cockpit against its repository)',
    h('div', { className: 'grid items-center gap-x-3 gap-y-1', style: { gridTemplateColumns: '7rem 1fr' } },
      h('span', { style: sub }, 'installed'), h('span', null, h('span', { style: mono }, i.short || '?'), i.subject ? ` · ${i.subject}` : '', i.date ? h('span', { style: sub }, ` · ${ago(i.date)} ago`) : null),
      h('span', { style: sub }, 'installed from'), h('span', null,
        h('span', { className: 'rounded border px-1.5 py-0.5', style: { ...mono, borderColor: stroke }, title: 'the branch this checkout follows; an update moves to its head' }, i.follows || 'no branch followed'),
        i.branch && i.follows && !i.follows.endsWith('/' + i.branch) ? h('span', { style: sub }, ` · local branch ${i.branch}`) : null),
      h('span', { style: sub }, 'repository'), h('span', { style: { color: state[1] } }, state[0], r.checked_at ? h('span', { style: sub }, ` · checked ${ago(new Date(r.checked_at * 1000).toISOString())} ago`) : null),
      d.desktop_stale ? h('span', { style: sub }, 'Desktop') : null, d.desktop_stale ? h('span', { style: { color: 'var(--ui-warning, #c98a00)' } }, d.desktop_stale) : null),
    h('div', { className: 'flex items-center gap-2 pt-1' },
      btn(busy === 'check' ? 'Checking…' : 'Check now', () => act('check', '/update-check', 'update check'), { disabled: Boolean(busy), title: 'git fetch origin and count the commits the checkout is behind (housekeeping does this hourly)' }),
      h('button', { type: 'button', disabled: Boolean(busy) || d.dirty || Boolean(d.error) || !behind, onClick: () => act('apply', '/update-apply', 'cockpit update'), className: 'rounded px-3 py-1 text-xs font-medium disabled:opacity-40', style: { background: 'var(--ui-accent)', color: '#fff' },
        title: 'fast-forward to origin, refresh the kernel dependencies when they changed, drop stale bytecode, bump the Desktop bundle time, record the revision with Hermes, restart the gateway (it drains running jobs first)' }, busy === 'apply' ? 'Updating…' : 'Update now'),
      h('span', { style: sub }, 'after an update: the gateway restarts by itself; the rest is one line for your shell, shown here once the update ran')),
    last ? h('div', { className: 'flex flex-col gap-0.5 pt-1' }, h('div', { style: { color: 'var(--ui-success, #2a9d5c)' } }, last.out),
      ...(last.commits || []).map((line) => h('div', { key: line, style: { ...mono, ...sub } }, line)),
      last.hermes_record ? h('div', { style: sub }, `Hermes's install record: ${last.hermes_record}`) : null,
      h(NextLine, { next: last.next })) : null)
}

// what is left to the human after an update, as the backend resolved it for this machine (the launcher's real path, the
// seats re-rendered, doctor, the Desktop when the UI changed): one line to copy into a shell, and the steps it holds
export function NextLine({ next }) {
  const steps = (next && next.steps) || []
  if (!steps.length) return null
  return h('div', { className: 'flex flex-col gap-1 pt-1', 'data-next-line': '1' },
    h('div', { className: 'font-medium' }, 'Now run, in your shell:'),
    h('div', { className: 'flex items-start gap-2' },
      h('code', { className: 'rounded px-1.5 py-0.5 whitespace-pre-wrap break-all', style: { ...mono, background: 'rgba(127,127,127,.12)' } }, next.line),
      copyBtn(next.line, 'the line to run after the update')),
    h('div', { style: sub }, steps.map((s) => s.what).join(' → ')))
}

const field = (value, onValue, props = {}) => h('input', { type: 'number', value: value ?? '', onChange: (e) => onValue(num(e.target.value)), className: 'w-20 rounded border bg-transparent px-1.5 py-0.5 text-right', style: { borderColor: stroke, fontVariantNumeric: 'tabular-nums' }, ...props })
const row = (label, hint, input) => h('div', { className: 'grid items-center gap-3 py-1', style: { gridTemplateColumns: '11rem 6rem 1fr' } }, h('div', { className: 'font-medium' }, label), input, h('div', { style: sub }, hint))
const bar = (pct, cap) => h('div', { className: 'h-2 rounded', style: { background: 'rgba(127,127,127,.18)' } }, h('div', { className: 'h-2 rounded', style: { width: Math.min(100, pct) + '%', background: pct >= (cap || 100) ? 'var(--ui-danger, #d33)' : pct >= (cap || 100) * 0.8 ? 'var(--ui-warning, #c98a00)' : 'var(--ui-success, #2a9d5c)' } }))
const part = (title, extra) => h('div', { className: 'flex items-center gap-2 pt-1 text-sm font-medium' }, title, extra || null)
const saveButton = (disabled, onClick, label = 'Save') => h('button', { type: 'button', disabled, onClick, className: 'rounded px-3 py-1 text-xs font-medium disabled:opacity-40', style: { background: 'var(--ui-accent)', color: '#fff' } }, label)

// what a pack keeps for itself besides its worktree pass: its share of the machine's seats, and what its file says of
// notifications and of the fence, shown and not edited here
function PackShare({ own, caps, totals, setCap }) {
  const listed = Object.entries(own.egress || {})
  return [
    box(`Seats of ${own.name} (empty: as many as the machine has; 0: the pack starts nothing of that kind)`,
      ...SEATS.map(([k, label]) => row(label, `${(own.seats || {})[k] ?? totals[k]} now, of the machine's ${totals[k]}`, field(caps[k], (v) => setCap(k, v), { min: 0, max: 8, step: 1, 'data-seats-max': k })))),
    box('Notifications and egress fence (from the pack file)',
      h('div', { 'data-pack-notify': '1' }, h('span', { style: sub }, 'notifies on: '), (own.notify || []).join(', ') || 'nothing'),
      ...(listed.length ? listed.map(([key, values]) => h('div', { key }, h('span', { style: sub }, `${key.replace(/_/g, ' ')}: `), h('span', { style: mono }, (values || []).join(', ')))) : [h('div', { key: 'none', style: sub }, 'no egress list of its own')]))]
}

// Which plugin runs for which pack: a row per plugin that reads a pack, a box per pack (cockpitlib.plugin_switch). What
// is listed is what is installed or named by a pack, nothing here. Clearing a box asks first when the plugin has tickets.
function PluginMatrix() {
  const qc = useQueryClient(); const [busy, setBusy] = useState(false); const [ask, setAsk] = useState(null)
  const q = useQuery({ queryKey: ['cockpit', 'plugin-switches'], queryFn: () => CTX.rest('/plugin-switches'), refetchInterval: 60000, retry: 1 })
  const { packs = [], plugins = [], unread = {} } = q.data || {}
  const flip = async (plugin, pack, on) => {
    setBusy(true); setAsk(null)
    try { const r = await scopeOf(pack).post('/plugin-switch', { plugin, on }); host.notify({ kind: 'success', title: 'plugins', message: r.out }) }
    catch (e) { host.notifyError(e, `${plugin}: not changed`) } finally { setBusy(false); qc.invalidateQueries({ queryKey: ['cockpit'] }) }
  }
  const press = (plugin, pack, cell) => (cell.on && cell.tickets.length ? setAsk({ plugin, pack, tickets: cell.tickets }) : flip(plugin, pack, !cell.on))
  const cellOf = (row, pack) => {
    const cell = row.packs[pack]
    if (!cell) return h('span', { key: pack, style: sub, title: unread[pack] || '' }, '–')
    const why = cell.on ? '' : cell.why
    return h('label', { key: pack, className: 'flex items-center gap-1.5', title: why || (cell.tickets.length ? `works on ${cell.tickets.join(', ')}` : '') },
      h('input', { type: 'checkbox', checked: cell.on, disabled: busy || Boolean(why), 'data-plugin-switch': `${row.plugin}/${pack}`, 'aria-label': `${row.plugin} for ${pack}`, onChange: () => press(row.plugin, pack, cell) }),
      why ? h('span', { style: sub }, why) : cell.tickets.length ? h('span', { style: sub }, `${cell.tickets.length} ticket(s)`) : null)
  }
  return box('Plugins (which pack each one works for)',
    q.error ? h('div', { style: { color: 'var(--ui-danger, #d33)' } }, String(q.error.message || q.error))
      : !plugins.length ? h('div', { style: sub }, q.data ? 'No plugin beside cockpit reads a pack.' : 'loading')
      : h('div', { className: 'grid items-center gap-x-4 gap-y-1.5', style: { gridTemplateColumns: `11rem repeat(${packs.length}, minmax(6rem, 1fr))` } },
        h('span', { style: sub }, 'plugin'), ...packs.map((p) => h('span', { key: p, className: 'font-medium' }, p)),
        ...plugins.flatMap((row) => [h('span', { key: `${row.plugin}/`, className: 'font-medium' }, row.plugin), ...packs.map((p) => cellOf(row, p))])),
    ask ? h('div', { 'data-plugin-off-ask': '1', className: 'flex flex-wrap items-center gap-2 rounded border px-2 py-1', style: { borderColor: 'var(--ui-warning, #c98a00)' } },
      h('span', null, `${ask.plugin} works on ${ask.tickets.join(', ')} in ${ask.pack}. Switched off, nothing moves them on: cards that run finish, and cockpit follows the tickets itself within the hour.`),
      btn('Switch it off', () => flip(ask.plugin, ask.pack, false), { danger: true }), btn('Keep it on', () => setAsk(null))) : null,
    h('div', { style: sub }, 'A plugin that is on without settings in the pack file works by its own defaults.'))
}

// with several packs the page is two: what is the installation's (read through the default pack while all are selected),
// and what is the selected pack's own
function Settings() {
  const { def, errors, packs } = usePacks(); const selected = useSelected()
  const readable = [selected, def, ...packs].find((p) => p && !errors[p]) || def
  return h(InPack, { pack: selected || readable }, h(SettingsBody, {}))
}
function SettingsBody() {
  const selected = useSelected()
  const { pack, post, rest, key } = usePack(); const { settled } = usePacks()
  const q = useQuery({ queryKey: key('cockpit', 'settings'), queryFn: () => rest('/settings'), refetchInterval: (d) => (d && d.apply && d.apply.running ? 2000 : 20000), retry: 1, enabled: settled })
  const qc = useQueryClient(); const [edit, setForm] = useState(null); const [busy, setBusy] = useState(false)   // edit: the unsaved form, null = what is saved
  const [gc, setGc] = useState(null)   // the lines of the last Preview / Run now of the worktree pass, this visit
  const [held, setHeld] = useState(null)   // several packs: the unsaved part of the chosen pack
  const [install, setInstall] = useState({})   // several packs: the unsaved default pack and Desktop fixes
  if (q.error) return h('div', { className: 'p-3 text-xs', style: { color: 'var(--ui-danger, #d33)' } }, String(q.error.message || q.error))
  if (q.isLoading || !q.data) return h('div', { className: 'p-3 text-xs', style: sub }, 'loading')
  const d = q.data; const b = d.budget || {}; const lim = d.limits || {}; const form = edit || d.settings
  const inst = d.installation; const share = d.pack_settings || {}
  const own = held && held.pack === pack ? held : null; const gcOut = gc && gc.pack === pack ? gc.lines : null
  const set = (path, v) => { const f = structuredClone(form); const [a, k] = path.split('.'); if (k) f[a][k] = v; else f[a] = v; setForm(f) }
  const act = async (path, body, title) => { setBusy(true); try { const r = await post(path, body); host.notify({ kind: 'success', title, message: r.out }); qc.invalidateQueries({ queryKey: ['cockpit'] }) } catch (e) { host.notifyError(e, title + ' failed') } finally { setBusy(false) } }
  const input = (path, value, props) => field(value, (v) => set(path, v), props)
  const monthPct = b.cap_usd ? (100 * b.month_usd) / b.cap_usd : 0; const w = b.window
  const dirty = JSON.stringify(form) !== JSON.stringify(d.settings) || Object.keys(install).length > 0
  const gl = (d.worktree_gc || {}).last || {}
  const gcForm = (inst ? own && own.gc : form.worktree_gc) || d.settings.worktree_gc || { enabled: false, days: 14 }
  const setGcForm = (k, v) => (inst ? setHeld({ ...(own || { pack }), gc: { ...gcForm, [k]: v } }) : set(`worktree_gc.${k}`, v))
  const gcRun = async (dry) => { setBusy(true); try { const r = await post('/worktree-gc', { dry_run: dry, days: gcForm.days }); setGc({ pack, lines: r.lines || [] }); host.notify({ kind: 'success', title: dry ? 'worktree gc preview' : 'worktree gc', message: r.out }); qc.invalidateQueries({ queryKey: ['cockpit'] }) } catch (e) { host.notifyError(e,
    'worktree gc failed') } finally { setBusy(false) } }
  const worktrees = box('Worktrees (a daily pass removes the ticket folders under wt/ nothing touched for a while; off by default)',
    row('Remove stale worktrees', 'a folder goes only when nothing under it was touched, no slot or open card holds the ticket, no process runs inside it, every checkout is clean and its commits are on a remote; branches stay',
      h('input', { type: 'checkbox', checked: Boolean(gcForm.enabled), onChange: (e) => setGcForm('enabled', e.target.checked), className: 'justify-self-start', 'data-worktree-gc': '1' })),
    row('Untouched for, days', `the age a folder must have before it goes · ${((lim.worktree_gc_days) || [1, 365]).join('–')}`, field(gcForm.days, (v) => setGcForm('days', v), { min: (lim.worktree_gc_days || [1])[0], max: (lim.worktree_gc_days || [1, 365])[1], step: 1 })),
    h('div', { className: 'flex items-center gap-2 pt-1' },
      btn('Preview', () => gcRun(true), { disabled: busy, title: 'list what a pass would remove now, with the reason every other folder stays (cockpit worktree gc --dry-run)' }),
      btn('Run now', () => gcRun(false), { disabled: busy, title: 'one pass now, whatever the switch says (cockpit worktree gc)' }),
      h('span', { style: sub }, gl.ran_at ? `last pass ${ago(new Date(gl.ran_at * 1000).toISOString())} ago: ${gl.summary || ''}` : 'no automatic pass yet')),
    gcOut ? h('pre', { className: 'whitespace-pre-wrap pt-1', style: { ...mono, ...sub } }, gcOut.join('\n')) : null)
  const reset = () => { setForm(null); setInstall({}) }
  const save = () => act('/settings', inst ? { scope: 'installation', settings: form, ...install } : { settings: form }, 'settings').then(reset)
  const fixes = install.desktop_overrides || (inst && inst.desktop_overrides) || []
  const caps = { ...share.seats_max, ...(own && own.caps) }
  const savePack = () => act('/settings', { scope: 'pack', worktree_gc: gcForm, ...(own && own.caps ? { seats_max: Object.fromEntries(Object.entries(own.caps).map(([k, v]) => [k, v === '' ? null : v])) } : {}) }, 'pack settings').then(() => setHeld(null))
  return h('div', { className: 'flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-3 text-xs' },
    ...(inst && inst.warning ? [h('div', { 'data-default-warning': '1', className: 'rounded border px-3 py-2', style: { borderColor: 'var(--ui-warning, #c98a00)', color: 'var(--ui-warning, #c98a00)' } }, inst.warning)] : []),
    b.over ? h('div', { className: 'rounded border px-3 py-2', style: { borderColor: 'var(--ui-danger, #d33)', color: 'var(--ui-danger, #d33)' } }, `Over budget: no new kickoff starts — ${b.why}`) : null,
    ...(inst ? [part('Installation (all packs)'),
      box('Default pack', row('Default pack', 'where a command or a form with no pack named goes',
        selectBox(install.default_pack || inst.default_pack, (v) => setInstall({ ...install, default_pack: v }), inst.packs.map((p) => [p, p]), { 'aria-label': 'Default pack' })))] : []),
    box(inst ? 'Machine total of seats (what all packs may work at once; each pack has its own number under it)' : 'Seats per flow (the capacity pills count them; anything queued is a taken seat)',
      ...SEATS.map(([k, label, hint]) => row(label, `${hint} · ${(lim[k] || [1, 5]).join('–')}`, input(`seats.${k}`, form.seats[k], { min: (lim[k] || [1])[0], max: (lim[k] || [1, 5])[1], step: 1 })))),
    box('Budget (stops new kickoffs; the lanes already running finish)',
      row('Monthly cap, $', `the Hermes stack's list-price estimate this month (the Usage page): ≈$${(b.month_usd || 0).toFixed(2)}${b.cap_usd ? ` of $${b.cap_usd.toFixed(2)}` : ' · 0 = no cap'}`, input('budget.monthly_usd', form.budget.monthly_usd, { min: 0, step: 10 })),
      b.cap_usd ? bar(monthPct, 100) : null,
      row('Plan window ceiling, %', w ? `the fullest provider plan window: ${w.name} ${w.used}% used, resets in ${w.resets_in}` : (b.unmetered || []).length && !b.error ? `no plan windows: Hermes reads none for ${b.unmetered.join(', ')} (not metered)` : 'the provider plan windows (hermes usage) could not be read',
        input('budget.plan_window_max_pct', form.budget.plan_window_max_pct, { min: 1, max: 100, step: 5 })),
      w ? bar(w.used, form.budget.plan_window_max_pct) : null,
      (b.ignored || []).length ? h('div', { style: sub }, `not counted: ${b.ignored.join(', ')} — no Hermes lane runs that model (the lanes run ${(b.families || []).join(', ') || '…'})`) : null),
    box('External browser', row('Lend it for, hours', 'how long a test kickoff keeps the external browser (your Chrome) when you tick it on the kickoff; only that test uses it, and its failure videos come from cockpit record', input('shared_chrome_hours', form.shared_chrome_hours, { min: 0.25, max: 24, step: 0.5 }))),
    ...(inst ? [box('Desktop appearance',
      ...(inst.desktop_choices || []).map((name) => h('label', { key: name, className: 'flex items-center gap-2' },
        h('input', { type: 'checkbox', checked: fixes.includes(name), 'data-desktop-fix': name, onChange: (e) => setInstall({ ...install, desktop_overrides: e.target.checked ? [...fixes, name] : fixes.filter((x) => x !== name) }) }), name)))] : [worktrees]),
    h('div', { className: 'flex items-center gap-2' },
      saveButton(busy || !dirty, save),
      dirty ? btn('Discard', reset) : null,
      d.missing_lanes && d.missing_lanes.length ? h('span', { className: 'flex items-center gap-2' }, h('span', { style: { color: 'var(--ui-warning, #c98a00)' } }, `no profile yet for ${d.missing_lanes.join(', ')}`),
        btn(d.apply.running ? 'Applying…' : 'Apply profiles', () => act('/settings-apply', inst ? { scope: 'installation' } : {}, 'cockpit setup apply'), { disabled: busy || d.apply.running, title: 'cockpit setup apply: creates the lanes the seats ask for (about a minute)' })) : null,
      d.apply.running ? h('span', { style: sub }, 'cockpit setup apply running…') : null),
    d.apply.log ? h('details', null, h('summary', { className: 'cursor-pointer', style: sub }, `last apply${d.apply.rc != null ? ` (exit ${d.apply.rc})` : ''}`), h('pre', { className: 'whitespace-pre-wrap', style: mono }, d.apply.log)) : null,
    h('div', { style: sub }, `Stored in ${d.path || 'hermes/watch/settings.json'}. A seat taken away keeps its profile; nothing gives it cards.`),
    h(PluginMatrix),
    h(PluginUpdate),
    ...(inst && !selected ? [h('div', { 'data-pack-hint': '1', style: sub }, 'Choose a pack in the toolbar for its own seats and worktree pass.')] : []),
    ...(inst && selected ? [part(`Pack ${pack}`), worktrees,
      ...PackShare({ own: { ...share, name: pack }, caps, totals: d.settings.seats, setCap: (k, v) => setHeld({ ...(own || { pack }), caps: { ...(own && own.caps), [k]: v } }) }),
      h('div', { className: 'flex items-center gap-2' }, saveButton(busy || !own, savePack, `Save ${pack}`), own ? btn('Discard', () => setHeld(null)) : null)] : []))
}

export { Settings }
