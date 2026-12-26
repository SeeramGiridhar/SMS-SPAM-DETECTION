package com.giridhar.smsguard

object SmsClassifier {
    private val amountRegex = Regex(
        """(?:(?:rs\.?|inr|₹|rupees?)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?))|(?:\b([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*/-)""",
        RegexOption.IGNORE_CASE
    )
    private val urlRegex = Regex("""https?://\S+|www\.\S+|bit\.ly/\S+|tinyurl\.com/\S+""", RegexOption.IGNORE_CASE)
    private val shortUrlRegex = Regex(
        """(?:https?://)?(?:bit\.ly|tinyurl\.com|cutt\.ly|rb\.gy|is\.gd|shorturl\.at|t\.ly|goo\.gl|tiny\.cc)/\S+""",
        RegexOption.IGNORE_CASE
    )
    private val acctRegex = Regex(
        """(?i)(a/?c|acct|account|card)\s*(?:no\.?|ending|with)?\s*[:.\-]?\s*[xX*]*(\d{3,4})\b"""
    )
    private val otpContextRegex = Regex(
        """\b(?:otp|one[\s\-]time[\s\-]password|verification code|security code|login code|passcode)\b""",
        RegexOption.IGNORE_CASE
    )
    private val otpDigitsRegex = Regex("""\b(\d{4,8})\b""")
    private val amountPrefixRegex = Regex("""(?:rs\.?|inr|₹|rupees?)\s*$""", RegexOption.IGNORE_CASE)
    private val amountSuffixRegex = Regex("""^(?:\.\d{1,2}\b|,\d{3}|/-)""")

    private val strongSpamPatterns = listOf(
        "Prize/Lottery lure" to Regex("""\b(?:won|winner|lottery|jackpot|lucky draw|cash prize|free gift|gift voucher|bumper prize|reward points? expiring)\b""", RegexOption.IGNORE_CASE),
        "UPI collect scam" to Regex("""(?:enter|share)\s+(?:your\s+)?upi\s+pin|approve\s+collect\s+request\s+to\s+receive|scan\s+qr\s+to\s+receive""", RegexOption.IGNORE_CASE),
        "Fake job/Earn scam" to Regex("""work from home.{0,30}(?:earn|daily|rs|inr)|earn\s+(?:rs\.?|inr|₹)?\s*\d+.{0,15}(?:per day|daily)|join\s+telegram|part[\s\-]time\s+job.{0,25}earn""", RegexOption.IGNORE_CASE),
        "Fake loan lure" to Regex("""(?:instant|pre[\s\-]?approved)\s+(?:personal\s+)?loan.{0,35}(?:click|apply|zero doc|0%|claim)""", RegexOption.IGNORE_CASE),
        "Advance fee scam" to Regex("""processing fee.{0,30}(?:prize|loan|claim)|registration fee.{0,30}(?:job|prize|claim)|pay\s+(?:rs\.?|inr|₹)?\s*\d+.{0,25}to\s+(?:claim|release|unlock)""", RegexOption.IGNORE_CASE),
        "Disconnection/Legal threat" to Regex("""(?:electricity|power|water).{0,25}disconnect(?:ed)?\s+tonight|parcel.{0,25}(?:held|seized|customs)|pending\s+(?:traffic\s+)?challan|install\s+this\s+apk|\.apk\b""", RegexOption.IGNORE_CASE),
        "Investment scam" to Regex("""double your money|guaranteed\s+(?:\d+%\s+)?return|crypto\s+tip|stock\s+tip.{0,25}whatsapp""", RegexOption.IGNORE_CASE),
        "Credential phishing" to Regex("""(?:verify|share|update)\s+(?:your\s+)?(?:otp|pin|cvv|password)\s+(?:at|via|here|link)""", RegexOption.IGNORE_CASE),
        "Click/Claim bait" to Regex("""\bclaim\s+now\b|\bclick\s+here\b|\bcongratulations!\s+you\b""", RegexOption.IGNORE_CASE)
    )

    private val riskKeywords = listOf(
        "urgent", "kyc", "suspended", "blocked", "verify your account",
        "update pan", "account freeze", "avoid freeze", "loan approved",
        "immediately", "expire today", "disconnected", "customs duty", "deactivate"
    )

    private val urlScamKeywords = listOf(
        "kyc", "win", "click", "loan", "verify", "reward", "gift", "update",
        "claim", "blocked", "suspended", "fee", "challan", "apk", "pan", "prize",
        "freeze", "renew", "bonus", "cashback"
    )

    private val genuineBankMarkers = listOf(
        "avl bal", "available balance", "upi ref", "utr", "imps", "neft", "rtgs",
        "if not you", "not done by you", "do not share", "never share",
        "debited from a/c", "debited from acct", "credited to a/c", "credited to your a/c",
        "debited from your a/c", "as requested", "completed successfully",
        "total due", "min due", "statement", "pnr", "order has been", "out for delivery"
    )

    private val strongDebitRegex = Regex(
        """\b(?:debited|withdrawn|spent|deducted|charged|auto[\s\-]?debit(?:ed)?|sent\s+to|paid\s+to|payment\s+of\s+.{0,25}\s+to|purchase\s+of|bill\s+payment)\b""",
        RegexOption.IGNORE_CASE
    )
    private val reminderRegex = Regex(
        """\b(?:is\s+due|due\s+on|due\s+tomorrow|due\s+date|don'?t\s+miss|pay\s+on\s+time|will\s+be\s+debited|upcoming\s+emi|bill\s+generated|min(?:imum)?\s+due|total\s+due|reminder)\b""",
        RegexOption.IGNORE_CASE
    )
    private val completedTxRegex = Regex(
        """\b(?:debited|withdrawn|spent|deducted|charged|credited|deposited|refunded|reversed|paid\s+to|received\s+(?:rs|inr|₹)|received\s+in)\b""",
        RegexOption.IGNORE_CASE
    )
    private val strongCreditRegex = Regex(
        """\b(?:credited|deposited|refund(?:ed)?|cashback|reversed|reversal|salary\s+credited|received\s+(?:rs|inr|₹)|received\s+in\s+your|received\s+from)\b""",
        RegexOption.IGNORE_CASE
    )
    private val genericReceivedRegex = Regex("""\breceived\b""", RegexOption.IGNORE_CASE)
    private val receivedByRegex = Regex("""\breceived\s+by\b""", RegexOption.IGNORE_CASE)
    private val genericPaidRegex = Regex("""\bpaid\b""", RegexOption.IGNORE_CASE)
    private val refundWordRegex = Regex("""\b(?:refund|cashback)\b""", RegexOption.IGNORE_CASE)
    private val channelRegex = Regex(
        """\b(upi|gpay|google\s?pay|phonepe|paytm|bhim|atm|pos|imps|neft|rtgs|card|emi|auto[\s\-]?debit|netbanking|refund|cashback|salary)\b""",
        RegexOption.IGNORE_CASE
    )

    fun maskSensitive(text: String): String {
        var masked = acctRegex.replace(text) { "${it.groupValues[1]} [ACCT]" }
        if (otpContextRegex.containsMatchIn(masked)) {
            masked = otpDigitsRegex.replace(masked) { match ->
                val start = match.range.first
                val end = match.range.last + 1
                val prefix = masked.substring(maxOf(0, start - 10), start)
                val suffix = masked.substring(end, minOf(masked.length, end + 6))
                if (amountPrefixRegex.containsMatchIn(prefix) ||
                    amountSuffixRegex.containsMatchIn(suffix) ||
                    prefix.endsWith(",")
                ) {
                    match.value
                } else {
                    "[OTP]"
                }
            }
        }
        return masked
    }

    private fun extractAmount(text: String): Double {
        val m = amountRegex.find(text) ?: return 0.0
        val raw = m.groupValues[1].ifEmpty { m.groupValues[2] }.replace(",", "")
        val value = raw.toDoubleOrNull() ?: return 0.0
        return if (value > 0.0) value else 0.0
    }

    private fun extractTxType(text: String): TxType {
        // Upcoming EMI/bill reminders ("don't miss your EMI of Rs 883 due tomorrow") are NOT completed payments.
        val isReminderOnly = reminderRegex.containsMatchIn(text) && !completedTxRegex.containsMatchIn(text)
        if (isReminderOnly) return TxType.NONE

        val debitMatch = strongDebitRegex.find(text)
        val creditMatch = strongCreditRegex.find(text)

        if (debitMatch != null && creditMatch != null) {
            return if (debitMatch.range.first <= creditMatch.range.first) TxType.DEBIT else TxType.CREDIT
        }
        if (debitMatch != null) return TxType.DEBIT
        if (creditMatch != null) return TxType.CREDIT

        if (genericPaidRegex.containsMatchIn(text) && !refundWordRegex.containsMatchIn(text)) {
            return TxType.DEBIT
        }
        if (genericReceivedRegex.containsMatchIn(text) && !receivedByRegex.containsMatchIn(text)) {
            return TxType.CREDIT
        }
        return TxType.NONE
    }

    private fun extractChannel(text: String): String {
        val raw = channelRegex.find(text)?.groupValues?.get(1)?.uppercase() ?: return ""
        return when {
            raw in listOf("GPAY", "GOOGLE PAY", "GOOGLEPAY") -> "GPay"
            raw == "PHONEPE" -> "PhonePe"
            raw == "PAYTM" -> "Paytm"
            raw in listOf("REFUND", "CASHBACK", "SALARY") -> raw.lowercase().replaceFirstChar { it.uppercase() }
            raw == "CARD" -> "Card"
            raw.contains("AUTO") -> "Auto-Debit"
            else -> raw
        }
    }

    private fun isGenuineBankContext(text: String, lower: String): Boolean {
        if (shortUrlRegex.containsMatchIn(text)) return false
        return genuineBankMarkers.any { lower.contains(it) }
    }

    fun classify(sender: String, body: String, timestamp: Long): SmsRecord {
        val lower = body.lowercase()
        val masked = maskSensitive(body)
        val genuineBank = isGenuineBankContext(body, lower)

        // 1. High-precision spam/phishing rules always win (even if SMS mentions ₹ / UPI / credited)
        for ((reason, regex) in strongSpamPatterns) {
            if (regex.containsMatchIn(body)) {
                return SmsRecord(
                    sender = sender,
                    body = body,
                    maskedBody = masked,
                    timestamp = timestamp,
                    category = SmsCategory.SPAM,
                    reason = reason
                )
            }
        }

        val hasShortUrl = shortUrlRegex.containsMatchIn(body)
        val hasUrl = urlRegex.containsMatchIn(body)
        if (hasShortUrl && urlScamKeywords.any { lower.contains(it) }) {
            return SmsRecord(sender, body, masked, timestamp, SmsCategory.SPAM, reason = "Suspicious short link")
        }
        if (hasUrl && listOf("kyc", "verify", "claim", "apk", "lottery", "jackpot", "prize", "disconnect", "challan", "freeze").any { lower.contains(it) }) {
            return SmsRecord(sender, body, masked, timestamp, SmsCategory.SPAM, reason = "Phishing link")
        }

        val riskHits = riskKeywords.count { lower.contains(it) }
        if (riskHits >= 2 && !genuineBank) {
            return SmsRecord(sender, body, masked, timestamp, SmsCategory.SPAM, reason = "Urgency/risk keywords")
        }

        // 2. Payment / Transaction detection
        val amount = extractAmount(body)
        val txType = extractTxType(body)
        if (amount > 0.0 && txType != TxType.NONE) {
            val channel = extractChannel(body)
            val baseLabel = if (txType == TxType.CREDIT) "Credit" else "Debit"
            val reason = if (channel.isNotEmpty()) "$baseLabel • $channel" else baseLabel
            return SmsRecord(
                sender = sender,
                body = body,
                maskedBody = masked,
                timestamp = timestamp,
                category = SmsCategory.TRANSACTION,
                txType = txType,
                amount = amount,
                reason = reason,
                channel = channel
            )
        }

        // 3. Safe / General (including OTPs & non-txn bank notices)
        val safeReason = when {
            otpContextRegex.containsMatchIn(body) -> "OTP / Security code"
            genuineBank -> "Bank / Info alert"
            else -> "General message"
        }
        return SmsRecord(
            sender = sender,
            body = body,
            maskedBody = masked,
            timestamp = timestamp,
            category = SmsCategory.GENERAL,
            reason = safeReason
        )
    }
}
