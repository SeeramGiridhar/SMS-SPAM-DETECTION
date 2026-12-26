package com.giridhar.smsguard

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

object SmsSyncQueue {
    private const val PREFS_NAME = "sms_guard_queue"
    private const val KEY_ITEMS = "pending_sms"
    private const val MAX_ITEMS = 100

    @Synchronized
    fun enqueue(context: Context, deviceId: String, sender: String, text: String) {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        val arr = try {
            JSONArray(prefs.getString(KEY_ITEMS, "[]"))
        } catch (_: Exception) {
            JSONArray()
        }
        val item = JSONObject()
            .put("device_id", deviceId)
            .put("sender", sender)
            .put("text", text)
        arr.put(item)

        val trimmed = JSONArray()
        val start = maxOf(0, arr.length() - MAX_ITEMS)
        for (i in start until arr.length()) {
            trimmed.put(arr.getJSONObject(i))
        }
        prefs.edit().putString(KEY_ITEMS, trimmed.toString()).apply()
    }

    fun sendOne(apiUrl: String, payload: JSONObject): Boolean {
        return try {
            val endpoint = apiUrl.trimEnd('/') + "/predict"
            val conn = (URL(endpoint).openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                setRequestProperty("Content-Type", "application/json")
                connectTimeout = 5000
                readTimeout = 5000
                doOutput = true
            }
            conn.outputStream.use { it.write(payload.toString().toByteArray()) }
            val code = conn.responseCode
            conn.disconnect()
            code in 200..299
        } catch (_: Exception) {
            false
        }
    }

    fun flushAsync(context: Context) {
        val appContext = context.applicationContext
        val apiUrl = appContext.getSharedPreferences("sms_guard_prefs", Context.MODE_PRIVATE)
            .getString("ml_api_url", "")?.trim().orEmpty()
        if (apiUrl.isEmpty()) return

        thread {
            val prefs = appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            val snapshot = synchronized(this) {
                try {
                    JSONArray(prefs.getString(KEY_ITEMS, "[]"))
                } catch (_: Exception) {
                    JSONArray()
                }
            }
            if (snapshot.length() == 0) return@thread

            val remaining = JSONArray()
            for (i in 0 until snapshot.length()) {
                val item = snapshot.optJSONObject(i) ?: continue
                if (!sendOne(apiUrl, item)) {
                    remaining.put(item)
                }
            }
            synchronized(this) {
                prefs.edit().putString(KEY_ITEMS, remaining.toString()).apply()
            }
        }
    }
}
