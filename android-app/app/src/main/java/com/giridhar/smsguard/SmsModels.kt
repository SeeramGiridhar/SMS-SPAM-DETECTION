package com.giridhar.smsguard

enum class SmsCategory {
    TRANSACTION,
    SPAM,
    GENERAL
}

enum class TxType {
    CREDIT,
    DEBIT,
    NONE
}

data class SmsRecord(
    val sender: String,
    val body: String,
    val maskedBody: String,
    val timestamp: Long,
    val category: SmsCategory,
    val txType: TxType = TxType.NONE,
    val amount: Double = 0.0,
    val reason: String = "",
    val channel: String = ""
)
