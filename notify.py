"""Emails the run summary with the Excel sheet (and the HTML report) attached.

Needs these settings (GitHub → repo → Settings → Secrets and variables → Actions):
  SMTP_USER   the Gmail address that sends the mail
  SMTP_PASS   a Google App password for that address (not the normal password)
  EMAIL_TO    who gets it — one address, or several separated by commas
Optional: SMTP_HOST (default smtp.gmail.com), SMTP_PORT (default 587), EMAIL_FROM
"""
import os
import smtplib
import ssl
from collections import Counter
from email.message import EmailMessage

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def send_all(meta, issues, summary, xlsx_path, html_path, fixed=None):
    user = os.environ.get("SMTP_USER", "").strip()
    pw = os.environ.get("SMTP_PASS", "").strip()
    to = os.environ.get("EMAIL_TO", "").strip()
    if not (user and pw and to):
        print("[email] not sent — SMTP_USER, SMTP_PASS and EMAIL_TO must be set")
        return []
    host = os.environ.get("SMTP_HOST", "").strip() or "smtp.gmail.com"
    port = int(os.environ.get("SMTP_PORT", "").strip() or 587)

    from report import shown_rows
    sev = Counter(i["severity"] for i in shown_rows(issues, meta.get("category_rules")))
    subject = f"BeastLife PDP check · {meta['run_at']} · {sev.get('BROKEN', 0)} broken, {sev.get('MISSING', 0)} missing"
    if not meta.get("first_run"):
        subject += f" · {meta['new']} new, {meta['resolved']} fixed"

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.environ.get("EMAIL_FROM", "").strip() or user
    msg["To"] = to
    msg.set_content(summary + "\n\nExcel sheet attached (tabs: Summary, All issues, New issues, Fixed).")
    from report import email_html
    msg.add_alternative(email_html(meta, issues, fixed or []), subtype="html")
    maintype, subtype = XLSX.split("/")
    msg.add_attachment(xlsx_path.read_bytes(), maintype=maintype, subtype=subtype, filename=xlsx_path.name)
    msg.add_attachment(html_path.read_bytes(), maintype="text", subtype="html", filename="PDP-report.html")

    ctx = ssl.create_default_context()
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=ctx) as s:
                s.login(user, pw)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port) as s:
                s.starttls(context=ctx)
                s.login(user, pw)
                s.send_message(msg)
    except Exception as e:
        print(f"[email] failed: {e}")
        raise
    print(f"[email] sent to {to}")
    return ["email"]
