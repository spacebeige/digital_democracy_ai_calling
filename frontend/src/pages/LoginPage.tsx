import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ShieldCheck } from 'lucide-react';
import { apiClient } from '../api/client';
import { useAuth } from '../auth/AuthContext';

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [bootstrapMode, setBootstrapMode] = useState(false);
  const [bootstrapSecret, setBootstrapSecret] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setSubmitting(true);
    try {
      if (bootstrapMode) {
        await apiClient.post(
          '/auth/bootstrap',
          { username, password },
          bootstrapSecret ? { headers: { 'X-Bootstrap-Secret': bootstrapSecret } } : undefined
        );
        setInfo('Initial admin account created. Signing in...');
      }
      await login(username, password);
      navigate('/');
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
          <div className="mb-4 rounded border border-red-900/60 bg-red-950/40 px-3 py-2 text-xs text-red-200">
            {error}
          </div>
        )}
        {info && (
          <div className="mb-4 rounded border border-emerald-900/60 bg-emerald-950/40 px-3 py-2 text-xs text-emerald-200">
            {info}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="block text-[11px] font-mono uppercase text-slate-400 mb-1">
              Username
            </label>
            <input
              type="text"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
              placeholder="operator_id"
            />
          </div>

          <div>
            <label className="block text-[11px] font-mono uppercase text-slate-400 mb-1">
              Password
            </label>
            <input
              type="password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
              placeholder="••••••••"
            />
          </div>

          {bootstrapMode && (
            <div>
              <label className="block text-[11px] font-mono uppercase text-slate-400 mb-1">
                Bootstrap Secret (if configured)
              </label>
              <input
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
            {submitting ? 'Authenticating...' : bootstrapMode ? 'Bootstrap Admin & Sign In' : 'Sign In'}
          </button>
        </form>

        <div className="mt-4 pt-3 border-t border-slate-800 flex items-center justify-between text-[11px] text-slate-400">
          <span>{bootstrapMode ? 'Initial DB setup only' : 'Need initial admin?'}</span>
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
      </div>
    </div>
  );
}
