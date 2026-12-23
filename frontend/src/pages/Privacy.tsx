/** Privacy Policy — factual, matches what the app actually does. */
import { Link } from 'react-router-dom';

const updated = '18 December 2026';

export default function Privacy() {
  return (
    <main className="authWrap">
      <div className="authCard legalCard">
        <span className="neoLogo"><span className="neoLogoOver">MEDI</span>ORACLE</span>
        <h1>Privacy Policy</h1>
        <p className="authSub">Last updated: {updated}</p>

        <h3>What we collect</h3>
        <ul>
          <li><b>Account data</b> — your name, work email, chosen role and your hospital's name, chosen at registration.</li>
          <li><b>Workforce operations data</b> — the shifts, wards, professionals, timesheets, invoices and payments you or your sample data create inside your hospital's workspace.</li>
        </ul>

        <h3>What we do NOT collect</h3>
        <ul>
          <li><b>No patient health information (PHI).</b> MediOracle is a workforce coordination tool. Never enter patient data — the system is not designed to store or process it.</li>
          <li>No advertising trackers or third-party analytics scripts.</li>
        </ul>

        <h3>How data is stored and protected</h3>
        <ul>
          <li>Your data lives in a database that only the API can reach, and every record is scoped to your hospital's workspace. Automated tests verify that one hospital cannot read another hospital's records.</li>
          <li>Passwords are stored as salted PBKDF2-SHA256 hashes — never in plain text.</li>
          <li>Your session token is kept in your browser's localStorage. Sign out to remove it. We recommend a strong, unique password.</li>
          <li>Data is transmitted over HTTPS when deployed.</li>
        </ul>

        <h3>Email communication</h3>
        <p>We send transactional email only: address verification and password resets you request. We do not send marketing email.</p>

        <h3>Data retention and deletion</h3>
        <p>Your workspace data is retained while your account is active. To delete your account and its data, contact <b>support@medioracle.app</b> from your registered email.</p>

        <h3>Contact</h3>
        <p>Questions about this policy: <b>support@medioracle.app</b>.</p>

        <p className="legalFoot">
          <Link to="/">← Back to home</Link> · <Link to="/terms">Terms of Service</Link>
        </p>
      </div>
    </main>
  );
}
