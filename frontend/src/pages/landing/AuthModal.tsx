import { useEffect, useId, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { api, describeError } from '../../api/client'
import { writeSession } from '../../session'

export function AuthModal({
  open,
  onClose,
  next = '/tools/ontology',
}: {
  open: boolean
  onClose: () => void
  next?: string
}) {
  const navigate = useNavigate()
  const titleId = useId()
  const emailRef = useRef<HTMLInputElement>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const destination = next.startsWith('/') && !next.startsWith('//') ? next : '/tools/ontology'

  useEffect(() => {
    if (!open) return
    setError(null)
    const t = window.setTimeout(() => emailRef.current?.focus(), 40)
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.clearTimeout(t)
      window.removeEventListener('keydown', onKey)
    }
  }, [open, onClose])

  if (!open) return null

  const submit = async () => {
    if (!email.trim() || !password.trim()) return
    setBusy(true)
    setError(null)
    try {
      await api.login(email.trim(), password.trim())
      writeSession(email.trim())
      onClose()
      navigate(destination, { replace: true })
    } catch (e) {
      setError(describeError(e).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="lp-auth" role="presentation" onClick={onClose}>
      <div
        className="lp-auth__panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onClick={(e) => e.stopPropagation()}
      >
        <button type="button" className="lp-auth__close" aria-label="Close" onClick={onClose}>
          <X size={18} />
        </button>
        <div className="lp-auth__brand">
          <img src="/ey-com-logo.png" alt="EY" width={40} height={40} />
          <div>
            <p className="lp-auth__kicker">Strata</p>
            <h2 id={titleId}>Sign in</h2>
          </div>
        </div>
        <p className="lp-auth__lead">
          Enter your credentials to open your workspace — ontology, knowledge graph, semantic layer and context.
        </p>
        <form
          className="lp-auth__form"
          onSubmit={(e) => {
            e.preventDefault()
            void submit()
          }}
        >
          <label>
            Email
            <input
              ref={emailRef}
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {error ? <p className="lp-auth__error" role="alert">{error}</p> : null}
          <button
            type="submit"
            className="lp-btn lp-btn--primary lp-btn--block"
            disabled={busy || !email.trim() || !password.trim()}
          >
            {busy ? 'Signing in…' : 'Continue'}
          </button>
        </form>
      </div>
    </div>
  )
}
