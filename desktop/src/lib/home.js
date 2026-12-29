// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later

/**
 * Which gateway this page talks to.
 *
 * WHY THIS EXISTS. Hermes Desktop sends a plugin's `ctx.rest` calls to the agent of the chat that has the focus, on that
 * chat's gateway (its ENGINEERING.md, "Plugin scoping"; before Hermes 1.0.3 it was the window's own connection). That suits
 * a plugin that belongs to a chat. This page looks after one installation: with the chat of an agent that lacks the plugin
 * it answered "404: Plugin not found", and with the chat of an agent that has it, the page could show and change that
 * agent's records without saying so.
 *
 * WHAT WAS DECIDED
 * 1. Every request names the gateway's own profile (`?profile=current`). Hermes keeps a profile that a path already names,
 *    so another agent's chat on the same gateway changes nothing here. The exception is a Hermes set up to run a backend
 *    per agent: there "current" is that agent.
 * 2. The page has one home gateway, kept between starts: the first that answered a read, or the one picked on the page.
 *    Not the Desktop's primary connection, which may well be a gateway without the plugin. Once it has one, a call is sent
 *    only when it is known to go there; in doubt it is refused. The page then says so and offers to open a chat at home,
 *    and the way back. That is a button and not automatic, because it changes the chat a person has open.
 * 3. Not done: installing the plugin on every gateway (each copy has records of its own, and two would run the same work),
 *    and calling the Desktop's internal bridge (undocumented, and it goes around the limits Hermes sets for plugins).
 *
 * WHEN IT CAN GO. Hermes has an open request to let one call name its connection and profile, `ctx.rest(path, { scope })`:
 * https://github.com/NousResearch/hermes-agent/pull/168859. A Hermes that has it says `ctx.restFeatures.scope`; once a home
 * is known every call then goes there whatever chat is open, and the switch is not offered. When that is the oldest Hermes
 * this plugin supports, the part about the open chat can be deleted: `here`, `away`, `goHome` and `goBack`.
 */
import { useEffect, useRef, useState } from 'react'
import { h, stroke, host, haptic, useQueryClient } from './sdk.js'

const HOME = 'homeGateway'
const NOT_HERE = /\b404\b.*Plugin not found/i
const LIST_WAIT_MS = 3000
const LIST_AGAIN_MS = 10000
const UNKNOWN = '?'
// `read`: the Desktop's list of gateways has been read. `picks`: how often one was picked, which makes the page a new one
const fresh = () => ({ ctx: null, list: [], read: false, asked: 0, reading: null, missing: '', back: null, picks: 0 })
let now = fresh()
const listeners = new Set()
const changed = () => { for (const tell of [...listeners]) tell() }

const valueOf = (name) => { const atom = host.state && host.state[name]; return atom && typeof atom.get === 'function' ? atom.get() : null }
// a Hermes that sends calls to the focused chat's agent; `gatewayProfile` came with that change
const followsChat = () => Boolean(host.state && host.state.gatewayProfile)
// the gateway Hermes sends this plugin's calls to, '' when the Desktop does not say
const here = () => (followsChat() && (valueOf('focusedSessionOwner') || {}).connectionId)
  || (typeof host.activeConnectionId === 'function' && host.activeConnectionId()) || valueOf('connectionId') || ''
const listed = (id) => now.list.find((c) => c.id === id)
const label = (id) => (listed(id) || {}).label || id
const whereabouts = (at) => (at === UNKNOWN ? 'The Desktop does not say yet which gateway it is connected to' : `${followsChat() ? 'The open chat is on' : 'This window is connected to'} ${label(at)}`)
// '' until one is known: calls then go where Hermes sends them, and the first to answer a read is home
const home = () => (now.ctx && typeof host.connections === 'function' ? now.ctx.storage.get(HOME, '') : '')
// home was taken out of the Desktop's list. Nothing is sent in its place: the person says which gateway it is now
const gone = () => Boolean(now.read && home() && !listed(home()))
const pins = () => Boolean(now.ctx && now.ctx.restFeatures && now.ctx.restFeatures.scope)
const away = () => (!pins() && home() && here() !== home() ? here() || UNKNOWN : '')

function readList() {
  if (typeof host.connections !== 'function') return null
  now.asked = Date.now()
  const mine = now
  const answer = Promise.resolve().then(() => host.connections()).then((list) => { if (Array.isArray(list)) { mine.list = list; mine.read = true } }, () => {})
  // a Desktop that never answers must not hold the page back
  const reading = Promise.race([answer, new Promise((done) => setTimeout(done, LIST_WAIT_MS))]).then(() => { if (mine.reading === reading) mine.reading = null; changed() })
  answer.then(changed)
  return reading
}

const settle = (id) => { now.ctx.storage.set(HOME, id); now.missing = ''; changed() }
const own = (path) => `${path}${path.includes('?') ? '&' : '?'}profile=current`
const reads = (options) => !options || !options.method || options.method === 'GET'

async function send(path, options) {
  // not waited for: what the Desktop answers counts from the next call on
  if ((!now.read || gone()) && Date.now() - now.asked > LIST_AGAIN_MS) readList()
  if (gone()) throw new Error(`not sent: this page's gateway, ${home()}, is no longer in the Desktop's list`)
  if (away()) throw new Error(`not sent: ${whereabouts(away())}, and this page works on ${label(home())}`)
  const asker = home() || here()
  try {
    const answer = await (pins() && home() ? now.ctx.rest(own(path), { ...options, scope: { connectionId: home(), profile: 'default' } })
      : options ? now.ctx.rest(own(path), options) : now.ctx.rest(own(path)))
    if (!home() && reads(options) && listed(asker)) settle(asker)
    if (now.missing && now.missing === asker) { now.missing = ''; changed() }
    // the page got another home while this was on its way: these are not its records
    if (reads(options) && home() && asker !== home()) throw new Error(`not used: ${label(asker)} answered, and this page works on ${label(home())}`)
    return answer
  } catch (e) {
    if (asker && now.missing !== asker && NOT_HERE.test(String((e && e.message) || e))) { now.missing = asker; changed() }
    throw e
  }
}

/** The plugin's context with a `rest` that stays on the home gateway. Everything else is the context as it came. */
export function homed(ctx) {
  now = { ...fresh(), ctx }
  now.reading = readList()
  return Object.create(ctx, { rest: { enumerable: true, value: (path, options) => (now.reading ? now.reading.then(() => send(path, options)) : send(path, options)) } })
}
/** A call this module did not send, or whose answer it did not use: the line above the page says why. */
export const heldBack = (e) => /^not (sent|used): /.test(String((e && e.message) || e))

const routeTo = async (connectionId, profile) => {
  const routes = typeof host.profileRoutes === 'function' ? await Promise.resolve(host.profileRoutes(connectionId)).catch(() => []) : []
  const there = (routes || []).filter((r) => r.connectionId === connectionId)
  return there.find((r) => r.profile === profile) || (profile === 'default' && there[0])
    || { connectionId, mode: connectionId === 'local' ? 'local' : 'remote', profile, targetProfile: profile }
}
const arrived = async () => { for (let i = 0; i < 30 && away(); i++) await new Promise((r) => setTimeout(r, 100)); return !away() }

// the way back lasts until another chat is opened: the person has then moved on
function keepBack(id, owner) {
  const mine = now; const open = host.state.focusedStoredSessionId; let stop = null
  mine.back = { id, owner }
  if (typeof open.listen === 'function') stop = open.listen(() => { const next = open.get(); if (next && next !== id) { mine.back = null; if (stop) stop() } })
}

// a new chat at home, then this page again; the chat that was open is kept for the way back
async function goHome(page) {
  const id = valueOf('focusedStoredSessionId'); const owner = valueOf('focusedSessionOwner')
  try {
    await host.newChat(await routeTo(home(), 'default'))
    if (await arrived() && id && owner) keepBack(id, owner)
    host.navigate(page); changed()
  } catch (e) { host.notifyError(e, `could not open a chat on ${label(home())}`) }
}
async function goBack() {
  const { id, owner } = now.back || {}
  if (!id) return
  try { await host.openSession(id, { route: await routeTo(owner.connectionId, owner.profile) }); now.back = null; changed() }
  catch (e) { host.notifyError(e, 'could not open your chat again') }
}

const button = (name, text, onClick, first) => h('button', { type: 'button', 'data-home': name, onClick: () => { haptic('tap'); onClick() },
  className: 'rounded border px-2 py-0.5 text-xs', style: first ? { background: 'var(--ui-accent)', borderColor: 'var(--ui-accent)', color: '#fff' } : { borderColor: stroke } }, text)
const line = (state, ...children) => h('div', { 'data-home-state': state, role: 'status', className: 'flex flex-wrap items-center gap-2 border-b px-3 py-2 text-xs', style: { borderColor: stroke } }, ...children)

/** The page, under a line that says when it cannot reach its gateway. `root` is the first part of its query keys. */
export function AtHome({ name, page, root, children }) {
  const [, again] = useState(0)
  const client = useQueryClient()
  useEffect(() => {
    const tell = () => again((n) => n + 1); listeners.add(tell)
    const stops = ['focusedSessionOwner', 'focusedStoredSessionId', 'connectionId'].map((a) => host.state && host.state[a]).filter((a) => a && typeof a.listen === 'function').map((a) => a.listen(tell))
    return () => { listeners.delete(tell); for (const stop of stops) stop() }
  }, [])
  const at = away(); const to = home(); const lost = gone(); const held = at || lost
  // a gateway added or renamed since the list was read
  useEffect(() => { if (at && at !== UNKNOWN && !listed(at) && !now.reading) readList() }, [at])
  // what failed or grew old while the chat was elsewhere is read again at once
  const before = useRef(held)
  useEffect(() => { if (before.current && !held) client.invalidateQueries({ queryKey: root }); before.current = held }, [held])
  // another gateway is another page from scratch: no form, row or answer of the last one may act on it
  const pick = async (id) => {
    now.back = null; now.picks += 1; settle(id)
    if (client.cancelQueries) await client.cancelQueries({ queryKey: root })
    client.resetQueries({ queryKey: root })
  }
  const asked = to || here()
  const missing = Boolean(now.missing) && now.missing === asked
  // a page that was open stays as it is, with what is typed in it; one that has had no gateway to read has nothing to show
  const shown = useRef({ picks: now.picks, on: false })
  if (shown.current.picks !== now.picks) shown.current = { picks: now.picks, on: false }
  if (!held) shown.current.on = !missing || (Boolean(to) && shown.current.on)
  const picks = (but) => now.list.filter((c) => c.id !== but).map((c) => button(`pick:${c.id}`, `Use ${label(c.id)} for this page`, () => pick(c.id)))
  const back = now.back && !valueOf('focusedStoredSessionId')
  return h('div', { className: 'flex h-full min-h-0 flex-col' },
    lost ? line('gone', h('span', null, `The gateway ${name} worked on, ${to}, is no longer in the Desktop's list.`), ...picks(to))
      : at ? line('away', h('span', null, `${whereabouts(at)}. ${name} works on ${label(to)}.`),
        typeof host.newChat === 'function' ? button('go', `Open a chat on ${label(to)}`, () => goHome(page), true) : null,
        listed(at) ? button('pick', `Use ${label(at)} for this page`, () => pick(at)) : null)
        : missing ? line('missing', h('span', null, `${label(asked)} has no ${name}, or it is switched off there.`), ...picks(asked))
          : back ? line('back', button('back', '← Back to your chat', goBack)) : null,
    shown.current.on ? h('div', { key: `page-${now.picks}`, className: 'min-h-0 flex-1' }, children) : null)
}
