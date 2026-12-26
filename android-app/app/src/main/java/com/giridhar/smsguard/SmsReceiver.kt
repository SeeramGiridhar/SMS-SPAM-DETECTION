package com.giridhar.smsguard

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.provider.Telephony
import android.widget.Toast
import org.json.JSONObject
import kotlin.concurrent.thread

class SmsReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return

        val messages = Telephony.Sms.Intents.getMessagesFromIntent(intent)
        if (messages.isEmpty()) return

        val sender = messages[0].originatingAddress ?: "Unknown"
        val body = messages.joinToString(separator = "") { it.messageBody ?: "" }
        val record = SmsClassifier.classify(sender, body, System.currentTimeMillis())

        if (record.category == SmsCategory.SPAM) {
            Toast.makeText(context, "SMS Guard: Spam blocked (${record.reason}) from $sender", Toast.LENGTH_LONG).show()
        }

        val prefs = context.getSharedPreferences("sms_guard_prefs", Context.MODE_PRIVATE)
        val apiUrl = prefs.getString("ml_api_url", "")?.trim().orEmpty()
        val maskSensitive = prefs.getBoolean("mask_sensitive", true)

        if (apiUrl.isNotEmpty()) {
            val payloadText = if (maskSensitive) record.maskedBody else record.body
            val deviceId = Settings.Secure.getString(context.contentResolver, Settings.Secure.ANDROID_ID) ?: "unknown"
            val payload = JSONObject()
                .put("device_id", deviceId)
                .put("sender", sender)
                .put("text", payloadText)
            val appContext = context.applicationContext
            val pendingResult = goAsync()
            thread {
                try {
                    val response = SmsSyncQueue.sendOneWithResponse(apiUrl, payload)
                    if (response == null) {
                        SmsSyncQueue.enqueue(appContext, deviceId, sender, payloadText)
                    } else {
                        // Alert if cloud ML model flags spam that offline rules missed
                        val mlLabel = response.optString("label", "safe")
                        val mlReason = response.optString("reason", "ML spam alert")
                        if (mlLabel == "spam" && record.category != SmsCategory.SPAM) {
                            Handler(Looper.getMainLooper()).post {
                                Toast.makeText(
                                    appContext,
                                    "SMS Guard ML Alert: Potential spam ($mlReason) from $sender",
                                    Toast.LENGTH_LONG
                                ).show()
                            }
                        }
                        SmsSyncQueue.flushAsync(appContext)
                    }
                } finally {
                    pendingResult.finish()
                }
            }
        }
    }
}
