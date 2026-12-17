import { useState } from 'react';
import type { FormEvent } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth';
import { Btn, Field, inputCls } from '../components/ui';
import { ApiError } from '../lib/api';

export default function LoginPage() {
  const { login, user } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (user?.is_crm_staff) return <Navigate to="/dashboard" replace />;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) { setError('Enter your email and password.'); return; }
    setSubmitting(true);
    try {
      await login(email, password);
      navigate('/dashboard', { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Could not sign in. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen bg-surface">
      <div className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="w-full max-w-md">
          <div className="mb-8 text-center sm:text-left">
            <div className="mb-4 inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-brand font-display text-lg font-extrabold text-white">SH</div>
            <h1 className="font-display text-3xl font-extrabold text-ink">Smart Hardware CRM</h1>
            <p className="mt-1 text-sm text-neutral-600">Sign in with your staff account to manage products, orders, inventory and payments.</p>
          </div>

          <form onSubmit={onSubmit} className="rounded-2xl border border-line bg-white p-6 shadow-sm" noValidate>
            <Field label="Email">
              <input type="email" className={inputCls} value={email} autoComplete="username" placeholder="you@smarthardware.com.np"
                onChange={(e) => setEmail(e.target.value)} required />
            </Field>
            <div className="mt-4">
              <Field label="Password">
                <div className="relative">
                  <input type={showPassword ? 'text' : 'password'} className={`${inputCls} pr-11`} value={password} autoComplete="current-password"
                    placeholder="Enter your password" onChange={(e) => setPassword(e.target.value)} required />
                  <button type="button" className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-neutral-400 hover:text-neutral-600"
                    onClick={() => setShowPassword((s) => !s)} aria-label={showPassword ? 'Hide password' : 'Show password'}>
                    <span className="material-symbols-outlined text-[20px]">{showPassword ? 'visibility_off' : 'visibility'}</span>
                  </button>
                </div>
              </Field>
            </div>
            {error ? (
              <div className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700" role="alert">
                <span className="material-symbols-outlined text-[18px]">error</span><span>{error}</span>
              </div>
            ) : null}
            <Btn type="submit" disabled={submitting} className="mt-5 w-full py-2.5">
              {submitting ? 'Signing in…' : 'Sign in'}
            </Btn>
            <p className="mt-4 text-center text-xs text-neutral-500">
              Customer accounts cannot access the CRM. Contact an administrator if you need staff access.
            </p>
          </form>
        </div>
      </div>
      <aside className="hidden w-[38%] flex-col justify-between bg-charcoal p-10 text-white lg:flex" aria-hidden="true">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-orange-300">Smart Hardware</p>
          <h2 className="mt-4 font-display text-4xl font-extrabold leading-tight">Run the whole store<br />from one workspace.</h2>
          <ul className="mt-8 space-y-3 text-sm text-neutral-300">
            {['Live sales, stock and payment controls', 'Product Card Designer with instant preview', 'Role-based access for every team', 'Server-verified Khalti, eSewa, bank and COD payments'].map((t) => (
              <li key={t} className="flex items-center gap-2">
                <span className="material-symbols-outlined text-[18px] text-brand">check_circle</span>{t}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-neutral-400">Internal tool — authorized staff only.</p>
      </aside>
    </div>
  );
}
