import React, { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { errorMessage } from '../api';
import { identityService } from '../api/services/identity.service';
import { AuthShell, inputCls } from './LoginPage';

/** Account activation (/activate) and password reset (/reset-password) with a single-use token issued by an administrator. */
const TokenPasswordPage: React.FC<{ kind: 'activate' | 'reset' }> = ({ kind }) => {
  const [params] = useSearchParams();
  const [token, setToken] = useState(params.get('token') ?? '');
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pw !== pw2) { setErr('Passwords do not match.'); return; }
    try { setErr(null); await identityService.redeem(kind, token.trim(), pw); setDone(true); } catch (ex) { setErr(errorMessage(ex).replace(/^HTTP \d+: /, '')); }
  };

  return (
    <AuthShell title={kind === 'activate' ? 'Activate your account' : 'Reset your password'}>
      {done ? (
        <div className="space-y-3 text-sm">
          <div className="bg-green-950 border border-green-800 rounded p-2 text-green-200">Password set. All previous sessions were signed out.</div>
          <Link to="/login" className="block text-center py-2 rounded bg-orange-700 hover:bg-orange-600">Go to sign in</Link>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-3">
          <input aria-label="Code from your administrator" className={inputCls} placeholder="Code from your administrator" value={token} onChange={(e) => setToken(e.target.value)} required />
          <input aria-label="New password" className={inputCls} type="password" autoComplete="new-password" placeholder="New password" value={pw} onChange={(e) => setPw(e.target.value)} required />
          <input aria-label="Repeat new password" className={inputCls} type="password" autoComplete="new-password" placeholder="Repeat new password" value={pw2} onChange={(e) => setPw2(e.target.value)} required />
          <div className="text-xs text-gray-400">At least 12 characters, mixing three of: lowercase, uppercase, digits, symbols.</div>
          {err && <div className="text-sm text-red-300 bg-red-950 border border-red-800 rounded p-2">{err}</div>}
          <button className="w-full py-2 rounded bg-orange-700 hover:bg-orange-600">Set password</button>
          <Link to="/login" className="block text-center text-xs text-gray-400 hover:text-white">Back to sign in</Link>
        </form>
      )}
    </AuthShell>
  );
};

export default TokenPasswordPage;
