
import os
import smtplib
from email.message import EmailMessage
from dotenv import load_dotenv

load_dotenv()

GMAIL_ADDRESS = os.getenv("GMAIL_ADDRESS")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD")


def send_email(to_email, subject, message):
    if not GMAIL_ADDRESS or not GMAIL_APP_PASSWORD:
        print("Gmail settings are missing in .env")
        return False

    try:
        email = EmailMessage()

        email["From"] = GMAIL_ADDRESS
        email["To"] = to_email
        email["Subject"] = subject
        email.set_content(message)

        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
            server.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
            server.send_message(email)

        print("Email sent successfully!")
        return True

    except Exception as error:
        print("Email sending failed:", type(error).__name__)
        return False


if __name__ == "__main__":
    recipient = GMAIL_ADDRESS

    success = send_email(
        recipient,
        "Finova Email Test",
        "Congratulations! Your Finova Gmail email service is working."
    )

    if success:
        print("Check your Gmail inbox.")
