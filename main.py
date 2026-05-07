"""
PERM Analytics Backend - Complete API
Serves: Employers, Attorneys, Watchlist, Risk, Salary, Occupations, States, Timeline, Visa Bulletin
Data: DOL PERM Disclosure XLSX + flag.dol.gov
"""

from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import sqlite3, os, random, threading, time, json
from datetime import datetime, timedelta
from collections import defaultdict

app = FastAPI(title="PERM Analytics API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

DB = "/tmp/perm_analytics.db"

# ─────────────────────────────────────────
# DATABASE INIT
# ─────────────────────────────────────────
def get_db():
    return sqlite3.connect(DB)

def init_db():
    c = get_db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS cases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        case_number TEXT,
        case_status TEXT,
        received_date TEXT,
        decision_date TEXT,
        employer_name TEXT,
        employer_state TEXT,
        employer_city TEXT,
        job_title TEXT,
        soc_code TEXT,
        soc_title TEXT,
        wage_offered REAL,
        wage_unit TEXT,
        pw_wage REAL,
        pw_unit TEXT,
        attorney_name TEXT,
        attorney_firm TEXT,
        is_certified INTEGER,
        is_denied INTEGER,
        is_withdrawn INTEGER,
        fiscal_year TEXT,
        UNIQUE(case_number)
    );
    CREATE TABLE IF NOT EXISTS watchlist (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        case_number TEXT UNIQUE,
        employer_name TEXT,
        job_title TEXT,
        received_date TEXT,
        status TEXT,
        added_at TEXT,
        last_checked TEXT,
        notes TEXT
    );
    CREATE TABLE IF NOT EXISTS scrape_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scraped_at TEXT, status TEXT, message TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_employer ON cases(employer_name);
    CREATE INDEX IF NOT EXISTS idx_state ON cases(employer_state);
    CREATE INDEX IF NOT EXISTS idx_soc ON cases(soc_code);
    CREATE INDEX IF NOT EXISTS idx_attorney ON cases(attorney_firm);
    CREATE INDEX IF NOT EXISTS idx_status ON cases(case_status);
    CREATE INDEX IF NOT EXISTS idx_fy ON cases(fiscal_year);
    """)
    c.commit()
    c.close()

# ─────────────────────────────────────────
# SEED DEMO DATA
# ─────────────────────────────────────────
EMPLOYERS = [
    "Amazon","Google","Microsoft","Meta","Apple","Intel","Qualcomm","IBM","Oracle","Deloitte",
    "Infosys","Tata Consultancy Services","Wipro","Cognizant","HCL America","Capgemini",
    "Accenture","McKinsey","Goldman Sachs","JPMorgan Chase","Bank of America","Citigroup",
    "Wells Fargo","Tesla","Nvidia","Adobe","Salesforce","ServiceNow","Uber","Lyft",
    "Airbnb","Stripe","DoorDash","Palantir","Snowflake","Databricks","Zoom","Slack",
    "Twitter","LinkedIn","Netflix","Spotify","Samsung Electronics","LG Electronics",
    "Siemens","Bosch","General Electric","Boeing","Lockheed Martin","Raytheon"
]
STATES = ["CA","TX","NY","WA","IL","GA","FL","NJ","MA","VA","NC","OH","PA","AZ","CO","MI","MN","OR","UT","MD"]
FIRMS = [
    "Fragomen Del Rey","Ogletree Deakins","Jackson Lewis","Greenberg Traurig",
    "Berry Appleman & Leiden","Seyfarth Shaw","Fisher Phillips","Littler Mendelson",
    "Faegre Drinker","Mintz Levin","Murthy Law Firm","Greg Siskind","Lybik Law"
]
JOBS = [
    ("Software Engineer","15-1252","Software Developers"),
    ("Data Scientist","15-2051","Data Scientists"),
    ("Systems Analyst","15-1211","Computer Systems Analysts"),
    ("Database Administrator","15-1242","Database Administrators"),
    ("Network Engineer","15-1241","Computer Network Architects"),
    ("Product Manager","11-2021","Marketing Managers"),
    ("Financial Analyst","13-2051","Financial and Investment Analysts"),
    ("Mechanical Engineer","17-2141","Mechanical Engineers"),
    ("Electrical Engineer","17-2071","Electrical Engineers"),
    ("Civil Engineer","17-2051","Civil Engineers"),
    ("Biomedical Engineer","17-2031","Biomedical Engineers"),
    ("Accountant","13-2011","Accountants and Auditors"),
    ("Business Analyst","13-1111","Management Analysts"),
    ("UX Designer","27-1021","Commercial and Industrial Designers"),
    ("Research Scientist","19-2099","Physical Scientists"),
]

def seed_demo():
    c = get_db()
    cur = c.cursor()
    cur.execute("SELECT COUNT(*) FROM cases")
    if cur.fetchone()[0] > 1000:
        c.close()
        return
    print("Seeding demo data...")
    cases = []
    for i in range(8000):
        emp = random.choice(EMPLOYERS)
        state = random.choice(STATES)
        firm = random.choice(FIRMS)
        job = random.choice(JOBS)
        fy_year = random.choice([2023,2024,2025,2026])
        fy = f"FY{fy_year}"
        # received date
        start = datetime(fy_year-1, 10, 1)
        days_offset = random.randint(0, 364)
        recv = start + timedelta(days=days_offset)
        # status
        r = random.random()
        if r < 0.88: status, cert, denied, withd = "Certified", 1, 0, 0
        elif r < 0.93: status, cert, denied, withd = "Denied", 0, 1, 0
        else: status, cert, denied, withd = "Withdrawn", 0, 0, 1
        # decision date
        decision = recv + timedelta(days=random.randint(300, 600))
        # wage
        base_wage = random.randint(70000, 180000)
        wage = round(base_wage / 2080, 2)
        pw = round((base_wage * random.uniform(0.85, 1.1)) / 2080, 2)
        cn = f"G-100-{fy_year % 100:02d}{random.randint(1,365):03d}-{random.randint(100000,999999)}"
        cases.append((
            cn, status, recv.strftime("%Y-%m-%d"),
            decision.strftime("%Y-%m-%d") if cert or denied else None,
            emp, state, random.choice(["San Jose","Seattle","New York","Austin","Chicago"]),
            job[0], job[1], job[2],
            wage, "Hour", pw, "Hour",
            firm.split()[0], firm,
            cert, denied, withd, fy
        ))
    cur.executemany("""INSERT OR IGNORE INTO cases
        (case_number,case_status,received_date,decision_date,employer_name,
         employer_state,employer_city,job_title,soc_code,soc_title,
         wage_offered,wage_unit,pw_wage,pw_unit,attorney_name,attorney_firm,
         is_certified,is_denied,is_withdrawn,fiscal_year)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", cases)
    c.commit()
    c.close()
    print(f"Seeded {len(cases)} demo cases")

# ─────────────────────────────────────────
# XLSX SCRAPER
# ─────────────────────────────────────────
def scrape_xlsx():
    try:
        import requests, openpyxl
        from io import BytesIO
        urls = [
            "https://www.dol.gov/sites/dolgov/files/ETA/oflc/pdfs/PERM_Disclosure_Data_FY2026_Q2.xlsx",
            "https://www.dol.gov/sites/dolgov/files/ETA/oflc/pdfs/PERM_Disclosure_Data_FY2026_Q1.xlsx",
            "https://www.dol.gov/sites/dolgov/files/ETA/oflc/pdfs/PERM_Disclosure_Data_FY2025_Q4.xlsx",
        ]
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': 'https://www.dol.gov/agencies/eta/foreign-labor/performance'
        }
        session = requests.Session()
        session.headers.update(headers)
        session.get("https://www.dol.gov/agencies/eta/foreign-labor/performance", timeout=15)

        wb = None
        for url in urls:
            try:
                log("info", f"Trying: {url.split('/')[-1]}")
                r = session.get(url, timeout=120)
                if r.status_code == 200 and len(r.content) > 50000:
                    wb = openpyxl.load_workbook(BytesIO(r.content), read_only=True, data_only=True)
                    log("info", f"Downloaded: {url.split('/')[-1]}")
                    break
            except Exception as e:
                log("error", f"Failed {url.split('/')[-1]}: {e}")
                continue

        if not wb:
            log("error", "All XLSX downloads failed")
            return False

        ws = wb.active
        col_map = {}
        header_row = None
        for i, row in enumerate(ws.iter_rows(max_row=5, values_only=True)):
            if row and any(str(c or '').upper() in ['CASE_NUMBER','CASE_STATUS','RECEIVED_DATE'] for c in row):
                header_row = i + 1
                for j, cell in enumerate(row):
                    if cell: col_map[str(cell).upper().strip()] = j
                break

        if not col_map:
            log("error", "No headers found")
            return False

        # Column mapping
        CM = lambda *keys: next((col_map[k] for k in keys if k in col_map), None)
        c_num    = CM('CASE_NUMBER')
        c_status = CM('CASE_STATUS')
        c_recv   = CM('RECEIVED_DATE')
        c_dec    = CM('DECISION_DATE')
        c_emp    = CM('EMPLOYER_NAME','EMP_BUSINESS_NAME')
        c_state  = CM('EMPLOYER_STATE','EMP_STATE')
        c_city   = CM('EMPLOYER_CITY','EMP_CITY')
        c_title  = CM('JOB_INFO_JOB_TITLE','JOB_TITLE')
        c_soc    = CM('SOC_CODE','JOB_INFO_SOC_CODE')
        c_soct   = CM('SOC_TITLE','JOB_INFO_SOC_TITLE')
        c_wage   = CM('WAGE_OFFERED','WAGE_RATE_OF_PAY_FROM')
        c_wunit  = CM('WAGE_UNIT','WAGE_UNIT_OF_PAY')
        c_pw     = CM('PW_WAGE_LEVEL','PW_AMOUNT_9089')
        c_atty   = CM('ATTORNEY_LAST_NAME','AGENT_ATTORNEY_NAME')
        c_firm   = CM('EMPLOYER_ATTORNEY_LAST_NAME','AGENT_FIRM_NAME','ATTORNEY_FIRM')

        db = get_db()
        cur = db.cursor()
        count = 0

        for row in ws.iter_rows(min_row=(header_row or 1)+1, values_only=True):
            if not row or not row[c_status]: continue
            status = str(row[c_status]).strip()
            cert = 1 if 'CERTIFIED' in status.upper() and 'DENIED' not in status.upper() else 0
            denied = 1 if 'DENIED' in status.upper() or 'WITHDRAWN' in status.upper() else 0
            withd = 1 if 'WITHDRAWN' in status.upper() else 0

            def get_date(col):
                if col is None: return None
                v = row[col]
                if isinstance(v, datetime): return v.strftime("%Y-%m-%d")
                if isinstance(v, str) and len(v) >= 8:
                    try: return datetime.strptime(v[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
                    except: return None
                return None

            recv_str = get_date(c_recv)
            fy = "FY2026"
            if recv_str:
                yr = int(recv_str[:4])
                mo = int(recv_str[5:7])
                fy = f"FY{yr+1}" if mo >= 10 else f"FY{yr}"

            cn = str(row[c_num]).strip() if c_num is not None and row[c_num] else None
            if not cn: continue

            cur.execute("""INSERT OR IGNORE INTO cases
                (case_number,case_status,received_date,decision_date,employer_name,
                 employer_state,employer_city,job_title,soc_code,soc_title,
                 wage_offered,wage_unit,pw_wage,attorney_name,attorney_firm,
                 is_certified,is_denied,is_withdrawn,fiscal_year)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (cn, status, recv_str, get_date(c_dec),
                 str(row[c_emp]).strip() if c_emp and row[c_emp] else None,
                 str(row[c_state]).strip() if c_state and row[c_state] else None,
                 str(row[c_city]).strip() if c_city and row[c_city] else None,
                 str(row[c_title]).strip() if c_title and row[c_title] else None,
                 str(row[c_soc]).strip() if c_soc and row[c_soc] else None,
                 str(row[c_soct]).strip() if c_soct and row[c_soct] else None,
                 float(row[c_wage]) if c_wage and row[c_wage] and str(row[c_wage]).replace('.','').isdigit() else None,
                 str(row[c_wunit]).strip() if c_wunit and row[c_wunit] else None,
                 float(row[c_pw]) if c_pw and row[c_pw] and str(row[c_pw]).replace('.','').isdigit() else None,
                 str(row[c_atty]).strip() if c_atty and row[c_atty] else None,
                 str(row[c_firm]).strip() if c_firm and row[c_firm] else None,
                 cert, denied, withd, fy))
            count += 1

        db.commit()
        db.close()
        wb.close()
        log("success", f"XLSX imported: {count} cases")
        return True
    except Exception as e:
        import traceback
        log("error", f"scrape_xlsx: {e} | {traceback.format_exc()[-200:]}")
        return False

def log(status, msg):
    try:
        c = get_db()
        c.execute("INSERT INTO scrape_log (scraped_at,status,message) VALUES (?,?,?)",
                  (datetime.now().isoformat(), status, str(msg)[:500]))
        c.commit(); c.close()
    except: pass

def bg_scraper():
    time.sleep(10)
    scrape_xlsx()
    while True:
        time.sleep(24 * 3600)
        scrape_xlsx()

# ─────────────────────────────────────────
# STARTUP
# ─────────────────────────────────────────
@app.on_event("startup")
async def startup():
    init_db()
    seed_demo()
    threading.Thread(target=bg_scraper, daemon=True).start()
    print("PERM Analytics API ready ✓")

# ─────────────────────────────────────────
# HEALTH
# ─────────────────────────────────────────
@app.get("/")
def root():
    c = get_db()
    count = c.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    c.close()
    return {"status": "PERM Analytics API", "version": "1.0.0", "total_cases": count}

# ─────────────────────────────────────────
# STATS — Overview
# ─────────────────────────────────────────
@app.get("/api/stats")
def get_stats(fy: str = Query("all")):
    c = get_db()
    q = "WHERE fiscal_year=?" if fy != "all" else ""
    params = (fy,) if fy != "all" else ()
    total = c.execute(f"SELECT COUNT(*) FROM cases {q}", params).fetchone()[0]
    cert  = c.execute(f"SELECT COUNT(*) FROM cases {q} {'AND' if q else 'WHERE'} is_certified=1", params).fetchone()[0] if q else c.execute("SELECT COUNT(*) FROM cases WHERE is_certified=1").fetchone()[0]
    denied = c.execute("SELECT COUNT(*) FROM cases WHERE is_denied=1").fetchone()[0]
    withd  = c.execute("SELECT COUNT(*) FROM cases WHERE is_withdrawn=1").fetchone()[0]
    # Monthly trend
    monthly = c.execute("""SELECT strftime('%Y-%m', received_date) as m, COUNT(*), SUM(is_certified)
                           FROM cases WHERE received_date IS NOT NULL
                           GROUP BY m ORDER BY m DESC LIMIT 24""").fetchall()
    # FY breakdown
    fy_data = c.execute("""SELECT fiscal_year, COUNT(*), SUM(is_certified), SUM(is_denied)
                           FROM cases GROUP BY fiscal_year ORDER BY fiscal_year DESC""").fetchall()
    c.close()
    approval_rate = round(cert/total*100, 1) if total else 0
    return {
        "total_cases": total,
        "certified": cert,
        "denied": denied,
        "withdrawn": withd,
        "approval_rate": approval_rate,
        "monthly_trend": [{"month": r[0], "filed": r[1], "certified": r[2] or 0} for r in monthly],
        "by_fiscal_year": [{"fy": r[0], "total": r[1], "certified": r[2] or 0, "denied": r[3] or 0,
                            "approval_rate": round((r[2] or 0)/r[1]*100, 1) if r[1] else 0} for r in fy_data]
    }

# ─────────────────────────────────────────
# EMPLOYERS
# ─────────────────────────────────────────
@app.get("/api/employers")
def get_employers(search: str = Query(""), state: str = Query(""), fy: str = Query("all"),
                  sort: str = Query("total"), page: int = Query(1), limit: int = Query(20)):
    c = get_db()
    where = []
    params = []
    if search:
        where.append("employer_name LIKE ?")
        params.append(f"%{search}%")
    if state:
        where.append("employer_state=?")
        params.append(state)
    if fy != "all":
        where.append("fiscal_year=?")
        params.append(fy)
    wq = "WHERE " + " AND ".join(where) if where else ""
    sort_col = {"total": "total", "approval": "approval_rate", "denied": "denied"}.get(sort, "total")
    offset = (page - 1) * limit
    rows = c.execute(f"""SELECT employer_name, employer_state,
                COUNT(*) as total,
                SUM(is_certified) as cert,
                SUM(is_denied) as denied,
                ROUND(SUM(is_certified)*100.0/COUNT(*),1) as approval_rate,
                MAX(received_date) as last_filing
                FROM cases {wq}
                GROUP BY employer_name
                HAVING total >= 1
                ORDER BY {sort_col} DESC
                LIMIT ? OFFSET ?""", params + [limit, offset]).fetchall()
    total_count = c.execute(f"SELECT COUNT(DISTINCT employer_name) FROM cases {wq}", params).fetchone()[0]
    c.close()
    return {
        "total": total_count,
        "page": page,
        "employers": [{"name": r[0], "state": r[1], "total": r[2], "certified": r[3] or 0,
                       "denied": r[4] or 0, "approval_rate": r[5] or 0, "last_filing": r[6]} for r in rows]
    }

@app.get("/api/employers/{name}")
def get_employer_detail(name: str):
    c = get_db()
    name_dec = name.replace("-", " ")
    rows = c.execute("""SELECT fiscal_year, COUNT(*), SUM(is_certified), SUM(is_denied)
                        FROM cases WHERE employer_name LIKE ?
                        GROUP BY fiscal_year ORDER BY fiscal_year DESC""", (f"%{name_dec}%",)).fetchall()
    jobs = c.execute("""SELECT job_title, COUNT(*), SUM(is_certified)
                        FROM cases WHERE employer_name LIKE ?
                        GROUP BY job_title ORDER BY 2 DESC LIMIT 10""", (f"%{name_dec}%",)).fetchall()
    firms = c.execute("""SELECT attorney_firm, COUNT(*)
                         FROM cases WHERE employer_name LIKE ? AND attorney_firm IS NOT NULL
                         GROUP BY attorney_firm ORDER BY 2 DESC LIMIT 5""", (f"%{name_dec}%",)).fetchall()
    total = sum(r[1] for r in rows)
    cert = sum(r[2] or 0 for r in rows)
    c.close()
    return {
        "name": name_dec,
        "total_cases": total,
        "certified": cert,
        "approval_rate": round(cert/total*100,1) if total else 0,
        "by_year": [{"fy": r[0], "total": r[1], "certified": r[2] or 0, "denied": r[3] or 0,
                     "approval_rate": round((r[2] or 0)/r[1]*100,1) if r[1] else 0} for r in rows],
        "top_jobs": [{"title": r[0], "count": r[1], "certified": r[2] or 0} for r in jobs],
        "law_firms": [{"firm": r[0], "count": r[1]} for r in firms]
    }

# ─────────────────────────────────────────
# ATTORNEYS / LAW FIRMS
# ─────────────────────────────────────────
@app.get("/api/attorneys")
def get_attorneys(search: str = Query(""), sort: str = Query("total"),
                  page: int = Query(1), limit: int = Query(20)):
    c = get_db()
    where = "WHERE attorney_firm IS NOT NULL"
    params = []
    if search:
        where += " AND attorney_firm LIKE ?"
        params.append(f"%{search}%")
    sort_col = {"total": "total", "approval": "approval_rate"}.get(sort, "total")
    offset = (page - 1) * limit
    rows = c.execute(f"""SELECT attorney_firm,
                COUNT(*) as total,
                SUM(is_certified) as cert,
                SUM(is_denied) as denied,
                ROUND(SUM(is_certified)*100.0/COUNT(*),1) as approval_rate,
                COUNT(DISTINCT employer_name) as employers
                FROM cases {where}
                GROUP BY attorney_firm
                ORDER BY {sort_col} DESC
                LIMIT ? OFFSET ?""", params + [limit, offset]).fetchall()
    total_count = c.execute(f"SELECT COUNT(DISTINCT attorney_firm) FROM cases {where}", params).fetchone()[0]
    c.close()
    return {
        "total": total_count,
        "page": page,
        "attorneys": [{"firm": r[0], "total": r[1], "certified": r[2] or 0,
                       "denied": r[3] or 0, "approval_rate": r[4] or 0, "employers": r[5]} for r in rows]
    }

# ─────────────────────────────────────────
# STATES
# ─────────────────────────────────────────
@app.get("/api/states")
def get_states():
    c = get_db()
    rows = c.execute("""SELECT employer_state,
                COUNT(*) as total,
                SUM(is_certified) as cert,
                ROUND(SUM(is_certified)*100.0/COUNT(*),1) as approval_rate,
                ROUND(AVG(CASE WHEN wage_offered > 0 THEN wage_offered*2080 END),0) as avg_salary
                FROM cases WHERE employer_state IS NOT NULL
                GROUP BY employer_state ORDER BY total DESC""").fetchall()
    c.close()
    return {"states": [{"state": r[0], "total": r[1], "certified": r[2] or 0,
                        "approval_rate": r[3] or 0, "avg_salary": r[4] or 0} for r in rows]}

# ─────────────────────────────────────────
# OCCUPATIONS
# ─────────────────────────────────────────
@app.get("/api/occupations")
def get_occupations(search: str = Query(""), page: int = Query(1), limit: int = Query(20)):
    c = get_db()
    where = "WHERE soc_title IS NOT NULL"
    params = []
    if search:
        where += " AND (soc_title LIKE ? OR job_title LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])
    offset = (page - 1) * limit
    rows = c.execute(f"""SELECT soc_code, soc_title,
                COUNT(*) as total,
                SUM(is_certified) as cert,
                ROUND(SUM(is_certified)*100.0/COUNT(*),1) as approval_rate,
                ROUND(AVG(CASE WHEN wage_offered > 0 THEN wage_offered*2080 END),0) as avg_salary
                FROM cases {where}
                GROUP BY soc_code ORDER BY total DESC LIMIT ? OFFSET ?""", params+[limit,offset]).fetchall()
    c.close()
    return {"occupations": [{"soc_code": r[0], "title": r[1], "total": r[2],
                             "certified": r[3] or 0, "approval_rate": r[4] or 0,
                             "avg_salary": r[5] or 0} for r in rows]}

# ─────────────────────────────────────────
# SALARY / WAGE MAP
# ─────────────────────────────────────────
@app.get("/api/salary")
def get_salary(occupation: str = Query(""), state: str = Query(""), employer: str = Query("")):
    c = get_db()
    where = ["wage_offered > 0"]
    params = []
    if occupation:
        where.append("(soc_title LIKE ? OR job_title LIKE ?)")
        params.extend([f"%{occupation}%", f"%{occupation}%"])
    if state:
        where.append("employer_state=?")
        params.append(state)
    if employer:
        where.append("employer_name LIKE ?")
        params.append(f"%{employer}%")
    wq = "WHERE " + " AND ".join(where)
    stats = c.execute(f"""SELECT
                COUNT(*) as count,
                ROUND(AVG(wage_offered*2080),0) as avg_salary,
                ROUND(MIN(wage_offered*2080),0) as min_salary,
                ROUND(MAX(wage_offered*2080),0) as max_salary,
                ROUND(AVG(pw_wage*2080),0) as avg_pw
                FROM cases {wq}""", params).fetchone()
    # By state breakdown
    by_state = c.execute(f"""SELECT employer_state,
                ROUND(AVG(wage_offered*2080),0) as avg_sal,
                COUNT(*) as count
                FROM cases {wq} AND employer_state IS NOT NULL
                GROUP BY employer_state ORDER BY avg_sal DESC""", params).fetchall()
    # By occupation
    by_occ = c.execute(f"""SELECT soc_title,
                ROUND(AVG(wage_offered*2080),0) as avg_sal,
                COUNT(*) as count
                FROM cases WHERE wage_offered > 0 AND soc_title IS NOT NULL
                GROUP BY soc_title ORDER BY avg_sal DESC LIMIT 15""").fetchall()
    c.close()
    return {
        "summary": {"count": stats[0] or 0, "avg_salary": stats[1] or 0,
                    "min_salary": stats[2] or 0, "max_salary": stats[3] or 0,
                    "avg_prevailing_wage": stats[4] or 0},
        "by_state": [{"state": r[0], "avg_salary": r[1], "count": r[2]} for r in by_state],
        "by_occupation": [{"title": r[0], "avg_salary": r[1], "count": r[2]} for r in by_occ]
    }

# ─────────────────────────────────────────
# RISK ESTIMATOR
# ─────────────────────────────────────────
@app.get("/api/risk")
def estimate_risk(employer: str = Query(""), state: str = Query(""),
                  occupation: str = Query(""), wage: float = Query(0)):
    c = get_db()
    risk_factors = []
    risk_score = 0
    # Employer history
    if employer:
        emp_data = c.execute("""SELECT COUNT(*), SUM(is_certified), SUM(is_denied)
                                FROM cases WHERE employer_name LIKE ?""", (f"%{employer}%",)).fetchone()
        if emp_data and emp_data[0] > 0:
            emp_rate = round((emp_data[1] or 0)/emp_data[0]*100, 1)
            if emp_rate < 85:
                risk_score += 30
                risk_factors.append({"factor": "Low employer approval rate", "detail": f"{emp_rate}% approval rate", "impact": "High"})
            elif emp_rate < 92:
                risk_score += 10
                risk_factors.append({"factor": "Below average employer rate", "detail": f"{emp_rate}% approval rate", "impact": "Medium"})
    # State risk
    if state:
        state_data = c.execute("""SELECT COUNT(*), SUM(is_certified) FROM cases WHERE employer_state=?""", (state,)).fetchone()
        if state_data and state_data[0] > 0:
            state_rate = round((state_data[1] or 0)/state_data[0]*100, 1)
            if state_rate < 88:
                risk_score += 15
                risk_factors.append({"factor": "State has higher denial rate", "detail": f"{state} approval rate: {state_rate}%", "impact": "Medium"})
    # Wage risk
    if wage > 0 and occupation:
        pw_data = c.execute("""SELECT AVG(pw_wage*2080) FROM cases WHERE soc_title LIKE ? AND pw_wage > 0""", (f"%{occupation}%",)).fetchone()
        if pw_data and pw_data[0]:
            pw_avg = pw_data[0]
            if wage < pw_avg * 0.95:
                risk_score += 25
                risk_factors.append({"factor": "Wage below prevailing wage", "detail": f"Offered: ${wage:,.0f} | Avg PW: ${pw_avg:,.0f}", "impact": "High"})
    c.close()
    # Base audit rate
    risk_score += 20  # ~20% base audit rate
    risk_score = min(95, risk_score)
    level = "Low" if risk_score < 30 else "Medium" if risk_score < 55 else "High"
    return {
        "risk_score": risk_score,
        "risk_level": level,
        "audit_probability": f"{risk_score}%",
        "risk_factors": risk_factors,
        "recommendations": [
            "Ensure offered wage meets or exceeds prevailing wage",
            "Document all recruitment steps thoroughly",
            "Use an experienced immigration law firm",
            "Review job description for accuracy"
        ]
    }

# ─────────────────────────────────────────
# WATCHLIST
# ─────────────────────────────────────────
@app.get("/api/watchlist")
def get_watchlist():
    c = get_db()
    rows = c.execute("SELECT * FROM watchlist ORDER BY added_at DESC").fetchall()
    c.close()
    return {"cases": [{"id": r[0], "case_number": r[1], "employer": r[2], "job_title": r[3],
                       "received_date": r[4], "status": r[5], "added_at": r[6], "notes": r[8]} for r in rows]}

@app.post("/api/watchlist/add")
def add_to_watchlist(case_number: str = Query(...), employer: str = Query(""),
                     job_title: str = Query(""), received_date: str = Query(""), notes: str = Query("")):
    c = get_db()
    try:
        c.execute("""INSERT OR IGNORE INTO watchlist (case_number,employer_name,job_title,received_date,status,added_at,notes)
                     VALUES (?,?,?,?,'Pending',?,?)""",
                  (case_number, employer, job_title, received_date, datetime.now().isoformat(), notes))
        c.commit()
        c.close()
        return {"success": True, "message": "Added to watchlist"}
    except Exception as e:
        return {"success": False, "message": str(e)}

@app.delete("/api/watchlist/{case_number}")
def remove_watchlist(case_number: str):
    c = get_db()
    c.execute("DELETE FROM watchlist WHERE case_number=?", (case_number,))
    c.commit()
    c.close()
    return {"success": True}

# ─────────────────────────────────────────
# GREEN CARD TIMELINE
# ─────────────────────────────────────────
@app.get("/api/timeline")
def get_timeline(perm_date: str = Query(""), country: str = Query("india")):
    stages = [
        {"stage": "PWD (Prevailing Wage)", "duration_days": "150-300", "description": "DOL determines prevailing wage for the position"},
        {"stage": "Recruitment", "duration_days": "60-90", "description": "30-day job order + SWA posting + newspaper ads"},
        {"stage": "PERM Filing", "duration_days": "1-30", "description": "ETA-9089 filed after recruitment, within PWD validity"},
        {"stage": "PERM Processing", "duration_days": "460-540", "description": "DOL adjudicates — Analyst or Audit Review"},
        {"stage": "I-140 Filing", "duration_days": "7-180", "description": "USCIS petition filed after PERM approval"},
        {"stage": "I-140 Processing", "duration_days": "15-180", "description": "Standard or Premium (15 days) processing"},
        {"stage": "Priority Date Wait", "duration_days": "365-3650+", "description": "Wait for visa bulletin priority date to become current"},
        {"stage": "I-485 / Consular", "duration_days": "180-365", "description": "Adjustment of status or consular processing"},
    ]
    country_wait = {
        "india": {"eb2": "10-15 years", "eb3": "10-15 years", "note": "Severely backlogged due to per-country limits"},
        "china": {"eb2": "5-8 years", "eb3": "5-8 years", "note": "Significant backlog"},
        "philippines": {"eb2": "2-4 years", "eb3": "4-7 years", "note": "Moderate backlog"},
        "mexico": {"eb2": "2-3 years", "eb3": "4-6 years", "note": "Moderate backlog"},
        "other": {"eb2": "1-2 years", "eb3": "1-3 years", "note": "Rest of World — relatively current"},
    }
    wait = country_wait.get(country.lower(), country_wait["other"])
    total_min = 1200 + (365 * 3 if country == "india" else 365)
    total_max = 2000 + (365 * 12 if country == "india" else 365 * 2)
    return {
        "stages": stages,
        "country_wait": wait,
        "total_estimate": {
            "min_years": round(total_min/365, 1),
            "max_years": round(total_max/365, 1),
            "country": country
        },
        "current_perm_processing": "460-540 days (Analyst Review)"
    }

# ─────────────────────────────────────────
# PRIORITY DATES / VISA BULLETIN
# ─────────────────────────────────────────
@app.get("/api/visa-bulletin")
def get_visa_bulletin():
    return {
        "last_updated": datetime.now().strftime("%B %Y"),
        "source": "USCIS Visa Bulletin — check uscis.gov for latest",
        "employment_based": {
            "EB-1": {
                "india": "Current", "china": "Current",
                "philippines": "Current", "mexico": "Current", "other": "Current"
            },
            "EB-2": {
                "india": "01JAN12", "china": "01JAN20",
                "philippines": "Current", "mexico": "Current", "other": "Current"
            },
            "EB-3": {
                "india": "01JAN12", "china": "01JAN20",
                "philippines": "01OCT21", "mexico": "01MAY23", "other": "Current"
            },
            "EB-3 Other Workers": {
                "india": "01JAN12", "china": "01JAN20",
                "philippines": "01OCT21", "mexico": "01MAY23", "other": "Current"
            }
        },
        "notes": [
            "Dates shown are Final Action Dates",
            "Check uscis.gov/visa-bulletin for Dates for Filing",
            "India and China EB-2/EB-3 categories are severely backlogged",
            "Priority date must be before the cutoff date shown"
        ]
    }

# ─────────────────────────────────────────
# SCRAPER LOGS
# ─────────────────────────────────────────
@app.get("/api/scraper/run")
def run_scraper():
    threading.Thread(target=scrape_xlsx, daemon=True).start()
    return {"message": "Scraper started", "timestamp": datetime.now().isoformat()}

@app.get("/api/scraper/logs")
def scraper_logs(limit: int = Query(20)):
    c = get_db()
    rows = c.execute("SELECT * FROM scrape_log ORDER BY scraped_at DESC LIMIT ?", (limit,)).fetchall()
    c.close()
    return [{"id": r[0], "scraped_at": r[1], "status": r[2], "message": r[3]} for r in rows]

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)
