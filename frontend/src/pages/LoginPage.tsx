import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { Clock3, Eye, EyeOff, Satellite, ShieldCheck, Users } from 'lucide-react';
import { errorMessage } from '../api';
import { identityService } from '../api/services/identity.service';
import { useAuth } from '../auth/AuthContext';
import { Logo } from '../components/Sidebar';
import { Button, Field, Input, Notice } from '../design';
import { VERSION } from '../version';

/** Shared input class for older forms (now design-system styled). */
export const inputCls = 'w-full rounded-md border border-line-strong bg-surface-2 px-2.5 h-8 text-[13px] text-fg placeholder:text-fg-subtle '
  + 'hover:border-fg-subtle focus:border-accent focus:outline-none';

const POINTS = [
  { icon: Satellite, text: 'Satellite detections, conditions and forecasts, each labelled with its source and age.' },
  { icon: Users, text: 'Incident coordination with human confirmation and a tamper-evident audit trail.' },
  { icon: ShieldCheck, text: 'Role-based access per organisation. Every permission is enforced by the server.' },
];

export const AuthShell: React.FC<{ title: string; subtitle?: string; children: React.ReactNode }> = ({ title, subtitle, children }) => (
  <div className="min-h-screen grid bg-canvas text-fg lg:grid-cols-[minmax(0,1fr)_minmax(420px,520px)]">
    <aside className="relative hidden overflow-hidden border-r border-line bg-surface lg:flex lg:flex-col lg:justify-between p-10">
      {/* topographic line pattern (decorative, no data) */}
      <svg className="pointer-events-none absolute inset-0 h-full w-full opacity-[0.07]" aria-hidden>
        <defs>
          <pattern id="topo" width="220" height="220" patternUnits="userSpaceOnUse">
            {[30, 55, 80, 105].map((r) => <circle key={r} cx="110" cy="110" r={r} fill="none" stroke="var(--fg)" strokeWidth="1" />)}
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#topo)" />
      </svg>
      <div className="relative"><Logo /></div>
      <div className="relative max-w-md">
        <h2 className="text-2xl font-semibold leading-snug tracking-tight">Wildfire intelligence, prediction and response coordination.</h2>
        <ul className="mt-6 space-y-3.5">
          {POINTS.map(({ icon: Icon, text }) => (
            <li key={text} className="flex gap-3 text-[13px] text-fg-muted">
              <Icon size={17} className="mt-0.5 shrink-0 text-accent" aria-hidden />{text}</li>))}
        </ul>
      </div>
      <div className="relative flex items-center gap-2 text-2xs text-fg-subtle">
        <Clock3 size={12} aria-hidden /> Times are shown in UTC unless stated · v{VERSION}
      </div>
    </aside>
    <main className="flex items-center justify-center p-5 sm:p-10">
      <div className="w-full max-w-sm">
        <div className="mb-8 lg:hidden"><Logo /></div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-[13px] text-fg-muted">{subtitle}</p>}
        <div className="mt-6">{children}</div>
        <p className="mt-8 border-t border-line pt-4 text-2xs leading-4 text-fg-subtle">
          Authorised users only. Decision-support software: it is not certified for emergency response and does not replace official
          warnings or emergency services.
        </p>
      </div>
    </main>
  </div>
);

const LoginPage: React.FC = () => {
  const { login, sessionExpired } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [forgot, setForgot] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try { await login(email, password); } catch (ex) { setErr(errorMessage(ex)); } finally { setBusy(false); }
  };
  const requestReset = async () => {
    if (!email) { setErr('Enter your email address first.'); return; }
    try { setForgot((await identityService.forgot(email)).message); } catch (ex) { setErr(errorMessage(ex)); }
  };

  return (
    <AuthShell title="Sign in" subtitle="Use the account your organisation administrator created for you.">
      {sessionExpired && <Notice tone="warning" className="mb-4" title="Your session ended">Sign in again to continue. Unsent field updates stay queued on this device.</Notice>}
      <form onSubmit={submit} className="space-y-3.5" noValidate={false}>
        <Field label="Email" required>
          <Input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@organisation.org" data-autofocus />
        </Field>
        <div className="flex flex-col gap-1">
          <label htmlFor="login-password" className="text-xs font-medium text-fg-muted">Password<span className="text-critical" aria-hidden> *</span></label>
          <div className="relative">
            <Input id="login-password" type={show ? 'text' : 'password'} autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} className="pr-9" required />
            <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? 'Hide password' : 'Show password'} aria-pressed={show}
              className="absolute inset-y-0 right-0 flex w-9 items-center justify-center text-fg-subtle hover:text-fg">
              {show ? <EyeOff size={15} /> : <Eye size={15} />}</button>
          </div>
        </div>
        {err && <Notice tone="critical">{err}</Notice>}
        {forgot && <Notice tone="info">{forgot}</Notice>}
        <Button type="submit" variant="primary" loading={busy} className="w-full h-9">{busy ? 'Signing in…' : 'Sign in'}</Button>
      </form>
      <div className="mt-4 flex justify-between text-xs">
        <button type="button" onClick={requestReset} className="text-fg-muted hover:text-accent">Forgot password?</button>
        <Link to="/activate" className="text-fg-muted hover:text-accent">Have an activation code?</Link>
      </div>
    </AuthShell>
  );
};

export default LoginPage;
