#!/usr/bin/env python3
"""Secret Santa: draw names and email each person their match.

employees.csv needs the header: name,email

Usage:
  python secret_santa.py            # dry run, sends nothing
  python secret_santa.py --send     # send the real emails

Environment variables for --send:
  SMTP_USER, SMTP_PASSWORD, SMTP_HOST (default smtp.gmail.com), SMTP_PORT (587)
"""
import argparse
import csv
import json
import os
import random
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

STATE = Path("santa_state.json")  # secret: holds the draw; do not open or share

TERMS = """Terms and Conditions
1. Keep your match a secret until the reveal.
2. Gift budget: INR 500 to 1,000.
3. Gifts must be workplace-appropriate and respectful.
4. No cash, alcohol, tobacco or offensive items.
5. Bring your wrapped gift, labelled with the recipient's name, by 24 December.
6. Participation is voluntary. If you cannot take part, tell the organiser at once.
"""


def load_people(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        people = [{"name": r["name"].strip(), "email": r["email"].strip().lower()}
                  for r in csv.DictReader(f)]
    if len(people) < 3:
        raise SystemExit("Need at least 3 participants.")
    if any(not p["name"] or "@" not in p["email"] for p in people):
        raise SystemExit("Every row needs a name and a valid email.")
    if len({p["email"] for p in people}) != len(people):
        raise SystemExit("Duplicate email addresses found.")
    return people


def draw(people):
    """Shuffle into one circle: nobody gets themselves, everyone gets one gift."""
    order = people[:]
    random.SystemRandom().shuffle(order)
    return [{"giver": g, "receiver": r, "sent": False}
            for g, r in zip(order, order[1:] + order[:1])]


def build_email(pair, sender):
    msg = EmailMessage()
    msg["Subject"] = "Your Secret Santa match"
    msg["From"] = sender
    msg["To"] = pair["giver"]["email"]
    msg.set_content(
        f"Hi {pair['giver']['name']},\n\n"
        f"You are the Secret Santa for: {pair['receiver']['name']}\n\n"
        f"{TERMS}\nHappy gifting!\n"
    )
    return msg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="employees.csv")
    ap.add_argument("--send", action="store_true")
    args = ap.parse_args()
    people = load_people(args.csv)

    if not args.send:
        print(f"Dry run OK: {len(people)} participants. Nothing sent.\n\n{TERMS}")
        return

    user, password = os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"]
    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "587"))

    with smtplib.SMTP(host, port, timeout=30) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(user, password)

        # Reuse a saved draw so a rerun never changes anyone's match
        pairs = json.loads(STATE.read_text()) if STATE.exists() else draw(people)
        STATE.write_text(json.dumps(pairs))

        failed = 0
        for pair in pairs:
            if pair["sent"]:
                continue
            try:
                smtp.send_message(build_email(pair, user))
                pair["sent"] = True
                STATE.write_text(json.dumps(pairs))
                print(f"Sent to {pair['giver']['email']}")
            except (smtplib.SMTPException, OSError) as e:
                failed += 1
                print(f"FAILED {pair['giver']['email']}: {e}")

    print("All emails sent." if not failed else f"{failed} failed. Run again to retry.")


if __name__ == "__main__":
    main()
