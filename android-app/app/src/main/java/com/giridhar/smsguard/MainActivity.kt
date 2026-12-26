package com.giridhar.smsguard

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.ColorStateList
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.Editable
import android.text.TextWatcher
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TableLayout
import android.widget.TableRow
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import com.google.android.material.switchmaterial.SwitchMaterial
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.text.NumberFormat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.concurrent.thread

class MainActivity : AppCompatActivity() {

    private val currentVersion: String by lazy {
        packageManager.getPackageInfo(packageName, 0).versionName ?: "1.0.0"
    }
    private val githubRepo = "SeeramGiridhar/SMS-SPAM-DETECTION"
    private val defaultApiUrl = "https://sms-spam-detection-h4ho.onrender.com"
    private val inrFmt = NumberFormat.getNumberInstance(Locale("en", "IN")).apply {
        maximumFractionDigits = 0
    }
    private val detailDateFmt = SimpleDateFormat("dd MMM yyyy, hh:mm a", Locale.getDefault())
    private val debounceHandler = Handler(Looper.getMainLooper())
    private var searchRunnable: Runnable? = null

    private lateinit var tvSubtitle: TextView
    private lateinit var tvCredit: TextView
    private lateinit var tvDebit: TextView
    private lateinit var tvSpam: TextView
    private lateinit var tvApiStatus: TextView
    private lateinit var tvQueueBanner: TextView
    private lateinit var cardSettings: MaterialCardView
    private lateinit var switchMask: SwitchMaterial
    private lateinit var etApiUrl: EditText
    private lateinit var etSearch: EditText
    private lateinit var btnClearSearch: TextView
    private lateinit var btnAll: MaterialButton
    private lateinit var btnTx: MaterialButton
    private lateinit var btnSpam: MaterialButton
    private lateinit var btnGeneral: MaterialButton
    private lateinit var rvSms: RecyclerView
    private lateinit var layoutLoading: LinearLayout
    private lateinit var layoutEmpty: LinearLayout
    private lateinit var tvEmptyTitle: TextView
    private lateinit var tvEmptySub: TextView
    private lateinit var btnGrantPerm: MaterialButton
    private lateinit var adapter: SmsAdapter

    private var allRecords: List<SmsRecord> = emptyList()
    private var currentFilter: SmsCategory? = null
    private var currentTxSubFilter: TxType? = null
    private var currentQuery: String = ""
    private var isLoading: Boolean = false
    private var hasPermission: Boolean = false

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { grants ->
        hasPermission = grants[Manifest.permission.READ_SMS] == true
        if (hasPermission) {
            loadMessagesAsync()
        } else {
            showPermissionEmptyState()
            Toast.makeText(this, "SMS permission needed to detect payments & spam", Toast.LENGTH_LONG).show()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        tvSubtitle = findViewById(R.id.tvSubtitle)
        tvCredit = findViewById(R.id.tvCredit)
        tvDebit = findViewById(R.id.tvDebit)
        tvSpam = findViewById(R.id.tvSpam)
        tvApiStatus = findViewById(R.id.tvApiStatus)
        tvQueueBanner = findViewById(R.id.tvQueueBanner)
        cardSettings = findViewById(R.id.cardSettings)
        switchMask = findViewById(R.id.switchMask)
        etApiUrl = findViewById(R.id.etApiUrl)
        etSearch = findViewById(R.id.etSearch)
        btnClearSearch = findViewById(R.id.btnClearSearch)
        btnAll = findViewById(R.id.btnAll)
        btnTx = findViewById(R.id.btnTx)
        btnSpam = findViewById(R.id.btnSpam)
        btnGeneral = findViewById(R.id.btnGeneral)
        rvSms = findViewById(R.id.rvSms)
        layoutLoading = findViewById(R.id.layoutLoading)
        layoutEmpty = findViewById(R.id.layoutEmpty)
        tvEmptyTitle = findViewById(R.id.tvEmptyTitle)
        tvEmptySub = findViewById(R.id.tvEmptySub)
        btnGrantPerm = findViewById(R.id.btnGrantPerm)

        val prefs = getSharedPreferences("sms_guard_prefs", MODE_PRIVATE)
        switchMask.isChecked = prefs.getBoolean("mask_sensitive", true)
        val savedUrl = if (prefs.contains("ml_api_url")) {
            prefs.getString("ml_api_url", "").orEmpty()
        } else {
            prefs.edit().putString("ml_api_url", defaultApiUrl).apply()
            defaultApiUrl
        }
        etApiUrl.setText(savedUrl)
        updateApiStatusLabel(savedUrl)

        rvSms.layoutManager = LinearLayoutManager(this)
        adapter = SmsAdapter(emptyList(), switchMask.isChecked) { record ->
            showSmsDetailDialog(record)
        }
        rvSms.adapter = adapter

        findViewById<Button>(R.id.btnToggleSettings).setOnClickListener {
            cardSettings.visibility = if (cardSettings.visibility == View.VISIBLE) View.GONE else View.VISIBLE
        }

        // Filter pill buttons
        btnAll.setOnClickListener { setFilter(null, null) }
        btnTx.setOnClickListener { setFilter(SmsCategory.TRANSACTION, null) }
        btnSpam.setOnClickListener { setFilter(SmsCategory.SPAM, null) }
        btnGeneral.setOnClickListener { setFilter(SmsCategory.GENERAL, null) }

        // Quick-jump KPI cards
        findViewById<MaterialCardView>(R.id.cardCredit).setOnClickListener {
            setFilter(SmsCategory.TRANSACTION, TxType.CREDIT)
        }
        findViewById<MaterialCardView>(R.id.cardDebit).setOnClickListener {
            setFilter(SmsCategory.TRANSACTION, TxType.DEBIT)
        }
        findViewById<MaterialCardView>(R.id.cardSpam).setOnClickListener {
            setFilter(SmsCategory.SPAM, null)
        }

        // 300ms debounced search
        etSearch.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                val raw = s?.toString().orEmpty()
                btnClearSearch.visibility = if (raw.isNotEmpty()) View.VISIBLE else View.GONE
                searchRunnable?.let { debounceHandler.removeCallbacks(it) }
                val runnable = Runnable {
                    currentQuery = raw.trim().lowercase()
                    applyFilter()
                }
                searchRunnable = runnable
                debounceHandler.postDelayed(runnable, 300L)
            }
            override fun afterTextChanged(s: Editable?) = Unit
        })
        btnClearSearch.setOnClickListener {
            etSearch.setText("")
            currentQuery = ""
            applyFilter()
        }

        switchMask.setOnCheckedChangeListener { _, isChecked ->
            prefs.edit().putBoolean("mask_sensitive", isChecked).apply()
            applyFilter()
        }

        findViewById<Button>(R.id.btnExport).setOnClickListener { exportDataset() }
        findViewById<Button>(R.id.btnHowItWorks).setOnClickListener { showHowItWorksDialog() }

        findViewById<Button>(R.id.btnSaveApi).setOnClickListener {
            val raw = etApiUrl.text.toString().trim()
            val url = if (raw.isEmpty()) "" else normalizeApiUrl(raw)
            if (url == null) {
                Toast.makeText(this, "Enter a valid URL (e.g. https://sms-spam-detection-h4ho.onrender.com)", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            prefs.edit().putString("ml_api_url", url).apply()
            etApiUrl.setText(url)
            updateApiStatusLabel(url)
            Toast.makeText(this, if (url.isEmpty()) "Cloud ML disabled (offline mode)" else "ML API URL saved", Toast.LENGTH_SHORT).show()
            if (url.isNotEmpty()) {
                SmsSyncQueue.flushAsync(this) { remaining ->
                    runOnUiThread { updateQueueBanner(remaining) }
                }
            }
        }

        findViewById<Button>(R.id.btnTestApi).setOnClickListener {
            val raw = etApiUrl.text.toString().trim().ifEmpty { defaultApiUrl }
            val url = normalizeApiUrl(raw)
            if (url == null) {
                Toast.makeText(this, "Enter a valid URL (e.g. https://sms-spam-detection-h4ho.onrender.com)", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            etApiUrl.setText(url)
            tvApiStatus.text = "API: Checking…"
            tvApiStatus.setTextColor(ContextCompat.getColor(this, R.color.text_muted))
            thread {
                val (ok, msg) = SmsSyncQueue.checkHealth(url)
                runOnUiThread {
                    tvApiStatus.text = "API: $msg"
                    tvApiStatus.setTextColor(
                        ContextCompat.getColor(this, if (ok) R.color.credit_text else R.color.debit_text)
                    )
                }
            }
        }

        btnGrantPerm.setOnClickListener {
            permissionLauncher.launch(arrayOf(Manifest.permission.READ_SMS, Manifest.permission.RECEIVE_SMS))
        }

        findViewById<Button>(R.id.btnUpdate).setOnClickListener { checkForUpdates(silent = false) }

        styleFilterButtons()
        updateQueueBanner(SmsSyncQueue.pendingCount(this))
        ensurePermissionsAndLoad()
        checkForUpdates(silent = true)
        SmsSyncQueue.flushAsync(this) { remaining ->
            runOnUiThread { updateQueueBanner(remaining) }
        }
    }

    override fun onResume() {
        super.onResume()
        val readOk = ContextCompat.checkSelfPermission(this, Manifest.permission.READ_SMS) == PackageManager.PERMISSION_GRANTED
        if (readOk && !isLoading) {
            hasPermission = true
            loadMessagesAsync()
            updateQueueBanner(SmsSyncQueue.pendingCount(this))
        }
    }

    override fun onDestroy() {
        searchRunnable?.let { debounceHandler.removeCallbacks(it) }
        super.onDestroy()
    }

    private fun normalizeApiUrl(raw: String): String? {
        val cleaned = raw.trim().replace("\\s+".toRegex(), "").trimEnd('/')
        if (cleaned.isEmpty()) return null
        val withScheme = when {
            cleaned.startsWith("https://", ignoreCase = true) -> "https://" + cleaned.substring(8)
            cleaned.startsWith("http://", ignoreCase = true) -> "http://" + cleaned.substring(7)
            cleaned.contains(".") || cleaned.startsWith("localhost", ignoreCase = true) -> "https://$cleaned"
            else -> return null
        }
        val uri = Uri.parse(withScheme)
        val host = uri.host.orEmpty()
        if (host.isEmpty()) return null
        return withScheme
    }

    private fun updateApiStatusLabel(url: String) {
        if (url.isEmpty()) {
            tvApiStatus.text = "API: Offline mode"
            tvApiStatus.setTextColor(ContextCompat.getColor(this, R.color.text_muted))
        } else {
            tvApiStatus.text = "API: Configured (tap Test)"
            tvApiStatus.setTextColor(ContextCompat.getColor(this, R.color.brand_primary))
        }
    }

    private fun updateQueueBanner(count: Int) {
        if (count > 0) {
            tvQueueBanner.text = "$count SMS queued offline — will sync automatically when online"
            tvQueueBanner.visibility = View.VISIBLE
        } else {
            tvQueueBanner.visibility = View.GONE
        }
    }

    private fun ensurePermissionsAndLoad() {
        val readOk = ContextCompat.checkSelfPermission(this, Manifest.permission.READ_SMS) == PackageManager.PERMISSION_GRANTED
        val recvOk = ContextCompat.checkSelfPermission(this, Manifest.permission.RECEIVE_SMS) == PackageManager.PERMISSION_GRANTED
        hasPermission = readOk
        if (readOk && recvOk) {
            loadMessagesAsync()
        } else {
            permissionLauncher.launch(arrayOf(Manifest.permission.READ_SMS, Manifest.permission.RECEIVE_SMS))
        }
    }

    private fun loadMessagesAsync() {
        isLoading = true
        if (allRecords.isEmpty()) {
            layoutLoading.visibility = View.VISIBLE
            rvSms.visibility = View.GONE
            layoutEmpty.visibility = View.GONE
        }
        thread {
            val loaded = try {
                SmsReader.loadInbox(this)
            } catch (_: Exception) {
                emptyList()
            }
            runOnUiThread {
                isLoading = false
                layoutLoading.visibility = View.GONE
                allRecords = loaded
                val credit = loaded.filter { it.txType == TxType.CREDIT }.sumOf { it.amount }
                val debit = loaded.filter { it.txType == TxType.DEBIT }.sumOf { it.amount }
                val txCount = loaded.count { it.category == SmsCategory.TRANSACTION }
                val spamCount = loaded.count { it.category == SmsCategory.SPAM }
                val genCount = loaded.count { it.category == SmsCategory.GENERAL }

                tvCredit.text = "₹${inrFmt.format(credit)}"
                tvDebit.text = "₹${inrFmt.format(debit)}"
                tvSpam.text = "$spamCount"
                tvSubtitle.text = "${loaded.size} SMS • v$currentVersion"

                btnAll.text = "All (${loaded.size})"
                btnTx.text = "Payments ($txCount)"
                btnSpam.text = "Spam ($spamCount)"
                btnGeneral.text = "General ($genCount)"

                applyFilter()
            }
        }
    }

    private fun setFilter(category: SmsCategory?, txSub: TxType?) {
        currentFilter = category
        currentTxSubFilter = txSub
        styleFilterButtons()
        applyFilter()
    }

    private fun styleFilterButtons() {
        val activeBg = ColorStateList.valueOf(ContextCompat.getColor(this, R.color.text_primary))
        val activeFg = ContextCompat.getColor(this, R.color.surface_card)
        val inactiveBg = ColorStateList.valueOf(ContextCompat.getColor(this, R.color.surface_card))
        val inactiveFg = ContextCompat.getColor(this, R.color.text_secondary)
        val strokeColor = ColorStateList.valueOf(ContextCompat.getColor(this, R.color.border_subtle))
        val strokePx = (1 * resources.displayMetrics.density).toInt()

        val mapping = listOf(
            btnAll to (currentFilter == null),
            btnTx to (currentFilter == SmsCategory.TRANSACTION),
            btnSpam to (currentFilter == SmsCategory.SPAM),
            btnGeneral to (currentFilter == SmsCategory.GENERAL)
        )
        for ((btn, active) in mapping) {
            btn.backgroundTintList = if (active) activeBg else inactiveBg
            btn.setTextColor(if (active) activeFg else inactiveFg)
            btn.strokeColor = if (active) activeBg else strokeColor
            btn.strokeWidth = if (active) 0 else strokePx
        }
    }

    private fun showPermissionEmptyState() {
        layoutLoading.visibility = View.GONE
        rvSms.visibility = View.GONE
        layoutEmpty.visibility = View.VISIBLE
        tvEmptyTitle.text = "SMS Permission Required"
        tvEmptySub.text = "Allow SMS access to automatically separate payments, OTPs, and spam."
        btnGrantPerm.visibility = View.VISIBLE
    }

    private fun applyFilter() {
        if (!hasPermission) {
            showPermissionEmptyState()
            return
        }
        val filtered = allRecords.filter { r ->
            val catOk = when {
                currentFilter == null -> true
                currentFilter == SmsCategory.TRANSACTION && currentTxSubFilter != null ->
                    r.category == SmsCategory.TRANSACTION && r.txType == currentTxSubFilter
                else -> r.category == currentFilter
            }
            val queryOk = currentQuery.isEmpty() ||
                r.sender.lowercase().contains(currentQuery) ||
                (if (switchMask.isChecked) r.maskedBody else r.body).lowercase().contains(currentQuery) ||
                r.reason.lowercase().contains(currentQuery)
            catOk && queryOk
        }

        adapter.updateData(filtered, switchMask.isChecked)
        btnGrantPerm.visibility = View.GONE
        if (filtered.isEmpty()) {
            rvSms.visibility = View.GONE
            layoutEmpty.visibility = View.VISIBLE
            tvEmptyTitle.text = if (currentQuery.isNotEmpty()) "No matching messages" else "Nothing here yet"
            tvEmptySub.text = when {
                currentQuery.isNotEmpty() -> "No SMS matched \"$currentQuery\"."
                currentTxSubFilter == TxType.CREDIT -> "No credit transactions found."
                currentTxSubFilter == TxType.DEBIT -> "No debit transactions found."
                else -> "Switch filters to view other messages."
            }
        } else {
            layoutEmpty.visibility = View.GONE
            rvSms.visibility = View.VISIBLE
        }
    }

    private fun showSmsDetailDialog(record: SmsRecord) {
        val view = layoutInflater.inflate(R.layout.dialog_sms_detail, null)
        val badge = view.findViewById<TextView>(R.id.tvDetailBadge)
        val displayBody = if (switchMask.isChecked) record.maskedBody else record.body

        when (record.category) {
            SmsCategory.TRANSACTION -> {
                val isCredit = record.txType == TxType.CREDIT
                badge.text = "${record.reason} • ₹${"%.2f".format(record.amount)}"
                badge.setTextColor(ContextCompat.getColor(this, if (isCredit) R.color.credit_text else R.color.debit_text))
                badge.setBackgroundResource(if (isCredit) R.drawable.bg_badge_credit else R.drawable.bg_badge_debit)
            }
            SmsCategory.SPAM -> {
                badge.text = "SPAM • ${record.reason}"
                badge.setTextColor(ContextCompat.getColor(this, R.color.spam_text))
                badge.setBackgroundResource(R.drawable.bg_badge_spam)
            }
            SmsCategory.GENERAL -> {
                badge.text = "SAFE • ${record.reason}"
                badge.setTextColor(ContextCompat.getColor(this, R.color.general_text))
                badge.setBackgroundResource(R.drawable.bg_badge_general)
            }
        }

        view.findViewById<TextView>(R.id.tvDetailSender).text = record.sender
        view.findViewById<TextView>(R.id.tvDetailMeta).text = detailDateFmt.format(Date(record.timestamp))
        view.findViewById<TextView>(R.id.tvDetailBody).text = displayBody

        val dialog = AlertDialog.Builder(this).setView(view).create()

        fun sendLabel(newCat: SmsCategory, apiLabel: String, friendlyName: String) {
            SmsSyncQueue.sendFeedbackAsync(this, record.sender, record.maskedBody, apiLabel) { ok ->
                runOnUiThread {
                    val note = if (ok) "Saved to cloud to improve AI" else "Updated locally (will improve on next sync)"
                    Toast.makeText(this, "Marked as $friendlyName • $note", Toast.LENGTH_SHORT).show()
                }
            }
            allRecords = allRecords.map { r ->
                if (r.timestamp == record.timestamp && r.sender == record.sender && r.body == record.body) {
                    r.copy(category = newCat, reason = "User verified: $friendlyName")
                } else r
            }
            applyFilter()
            dialog.dismiss()
        }

        view.findViewById<Button>(R.id.btnMarkSpam).setOnClickListener {
            sendLabel(SmsCategory.SPAM, "spam", "Spam")
        }
        view.findViewById<Button>(R.id.btnMarkTx).setOnClickListener {
            sendLabel(SmsCategory.TRANSACTION, "transaction", "Payment")
        }
        view.findViewById<Button>(R.id.btnMarkSafe).setOnClickListener {
            sendLabel(SmsCategory.GENERAL, "general", "Safe")
        }

        view.findViewById<Button>(R.id.btnDetailCopy).setOnClickListener {
            val cb = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            cb.setPrimaryClip(ClipData.newPlainText("SMS", displayBody))
            Toast.makeText(this, "Copied to clipboard", Toast.LENGTH_SHORT).show()
        }
        view.findViewById<Button>(R.id.btnDetailClose).setOnClickListener { dialog.dismiss() }
        dialog.show()
    }

    private fun exportDataset() {
        if (allRecords.isEmpty()) {
            Toast.makeText(this, "No SMS records to export", Toast.LENGTH_SHORT).show()
            return
        }
        val file = SmsReader.exportCsv(this, allRecords, switchMask.isChecked)
        val uri = FileProvider.getUriForFile(this, "${packageName}.fileprovider", file)
        val shareIntent = Intent(Intent.ACTION_SEND).apply {
            type = "text/csv"
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        startActivity(Intent.createChooser(shareIntent, "Export SMS Dataset CSV"))
    }

    private fun checkForUpdates(silent: Boolean = false) {
        if (!silent) {
            Toast.makeText(this, "Checking for updates…", Toast.LENGTH_SHORT).show()
        }
        thread {
            try {
                val url = URL("https://api.github.com/repos/$githubRepo/releases/latest")
                val conn = (url.openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    setRequestProperty("Accept", "application/vnd.github+json")
                    connectTimeout = 5000
                    readTimeout = 5000
                }
                val body = conn.inputStream.bufferedReader().readText()
                conn.disconnect()
                val json = JSONObject(body)
                val latestTag = json.optString("tag_name", "").removePrefix("v")
                val releaseNotes = json.optString("body", "").ifBlank { "Bug fixes and performance improvements." }
                var downloadUrl = json.optString("html_url", "https://github.com/$githubRepo/releases")
                val assets = json.optJSONArray("assets")
                if (assets != null) {
                    for (i in 0 until assets.length()) {
                        val asset = assets.getJSONObject(i)
                        val assetUrl = asset.optString("browser_download_url", "")
                        if (assetUrl.endsWith(".apk")) {
                            downloadUrl = assetUrl
                            break
                        }
                    }
                }
                runOnUiThread {
                    if (latestTag.isNotEmpty() && isNewerVersion(latestTag, currentVersion)) {
                        showUpdateDialog(latestTag, releaseNotes, downloadUrl)
                    } else if (!silent) {
                        Toast.makeText(this, "Already on latest version (v$currentVersion)", Toast.LENGTH_SHORT).show()
                    }
                }
            } catch (_: Exception) {
                if (!silent) {
                    runOnUiThread {
                        Toast.makeText(this, "Update check failed (check internet or release)", Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }
    }

    private fun isNewerVersion(latest: String, current: String): Boolean {
        val latestParts = latest.split(".").map { it.toIntOrNull() ?: 0 }
        val currentParts = current.split(".").map { it.toIntOrNull() ?: 0 }
        val maxLen = maxOf(latestParts.size, currentParts.size)
        for (i in 0 until maxLen) {
            val l = latestParts.getOrElse(i) { 0 }
            val c = currentParts.getOrElse(i) { 0 }
            if (l != c) return l > c
        }
        return false
    }

    private fun showHowItWorksDialog() {
        val view = layoutInflater.inflate(R.layout.dialog_how_it_works, null)
        val dialog = AlertDialog.Builder(this).setView(view).create()
        view.findViewById<Button>(R.id.btnCloseGuide).setOnClickListener { dialog.dismiss() }
        dialog.show()
    }

    private fun showUpdateDialog(latestTag: String, releaseNotes: String, downloadUrl: String) {
        val dialogView = layoutInflater.inflate(R.layout.dialog_update, null)
        dialogView.findViewById<TextView>(R.id.tvUpdateTitle).text = "SMS Guard v$latestTag"
        dialogView.findViewById<TextView>(R.id.tvVersionCompare).text =
            "Your app: v$currentVersion  →  New version: v$latestTag"

        // Simple Before vs Now table in plain language
        val table = dialogView.findViewById<TableLayout>(R.id.tblUpdateDiff)
        val diffRows = listOf(
            Triple("Spam & Pay", "Basic rules", "Better scam & UPI sorting"),
            Triple("Privacy", "Hid digits", "Hides OTP, keeps ₹ safe"),
            Triple("Learning", "Fixed list", "Learns from every phone"),
            Triple("Updates", "Plain toast", "Live progress bar")
        )
        val pad = (6 * resources.displayMetrics.density).toInt()
        for ((feature, before, now) in diffRows) {
            val row = TableRow(this).apply { setPadding(0, pad, 0, pad) }
            val tvF = TextView(this).apply {
                text = feature
                textSize = 11.5f
                setTextColor(ContextCompat.getColor(this@MainActivity, R.color.text_primary))
                setPadding(0, 0, pad, 0)
            }
            val tvB = TextView(this).apply {
                text = before
                textSize = 11.5f
                setTextColor(ContextCompat.getColor(this@MainActivity, R.color.text_muted))
                setPadding(0, 0, pad, 0)
            }
            val tvN = TextView(this).apply {
                text = now
                textSize = 11.5f
                setTextColor(ContextCompat.getColor(this@MainActivity, R.color.credit_text))
            }
            row.addView(tvF)
            row.addView(tvB)
            row.addView(tvN)
            table.addView(row)
        }

        val cleanNotes = releaseNotes
            .lineSequence()
            .filter { it.isNotBlank() }
            .take(6)
            .joinToString("\n")
            .ifBlank { "Bug fixes, smoother screens, and better spam protection." }
        dialogView.findViewById<TextView>(R.id.tvReleaseNotes).text = cleanNotes

        val dialog = AlertDialog.Builder(this)
            .setView(dialogView)
            .create()

        dialogView.findViewById<Button>(R.id.btnUpdateLater).setOnClickListener {
            dialog.dismiss()
        }
        dialogView.findViewById<Button>(R.id.btnUpdateDownload).setOnClickListener {
            dialog.dismiss()
            downloadAndInstallApk(downloadUrl, latestTag)
        }
        dialog.show()
    }

    private fun downloadAndInstallApk(apkUrl: String, versionLabel: String = "latest") {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !packageManager.canRequestPackageInstalls()) {
            Toast.makeText(this, "Enable 'Allow from this source' for SMS Guard, then tap Update again", Toast.LENGTH_LONG).show()
            val permIntent = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName"))
            startActivity(permIntent)
            return
        }

        val view = layoutInflater.inflate(R.layout.dialog_download, null)
        val tvTitle = view.findViewById<TextView>(R.id.tvDownloadTitle)
        val tvStatus = view.findViewById<TextView>(R.id.tvDownloadStatus)
        val tvBytes = view.findViewById<TextView>(R.id.tvDownloadBytes)
        val tvPercent = view.findViewById<TextView>(R.id.tvDownloadPercent)
        val progressBar = view.findViewById<ProgressBar>(R.id.progressDownload)
        val btnCancel = view.findViewById<Button>(R.id.btnCancelDownload)

        tvTitle.text = "Downloading v$versionLabel…"
        progressBar.isIndeterminate = true

        val dlDialog = AlertDialog.Builder(this)
            .setView(view)
            .setCancelable(false)
            .create()
        var cancelled = false
        btnCancel.setOnClickListener {
            cancelled = true
            dlDialog.dismiss()
            Toast.makeText(this, "Download cancelled", Toast.LENGTH_SHORT).show()
        }
        dlDialog.show()

        thread {
            val partFile = File(cacheDir, "sms_guard_update.apk.part")
            val outFile = File(cacheDir, "sms_guard_update.apk")
            if (partFile.exists()) partFile.delete()
            try {
                var currentUrl = apkUrl
                var conn: HttpURLConnection? = null
                var redirects = 0
                var finalCode = -1
                while (redirects <= 8) {
                    val active = (URL(currentUrl).openConnection() as HttpURLConnection).apply {
                        instanceFollowRedirects = false
                        requestMethod = "GET"
                        setRequestProperty("User-Agent", "SMSGuard-Android/$currentVersion")
                        setRequestProperty("Accept", "application/vnd.android.package-archive, application/octet-stream, */*")
                        connectTimeout = 15000
                        readTimeout = 30000
                    }
                    finalCode = active.responseCode
                    if (finalCode in 300..399) {
                        val next = active.getHeaderField("Location")
                        active.disconnect()
                        if (next.isNullOrBlank()) throw IllegalStateException("Empty redirect location")
                        // Handle both absolute and relative redirect URLs safely
                        currentUrl = URL(URL(currentUrl), next).toString()
                        redirects++
                    } else {
                        conn = active
                        break
                    }
                }

                val activeConn = conn ?: throw IllegalStateException("Too many redirects")
                if (finalCode !in 200..299) {
                    activeConn.disconnect()
                    throw IllegalStateException("Server returned HTTP $finalCode")
                }

                val totalBytes = activeConn.contentLengthLong
                val buffer = ByteArray(8192)
                var downloaded = 0L
                var lastUiUpdate = 0L

                runOnUiThread {
                    if (!cancelled) {
                        progressBar.isIndeterminate = totalBytes <= 0
                        tvStatus.text = "Downloading update package…"
                    }
                }

                activeConn.inputStream.use { input ->
                    partFile.outputStream().use { output ->
                        while (true) {
                            if (cancelled) break
                            val read = input.read(buffer)
                            if (read == -1) break
                            output.write(buffer, 0, read)
                            downloaded += read

                            val now = System.currentTimeMillis()
                            if (now - lastUiUpdate > 80) {
                                lastUiUpdate = now
                                val dlMb = downloaded / (1024f * 1024f)
                                val totMb = if (totalBytes > 0) totalBytes / (1024f * 1024f) else -1f
                                val pct = if (totalBytes > 0) ((downloaded * 100) / totalBytes).toInt().coerceIn(0, 100) else 0
                                runOnUiThread {
                                    if (!cancelled) {
                                        if (totalBytes > 0) {
                                            progressBar.progress = pct
                                            tvPercent.text = "$pct%"
                                            tvBytes.text = "${"%.2f".format(dlMb)} MB / ${"%.2f".format(totMb)} MB"
                                        } else {
                                            tvPercent.text = "…"
                                            tvBytes.text = "${"%.2f".format(dlMb)} MB downloaded"
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                activeConn.disconnect()

                if (cancelled) {
                    partFile.delete()
                    return@thread
                }

                // Pre-flight integrity check so Android never throws "problem while parsing the package"
                if (totalBytes > 0 && downloaded != totalBytes) {
                    partFile.delete()
                    throw IllegalStateException("Incomplete download ($downloaded / $totalBytes bytes)")
                }
                if (downloaded < 100_000L) {
                    partFile.delete()
                    throw IllegalStateException("Downloaded file is too small to be a valid APK")
                }
                val header = ByteArray(4)
                partFile.inputStream().use { it.read(header) }
                val isZip = header[0] == 0x50.toByte() && header[1] == 0x4B.toByte() &&
                    header[2] == 0x03.toByte() && header[3] == 0x04.toByte()
                if (!isZip) {
                    partFile.delete()
                    throw IllegalStateException("Downloaded file is not a valid APK archive")
                }

                if (outFile.exists()) outFile.delete()
                if (!partFile.renameTo(outFile)) {
                    partFile.copyTo(outFile, overwrite = true)
                    partFile.delete()
                }
                outFile.setReadable(true, false)

                val archiveInfo = packageManager.getPackageArchiveInfo(outFile.absolutePath, 0)
                if (archiveInfo == null || archiveInfo.packageName != packageName) {
                    outFile.delete()
                    throw IllegalStateException("APK package verification failed")
                }

                val apkUri = FileProvider.getUriForFile(this, "${packageName}.fileprovider", outFile)
                runOnUiThread {
                    progressBar.isIndeterminate = false
                    progressBar.progress = 100
                    tvPercent.text = "100%"
                    tvStatus.text = "Verified! Opening installer…"
                    dlDialog.dismiss()
                    val installIntent = Intent(Intent.ACTION_VIEW).apply {
                        setDataAndType(apkUri, "application/vnd.android.package-archive")
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
                    }
                    startActivity(installIntent)
                }
            } catch (e: Exception) {
                partFile.delete()
                if (!cancelled) {
                    runOnUiThread {
                        dlDialog.dismiss()
                        Toast.makeText(
                            this,
                            "Update check failed (${e.message ?: "error"}), opening browser…",
                            Toast.LENGTH_LONG
                        ).show()
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(apkUrl)))
                    }
                }
            }
        }
    }
}
