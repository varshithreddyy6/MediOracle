/**
 * Dashboard = the navigation HUB.
 * KPIs and "needs attention" come from the REAL backend, scoped to the
 * signed-in user's hospital — only genuinely computed values are shown,
 * with neutral captions (no fabricated period comparisons).
 */
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../lib/auth';
import { api, useApi } from '../lib/api';
import { features } from '../lib/data';
import { Card, Kpis, Badge, DataState } from '../components/ui';
import { Building2, LogOut } from 'lucide-react';

type Workforce = {
  coverage: number; open_shifts: number; fill_rate: number;
  required: number; confirmed: number; critical_gaps: number;
  compliance: number; timesheet_accuracy: number;
};
type ShiftRow = { id: string; role: string; ward: string; date: string; status: string };

export function Topbar() {
  const { user, signOut } = useAuth();
  const nav = useNavigate();
  if (!user) return null;
  return (
    <header className="topbar">
      <div className="topbarInner">
        <Link to="/dashboard" className="neoLogo" title="Back to dashboard">
          <span className="neoLogoOver">MEDI</span>ORACLE
        </Link>
        <span className="hospitalTag"><Building2 /> {user.hospitalName}</span>
        <div className="topUser">
          <div className="avatar">{initials(user.name)}</div>
          <b>{user.name}</b>
          <button className="btn btnGhost" onClick={() => { signOut(); window.location.assign('/'); }}>
            <LogOut /> Sign out
          </button>
        </div>
      </div>
    </header>
  );
}

export function initials(name: string) {
  return name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase();
}

export default function Dashboard() {
  const { user } = useAuth();
  const wf = useApi<Workforce>(user ? '/analytics/workforce' : null);
  const shifts = useApi<ShiftRow[]>(user ? '/shifts' : null);
  const [busySample, setBusySample] = useState(false);
  const [sampleError, setSampleError] = useState('');
  const [sampleNote, setSampleNote] = useState('');

  useEffect(() => {
    // surface the API's clear/load result across the page reload
    const n = sessionStorage.getItem('sampleNote');
    if (n) { setSampleNote(n); sessionStorage.removeItem('sampleNote'); }
  }, []);

  async function setSample(load: boolean) {
    setBusySample(true); setSampleError('');
    try {
      const d = await api<{ note?: string }>(load ? '/sample-data/load' : '/sample-data/clear', { method: 'POST' });
      if (d?.note) sessionStorage.setItem('sampleNote', d.note);
      window.location.reload(); // session persists; /auth/me returns the fresh flag
    } catch (err) {
      setSampleError(err instanceof Error ? err.message : 'Sample data action failed.');
      setBusySample(false);
    }
  }

  if (!user) return null;
  const k = wf.data;
  const hour = new Date().getHours();
  const part = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const emptyWorkspace = !!shifts.data && !shifts.loading && shifts.data.length === 0;

  return (
    <main className="page">
      <div className="dashHero">
        <span className="eyebrow"><Building2 size={14} /> {user.hospitalName.toUpperCase()} · FACILITY WORKSPACE</span>
        <h1>{part}, <em>{user.name.split(' ')[0]}.</em></h1>
        <p className="sub">{user.hospitalName} · {user.role} — everything below runs inside your hospital.</p>
      </div>

      {user.sampleData && (
        <div className="sampleNote" role="status">
          <span>You are viewing <b>sample data</b> — fictional records (marked “Sample”) to explore the platform. Nothing here is real.</span>
          <button className="btn btnGhost" disabled={busySample} onClick={() => setSample(false)}>
            {busySample ? 'Clearing…' : 'Clear sample data'}
          </button>
        </div>
      )}
      {!user.emailVerified && (
        <div className="infoNote" role="status">
          <span><b>Verify your email.</b> We sent a confirmation link to {user.email} (valid 24 hours). Unverified accounts can keep working; if the email never arrives, ask your administrator — this deployment may not have an email provider configured.</span>
        </div>
      )}
      {emptyWorkspace && (
        <div className="sampleNote onboarding" role="status">
          <span><b>Your workspace is empty.</b> Post your first shift from the Shifts module, or load a fictional sample dataset to look around.</span>
          <button className="btn btnGhost" disabled={busySample} onClick={() => setSample(true)}>
            {busySample ? 'Loading…' : 'Load sample data'}
          </button>
        </div>
      )}
      {sampleError && <div className="authError" role="alert">{sampleError}</div>}
      {sampleNote && <div className="okNote" role="status">{sampleNote}</div>}

      {wf.error && <div className="authError" role="alert">Workforce data unavailable: {wf.error}</div>}

      {k && (
        <Kpis items={[
          ['Staffing coverage', `${k.coverage}%`, 'from your ward roster'],
          ['Open shifts', String(k.open_shifts), `${k.critical_gaps} critical gap${k.critical_gaps === 1 ? '' : 's'}`],
          ['Fill rate', `${k.fill_rate}%`, 'from your shift board'],
          ['Compliance', `${k.compliance}%`, 'credentials not expired'],
        ]} />
      )}

      <div className="pageHead" style={{ marginTop: 'var(--s4)' }}>
        <div>
          <h1>Your workspace</h1>
          <p>Open a module below. To switch modules, come back here first.</p>
        </div>
      </div>

      <div className="featureGrid">
        {features.map((f) => (
          <Link to={f.path} className="featureTile" key={f.path}>
            <div className="cardIcon"><f.icon /></div>
            <b>{f.name}</b>
            <span>{f.desc}</span>
          </Link>
        ))}
      </div>

      <div style={{ height: 'var(--s3)' }} />

      <Card title="Needs attention" link="View shifts" onLink={() => window.location.assign('/shifts')}>
        <DataState error={shifts.error} loading={shifts.loading} empty={(shifts.data?.length ?? 0) === 0} />
        {shifts.data && shifts.data.length > 0 && (
          <table className="table">
            <thead><tr><th>Shift</th><th>Ward</th><th>When</th><th className="tdRight">Status</th></tr></thead>
            <tbody>
              {shifts.data.slice(0, 3).map((s) => (
                <tr key={s.id}>
                  <td><b>{s.role}</b><div className="dim">{s.id}</div></td>
                  <td className="dim">{s.ward}</td>
                  <td className="dim">{s.date}</td>
                  <td className="tdRight"><Badge status={s.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </main>
  );
}
