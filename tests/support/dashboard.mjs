// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later
import assert from "node:assert/strict"
import { PANES, createPage, formPack, kickoffRequest, loadScreen, publishRequest } from "../../dashboard/src/page.js"

const screen = {
  name: "acme",
  display_name: "Chat",
  gateway: "running",
  need_you: 2,
  capacity: { intake: 1, test: 0 },
  inbox: [
    { kind: "publish", id: "TASK-1/001-push-branch", ticket: "TASK-1", lane: "gatekeeper", summary: "ship it", ask: "", options: [] },
    { kind: "fix watcher", id: "ci-watch", ticket: "", lane: "", summary: "the run timed out", ask: "", options: [] },
  ],
  outbox: [
    { id: "TASK-1/001-push-branch", type: "push-branch", status: "endorsed", ticket: "TASK-1", lane: "worker-1", summary: "ship it" },
  ],
  board_cards: [{ id: "c1", title: "TASK-1: intake", lane: "intake", status: "ready" }],
  live: [{ lane: "intake", kind: "intake", open: 1 }, { lane: "worker-1", kind: "worker", open: 0 }],
  tickets: [{ ticket: "TASK-1", intents: ["TASK-1/001-push-branch"], plan: ["Brief"] }],
  qa: ["TASK-1/plan.md"],
  platform: { hidden: false, text: "repos: api" },
  usage: { budget: { monthly_usd: 0, plan_window_max_pct: 90 }, shared_chrome_hours: 4 },
  settings: { seats: { intake: 1, slots: 1, reviewer: 1, analyst: 1 } },
  chat: { display_name: "Chat", sessions: ["TASK-1"] },
}

let payload = screen
const asked = []
const fetchJSON = async (url, init) => {
  asked.push(url)
  if (url.endsWith("/screen")) return payload
  if (url.endsWith("/publish")) {
    assert.equal(JSON.parse(init.body).confirm, "TASK-1/001-push-branch")
    return { ok: true }
  }
  if (url.endsWith("/kickoff")) return { ok: true, title: "TASK-2: review" }
  if (url.endsWith("/setup")) return { ok: true }
  throw new Error("unexpected " + url)
}

assert.equal((await loadScreen(fetchJSON)).name, "acme")
assert.equal(publishRequest("TASK-1/001-push-branch").init.body.includes("confirm"), true)
assert.equal(kickoffRequest("TASK-2", "review").init.method, "POST")
assert.equal(PANES.length, 10)

const slots = []
let cursor = 0
function useState(init) {
  const index = cursor
  cursor += 1
  if (slots.length <= index) slots.push(init)
  return [slots[index], (value) => {
    slots[index] = typeof value === "function" ? value(slots[index]) : value
  }]
}
const effects = []
function useEffect(fn) {
  effects.push(fn)
}
const tree = []
function createElement(type, props, ...children) {
  return { type, props: props || {}, children }
}
function walk(node, into) {
  if (!node) return
  if (Array.isArray(node)) {
    node.forEach((child) => walk(child, into))
    return
  }
  if (typeof node === "string" || typeof node === "number") {
    into.push(String(node))
    return
  }
  into.push(node)
  walk(node.children, into)
}
const Page = createPage({
  React: { createElement },
  hooks: { useState, useEffect },
  fetchJSON,
  components: {
    Card: "Card",
    CardHeader: "CardHeader",
    CardTitle: "CardTitle",
    CardContent: "CardContent",
    Button: "Button",
    Input: "Input",
    Select: "Select",
    SelectOption: "SelectOption",
    Badge: "Badge",
  },
})

function render() {
  cursor = 0
  tree.length = 0
  const root = Page()
  walk(root, tree)
  return tree.map((node) => typeof node === "string" ? node : "").join("\n") + JSON.stringify(tree)
}

Page()
effects[0]()
for (let step = 0; step < 6; step += 1) await Promise.resolve()
let text = render()
assert.match(text, /Inbox/)
assert.match(text, /ship it/)
assert.match(text, /cockpit · 2 need you/)
const publish = tree.find((node) => node.type === "Button" && node.children && node.children.includes("Publish"))
await publish.props.onClick()
text = render()
assert.match(text, /published TASK-1/)

function click(label) {
  const button = tree.find((node) => node.type === "Button" && node.children && node.children.includes(label))
  button.props.onClick()
}
for (const label of ["Outbox", "Board", "Live", "Tickets", "QA", "Platform", "Usage", "Settings", "Chat"]) {
  click(label)
  text = render()
  assert.match(text, new RegExp(label === "QA" ? "QA evidence" : label))
}
click("Tickets")
text = render()
const kick = tree.find((node) => node.type === "Button" && node.children && node.children.includes("Kickoff"))
await kick.props.onClick()
text = render()
assert.match(text, /TASK-2: review/)
click("Settings")
render()
const setup = tree.find((node) => node.type === "Button" && node.children && node.children.includes("Set up"))
await setup.props.onClick()
text = render()
assert.match(text, /setup ok/)
assert.ok(asked.length > 3)
assert.deepEqual(asked.filter((url) => url.includes("pack=")), [], "one pack: no request names a pack")
assert.doesNotMatch(render(), /All packs|\[acme\]/)

// ---------- two packs that share a ticket key and an intent id ----------
const tagged = (rows) => ["acme", "bravo"].flatMap((pack) => rows.map((row) => ({ ...row, pack })))
const two = {
  ...screen,
  need_you: 4,
  inbox: tagged(screen.inbox),
  outbox: tagged(screen.outbox),
  board_cards: tagged(screen.board_cards),
  live: tagged(screen.live),
  tickets: tagged(screen.tickets),
  qa: tagged([{ ticket: "TASK-1/plan.md" }]),
  packs: ["acme", "bravo"],
  default_pack: "acme",
  pack_errors: {},
}
const repos = { acme: { project: "TASK", tracker: "https://jira.acme.test" }, bravo: { project: "NORTH", tracker: "https://jira.north.test" } }
const sent = []
const answer = async (url, init) => {
  sent.push([url, init && init.body])
  const [path, query] = url.split("?")
  const pack = new URLSearchParams(query || "").get("pack")
  if (path.endsWith("/screen")) return pack ? { ...screen, name: pack, board_cards: [{ id: "c1", title: `${pack} card`, status: "ready" }] } : payload
  if (path.endsWith("/repos")) return repos[pack]
  if (path.endsWith("/settings") && !init) return { installation: { default_pack: "gone", packs: ["acme", "bravo"], warning: "the default pack is not bound" }, pack_settings: { name: pack, seats_max: pack === "bravo" ? { intake: 0 } : {} } }
  if (path.endsWith("/kickoff-modes")) return { modes: pack === "bravo" ? [{ mode: "trace-sample", owner: "trace" }] : [] }
  return { ok: true, title: "made" }
}
let address = new URL("https://dashboard.test/cockpit")
globalThis.window = {
  get location() { return address },
  history: { state: null, replaceState: (_state, _title, url) => { address = new URL(url) } },
}
payload = two
slots.length = 0
const Several = createPage({ React: { createElement }, hooks: { useState, useEffect }, fetchJSON: answer, components: Object.fromEntries(["Card", "CardHeader", "CardTitle", "CardContent", "Button", "Input", "Select", "SelectOption", "Badge"].map((name) => [name, name])) })
function draw() {
  cursor = 0
  tree.length = 0
  effects.length = 0
  walk(Several(), tree)
  return tree.map((node) => typeof node === "string" ? node : "").join("\n") + JSON.stringify(tree)
}
async function settle() {
  let out = ""
  for (let round = 0; round < 3; round += 1) {
    draw()
    for (const effect of [...effects]) effect()
    for (let step = 0; step < 8; step += 1) await Promise.resolve()
    out = draw()
  }
  return out
}
const press = (label) => tree.find((node) => node.type === "Button" && node.children && node.children.includes(label)).props.onClick()
const select = (label) => tree.find((node) => node.type === "Select" && node.props["aria-label"] === label)

text = await settle()
assert.match(text, /\[acme\] publish/)
assert.match(text, /\[bravo\] publish/)
assert.match(text, /acme: 2 · bravo: 2/)
assert.ok(select("Pack"), "a filter over the panes of every pack")
const second = tree.filter((node) => node.type === "Button" && node.children && node.children.includes("Publish"))[1]
sent.length = 0
await second.props.onClick()
assert.equal(sent[0][0], "/api/plugins/cockpit/publish?pack=bravo", "a row is published in its own pack")

select("Pack").props.onChange({ target: { value: "bravo" } })
text = await settle()
assert.ok(sent.some(([url]) => url === "/api/plugins/cockpit/screen?pack=bravo"))
assert.doesNotMatch(text, /\[acme\]/)
assert.equal(address.search, "?pack=bravo", "the filter is in the page's address")
press("Outbox")
await settle()
assert.equal(address.search, "", "each pane has its own filter")
press("Inbox")
await settle()
assert.equal(address.search, "?pack=bravo")

press("Board")
text = await settle()
assert.match(text, /acme card/)
assert.doesNotMatch(text, /bravo card/)
assert.doesNotMatch(text, /All packs/, "a board is one pack's")
select("Pack").props.onChange({ target: { value: "bravo" } })
text = await settle()
assert.match(text, /bravo card/)
press("Inbox")
await settle()
press("Board")
text = await settle()
assert.equal(select("Pack").props.value, "acme", "a switcher opens on the default again")

press("Tickets")
text = await settle()
const form = () => select("Pack for the kickoff")
assert.equal(form().props.value, "acme", "the default pack, offered anew")
tree.find((node) => node.type === "Input").props.onChange({ target: { value: "NORTH-7" } })
text = await settle()
assert.equal(form().props.value, "bravo", "the tracker's project names the pack")
sent.length = 0
press("Kickoff")
for (let step = 0; step < 8; step += 1) await Promise.resolve()
assert.equal(sent[0][0], "/api/plugins/cockpit/kickoff?pack=bravo")
const offered = () => tree.filter((node) => node.type === "SelectOption").map((node) => node.props.value)
const modeSelect = () => tree.find((node) => node.type === "Select" && !node.props["aria-label"])
text = await settle()
assert.ok(offered().includes("trace-sample"), "the modes of the chosen pack")
modeSelect().props.onChange({ target: { value: "trace-sample" } })
await settle()
form().props.onChange({ target: { value: "acme" } })
text = await settle()
assert.match(text, /cleared for acme: mode trace-sample/)
assert.equal(modeSelect().props.value, "intake")
press("Kickoff")
for (let step = 0; step < 8; step += 1) await Promise.resolve()
tree.find((node) => node.type === "Input").props.onChange({ target: { value: "NORTH-8" } })
text = await settle()
assert.equal(form().props.value, "bravo", "a pick by hand is for one kickoff")
tree.find((node) => node.type === "Input").props.onChange({ target: { value: "OTHER-1" } })
text = await settle()
assert.equal(form().props.value, "", "no tracker claims it: the form asks")
sent.length = 0
press("Kickoff")
for (let step = 0; step < 8; step += 1) await Promise.resolve()
assert.equal(sent.length, 0, "and nothing is sent until it is answered")

assert.equal(formPack("https://jira.north.test/browse/NORTH-2", "", "acme", Object.entries(repos)), "bravo")
assert.equal(formPack("OTHER-1", "acme", "bravo", Object.entries(repos)), "acme", "a pick by hand stays")

press("Settings")
text = await settle()
assert.match(text, /the default pack is not bound/)
assert.match(text, /Installation \(all packs\)/)
assert.match(text, /no cap of its own/)
select("Pack").props.onChange({ target: { value: "bravo" } })
text = await settle()
assert.match(text, /intake: at most 0/)
select("Pack").props.onChange({ target: { value: "acme" } })
text = await settle()
select("Default pack").props.onChange({ target: { value: "bravo" } })
text = await settle()
sent.length = 0
press("Save default pack")
for (let step = 0; step < 8; step += 1) await Promise.resolve()
assert.equal(sent[0][0], "/api/plugins/cockpit/settings?pack=acme")
assert.deepEqual(JSON.parse(sent[0][1]), { scope: "installation", default_pack: "bravo" })

payload = { ...two, pack_errors: { bravo: "its file does not parse" } }
slots.length = 0
text = await settle()
assert.match(text, /project bravo cannot be read: its file does not parse/)
assert.match(text, /\[acme\] publish/)
console.log("dashboard ok")
