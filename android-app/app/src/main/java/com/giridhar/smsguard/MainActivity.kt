package com.giridhar.smsguard

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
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
    private lateinit var switchMask: SwitchMaterial
    private lateinit var etApiUrl: EditText
    private lateinit var adapter: SmsAdapter

    private var allRecords: List<SmsRecord> = emptyList()
    private var currentFilter: SmsCategory? = null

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
        switchMask = findViewById(R.id.switchMask)
        etApiUrl = findViewById(R.id.etApiUrl)

        val prefs = getSharedPreferences("sms_guard_prefs", MODE_PRIVATE)
        switchMask.isChecked = prefs.getBoolean("mask_sensitive", true)
        etApiUrl.setText(prefs.getString("ml_api_url", ""))

        val rv = findViewById<RecyclerView>(R.id.rvSms)
        rv.layoutManager = LinearLayoutManager(this)
        adapter = SmsAdapter(emptyList(), switchMask.isChecked)
        rv.adapter = adapter

        findViewById<Button>(R.id.btnAll).setOnClickListener { applyFilter(null) }
        findViewById<Button>(R.id.btnTx).setOnClickListener { applyFilter(SmsCategory.TRANSACTION) }
        findViewById<Button>(R.id.btnSpam).setOnClickListener { applyFilter(SmsCategory.SPAM) }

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
        checkForUpdates(silent = true)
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
        val filtered = if (category == null) allRecords else allRecords.filter { it.category == category }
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
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(downloadUrl)))
        }
        dialog.show()
    }
}
