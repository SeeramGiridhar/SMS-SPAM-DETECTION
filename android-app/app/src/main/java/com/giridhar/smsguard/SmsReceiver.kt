package com.giridhar.smsguard

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.provider.Settings
import android.provider.Telephony
import android.widget.Toast
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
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
            Toast.makeText(context, "SMS Guard: Spam detected from $sender", Toast.LENGTH_LONG).show()
        }

        val prefs = context.getSharedPreferences("sms_guard_prefs", Context.MODE_PRIVATE)
        val apiUrl = prefs.getString("ml_api_url", "")?.trim().orEmpty()
        val maskSensitive = prefs.getBoolean("mask_sensitive", true)

        if (apiUrl.isNotEmpty()) {
            val payloadText = if (maskSensitive) record.maskedBody else record.body
            val deviceId = Settings.Secure.getString(context.contentResolver, Settings.Secure.ANDROID_ID) ?: "unknown"
            val pendingResult = goAsync()
            thread {
                try {
                    val endpoint = apiUrl.trimEnd('/') + "/predict"
                    val conn = (URL(endpoint).openConnection() as HttpURLConnection).apply {
                        requestMethod = "POST"
                        setRequestProperty("Content-Type", "application/json")
                        connectTimeout = 5000
                        readTimeout = 5000
                        doOutput = true
                    }
                    val json = JSONObject()
                        .put("device_id", deviceId)
                        .put("sender", sender)
                        .put("text", payloadText)
                        .toString()
                    conn.outputStream.use { it.write(json.toByteArray()) }
                    conn.responseCode
                    conn.disconnect()
                } catch (_: Exception) {
                } finally {
                    pendingResult.finish()
                }
            }
        }
    }
}
