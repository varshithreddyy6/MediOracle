/** Terms of Service — plain-language; counsel should review before commercial launch. */
import { Link } from 'react-router-dom';

const updated = '18 December 2026';

export default function Terms() {
  return (
    <main className="authWrap">
      <div className="authCard legalCard">
        <span className="neoLogo"><span className="neoLogoOver">MEDI</span>ORACLE</span>
        <h1>Terms of Service</h1>
        <p className="authSub">Last updated: {updated}</p>

        <h3>1. The service</h3>
        <p>MediOracle is software for healthcare organisations to coordinate staffing: posting shifts, tracking workforce operations, credentials, timesheets, invoices and payments. It is an internal operations tool — <b>not</b> a medical device and not a clinical decision system.</p>

        <h3>2. Accounts</h3>
        <ul>
          <li>Register with accurate information. Each workspace belongs to one hospital; keep your credentials confidential.</li>
          <li>You are responsible for the activity that happens under your account. Use a strong, unique password and sign out on shared devices.</li>
        </ul>

        <h3>3. Acceptable use</h3>
        <ul>
          <li>Use the service lawfully and only for genuine workforce operations.</li>
          <li>Do not attempt to access other hospitals' workspaces, probe or attack the service, scrape it, or resell access without agreement.</li>
          <li>Do not enter patient health information, special-category personal data beyond what is needed for staffing, or content that is unlawful.</li>
        </ul>

        <h3>4. Your data</h3>
        <p>You own the operational data your hospital creates. We process it only to provide and secure the service. Two reports can be exported as CSV from the app at any time: the <b>compliance credentials list</b> (Compliance → Export CSV) and the <b>ward coverage summary</b> (Floor staffing → Export report). Other modules currently display data in-app without a built-in export; account deletion is available on request.</p>

        <h3>5. Availability and changes</h3>
        <p>We aim for a reliable service but provide it “as is” while in release. Features may change; material changes to these terms will be dated at the top of this page.</p>

        <h3>6. Limitation of liability</h3>
        <p>To the maximum extent permitted by law, MediOracle is not liable for indirect or consequential damages. Nothing here limits liability that cannot be limited by law.</p>

        <h3>7. Termination</h3>
        <p>You can stop using the service at any time. We may suspend accounts that violate these terms.</p>

        <h3>8. Contact</h3>
        <p>Legal questions: <b>support@medioracle.app</b>.</p>

        <p className="legalFoot legalNote">This page is a plain-language starting template. Have legal counsel review it before commercial launch.</p>
        <p className="legalFoot">
          <Link to="/">← Back to home</Link> · <Link to="/privacy">Privacy Policy</Link>
        </p>
      </div>
    </main>
  );
}
