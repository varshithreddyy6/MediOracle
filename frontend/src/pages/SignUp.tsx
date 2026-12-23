import { useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowUpRight, Building2 } from 'lucide-react';
import { useAuth } from '../lib/auth';

export default function SignUp() {
  const { signUp } = useAuth();
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); setError('');
    const f = new FormData(e.currentTarget);
    try {
      await signUp({
        name: String(f.get('name') || ''),
        email: String(f.get('email') || ''),
        password: String(f.get('password') || ''),
        hospitalName: String(f.get('hospital') || ''),
        role: String(f.get('role') || 'Facility Manager'),
        currency: String(f.get('currency') || 'EUR'),
        sampleData: f.get('sample') === 'on',
      });
      nav('/dashboard', { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create the account.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="authWrap">
      <div className="authCard">
        <Link to="/" className="neoLogo authLogo"><span className="neoLogoOver">MEDI</span>ORACLE</Link>
        <h1>Create your workspace</h1>
        <p className="authSub">Register your hospital — every module opens inside your hospital’s context.</p>

        {error && <div className="authError" role="alert">{error}</div>}

        <form onSubmit={submit}>
          <div className="field">
            <label htmlFor="hospital">Hospital / facility name</label>
            <input id="hospital" name="hospital" type="text" placeholder="e.g. City Care Hospital" required minLength={2} />
            <p className="hint">Shown across your workspace — supports any number of hospitals.</p>
          </div>
          <div className="fieldRow">
            <div className="field">
              <label htmlFor="name">Your full name</label>
              <input id="name" name="name" type="text" placeholder="Jane Doe" required />
            </div>
            <div className="field">
              <label htmlFor="role">Your role</label>
              <select id="role" name="role" defaultValue="Facility Manager">
                <option>Facility Manager</option>
                <option>Staffing Coordinator</option>
                <option>Compliance Officer</option>
                <option>Finance / Billing</option>
                <option>Administrator</option>
              </select>
            </div>
          </div>
          <div className="fieldRow">
            <div className="field">
              <label htmlFor="email">Work email</label>
              <input id="email" name="email" type="email" placeholder="you@hospital.org" required autoComplete="email" />
            </div>
            <div className="field">
              <label htmlFor="password">Password</label>
              <input id="password" name="password" type="password" placeholder="Min 8 characters, letters + digits" required minLength={8} autoComplete="new-password" />
            </div>
          </div>
          <div className="field">
            <label htmlFor="currency">Display currency</label>
            <select id="currency" name="currency" defaultValue="INR">
              <option value="INR">₹ INR — Indian Rupee</option>
              <option value="EUR">€ EUR — Euro</option>
              <option value="USD">$ USD — US Dollar</option>
              <option value="GBP">£ GBP — British Pound</option>
              <option value="AED">AED — UAE Dirham</option>
              <option value="CAD">C$ CAD — Canadian Dollar</option>
              <option value="AUD">A$ AUD — Australian Dollar</option>
            </select>
            <p className="hint">Shown on billing and payments. Values are displayed in this currency — no FX conversion is applied.</p>
          </div>
          <label className="checkRow" htmlFor="sample">
            <input id="sample" name="sample" type="checkbox" />
            <span>Start with sample data — a small <b>fictional</b> dataset (marked “Sample”) to explore the platform. Your workspace starts empty without it; you can load or clear sample data anytime.</span>
          </label>
          <button className="btn btnPrimary full" disabled={busy}>
            {busy ? 'Creating workspace…' : 'Create workspace'} {!busy && <ArrowUpRight />}
          </button>
        </form>

        <div className="hospitalFlag">
          <Building2 />
          <span>Your hospital name will appear in the top bar and on every page after signup.</span>
        </div>
        <p className="authSwap">Already have an account? <Link to="/signin">Sign in</Link></p>
        <p className="legalFoot">By creating a workspace you agree to our <Link to="/terms">Terms</Link> and <Link to="/privacy">Privacy Policy</Link>.</p>
      </div>
    </main>
  );
}
