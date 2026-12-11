"""Nightly email of the daily report (D-041). The body is the same template markdown the RPT panel shows,
rendered to simple HTML here (our own fixed template, so a small converter is enough: headings,
bullets, tables, bold and italics) plus the plain markdown as the text part. No LLM.

SMTP over SSL with credentials from the environment only (GitHub secrets SMTP_USER, SMTP_PASSWORD,
REPORT_EMAIL_TO). The recipient address is never stored in the repository."""

from __future__ import annotations

import html
import re
import smtplib
import ssl
from email.message import EmailMessage

_TD = "border:1px solid #ccc;padding:2px 6px;text-align:left;vertical-align:top"


def _inline(s: str) -> str:
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", s)
    s = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"<i>\1</i>", s)
    return s


def md_to_html(md: str) -> str:
    out: list[str] = []
    lines = md.splitlines()
    i, depth = 0, 0

    def close_lists(to: int = 0) -> None:
        nonlocal depth
        while depth > to:
            out.append("</ul>")
            depth -= 1

    while i < len(lines):
        ln = lines[i]
        if ln.startswith("|"):
            close_lists()
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            body = [r for r in rows[1:] if not all(set(c) <= set("-: ") for c in r)]
            out.append('<table style="border-collapse:collapse;font-size:12px;margin:4px 0">')
            out.append("<tr>" + "".join(f'<th style="{_TD};background:#f2f2f2">{_inline(c)}</th>' for c in rows[0]) + "</tr>")
            for r in body:
                out.append("<tr>" + "".join(f'<td style="{_TD}">{_inline(c)}</td>' for c in r) + "</tr>")
            out.append("</table>")
            continue
        m = re.match(r"^(#{1,3}) (.*)", ln)
        b = re.match(r"^( *)- (.*)", ln)
        if m:
            close_lists()
            n = len(m.group(1))
            out.append(f'<h{n} style="margin:14px 0 4px;color:#b35900">{_inline(m.group(2))}</h{n}>')
        elif b:
            want = len(b.group(1)) // 2 + 1
            while depth < want:
                out.append('<ul style="margin:2px 0;padding-left:18px">')
                depth += 1
            close_lists(want)
            out.append(f"<li>{_inline(b.group(2))}</li>")
        elif ln.strip():
            close_lists()
            out.append(f'<p style="margin:4px 0">{_inline(ln)}</p>')
        else:
            close_lists()
        i += 1
    close_lists()
    return ('<div style="font-family:Menlo,Consolas,monospace;font-size:13px;color:#111;max-width:900px">'
            + "\n".join(out) + "</div>")


def build_message(md: str, date: str, sender: str, to: str, prefix: str, tldr_line: str = "") -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"{prefix} {date}" + (f": {tldr_line}" if tldr_line else "")
    msg["From"] = sender
    msg["To"] = to
    msg.set_content(md)
    msg.add_alternative(md_to_html(md), subtype="html")
    return msg


def subject_summary(metrics: dict) -> str:
    """Short subject tail from the report's metrics, e.g. "book $99,530 (today -0.02%), 7 orders"."""
    eq, day = metrics.get("total_equity"), metrics.get("total_day")
    parts = []
    if eq is not None:
        parts.append(f"book ${eq:,.0f}" + (f" (today {day:+.2%})" if day is not None else ""))
    if metrics.get("orders") is not None:
        parts.append(f"{metrics['orders']} orders")
    return ", ".join(parts)


def send(msg: EmailMessage, host: str, port: int, user: str, password: str, timeout: float = 30) -> None:
    with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=timeout) as s:
        s.login(user, password)
        s.send_message(msg)
