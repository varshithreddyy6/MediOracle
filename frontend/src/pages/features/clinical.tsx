/* Clinical & talent modules — all data from the REAL backend,
   scoped to the signed-in hospital. No sidebar; back-to-dashboard only.
   Every visible action is functional (audit H1): CSV exports, navigation,
   invite form; anything not yet implemented renders disabled "coming soon". */
import { useState } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../lib/auth';
import { api, useApi, downloadCsv } from '../../lib/api';
import { specialties } from '../../lib/data';
import { PageHead, BackToDashboard, Card, Badge, DataState } from '../../components/ui';

type Shift = { id: string; role: string; ward: string; date: string; gap: number; filled: number; status: string; rate: string };
type Ward = { name: string; filled: number; required: number };
type Candidate = { name: string; role: string; score: number; confidence: number; distance: string; rating: string; factors: string[] };
type ComplianceRow = { who: string; item: string; expires: string; status: string };
type Pro = { name: string; role: string; specialty: string; rating: string; status: string };
type ScheduleData = { days: string[]; events: string[][]; unscheduled: number };

function useHospitalSub(suffix = 'Clinical operations') {
  const { user } = useAuth();
  return user ? `${user.hospitalName} · ${suffix}` : '';
}

/* ---------------- SHIFTS (+ create) ---------------- */

export function Shifts() {
  const { user } = useAuth();
  const [filter, setFilter] = useState('All');
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState('');
  const list = useApi<Shift[]>(user ? '/shifts' : null);

  const rows = (list.data || []).filter((s) => filter === 'All' || s.status === filter);

  async function createShift(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); setFormError('');
    const f = new FormData(e.currentTarget);
    try {
      const start = f.get('startsAt') as string;
      const end = f.get('endsAt') as string;
      const freeText = String(f.get('when') || '').trim();
      await api('/shifts', {
        method: 'POST',
        body: JSON.stringify({
          role: f.get('role'), ward: f.get('ward'),
          // real ISO-8601 timestamps (audit N5); free-form text kept as a
          // fallback label for legacy compatibility
          startsAt: start ? new Date(start).toISOString() : undefined,
          endsAt: end ? new Date(end).toISOString() : undefined,
          when_text: freeText || undefined,
          rate: String(f.get('rate') || ''),
        }),
      });
      setCreating(false);
      list.refetch();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not create the shift.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Shifts" sub={useHospitalSub()} action="Create shift" onAction={() => setCreating(!creating)} />

      {creating && (
        <Card title="New shift">
          <form className="cardBody" onSubmit={createShift}>
            {formError && <div className="authError" role="alert">{formError}</div>}
            <div className="fieldRow">
              <div className="field"><label htmlFor="shiftRole">Role</label><input id="shiftRole" name="role" placeholder="Registered Nurse" required minLength={2} /></div>
              <div className="field"><label htmlFor="shiftWard">Ward</label><input id="shiftWard" name="ward" placeholder="ICU · Ward 3" required minLength={2} /></div>
            </div>
            <div className="fieldRow">
              <div className="field"><label htmlFor="shiftStart">Starts</label><input id="shiftStart" name="startsAt" type="datetime-local" required /></div>
              <div className="field"><label htmlFor="shiftEnd">Ends (optional)</label><input id="shiftEnd" name="endsAt" type="datetime-local" /></div>
            </div>
            <div className="fieldRow">
              <div className="field"><label htmlFor="shiftWhen">Label (optional — derived from start/end)</label><input id="shiftWhen" name="when" placeholder="auto from start/end" /></div>
              <div className="field"><label htmlFor="shiftRate">Rate (optional)</label><input id="shiftRate" name="rate" placeholder="€32.50/hr" /></div>
            </div>
            <button className="btn btnPrimary" disabled={busy}>{busy ? 'Posting…' : 'Post shift'}</button>
          </form>
        </Card>
      )}

      <div style={{ height: creating ? 'var(--s3)' : 0 }} />

      <div className="filters">
        {['All', 'Critical', 'At risk', 'Open', 'Staffed'].map((f) => (
          <button key={f} className={`chip ${filter === f ? 'on' : ''}`} onClick={() => setFilter(f)}>{f}</button>
        ))}
      </div>

      <Card title={`${rows.length} shift${rows.length === 1 ? '' : 's'}`}>
        <DataState error={list.error} loading={list.loading} empty={rows.length === 0} />
        {rows.length > 0 && (
          <table className="table">
            <thead><tr><th>Shift</th><th>Ward</th><th>When</th><th>Filled</th><th>Rate</th><th className="tdRight">Status</th></tr></thead>
            <tbody>
              {rows.map((s) => (
                <tr key={s.id}>
                  <td><b>{s.role}</b><div className="dim">{s.id}</div></td>
                  <td className="dim">{s.ward}</td>
                  <td className="dim">{s.date}</td>
                  <td className="dim">{s.filled} on shift{s.gap ? ` · ${s.gap} gap` : ''}</td>
                  <td className="dim">{s.rate}</td>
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

/* ---------------- FLOOR STAFFING ---------------- */

export function FloorStaffing() {
  const { user } = useAuth();
  const wards = useApi<Ward[]>(user ? '/wards' : null);
  const rows = wards.data || [];

  function exportReport() {
    downloadCsv(
      `${user?.hospitalName ?? 'hospital'}-floor-staffing.csv`,
      ['Ward', 'Filled', 'Required', 'Coverage %'],
      rows.map((w) => [w.name, w.filled, w.required,
        w.required > 0 ? Math.round((w.filled / w.required) * 100) + '%' : 'n/a']),
    );
  }

  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Floor staffing" sub={useHospitalSub()} />
      <Card title="Coverage by ward" link="Export report" onLink={rows.length ? exportReport : undefined}>
        <DataState error={wards.error} loading={wards.loading} empty={rows.length === 0} />
        {rows.map((w) => {
          const pct = w.required > 0 ? Math.round((w.filled / w.required) * 100) : 0; // zero-guard
          const tone = pct >= 95 ? '' : pct >= 80 ? 'warn' : 'bad';
          return (
            <div className="ward" key={w.name}>
              <b><i className={`dot ${pct >= 95 ? 'green' : pct >= 80 ? 'amber' : 'red'}`} /> {w.name}</b>
              <div className="bar"><i className={tone} style={{ width: `${Math.min(pct, 100)}%` }} /></div>
              <span>{w.filled} / {w.required}</span>
            </div>
          );
        })}
      </Card>
    </main>
  );
}

/* ---------------- SCHEDULE ---------------- */

export function Schedule() {
  const { user } = useAuth();
  const nav = useNavigate();
  const sched = useApi<ScheduleData>(user ? '/schedule' : null);
  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Schedule" sub={useHospitalSub()} />
      <Card title="This week" link="Open shifts" onLink={() => nav('/shifts')}>
        <DataState error={sched.error} loading={sched.loading} empty={(sched.data?.events || []).every((e) => e.length === 0)} />
        <div className="cardBody">
          <div className="week">
            {(sched.data?.days || []).map((d, i) => (
              <div className="day" key={d}>
                <small>{d.toUpperCase()}</small>
                {(sched.data?.events[i] || []).map((e) => <div className="event" key={e}>{e}</div>)}
              </div>
            ))}
          </div>
          {!!sched.data?.unscheduled && (
            <p style={{ fontSize: 13, color: 'var(--muted)', marginTop: 12 }}>
              {sched.data.unscheduled} shift{sched.data.unscheduled === 1 ? '' : 's'} with an
              unrecognised date format {sched.data.unscheduled === 1 ? 'is' : 'are'} not shown —
              write dates like “Mon”, “Today” or “Tomorrow” to place them on the week grid.
            </p>
          )}
        </div>
      </Card>
    </main>
  );
}

/* ---------------- CANDIDATES ---------------- */

export function Candidates() {
  const { user } = useAuth();
  const cands = useApi<Candidate[]>(user ? '/candidates' : null);
  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Candidates" sub={`${useHospitalSub()} · ranked matching`} />
      <DataState error={cands.error} loading={cands.loading} empty={(cands.data?.length ?? 0) === 0} />
      <div className="grid3">
        {(cands.data || []).map((c) => (
          /* "Offer" needs the placement workflow (not built yet) — shown honestly as coming soon. */
          <Card key={c.name} title={c.name} link="Offer">
            <div className="cardBody">
              <p style={{ color: 'var(--muted)', fontSize: 13 }}>{c.role}</p>
              <div style={{ display: 'flex', gap: 16, margin: '12px 0' }}>
                <div><b style={{ fontSize: 22, color: 'var(--accent)' }}>{c.score}%</b><div style={{ fontSize: 11, color: 'var(--faint)' }}>match</div></div>
                <div><b style={{ fontSize: 22 }}>{c.rating}</b><div style={{ fontSize: 11, color: 'var(--faint)' }}>rating</div></div>
                <div><b style={{ fontSize: 22 }}>{c.distance}</b><div style={{ fontSize: 11, color: 'var(--faint)' }}>away</div></div>
              </div>
              {c.factors.map((f) => <div key={f} style={{ fontSize: 13, color: 'var(--muted)' }}>✓ {f}</div>)}
            </div>
          </Card>
        ))}
      </div>
    </main>
  );
}

/* ---------------- COMPLIANCE ---------------- */

export function Compliance() {
  const { user } = useAuth();
  const items = useApi<ComplianceRow[]>(user ? '/compliance' : null);
  const rows = items.data || [];

  function exportCsv() {
    downloadCsv(
      `${user?.hospitalName ?? 'hospital'}-compliance.csv`,
      ['Professional', 'Item', 'Expires', 'Status'],
      rows.map((c) => [c.who, c.item, c.expires, c.status]),
    );
  }

  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Compliance" sub={useHospitalSub()} />
      <Card title="Credentials watchlist" link="Export CSV" onLink={rows.length ? exportCsv : undefined}>
        <DataState error={items.error} loading={items.loading} empty={rows.length === 0} />
        {rows.length > 0 && (
          <table className="table">
            <thead><tr><th>Professional</th><th>Item</th><th>Expires</th><th className="tdRight">Status</th></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.who + c.item}>
                  <td><b>{c.who}</b></td>
                  <td className="dim">{c.item}</td>
                  <td className="dim">{c.expires}</td>
                  <td className="tdRight"><Badge status={c.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </main>
  );
}

/* ---------------- PROFESSIONALS ---------------- */

export function Professional() {
  const { user } = useAuth();
  const [inviting, setInviting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState('');
  const pros = useApi<Pro[]>(user ? '/professionals' : null);
  const rows = pros.data || [];

  async function invite(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); setFormError('');
    const f = new FormData(e.currentTarget);
    try {
      await api('/professionals', {
        method: 'POST',
        body: JSON.stringify({ name: f.get('name'), role: f.get('role'), specialty: f.get('specialty') }),
      });
      setInviting(false);
      pros.refetch();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not send the invite.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Professionals" sub={`${useHospitalSub()} · Directory`} action="Invite" onAction={() => setInviting(!inviting)} />

      {inviting && (
        <Card title="Invite a professional">
          <form className="cardBody" onSubmit={invite}>
            {formError && <div className="authError" role="alert">{formError}</div>}
            <div className="fieldRow">
              <div className="field"><label htmlFor="proName">Full name</label><input id="proName" name="name" placeholder="Jane Doe" required minLength={2} /></div>
              <div className="field"><label htmlFor="proRole">Role</label><input id="proRole" name="role" placeholder="Registered Nurse" required minLength={2} /></div>
            </div>
            <div className="fieldRow">
              <div className="field"><label htmlFor="proSpec">Specialty</label><input id="proSpec" name="specialty" placeholder="ICU" required minLength={2} /></div>
            </div>
            <button className="btn btnPrimary" disabled={busy}>{busy ? 'Inviting…' : 'Send invite'}</button>
          </form>
        </Card>
      )}
      <div style={{ height: inviting ? 'var(--s3)' : 0 }} />

      <Card title={`${rows.length} professionals`}>
        <DataState error={pros.error} loading={pros.loading} empty={rows.length === 0} />
        {rows.length > 0 && (
          <table className="table">
            <thead><tr><th>Name</th><th>Role</th><th>Specialty</th><th>Rating</th><th className="tdRight">Status</th></tr></thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.name}>
                  <td><b>{p.name}</b></td>
                  <td className="dim">{p.role}</td>
                  <td className="dim">{p.specialty}</td>
                  <td className="dim">{p.rating}</td>
                  <td className="tdRight"><Badge status={p.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      <div style={{ height: 'var(--s3)' }} />
      <Card title="Specialties covered">
        <div className="cardBody"><div className="chips" style={{ justifyContent: 'flex-start' }}>
          {specialties.slice(0, 10).map((s) => <span className="chip2" key={s}>{s}</span>)}
        </div></div>
      </Card>
    </main>
  );
}
