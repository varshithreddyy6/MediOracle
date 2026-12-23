/* Finance & performance modules — real backend data, hospital-scoped.
   Every action is real: timesheet approve/dispute, invoice creation,
   payment batch run (audit H1/H2). Money = integer minor units + ISO-4217
   currency, formatted with Intl (audit M5). */
import { useState } from 'react';
import type { FormEvent } from 'react';
import { useAuth } from '../../lib/auth';
import { api, useApi, formatMoney } from '../../lib/api';
import { PageHead, BackToDashboard, Card, Badge, Kpis, DataState } from '../../components/ui';

type Timesheet = { id: string; who: string; shift: string; hours: string; status: string };
type Invoice = { id: string; client: string; amountMinor: number; currency: string; due: string; status: string };
type Payment = { id: string; to: string; for: string; amountMinor: number; currency: string; status: string };
type Workforce = { rows: [string, number][] };

function useSub(suffix: string) {
  const { user } = useAuth();
  return user ? `${user.hospitalName} · ${suffix}` : '';
}

/* ---------------- TIMESHEETS (approve / dispute — real state transitions) ---------------- */

export function Timesheets() {
  const [busyRef, setBusyRef] = useState('');
  const [actionError, setActionError] = useState('');
  const rows = useApi<Timesheet[]>('/timesheets');
  const list = rows.data || [];

  async function setStatus(ref: string, status: 'Approved' | 'Disputed') {
    setBusyRef(ref); setActionError('');
    try {
      await api(`/timesheets/${ref}/status`, { method: 'POST', body: JSON.stringify({ status }) });
      rows.refetch();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Could not update the timesheet.');
    } finally {
      setBusyRef('');
    }
  }

  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Timesheets" sub={useSub('Workforce finance')} />
      <Card title="Recent timesheets">
        {actionError && <div className="authError" role="alert">{actionError}</div>}
        <DataState error={rows.error} loading={rows.loading} empty={list.length === 0} />
        {list.length > 0 && (
          <table className="table">
            <thead><tr><th>ID</th><th>Professional</th><th>Shift</th><th>Hours</th><th className="tdRight">Status</th><th /> </tr></thead>
            <tbody>
              {list.map((t) => (
                <tr key={t.id}>
                  <td><b>{t.id}</b></td>
                  <td className="dim">{t.who}</td>
                  <td className="dim">{t.shift}</td>
                  <td className="dim">{t.hours}</td>
                  <td className="tdRight"><Badge status={t.status} /></td>
                  <td className="tdRight">
                    {t.status !== 'Approved' && t.status !== 'Disputed' && (
                      <span style={{ display: 'inline-flex', gap: 8 }}>
                        <button className="btnText" disabled={busyRef === t.id} title="Approve worked hours"
                          onClick={() => setStatus(t.id, 'Approved')}>Approve</button>
                        <button className="btnText" disabled={busyRef === t.id} title="Dispute worked hours"
                          onClick={() => setStatus(t.id, 'Disputed')}>Dispute</button>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </main>
  );
}

/* ---------------- BILLING (create invoices — real) ---------------- */

export function Billing() {
  const { user } = useAuth();
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState('');
  const rows = useApi<Invoice[]>('/invoices');
  const inv = rows.data || [];
  const display = user?.currency || inv[0]?.currency || 'EUR';
  // Totals are grouped PER CURRENCY and never summed across currencies
  // (reviewer fix #2). The KPIs show the hospital's display currency; any
  // other currency present (e.g. legacy rows) is listed separately, labelled.
  const byCur = new Map<string, { open: number; paid: number; overdue: number; count: number }>();
  for (const i of inv) {
    const c = i.currency || display;
    const rec = byCur.get(c) ?? { open: 0, paid: 0, overdue: 0, count: 0 };
    if (i.status === 'Open') rec.open += i.amountMinor || 0;
    if (i.status === 'Paid') rec.paid += i.amountMinor || 0;
    if (i.status === 'Overdue') rec.overdue += i.amountMinor || 0;
    rec.count += 1;
    byCur.set(c, rec);
  }
  const primary = byCur.get(display) ?? { open: 0, paid: 0, overdue: 0, count: 0 };
  const others = [...byCur.entries()].filter(([c]) => c !== display);
  const open = primary.open;
  const paid = primary.paid;
  const overdue = primary.overdue;
  const fmt = (minor: number) => formatMoney(minor, display);

  async function createInvoice(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true); setFormError('');
    const f = new FormData(e.currentTarget);
    const amountMinor = Math.round(parseFloat(String(f.get('amount') || '0')) * 100);
    if (!Number.isFinite(amountMinor) || amountMinor <= 0) {
      setFormError('Enter a valid amount greater than zero.');
      setBusy(false);
      return;
    }
    try {
      await api('/invoices', {
        method: 'POST',
        body: JSON.stringify({ client: f.get('client'), due: f.get('due'), amountMinor }),
      });
      setCreating(false);
      rows.refetch();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Could not create the invoice.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Billing" sub={useSub('Workforce finance')} action="New invoice" onAction={() => setCreating(!creating)} />

      {creating && (
        <Card title="New invoice">
          <form className="cardBody" onSubmit={createInvoice}>
            {formError && <div className="authError" role="alert">{formError}</div>}
            <div className="fieldRow">
              <div className="field"><label htmlFor="invClient">Client / ward</label><input id="invClient" name="client" placeholder="Ward 3 — Week 38" required minLength={2} /></div>
              <div className="field">
                <label htmlFor="invAmount">Amount ({display})</label>
                <input id="invAmount" name="amount" type="number" min="0" step="0.01" inputMode="decimal" placeholder="3150.00" required />
              </div>
            </div>
            <div className="fieldRow">
              <div className="field"><label htmlFor="invDue">Due</label><input id="invDue" name="due" placeholder="Oct 15" required minLength={2} /></div>
            </div>
            <button className="btn btnPrimary" disabled={busy}>{busy ? 'Creating…' : 'Create invoice'}</button>
          </form>
        </Card>
      )}
      <div style={{ height: creating ? 'var(--s3)' : 0 }} />

      <Kpis items={[
        ['Open', fmt(open), `${inv.filter((i) => (i.currency || display) === display && i.status === 'Open').length} invoice(s)`],
        ['Paid', fmt(paid), `${inv.filter((i) => (i.currency || display) === display && i.status === 'Paid').length} invoice(s)`],
        ['Overdue', fmt(overdue), `${inv.filter((i) => (i.currency || display) === display && i.status === 'Overdue').length} invoice(s)`],
        ['Invoices', String(primary.count), `in ${display}`],
      ]} />
      {others.length > 0 && (
        <p style={{ fontSize: 13, color: 'var(--muted)', margin: '10px 0 0', border: '1px solid var(--line)', borderRadius: 8, padding: '8px 12px' }}>
          <b>Other currencies present</b> (shown separately — never merged into the totals):{' '}
          {others.map(([c, r]) => (
            <span key={c} style={{ marginLeft: 10 }}>
              <b>{formatMoney(r.open + r.paid + r.overdue, c)}</b> <span style={{ color: 'var(--faint)' }}>({c} · {r.count} invoice{r.count === 1 ? '' : 's'}: open {formatMoney(r.open, c)} / paid {formatMoney(r.paid, c)})</span>
            </span>
          ))}
        </p>
      )}
      <p style={{ fontSize: 12, color: 'var(--faint)', margin: '10px 0 0' }}>
        Display currency: <b>{display}</b> — invoices are always recorded in your hospital's chosen currency; totals are never mixed across currencies. No FX conversion is applied to stored values.
      </p>
      <div style={{ height: 'var(--s3)' }} />
      <Card title="Invoices">
        <DataState error={rows.error} loading={rows.loading} empty={inv.length === 0} />
        {inv.length > 0 && (
          <table className="table">
            <thead><tr><th>Invoice</th><th>Client</th><th>Amount</th><th>Due</th><th className="tdRight">Status</th></tr></thead>
            <tbody>
              {inv.map((i) => (
                <tr key={i.id}>
                  <td><b>{i.id}</b></td>
                  <td className="dim">{i.client}</td>
                  <td className="dim">{formatMoney(i.amountMinor, i.currency || display)}</td>
                  <td className="dim">{i.due}</td>
                  <td className="tdRight"><Badge status={i.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </main>
  );
}

/* ---------------- PAYMENTS (batch run — SIMULATION, audit N3) ---------------- */

export function Payments() {
  const { user } = useAuth();
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const [actionError, setActionError] = useState('');
  const rows = useApi<Payment[]>('/payments');
  const list = rows.data || [];
  const queued = list.filter((p) => p.status === 'Queued').length;

  async function runBatch() {
    setBusy(true); setNote(''); setActionError('');
    try {
      const d = await api<{ simulated: number; note: string }>('/payments/batch', { method: 'POST' });
      setNote(d.simulated > 0
        ? `Simulation complete — ${d.simulated} payment${d.simulated === 1 ? '' : 's'} marked as simulated. ${d.note}`
        : 'Nothing to simulate — no queued payments.');
      rows.refetch();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Batch failed.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Payments" sub={useSub('Workforce finance')} action={queued > 0 ? `Simulate batch (${queued})` : 'Simulate batch'} onAction={runBatch} />
      <p style={{ fontSize: 12, color: 'var(--faint)', margin: '6px 0 0' }}>
        <b>Simulation only — no money moves.</b> Real payouts require an integrated payment provider with idempotency, approval and reconciliation.
      </p>
      {note && <div className="okNote">{note}</div>}
      {actionError && <div className="authError" role="alert">{actionError}</div>}
      <Card title="Professional payments">
        <DataState error={rows.error} loading={rows.loading} empty={list.length === 0} />
        {list.length > 0 && (
          <table className="table">
            <thead><tr><th>Payment</th><th>To</th><th>For</th><th>Amount</th><th className="tdRight">Status</th></tr></thead>
            <tbody>
              {list.map((p) => (
                <tr key={p.id}>
                  <td><b>{p.id}</b></td>
                  <td className="dim">{p.to}</td>
                  <td className="dim">{p.for}</td>
                  <td className="dim">{formatMoney(p.amountMinor, p.currency || user?.currency)}</td>
                  <td className="tdRight"><Badge status={p.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </main>
  );
}

export function Analytics() {
  const wf = useApi<Workforce>('/analytics/workforce');
  return (
    <main className="page">
      <BackToDashboard />
      <PageHead title="Analytics" sub={useSub('Performance')} />
      <Card title="Operating metrics">
        <DataState error={wf.error} loading={wf.loading} empty={(wf.data?.rows?.length ?? 0) === 0} />
        <div className="cardBody">
          {(wf.data?.rows || []).map(([label, value]) => (
            <div className="chartRow" key={label}>
              <small>{label}</small>
              <div className="bar"><i style={{ width: `${Math.min(value, 100)}%` }} /></div>
              <b>{value}%</b>
            </div>
          ))}
        </div>
      </Card>
    </main>
  );
}
