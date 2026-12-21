import { useState, type FormEvent } from 'react'
import { login, register, setToken, type UserInfo } from '../api'

interface AuthPanelProps {
  onAuthenticated: (user: UserInfo) => void
}

export function AuthPanel({ onAuthenticated }: AuthPanelProps) {
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (submitting) return

    setSubmitting(true)
    setError(null)
    try {
      const res =
        mode === 'login' ? await login(email, password) : await register(email, password)
      setToken(res.access_token)
      onAuthenticated(res.user)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto mt-10 max-w-md rounded-2xl border border-white/10 bg-slate-900/75 p-6 shadow-2xl backdrop-blur-md">
      <div className="mb-5 flex rounded-xl border border-white/10 bg-black/30 p-1">
        <button
          type="button"
          onClick={() => {
            setMode('login')
            setError(null)
          }}
          className={`flex-1 rounded-lg py-1.5 text-sm font-medium transition ${
            mode === 'login'
              ? 'bg-gradient-to-r from-indigo-500 to-blue-500 text-white shadow'
              : 'text-slate-400 hover:text-white'
          }`}
        >
          Sign in
        </button>
        <button
          type="button"
          onClick={() => {
            setMode('register')
            setError(null)
          }}
          className={`flex-1 rounded-lg py-1.5 text-sm font-medium transition ${
            mode === 'register'
              ? 'bg-gradient-to-r from-indigo-500 to-blue-500 text-white shadow'
              : 'text-slate-400 hover:text-white'
          }`}
        >
          Create account
        </button>
      </div>

      <h2 className="text-base font-semibold text-white">
        {mode === 'login' ? 'Welcome back' : 'Create your DocPilot account'}
      </h2>
      <p className="mt-1 text-xs text-slate-400">
        {mode === 'login'
          ? 'Sign in to access your uploaded PDFs and ask questions.'
          : 'Your documents are private and isolated to your account.'}
      </p>

      <form onSubmit={handleSubmit} className="mt-5 space-y-4">
        <div>
          <label htmlFor="auth-email" className="block text-xs font-medium text-slate-300">
            Email
          </label>
          <input
            id="auth-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className="mt-1.5 w-full rounded-xl border border-white/10 bg-black/30 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition focus:border-indigo-400/60 focus:ring-2 focus:ring-indigo-500/20"
          />
        </div>

        <div>
          <label htmlFor="auth-password" className="block text-xs font-medium text-slate-300">
            Password
          </label>
          <input
            id="auth-password"
            type="password"
            required
            minLength={6}
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="At least 6 characters"
            className="mt-1.5 w-full rounded-xl border border-white/10 bg-black/30 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 outline-none transition focus:border-indigo-400/60 focus:ring-2 focus:ring-indigo-500/20"
          />
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded-xl bg-gradient-to-r from-indigo-500 to-blue-500 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/25 transition hover:from-indigo-400 hover:to-blue-400 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {submitting
            ? mode === 'login'
              ? 'Signing in...'
              : 'Creating account...'
            : mode === 'login'
              ? 'Sign in'
              : 'Create account'}
        </button>
      </form>
    </div>
  )
}
