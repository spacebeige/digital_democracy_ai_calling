import React, { useEffect, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { Eye, EyeOff, KeyRound, ShieldCheck } from 'lucide-react';
import { apiClient, getApiBaseUrl, SESSION_EXPIRED_KEY } from '../api/client';
import { useAuth } from '../auth/AuthContext';

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();

  const [loginMode, setLoginMode] = useState<'user' | 'admin'>('user');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [bootstrapMode, setBootstrapMode] = useState(false);
  const [recoveryInfoOpen, setRecoveryInfoOpen] = useState(false);
  const [bootstrapSecret, setBootstrapSecret] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (sessionStorage.getItem(SESSION_EXPIRED_KEY) === '1') {
      sessionStorage.removeItem(SESSION_EXPIRED_KEY);
      setError('Your session expired or became invalid. Please sign in again.');
    }
  }, []);

  if (user) {
    return <Navigate to={user.role === 'CITIZEN' ? '/citizen' : '/'} replace />;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setSubmitting(true);
    try {
      if (bootstrapMode) {
        await apiClient.post(
          '/auth/bootstrap',
          { username: username.trim(), password },
          bootstrapSecret ? { headers: { 'X-Bootstrap-Secret': bootstrapSecret } } : undefined
        );
        setInfo('Initial admin account created. Signing in...');
      }
      await login(username, password);
      navigate('/', { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 flex items-center justify-center p-4">
      <div className="w-full max-w-sm rounded border border-slate-800 bg-slate-900 p-6 shadow-xl">
        <div className="flex items-center gap-2.5 mb-5">
          <div className="p-2 rounded bg-slate-800 border border-slate-700 text-sky-400">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-wide uppercase text-slate-100">
              Digital Democracy AI
            </h1>
            <p className="text-xs text-slate-400">Operations &amp; Grievance Console</p>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="mb-4 rounded border border-red-900/60 bg-red-950/40 px-3 py-2 text-xs text-red-200"
          >
            {error}
          </div>
        )}
        {info && (
          <div className="mb-4 rounded border border-emerald-900/60 bg-emerald-950/40 px-3 py-2 text-xs text-emerald-200">
            {info}
          </div>
        )}

        <div className="mb-4 grid grid-cols-2 rounded border border-slate-800 bg-slate-950 p-1 text-[11px] font-semibold">
          <button
            type="button"
            onClick={() => {
              setLoginMode('user');
              setBootstrapMode(false);
              setError(null);
            }}
            className={`rounded py-1.5 transition-colors ${
              loginMode === 'user' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            User Login
          </button>
          <button
            type="button"
            onClick={() => {
              setLoginMode('admin');
              setError(null);
            }}
            className={`rounded py-1.5 transition-colors ${
              loginMode === 'admin' ? 'bg-slate-800 text-sky-300' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            Admin Login
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label
              htmlFor="login-username"
              className="block text-[11px] font-mono uppercase text-slate-400 mb-1"
            >
              Username or Email
            </label>
            <input
              id="login-username"
              type="text"
              required
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
              placeholder="admin_username"
            />
          </div>

          <div>
            <label
              htmlFor="login-password"
              className="block text-[11px] font-mono uppercase text-slate-400 mb-1"
            >
              Password
            </label>
            <div className="relative">
              <input
                id="login-password"
                type={showPassword ? 'text' : 'password'}
                required
                minLength={6}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-950 pl-3 pr-9 py-2 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                placeholder="••••••••"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                className="absolute inset-y-0 right-0 flex items-center px-2.5 text-slate-400 hover:text-slate-200"
              >
                {showPassword ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>

          {bootstrapMode && (
            <div>
              <label
                htmlFor="bootstrap-secret"
                className="block text-[11px] font-mono uppercase text-slate-400 mb-1"
              >
                Bootstrap Secret (if configured)
              </label>
              <input
                id="bootstrap-secret"
                type="password"
                value={bootstrapSecret}
                onChange={(e) => setBootstrapSecret(e.target.value)}
                className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                placeholder="X-Bootstrap-Secret"
              />
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-50 py-2 text-xs font-semibold uppercase tracking-wider text-white transition-colors"
          >
            {submitting
              ? 'Authenticating...'
              : bootstrapMode
              ? 'Bootstrap Admin & Sign In'
              : 'Sign In'}
          </button>
        </form>

        <div className="mt-4 pt-3 border-t border-slate-800 space-y-2 text-[11px] text-slate-400">
          <div className="flex items-center justify-between">
            <button
              type="button"
              onClick={() => setRecoveryInfoOpen((prev) => !prev)}
              className="inline-flex items-center gap-1 text-slate-300 hover:text-sky-300 font-medium"
            >
              <KeyRound className="w-3 h-3" />
              {recoveryInfoOpen ? 'Hide recovery instructions' : 'Forgot admin password?'}
            </button>
            <button
              type="button"
              onClick={() => {
                setBootstrapMode(!bootstrapMode);
                setError(null);
              }}
              className="text-sky-400 hover:text-sky-300 font-medium"
            >
              {bootstrapMode ? 'Back to Sign In' : 'Bootstrap Admin'}
            </button>
          </div>

          {recoveryInfoOpen && (
            <div className="rounded border border-slate-800 bg-slate-950/70 p-2.5 text-[11px] text-slate-300 space-y-1">
              <p className="font-medium text-slate-200">Controlled Local Admin Recovery</p>
              <p>Run the local recovery CLI on the backend host to set a new password securely:</p>
              <code className="block rounded bg-slate-900 px-2 py-1 font-mono text-[10px] text-sky-300">
                cd backend &amp;&amp; python3 -m app.scripts.reset_admin_password
              </code>
            </div>
          )}

          <div className="text-[10px] font-mono text-slate-500 truncate" title={getApiBaseUrl()}>
            API: {getApiBaseUrl()}
          </div>
        </div>
      </div>
    </div>
  );
}
