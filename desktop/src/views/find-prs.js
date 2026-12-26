// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState } from 'react'
import { host, useQuery, useQueryClient, h, sub, mono, stroke, btn } from '../lib/sdk.js'
import { usePack, packChip } from '../lib/pack.js'

// ---------- a ticket's Find PRs (the pack's forge.find_ticket_prs) ----------
// The open PRs of the forge's organisation that name the ticket in a title or a branch, someone else's included. Each is
// marked watched (it has a record) or new; the human ticks new ones and the watch follows them from its next pass.
// Without the key the route says enabled: false and nothing shows; the forge is asked only once the button is pressed.
const prsUrl = (ticket, look) => '/ticket-prs?ticket=' + encodeURIComponent(ticket) + (look ? '&look=true' : '')
export const findPrsOn = (data) => Boolean(data && data.enabled === true)
export const pickedPrs = (prs, picked) => (prs || []).filter((p) => !p.watched && picked[`${p.repo}#${p.number}`]).map((p) => ({ repo: p.repo, number: p.number, url: p.url }))

function Candidate({ p, picked, setPicked }) {
  const id = `${p.repo}#${p.number}`
  return h('label', { className: 'flex items-center gap-2' },
    p.watched ? h('span', { style: { minWidth: '4rem', color: 'var(--ui-success, #2a9d5c)' } }, 'watched')
      : h('span', { style: { minWidth: '4rem' } }, h('input', { type: 'checkbox', checked: Boolean(picked[id]), onChange: (e) => setPicked({ ...picked, [id]: e.target.checked }) }), ' new'),
    h('span', { style: mono }, id), h('span', { className: 'truncate' }, p.title),
    h('span', { style: sub }, [p.author, p.head_ref].filter(Boolean).join(' · ')))
}

export function FindPrs({ ticket, initialOpen = false }) {
  const [open, setOpen] = useState(initialOpen); const [picked, setPicked] = useState({}); const [busy, setBusy] = useState(false)
  const qc = useQueryClient()
  const { pack, post, rest, key } = usePack()
  const on = useQuery({ queryKey: key('cockpit', 'ticket-prs-on', ticket), queryFn: () => rest(prsUrl(ticket, false)), retry: 0 })
  const found = useQuery({ queryKey: key('cockpit', 'ticket-prs', ticket), queryFn: () => rest(prsUrl(ticket, true)), enabled: open && findPrsOn(on.data), retry: 0 })
  if (!findPrsOn(on.data)) return null
  const prs = (found.data && found.data.prs) || []
  const chosen = pickedPrs(prs, picked)
  const add = async () => {
    setBusy(true)
    try { const r = await post('/ticket-prs-add', { ticket, prs: chosen }); host.notify({ kind: 'success', title: 'PRs watched', message: `${(r.added || []).length} added, ${(r.kept || []).length} already watched` }); setPicked({}); qc.invalidateQueries({ queryKey: ['cockpit'] }) } catch (e) { host.notifyError(e, 'watching the PRs failed') } finally { setBusy(false) }
  }
  return h('div', { className: 'flex flex-col gap-1 text-xs' },
    h('div', null, btn('Find PRs', () => setOpen(!open), { title: 'the open PRs of the organisation whose title or branch names this ticket, to watch' }), ...(pack ? [' ', packChip(pack)] : [])),
    open ? h('div', { className: 'flex flex-col gap-1 rounded border p-2', style: { borderColor: stroke } },
      found.isLoading ? h('div', { style: sub }, 'asking the forge') : null,
      found.error ? h('div', { style: { color: 'var(--ui-danger, #d33)' } }, String(found.error.message || found.error)) : null,
      !found.isLoading && !found.error && !prs.length ? h('div', { style: sub }, 'no open PR names this ticket') : null,
      ...prs.map((p) => h(Candidate, { key: `${p.repo}#${p.number}`, p, picked, setPicked })),
      prs.some((p) => !p.watched) ? h('div', { className: 'flex gap-1.5' },
        h('button', { type: 'button', disabled: busy || !chosen.length, onClick: add, className: 'rounded px-2.5 py-0.5 text-xs font-medium disabled:opacity-40', style: { background: 'var(--ui-accent)', color: '#fff' } }, busy ? 'working' : `Watch ${chosen.length}`),
        btn('Cancel', () => { setPicked({}); setOpen(false) })) : null) : null)
}
