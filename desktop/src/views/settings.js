// The Settings page: the seats of every flow and the budget that stops new kickoffs (cockpitlib.settings, hermes/watch/settings.json).
// Everything reads from here: the capacity pills and the kickoff refusal, the lane choosers, cockpit setup apply for the profiles.
import { useState } from 'react'
import { host, useQuery, useQueryClient, CTX, h, sub, mono, stroke, btn, post } from '../lib/sdk.js'

const SEATS = [['slots', 'Agent slots', 'a worker and a tester per slot (the slot stacks exist for three)'], ['intake', 'Intake seats', 'Dev kickoffs: intake reproduces and proposes'], ['reviewer', 'Reviewer seats', 'Review and Bump'], ['analyst', 'Analyst seats', 'Question']]
const num = (v) => (v === '' || v == null ? '' : Number(v))
function Settings() {
  const q = useQuery({ queryKey: ['cockpit', 'settings'], queryFn: () => CTX.rest('/settings'), refetchInterval: (d) => (d && d.apply && d.apply.running ? 2000 : 20000), retry: 1 })
  const qc = useQueryClient(); const [edit, setForm] = useState(null); const [busy, setBusy] = useState(false)   // edit: the unsaved form, null = what is saved
  if (q.error) return h('div', { className: 'p-3 text-xs', style: { color: 'var(--ui-danger, #d33)' } }, String(q.error.message || q.error))
  if (q.isLoading || !q.data) return h('div', { className: 'p-3 text-xs', style: sub }, 'loading')
  const d = q.data; const b = d.budget || {}; const lim = d.limits || {}; const form = edit || d.settings
  const set = (path, v) => { const f = structuredClone(form); const [a, k] = path.split('.'); if (k) f[a][k] = v; else f[a] = v; setForm(f) }
  const act = async (path, body, title) => { setBusy(true); try { const r = await post(path, body); host.notify({ kind: 'success', title, message: r.out }); qc.invalidateQueries({ queryKey: ['cockpit'] }) } catch (e) { host.notifyError(e, title + ' failed') } finally { setBusy(false) } }
  const field = (path, value, props = {}) => h('input', { type: 'number', value: value ?? '', onChange: (e) => set(path, num(e.target.value)), className: 'w-20 rounded border bg-transparent px-1.5 py-0.5 text-right', style: { borderColor: stroke, fontVariantNumeric: 'tabular-nums' }, ...props })
  const row = (label, hint, input) => h('div', { className: 'grid items-center gap-3 py-1', style: { gridTemplateColumns: '11rem 6rem 1fr' } }, h('div', { className: 'font-medium' }, label), input, h('div', { style: sub }, hint))
  const box = (title, ...kids) => h('div', { className: 'flex flex-col gap-1 rounded border px-3 py-2', style: { borderColor: stroke } }, h('div', { className: 'cockpit-head mb-1' }, title), ...kids)
  const bar = (pct, cap) => h('div', { className: 'h-2 rounded', style: { background: 'rgba(127,127,127,.18)' } }, h('div', { className: 'h-2 rounded', style: { width: Math.min(100, pct) + '%', background: pct >= (cap || 100) ? 'var(--ui-danger, #d33)' : pct >= (cap || 100) * 0.8 ? 'var(--ui-warning, #c98a00)' : 'var(--ui-success, #2a9d5c)' } }))
  const monthPct = b.cap_usd ? (100 * b.month_usd) / b.cap_usd : 0; const w = b.window
  const dirty = JSON.stringify(form) !== JSON.stringify(d.settings)
  return h('div', { className: 'flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-3 text-xs' },
    b.over ? h('div', { className: 'rounded border px-3 py-2', style: { borderColor: 'var(--ui-danger, #d33)', color: 'var(--ui-danger, #d33)' } }, `Over budget: no new kickoff starts — ${b.why}`) : null,
    box('Seats per flow (the capacity pills count them; anything queued is a taken seat)',
      ...SEATS.map(([k, label, hint]) => row(label, `${hint} · ${(lim[k] || [1, 5]).join('–')}`, field(`seats.${k}`, form.seats[k], { min: (lim[k] || [1])[0], max: (lim[k] || [1, 5])[1], step: 1 })))),
    box('Budget (stops new kickoffs; the lanes already running finish)',
      row('Monthly cap, $', `the Hermes stack's list-price estimate this month (the Usage page): ≈$${(b.month_usd || 0).toFixed(2)}${b.cap_usd ? ` of $${b.cap_usd.toFixed(2)}` : ' · 0 = no cap'}`, field('budget.monthly_usd', form.budget.monthly_usd, { min: 0, step: 10 })),
      b.cap_usd ? bar(monthPct, 100) : null,
      row('Plan window ceiling, %', w ? `the fullest provider plan window: ${w.name} ${w.used}% used, resets in ${w.resets_in}` : 'the provider plan windows (hermes usage) could not be read', field('budget.plan_window_max_pct', form.budget.plan_window_max_pct, { min: 1, max: 100, step: 5 })),
      w ? bar(w.used, form.budget.plan_window_max_pct) : null,
      (b.ignored || []).length ? h('div', { style: sub }, `not counted: ${b.ignored.join(', ')} — no Hermes lane runs that model (the lanes run ${(b.families || []).join(', ') || '…'})`) : null),
    box('Your Chrome', row('Lend it for, hours', 'how long a ticket keeps your Chrome when you tick "use my Chrome" on a kickoff; screen recordings stay yours (/test run record outside Hermes)', field('shared_chrome_hours', form.shared_chrome_hours, { min: 0.25, max: 24, step: 0.5 }))),
    h('div', { className: 'flex items-center gap-2' },
      h('button', { type: 'button', disabled: busy || !dirty, onClick: () => act('/settings', { settings: form }, 'settings').then(() => setForm(null)), className: 'rounded px-3 py-1 text-xs font-medium disabled:opacity-40', style: { background: 'var(--ui-accent)', color: '#fff' } }, 'Save'),
      dirty ? btn('Discard', () => setForm(null)) : null,
      d.missing_lanes && d.missing_lanes.length ? h('span', { className: 'flex items-center gap-2' }, h('span', { style: { color: 'var(--ui-warning, #c98a00)' } }, `no profile yet for ${d.missing_lanes.join(', ')}`),
        btn(d.apply.running ? 'Applying…' : 'Apply profiles', () => act('/settings-apply', {}, 'cockpit setup apply'), { disabled: busy || d.apply.running, title: 'cockpit setup apply: creates the lanes the seats ask for (about a minute)' })) : null,
      d.apply.running ? h('span', { style: sub }, 'cockpit setup apply running…') : null),
    d.apply.log ? h('details', null, h('summary', { className: 'cursor-pointer', style: sub }, `last apply${d.apply.rc != null ? ` (exit ${d.apply.rc})` : ''}`), h('pre', { className: 'whitespace-pre-wrap', style: mono }, d.apply.log)) : null,
    h('div', { style: sub }, `Stored in ${d.path || 'hermes/watch/settings.json'}. A seat taken away keeps its profile; nothing gives it cards.`))
}

export { Settings }
