import assert from "node:assert/strict"
import { renderAll } from "../desktop/src/index.js"

const views = renderAll({ displayName: "Chat", rows: [{ kind: "publish" }] })
assert.equal(views.length, 11)
assert.equal(views.find((view) => view.view === "chat").label, "Chat")
assert.equal(views.find((view) => view.view === "inbox").count, 1)
console.log("page ok")
