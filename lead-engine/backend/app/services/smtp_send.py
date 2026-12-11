"""Sends email from the company's own mailbox over SMTP (Gmail / Google Workspace or Outlook: an app password).

The mailbox's own domain already proves the mail is ours (SPF and DKIM set up with the mail provider), so nothing
has to be added to DNS. The provider keeps a copy in the mailbox's Sent folder, and replies come back to it.
"""

import asyncio
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

SMTP_SSL_CLASS = smtplib.SMTP_SSL  # tests put fakes here
SMTP_CLASS = smtplib.SMTP
TIMEOUT = 30


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    username: str
    password: str
    sender_name: str
    reply_to: str

    @property
    def is_gmail(self) -> bool:
        return self.host.endswith("gmail.com") or self.host.endswith("googlemail.com")


def config_of(secret: str | None, cfg: dict) -> SmtpConfig | None:
    user = str(cfg.get("username") or "").strip().lower()
    if not secret or not user:
        return None
    try:
        port = int(cfg.get("smtp_port") or 465)
    except (TypeError, ValueError):
        port = 465
    return SmtpConfig(
        host=str(cfg.get("smtp_host") or "smtp.gmail.com").strip(),
        port=port,
        username=user,
        password=secret.replace(" ", ""),  # Google shows app passwords in groups of four
        sender_name=str(cfg.get("sender_name") or "").strip(),
        reply_to=str(cfg.get("reply_to") or "").strip().lower(),
    )


def _open(cfg: SmtpConfig) -> smtplib.SMTP:
    context = ssl.create_default_context()
    if cfg.port == 465:
        server = SMTP_SSL_CLASS(cfg.host, cfg.port, timeout=TIMEOUT, context=context)
    else:
        server = SMTP_CLASS(cfg.host, cfg.port, timeout=TIMEOUT)
        server.starttls(context=context)
    server.login(cfg.username, cfg.password)
    return server


def _check(cfg: SmtpConfig) -> str:
    server = _open(cfg)
    try:
        server.noop()
    finally:
        try:
            server.quit()
        except smtplib.SMTPException:
            pass
    return f"signed in to {cfg.host} as {cfg.username}"


async def check(cfg: SmtpConfig) -> str:
    """Signs in and out; sends nothing."""
    return await asyncio.to_thread(_check, cfg)


def _send(cfg: SmtpConfig, msg: EmailMessage) -> None:
    server = _open(cfg)
    try:
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except smtplib.SMTPException:
            pass


async def send(cfg: SmtpConfig, msg: EmailMessage) -> None:
    await asyncio.to_thread(_send, cfg, msg)
