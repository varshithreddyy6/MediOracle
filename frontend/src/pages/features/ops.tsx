/* Operations modules: integrations + support.
   Integrations Connect/Disconnect is a REAL state transition (audit H1). */
import { useState } from 'react';
import { useAuth } from '../../lib/auth';
import { api, useApi } from '../../lib/api';
import { PageHead, BackToDashboard, Card, Badge, DataState } from '../../components/ui';
import { Building2, Headphones, Mail, ShieldCheck } from 'lucide-react';

type Integration = { name: string; desc: string; status: string };

export function Integrations() {
  const { user } = useAuth();
  const [busyName, setBusyName] = useState('');
  const [actionError, setActionError] = useState('');
  const rows = useApi<Integration[]>('/integrations');
  const list = rows.data || [];

  async function toggle(name: string) {
    setBusyName(name); setActionError('');
    try {
      await api(`/integrations/${encodeURIComponent(name)}/toggle`, { method: 'POST' });
      rows.refetch();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not update the integration.');
    } finally {
      setBusyName('');
    }
  }

  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Integrations" sub={user ? `${user.hospitalName} · Connected systems` : ''} />
      {actionError && <div className="authError" role="alert">{actionError}</div>}
      <DataState error={rows.error} loading={rows.loading} empty={list.length === 0} />
      <div className="grid2">
        {list.map((i) => {
          const connected = i.status === 'Connected';
          return (
            <Card key={i.name} title={i.name} link={connected ? 'Disconnect' : 'Connect'}
              onLink={busyName === i.name ? undefined : () => toggle(i.name)}>
              <div className="cardBody" style={{ display: 'flex', justifyContent: 'space-between', gap: 16, alignItems: 'center' }}>
                <p style={{ color: 'var(--muted)', fontSize: 14 }}>{i.desc}</p>
                <Badge status={busyName === i.name ? 'Updating' : i.status} />
              </div>
            </Card>
          );
        })}
      </div>
    </main>
  );
}

export function Support() {
  const { user } = useAuth();
  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Support" sub={user ? `${user.hospitalName} · We reply within one business day` : ''} />
      <div className="supportGrid">
        <Card title="Contact">
          <div className="cardBody">
            <div className="supportRow"><div className="cardIcon"><Mail /></div><div><b>Email</b><span>support@medioracle.app</span></div></div>
            <div className="supportRow"><div className="cardIcon"><Headphones /></div><div><b>Phone</b><span>+91 (0) 40 5555 0100 · Mon–Sat, 9:00–19:00 IST</span></div></div>
            <div className="supportRow"><div className="cardIcon"><Building2 /></div><div><b>Your workspace</b><span>{user ? `${user.hospitalName} — ${user.role}` : ''}</span></div></div>
          </div>
        </Card>
        <Card title="Common questions">
          <div className="cardBody">
            {[
              ['How do shifts get filled?', 'Post a shift on the Shifts board; the matcher ranks verified professionals by score so your coordinators can place the best candidate.'],
              ['Who sees our data?', 'Only your hospital’s workspace. Each hospital’s context is isolated, and this is covered by automated isolation tests.'],
              ['How are payments calculated?', 'You approve worked hours on the Timesheets page, then run the batch on the Payments page to mark queued payouts as processed.'],
            ].map(([q, a]) => (
              <div key={q} style={{ padding: '10px 0', borderBottom: '1px solid var(--surface)' }}>
                <b style={{ fontSize: 14, display: 'flex', gap: 8, alignItems: 'center' }}><ShieldCheck size={15} color="var(--accent)" /> {q}</b>
                <p style={{ fontSize: 13, color: 'var(--muted)', marginTop: 4 }}>{a}</p>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </main>
  );
}
