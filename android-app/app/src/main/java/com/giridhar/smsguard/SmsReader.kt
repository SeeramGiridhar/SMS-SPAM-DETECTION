package com.giridhar.smsguard

import android.content.Context
import android.provider.Telephony
import java.io.File

object SmsReader {
    fun loadInbox(context: Context, limit: Int = 300): List<SmsRecord> {
        val list = mutableListOf<SmsRecord>()
        val projection = arrayOf(
            Telephony.Sms.ADDRESS,
            Telephony.Sms.BODY,
            Telephony.Sms.DATE
        )
        context.contentResolver.query(
            Telephony.Sms.Inbox.CONTENT_URI,
            projection,
            null,
            null,
            "${Telephony.Sms.DATE} DESC"
        )?.use { cursor ->
            val addrIdx = cursor.getColumnIndexOrThrow(Telephony.Sms.ADDRESS)
            val bodyIdx = cursor.getColumnIndexOrThrow(Telephony.Sms.BODY)
            val dateIdx = cursor.getColumnIndexOrThrow(Telephony.Sms.DATE)
            while (cursor.moveToNext() && list.size < limit) {
                val sender = cursor.getString(addrIdx) ?: "Unknown"
                val body = cursor.getString(bodyIdx) ?: ""
                val date = cursor.getLong(dateIdx)
                list.add(SmsClassifier.classify(sender, body, date))
            }
        }
        return list
    }

    fun exportCsv(context: Context, records: List<SmsRecord>, maskSensitive: Boolean): File {
        val file = File(context.cacheDir, "sms_guard_dataset.csv")
        file.bufferedWriter().use { out ->
            out.write("sender,timestamp,category,tx_type,amount,reason,text\n")
            for (r in records) {
                val text = (if (maskSensitive) r.maskedBody else r.body)
                    .replace("\"", "\"\"")
                    .replace("\n", " ")
                    .replace("\r", " ")
                val senderSafe = r.sender.replace("\"", "\"\"")
                out.write("\"$senderSafe\",${r.timestamp},${r.category},${r.txType},${r.amount},\"${r.reason}\",\"$text\"\n")
            }
        }
        return file
    }
}
