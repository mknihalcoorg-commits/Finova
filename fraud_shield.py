
"""Finova AI Fraud & Scam Shield."""

from pathlib import Path
from datetime import datetime, timezone
from functools import wraps
import json
import os
import re
import secrets
import sqlite3

from flask import (
    Blueprint, current_app, jsonify,
    redirect, render_template, request,
    session, url_for
)
from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "database.db"

fraud_bp = Blueprint("fraud_shield", __name__)

# Scam warning-sign detection rules
RULES = [
    (
        "OTP, PIN or password request",
        r"\b(?:otp|one[\s-]?time password|"
        r"upi[\s-]?pin|atm[\s-]?pin|cvv|"
        r"share (?:your )?password)\b",
        35,
        "Never share OTPs, PINs, CVVs or passwords."
    ),
    (
        "Urgent pressure",
        r"\b(?:urgent|immediately|right now|"
        r"act now|last warning|limited time|"
        r"within \d+ (?:minutes?|hours?)|"
        r"account (?:will be )?blocked)\b",
        18,
        "Do not act under pressure. Verify independently."
    ),
    (
        "Lottery, prize or reward claim",
        r"\b(?:lottery|jackpot|congratulations|"
        r"you (?:have )?won|winner|"
        r"claim (?:your )?(?:prize|reward)|"
        r"free gift|cash prize)\b",
        35,
        "Unexpected prizes are common scam tactics."
    ),
    (
        "Advance payment request",
        r"\b(?:pay|send|deposit|transfer)\b"
        r".{0,90}\b(?:fee|charge|tax|"
        r"processing|registration|"
        r"claim|unlock|release)\b"
        r"|"
        r"\b(?:fee|charge|tax)\b"
        r".{0,90}\b(?:claim|receive|"
        r"prize|reward|refund)\b",
        35,
        "Never pay an unexpected fee to receive a prize or refund."
    ),
    (
        "Suspicious KYC or bank verification",
        r"\b(?:kyc.{0,35}(?:update|expired|"
        r"verify|suspend)|verify.{0,30}"
        r"(?:bank account|identity)|"
        r"bank account.{0,25}(?:blocked|"
        r"suspended|frozen))\b",
        25,
        "Contact your bank through its official app or number."
    ),
    (
        "Suspicious shortened link",
        r"https?://(?:www\.)?"
        r"(?:bit\.ly|tinyurl\.com|t\.co|"
        r"cutt\.ly|shorturl\.at)/\S+",
        20,
        "Do not open unexpected shortened links."
    ),
    (
        "Remote access or screen sharing",
        r"\b(?:anydesk|teamviewer|"
        r"screen[\s-]?share|remote[\s-]?access|"
        r"install (?:this|the) app)\b",
        30,
        "Do not give unknown people remote access to your device."
    ),
    (
        "Suspicious UPI payment request",
        r"(?:scan.{0,35}qr.{0,35}receive|"
        r"upi.{0,25}pin.{0,35}receive|"
        r"approve.{0,25}collect request|"
        r"enter.{0,25}pin.{0,35}refund)",
        40,
        "Receiving money does not require entering your UPI PIN."
    ),
    (
        "Suspicious account verification link",
        r"(?:click|open|visit|tap)"
        r".{0,35}(?:link|website|url)"
        r".{0,60}(?:verify|login|kyc|"
        r"bank|account|password)"
        r"|"
        r"(?:verify|login|update)"
        r".{0,35}(?:https?://\S+)",
        25,
        "Use the official website or app instead of message links."
    ),
]

def db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_fraud_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS fraud_scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                content_preview TEXT NOT NULL,
                risk_score INTEGER NOT NULL,
                risk_level TEXT NOT NULL,
                reasons TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)


def require_login(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify({
                    "error": "Please log in first."
                }), 401
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def csrf_token():
    if "_fraud_csrf" not in session:
        session["_fraud_csrf"] = secrets.token_urlsafe(32)
    return session["_fraud_csrf"]


def analyze(message):
    findings = []
    score = 0

    for label, pattern, points, advice in RULES:
        if re.search(pattern, message, re.IGNORECASE):
            score += points
            findings.append({
                "label": label,
                "advice": advice
            })

    score = min(score, 100)

    # Additional warning for combined prize + payment
    labels = {item["label"] for item in findings}

    if (
        "Lottery, prize or reward claim" in labels
        and "Advance payment request" in labels
    ):
        score = max(score, 85)

    if score >= 60:
        level = "High"
    elif score >= 25:
        level = "Medium"
    else:
        level = "Low"

    return score, level, findings


def ai_explanation(level, findings):
    """Explain detected warning signs without sending original messages."""

    env = dotenv_values(BASE_DIR / ".env")
    key = os.environ.get("GROQ_API_KEY") or env.get("GROQ_API_KEY")

    if not key:
        return None

    try:
        from groq import Groq

        client = Groq(api_key=key)

        labels = ", ".join(
            item["label"] for item in findings
        ) or "No matching warning patterns"

        response = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are Finova's fraud safety assistant. "
                        "Explain scam warning signs in simple English. "
                        "Use Indian financial examples where helpful. "
                        "Never guarantee that a message is safe. "
                        "Do not request private banking details. "
                        "Provide 2 to 4 sentences of practical guidance."
                    )
                },
                {
                    "role": "user",
                    "content": (
                        f"Risk level: {level}. "
                        f"Detected signs: {labels}. "
                        "Explain the risks and safe next steps. "
                        "The original message is not provided."
                    )
                }
            ],
            temperature=0.2,
            max_completion_tokens=250
        )

        return (
            response.choices[0].message.content or ""
        ).strip() or None

    except Exception as error:
        current_app.logger.warning(
            "Fraud AI unavailable: %s",
            type(error).__name__
        )
        return None


def save_scan(user_id, score, level, findings):
    reasons = ", ".join(
        item["label"] for item in findings
    ) or "No warning patterns matched"

    with db() as conn:
        conn.execute("""
            INSERT INTO fraud_scans
            (
                user_id, content_preview, risk_score,
                risk_level, reasons, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            "[Original message not stored]",
            score,
            level,
            reasons,
            datetime.now(timezone.utc).isoformat()
        ))


def perform_scan(message, user_id):
    score, level, findings = analyze(message)

    save_scan(user_id, score, level, findings)

    ai_text = ai_explanation(level, findings)

    if findings:
        details = "; ".join(
            item["advice"] for item in findings
        )
    else:
        details = (
            "No matching warning patterns were found. "
            "This does not mean the message is safe."
        )

    explanation = (
        f"Risk score: {score}/100. "
        f"Detected: "
        f"{', '.join(item['label'] for item in findings) or 'No known patterns'}. "
        f"{details}"
    )

    if ai_text:
        explanation += "\n\nAI Guidance: " + ai_text

    return {
        "risk_score": score,
        "risk_level": level,
        "explanation": explanation,
        "findings": findings,
        "ai": ai_text
    }


# Main Fraud Shield webpage
@fraud_bp.route("/fraud-shield", methods=["GET", "POST"])
@require_login
def fraud_shield():
    init_fraud_db()

    result = None
    error = None

    if request.method == "POST":
        submitted_token = request.form.get(
            "csrf_token", ""
        )

        if not secrets.compare_digest(
            submitted_token, csrf_token()
        ):
            error = "Invalid form token. Refresh the page."

        else:
            message = request.form.get(
                "message", ""
            ).strip()

            if not message or len(message) > 3000:
                error = "Enter 1 to 3000 characters."
            else:
                result = perform_scan(
                    message,
                    session["user_id"]
                )

    with db() as conn:
        history = [
            dict(row)
            for row in conn.execute("""
                SELECT id, risk_score, risk_level,
                       reasons, created_at
                FROM fraud_scans
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT 8
            """, (session["user_id"],)).fetchall()
        ]

    return render_template(
        "fraud_shield.html",
        result=result,
        error=error,
        history=history,
        csrf_token=csrf_token()
    )


# API used by your existing HTML scanner
@fraud_bp.route("/api/fraud-shield", methods=["POST"])
@require_login
def fraud_shield_api():
    init_fraud_db()

    # Basic same-origin protection for local use
    origin = request.headers.get("Origin")
    if origin:
        from urllib.parse import urlsplit

        source = urlsplit(origin)
        destination = urlsplit(request.host_url)

        if (
            source.scheme != destination.scheme
            or source.netloc != destination.netloc
        ):
            return jsonify({
                "error": "Invalid request origin."
            }), 403

    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return jsonify({
            "error": "Invalid request."
        }), 400

    message = payload.get("message", "")

    if not isinstance(message, str):
        return jsonify({
            "error": "Please enter valid text."
        }), 400

    message = message.strip()

    if not message or len(message) > 3000:
        return jsonify({
            "error": "Enter 1 to 3000 characters."
        }), 400

    result = perform_scan(
        message,
        session["user_id"]
    )

    return jsonify(result)
