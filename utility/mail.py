import asyncio
import base64
import json
import urllib.error
import urllib.request
from email.message import EmailMessage
from html import escape
from pathlib import Path

import aiosmtplib

from config.config import settings
from config.models import Applicant, Enquiry

TEMPLATE = Path(__file__).with_name("enquiry_email.html").read_text(encoding="utf-8")

async def send_email(enquiry: Enquiry) -> None:
    mail = EmailMessage()
    mail["Subject"] = f"Consultation request from {enquiry.name}"
    mail["To"] = settings.mail_to
    mail["Reply-To"] = enquiry.email
    mail.set_content(
        f"Name:    {enquiry.name}\n"
        f"Company: {enquiry.company or '-'}\n"
        f"Email:   {enquiry.email}\n"
        f"Phone:   {enquiry.phone or '-'}\n"
        f"Service: {enquiry.service or '-'}\n"
        f"\n{enquiry.message.strip()}\n"
    )
    mail.add_alternative(
        TEMPLATE.format(
            name=escape(enquiry.name),
            company=escape(enquiry.company) or "&ndash;",
            email=escape(enquiry.email),
            phone=escape(enquiry.phone) or "&ndash;",
            service=escape(enquiry.service) or "Not specified",
            message=escape(enquiry.message.strip()).replace("\n", "<br>"),
        ),
        subtype="html",
    )

    await deliver(mail)


async def deliver(mail: EmailMessage) -> None:
    mail["From"] = settings.mail_from or settings.smtp_user
    if settings.bravo_api:
        return await asyncio.to_thread(send_through_brevo, mail)
    await aiosmtplib.send(
        mail,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user,
        password=settings.smtp_password,
        use_tls=True,
        timeout=20,
    )


# The same email over Brevo's HTTP API instead of SMTP, for hosts that block outgoing port 465.
# Blocking on purpose: deliver() runs it in a thread, so no new dependency is needed for one call.
def send_through_brevo(mail: EmailMessage) -> None:
    text, html = mail.get_body(("plain",)), mail.get_body(("html",))
    payload = {
        "sender": {"email": mail["From"], "name": "FORTHZEN"},
        "to": [{"email": address.strip()} for address in mail["To"].split(",") if address.strip()],
        "subject": mail["Subject"],
    }
    if text:
        payload["textContent"] = text.get_content()
    if html:
        payload["htmlContent"] = html.get_content()
    if mail["Reply-To"]:
        payload["replyTo"] = {"email": mail["Reply-To"]}
    attachments = [
        {"name": part.get_filename(), "content": base64.b64encode(part.get_payload(decode=True)).decode()}
        for part in mail.iter_attachments()
    ]
    if attachments:
        payload["attachment"] = attachments
    request = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode(),
        headers={"api-key": settings.bravo_api_key, "content-type": "application/json", "accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            reply.read()
    # Brevo explains a refusal in the body (wrong key, unverified sender), which the caller logs.
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Brevo refused the email ({error.code}): {error.read().decode()[:300]}") from None


async def send_application(applicant: Applicant, job_title: str, cv: bytes) -> None:
    mail = EmailMessage()
    mail["Subject"] = f"Job application: {job_title} - {applicant.name}"
    mail["To"] = settings.careers_mail_to
    mail["Reply-To"] = applicant.email
    mail.set_content(
        f"Job:   {job_title}\nName:  {applicant.name}\nEmail: {applicant.email}\nPhone: {applicant.phone}\n"
    )
    mail.add_attachment(cv, maintype="application", subtype="pdf", filename=f"CV - {applicant.name}.pdf")
    await deliver(mail)


async def send_code(to: str, code: str) -> None:
    mail = EmailMessage()
    mail["Subject"] = "Your FORTHZEN verification code"
    mail["To"] = to
    mail.set_content(f"Your code is {code}. It works for 10 minutes.\n\nIf you did not ask for this, ignore this email.\n")
    await deliver(mail)


async def send_reset(to: str, link: str) -> None:
    mail = EmailMessage()
    mail["Subject"] = "Reset your FORTHZEN admin password"
    mail["To"] = to
    mail.set_content(f"Use this link within 30 minutes to choose a new password:\n\n{link}\n\nIf you did not ask for this, ignore this email.\n")
    await deliver(mail)
