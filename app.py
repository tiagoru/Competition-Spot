# russomanno 29.10.2025
# app.py
import os
import sqlite3
from contextlib import closing
from datetime import datetime, date
import smtplib
from email.mime.text import MIMEText

import streamlit as st
import pandas as pd

st.set_page_config(page_title="Competition Spot Booker", layout="wide")

# ------------------------- Config / Secrets -------------------------
def get_secret(key, default=None):
    # Prefer st.secrets, fallback to env vars
    try:
        return st.secrets[key]
    except Exception:
        return os.environ.get(key, default)

SMTP_HOST = get_secret("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(get_secret("SMTP_PORT", "587"))
SMTP_USER = get_secret("SMTP_USER", "")
SMTP_PASS = get_secret("SMTP_PASS", "")
FROM_EMAIL = get_secret("FROM_EMAIL", SMTP_USER or "no-reply@example.com")

ADMIN_PASSCODE = get_secret("ADMIN_PASSCODE", "letmein")  # simple organizer guard

DB_PATH = "competition.db"

# ------------------------- DB Helpers -------------------------
def db():
    conn = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with closing(db()) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS competitions(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                location TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                total_spots INTEGER NOT NULL,
                organizer_email TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS requests(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                competition_id INTEGER NOT NULL,
                athlete_name TEXT NOT NULL,
                athlete_email TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','approved','declined')),
                requested_at TEXT NOT NULL,
                FOREIGN KEY (competition_id) REFERENCES competitions(id)
            )
        """)

def spots_left(conn, comp_id):
    total = conn.execute("SELECT total_spots FROM competitions WHERE id=?", (comp_id,)).fetchone()["total_spots"]
    approved = conn.execute("SELECT COUNT(*) AS c FROM requests WHERE competition_id=? AND status='approved'", (comp_id,)).fetchone()["c"]
    return total - approved

# ------------------------- Email -------------------------
def send_email(to_addr: str, subject: str, body: str):
    if not (SMTP_HOST and SMTP_PORT and FROM_EMAIL):
        st.warning("Email not sent: SMTP settings are missing. Configure SMTP_HOST/SMTP_PORT/FROM_EMAIL.")
        return False
    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = FROM_EMAIL
        msg["To"] = to_addr

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as s:
            s.starttls()
            if SMTP_USER and SMTP_PASS:
                s.login(SMTP_USER, SMTP_PASS)
            s.send_message(msg)
        return True
    except Exception as e:
        st.error(f"Failed to send email: {e}")
        return False

# ------------------------- UI -------------------------
init_db()
st.title("🏅 Competition Spot Booker")

tabs = st.tabs(["Competition Setup", "Book a Spot", "Organizer"])

# ---- Competition Setup ----
with tabs[0]:
    st.subheader("Create or select a competition")

    with closing(db()) as conn:
        comps = pd.read_sql_query("SELECT * FROM competitions ORDER BY created_at DESC", conn)
    if not comps.empty:
        st.dataframe(comps.rename(columns={
            "id":"ID","name":"Name","location":"Location",
            "start_date":"Start","end_date":"End","total_spots":"Total Spots",
            "organizer_email":"Organizer Email","created_at":"Created"
        }), use_container_width=True)

    with st.form("new_comp"):
        c1, c2 = st.columns([1,1])
        with c1:
            name = st.text_input("Competition name*", placeholder="City Open 2025")
            location = st.text_input("Location*", placeholder="Berlin Olympiastadion")
        with c2:
            start_date = st.date_input("Start date*", value=date.today())
            end_date = st.date_input("End date*", value=date.today())
        c3, c4 = st.columns([1,1])
        with c3:
            total_spots = st.number_input("Total spots available*", min_value=1, max_value=10000, value=20, step=1)
        with c4:
            organizer_email = st.text_input("Responsible person's email*", placeholder="organizer@example.com")

        submitted = st.form_submit_button("Create competition")
        if submitted:
            if not (name and location and organizer_email and start_date and end_date):
                st.error("Please fill in all required fields (*)")
            elif end_date < start_date:
                st.error("End date cannot be before start date.")
            else:
                with closing(db()) as conn, conn:
                    conn.execute("""
                        INSERT INTO competitions(name, location, start_date, end_date, total_spots, organizer_email, created_at)
                        VALUES(?,?,?,?,?,?,?)
                    """, (name, location, str(start_date), str(end_date), int(total_spots), organizer_email, datetime.utcnow().isoformat()))
                st.success("Competition created.")

# ---- Book a Spot ----
with tabs[1]:
    st.subheader("Request a spot")
    with closing(db()) as conn:
        comps = conn.execute("SELECT * FROM competitions ORDER BY created_at DESC").fetchall()

    if not comps:
        st.info("No competitions yet. Create one in the 'Competition Setup' tab.")
    else:
        comp_map = {f"{c['name']} — {c['location']} ({c['start_date']} → {c['end_date']})": c for c in comps}
        comp_key = st.selectbox("Competition", list(comp_map.keys()))
        comp = comp_map[comp_key]

        with closing(db()) as conn:
            left = spots_left(conn, comp["id"])
        st.metric("Available spots", left)

        st.caption(f"Organizer: {comp['organizer_email']}  •  Total spots: {comp['total_spots']}  •  Dates: {comp['start_date']} → {comp['end_date']}")

        st.divider()
        st.write("Enter your details to request a spot:")
        with st.form("request_spot"):
            athlete_name = st.text_input("Your name*", placeholder="Jane Doe")
            athlete_email = st.text_input("Your email*", placeholder="jane@example.com")
            submitted = st.form_submit_button("Request spot")

            if submitted:
                with closing(db()) as conn:
                    left_now = spots_left(conn, comp["id"])
                    if left_now <= 0:
                        st.error("Sorry, no spots left.")
                    else:
                        with conn:
                            conn.execute("""
                                INSERT INTO requests(competition_id, athlete_name, athlete_email, status, requested_at)
                                VALUES(?,?,?,?,?)
                            """, (comp["id"], athlete_name.strip(), athlete_email.strip(), "pending", datetime.utcnow().isoformat()))
                        st.success("Request submitted. The organizer has been notified via email.")

                        # Email organizer
                        subject = f"[Action Needed] Spot request for {comp['name']}"
                        body = (
                            f"Hello,\n\n"
                            f"{athlete_name} ({athlete_email}) has requested a spot for:\n"
                            f"- Competition: {comp['name']}\n"
                            f"- Location: {comp['location']}\n"
                            f"- Dates: {comp['start_date']} → {comp['end_date']}\n\n"
                            f"Please open the Organizer tab in the app to approve or decline.\n\n"
                            f"— Competition Spot Booker"
                        )
                        send_email(comp["organizer_email"], subject, body)

        with closing(db()) as conn:
            my_reqs = pd.read_sql_query(
                "SELECT r.id, r.status, r.requested_at FROM requests r WHERE r.athlete_email=? AND r.competition_id=? ORDER BY r.requested_at DESC",
                conn, params=(st.session_state.get("last_email", athlete_email), comp["id"])
            )

        if not my_reqs.empty:
            st.subheader("Your recent requests for this competition")
            st.dataframe(my_reqs, use_container_width=True)

# ---- Organizer ----
with tabs[2]:
    st.subheader("Organizer moderation")
    passcode = st.text_input("Organizer passcode", type="password", help="Set ADMIN_PASSCODE via Streamlit secrets or env var.")
    if passcode != ADMIN_PASSCODE:
        st.info("Enter correct passcode to manage requests.")
    else:
        with closing(db()) as conn:
            comps = conn.execute("SELECT * FROM competitions ORDER BY created_at DESC").fetchall()
        if not comps:
            st.info("No competitions yet.")
        else:
            comp_map = {f"{c['name']} — {c['location']} ({c['start_date']} → {c['end_date']})": c for c in comps}
            comp_key = st.selectbox("Competition to manage", list(comp_map.keys()))
            comp = comp_map[comp_key]

            with closing(db()) as conn:
                left = spots_left(conn, comp["id"])
                df = pd.read_sql_query("""
                    SELECT r.id, r.athlete_name, r.athlete_email, r.status, r.requested_at
                    FROM requests r
                    WHERE r.competition_id=?
                    ORDER BY r.requested_at ASC
                """, conn, params=(comp["id"],))
            c1, c2, c3 = st.columns(3)
            c1.metric("Total spots", comp["total_spots"])
            c2.metric("Spots left", left)
            c3.metric("Pending requests", int((df["status"]=="pending").sum()) if not df.empty else 0)

            st.write("Requests")
            st.dataframe(df, use_container_width=True)

            st.divider()
            st.write("Approve / Decline a request")
            if df.empty:
                st.info("No requests yet.")
            else:
                pending_ids = df.loc[df["status"]=="pending", "id"].tolist()
                if not pending_ids:
                    st.success("No pending requests.")
                else:
                    req_id = st.selectbox("Select request ID", pending_ids)
                    action_col1, action_col2 = st.columns(2)
                    with action_col1:
                        if st.button("Approve"):
                            with closing(db()) as conn:
                                left_now = spots_left(conn, comp["id"])
                                req = conn.execute("SELECT * FROM requests WHERE id=?", (req_id,)).fetchone()
                                if not req:
                                    st.error("Request not found.")
                                elif req["status"] != "pending":
                                    st.warning("Request already processed.")
                                elif left_now <= 0:
                                    st.error("No spots left. Cannot approve.")
                                else:
                                    with conn:
                                        conn.execute("UPDATE requests SET status='approved' WHERE id=?", (req_id,))
                                    st.success("Approved and confirmation email sent (if SMTP configured).")
                                    # Email athlete
                                    subject = f"✅ Spot confirmed — {comp['name']}"
                                    body = (
                                        f"Hi {req['athlete_name']},\n\n"
                                        f"Your spot for {comp['name']} ({comp['location']}, {comp['start_date']} → {comp['end_date']}) is CONFIRMED.\n"
                                        f"See you there!\n\n— Competition Spot Booker"
                                    )
                                    send_email(req["athlete_email"], subject, body)
                    with action_col2:
                        if st.button("Decline"):
                            with closing(db()) as conn, conn:
                                req = conn.execute("SELECT * FROM requests WHERE id=?", (req_id,)).fetchone()
                                if not req:
                                    st.error("Request not found.")
                                elif req["status"] != "pending":
                                    st.warning("Request already processed.")
                                else:
                                    conn.execute("UPDATE requests SET status='declined' WHERE id=?", (req_id,))
                                    st.success("Declined.")
                                    # Email athlete (optional)
                                    subject = f"❌ Spot declined — {comp['name']}"
                                    body = (
                                        f"Hi {req['athlete_name']},\n\n"
                                        f"Unfortunately your spot request for {comp['name']} was declined.\n"
                                        f"You may contact the organizer at {comp['organizer_email']} for details.\n\n— Competition Spot Booker"
                                    )
                                    send_email(req["athlete_email"], subject, body)
