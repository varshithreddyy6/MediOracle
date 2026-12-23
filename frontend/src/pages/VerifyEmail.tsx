/** Email verification — consumes the emailed token (?token=…). */
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../lib/api';

export default function VerifyEmail() {
  const [params] = useSearchParams();
  const token = params.get('token') || '';
  const [state, setState] = useState<'working' | 'ok' | 'bad'>(token ? 'working' : 'bad');

  useEffect(() => {
    if (!token) return;
    api('/auth/verify', { method: 'POST', body: JSON.stringify({ token }) })
      .then(() => setState('ok'))
      .catch(() => setState('bad'));
  }, [token]);

  return (
    <main className="authWrap">
      <div className="authCard" style={{ textAlign: 'center' }}>
        <Link to="/" className="neoLogo authLogo"><span className="neoLogoOver">MEDI</span>ORACLE</Link>
        {state === 'working' && (
          <>
            <h1>Verifying…</h1>
            <p className="authSub">Confirming your email address.</p>
          </>
        )}
        {state === 'ok' && (
          <>
            <h1>Email verified ✓</h1>
            <p className="authSub">Your email address is confirmed. You're all set.</p>
            <Link to="/dashboard" className="btn btnPrimary full" style={{ justifyContent: 'center', marginTop: 12 }}>
              Go to your workspace
            </Link>
          </>
        )}
        {state === 'bad' && (
          <>
            <h1>Link invalid or expired</h1>
            <p className="authSub">
              Verification links expire after 24 hours. Sign in and use the workspace —
              or contact support@medioracle.app to get a new link.
            </p>
            <Link to="/signin" className="btn btnPrimary full" style={{ justifyContent: 'center', marginTop: 12 }}>
              Sign in
            </Link>
          </>
        )}
        <p className="legalFoot"><Link to="/privacy">Privacy</Link> · <Link to="/terms">Terms</Link></p>
      </div>
    </main>
  );
}
