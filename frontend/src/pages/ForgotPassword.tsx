/** Forgot password — request a reset link. No account enumeration. */
import { useState } from 'react';
import type { FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight } from 'lucide-react';
import { api } from '../lib/api';

export default function ForgotPassword() {
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState('');

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); setError('');
    const f = new FormData(e.currentTarget);
    try {
      await api('/auth/forgot', { method: 'POST', body: JSON.stringify({ email: f.get('email') }) });
      setSent(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="authWrap">
      <div className="authCard">
        <Link to="/" className="neoLogo authLogo"><span className="neoLogoOver">MEDI</span>ORACLE</Link>
        {sent ? (
          <>
            <h1>Check your email</h1>
            <p className="authSub">
              If an account exists for that address, a reset link has been sent (valid
              60 minutes). If the email never arrives, contact your administrator — this
              deployment may not have an email provider configured, and they can issue
              you a reset link directly.
            </p>
            <Link to="/signin" className="btn btnPrimary full" style={{ justifyContent: 'center', marginTop: 12 }}>
              Back to sign in
            </Link>
          </>
        ) : (
          <>
            <h1>Reset your password</h1>
            <p className="authSub">Enter your work email and we'll send you a reset link.</p>
            {error && <div className="authError" role="alert">{error}</div>}
            <form onSubmit={submit}>
              <div className="field">
                <label htmlFor="email">Work email</label>
                <input id="email" name="email" type="email" placeholder="you@hospital.org" required autoComplete="email" />
              </div>
              <button className="btn btnPrimary full" disabled={busy}>
                {busy ? 'Sending…' : 'Send reset link'} {!busy && <ArrowUpRight />}
              </button>
            </form>
            <p className="authSwap">Remembered it? <Link to="/signin">Sign in</Link></p>
          </>
        )}
        <p className="legalFoot"><Link to="/privacy">Privacy</Link> · <Link to="/terms">Terms</Link></p>
      </div>
    </main>
  );
}
