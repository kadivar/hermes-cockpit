// SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
// SPDX-License-Identifier: AGPL-3.0-or-later

// Every request of the page names the gateway's own profile (src/lib/home.js). The stand-ins for Hermes's `ctx.rest` take that
// off again, so a test reads the path the page asked for; a request that names none fails the test that made it.
export const pinned = (path) => {
  if (!/[?&]profile=current$/.test(path)) throw new Error(`${path}: names no profile`)
  return path.replace(/[?&]profile=current$/, '')
}
