// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later

// Several packs (projects) may be bound to one installation. Every row then says its pack, every request made for a row,
// a pane or a form says which pack it is for, and everything that names a thing (a query, a selection, a draft) names its
// pack too: the same ticket key and intent id can exist in two. With one pack bound, none of this shows and every request
// is the one it always was.
import { createContext, useContext, useState } from 'react'
import { jsx } from 'react/jsx-runtime'
import { CTX, h, sub, stroke, useList, useQuery, POLL_MS, selectBox, send, openIdeIn, openFileIn } from './sdk.js'
import { readTicket, packsNaming } from './detect.js'

export { readTicket, packsNaming }

// the bound packs as the last /list answer named them; empty with one pack
let PACKS = []
export const several = () => PACKS.length > 1
const effective = (pack) => (several() && pack ? pack : null)
export const withPack = (path, pack) => (pack ? `${path}${path.includes('?') ? '&' : '?'}pack=${encodeURIComponent(pack)}` : path)

function remembered() {
  const kept = CTX.storage.get('packs', null)
  return kept && Array.isArray(kept.packs) ? kept : { packs: [], def: '' }
}

// What the selector says, where a page of another plugin can read it: a plugin sees neither cockpit's storage nor its
// state. `data-cockpit-pack` on the document is the selected pack ('' for all of them, or with one pack bound),
// `data-cockpit-default-pack` the one a page of one pack falls back to; `cockpit:pack` is sent on each change.
export function announce(chosen, def) {
  const root = typeof document === 'undefined' ? null : document.documentElement
  if (!root || !root.dataset) return
  const now = { cockpitPack: several() && PACKS.includes(chosen) ? chosen : '', cockpitDefaultPack: def || '' }
  if (Object.entries(now).every(([k, v]) => root.dataset[k] === v)) return
  Object.assign(root.dataset, now)
  if (typeof window !== 'undefined' && window.dispatchEvent && typeof Event === 'function') window.dispatchEvent(new Event('cockpit:pack'))
}
// at the start, from what the last visit knew
export function announceKept() {
  const kept = remembered()
  if (!PACKS.length) PACKS = kept.packs
  announce(CTX.storage.get('pack', ''), several() ? kept.def || PACKS[0] : '')
  return () => { const root = document.documentElement; if (root && root.dataset) { delete root.dataset.cockpitPack; delete root.dataset.cockpitDefaultPack } }
}

// what /list says about the packs: `settled` once it has answered, so that a request that needs a pack is not made
// before there is one to name
export function usePacks() {
  const q = useList()
  // a gateway that starts slowly fails /list before its first answer: the packs are then the ones it named last, since a
  // request that names none is refused. With nothing remembered the pages go on as with one pack
  const known = q.data ? { packs: q.data.packs || [], def: q.data.default_pack || '' } : q.error ? remembered() : null
  if (known) PACKS = known.packs
  if (q.data && JSON.stringify(known) !== JSON.stringify(remembered())) CTX.storage.set('packs', known)
  const def = several() ? (known && known.def) || PACKS[0] : null
  announce(CTX.storage.get('pack', ''), def)
  return { several: several(), packs: several() ? PACKS : [], def, errors: (several() && q.data && q.data.pack_errors) || {}, settled: Boolean(q.data || q.error) }
}

// everything a row or a pane of one pack does, bound to it
export function scopeOf(pack) {
  const name = effective(pack)
  const url = (path) => withPack(path, name)
  return {
    pack: name,
    url,
    // a name that two packs may both have, made one of this pack's
    id: (value) => (name ? `${name}/${value}` : value),
    key: (...parts) => (name ? [...parts, name] : parts),
    rest: (path, options) => (options ? CTX.rest(url(path), options) : CTX.rest(url(path))),
    post: (path, body) => send(path, body, name),
    openIde: (body) => openIdeIn(body, name),
    openFile: (path) => openFileIn(path, name),
  }
}

const PackContext = createContext(null)
// the pack of the row or pane around the caller
export const usePack = () => scopeOf(useContext(PackContext))
export const InPack = ({ pack, children }) => jsx(PackContext.Provider, { value: pack || null, children })

// a row's pack as a small label; `all` labels a row that is the installation's and no one pack's
export const packChip = (pack, all) => {
  if (!several() || (!pack && !all)) return null
  return h('span', { className: 'cockpit-cap shrink-0', style: { borderColor: stroke, color: 'var(--ui-text-secondary)' }, title: pack ? `project ${pack}` : 'every project' }, pack || 'all packs')
}

// keep what a filter lets through; a row of no one pack is every pack's
export const ofPack = (rows, filter) => (filter ? rows.filter((r) => !r || !r.pack || r.pack === filter) : rows)

// the one pack selector, in the toolbar: "All packs" or a pack, kept for the next visit, followed by every page
const Selector = createContext({ pack: '', choose: () => {} })
export function useSelector() {
  const { several: many, packs, def } = usePacks()
  const [chosen, setChosen] = useState(() => CTX.storage.get('pack', ''))
  // a pack that is no longer bound leaves the pages on all of them
  const pack = many && packs.includes(chosen) ? chosen : ''
  const choose = (value) => { setChosen(value); CTX.storage.set('pack', value); announce(value, def) }
  const picker = many ? selectBox(pack, choose, [['', 'All packs'], ...packs.map((p) => [p, p])], { 'aria-label': 'Pack of every page', title: 'the pack every page shows' }) : null
  return { pack, choose, picker }
}
export const Selected = ({ selector, children }) => jsx(Selector.Provider, { value: selector, children })
// the pack the selector names; '' for all of them, and with one pack bound
export const useSelected = () => useContext(Selector).pack
export const useSelect = () => useContext(Selector).choose

// a tool that acts in one pack asks which by itself: it opens on the selector's pack, else the default, and a choice made
// in it stays its own. [pack, picker], no picker with one pack
export function usePackSwitch(label = 'Pack') {
  const { several: many, packs: bound, def: preferred, errors } = usePacks()
  const selected = useSelected()
  const [chosen, setChosen] = useState('')
  // a pack that cannot be read is not offered; its error is a row of its own
  const packs = bound.filter((p) => !errors[p])
  const def = [selected, preferred].find((p) => packs.includes(p)) || packs[0] || preferred
  const pack = many ? (packs.includes(chosen) ? chosen : def) : null
  const picker = many ? h('label', { className: 'flex items-center gap-1 text-xs', style: sub }, label, selectBox(pack, setChosen, packs.map((p) => [p, p]), { 'aria-label': label })) : null
  return [pack, picker]
}

// a page of one pack's own things: the selected pack's, or one section per pack. Another pack is another page from
// scratch: nothing opened, typed or revealed in one carries over
export function PackPage({ body }) {
  const { several: many, packs, errors } = usePacks()
  const selected = useSelected()
  if (!many || selected) return h(InPack, { pack: selected, key: selected }, h(body, {}))
  return h('div', { className: 'flex min-h-0 flex-1 flex-col overflow-auto' }, ...packs.map((pack) => h('section',
    { key: pack, 'data-pack-section': pack, className: 'flex shrink-0 flex-col border-b', style: { borderColor: stroke, ...(errors[pack] ? {} : { height: '75vh' }) } },
    h('div', { className: 'flex items-center gap-2 px-3 py-1.5 text-sm font-medium' }, pack),
    errors[pack] ? unreadable(pack, errors[pack]) : h(InPack, { pack }, h(body, {})))))
}

// one request per pack for what has no joined route: { <pack>: answer }, a pack that fails left out
export const perPack = async (packs, path) => {
  const answers = await Promise.allSettled(packs.map((p) => CTX.rest(withPack(path, p))))
  return Object.fromEntries(packs.map((p, i) => [p, answers[i].status === 'fulfilled' ? answers[i].value : null]).filter(([, v]) => v))
}

const unreadable = (pack, reason) => h('span', { key: pack, 'data-pack-error': pack, className: 'px-3 py-1 text-xs', style: { color: 'var(--ui-danger, #d33)' } }, `project ${pack} cannot be read: ${reason}`)

// a page's body under the line that says which of the packs it shows could not be read; the body alone when all could
export function UnderPacks({ errors, children }) {
  const selected = useSelected()
  const unread = Object.entries(several() ? errors || {} : {}).filter(([pack]) => !selected || pack === selected)
  if (!unread.length) return children
  return h('div', { className: 'flex min-h-0 flex-1 flex-col' },
    h('div', { className: 'flex flex-wrap items-center border-b', style: { borderColor: stroke } }, ...unread.map(([pack, reason]) => unreadable(pack, reason))), children)
}

// the pack a form is for: the selector's, else the default one, offered anew each time the form opens. A ticket key or tracker URL in `text`
// chooses the pack whose tracker it is; none or several of them and the form asks. A choice by hand stays.
// [pack, picker, ask]: `ask` while the form must not be sent
export function useFormPack(text = '') {
  const { several: many, packs, def } = usePacks()
  const selected = useSelected()
  const [trackers] = usePerPack('trackers', '/repos', { enabled: many, retry: 0 })
  const [picked, setPicked] = useState('')
  const read = readTicket(text)
  const named = many && read.key ? packsNaming(read, trackers) : null
  const detected = !named ? selected || def : named.length === 1 ? named[0] : null
  const pack = !many ? null : packs.includes(picked) ? picked : detected
  const ask = many && !pack
  const picker = many ? h('label', { className: 'flex items-center gap-1 text-xs', style: ask ? { color: 'var(--ui-danger, #d33)' } : sub }, 'Pack',
    selectBox(pack || '', setPicked, [...(pack ? [] : [['', 'choose…']]), ...packs.map((p) => [p, p])], { 'aria-label': 'Pack' })) : null
  return [pack, picker, ask]
}

// a query of one pack's route made with no row at hand: the pack of the pane around the caller, else the default one
export function useScoped() {
  const scope = usePack()
  const { def, settled } = usePacks()
  return [scope.pack ? scope : scopeOf(def), settled]
}
export function useRepos() {
  const [scope, settled] = useScoped()
  return useQuery({ queryKey: scope.key('cockpit', 'repos'), queryFn: () => scope.rest('/repos'), refetchInterval: POLL_MS * 6, retry: 0, enabled: settled })
}

// a route that answers for one pack, asked of each: [[pack, answer]] and the query. One pack: the one answer, no name.
export function usePerPack(name, path, options) {
  const { several: many, packs, settled } = usePacks()
  const q = useQuery({ ...options, queryKey: ['cockpit', ...[].concat(name), ...(many ? [packs.join(',')] : [])], queryFn: () => (many ? perPack(packs, path) : CTX.rest(path)), enabled: settled && (!options || options.enabled !== false) })
  if (!q.data) return [[], q]
  return [many ? Object.entries(q.data) : [[null, q.data]], q]
}
