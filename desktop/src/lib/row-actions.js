// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later

// The buttons a plugin's Inbox row can offer. An action is {label, hint, danger} and one of the fields below, which
// says what a press does. A new kind of button is a new entry here and a line in docs/plugins.md ("Its Inbox rows").
import { host } from './sdk.js'
import { copy } from './secret.js'

export const ROW_ACTIONS = {
  // handed back to the plugin that wrote the row
  act: (action, { send }) => send(),
  href: (action) => host.navigate(action.href),
  copy: (action) => copy(action.copy, 'text'),
}

// The actions a pane can draw, each with its place in the row's own list: a press is sent by that place, so one that
// is left out must not move the others.
export const drawable = (actions) => (actions || [])
  .map((action, place) => ({ action, place, kind: action && action.label ? Object.keys(ROW_ACTIONS).find((k) => action[k]) : undefined }))
  .filter((x) => x.kind)
