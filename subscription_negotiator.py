
from pathlib import Path
from datetime import date
from functools import wraps
import os
import sqlite3

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash
)

from dotenv import dotenv_values


# ---------------------------------
# FINOVA SUBSCRIPTION NEGOTIATOR
# ---------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "database.db"

subscription_bp = Blueprint(
    "subscription",
    __name__
)


# ---------------------------------
# DATABASE CONNECTION
# ---------------------------------

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_subscription_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                amount REAL NOT NULL,
                billing_cycle TEXT NOT NULL,
                usage_level TEXT NOT NULL,
                renewal_date TEXT,
                created_at TEXT NOT NULL
            )
        """)


# ---------------------------------
# LOGIN PROTECTION
# ---------------------------------

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect("/login")
        return fn(*args, **kwargs)

    return wrapper


# ---------------------------------
# COST CALCULATION
# ---------------------------------

def monthly_cost(amount, cycle):
    if cycle == "Yearly":
        return amount / 12

    return amount


# ---------------------------------
# AI NEGOTIATION MESSAGE
# ---------------------------------

def generate_ai_message(name, amount, cycle):

    env = dotenv_values(BASE_DIR / ".env")

    api_key = (
        os.environ.get("GROQ_API_KEY")
        or env.get("GROQ_API_KEY")
    )

    fallback_message = (
        f"Hello, I currently use {name} and pay "
        f"₹{amount:.2f} on a {cycle.lower()} basis. "
        "I would like to continue using your service, "
        "but I am looking for a more affordable plan. "
        "Could you please let me know if any discounts, "
        "promotional offers, or lower-cost plans "
        "are available? Thank you."
    )

    if not api_key:
        return fallback_message

    try:
        from groq import Groq

        client = Groq(api_key=api_key)

        response = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a helpful subscription "
                        "negotiation assistant. Write a "
                        "polite and professional discount "
                        "request message in simple English. "
                        "Keep it under 120 words. "
                        "Do not invent guaranteed discounts."
                    )
                },
                {
                    "role": "user",
                    "content": (
                        f"Subscription name: {name}\n"
                        f"Price: INR {amount:.2f}\n"
                        f"Billing cycle: {cycle}\n"
                        "Generate a discount request message."
                    )
                }
            ],
            temperature=0.3,
            max_completion_tokens=250
        )

        message = response.choices[0].message.content

        return message.strip() if message else fallback_message

    except Exception:
        return fallback_message


# ---------------------------------
# SUBSCRIPTION DASHBOARD
# ---------------------------------

@subscription_bp.route(
    "/subscriptions",
    methods=["GET", "POST"]
)
@login_required
def subscriptions():

    init_subscription_db()

    user_id = session["user_id"]

    if request.method == "POST":

        name = request.form.get("name", "").strip()

        cycle = request.form.get(
            "billing_cycle", "Monthly"
        )

        usage = request.form.get(
            "usage_level", "Medium"
        )

        renewal = request.form.get(
            "renewal_date", ""
        ).strip()

        try:
            amount = float(
                request.form.get("amount", "0")
            )
        except (ValueError, TypeError):
            amount = 0

        if (
            not name
            or len(name) > 100
            or not (0 < amount <= 10000000)
            or cycle not in ("Monthly", "Yearly")
            or usage not in ("Low", "Medium", "High")
        ):
            flash("Please enter valid subscription details.")

            return redirect(
                url_for("subscription.subscriptions")
            )

        if renewal:
            try:
                date.fromisoformat(renewal)
            except ValueError:
                flash("Please enter a valid renewal date.")

                return redirect(
                    url_for("subscription.subscriptions")
                )

        with get_db() as conn:
            conn.execute("""
                INSERT INTO subscriptions (
                    user_id,
                    name,
                    amount,
                    billing_cycle,
                    usage_level,
                    renewal_date,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                user_id,
                name,
                amount,
                cycle,
                usage,
                renewal or None,
                date.today().isoformat()
            ))

        flash("Subscription added successfully!")

        return redirect(
            url_for("subscription.subscriptions")
        )

    with get_db() as conn:
        rows = conn.execute("""
            SELECT *
            FROM subscriptions
            WHERE user_id = ?
            ORDER BY id DESC
        """, (user_id,)).fetchall()

    items = [dict(row) for row in rows]

    total_monthly = sum(
        monthly_cost(
            item["amount"],
            item["billing_cycle"]
        )
        for item in items
    )

    total_yearly = total_monthly * 12

    potential_savings = sum(
        monthly_cost(
            item["amount"],
            item["billing_cycle"]
        )
        for item in items
        if item["usage_level"] == "Low"
    )

    return render_template(
        "subscription_negotiator.html",
        subscriptions=items,
        total_monthly=total_monthly,
        total_yearly=total_yearly,
        potential_savings=potential_savings
    )


# ---------------------------------
# DELETE SUBSCRIPTION
# ---------------------------------

@subscription_bp.route(
    "/subscriptions/delete/<int:item_id>",
    methods=["POST"]
)
@login_required
def delete_subscription(item_id):

    init_subscription_db()

    with get_db() as conn:
        conn.execute("""
            DELETE FROM subscriptions
            WHERE id = ?
            AND user_id = ?
        """, (
            item_id,
            session["user_id"]
        ))

    flash("Subscription deleted successfully!")

    return redirect(
        url_for("subscription.subscriptions")
    )


# ---------------------------------
# AI NEGOTIATION
# ---------------------------------

@subscription_bp.route(
    "/subscriptions/negotiate/<int:item_id>",
    methods=["POST"]
)
@login_required
def negotiate(item_id):

    init_subscription_db()

    with get_db() as conn:
        row = conn.execute("""
            SELECT *
            FROM subscriptions
            WHERE id = ?
            AND user_id = ?
        """, (
            item_id,
            session["user_id"]
        )).fetchone()

        if row is None:
            flash("Subscription not found.")

            return redirect(
                url_for("subscription.subscriptions")
            )

    message = generate_ai_message(
        row["name"],
        row["amount"],
        row["billing_cycle"]
    )

    with get_db() as conn:
        rows = conn.execute("""
            SELECT *
            FROM subscriptions
            WHERE user_id = ?
            ORDER BY id DESC
        """, (session["user_id"],)).fetchall()

    items = [dict(item) for item in rows]

    total_monthly = sum(
        monthly_cost(
            item["amount"],
            item["billing_cycle"]
        )
        for item in items
    )

    potential_savings = sum(
        monthly_cost(
            item["amount"],
            item["billing_cycle"]
        )
        for item in items
        if item["usage_level"] == "Low"
    )

    return render_template(
        "subscription_negotiator.html",
        subscriptions=items,
        total_monthly=total_monthly,
        total_yearly=total_monthly * 12,
        potential_savings=potential_savings,
        negotiation_message=message
    )
