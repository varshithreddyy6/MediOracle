#!/usr/bin/env sh
# Verifies the ACTUAL toCsv() implementation (frontend/src/lib/api.ts) against
# RFC-4180 hazards: embedded quotes, commas, CRLF inside values, non-ASCII
# (₹), empty fields, spreadsheet formula injection. Requires node + esbuild
# (present via vite's dependencies).
set -e
cd "$(dirname "$0")/.."
BUNDLE=/tmp/csv-bundle.mjs
CHECK=/tmp/csv-check.mjs
trap 'rm -f "$BUNDLE" "$CHECK"' EXIT
cat > "$CHECK" <<'EOF'
import { toCsv } from './csv-bundle.mjs';
function parseCsv(text) {   // minimal RFC-4180 parser (quotes span CRLF)
  const rows = []; let row = [], field = '', inQ = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQ) {
      if (ch === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (ch === '"') inQ = false;
      else field += ch;
    } else if (ch === '"') inQ = true;
    else if (ch === ',') { row.push(field); field = ''; }
    else if (ch === '\r' && text[i + 1] === '\n') { row.push(field); field = ''; rows.push(row); row = []; i++; }
    else field += ch;
  }
  if (field !== '' || row.length) { row.push(field); rows.push(row); }
  return rows;
}
const cases = [];
const ok = (n, cond) => cases.push([n, !!cond]);
const original = [
  ['Professional', 'Item', 'Expires', 'Status'],
  ['He said "hi", loudly', 'ICU cert', 'Mar 2027', 'Valid'],
  ['Multi\nline\rname', 'BLS', 'Oct 2026', 'Expiring'],
  ['Priya ₹ Nair', 'License', 'Aug 2026', 'Expired'],
  ["=cmd|' /C!A0", 'Background', 'Sep 2026', 'Expiring'],
  ['', 'empty field', '', 'Valid'],
];
const csv = toCsv(original[0], original.slice(1));
ok('round-trip: parsed CSV equals original exactly', JSON.stringify(parseCsv(csv)) === JSON.stringify(original));
ok('inner quotes doubled', csv.includes('"He said ""hi"", loudly"'));
ok('every field quoted', csv.split('\r\n')[0] === '"Professional","Item","Expires","Status"');
ok('non-ASCII ₹ preserved', csv.includes('Priya ₹ Nair'));
ok('no record injection from =formula values', parseCsv(csv)[4][0] === "=cmd|' /C!A0");
let failed = 0;
for (const [n, c] of cases) { console.log((c ? '✅' : '❌'), n); if (!c) failed++; }
console.log(failed === 0 ? 'CSV ESCAPING CHECK: PASS' : `CSV ESCAPING CHECK: FAIL (${failed})`);
process.exit(failed === 0 ? 0 : 1);
EOF
npx esbuild frontend/src/lib/api.ts --format=esm --bundle --outfile="$BUNDLE" --define:import.meta.env='{}' >/dev/null
CSV_BUNDLE="$BUNDLE" node "$CHECK"
