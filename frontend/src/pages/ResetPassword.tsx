/** Reset password — consumes the emailed token (?token=…). */
import { useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowUpRight } from 'lucide-react';
import { api } from '../lib/api';

export default function ResetPassword() {
  const [params] = useSearchParams();
  const token = params.get('token') || '';
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState('');

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); setError('');
    const f = new FormData(e.currentTarget);
    try {
      await api('/auth/reset', {
        method: 'POST',
        body: JSON.stringify({ token, password: f.get('password') }),
      });
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  }

  if (!token) {
    return (
      <main className="authWrap">
        <div className="authCard">
          <Link to="/" className="neoLogo authLogo"><span className="neoLogoOver">MEDI</span>ORACLE</Link>
          <h1>Missing reset link</h1>
          <p className="authSub">This page needs the link from your reset email.</p>
          <Link to="/forgot" className="btn btnPrimary full" style={{ justifyContent: 'center' }}>Request a new link</Link>
        </div>
      </main>
    );
  }

  return (
    <main className="authWrap">
      <div className="authCard">
        <Link to="/" className="neoLogo authLogo"><span className="neoLogoOver">MEDI</span>ORACLE</Link>
        {done ? (
          <>
            <h1>Password updated</h1>
            <p className="authSub">
              Your password has been changed and all other sessions were signed out.
              Sign in with your new password.
            </p>
            <Link to="/signin" className="btn btnPrimary full" style={{ justifyContent: 'center', marginTop: 12 }}>
              Sign in
            </Link>
          </>
        ) : (
          <>
            <h1>Choose a new password</h1>
            {error && <div className="authError" role="alert">{error}</div>}
            <form onSubmit={submit}>
              <div className="field">
                <label htmlFor="password">New password</label>
                <input id="password" name="password" type="password" placeholder="Min 8 characters, letters + digits"
                  required minLength={8} autoComplete="new-password" />
              </div>
              <button className="btn btnPrimary full" disabled={busy}>
                {busy ? 'Updating…' : 'Update password'} {!busy && <ArrowUpRight />}
              </button>
            </form>
          </>
        )}
        <p className="legalFoot"><Link to="/privacy">Privacy</Link> · <Link to="/terms">Terms</Link></p>
      </div>
    </main>
  );
}
