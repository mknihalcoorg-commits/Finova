
"""Finova AI Subscription Negotiator."""

from pathlib import Path
from datetime import date
from functools import wraps
import os
import sqlite3

from flask import (
    Blueprint, render_template, request,
    redirect, url_for, session, flash
)
from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "database.db"

subscription_bp = Blueprint(
    "subscription",
    __name__
)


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


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def monthly_cost(amount, cycle):
    if cycle == "Yearly":
        return amount / 12
    return amount


def generate_ai_message(name, amount, cycle):
    env = dotenv_values(BASE_DIR / ".env")
    api_key = (
        os.environ.get("GROQ_API_KEY")
        or env.get("GROQ_API_KEY")
    )

    if not api_key:
        return (
            f"Hello, I currently pay ₹{amount:.2f} "
            f"{cycle.lower()} for {name}. "
            "Could you please let me know if "
            "any discounts or affordable plans "
            "are available? Thank you."
        )

    try:
        from groq import Groq

        client = Groq(api_key=api_key)

        response = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Write a polite, professional "
                        "subscription discount request. "
                        "Use simple English. "
                        "Do not invent special offers. "
                        "Keep it under 120 words."
                    )
                },
                {
                    "role": "user",
                    "content": (
                        f"Subscription: {name}. "
                        f"Cost: INR {amount:.2f}. "
                        f"Billing: {cycle}. "
                        "Draft a discount request."
                    )
                }
            ],
            temperature=0.3,
            max_completion_tokens=250
        )

        return (
            response.choices[0].message.content
            or "Unable to generate message."
        ).strip()

    except Exception:
        return (
            f"Hello, I use {name} and currently "
            f"pay ₹{amount:.2f} {cycle.lower()}. "
            "Are there any discounts or lower-cost "
            "plans available? Thank you."
        )


@subscription_bp.route(
    "/subscriptions",
    methods=["GET", "POST"]
)
@login_required
def subscriptions():
    init_subscription_db()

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
        except ValueError:
            amount = 0

        if (
            not name
            or len(name) > 100
            or not 0 < amount <= 10000000
            or cycle not in ("Monthly", "Yearly")
            or usage not in ("Low", "Medium", "High")
        ):
            flash("Please enter valid details.")
            return redirect(url_for(
                "subscription.subscriptions"
            ))

        if renewal:
            try:
                date.fromisoformat(renewal)
            except ValueError:
                flash("Invalid renewal date.")
                return redirect(url_for(
                    "subscription.subscriptions"
                ))

        with get_db() as conn:
            conn.execute("""
                INSERT INTO subscriptions
                (
                    user_id, name, amount,
                    billing_cycle, usage_level,
                    renewal_date, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                session["user_id"],
                name,
                amount,
                cycle,
                usage,
                renewal or None,
                date.today().isoformat()
            ))

        flash("Subscription added successfully!")
        return redirect(url_for(
            "subscription.subscriptions"
        ))

    with get_db() as conn:
        rows = conn.execute("""
            SELECT * FROM subscriptions
            WHERE user_id = ?
            ORDER BY id DESC
        """, (session["user_id"],)).fetchall()

    items = [dict(row) for row in rows]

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
        potential_savings=potential_savings
    )


@subscription_bp.route(
    "/subscriptions/delete/<int:item_id>",
    methods=["POST"]
)
@login_required
def delete_subscription(item_id):
    with get_db() as conn:
        conn.execute("""
            DELETE FROM subscriptions
            WHERE id = ? AND user_id = ?
        """, (
            item_id,
            session["user_id"]
        ))

    flash("Subscription removed.")
    return redirect(url_for(
        "subscription.subscriptions"
    ))


@subscription_bp.route(
    "/subscriptions/negotiate/<int:item_id>",
    methods=["POST"]
)
@login_required
def negotiate(item_id):
    with get_db() as conn:
        row = conn.execute("""
            SELECT * FROM subscriptions
            WHERE id = ? AND user_id = ?
        """, (
            item_id,
            session["user_id"]
        )).fetchone()

    if row is None:
        flash("Subscription not found.")
        return redirect(url_for(
            "subscription.subscriptions"
        ))

    message = generate_ai_message(
        row["name"],
        row["amount"],
        row["billing_cycle"]
    )

    return render_template(
        "subscription_negotiator.html",
        subscriptions=[],
        total_monthly=0,
        total_yearly=0,
        potential_savings=0,
        negotiation_message=message
    )
