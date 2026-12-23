/* Shared UI components — built once, reused on every page.
   Rule (audit H1): an action that has no real handler is rendered DISABLED
   with a "Coming soon" title — never as a clickable-looking no-op. */
import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, Plus } from 'lucide-react';

export function PageHead({ title, sub, action, onAction }: {
  title: string; sub: string; action?: string; onAction?: () => void;
}) {
  const real = !!onAction;
  return (
    <div className="pageHead">
      <div>
        <h1>{title}</h1>
        <p>{sub}</p>
      </div>
      {action && (
        <button
          className="btn btnPrimary"
          onClick={real ? onAction : undefined}
          disabled={!real}
          aria-disabled={!real}
          title={real ? action : `${action} — coming soon`}
        >
          <Plus /> {action}
        </button>
      )}
    </div>
  );
}

export function BackToDashboard() {
  const nav = useNavigate();
  return (
    <button className="backLink" onClick={() => nav('/dashboard')}>
      <ArrowLeft /> Dashboard
    </button>
  );
}

export function Card({ title, link, onLink, children }: {
  title: string; link?: string; onLink?: () => void; children: ReactNode;
}) {
  const real = !!onLink;
  return (
    <section className="card">
      <div className="cardHead">
        <b>{title}</b>
        {link && (
          real ? (
            <button className="btnText" onClick={onLink}>{link} →</button>
          ) : (
            <span className="btnText soon" aria-disabled="true" title={`${link} — coming soon`}>
              {link} · soon
            </span>
          )
        )}
      </div>
      {children}
    </section>
  );
}

export function Badge({ status }: { status: string }) {
  const s = status.toLowerCase();
  const tone =
    ['critical', 'expired', 'overdue', 'disputed'].some((k) => s.includes(k)) ? 'red'
    : ['at risk', 'expiring', 'pending', 'open', 'queued', 'invited'].some((k) => s.includes(k)) ? 'amber'
    : ['staffed', 'approved', 'paid', 'processed', 'valid', 'connected', 'available'].some((k) => s.includes(k)) ? 'green'
    : '';
  return <span className={`badge ${tone}`}>{status}</span>;
}

export function Kpis({ items }: { items: [string, string, string][] }) {
  return (
    <section className="card kpis">
      {items.map(([label, value, delta]) => (
        <div className="kpi" key={label}>
          <small>{label}</small>
          <b>{value}</b>
          <span>{delta}</span>
        </div>
      ))}
    </section>
  );
}

export function Empty({ title, body }: { title: string; body: string }) {
  return (
    <div className="emptyState">
      <b>{title}</b>
      {body}
    </div>
  );
}

/** Loading / error / empty states for data pages (audit: no more blank modules). */
export function DataState({ error, loading, empty }: {
  error: string; loading: boolean; empty: boolean;
}) {
  if (error) return <div className="authError" role="alert">Data unavailable: {error}</div>;
  if (loading) return <div className="emptyState">Loading…</div>;
  if (empty) return <Empty title="No records yet" body="Nothing here so far — new records will appear as you use the module." />;
  return null;
}
