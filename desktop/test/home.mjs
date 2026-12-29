// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later

// The page stays on its home gateway, whatever chat is open (src/lib/home.js): what is sent and where, and what the page says.
// The host here is a stand-in with the parts of the SDK that module reads. The component runs on small stand-ins of React's
// hooks that keep their state and run effects, so what it subscribes to and reads again is tested too.
import { build } from 'esbuild'
import assert from 'node:assert/strict'
import { mkdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { renderToString } from 'react-dom/server'

const here = path.dirname(fileURLToPath(import.meta.url)); const root = path.resolve(here, '..'); const outDir = path.join(root, '.tmp')
mkdirSync(outDir, { recursive: true })
writeFileSync(path.join(outDir, 'home-hooks.mjs'), `export * from 'react'
const at = () => { const v = globalThis.__view; return [v, v.i++] }
export const useRef = (first) => { const [v, i] = at(); return (v.slots[i] ||= { current: first }) }
export const useState = (first) => { const [v, i] = at(); v.slots[i] ||= { value: first }; const s = v.slots[i]; return [s.value, (n) => { s.value = typeof n === 'function' ? n(s.value) : n; v.dirty = true }] }
export const useEffect = (run, deps) => { const [v, i] = at(); const was = v.slots[i]; if (!was || !deps || deps.some((d, n) => d !== was.deps[n])) { v.slots[i] = { deps }; v.effects.push(() => { if (was && was.stop) was.stop(); v.slots[i].stop = run() }) } }
`)
const outfile = path.join(outDir, 'home.test.mjs')
await build({
  stdin: { contents: `export * from ${JSON.stringify(path.join(root, 'src/lib/home.js'))}\nexport { host, calls } from ${JSON.stringify(path.join(here, 'sdk-stub.js'))}`, resolveDir: root },
  bundle: true, format: 'esm', outfile, target: 'es2022', logLevel: 'silent', external: ['react/jsx-runtime'],
  plugins: [{ name: 'stand-ins', setup(b) {
    b.onResolve({ filter: /^@hermes\/plugin-sdk$/ }, () => ({ path: path.join(here, 'sdk-stub.js') }))
    b.onResolve({ filter: /^react$/ }, (a) => (a.importer.endsWith('home-hooks.mjs') ? { path: a.path, external: true } : { path: path.join(outDir, 'home-hooks.mjs') }))
  } }],
})
const { homed, AtHome, heldBack, host, calls } = await import(pathToFileURL(outfile).href)
const settle = async () => { for (let i = 0; i < 4; i++) await new Promise((r) => setTimeout(r, 0)) }
const MAIN = { id: 'main', label: 'Main', primary: true }; const LAPTOP = { id: 'local', label: 'This device' }
const POST = { method: 'POST', body: { a: 1 } }
const NOT_FOUND = "Error invoking remote method 'hermes:api': Error: 404: {\"detail\":\"Plugin not found\"}"
const atom = (value) => { const subs = new Set(); return { get: () => value, set: (v) => { value = v; for (const f of [...subs]) f() }, listen: (f) => { subs.add(f); return () => subs.delete(f) }, subs } }

// `chat`: the gateway and agent of the open chat. `kept`: the home it has. `answers`: what a gateway says instead, by its id
async function desk({ chat = ['main', 'default'], win = 'main', list = [MAIN, LAPTOP], kept = 'main', scope = false, answers = {}, session = 's1', follows = true, connections, wait = true } = {}) {
  for (const k of ['state', 'connections', 'activeConnectionId', 'newChat', 'openSession', 'profileRoutes']) delete host[k]
  calls.navigate.length = 0; calls.notifyError.length = 0
  const owner = atom(chat && { connectionId: chat[0], profile: chat[1] }); const stored = atom(session); const conn = atom(win)
  const d = { sent: [], chats: [], opened: [], client: [], kept: kept ? { homeGateway: kept } : {}, owner, stored, conn, lists: 0, list }
  d.goto = (gateway, profile = 'default', id = 's9') => { stored.set(id); owner.set({ connectionId: gateway, profile }) }
  host.state = { focusedSessionOwner: owner, focusedStoredSessionId: stored, connectionId: conn, ...(follows ? { gatewayProfile: atom('default') } : {}) }
  host.activeConnectionId = () => conn.get()
  host.connections = () => { d.lists += 1; return connections ? connections(d) : Promise.resolve(d.list) }
  host.profileRoutes = async (id) => ['default', 'other'].map((profile) => ({ connectionId: id, mode: 'remote', profile, targetProfile: profile }))
  host.newChat = async (route) => { d.chats.push(route); d.goto(route.connectionId, route.profile, null) }
  host.openSession = async (id, o) => { d.opened.push([id, o.route]); d.goto(o.route.connectionId, o.route.profile, id) }
  // where Hermes itself sends a call: what the call names, else the focused chat's gateway, or the window's before that change
  const goes = (o) => (o && o.scope && o.scope.connectionId) || (follows && (owner.get() || {}).connectionId) || conn.get()
  const ctx = { id: 'x', storage: { get: (k, v) => d.kept[k] ?? v, set: (k, v) => { d.kept[k] = v } }, ...(scope ? { restFeatures: { scope: true } } : {}),
    rest: (p, o) => { const to = goes(o); d.sent.push([p, to, o]); const a = answers[to]; return typeof a === 'function' ? a(p) : a ? Promise.reject(new Error(a)) : Promise.resolve({ from: to }) } }
  d.ctx = homed(ctx); if (wait) await settle()
  const view = { slots: [], i: 0, effects: [], dirty: false }
  const client = { invalidateQueries: (q) => d.client.push(['read again', ...q.queryKey]), cancelQueries: async (q) => { d.client.push(['stop', ...q.queryKey]) }, resetQueries: (q) => d.client.push(['forget', ...q.queryKey]) }
  // draws until nothing asks for another drawing, as React does
  d.show = () => {
    let tree
    do { view.dirty = false; view.i = 0; globalThis.__view = view; globalThis.__queryClient = client; tree = AtHome({ name: 'Page', page: '/page', root: ['x'], children: 'THE PAGE' }); for (const run of view.effects.splice(0)) run() } while (view.dirty)
    const buttons = {}; let state = ''; let key = null
    const walk = (n) => { if (Array.isArray(n)) n.forEach(walk); else if (n && n.props) { const p = n.props; if (p['data-home']) buttons[p['data-home']] = p; if (p['data-home-state']) state = p['data-home-state']; if (/^page-/.test(n.key || '')) key = n.key; walk(p.children) } }
    walk(tree); const html = renderToString(tree).replace(/<!-- -->/g, '')
    return { html, state, buttons, key, page: html.includes('THE PAGE') }
  }
  d.press = async (name) => { d.show().buttons[name].onClick(); await settle() }
  d.asksToDraw = () => { const was = view.dirty; view.dirty = false; return was }
  d.leave = () => view.slots.forEach((s) => s && s.stop && s.stop())
  return d
}

let passed = 0; let failed = 0
const test = async (name, run) => { try { await run(); passed += 1; console.log(`ok   ${name}`) } catch (e) { failed += 1; console.log(`FAIL ${name}\n       ${String(e && e.message).split('\n').join('\n       ')}`) } }

await test('home: another agent\'s chat on the same gateway changes nothing, and every request names the gateway\'s own profile', async () => {
  const d = await desk({ chat: ['main', 'other'] })
  await d.ctx.rest('/list'); await d.ctx.rest('/list?pack=acme'); await d.ctx.rest('/act', POST)
  assert.deepEqual(d.sent.map(([p]) => p), ['/list?profile=current', '/list?pack=acme&profile=current', '/act?profile=current'])
  assert.deepEqual(d.sent[2][2], POST); assert.deepEqual([d.show().state, d.show().page], ['', true])
})
await test('home: while the chat is on another gateway nothing is read or written there, and the page says where it works', async () => {
  const d = await desk({ chat: ['local', 'default'] })
  await assert.rejects(d.ctx.rest('/list'), /not sent.*This device.*Main/); await assert.rejects(d.ctx.rest('/act', POST), (e) => heldBack(e)); assert.deepEqual(d.sent, [])
  const { html, state, buttons, page } = d.show()
  assert.deepEqual([state, page, Object.keys(buttons)], ['away', false, ['go', 'pick']]); assert.ok(html.includes('The open chat is on This device. Page works on Main.'), html)
})
await test('home: the page follows the open chat by itself, keeps what was open, and reads again when the chat is back', async () => {
  const d = await desk(); const first = d.show(); assert.equal(first.page, true); d.asksToDraw()
  d.goto('local'); assert.equal(d.asksToDraw(), true); const gone = d.show(); assert.deepEqual([gone.state, gone.page, gone.key], ['away', true, first.key])
  assert.deepEqual(d.client, []); d.goto('main'); assert.equal(d.show().state, ''); assert.deepEqual(d.client, [['read again', 'x']])
  d.leave(); assert.deepEqual([d.owner.subs.size, d.stored.subs.size, d.conn.subs.size], [0, 0, 0])
})
await test('home: the button opens a chat at home and this page again, and the way back opens the chat that was left', async () => {
  const d = await desk({ chat: ['local', 'other'] }); await d.press('go')
  assert.deepEqual([d.chats.map((r) => [r.connectionId, r.profile]), calls.navigate], [[['main', 'default']], ['/page']])
  await d.ctx.rest('/list'); assert.equal(d.sent.at(-1)[1], 'main'); assert.deepEqual([d.show().state, d.show().page], ['back', true])
  await d.press('back'); assert.deepEqual(d.opened.map(([id, r]) => [id, r.connectionId, r.profile]), [['s1', 'local', 'other']]); assert.equal(d.show().state, 'away')
})
await test('home: the way back is not offered from a chat not started yet, nor once another chat is open', async () => {
  const empty = await desk({ chat: ['local', 'default'], session: null }); await empty.press('go'); assert.equal(empty.show().state, '')
  const d = await desk({ chat: ['local', 'default'] }); await d.press('go'); assert.equal(d.show().state, 'back'); d.goto('main'); assert.equal(d.show().state, '')
  d.goto('main', 'default', null); assert.equal(d.show().state, '', 'another chat was opened in between')
})
await test('home: a switch that does not happen leaves the page saying where the chat is, with no way back to offer', async () => {
  const d = await desk({ chat: ['local', 'default'] }); host.newChat = async () => {}
  d.show().buttons.go.onClick(); await new Promise((r) => setTimeout(r, 3300)); assert.deepEqual([d.show().state, calls.navigate], ['away', ['/page']])
  d.goto('main', 'default', null); assert.equal(d.show().state, '')
  const thrown = await desk({ chat: ['local', 'default'] }); host.newChat = async () => { throw new Error('no answer') }
  await thrown.press('go'); assert.deepEqual([calls.notifyError.length, calls.navigate.length, thrown.show().state], [1, 0, 'away'])
})
await test('home: picking another gateway is another page from scratch, and the answers of the last one are forgotten', async () => {
  const d = await desk(); const first = d.show(); d.goto('local'); await d.press('pick'); const next = d.show()
  assert.deepEqual([d.kept.homeGateway, next.state, next.page], ['local', '', true]); assert.notEqual(next.key, first.key)
  assert.deepEqual(d.client.slice(0, 2), [['stop', 'x'], ['forget', 'x']]); await d.ctx.rest('/act', POST); assert.equal(d.sent[0][1], 'local')
})
await test('home: an answer that was on its way when the page got another gateway is not used', async () => {
  let answer; const d = await desk({ answers: { main: () => new Promise((r) => { answer = r }) } })
  const late = d.ctx.rest('/list'); await settle(); d.goto('local'); await d.press('pick'); answer({ from: 'main' }); await assert.rejects(late, (e) => heldBack(e))
})
await test('home: with none known the first gateway that answers a read is home, though it is not the primary, and it is kept', async () => {
  const d = await desk({ chat: ['local', 'default'], kept: '' }); await d.ctx.rest('/act', POST); assert.equal(d.kept.homeGateway, undefined)
  await d.ctx.rest('/list'); assert.equal(d.kept.homeGateway, 'local'); d.goto('main'); assert.equal(d.show().state, 'away'); await assert.rejects(d.ctx.rest('/list'), /not sent/)
})
await test('home: with none known, a chat on a gateway without the plugin gets the others to pick from, and then the button', async () => {
  const d = await desk({ chat: ['local', 'default'], kept: '', answers: { local: NOT_FOUND } }); await assert.rejects(d.ctx.rest('/list'))
  const first = d.show(); assert.deepEqual([first.state, first.page, Object.keys(first.buttons)], ['missing', false, ['pick:main']]); assert.ok(first.html.includes('This device has no Page'))
  await d.press('pick:main'); assert.deepEqual([d.kept.homeGateway, d.show().state, d.show().page, Object.keys(d.show().buttons)], ['main', 'away', false, ['go', 'pick']])
})
await test('home: a home without the plugin is said, any other 404 is not, and an answer takes it back', async () => {
  const answers = { main: NOT_FOUND }; const d = await desk({ answers }); await assert.rejects(d.ctx.rest('/list')); assert.deepEqual([d.show().state, Object.keys(d.show().buttons)], ['missing', ['pick:local']])
  delete answers.main; await d.ctx.rest('/list'); assert.equal(d.show().state, '')
  const other = await desk({ answers: { main: '404: {"detail":"no such ticket"}' } }); await assert.rejects(other.ctx.rest('/list')); assert.equal(other.show().state, '')
})
await test('home: a list of gateways that fails or never comes does not open the way to another one, and it is read again', async () => {
  for (const connections of [() => Promise.reject(new Error('no list')), () => new Promise(() => {})]) {
    const d = await desk({ chat: ['local', 'default'], connections, wait: false }); await assert.rejects(d.ctx.rest('/act', POST), /not sent/); assert.deepEqual(d.sent, []); assert.equal(d.show().state, 'away')
    d.goto('main'); await d.ctx.rest('/act', POST); assert.equal(d.sent[0][1], 'main')
    const before = d.lists; const now = Date.now; Date.now = () => now() + 60000
    try { d.ctx.rest('/list').catch(() => {}); await settle(); assert.ok(d.lists > before) } finally { Date.now = now }
  }
})
await test('home: a home taken out of the Desktop\'s list is not replaced by itself: nothing is sent, and the page asks', async () => {
  const d = await desk({ chat: ['local', 'default'], kept: 'old' }); await assert.rejects(d.ctx.rest('/act', POST), /no longer/); await assert.rejects(d.ctx.rest('/list'), /no longer/)
  assert.deepEqual([d.sent, d.kept.homeGateway, d.show().state, d.show().page], [[], 'old', 'gone', false]); await d.press('pick:local'); assert.deepEqual([d.kept.homeGateway, d.show().state], ['local', ''])
})
await test('home: a home missing from one reading of the list is home again when the list has it, and the page reads again', async () => {
  const d = await desk({ list: [LAPTOP] }); assert.equal(d.show().state, 'gone'); await assert.rejects(d.ctx.rest('/list'), /no longer/); d.list = [MAIN, LAPTOP]
  const now = Date.now; Date.now = () => now() + 60000
  try { await assert.rejects(d.ctx.rest('/list'), /no longer/); await settle() } finally { Date.now = now }
  assert.equal(d.show().state, ''); assert.deepEqual(d.client, [['read again', 'x']]); await d.ctx.rest('/act', POST); assert.equal(d.sent[0][1], 'main')
})
await test('home: with an open chat of no known gateway the window\'s own decides, and with neither nothing is sent', async () => {
  const d = await desk({ chat: null, win: 'local' }); await assert.rejects(d.ctx.rest('/act', POST), /This device/)
  const none = await desk({ chat: null, win: null }); await assert.rejects(none.ctx.rest('/act', POST), /does not say yet/); assert.deepEqual([none.sent, Object.keys(none.show().buttons)], [[], ['go']])
  none.conn.set('main'); assert.deepEqual([none.show().state, none.show().page], ['', true]); await none.ctx.rest('/act', POST); assert.equal(none.sent[0][1], 'main')
})
await test('home: on a Hermes that sends calls to the window\'s gateway that one counts, not the open chat\'s', async () => {
  const d = await desk({ chat: ['main', 'default'], win: 'local', follows: false }); await assert.rejects(d.ctx.rest('/act', POST), /not sent/); assert.deepEqual([d.sent, Object.keys(d.show().buttons)], [[], ['go', 'pick']]); assert.ok(d.show().html.includes('This window is connected to This device.'))
  const ok = await desk({ chat: ['local', 'default'], follows: false }); await ok.ctx.rest('/act', POST); assert.equal(ok.sent[0][1], 'main')
  const learns = await desk({ chat: ['main', 'default'], win: 'local', follows: false, kept: '' }); await learns.ctx.rest('/list'); assert.equal(learns.kept.homeGateway, 'local')
})
await test('home: a Hermes that lets a call name its gateway sends every one home, with or without the list, and no notice', async () => {
  for (const connections of [undefined, () => Promise.reject(new Error('no list'))]) {
    const d = await desk({ chat: ['local', 'default'], scope: true, connections }); assert.equal(d.show().state, ''); await d.ctx.rest('/act', POST)
    assert.deepEqual(d.sent[0], ['/act?profile=current', 'main', { ...POST, scope: { connectionId: 'main', profile: 'default' } }])
  }
})
await test('home: a Desktop that names no gateways works as before', async () => {
  const d = await desk({ chat: ['local', 'default'] }); delete host.connections; d.ctx = homed(Object.getPrototypeOf(d.ctx))
  await d.ctx.rest('/list'); assert.equal(d.sent.length, 1); assert.deepEqual([d.show().state, d.ctx.id], ['', 'x'])
})
console.log(`\nhome: ${passed + failed} tests · ${passed} passed · ${failed} failed`)
process.exit(failed ? 1 : 0)
