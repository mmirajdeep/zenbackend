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
    mail["From"] = settings.smtp_user
    await aiosmtplib.send(
        mail,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user,
        password=settings.smtp_password,
        use_tls=True,
        timeout=20,
    )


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
