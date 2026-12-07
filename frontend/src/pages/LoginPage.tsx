import React, { useEffect, useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { Eye, EyeOff, KeyRound, Moon, ShieldCheck, Sun } from 'lucide-react';
import { apiClient, getApiBaseUrl, SESSION_EXPIRED_KEY } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { useTheme } from '../theme/ThemeContext';

export function LoginPage() {
  const { user, login } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();

  const [loginMode, setLoginMode] = useState<'user' | 'admin'>('user');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [bootstrapMode, setBootstrapMode] = useState(false);
  const [signupMode, setSignupMode] = useState(false);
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
      } else if (signupMode && loginMode === 'user') {
        await apiClient.post('/auth/register', { username: username.trim(), password });
        setInfo('Citizen account created. Signing in...');
      }
      await login(username, password);
      navigate(loginMode === 'admin' ? '/' : '/citizen', { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="min-h-screen flex items-center justify-center p-5"
      style={{ backgroundColor: 'var(--bg)', color: 'var(--text-primary)' }}
    >
      <div className="w-full max-w-md awaaz-card space-y-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div
              className="p-2.5 awaaz-control"
              style={{ backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }}
            >
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <h1 className="font-editorial text-2xl leading-none">AWAAZ Portal</h1>
              <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>
                Citizen Services &amp; Governance Operations
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle theme"
            className="p-2 awaaz-control"
            style={{ backgroundColor: 'var(--secondary)', color: 'var(--secondary-fg)' }}
          >
            {theme === 'light' ? <Moon className="w-4 h-4" /> : <Sun className="w-4 h-4" />}
          </button>
        </div>

        <div
          className="grid grid-cols-2 p-1 awaaz-control text-xs font-semibold"
          style={{ backgroundColor: 'var(--secondary)' }}
        >
          <button
            type="button"
            onClick={() => {
              setLoginMode('user');
              setBootstrapMode(false);
              setError(null);
            }}
            className="py-2 awaaz-control transition-colors"
            style={
              loginMode === 'user'
                ? { backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }
                : { color: 'var(--text-secondary)' }
            }
          >
            User Login
          </button>
          <button
            type="button"
            onClick={() => {
              setLoginMode('admin');
              setSignupMode(false);
              setError(null);
            }}
            className="py-2 awaaz-control transition-colors"
            style={
              loginMode === 'admin'
                ? { backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }
                : { color: 'var(--text-secondary)' }
            }
          >
            Admin Login
          </button>
        </div>

        {error && (
          <div
            role="alert"
            className="awaaz-control px-3.5 py-2.5 text-xs font-medium"
            style={{
              border: '1px solid var(--error)',
              color: 'var(--error)',
              backgroundColor: 'var(--surface-elevated)',
            }}
          >
            {error}
          </div>
        )}
        {info && (
          <div
            className="awaaz-control px-3.5 py-2.5 text-xs font-medium"
            style={{
              border: '1px solid var(--success)',
              color: 'var(--success)',
              backgroundColor: 'var(--surface-elevated)',
            }}
          >
            {info}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="login-username"
              className="block text-xs font-semibold mb-1.5"
              style={{ color: 'var(--text-secondary)' }}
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
              className="w-full awaaz-control px-3.5 py-2.5 text-sm focus:outline-none"
              style={{
                backgroundColor: 'var(--surface-elevated)',
                border: '1px solid var(--border)',
                color: 'var(--text-primary)',
              }}
              placeholder={loginMode === 'admin' ? 'administrator_id' : 'citizen@example.com'}
            />
          </div>

          <div>
            <label
              htmlFor="login-password"
              className="block text-xs font-semibold mb-1.5"
              style={{ color: 'var(--text-secondary)' }}
            >
              Password
            </label>
            <div className="relative">
              <input
                id="login-password"
                type={showPassword ? 'text' : 'password'}
                required
                minLength={signupMode || bootstrapMode ? 8 : 6}
                autoComplete={signupMode || bootstrapMode ? 'new-password' : 'current-password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full awaaz-control pl-3.5 pr-10 py-2.5 text-sm focus:outline-none"
                style={{
                  backgroundColor: 'var(--surface-elevated)',
                  border: '1px solid var(--border)',
                  color: 'var(--text-primary)',
                }}
                placeholder="••••••••"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                className="absolute inset-y-0 right-0 flex items-center px-3"
                style={{ color: 'var(--text-secondary)' }}
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {bootstrapMode && (
            <div>
              <label
                htmlFor="bootstrap-secret"
                className="block text-xs font-semibold mb-1.5"
                style={{ color: 'var(--text-secondary)' }}
              >
                Bootstrap Secret (if configured)
              </label>
              <input
                id="bootstrap-secret"
                type="password"
                value={bootstrapSecret}
                onChange={(e) => setBootstrapSecret(e.target.value)}
                className="w-full awaaz-control px-3.5 py-2.5 text-sm focus:outline-none"
                style={{
                  backgroundColor: 'var(--surface-elevated)',
                  border: '1px solid var(--border)',
                  color: 'var(--text-primary)',
                }}
                placeholder="X-Bootstrap-Secret"
              />
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full awaaz-control py-2.5 text-xs font-bold uppercase tracking-wider transition-opacity disabled:opacity-50"
            style={{ backgroundColor: 'var(--primary)', color: 'var(--primary-fg)' }}
          >
            {submitting
              ? 'Authenticating...'
              : bootstrapMode
              ? 'Bootstrap Admin & Sign In'
              : signupMode && loginMode === 'user'
              ? 'Create Citizen Account & Sign In'
              : loginMode === 'admin'
              ? 'Sign In to Admin Console'
              : 'Sign In to Citizen Portal'}
          </button>
        </form>

        <div className="pt-3 space-y-2 text-xs" style={{ borderTop: '1px solid var(--border)', color: 'var(--text-secondary)' }}>
          <div className="flex items-center justify-between">
            <button
              type="button"
              onClick={() => setRecoveryInfoOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 font-semibold"
              style={{ color: 'var(--text-primary)' }}
            >
              <KeyRound className="w-3.5 h-3.5" />
              {recoveryInfoOpen ? 'Hide recovery instructions' : 'Forgot admin password?'}
            </button>
            {loginMode === 'user' && (
              <button
                type="button"
                onClick={() => {
                  setSignupMode((prev) => !prev);
                  setError(null);
                  setInfo(null);
                }}
                className="font-semibold"
                style={{ color: 'var(--text-primary)' }}
              >
                {signupMode ? 'Back to Sign In' : 'Create Citizen Account'}
              </button>
            )}
            {loginMode === 'admin' && (
              <button
                type="button"
                onClick={() => {
                  setBootstrapMode(!bootstrapMode);
                  setError(null);
                }}
                className="font-semibold"
                style={{ color: 'var(--text-primary)' }}
              >
                {bootstrapMode ? 'Back to Sign In' : 'Bootstrap Admin'}
              </button>
            )}
          </div>

          {recoveryInfoOpen && (
            <div className="awaaz-control p-3 text-[11px] space-y-1" style={{ backgroundColor: 'var(--secondary)' }}>
              <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>
                Controlled Local Admin Recovery
              </p>
              <p>Run on the backend host to reset the existing administrator password:</p>
              <code className="block rounded px-2 py-1 font-mono text-[10px]" style={{ backgroundColor: 'var(--surface)' }}>
                cd backend &amp;&amp; python3 -m app.scripts.reset_admin_password
              </code>
            </div>
          )}

          <div className="text-[11px] font-mono truncate" title={getApiBaseUrl()}>
            API: {getApiBaseUrl()}
          </div>
        </div>
      </div>
    </div>
  );
}
