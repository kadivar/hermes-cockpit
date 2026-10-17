import { useState, useEffect, useRef } from 'react'
import { useQuery, CTX, h, sub, mono, stroke, btn, ago, post } from '../lib/sdk.js'

function stripAnsi(text) {
  return String(text || '').replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, '').replace(/\x1b\][^\x07]*(?:\x07|\x1b\\)/g, '')
}
function keyOf(event) {
  if (event.key === 'Enter') return '\r'
  if (event.key === 'Backspace') return '\x7f'
  if (event.key === 'Tab') return '\t'
  if (event.key === 'ArrowUp') return '\x1b[A'
  if (event.key === 'ArrowDown') return '\x1b[B'
  if (event.key === 'ArrowRight') return '\x1b[C'
  if (event.key === 'ArrowLeft') return '\x1b[D'
  if (event.key.length === 1) return event.key
  return ''
}

// ---------- chat with the ticket's coding tool: a terminal in a modal, one persistent session per ticket ----------
function TerminalModal({ ticket, from, card, onClose }) {
  useEffect(() => { window.__cockpitModalOpen = true; return () => { window.__cockpitModalOpen = false } }, [])
  const [state, setState] = useState({ phase: 'opening' }); const [confirmReset, setConfirmReset] = useState(false); const [screen, setScreen] = useState('')
  const off = useRef(0); const box = useRef(null)
  const open = async (reset) => {
    setState({ phase: 'opening' })
    try {
      const r = await post('/chat-open', { ticket, from: from || undefined, card: card || undefined, reset: Boolean(reset), cols: 120, rows: 36 })
      off.current = r.offset || 0
      setScreen(stripAnsi(r.text || ''))
      setState({ phase: 'open', ...r })
    } catch (e) { setState({ phase: 'error', error: String(e.message || e) }) }
  }
  useEffect(() => { open(false) }, [ticket])
  useEffect(() => {
    if (state.phase !== 'open') return
    let stop = false
    const tick = async () => {
      if (stop) return
      try {
        const r = await CTX.rest(`/chat-read?ticket=${encodeURIComponent(ticket)}&offset=${off.current}`)
        if (stop) return
        if (r.text) { off.current = r.offset; setScreen((prev) => (prev + stripAnsi(r.text)).slice(-200000)) }
        if (r.gone || r.alive === false) { setState((s) => ({ ...s, phase: 'ended' })); return }
      } catch (e) {}
      setTimeout(tick, 120)
    }
    tick()
    return () => { stop = true }
  }, [state.phase, ticket])
  useEffect(() => { if (box.current) box.current.scrollTop = box.current.scrollHeight }, [screen])
  const onKey = async (event) => {
    const text = keyOf(event)
    if (!text) return
    event.preventDefault()
    try { await post('/chat-write', { ticket, text }) } catch (err) { setState((s) => ({ ...s, phase: 'error', error: String(err.message || err) })) }
  }
  useEffect(() => { const k = (e) => { if (e.key === 'Escape' && e.target === document.body) onClose() }; window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k) }, [])
  const st = state
  return h('div', { onClick: onClose, style: { position: 'fixed', inset: 0, zIndex: 1000, background: 'rgba(0,0,0,.72)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '2vh 2vw' } },
    h('div', { onClick: (e) => { e.stopPropagation(); if (box.current) box.current.focus() }, className: 'rounded-lg border flex flex-col', style: { borderColor: stroke, background: '#0d1117', width: '96vw', height: '96vh', overflow: 'hidden' } },
      h('div', { className: 'flex items-center gap-2 px-3 py-1.5 text-xs', style: { borderBottom: `1px solid ${stroke}`, background: 'var(--ui-bg-elevated, #1e1e1e)' } },
        h('span', { className: 'font-medium' }, ticket === 'own' ? 'coding tool · yours' : `${ticket} · coding tool`),
        st.session ? h('span', { style: mono, title: 'your session for this ticket; it persists until the flow ends' }, st.session.slice(0, 8)) : null,
        st.cwd ? h('span', { style: { ...mono, ...sub }, title: st.cwd }, st.cwd) : null,
        st.phase === 'open' ? h('span', { style: { color: st.alive ? 'var(--ui-success, #2a9d5c)' : 'var(--ui-warning, #c98a00)' } }, st.attached ? '● re-attached' : '● started') : st.phase === 'ended' ? h('span', { style: { color: 'var(--ui-warning, #c98a00)' } }, 'the process ended · open again to resume') : st.phase === 'error' ? h('span', { style: { color: 'var(--ui-danger, #d33)' } }, st.error) : h('span', { style: sub }, 'opening…'),
        h('span', { className: 'ml-auto flex items-center gap-1' },
          st.phase === 'ended' ? btn('Resume', () => open(false), { accent: true }) : null,
          confirmReset ? h('span', { className: 'flex items-center gap-1' }, h('span', { style: { color: 'var(--ui-warning, #c98a00)' } }, 'start a new chat from the latest run? this one stays on disk'), btn('Yes', () => { setConfirmReset(false); open(true) }, { danger: true }), btn('No', () => setConfirmReset(false))) : btn('Start over from latest run', () => setConfirmReset(true), { title: 'fork a new chat from the most recent lane run; the current chat is kept in qa/<ticket>/chat.json under previous' }),
          btn('End process', async () => { try { await post('/chat-end', { ticket }); setState((s) => ({ ...s, phase: 'ended' })) } catch (e) {} }, { title: 'stop the terminal process; the conversation stays and resumes next time' }),
          btn('✕ close', onClose, { title: 'hide the terminal; the chat keeps running' }))),
      h('pre', { ref: box, tabIndex: 0, autoFocus: true, onKeyDown: onKey, className: 'm-0 flex-1 overflow-auto p-2 outline-none', style: { ...mono, whiteSpace: 'pre-wrap', background: '#0d1117', color: '#d0d7de', minHeight: 0 }, title: 'type here; this is a shell in ' + (st.cwd || 'the workspace') }, screen || ' ')))
}
// a button that opens the ticket's coding chat; shows whether one exists already
function ChatButton({ ticket, from, card, label }) {
  // on every card and ticket: the chat attaches to the best coding tool session by itself (the card's own run, else the ticket's latest run, else a fresh one)
  const [open, setOpen] = useState(false)
  const q = useQuery({ queryKey: ['cockpit', 'chat-state', ticket, card || ''], queryFn: () => CTX.rest('/chat-state?ticket=' + encodeURIComponent(ticket) + (card ? '&card=' + encodeURIComponent(card) : '')), refetchInterval: 15000, retry: 0, enabled: Boolean(ticket) })
  if (!ticket) return null
  const st = q.data || {}; const best = st.best || {}
  const text = label || (st.exists ? (st.running ? '● Chat' : 'Chat') : 'Chat')
  const title = ticket === 'own' ? 'your own coding tool in the workspace, like one started in a shell: outside every flow, one conversation that persists and resumes here' : st.exists ? `your session ${(st.session || '').slice(0, 8)} (${st.forked_source ? 'forked from ' + st.forked_source : 'fresh'}), since ${st.created ? ago(st.created) + ' ago' : ''}`
    : best.session ? `opens an interactive coding tool forked from ${best.source} (${best.session.slice(0, 8)}, its full context); the chat persists until the flow ends` : `opens a fresh interactive coding tool in ${best.cwd || 'the ticket folder'}; the chat persists until the flow ends`
  return h('span', null, btn(text, () => setOpen(true), { accent: !st.exists, title }),
    open ? h(TerminalModal, { ticket, from, card, onClose: () => setOpen(false) }) : null)
}

export { ChatButton, TerminalModal }
