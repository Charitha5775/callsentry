"""PII masking, encrypted transient payload handling, and sensitive credential redaction."""

import base64
import hashlib
import re
from typing import Any, Dict

from cryptography.fernet import Fernet, InvalidToken

_SSN_RE = re.compile(r"\b(\d{3})-(\d{2})-(\d{4})\b")
_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})(?!\d)")
_OTP_CONTEXT_RE = re.compile(
    r"(?i)\b(otp|one[- ]time[- ]pass(?:code|word)|verification\s+code|pin|cvv|cvc)\b(\s*(?:is|:|=|was|number)?\s*)(\d{3,8})\b"
)
_PASSWORD_CONTEXT_RE = re.compile(
    r"(?i)\b(password|passcode|secret\s+key|api\s*key|bearer\s+token)\b(\s*(?:is|:|=)?\s*)([^\s,;]{3,64})"
)
_ROUTING_ACCT_RE = re.compile(
    r"(?i)\b(account\s*(?:number|no|#)|routing\s*(?:number|no|#)|iban)\b(\s*(?:is|:|=)?\s*)([A-Z0-9-]{6,24})"
)


def passes_luhn(digits: str) -> bool:
    """Return True if a digit string passes the Luhn checksum."""
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    total = 0
    reverse = digits[::-1]
    for idx, ch in enumerate(reverse):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _mask_card(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = re.sub(r"\D", "", raw)
    if passes_luhn(digits):
        return f"[REDACTED_CARD_****{digits[-4:]}]"
    return raw


def mask_pii(text: str) -> str:
    """Mask PII and sensitive credentials while preserving diagnostic context."""
    if not text:
        return text
    masked = _SSN_RE.sub(r"[REDACTED_SSN_***-**-\3]", text)
    masked = _CARD_CANDIDATE_RE.sub(_mask_card, masked)
    masked = _OTP_CONTEXT_RE.sub(r"\1\2[REDACTED_CODE]", masked)
    masked = _PASSWORD_CONTEXT_RE.sub(r"\1\2[REDACTED_SECRET]", masked)
    masked = _ROUTING_ACCT_RE.sub(r"\1\2[REDACTED_ACCOUNT]", masked)
    masked = _EMAIL_RE.sub(r"\1***@\2", masked)
    masked = _PHONE_RE.sub("[REDACTED_PHONE]", masked)
    return masked


def redact_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively mask sensitive keys and string values for safe logging."""
    sensitive_keys = {"password", "secret", "token", "api_key", "authorization", "otp", "cvv", "pin", "ssn"}
    out: Dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in sensitive_keys:
            out[k] = "[REDACTED]"
        elif isinstance(v, dict):
            out[k] = redact_dict(v)
        elif isinstance(v, str):
            out[k] = mask_pii(v)
        else:
            out[k] = v
    return out


def _fernet_from_secret(secret: str) -> Fernet:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_transcript(text: str, secret: str) -> str:
    """Encrypt normalized transcript for at-rest protection during async worker evaluation."""
    if not text:
        return ""
    return _fernet_from_secret(secret).encrypt(text.encode("utf-8")).decode("ascii")


def decrypt_transcript(token: str, secret: str) -> str:
    """Decrypt normalized transcript inside worker evaluation."""
    if not token:
        return ""
    try:
        return _fernet_from_secret(secret).decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken:
        return ""

