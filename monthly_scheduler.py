"""Finova monthly reports for users who explicitly opted in.

Usage:
    python monthly_scheduler.py --test   # Check subscriptions; send nothing
    python monthly_scheduler.py          # Schedule for 1st, 09:00 IST

Run one scheduler process only. Keep your laptop awake and the process running.
"""

import os
import smtplib
import sqlite3
import sys
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from dotenv import dotenv_values

from monthly_reports import (
    get_db,
    init_reports_db,
    load_monthly_data,
    generate_ai_insights,
    build_monthly_pdf,
)

BASE_DIR = Path(__file__).resolve().parent
INDIA_TIME = ZoneInfo("Asia/Kolkata")


def previous_month():
    today = datetime.now(INDIA_TIME).date()
    return (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def gmail_settings():
    env = dotenv_values(BASE_DIR / ".env")
    sender = os.environ.get("GMAIL_ADDRESS") or env.get("GMAIL_ADDRESS")
    password = os.environ.get("GMAIL_APP_PASSWORD") or env.get("GMAIL_APP_PASSWORD")
    if not sender or not password:
        raise ValueError("GMAIL_ADDRESS or GMAIL_APP_PASSWORD is missing in .env")
    return sender.strip(), password.strip()


def initialize():
    init_reports_db()
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS monthly_email_history (
                user_id INTEGER NOT NULL,
                report_month TEXT NOT NULL,
                sent_at TEXT NOT NULL,
                PRIMARY KEY (user_id, report_month),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)


def subscribed_users():
    with get_db() as conn:
        return conn.execute("""
            SELECT u.id, u.email
            FROM users AS u
            JOIN email_preferences AS p ON p.user_id = u.id
            WHERE p.monthly_reports_enabled = 1
              AND u.email IS NOT NULL
              AND trim(u.email) <> ''
            ORDER BY u.id
        """).fetchall()


def already_sent(user_id, month):
    with get_db() as conn:
        return conn.execute("""
            SELECT 1 FROM monthly_email_history
            WHERE user_id = ? AND report_month = ?
        """, (user_id, month)).fetchone() is not None


def send_user_report(user, month, sender, password):
    # Check again just before sending, in case the user opted out.
    with get_db() as conn:
        opted_in = conn.execute("""
            SELECT 1 FROM email_preferences
            WHERE user_id = ? AND monthly_reports_enabled = 1
        """, (user["id"],)).fetchone()
    if not opted_in or already_sent(user["id"], month):
        return False

    data = load_monthly_data(user["id"], month)
    insights = generate_ai_insights(data)
    pdf = build_monthly_pdf(data, insights)

    message = EmailMessage()
    message["From"] = sender
    message["To"] = user["email"]
    message["Subject"] = f"Finova Financial Report - {data['month_name']} {data['year']}"
    message.set_content(
        f"Your Finova financial report for {data['month_name']} {data['year']} "
        "is attached. You can disable automatic reports in Finova."
    )
    message.add_attachment(
        pdf.getvalue(),
        maintype="application",
        subtype="pdf",
        filename=f"Finova_Report_{month}.pdf",
    )

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(sender, password)
        smtp.send_message(message)

    with get_db() as conn:
        conn.execute("""
            INSERT INTO monthly_email_history (user_id, report_month, sent_at)
            VALUES (?, ?, ?)
        """, (user["id"], month, datetime.now(INDIA_TIME).isoformat()))
    return True


def monthly_email_job(test=False):
    initialize()
    month = previous_month()
    users = subscribed_users()
    pending = [u for u in users if not already_sent(u["id"], month)]

    print(f"Previous report month: {month}")
    print(f"Subscribed users: {len(users)}")
    print(f"Reports pending: {len(pending)}")

    if test:
        print("SAFE TEST COMPLETE: No PDFs generated and no emails sent.")
        return

    if not pending:
        print("No reports to send.")
        return

    try:
        sender, password = gmail_settings()
    except ValueError as exc:
        print(f"Configuration error: {exc}")
        return

    for user in pending:
        try:
            if send_user_report(user, month, sender, password):
                print(f"Sent report for user ID {user['id']}.")
            else:
                print(f"Skipped user ID {user['id']} (opted out or already sent).")
        except (smtplib.SMTPException, OSError, sqlite3.Error, Exception) as exc:
            # Continue with other users without printing sensitive report contents.
            print(f"Failed for user ID {user['id']}: {type(exc).__name__}")


scheduler = BlockingScheduler(timezone=INDIA_TIME)
scheduler.add_job(
    monthly_email_job,
    trigger="cron",
    day=1,
    hour=9,
    minute=0,
    id="finova_monthly_email",
    replace_existing=True,
    max_instances=1,
    coalesce=True,
)


if __name__ == "__main__":
    if "--test" in sys.argv:
        monthly_email_job(test=True)

    elif "--send-test-email" in sys.argv:
        from dotenv import dotenv_values

        env = dotenv_values(BASE_DIR / ".env")
        test_email = (
            os.environ.get("FINOVA_REPORT_USER_EMAIL")
            or env.get("FINOVA_REPORT_USER_EMAIL")
        )

        if not test_email:
            print("ERROR: Test email is missing in .env.")
        else:
            initialize()

            with get_db() as conn:
                user = conn.execute("""
                    SELECT users.id, users.email
                    FROM users
                    JOIN email_preferences
                      ON users.id = email_preferences.user_id
                    WHERE lower(users.email) = ?
                      AND email_preferences.monthly_reports_enabled = 1
                """, (test_email.strip().lower(),)).fetchone()

            if user is None:
                print("Test account not found or monthly emails disabled.")
            else:
                month = previous_month()

                if already_sent(user["id"], month):
                    print("Report already sent. No duplicate email sent.")
                else:
                    sender, password = gmail_settings()
                    if send_user_report(user, month, sender, password):
                        print("SUCCESS: Test account report emailed!")
                    else:
                        print("Email skipped.")

    else:
        print("Finova scheduler started: 1st of each month, 9:00 AM IST")
        print("Keep this terminal open. No email is sent on startup.")
        scheduler.start()

