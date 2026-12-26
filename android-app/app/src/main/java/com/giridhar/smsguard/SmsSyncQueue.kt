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
    fun pendingCount(context: Context): Int {
        val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        return try {
            JSONArray(prefs.getString(KEY_ITEMS, "[]")).length()
        } catch (_: Exception) {
            0
        }
    }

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

    /** Sends one SMS to POST /predict and returns the parsed JSON response on HTTP 2xx, or null on failure. */
    fun sendOneWithResponse(apiUrl: String, payload: JSONObject): JSONObject? {
        return try {
            val endpoint = apiUrl.trimEnd('/') + "/predict"
            val conn = (URL(endpoint).openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                setRequestProperty("Content-Type", "application/json")
                connectTimeout = 5000
                readTimeout = 8000
                doOutput = true
            }
            conn.outputStream.use { it.write(payload.toString().toByteArray()) }
            val code = conn.responseCode
            val result = if (code in 200..299) {
                val body = conn.inputStream.bufferedReader().readText()
                JSONObject(body)
            } else {
                null
            }
            conn.disconnect()
            result
        } catch (_: Exception) {
            null
        }
    }

    fun sendOne(apiUrl: String, payload: JSONObject): Boolean = sendOneWithResponse(apiUrl, payload) != null

    /** Calls GET /health and returns (ok, human-readable status message). */
    fun checkHealth(apiUrl: String): Pair<Boolean, String> {
        val startMs = System.currentTimeMillis()
        return try {
            val endpoint = apiUrl.trimEnd('/') + "/health"
            val conn = (URL(endpoint).openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 6000
                readTimeout = 6000
            }
            val code = conn.responseCode
            if (code in 200..299) {
                val body = conn.inputStream.bufferedReader().readText()
                val json = JSONObject(body)
                val latency = System.currentTimeMillis() - startMs
                val model = json.optString("selected_model", "ML")
                conn.disconnect()
                true to "Connected ($model • ${latency}ms)"
            } else {
                conn.disconnect()
                false to "HTTP $code"
            }
        } catch (e: Exception) {
            false to "Offline / unreachable"
        }
    }

    /** Sends a user-verified label correction to POST /feedback so all devices improve the model. */
    fun sendFeedbackAsync(
        context: Context,
        sender: String,
        maskedText: String,
        correctCategory: String,
        onDone: (ok: Boolean) -> Unit
    ) {
        val appContext = context.applicationContext
        val apiUrl = appContext.getSharedPreferences("sms_guard_prefs", Context.MODE_PRIVATE)
            .getString("ml_api_url", "")?.trim().orEmpty()
        if (apiUrl.isEmpty()) {
            onDone(false)
            return
        }
        val deviceId = android.provider.Settings.Secure.getString(
            appContext.contentResolver,
            android.provider.Settings.Secure.ANDROID_ID
        ) ?: "unknown"

        thread {
            val ok = try {
                val endpoint = apiUrl.trimEnd('/') + "/feedback"
                val conn = (URL(endpoint).openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    setRequestProperty("Content-Type", "application/json")
                    connectTimeout = 5000
                    readTimeout = 8000
                    doOutput = true
                }
                val payload = JSONObject()
                    .put("device_id", deviceId)
                    .put("sender", sender)
                    .put("text", maskedText)
                    .put("correct_category", correctCategory)
                conn.outputStream.use { it.write(payload.toString().toByteArray()) }
                val code = conn.responseCode
                conn.disconnect()
                code in 200..299
            } catch (_: Exception) {
                false
            }
            onDone(ok)
        }
    }

    fun flushAsync(context: Context, onComplete: ((remaining: Int) -> Unit)? = null) {
        val appContext = context.applicationContext
        val apiUrl = appContext.getSharedPreferences("sms_guard_prefs", Context.MODE_PRIVATE)
            .getString("ml_api_url", "")?.trim().orEmpty()
        if (apiUrl.isEmpty()) {
            onComplete?.invoke(pendingCount(appContext))
            return
        }

        thread {
            val prefs = appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            val snapshot = synchronized(this) {
                try {
                    JSONArray(prefs.getString(KEY_ITEMS, "[]"))
                } catch (_: Exception) {
                    JSONArray()
                }
            }
            if (snapshot.length() == 0) {
                onComplete?.invoke(0)
                return@thread
            }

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
            onComplete?.invoke(remaining.length())
        }
    }
}
