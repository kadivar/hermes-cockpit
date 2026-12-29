// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later

// Several packs (projects) in one installation. Two packs share a ticket key and an intent id; every request the pages
// make is recorded and held against the backend's own route table (dashboard/routes.contract.json): a route that answers
// for one pack must name it. With one pack, no request says `pack` at all. And no view may ask the backend directly for
// anything that needs a pack: it goes through the pack of its row (src/lib/pack.js).
import { build } from 'esbuild'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync, writeFileSync, mkdirSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { createElement } from 'react'
import { renderToString } from 'react-dom/server'
import { pinned } from './pinned.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(here, '..')
const src = (p) => path.join(root, 'src', p)
const BASE = JSON.parse(readFileSync(path.join(here, 'fixtures.json'), 'utf8'))
const CONTRACT = JSON.parse(readFileSync(path.join(root, '..', 'dashboard', 'routes.contract.json'), 'utf8')).routes
const sourceOf = (method, route) => {
  const found = CONTRACT.find((r) => r.method === method && r.path === route)
  assert.ok(found, `${method} ${route} is in the route contract`)
  return found.pack_source
}
const FX = {}
globalThis.__cockpitFixtures = FX
globalThis.__cockpitRunQueries = true

const outDir = path.join(root, '.tmp')
mkdirSync(outDir, { recursive: true })
writeFileSync(path.join(outDir, 'jsx-packs.mjs'),
  "import * as real from 'react/jsx-runtime'\nexport const Fragment = real.Fragment\n" +
  "const seen = (globalThis.__cockpitClicks ||= [])\n" +
  "const note = (tag, props) => { if (typeof tag === 'string' && props && props.onClick) seen.push({ tag, props }) }\n" +
  "export const jsx = (tag, props, key) => { note(tag, props); return real.jsx(tag, props, key) }\n" +
  "export const jsxs = (tag, props, key) => { note(tag, props); return real.jsxs(tag, props, key) }\n")
const from = (file, names) => `export { ${names} } from ${JSON.stringify(src(file))}`
const entry = [
  from('index.js', 'default as plugin'),
  from('app.js', 'OutboxPage, KickoffForm, Chip'),
  from('lib/pack.js', 'announce, InPack, Selected, readTicket, packsNaming'),
  from('views/outbox.js', 'Detail, CiOverride, SubmitReviewForm, ReworkForm, ReopenForm'),
  from('views/inbox.js', 'Inbox, BlockedCard, ReReviewPanel, PrGroupPanel, BumpsPanel, StandupPanel, WatcherPanel, RefusalPanel, PluginPanel, foldInto, AnswerPanel, TrackerNotePanel, MergePanel, PrivilegedPanel, linkedRow'),
  from('views/tickets.js', 'Tickets, TicketDetail'),
  from('views/find-prs.js', 'FindPrs'),
  from('views/qa.js', 'QaIndex, Evidence'),
  from('views/live.js', 'Live'),
  from('views/board.js', 'Board, merged'),
  from('views/platform.js', 'Platform, ChangeModal'),
  from('views/advisories.js', 'AdvisoryPanel'),
  from('views/vault.js', 'Vault, RecordDetail, KeyBar'),
  from('views/vault-record.js', 'RecordForm'),
  from('views/settings.js', 'Settings'),
  from('views/usage.js', 'Usage'),
  from('views/decide.js', 'DecidePanel'),
  from('views/demo.js', 'DemoSection, SessionCard, TicketTools'),
  from('views/chat.js', 'TerminalModal'),
  from('lib/diff.js', 'DiffPanel'),
].join('\n')
const outfile = path.join(outDir, 'packs.test.mjs')
await build({
  stdin: { contents: entry, resolveDir: root, loader: 'js' },
  bundle: true, format: 'esm', outfile, target: 'es2022', logLevel: 'silent',
  alias: { '@hermes/plugin-sdk': path.join(here, 'sdk-stub.js') },
  plugins: [{ name: 'recorded-jsx', setup(b) {
    b.onResolve({ filter: /^react$/ }, () => ({ path: 'react', external: true }))
    b.onResolve({ filter: /^react\/jsx-runtime$/ }, () => ({ path: './jsx-packs.mjs', external: true }))
  } }],
})

globalThis.document = { head: { appendChild() {} }, createElement: () => ({ setAttribute() {}, remove() {}, textContent: '' }) }
globalThis.window = { addEventListener() {}, removeEventListener() {}, location: { hash: '' } }
const asked = []   // [method, path with query, body] of every request
const notes = []
const STORED = {}
const ctx = {
  rest: (given, opts) => {
    const p = pinned(given)
    asked.push([(opts && opts.method) || 'GET', p, opts && opts.body]); globalThis.__cockpitLastRest = p
    return Promise.resolve(FX[p.replace(/^\//, '').split('?')[0]] ?? {})
  },
  storage: { get: (k, d) => (k in STORED ? STORED[k] : d), set: (k, v) => { STORED[k] = v } },
  os: { openExternal() {}, revealPath() {}, notify: (n) => notes.push(n), writeClipboard() {} },
  onDispose() {},
  registered: [],
  registerMany(items) { this.registered.push(...items) },
}
const m = await import(pathToFileURL(outfile).href)
m.plugin.register(ctx)

// ---------- the answers: one pack, or two that share a ticket key and an intent id ----------
const TICKET = 'TASK-136'
const PACKS = ['acme', 'bravo']
const JOINED = {
  list: ['rows'], 'needs-you': ['cards', 'watchers'], tickets: ['tickets'], qa: ['tickets'], jobs: ['jobs'],
  'lane-runs': ['runs'], capacity: ['flows', 'environments'],
}
const onePack = () => {
  for (const k of Object.keys(FX)) delete FX[k]
  Object.assign(FX, structuredClone(BASE))
  FX.intent = structuredClone(BASE.list.rows[0])
  FX.diff = { diff: '', stat: '', repo: 'api', range: 'a..b', commits: [] }
  FX['pr-diff'] = FX.diff
  FX.ticket = { ticket: TICKET, phase: 'in review', worktrees: [{ repo: 'api', branch: 'b', dir: '/x', unpushed: 1, dirty: 0 }], prs: [], card_list: [], intent_list: [], cards_total: 0, cards_open: 0, intents_total: 0, intents_open: 0, slot: { slot: 1, owner: 'human' }, qa: { plan: '/x/plan.md', runs: 0, size: 1, dir: '/x' } }
}
const twoPacks = (errors = {}) => {
  onePack()
  const readable = PACKS.filter((p) => !errors[p])
  for (const [route, keys] of Object.entries(JOINED)) for (const key of keys) {
    if (FX[route] && FX[route][key]) FX[route][key] = readable.flatMap((pack) => BASE[route][key].map((x) => ({ ...x, pack })))
  }
  Object.assign(FX.list, { packs: PACKS, default_pack: 'acme', pack_errors: errors })
  // the routes asked once per pack: the page folds the answers itself
  FX.standup = Object.fromEntries(PACKS.map((p) => [p, { day: '2026-10-11', status: 'draft', items: 1 }]))
  FX['sweep-state'] = Object.fromEntries(PACKS.map((p) => [p, { running: false }]))
  FX['coding-sessions'] = Object.fromEntries(PACKS.map((p) => [p, BASE['coding-sessions']]))
  Object.assign(FX.settings, {
    installation: { default_pack: 'acme', packs: PACKS, warning: '', desktop_overrides: [], desktop_choices: ['opaque-window'] },
    pack_settings: { name: 'acme', seats_max: { slots: 1 }, notify: ['endorsed'], egress: { local_domains: ['x.test'] } },
  })
  FX.trackers = { acme: { project: 'TASK', tracker: 'https://jira.acme.test' }, bravo: { project: 'NORTH', tracker: 'https://jira.north.test' } }
}

const event = () => ({ preventDefault() {}, stopPropagation() {}, target: {}, currentTarget: {} })
const tick = () => new Promise((resolve) => setImmediate(resolve))
// render, then press everything that was rendered
async function pressAll(element) {
  globalThis.__cockpitClicks.length = 0
  const html = renderToString(element)
  for (const e of [...globalThis.__cockpitClicks]) {
    try { const r = e.props.onClick(event()); if (r && r.catch) r.catch(() => {}) } catch { /* a handler that needs a DOM: its requests, if any, are already recorded */ }
    await tick()
  }
  return html
}
const routeOf = (p) => p.split('?')[0]
const packOf = (p) => new URLSearchParams(p.split('?')[1] || '').get('pack')
// every recorded request against the contract, inside the pack `pack` (null: any pack)
function held(label, pack) {
  for (const [method, p] of asked) {
    const source = sourceOf(method, routeOf(p))
    if (source === 'none') assert.equal(packOf(p), null, `${label}: ${method} ${p} is the installation's`)
    else if (source === 'aggregate') { if (packOf(p)) assert.ok(PACKS.includes(packOf(p)), `${label}: ${p}`) }
    else assert.ok(pack ? packOf(p) === pack : PACKS.includes(packOf(p)), `${label}: ${method} ${p} names ${pack || 'a pack'}`)
  }
}

const intent = BASE.list.rows[0]
const card = BASE['needs-you'].cards[0]
const pr = { repo: 'api', number: 44, url: 'u', state: 'open', role: 'reviewer' }
const row = { ...intent, ticket: TICKET, ci: { state: 'failed', sha: 'abc' }, pr }
const members = [{ key: 'm0', what: 'pr-review-submit · t — endorsed', row: { ...row, status: 'endorsed', type: 'pr-review-submit' }, action: 'publish' }]
const nothing = () => {}
const PANES = {
  'intent pane': [m.Detail, { id: intent.id }],
  'blocked card': [m.BlockedCard, { c: card, refresh: nothing }],
  're-review': [m.ReReviewPanel, { ticket: TICKET, pr, onDone: nothing }],
  'PR group': [m.PrGroupPanel, { g: { pr: 'api#44', members }, ticket: TICKET, goOutbox: nothing, onDone: nothing }],
  bumps: [m.BumpsPanel, { repo: 'api', prs: [{ number: 82, title: 'Bump', head: 'h', url: 'u' }], onDone: nothing }],
  standup: [m.StandupPanel, { d: { day: '2026-10-11', status: 'draft', items: 1, html: '<p/>', text: 't' }, onDone: nothing }],
  watcher: [m.WatcherPanel, { w: { name: 'watch-pr', ok: false, reason: 'x' } }],
  refusal: [m.RefusalPanel, { r: { key: 'k', ticket: TICKET, type: 'tracker-comment', reason: 'x' }, onDone: nothing }],
  'plugin row': [m.PluginPanel, { row: { plugin: 'p', id: '1', ticket: TICKET, title: 't', detail: {}, actions: [{ label: 'Go' }] } }],
  answer: [m.AnswerPanel, { a: { card: 'c-1', ticket: TICKET, text: 'x', files: [], rework_repos: ['api'] }, onDone: nothing }],
  'tracker note': [m.TrackerNotePanel, { n: { id: 'n1', ticket: TICKET, text: 'x' }, onDone: nothing }],
  privileged: [m.PrivilegedPanel, { row: { card: 'c-101', lane: 'worker-1', reason: 'x' }, onDone: nothing }],
  decide: [m.DecidePanel, { r: { ...intent, hold: { ask: 'which?', options: ['a'] } }, onDone: nothing }],
  rework: [m.ReworkForm, { ticket: TICKET, repos: ['api'], delivered: ['api'], onDone: nothing }],
  reopen: [m.ReopenForm, { ticket: TICKET, onDone: nothing }],
  'CI override': [m.CiOverride, { r: row, onDone: nothing }],
  'submit review': [m.SubmitReviewForm, { r: { ...row, type: 'pr-review-submit', payload: { number: 44 } }, busy: false, setBusy: nothing, onDone: nothing }],
  advisory: [m.AdvisoryPanel, { a: { id: 'advisory-1', severity: 'high' }, onDone: nothing }],
  'record pane': [m.RecordDetail, { vault: 'lane', id: 'a1b2c3d4e5f6', state: BASE.vaults, vaults: BASE.vaults.vaults, placed: true, onEdit: nothing, onGone: nothing }],
  'record form': [m.RecordForm, { vault: 'lane', kinds: BASE.vaults.kinds, placed: true, onDone: nothing, onCancel: nothing }],
  'vault key': [m.KeyBar, { state: { ...BASE.vaults, key: { needs: '', protected: true, cached: true, ttl: {} } }, refresh: nothing }],
  demo: [m.DemoSection, { ticket: TICKET }],
  session: [m.SessionCard, { ticket: TICKET }],
  'ticket tools': [m.TicketTools, { ticket: TICKET, part: 'chat' }],
  'ticket pane': [m.TicketDetail, { ticket: TICKET, refresh: nothing }],
  'find PRs': [m.FindPrs, { ticket: TICKET, initialOpen: true }],
  evidence: [m.Evidence, { ticket: TICKET }],
  terminal: [m.TerminalModal, { ticket: TICKET, onClose: nothing }],
  diff: [m.DiffPanel, { params: { ticket: TICKET, repo: 'api' } }],
  change: [m.ChangeModal, { repo: 'api', number: 1, byId: {}, onClose: nothing, onSeen: nothing, onUnseen: nothing }],
}
const VIEWS = ['inbox', 'board', 'live', 'worktrees', 'qa', 'platform', 'usage', 'vault', 'settings']

let failed = 0
let passed = 0
const test = async (name, fn) => {
  asked.length = 0
  for (const k of Object.keys(STORED)) delete STORED[k]
  globalThis.__cockpitErrors = {}
  try { await fn(); passed += 1; console.log('ok  ', name) } catch (e) { failed += 1; console.log('FAIL', name, '\n    ', e.message) }
}
const console_error = console.error; console.error = () => {}

await test('one pack: no view and no pane says pack in any request', async () => {
  onePack()
  for (const v of VIEWS) await pressAll(createElement(m.OutboxPage, { initialView: v }))
  await pressAll(createElement(m.KickoffForm, { onDone: nothing }))
  for (const [name, [C, props]] of Object.entries(PANES)) { try { await pressAll(createElement(C, props)) } catch (e) { throw new Error(name + ': ' + e.message) } }
  assert.ok(asked.length > 40, `requests were recorded (${asked.length})`)
  for (const [method, p] of asked) assert.equal(packOf(p), null, `${method} ${p}`)
})

await test('two packs: every pane of the other pack asks and acts in it', async () => {
  twoPacks()
  renderToString(createElement(m.OutboxPage, { initialView: 'inbox' }))   // /list names the packs
  let requests = 0
  for (const [name, [C, props]] of Object.entries(PANES)) {
    asked.length = 0
    try { await pressAll(createElement(m.InPack, { pack: 'bravo' }, createElement(C, props))) } catch (e) { throw new Error(name + ': ' + e.message) }
    requests += asked.length
    held(name, 'bravo')
  }
  assert.ok(requests > 40, `requests were recorded (${requests})`)
})

await test('two packs: every view names a pack wherever the route needs one', async () => {
  twoPacks()
  for (const v of VIEWS) {
    asked.length = 0
    await pressAll(createElement(m.OutboxPage, { initialView: v }))
    held(v, null)
  }
  asked.length = 0
  await pressAll(createElement(m.KickoffForm, { onDone: nothing }))
  // the trackers of every pack are read, for the pasted key; everything else is the default pack's
  asked.splice(0, asked.length, ...asked.filter(([, p]) => !(routeOf(p) === '/repos' && packOf(p) === 'bravo')))
  held('kickoff', 'acme')
})

const view = (v) => renderToString(createElement(m.OutboxPage, { initialView: v }))
const count = (html, what) => html.split(what).length - 1

const selectorOf = (html) => html.match(/<select[^>]*aria-label="Pack of every page".*?<\/select>/)[0]
await test('two packs: every page has the one selector, and shows every pack while it says so', async () => {
  twoPacks(); FX.board = { acme: BASE.board, bravo: BASE.board }
  const html = Object.fromEntries(VIEWS.map((v) => [v, view(v)]))
  for (const v of VIEWS) {
    assert.equal(count(html[v], '>All packs<'), 1, `${v} has one selector`)
    assert.doesNotMatch(html[v], />Pack</, `${v} has no switch of its own`)
  }
  for (const v of ['inbox', 'worktrees', 'qa', 'board']) for (const pack of PACKS) assert.match(html[v], new RegExp(`title="project ${pack}"`), `${v} labels ${pack}'s rows`)
  for (const v of VIEWS) {
    const one = ['platform', 'vault'].includes(v); const box = selectorOf(html[v])
    assert.equal(/<option[^>]*disabled=""[^>]*>All packs/.test(box), one, `${v}: all packs is ${one ? 'greyed' : 'on offer'}`)
    assert.match(box, one ? /<option value="acme" selected="">/ : /<option value="" selected="">All packs/, v)
  }
  assert.match(html.settings, /Machine total of seats/)
  assert.match(html.settings, /data-pack-hint/)
  assert.doesNotMatch(html.settings, /data-seats-max|data-worktree-gc/, 'no block of one pack while all are selected')
})

await test('two packs: every page follows the pack the selector names', async () => {
  twoPacks(); STORED.pack = 'bravo'
  const html = {}
  for (const v of VIEWS) {
    asked.length = 0
    html[v] = await pressAll(createElement(m.OutboxPage, { initialView: v }))
    if (['board', 'platform', 'vault', 'settings'].includes(v)) held(v, 'bravo')
    assert.ok(asked.some(([, p]) => p === '/capacity?pack=bravo'), `${v}: the seat pills are bravo's`)
    assert.doesNotMatch(html[v], /title="project acme"/, `${v} shows nothing of acme`)
  }
  asked.length = 0
  view('usage')
  assert.ok(asked.some(([, p]) => routeOf(p) === '/usage' && /[?&]of=bravo/.test(p)), 'the consumption is that of bravo')
  assert.match(html.settings, /Seats of bravo/)
  assert.match(html.settings, /data-seats-max/)
  assert.doesNotMatch(html.settings, /data-pack-hint/)
})

await test('all packs: a page of one pack asks for the default one, and the choice stays for the next page', async () => {
  twoPacks(); STORED.pack = ''
  for (const v of ['platform', 'vault']) {
    asked.length = 0
    renderToString(createElement(m.OutboxPage, { initialView: v }))
    held(v, 'acme')
    assert.ok(asked.some(([, p]) => p === '/capacity?pack=acme'), `${v}: the seat pills are acme's`)
    assert.equal(STORED.pack, '')
  }
  assert.match(selectorOf(view('inbox')), /<option value="" selected="">All packs/)
})

await test('all packs: a default pack that cannot be read leaves a page of one pack on one that can', () => {
  twoPacks(); FX.list = { ...FX.list, pack_errors: { acme: 'line 3 is no mapping' } }
  assert.match(selectorOf(view('vault')), /<option value="bravo" selected="">/)
  STORED.pack = 'acme'
  assert.match(view('vault'), /project acme cannot be read: line 3 is no mapping/)
})

await test('QA evidence has the pack as its second column, and none with one pack', () => {
  const head = () => view('qa').match(/cockpit-head grid.*?last run/)[0].replace(/<[^>]*>/g, '|').replace(/\|+/g, '|')
  twoPacks(); assert.match(head(), /\|ticket\|pack\|runs\|/)
  onePack(); assert.match(head(), /\|ticket\|runs\|/)
})

await test('Tickets has the pack as its second column, and none with one pack', () => {
  const head = () => view('worktrees').match(/cockpit-head grid.*?worktrees/)[0].replace(/<[^>]*>/g, '|').replace(/\|+/g, '|')
  twoPacks(); assert.match(head(), /\|ticket\|pack\|flow\|/)
  onePack(); assert.match(head(), /\|ticket\|flow\|/)
})

await test('a selected pack that is no longer bound leaves the pages on all of them', () => {
  twoPacks(); STORED.pack = 'gone'
  assert.match(view('inbox'), /title="project acme"/)
  assert.match(selectorOf(view('platform')), /<option value="acme" selected="">/)
})

await test('a gateway that does not answer at first leaves the pages with the packs they knew', () => {
  twoPacks()
  view('inbox')
  assert.deepEqual(STORED.packs, { packs: PACKS, def: 'acme' })
  onePack(); globalThis.__cockpitErrors = { list: 'Timed out connecting' }
  STORED.pack = 'bravo'; asked.length = 0
  assert.equal(count(view('board'), '>All packs<'), 1)
  held('board', 'bravo')
  // with nothing remembered it is one pack's page, as it always was
  delete STORED.packs; asked.length = 0
  assert.doesNotMatch(view('board'), /All packs/)
  assert.ok(asked.some(([, p]) => p === '/board'), 'the board is still asked for')
})

await test('the merged board keeps two cards of one id apart, and names a pack with no answer', () => {
  twoPacks(); view('inbox')
  const card = { id: 't_1', ticket: TICKET, status: 'done', lane: 'worker-1' }
  const board = { cards: [card], lanes: ['worker-1'], ticket_titles: { [TICKET]: 'a title' }, live: { [TICKET]: ['work'] } }
  const all = m.merged({ acme: board, bravo: { ...board, ticket_titles: { [TICKET]: 'another' } } }, PACKS)
  assert.deepEqual(all.cards.map((c) => [c.pack, c.id]), [['acme', 't_1'], ['bravo', 't_1']])
  assert.deepEqual(all.ticket_titles, { [`acme/${TICKET}`]: 'a title', [`bravo/${TICKET}`]: 'another' })
  assert.deepEqual(all.lanes, ['worker-1'])
  assert.deepEqual(m.merged({ acme: board }, PACKS).unread, { bravo: 'its board did not answer' })
})

await test('a link to a row the selector hides selects the pack of that row', () => {
  const mine = { plugin: 'p', id: 'a/1', pack: 'acme' }; const theirs = { plugin: 'p', id: '2', pack: 'bravo' }
  const both = [mine, theirs]
  assert.deepEqual(m.linkedRow('#plugin=p/a%2F1', [mine], both, 'acme'), { open: mine })
  assert.deepEqual(m.linkedRow('#plugin=p/2', [mine], both, 'acme'), { pack: 'bravo' })
  assert.deepEqual(m.linkedRow('#plugin=p/2&pack=acme', [mine], both, 'acme'), {})
  assert.deepEqual(m.linkedRow('#plugin=p/3', [mine], both, 'acme'), {})
  assert.deepEqual(m.linkedRow('', both, both, ''), {})
})

await test('a form opens on the selected pack and keeps a choice of its own', async () => {
  twoPacks(); STORED.pack = 'bravo'; view('inbox')
  const inside = (pack, element) => createElement(m.Selected, { selector: { pack, choose: nothing } }, element)
  asked.length = 0
  await pressAll(inside('bravo', createElement(m.KickoffForm, { onDone: nothing })))
  held('kickoff', null)
  assert.ok(asked.some(([, p]) => p === '/kickoff-modes?pack=bravo'), 'the form is bravo\'s')
  const alone = renderToString(inside('', createElement(m.KickoffForm, { onDone: nothing })))
  assert.match(alone, /<option value="acme" selected="">acme/)
})

const box = (over = {}) => ({ on: false, chosen: null, can: true, why: '', tickets: [], ...over })
await test('Settings has a box per plugin and pack, and one that cannot run says why', async () => {
  twoPacks()
  FX['plugin-switches'] = { packs: PACKS, unread: {}, plugins: [
    { plugin: 'tides', packs: { acme: box({ on: true, tickets: ['TASK-1'] }), bravo: box() } },
    { plugin: 'made-up', packs: { acme: box(), bravo: box({ can: false, why: 'it needs a harbour' }) } }] }
  const html = view('settings')
  for (const plugin of ['tides', 'made-up']) for (const pack of PACKS) assert.match(html, new RegExp(`data-plugin-switch="${plugin}/${pack}"`))
  const input = (name) => html.match(/<input[^>]*>/g).find((x) => x.includes(`data-plugin-switch="${name}"`))
  assert.match(input('tides/acme'), /checked/); assert.doesNotMatch(input('tides/bravo'), /checked|disabled/)
  assert.match(input('made-up/bravo'), /disabled/); assert.match(html, /it needs a harbour/)
  onePack(); FX['plugin-switches'] = { packs: ['acme'], unread: {}, plugins: [{ plugin: 'tides', packs: { acme: box() } }] }
  assert.match(view('settings'), /data-plugin-switch="tides\/acme"/, 'the matrix is there with one pack too')
})

await test('one button per plugin however many packs run it, with no pack in its address', () => {
  twoPacks()
  FX['plugin-pages'] = { pages: PACKS.map((pack) => ({ plugin: 'tides', label: 'Tides', path: '/tides', pack })) }
  const html = view('inbox')
  assert.equal(count(html, 'data-cockpit-link="tides"'), 1)
  assert.match(html, /title="Tides \(\/tides\)"/)
})

await test('the selected and the default pack are said on the document, and each change is sent once', () => {
  const sent = []; const root = { dataset: {} }
  globalThis.document.documentElement = root; globalThis.window.dispatchEvent = (e) => sent.push(e.type)
  try {
    twoPacks(); STORED.pack = ''
    view('inbox'); view('inbox')
    assert.deepEqual(root.dataset, { cockpitPack: '', cockpitDefaultPack: 'acme' })
    assert.deepEqual(sent, ['cockpit:pack'])
    m.announce('bravo', 'acme'); m.announce('bravo', 'acme')
    assert.equal(root.dataset.cockpitPack, 'bravo'); assert.equal(sent.length, 2)
    m.announce('gone', 'acme')
    assert.equal(root.dataset.cockpitPack, '', 'a pack that is not bound is no selection')
  } finally { delete globalThis.document.documentElement; delete globalThis.window.dispatchEvent }
})

await test('the drafts a plugin row names fold into it, its own pack only, and a question stays a row', () => {
  const it = (id, pack, action = 'publish') => ({ key: `${pack}${id}`, pack, action, intent: id, row: { id, pack, status: 'endorsed', type: 'push-branch' }, what: 'push — x' })
  const row = { plugin: 'tides', id: 'r', pack: 'acme', intents: ['T/2', 'T/1', 'T/3'] }
  const items = [it('T/1', 'acme'), it('T/2', 'acme'), it('T/1', 'bravo'), it('T/3', 'acme', 'decide'), it('T/9', 'acme')]
  const mine = m.foldInto([row], items).get(row)
  assert.deepEqual(items.map((x) => x.key), ['bravoT/1', 'acmeT/3', 'acmeT/9'])
  const html = renderToString(createElement(m.PluginPanel, { row: { ...row, detail: { title: 'run' }, members: mine }, goOutbox: nothing }))
  assert.match(html, /data-publish-list="2"/); assert.match(html, /Publish 2 in order/)
  assert.ok(html.indexOf('T/2') < html.indexOf('T/1'), 'in the order the plugin gave')
  assert.match(renderToString(createElement(m.PluginPanel, { row: { ...row, detail: {}, members: [] } })), /No draft of this row waits/)
})

await test('one pack: nothing of it shows', async () => {
  onePack()
  for (const v of VIEWS) {
    const html = renderToString(createElement(m.OutboxPage, { initialView: v }))
    assert.doesNotMatch(html, /All packs|>Pack<|title="project /, v)
  }
})

await test('a pack that cannot be read is one row, and the others still show', async () => {
  twoPacks({ bravo: 'its file does not parse' })
  const inbox = renderToString(createElement(m.OutboxPage, { initialView: 'inbox' }))
  assert.match(inbox, /this project cannot be read: its file does not parse/)
  assert.match(inbox, /title="project acme"/)
  const tickets = renderToString(createElement(m.OutboxPage, { initialView: 'worktrees' }))
  FX.tickets.pack_errors = { bravo: 'its file does not parse' }
  assert.match(renderToString(createElement(m.OutboxPage, { initialView: 'worktrees' })), /project bravo cannot be read/)
  assert.match(tickets, /title="project acme"/)
})

await test('a pasted key or tracker URL names its pack; none or several leave it to the human', () => {
  const trackers = [['acme', { project: 'TASK', tracker: 'https://jira.acme.test' }], ['bravo', { project: 'NORTH', tracker: 'https://jira.north.test' }]]
  const named = (text, list = trackers) => m.packsNaming(m.readTicket(text), list)
  assert.deepEqual(named('north-12'), ['bravo'])
  assert.deepEqual(named('https://jira.north.test/browse/NORTH-12'), ['bravo'])
  assert.deepEqual(named('https://jira.acme.test/jira/software/projects/TASK/boards/1?selectedIssue=TASK-7'), ['acme'])
  assert.deepEqual(named('OTHER-1'), [])
  assert.equal(m.readTicket('north-').key, '')
  const shared = [['acme', { project: 'TASK', tracker: 'https://jira.test' }], ['bravo', { project: 'TASK', tracker: 'https://jira.test' }]]
  assert.deepEqual(named('TASK-1', shared), ['acme', 'bravo'])
  assert.deepEqual(named('https://jira.test/browse/TASK-1', shared), ['acme', 'bravo'])
})

await test('no view asks the backend past the pack of its row', () => {
  const files = ['app.js', ...readdirSync(src('views')).map((f) => `views/${f}`), ...readdirSync(src('lib')).filter((f) => !['sdk.js', 'pack.js'].includes(f)).map((f) => `lib/${f}`)]
  const free = (method, route, file) => assert.ok(['none', 'aggregate'].includes(sourceOf(method, route)), `${file}: ${method} ${route} needs a pack: use usePack()`)
  let direct = 0
  for (const file of files) {
    const code = readFileSync(src(file), 'utf8')
    for (const found of code.matchAll(/CTX\.rest\(\s*([^,\n]*?)(\)|,[^\n]*)/g)) {
      direct += 1
      const arg = found[1]
      if (arg.startsWith('withPack(')) continue   // the pack is named in the call
      const literal = /^[`'"](\/[a-z-]+)/.exec(arg) || /^[a-z]+ \? '(\/[a-z-]+)/.exec(arg)
      assert.ok(literal, `${file}: CTX.rest(${arg}) names a route this test can read`)
      free(/method: 'POST'/.test(found[2]) ? 'POST' : 'GET', literal[1], file)
    }
    const taken = /import \{([^}]*)\} from '[./]*(?:lib\/)?sdk\.js'/.exec(code)
    for (const name of ['send', 'openIdeIn', 'openFileIn']) assert.ok(!taken || !taken[1].split(',').map((x) => x.trim()).includes(name), `${file}: ${name}() takes a pack: use usePack()`)
    for (const found of code.matchAll(/(?<![.\w])postShared\(\s*[`'"](\/[a-z-]+)/g)) free('POST', found[1], file)
  }
  assert.ok(direct > 10, 'the direct calls were found')
})

console.error = console_error
console.log(`packs: ${passed + failed} tests · ${passed} passed · ${failed} failed`)
if (failed) process.exit(1)
