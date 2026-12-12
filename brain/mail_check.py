"""On-demand Gmail check (B1): IMAP pull with vault-held app passwords,
promo/spam filter, local LLM briefing. READ ONLY - DHONI never sends mail.

Credentials (never in repo, never in chat transcripts):
  vault key `mail_personal_user` / `mail_personal_app_password`
  vault key `mail_work_user`     / `mail_work_app_password`
Configured by the user running (their own terminal):
  python brain\\vault_manager.py mail_personal_user <address>
  python brain\\vault_manager.py mail_personal_app_password <16-char app password>
"""
import email as _email
import imaplib
import re
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime

IMAP_HOST = "imap.gmail.com"   # default; overridden per-account via _imap_host()
MAX_MSGS = 12         # newest N per account per check
SINCE_DAYS = 3        # IMAP SINCE window
BODY_SNIPPET = 400    # chars kept from each body

ACCOUNTS = [
    ("personal", "mail_personal_user", "mail_personal_app_password"),
    ("work", "mail_work_user", "mail_work_app_password"),
]


def _imap_host(user):
    """IMAP host from the account address.

    Gmail + Google Workspace (custom domains whose MX is aspmx.l.google.com)
    both use imap.gmail.com. Other domains try imap.<domain>.
    """
    domain = (user or "").rsplit("@", 1)[-1].lower() if "@" in (user or "") else ""
    if domain in ("gmail.com", "googlemail.com"):
        return "imap.gmail.com"
    if domain:
        # known Google Workspace on this machine: cumail.in (MX aspmx.l.google.com)
        if domain == "cumail.in":
            return "imap.gmail.com"
        return f"imap.{domain}"
    return IMAP_HOST

# promo/marketing heuristics - counted and kept OUT of the spoken briefing
_PROMO_SUBJ = re.compile(
    r"\b(promo|offer|deal|sale|% ?off|discount|coupon|newsletter|unsubscribe|"
    r"exclusive|flash|black friday|limited time|buy \d|order (confirmed|shipped)|"
    r"your (daily|weekly|monthly) (digest|update|summary))\b", re.I)
_PROMO_SENDER = re.compile(
    r"^(?:no-?reply|do-?not-?reply|notifications?|mailer|marketing|promotions?|"
    r"deals?|newsletters?|info|hello|team|support)@", re.I)


def _decode_hdr(v):
    if not v:
        return ""
    parts = []
    for frag, enc in decode_header(v):
        if isinstance(frag, bytes):
            try:
                parts.append(frag.decode(enc or "utf-8", errors="replace"))
            except Exception:
                parts.append(frag.decode("utf-8", errors="replace"))
        else:
            parts.append(frag)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _body_text(msg, limit=BODY_SNIPPET):
    """First text/plain part (else html-stripped) -> short snippet."""
    text = ""
    try:
        if msg.is_multipart():
            for part in msg.walk():
                ctype = part.get_content_type()
                disp = str(part.get("Content-Disposition") or "")
                if ctype in ("text/plain", "text/html") and "attachment" not in disp:
                    payload = part.get_payload(decode=True) or b""
                    charset = part.get_content_charset() or "utf-8"
                    text = payload.decode(charset, errors="replace")
                    if ctype == "text/plain":
                        break
        else:
            payload = msg.get_payload(decode=True) or b""
            text = payload.decode(msg.get_content_charset() or "utf-8", errors="replace")
    except Exception:
        text = ""
    text = re.sub(r"<[^>]+>", " ", text)          # html -> text
    text = re.sub(r"&nbsp;|&#\d+;", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def classify(msg):
    """'promo' | 'mail' - heuristics: mailing-list headers, no-reply senders,
    marketing subjects. Spam itself is never fetched (Gmail Spam excluded)."""
    if msg.get("List-Unsubscribe"):
        return "promo"
    sender = parseaddr(msg.get("From") or "")[1].lower()
    local = sender.split("@")[0] if "@" in sender else sender
    if _PROMO_SENDER.match(local + "@"):
        return "promo"
    if _PROMO_SUBJ.search(msg.get("Subject") or ""):
        return "promo"
    return "mail"


def _parse_msg(raw):
    msg = _email.message_from_bytes(raw)
    date = msg.get("Date")
    dt = None
    try:
        dt = parsedate_to_datetime(date) if date else None
    except Exception:
        dt = None
    return {
        "from": _decode_hdr(msg.get("From")),
        "sender_email": (parseaddr(msg.get("From") or "")[1] or "").lower(),
        "subject": _decode_hdr(msg.get("Subject")) or "(no subject)",
        "date": dt.isoformat(timespec="minutes") if dt else (date or ""),
        "snippet": _body_text(msg),
        "kind": classify(msg),
    }


def fetch_account(user, app_password, max_msgs=MAX_MSGS, since_days=SINCE_DAYS):
    """One IMAP account -> (messages, error). Newest first; Spam never touched."""
    import datetime as _dt
    since = (_dt.date.today() - _dt.timedelta(days=since_days)).strftime("%d-%b-%Y")
    msgs = []
    host = _imap_host(user)
    M = imaplib.IMAP4_SSL(host, timeout=15)
    try:
        M.login(user, app_password)
        M.select("INBOX", readonly=True)          # BODY.PEEK + readonly = unread kept
        _, data = M.search(None, f"(SINCE {since})")
        ids = (data[0] or b"").split()[-max_msgs:]
        for mid in reversed(ids):                  # newest first
            _, rd = M.fetch(mid, "(BODY.PEEK[])")
            if rd and rd[0]:
                raw = rd[0][1] if isinstance(rd[0], tuple) else rd[0]
                if raw:
                    msgs.append(_parse_msg(raw))
        return msgs, None
    except imaplib.IMAP4.error as e:
        return [], f"IMAP auth/protocol error for {user}: {e}"
    except Exception as e:
        return [], f"IMAP error for {user}: {e}"
    finally:
        try:
            M.logout()
        except Exception:
            pass


def read_mail(brief_fn=None):
    """Orchestrator for the gateway.

    Returns {"ok", "spoken", "counts", "errors"}.
    brief_fn: injectable for tests -> (messages) -> briefing text;
    defaults to the local LLM (query_llm).
    """
    from brain.vault_manager import get_secret

    accounts = []
    for label, uk, pk in ACCOUNTS:
        u = (get_secret(uk) or "").strip()
        p = (get_secret(pk) or "").strip()
        if u and p:
            accounts.append((label, u, p))
    if not accounts:
        return {"ok": False,
                "spoken": ("I do not have mail credentials configured yet, boss. "
                           "Set them up with the vault commands in the README."),
                "counts": {}, "errors": []}

    all_msgs, errors, skipped = [], [], 0
    for label, u, p in accounts:
        msgs, err = fetch_account(u, p)
        if err:
            errors.append(err)
        for m in msgs:
            m["account"] = label
        skipped += sum(1 for m in msgs if m["kind"] == "promo")
        all_msgs.extend(m for m in msgs if m["kind"] == "mail")

    all_msgs.sort(key=lambda m: m["date"], reverse=True)
    if not all_msgs:
        spoken = ("No new mail in the last few days, boss.")
        if errors:
            spoken += " (One account could not be checked.)"
        return {"ok": not errors, "spoken": spoken,
                "counts": {"mails": 0, "promos_skipped": skipped}, "errors": errors}

    if brief_fn is None:
        brief_fn = _simple_brief
    try:
        spoken = brief_fn(all_msgs[:8], skipped)
    except Exception as e:
        first = all_msgs[0]
        spoken = (f"{len(all_msgs)} new mails. Oldest-first unread preview: "
                  f"{first['sender_email']} - {first['subject']}.")
        errors.append(f"brief failed: {e}")
    return {"ok": True, "spoken": spoken,
            "counts": {"mails": len(all_msgs), "promos_skipped": skipped},
            "errors": errors, "messages": all_msgs}


def _acct(m):
    """'personal' | 'work' -> spoken inbox name."""
    a = (m.get("account") or "").lower()
    return "professional" if a == "work" else (a or "personal")


def _simple_brief(msgs, skipped):
    """User spec 2026-12-12: from X + subject only; 2026-12-12 add: which inbox."""
    if not msgs:
        return "No new mail, boss."
    if len(msgs) == 1:
        m = msgs[0]
        return (f"You have received a {_acct(m)} mail from "
                f"{m.get('sender_email') or m.get('from')}. "
                f"Subject: {m.get('subject')}.")
    lines = [f"You have received {len(msgs)} mails."]
    for m in msgs[:6]:
        sender = m.get("sender_email") or m.get("from") or "unknown"
        lines.append(f"{_acct(m).capitalize()} mail from {sender}: {m.get('subject')}.")
    if len(msgs) > 6:
        lines.append(f"And {len(msgs) - 6} more.")
    return " ".join(lines)


def _llm_brief(msgs, skipped):
    from brain.rag_engine import query_llm
    lines = []
    for m in msgs:
        lines.append(f"- [{m['account']}] {m['sender_email']} | {m['subject']} | {m['date']}\n  {m['snippet']}")
    payload = "\n".join(lines)
    prompt = (
        f"Inbox mails:\n{payload}\n\n"
        f"Write a spoken briefing for DHONI's user in at most 60 words: start with "
        f"\"{len(msgs)} new mails, {skipped} promos skipped.\" then mark IMPORTANT "
        f"(action needed, personal, money, deadline) mails with a star, one short "
        f"line each, and group the rest in one line. No invented details."
    )
    return query_llm(prompt, system_prompt=(
        "You are DHONI summarizing an inbox. Only use the given mails. "
        "Reply with the briefing text only - no preamble, no sign-off."))
