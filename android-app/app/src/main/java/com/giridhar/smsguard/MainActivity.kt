package com.giridhar.smsguard

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.text.Editable
import android.text.TextWatcher
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.switchmaterial.SwitchMaterial
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

class MainActivity : AppCompatActivity() {

    private val currentVersion: String by lazy {
        packageManager.getPackageInfo(packageName, 0).versionName ?: "1.0.0"
    }
    private val githubRepo = "SeeramGiridhar/SMS-SPAM-DETECTION"

    private lateinit var tvCredit: TextView
    private lateinit var tvDebit: TextView
    private lateinit var tvSpam: TextView
    private lateinit var tvEmpty: TextView
    private lateinit var switchMask: SwitchMaterial
    private lateinit var etApiUrl: EditText
    private lateinit var etSearch: EditText
    private lateinit var btnAll: Button
    private lateinit var btnTx: Button
    private lateinit var btnSpam: Button
    private lateinit var adapter: SmsAdapter

    private var allRecords: List<SmsRecord> = emptyList()
    private var currentFilter: SmsCategory? = null
    private var searchQuery: String = ""

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { grants ->
        if (grants[Manifest.permission.READ_SMS] == true) {
            loadMessages()
        } else {
            Toast.makeText(this, "SMS permission needed to check transactions & spam", Toast.LENGTH_LONG).show()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        tvCredit = findViewById(R.id.tvCredit)
        tvDebit = findViewById(R.id.tvDebit)
        tvSpam = findViewById(R.id.tvSpam)
        tvEmpty = findViewById(R.id.tvEmpty)
        switchMask = findViewById(R.id.switchMask)
        etApiUrl = findViewById(R.id.etApiUrl)
        etSearch = findViewById(R.id.etSearch)
        btnAll = findViewById(R.id.btnAll)
        btnTx = findViewById(R.id.btnTx)
        btnSpam = findViewById(R.id.btnSpam)

        val prefs = getSharedPreferences("sms_guard_prefs", MODE_PRIVATE)
        switchMask.isChecked = prefs.getBoolean("mask_sensitive", true)
        etApiUrl.setText(prefs.getString("ml_api_url", ""))

        val rv = findViewById<RecyclerView>(R.id.rvSms)
        rv.layoutManager = LinearLayoutManager(this)
        adapter = SmsAdapter(emptyList(), switchMask.isChecked)
        rv.adapter = adapter

        btnAll.setOnClickListener { applyFilter(null) }
        btnTx.setOnClickListener { applyFilter(SmsCategory.TRANSACTION) }
        btnSpam.setOnClickListener { applyFilter(SmsCategory.SPAM) }

        etSearch.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                searchQuery = s?.toString()?.trim()?.lowercase().orEmpty()
                applyFilter(currentFilter)
            }
            override fun afterTextChanged(s: Editable?) {}
        })

        switchMask.setOnCheckedChangeListener { _, isChecked ->
            prefs.edit().putBoolean("mask_sensitive", isChecked).apply()
            applyFilter(currentFilter)
        }

        findViewById<Button>(R.id.btnExport).setOnClickListener { exportDataset() }

        findViewById<Button>(R.id.btnSaveApi).setOnClickListener {
            val url = etApiUrl.text.toString().trim()
            prefs.edit().putString("ml_api_url", url).apply()
            Toast.makeText(this, "ML API URL saved", Toast.LENGTH_SHORT).show()
        }

        findViewById<Button>(R.id.btnUpdate).setOnClickListener { checkForUpdates(silent = false) }

        ensurePermissionsAndLoad()
    }

    private fun ensurePermissionsAndLoad() {
        val readOk = ContextCompat.checkSelfPermission(this, Manifest.permission.READ_SMS) == PackageManager.PERMISSION_GRANTED
        val recvOk = ContextCompat.checkSelfPermission(this, Manifest.permission.RECEIVE_SMS) == PackageManager.PERMISSION_GRANTED
        if (readOk && recvOk) {
            loadMessages()
        } else {
            permissionLauncher.launch(arrayOf(Manifest.permission.READ_SMS, Manifest.permission.RECEIVE_SMS))
        }
    }

    private fun loadMessages() {
        allRecords = SmsReader.loadInbox(this)
        val credit = allRecords.filter { it.txType == TxType.CREDIT }.sumOf { it.amount }
        val debit = allRecords.filter { it.txType == TxType.DEBIT }.sumOf { it.amount }
        val spamCount = allRecords.count { it.category == SmsCategory.SPAM }

        tvCredit.text = "₹${"%.0f".format(credit)}"
        tvDebit.text = "₹${"%.0f".format(debit)}"
        tvSpam.text = "$spamCount"
        applyFilter(currentFilter)
    }

    private fun applyFilter(category: SmsCategory?) {
        currentFilter = category
        btnAll.alpha = if (category == null) 1.0f else 0.55f
        btnTx.alpha = if (category == SmsCategory.TRANSACTION) 1.0f else 0.55f
        btnSpam.alpha = if (category == SmsCategory.SPAM) 1.0f else 0.55f

        val byCategory = if (category == null) allRecords else allRecords.filter { it.category == category }
        val filtered = if (searchQuery.isEmpty()) {
            byCategory
        } else {
            byCategory.filter {
                it.sender.lowercase().contains(searchQuery) ||
                    it.body.lowercase().contains(searchQuery)
            }
        }
        tvEmpty.visibility = if (filtered.isEmpty()) View.VISIBLE else View.GONE
        adapter.updateData(filtered, switchMask.isChecked)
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
            Toast.makeText(this, "Checking for updates...", Toast.LENGTH_SHORT).show()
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
                    if (latestTag.isNotEmpty() && latestTag != currentVersion) {
                        showUpdateDialog(latestTag, releaseNotes, downloadUrl)
                    } else if (!silent) {
                        Toast.makeText(this, "Already on latest version (v$currentVersion)", Toast.LENGTH_SHORT).show()
                    }
                }
            } catch (e: Exception) {
                if (!silent) {
                    runOnUiThread {
                        Toast.makeText(this, "Update check failed (check internet or repo release)", Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }
    }

    private fun showUpdateDialog(latestTag: String, releaseNotes: String, downloadUrl: String) {
        val dialogView = layoutInflater.inflate(R.layout.dialog_update, null)
        dialogView.findViewById<TextView>(R.id.tvUpdateTitle).text = "SMS Guard v$latestTag"
        dialogView.findViewById<TextView>(R.id.tvVersionCompare).text =
            "Current: v$currentVersion  ->  Latest: v$latestTag"
        dialogView.findViewById<TextView>(R.id.tvReleaseNotes).text = releaseNotes

        val dialog = AlertDialog.Builder(this)
            .setView(dialogView)
            .create()

        dialogView.findViewById<Button>(R.id.btnUpdateLater).setOnClickListener {
            dialog.dismiss()
        }
        dialogView.findViewById<Button>(R.id.btnUpdateDownload).setOnClickListener {
            dialog.dismiss()
            downloadAndInstallApk(downloadUrl)
        }
        dialog.show()
    }

    private fun downloadAndInstallApk(apkUrl: String) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !packageManager.canRequestPackageInstalls()) {
            Toast.makeText(this, "Enable 'Allow from this source' for SMS Guard, then tap Download again", Toast.LENGTH_LONG).show()
            val permIntent = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName"))
            startActivity(permIntent)
            return
        }

        Toast.makeText(this, "Downloading update in app...", Toast.LENGTH_SHORT).show()
        thread {
            try {
                var currentUrl = apkUrl
                var conn: HttpURLConnection
                var redirects = 0
                while (true) {
                    conn = (URL(currentUrl).openConnection() as HttpURLConnection).apply {
                        instanceFollowRedirects = false
                        connectTimeout = 15000
                        readTimeout = 30000
                    }
                    val code = conn.responseCode
                    if (code in 300..399 && redirects < 5) {
                        val next = conn.getHeaderField("Location")
                        conn.disconnect()
                        if (next.isNullOrBlank()) break
                        currentUrl = next
                        redirects++
                    } else {
                        break
                    }
                }

                val outFile = File(cacheDir, "sms_guard_update.apk")
                conn.inputStream.use { input ->
                    outFile.outputStream().use { output ->
                        input.copyTo(output)
                    }
                }
                conn.disconnect()

                val apkUri = FileProvider.getUriForFile(this, "${packageName}.fileprovider", outFile)
                runOnUiThread {
                    val installIntent = Intent(Intent.ACTION_VIEW).apply {
                        setDataAndType(apkUri, "application/vnd.android.package-archive")
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
                    }
                    startActivity(installIntent)
                }
            } catch (e: Exception) {
                runOnUiThread {
                    Toast.makeText(this, "Direct download failed, opening browser...", Toast.LENGTH_SHORT).show()
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(apkUrl)))
                }
            }
        }
    }
}
