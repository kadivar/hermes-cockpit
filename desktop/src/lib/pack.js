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

// what /list says about the packs: `settled` once it has answered, so that a request that needs a pack is not made
// before there is one to name
export function usePacks() {
  const q = useList()
  if (q.data) PACKS = q.data.packs || []
  const def = several() ? (q.data && q.data.default_pack) || PACKS[0] : null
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

// the "All packs / <name>…" filter of one view, remembered per view; hidden with one pack
export function usePackFilter(view) {
  const { several: many, packs } = usePacks()
  const [chosen, setChosen] = useState(() => CTX.storage.get(`packFilter.${view}`, ''))
  const filter = many && packs.includes(chosen) ? chosen : ''
  const set = (value) => { setChosen(value); CTX.storage.set(`packFilter.${view}`, value) }
  const picker = many ? selectBox(filter, set, [['', 'All packs'], ...packs.map((p) => [p, p])], { 'aria-label': 'filter by pack', title: 'show one project' }) : null
  return [filter, picker]
}

// a view that shows one pack at a time: opens on the default every time; hidden with one pack. [pack, picker]
export function usePackSwitch(label = 'Pack') {
  const { several: many, packs: bound, def: preferred, errors } = usePacks()
  const [chosen, setChosen] = useState('')
  // a pack that cannot be read is not offered; its error is a row of its own
  const packs = bound.filter((p) => !errors[p])
  const def = packs.includes(preferred) ? preferred : packs[0] || preferred
  const pack = many ? (packs.includes(chosen) ? chosen : def) : null
  const picker = many ? h('label', { className: 'flex items-center gap-1 text-xs', style: sub }, label, selectBox(pack, setChosen, packs.map((p) => [p, p]), { 'aria-label': label })) : null
  return [pack, picker]
}

// one request per pack for what has no joined route: { <pack>: answer }, a pack that fails left out
export const perPack = async (packs, path) => {
  const answers = await Promise.allSettled(packs.map((p) => CTX.rest(withPack(path, p))))
  return Object.fromEntries(packs.map((p, i) => [p, answers[i].status === 'fulfilled' ? answers[i].value : null]).filter(([, v]) => v))
}

// a view's body under the bar that says which pack it shows, and which pack could not be read; the body alone with one
export function underPacks(picker, errors, body) {
  const unread = Object.entries(several() ? errors || {} : {})
  if (!picker && !unread.length) return body
  return h('div', { className: 'flex min-h-0 flex-1 flex-col' },
    h('div', { className: 'flex flex-wrap items-center gap-2 border-b px-3 py-1 text-xs', style: { borderColor: stroke } }, picker,
      ...unread.map(([pack, reason]) => h('span', { key: pack, 'data-pack-error': pack, style: { color: 'var(--ui-danger, #d33)' } }, `project ${pack} cannot be read: ${reason}`))),
    body)
}

// the pack a form is for: the default one, offered anew each time the form opens. A ticket key or tracker URL in `text`
// chooses the pack whose tracker it is; none or several of them and the form asks. A choice by hand stays.
// [pack, picker, ask]: `ask` while the form must not be sent
export function useFormPack(text = '') {
  const { several: many, packs, def } = usePacks()
  const [trackers] = usePerPack('trackers', '/repos', { enabled: many, retry: 0 })
  const [picked, setPicked] = useState('')
  const read = readTicket(text)
  const named = many && read.key ? packsNaming(read, trackers) : null
  const detected = !named ? def : named.length === 1 ? named[0] : null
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
