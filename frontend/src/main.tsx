/**
 * MediOracle — app entry.
 *
 * Flow:
 *   /           → NEUCONOMI-style landing page (public; app never shown here)
 *   /signin     → existing users (via click from the landing)
 *   /signup     → new users register WITH their hospital name
 *   /dashboard  → the hub: hospital name prominent, all features as tiles
 *   /feature    → pages have NO sidebar; switching modules = return to hub
 */
import { BrowserRouter, Routes, Route, Navigate, useLocation, Link } from 'react-router-dom';
import { createRoot } from 'react-dom/client';
import type { ReactNode } from 'react';
import { AuthProvider, useAuth } from './lib/auth';
import './styles.css';

import Landing from './pages/Landing';
import SignIn from './pages/SignIn';
import SignUp from './pages/SignUp';
import Privacy from './pages/Privacy';
import Terms from './pages/Terms';
import ForgotPassword from './pages/ForgotPassword';
import ResetPassword from './pages/ResetPassword';
import VerifyEmail from './pages/VerifyEmail';
import Dashboard, { Topbar } from './pages/Dashboard';
import { Shifts, FloorStaffing, Schedule, Candidates, Compliance, Professional } from './pages/features/clinical';
import { Timesheets, Billing, Payments, Analytics } from './pages/features/finance';
import { Integrations, Support } from './pages/features/ops';

function Guard({ children }: { children: ReactNode }) {
  const { user, status } = useAuth();
  const loc = useLocation();
  if (status === 'loading') {
    return <div style={{ display: 'grid', placeItems: 'center', minHeight: '60vh', color: 'var(--muted)' }}>Loading your workspace…</div>;
  }
  if (!user) return <Navigate to="/signin" replace state={{ from: loc.pathname }} />;
  return (
    <div className="app">
      <Topbar />
      <div className="main">{children}</div>
    </div>
  );
}

function PublicOnly({ children }: { children: ReactNode }) {
  const { user, status } = useAuth();
  if (status === 'loading') return null;
  if (user) return <Navigate to="/dashboard" replace />;
  return <>{children}</>;
}

function RootRoute() {
  const { user, status } = useAuth();
  if (status === 'loading') {
    return <div style={{ display: 'grid', placeItems: 'center', minHeight: '100vh', color: 'var(--muted)', fontFamily: 'var(--font)' }}>Loading your workspace…</div>;
  }
  return user ? <Navigate to="/dashboard" replace /> : <Landing />;
}

/** Unknown routes get an honest 404 (audit: silent redirect-to-home hides errors). */
function NotFound() {
  return (
    <main style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', background: 'var(--surface)' }}>
      <div className="authCard" style={{ textAlign: 'center', maxWidth: 360 }}>
        <span className="neoLogo"><span className="neoLogoOver">MEDI</span>ORACLE</span>
        <h1 style={{ fontSize: 40, margin: '12px 0 4px' }}>404</h1>
        <p className="authSub">That page doesn't exist. Check the address or head back.</p>
        <Link to="/" className="btn btnPrimary" style={{ display: 'inline-flex', marginTop: 8 }}>Go to the homepage</Link>
      </div>
    </main>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<RootRoute />} />
          <Route path="/signin" element={<PublicOnly><SignIn /></PublicOnly>} />
          <Route path="/signup" element={<PublicOnly><SignUp /></PublicOnly>} />

          <Route path="/dashboard" element={<Guard><Dashboard /></Guard>} />

          {/* legal + account-recovery pages (public, always reachable) */}
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/terms" element={<Terms />} />
          <Route path="/forgot" element={<ForgotPassword />} />
          <Route path="/reset" element={<ResetPassword />} />
          <Route path="/verify" element={<VerifyEmail />} />

          {/* feature modules — no sidebar anywhere; back-link returns to the hub */}
          <Route path="/floor-staffing" element={<Guard><FloorStaffing /></Guard>} />
          <Route path="/shifts" element={<Guard><Shifts /></Guard>} />
          <Route path="/schedule" element={<Guard><Schedule /></Guard>} />
          <Route path="/candidates" element={<Guard><Candidates /></Guard>} />
          <Route path="/compliance" element={<Guard><Compliance /></Guard>} />
          <Route path="/professional" element={<Guard><Professional /></Guard>} />
          <Route path="/timesheets" element={<Guard><Timesheets /></Guard>} />
          <Route path="/billing" element={<Guard><Billing /></Guard>} />
          <Route path="/payments" element={<Guard><Payments /></Guard>} />
          <Route path="/analytics" element={<Guard><Analytics /></Guard>} />
          <Route path="/integrations" element={<Guard><Integrations /></Guard>} />
          <Route path="/support" element={<Guard><Support /></Guard>} />

          <Route path="*" element={<NotFound />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

createRoot(document.getElementById('root')!).render(<App />);
