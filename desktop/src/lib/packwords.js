// What a pack may word or name its own way. Each helper takes what a route sent and falls back to the kernel's own
// words where it sent none, so a page on an older kernel reads as it always did.

// ---------- a test run's names (the /qa route's `names`) ----------
export const RUN_NAMES = { title: 'Test Run', results: 'test-results.md', evidence: 'evidences', plan: 'test-scenarios.md' }
export const runNames = (names) => ({ ...RUN_NAMES, ...Object.fromEntries(Object.entries(names || {}).filter(([k, v]) => k in RUN_NAMES && typeof v === 'string' && v)) })
const escapeRe = (s) => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
// a results row links its proof as <evidence folder>/<file>: the file's path inside that folder
export const evidenceRel = (rel, evidence) => String(rel).replace(new RegExp('^\\.?\\/?' + escapeRe(evidence) + '\\/'), '')
