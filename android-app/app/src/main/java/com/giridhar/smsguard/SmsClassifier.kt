package com.giridhar.smsguard

object SmsClassifier {
    private val amountRegex = Regex("""(?:rs\.?|inr|₹)\s*([0-9,]+(?:\.[0-9]{1,2})?)""", RegexOption.IGNORE_CASE)
    private val otpRegex = Regex("""\b(\d{4,8})\b""")
    private val acctRegex = Regex("""(?i)(a/c|acct|account|xx+)\s*[:.\-]?\s*[xX*]*(\d{3,4})""")
    private val urlRegex = Regex("""https?://\S+|bit\.ly/\S+|tinyurl\.com/\S+""", RegexOption.IGNORE_CASE)

    private val strongSpamKeywords = listOf(
        "congratulations", "won ", "winner", "lottery", "claim now",
        "click here", "free gift", "jackpot", "cash prize", "earn rs"
    )
    private val riskKeywords = listOf(
        "urgent", "kyc", "suspended", "blocked", "loan approved",
        "instant loan", "verify your account"
    )

    private val debitKeywords = listOf("debited", "spent", "paid", "withdrawn", "sent", "purchase", "payment of")
    private val creditKeywords = listOf("credited", "received", "deposited", "refund")
    private val bankSignals = listOf("a/c", "acct", "upi", "avl bal", "ref no", "upi ref", "bank", "card ending")

    fun maskSensitive(text: String): String {
        var masked = acctRegex.replace(text) { "${it.groupValues[1]} [ACCT]" }
        if (text.contains("otp", ignoreCase = true) || text.contains("verification code", ignoreCase = true)) {
            masked = otpRegex.replace(masked, "[OTP]")
        }
        return masked
    }

    fun classify(sender: String, body: String, timestamp: Long): SmsRecord {
        val lower = body.lowercase()
        val masked = maskSensitive(body)

        val hasStrongSpam = strongSpamKeywords.any { lower.contains(it) }
        val riskHits = riskKeywords.count { lower.contains(it) }
        val hasShortUrl = urlRegex.containsMatchIn(body) && (lower.contains("kyc") || lower.contains("win") || lower.contains("click") || lower.contains("loan") || lower.contains("verify") || lower.contains("redeem"))

        val amountMatch = amountRegex.find(body)
        val amount = amountMatch?.groupValues?.get(1)?.replace(",", "")?.toDoubleOrNull() ?: 0.0
        val isDebit = debitKeywords.any { lower.contains(it) }
        val isCredit = creditKeywords.any { lower.contains(it) }
        val hasBankSignal = bankSignals.any { lower.contains(it) }

        // Prioritize real bank/UPI payment alerts when there is no strong phishing link/scam lure.
        if (amount > 0.0 && (isDebit || isCredit) && hasBankSignal && !hasStrongSpam && !hasShortUrl) {
            return SmsRecord(
                sender = sender,
                body = body,
                maskedBody = masked,
                timestamp = timestamp,
                category = SmsCategory.TRANSACTION,
                txType = if (isCredit) TxType.CREDIT else TxType.DEBIT,
                amount = amount,
                reason = if (isCredit) "Credit" else "Debit"
            )
        }

        if (hasStrongSpam || riskHits >= 2 || hasShortUrl) {
            return SmsRecord(
                sender = sender,
                body = body,
                maskedBody = masked,
                timestamp = timestamp,
                category = SmsCategory.SPAM,
                reason = if (hasShortUrl) "Suspicious link" else "Spam keywords"
            )
        }

        if (amount > 0.0 && (isDebit || isCredit)) {
            return SmsRecord(
                sender = sender,
                body = body,
                maskedBody = masked,
                timestamp = timestamp,
                category = SmsCategory.TRANSACTION,
                txType = if (isCredit) TxType.CREDIT else TxType.DEBIT,
                amount = amount,
                reason = if (isCredit) "Credit" else "Debit"
            )
        }

        return SmsRecord(
            sender = sender,
            body = body,
            maskedBody = masked,
            timestamp = timestamp,
            category = SmsCategory.GENERAL
        )
    }
}
