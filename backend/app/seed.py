"""Per-hospital seed data — an OPT-IN sample dataset (audit M2).

Sample rows are unmistakably synthetic: every fictional person is prefixed
"Sample". New signups start EMPTY unless the user explicitly ticks
"Start with sample data" (or loads it later via /api/sample-data/load).

Every inserted row is RECORDED in the `sample_rows` ledger (see db.py), so
"clear sample data" deletes exactly those rows — and nothing created by the
hospital afterwards. Money is stored as integer MINOR UNITS + ISO-4217
currency (audit M5).
"""
from . import db

SYMBOLS = {"EUR": "€", "INR": "₹", "USD": "$", "GBP": "£", "AED": "AED ", "CAD": "C$", "AUD": "A$"}


def display_amount(minor: int, currency: str) -> str:
    """Legacy-compatible display string (older DBs keep a NOT NULL amount column)."""
    return f"{SYMBOLS.get(currency, '€')}{minor / 100:,.2f}"


def seed_hospital(hospital_id: int, hospital_name: str, currency: str = "EUR", conn=None):
    """Seed one hospital's sample dataset AND register every row in the
    sample_rows ledger. When `conn` is passed (transactional signup/load),
    rows are written on that connection WITHOUT committing — the caller's
    transaction commits/rolls back everything atomically."""
    S = lambda n: f"Sample {n}"          # noqa: E731 — unmistakably fictional
    sym = SYMBOLS.get(currency, "€")

    # (table_name, insert-sql, row-args) — per-row execution lets us capture
    # every rowid for the ledger.
    rows = [
        ("wards",
         "INSERT INTO wards (hospital_id,name,filled,required) VALUES (?,?,?,?)",
         [(hospital_id, "Emergency", 28, 30), (hospital_id, "Intensive care", 16, 20),
          (hospital_id, "Maternity", 22, 22), (hospital_id, "General medicine", 36, 40)]),
        ("shifts",
         "INSERT INTO shifts (hospital_id,ref,role,ward,when_text,gap,filled,status,rate) VALUES (?,?,?,?,?,?,?,?,?)",
         [(hospital_id, "MS-2048", "Registered Nurse", "ICU · Ward 3", "Today, 19:00–07:00", 2, 4, "Critical", f"{sym}32.50/hr"),
          (hospital_id, "MS-2049", "Healthcare Assistant", "Emergency · Floor 1", "Today, 14:00–22:00", 1, 5, "At risk", f"{sym}19.80/hr"),
          (hospital_id, "MS-2051", "Midwife", "Maternity · Ward 5", "Tomorrow, 07:00–19:00", 0, 3, "Staffed", f"{sym}35.00/hr"),
          (hospital_id, "MS-2053", "Pharmacist", "Pharmacy", "Tomorrow, 09:00–17:00", 1, 1, "Open", f"{sym}38.00/hr")]),
        ("candidates",
         "INSERT INTO candidates (hospital_id,name,role,score,confidence,distance,rating,factors) VALUES (?,?,?,?,?,?,?,?)",
         [(hospital_id, S("Olivia Murphy"), "Registered Nurse · ICU", 94, 96, "4.2 km", "4.9",
           "All credentials verified|ICU specialty matched|Previous facility experience"),
          (hospital_id, S("Ava O’Connor"), "Registered Nurse · Critical Care", 89, 92, "7.8 km", "4.8",
           "Available full shift|Low commute|Strong reliability"),
          (hospital_id, S("Sarah Byrne"), "Registered Nurse", 83, 88, "12 km", "4.7",
           "Skills matched|Working-time compliant|Preferred facility")]),
        ("timesheets",
         "INSERT INTO timesheets (hospital_id,ref,who,shift,hours,status) VALUES (?,?,?,?,?,?)",
         [(hospital_id, "TS-139", S("Olivia Murphy"), "ICU · Night", "11.5h", "Approved"),
          (hospital_id, "TS-138", S("Ava O’Connor"), "Emergency · Evening", "8h", "Pending"),
          (hospital_id, "TS-137", S("Sarah Byrne"), "General · Day", "7.5h", "Pending"),
          (hospital_id, "TS-136", S("Noah Fischer"), "Maternity · Day", "12h", "Disputed")]),
        ("invoices",
         "INSERT INTO invoices (hospital_id,ref,client,amount,amount_minor,currency,due,status) VALUES (?,?,?,?,?,?,?,?)",
         [(hospital_id, "INV-1047", f"{hospital_name} — Ward 3", display_amount(1_248_000, currency), 1_248_000, currency, "Sep 30", "Open"),
          (hospital_id, "INV-1046", f"{hospital_name} — Emergency", display_amount(892_000, currency), 892_000, currency, "Sep 24", "Paid"),
          (hospital_id, "INV-1045", f"{hospital_name} — Maternity", display_amount(615_000, currency), 615_000, currency, "Sep 18", "Overdue")]),
        ("payments",
         "INSERT INTO payments (hospital_id,ref,to_who,for_what,amount,amount_minor,currency,status) VALUES (?,?,?,?,?,?,?,?)",
         [(hospital_id, "PAY-881", S("Olivia Murphy"), "TS-139 · ICU night", display_amount(37_375, currency), 37_375, currency, "Simulated"),
          (hospital_id, "PAY-880", S("Ava O’Connor"), "TS-138 · Emergency", display_amount(15_840, currency), 15_840, currency, "Queued"),
          (hospital_id, "PAY-879", S("Sarah Byrne"), "TS-137 · General", display_amount(14_625, currency), 14_625, currency, "Queued")]),
        ("professionals",
         "INSERT INTO professionals (hospital_id,name,role,specialty,rating,status) VALUES (?,?,?,?,?,?)",
         [(hospital_id, S("Olivia Murphy"), "Registered Nurse", "ICU", "4.9", "Available"),
          (hospital_id, S("Ava O’Connor"), "Registered Nurse", "Critical Care", "4.8", "On shift"),
          (hospital_id, S("Sarah Byrne"), "Registered Nurse", "General", "4.7", "Available"),
          (hospital_id, S("Noah Fischer"), "Healthcare Assistant", "Emergency", "4.6", "Available"),
          (hospital_id, S("Priya Nair"), "Pharmacist", "Pharmacy", "4.9", "On shift")]),
        ("compliance",
         "INSERT INTO compliance (hospital_id,who,item,expires,status) VALUES (?,?,?,?,?)",
         [(hospital_id, S("Olivia Murphy"), "ICU certificate", "Mar 2027", "Valid"),
          (hospital_id, S("Ava O’Connor"), "BLS certification", "Oct 2026", "Expiring"),
          (hospital_id, S("Noah Fischer"), "Background check", "Sep 2026", "Expiring"),
          (hospital_id, S("Priya Nair"), "Pharmacy license", "Aug 2026", "Expired"),
          (hospital_id, S("Sarah Byrne"), "Immunization record", "Jan 2027", "Valid")]),
        ("integrations",
         "INSERT INTO integrations (hospital_id,name,desc,status) VALUES (?,?,?,?)",
         [(hospital_id, "HR system", "Sync staff records and contracts", "Connected"),
          (hospital_id, "Payroll", "Push approved timesheets to payroll", "Connected"),
          (hospital_id, "Credential registry", "Auto-verify licenses and certificates", "Available"),
          (hospital_id, "Billing / ERP", "Export invoices to your finance stack", "Available")]),
    ]

    target = conn if conn is not None else db.conn()
    for table, sql, args in rows:
        for row_args in args:
            cur = target.execute(sql, row_args)
            target.execute(
                "INSERT OR IGNORE INTO sample_rows (table_name,row_id,hospital_id) VALUES (?,?,?)",
                (table, cur.lastrowid, hospital_id))
    if conn is None:
        db.conn().commit()
