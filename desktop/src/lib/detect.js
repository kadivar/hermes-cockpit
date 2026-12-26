// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later

// Which pack a pasted ticket belongs to. Both pages' forms use it (the dashboard's page too), so it imports nothing.
const TICKET = /[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+/
const WHOLE = new RegExp(`^${TICKET.source}$`)
const hostOf = (url) => { try { return new URL(url).host.toLowerCase() } catch { return '' } }

// the ticket a pasted key or tracker URL names: { key, host }; no key while the text is not one yet
export function readTicket(text) {
  const t = String(text || '').trim()
  if (!/^https?:\/\//i.test(t)) return { key: (WHOLE.exec(t.toUpperCase()) || [''])[0], host: '' }
  let path = ''
  try { const u = new URL(t); path = u.pathname + u.search } catch { return { key: '', host: '' } }
  return { key: (TICKET.exec(path.toUpperCase()) || [''])[0], host: hostOf(t) }
}

// the packs whose tracker a ticket belongs to: by the URL's host, and by the key's project where that does not settle
// it. `trackers`: [[pack, { project, tracker }]], what each pack's /repos says
export function packsNaming({ key, host }, trackers) {
  const sited = host ? trackers.filter(([, t]) => hostOf(t.tracker) === host) : []
  if (sited.length === 1) return [sited[0][0]]
  return (sited.length ? sited : trackers).filter(([, t]) => t.project && key.startsWith(`${String(t.project).toUpperCase()}-`)).map(([pack]) => pack)
}
