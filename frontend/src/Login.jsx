import React, { useEffect, useState } from 'react'
import { api, session } from './api.js'

// Sign-in box in the top bar. Anonymous users are Viewers (read only).
export default function Login() {
  const [user, setUser] = useState(session.user())
  const [open, setOpen] = useState(false)
  const [u, setU] = useState('')
  const [p, setP] = useState('')
  const [err, setErr] = useState(null)
  useEffect(() => {
    const f = () => setUser(session.user())
    window.addEventListener('msedcl:auth', f)
    api.me().then((m) => {
      if (m.auth_disabled) session.save('', m)
      else if (session.user() && (!m.authenticated || !session.token())) session.clear()
    }).catch(() => {})
    return () => window.removeEventListener('msedcl:auth', f)
  }, [])
  async function submit(e) {
    e.preventDefault(); setErr(null)
    try {
      const r = await api.login(u.trim(), p)
      session.save(r.token, r.user); setOpen(false); setP('')
    } catch (x) { setErr(x.message) }
  }
  if (user?.auth_disabled) return null
  if (user) {
    return (
      <div className="login">
        <span className={`role r-${user.role}`}>{user.role === 'admin' ? 'Administrator' : user.role === 'editor' ? 'Editor' : 'Viewer'}</span>
        <b>{user.display_name || user.username}</b>
        <a onClick={() => session.clear()}>sign out</a>
      </div>
    )
  }
  return (
    <div className="login">
      <span className="role r-viewer">Viewer (read only)</span>
      <a onClick={() => setOpen(!open)}>sign in to edit</a>
      {open && (
        <form className="login-box" onSubmit={submit}>
          <input autoFocus placeholder="user name" value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" />
          <input placeholder="password" type="password" value={p} onChange={(e) => setP(e.target.value)} autoComplete="current-password" />
          <button className="btn" type="submit">Sign in</button>
          {err && <div className="pv-err">{err}</div>}
        </form>
      )}
    </div>
  )
}
