"""Shared SMS parsing, privacy masking, payment extraction, and hybrid classification rules.

Used by ml-backend/app.py so inference matches the Android app's SmsClassifier.kt logic.
"""

from __future__ import annotations

import re

AMOUNT_RE = re.compile(
    r"(?:(?:rs\.?|inr|₹|rupees?)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?))"
    r"|(?:\b([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*/-)",
    re.IGNORECASE,
)
URL_RE = re.compile(r"https?://\S+|www\.\S+|bit\.ly/\S+|tinyurl\.com/\S+", re.IGNORECASE)
SHORT_URL_RE = re.compile(
    r"(?:https?://)?(?:bit\.ly|tinyurl\.com|cutt\.ly|rb\.gy|is\.gd|shorturl\.at|t\.ly|goo\.gl|tiny\.cc)/\S+",
    re.IGNORECASE,
)
ACCT_RE = re.compile(r"(?i)(a/?c|acct|account|card)\s*(?:no\.?|ending|with)?\s*[:.\-]?\s*[xX*]*(\d{3,4})\b")
OTP_CONTEXT_RE = re.compile(
    r"\b(?:otp|one[\s\-]time[\s\-]password|verification code|security code|login code|passcode)\b",
    re.IGNORECASE,
)
OTP_DIGITS_RE = re.compile(r"\b(\d{4,8})\b")

# Strong scam phrases (high precision — almost never appear in legitimate SMS)
STRONG_SPAM_PATTERNS: list[tuple[str, str]] = [
    ("Prize/Lottery lure", r"\b(?:won|winner|lottery|jackpot|lucky draw|cash prize|free gift|gift voucher|bumper prize|reward points? expiring)\b"),
    ("UPI collect scam", r"(?:enter|share)\s+(?:your\s+)?upi\s+pin|approve\s+collect\s+request\s+to\s+receive|scan\s+qr\s+to\s+receive"),
    ("Fake job/Earn scam", r"work from home.{0,30}(?:earn|daily|rs|inr)|earn\s+(?:rs\.?|inr|₹)?\s*\d+.{0,15}(?:per day|daily)|join\s+telegram|part[\s\-]time\s+job.{0,25}earn"),
    ("Fake loan lure", r"(?:instant|pre[\s\-]?approved)\s+(?:personal\s+)?loan.{0,35}(?:click|apply|zero doc|0%|claim)"),
    ("Advance fee scam", r"processing fee.{0,30}(?:prize|loan|claim)|registration fee.{0,30}(?:job|prize|claim)|pay\s+(?:rs\.?|inr|₹)?\s*\d+.{0,25}to\s+(?:claim|release|unlock)"),
    ("Disconnection/Legal threat", r"(?:electricity|power|water).{0,25}disconnect(?:ed)?\s+tonight|parcel.{0,25}(?:held|seized|customs)|pending\s+(?:traffic\s+)?challan|install\s+this\s+apk|\.apk\b"),
    ("Investment scam", r"double your money|guaranteed\s+(?:\d+%\s+)?return|crypto\s+tip|stock\s+tip.{0,25}whatsapp"),
    ("Credential phishing", r"(?:verify|share|update)\s+(?:your\s+)?(?:otp|pin|cvv|password)\s+(?:at|via|here|link)"),
    ("Click/Claim bait", r"\bclaim\s+now\b|\bclick\s+here\b|\bcongratulations!\s+you\b"),
]

# Risk keywords (require 2+ or combination with suspicious URL to flag spam)
RISK_KEYWORDS: tuple[str, ...] = (
    "urgent",
    "kyc",
    "suspended",
    "blocked",
    "verify your account",
    "update pan",
    "account freeze",
    "avoid freeze",
    "loan approved",
    "immediately",
    "expire today",
    "disconnected",
    "customs duty",
    "deactivate",
)

URL_SCAM_KEYWORDS: tuple[str, ...] = (
    "kyc", "win", "click", "loan", "verify", "reward", "gift", "update",
    "claim", "blocked", "suspended", "fee", "challan", "apk", "pan", "prize",
    "freeze", "renew", "bonus", "cashback",
)

GENUINE_BANK_MARKERS: tuple[str, ...] = (
    "avl bal", "available balance", "upi ref", "utr", "imps", "neft", "rtgs",
    "if not you", "not done by you", "do not share", "never share",
    "debited from a/c", "debited from acct", "credited to a/c", "credited to your a/c",
    "debited from your a/c", "as requested", "completed successfully",
    "total due", "min due", "statement", "pnr", "order has been", "out for delivery",
)

STRONG_DEBIT_RE = re.compile(
    r"\b(?:debited|withdrawn|spent|deducted|charged|auto[\s\-]?debit(?:ed)?|sent\s+to|paid\s+to|payment\s+of\s+.{0,25}\s+to|purchase\s+of|bill\s+payment)\b",
    re.IGNORECASE,
)
REMINDER_RE = re.compile(
    r"\b(?:is\s+due|due\s+on|due\s+tomorrow|due\s+date|don'?t\s+miss|pay\s+on\s+time|will\s+be\s+debited|upcoming\s+emi|bill\s+generated|min(?:imum)?\s+due|total\s+due|reminder)\b",
    re.IGNORECASE,
)
COMPLETED_TX_RE = re.compile(
    r"\b(?:debited|withdrawn|spent|deducted|charged|credited|deposited|refunded|reversed|paid\s+to|received\s+(?:rs|inr|₹)|received\s+in)\b",
    re.IGNORECASE,
)
STRONG_CREDIT_RE = re.compile(
    r"\b(?:credited|deposited|refund(?:ed)?|cashback|reversed|reversal|salary\s+credited|received\s+(?:rs|inr|₹)|received\s+in\s+your|received\s+from)\b",
    re.IGNORECASE,
)
GENERIC_RECEIVED_RE = re.compile(r"\breceived\b", re.IGNORECASE)
GENERIC_PAID_RE = re.compile(r"\bpaid\b", re.IGNORECASE)
PAYMENT_CHANNEL_RE = re.compile(
    r"\b(upi|gpay|google\s?pay|phonepe|paytm|bhim|atm|pos|imps|neft|rtgs|card|emi|auto[\s\-]?debit|netbanking|refund|cashback|salary)\b",
    re.IGNORECASE,
)


def extract_amount(text: str) -> float:
    match = AMOUNT_RE.search(text or "")
    if not match:
        return 0.0
    raw = (match.group(1) or match.group(2) or "").replace(",", "").strip()
    try:
        value = float(raw)
        return round(value, 2) if value > 0 else 0.0
    except ValueError:
        return 0.0


def extract_tx_type(text: str) -> str:
    """Distinguish 'debit' vs 'credit' accurately, ignoring upcoming EMI/bill reminders."""
    t = text or ""
    if REMINDER_RE.search(t) and not COMPLETED_TX_RE.search(t):
        return "none"
    debit_m = STRONG_DEBIT_RE.search(t)
    credit_m = STRONG_CREDIT_RE.search(t)

    if debit_m and credit_m:
        # Prefer whichever strong action appears first in the sentence.
        # Example: "Rs 500 debited for credit card..." -> debit first.
        # Example: "Refund of Rs 200 credited..." -> credit first.
        return "debit" if debit_m.start() <= credit_m.start() else "credit"
    if debit_m:
        return "debit"
    if credit_m:
        return "credit"

    # Fallbacks only when no strong verb is present
    if GENERIC_PAID_RE.search(t) and not re.search(r"\b(?:refund|cashback)\b", t, re.IGNORECASE):
        return "debit"
    if GENERIC_RECEIVED_RE.search(t) and not re.search(r"\breceived\s+by\b", t, re.IGNORECASE):
        return "credit"
    return "none"


def extract_channel(text: str) -> str:
    m = PAYMENT_CHANNEL_RE.search(text or "")
    if not m:
        return ""
    val = m.group(1).upper()
    if val in ("GPAY", "GOOGLE PAY", "GOOGLEPAY"):
        return "GPay"
    if val == "PHONEPE":
        return "PhonePe"
    if val == "PAYTM":
        return "Paytm"
    if val in ("REFUND", "CASHBACK", "SALARY"):
        return val.title()
    if val == "CARD":
        return "Card"
    if "AUTO" in val:
        return "Auto-Debit"
    return val


AMOUNT_PREFIX_RE = re.compile(r"(?:rs\.?|inr|₹|rupees?)\s*$", re.IGNORECASE)
AMOUNT_SUFFIX_RE = re.compile(r"^(?:\.\d{1,2}\b|,\d{3}|/-)")


def mask_sensitive(text: str) -> str:
    raw = text or ""
    masked = ACCT_RE.sub(lambda m: f"{m.group(1)} [ACCT]", raw)
    if OTP_CONTEXT_RE.search(masked):
        def _replace_otp(m: re.Match[str]) -> str:
            prefix = masked[max(0, m.start() - 10):m.start()]
            suffix = masked[m.end():m.end() + 6]
            if AMOUNT_PREFIX_RE.search(prefix) or AMOUNT_SUFFIX_RE.search(suffix) or prefix.endswith(","):
                return m.group(0)
            return "[OTP]"

        masked = OTP_DIGITS_RE.sub(_replace_otp, masked)
    return masked


def detect_spam_signals(text: str) -> list[str]:
    t = text or ""
    lower = t.lower()
    reasons: list[str] = []

    for label, pattern in STRONG_SPAM_PATTERNS:
        if re.search(pattern, lower):
            reasons.append(label)

    has_url = bool(URL_RE.search(t))
    has_short_url = bool(SHORT_URL_RE.search(t))
    if has_short_url and any(k in lower for k in URL_SCAM_KEYWORDS):
        reasons.append("Suspicious short link")
    elif has_url and any(k in lower for k in ("kyc", "verify", "claim", "apk", "lottery", "jackpot", "prize", "disconnect", "challan", "freeze")):
        reasons.append("Phishing link")

    risk_hits = sum(1 for k in RISK_KEYWORDS if k in lower)
    if risk_hits >= 2 and not is_genuine_bank_context(t):
        reasons.append("Multiple urgency/risk signals")

    # Deduplicate while preserving order
    return list(dict.fromkeys(reasons))


def is_genuine_bank_context(text: str) -> bool:
    lower = (text or "").lower()
    if SHORT_URL_RE.search(text or ""):
        return False
    return any(m in lower for m in GENUINE_BANK_MARKERS)


def classify_sms_hybrid(
    text: str,
    ml_probs: dict[str, float],
) -> dict[str, object]:
    """Combine ML model probabilities with deterministic payment/scam rules.

    Always returns backwards-compatible `label` ('spam' | 'safe') and `spam_probability`,
    plus richer fields: `category` ('spam' | 'transaction' | 'general'), `tx_type`,
    `amount`, `reason`, `confidence`, `probabilities`.
    """
    spam_prob = float(ml_probs.get("spam", 0.0))
    tx_prob = float(ml_probs.get("transaction", 0.0))
    safe_prob = float(ml_probs.get("general", ml_probs.get("safe", 1.0 - spam_prob)))

    amount = extract_amount(text)
    tx_type = extract_tx_type(text)
    channel = extract_channel(text)
    spam_reasons = detect_spam_signals(text)
    genuine_bank = is_genuine_bank_context(text)

    # Strong deterministic overrides prevent costly payment/spam mix-ups:
    if spam_reasons:
        # Even if a phishing SMS says "Rs 5000 credited", scam signals win.
        label = "spam"
        category = "spam"
        reason = spam_reasons[0]
        # Floor spam_prob so downstream UI clearly reflects strong scam rule match
        effective_spam_prob = max(spam_prob, 0.85)
        confidence = round(effective_spam_prob, 4)
        return {
            "label": label,
            "category": category,
            "spam_probability": round(effective_spam_prob, 4),
            "confidence": confidence,
            "tx_type": "none",
            "amount": 0.0,
            "reason": reason,
            "probabilities": {k: round(float(v), 4) for k, v in ml_probs.items()},
        }

    # Genuine bank/UPI transaction with NO spam signals: protect from false positives
    if amount > 0.0 and tx_type in ("credit", "debit") and (genuine_bank or spam_prob < 0.72):
        reason = f"{tx_type.title()} • {channel}" if channel else tx_type.title()
        effective_spam_prob = min(spam_prob, 0.25) if genuine_bank else spam_prob
        confidence = round(max(tx_prob, 1.0 - effective_spam_prob, 0.80 if genuine_bank else 0.60), 4)
        return {
            "label": "safe",
            "category": "transaction",
            "spam_probability": round(effective_spam_prob, 4),
            "confidence": confidence,
            "tx_type": tx_type,
            "amount": amount,
            "reason": reason,
            "probabilities": {k: round(float(v), 4) for k, v in ml_probs.items()},
        }

    # Otherwise trust ML decision
    if spam_prob >= 0.55 and not genuine_bank:
        return {
            "label": "spam",
            "category": "spam",
            "spam_probability": round(spam_prob, 4),
            "confidence": round(spam_prob, 4),
            "tx_type": "none",
            "amount": 0.0,
            "reason": "ML spam model",
            "probabilities": {k: round(float(v), 4) for k, v in ml_probs.items()},
        }

    if tx_prob >= max(safe_prob, spam_prob) and amount > 0.0 and tx_type in ("credit", "debit"):
        reason = f"{tx_type.title()} • {channel}" if channel else tx_type.title()
        return {
            "label": "safe",
            "category": "transaction",
            "spam_probability": round(spam_prob, 4),
            "confidence": round(tx_prob, 4),
            "tx_type": tx_type,
            "amount": amount,
            "reason": reason,
            "probabilities": {k: round(float(v), 4) for k, v in ml_probs.items()},
        }

    return {
        "label": "safe",
        "category": "general",
        "spam_probability": round(spam_prob, 4),
        "confidence": round(max(safe_prob, 1.0 - spam_prob), 4),
        "tx_type": "none",
        "amount": 0.0,
        "reason": "Safe message" if not genuine_bank else "Bank / Info alert",
        "probabilities": {k: round(float(v), 4) for k, v in ml_probs.items()},
    }
