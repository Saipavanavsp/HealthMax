package com.healthmax.sync

import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.health.connect.client.PermissionController
import androidx.lifecycle.lifecycleScope
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.Duration
import java.time.Instant

/**
 * 1. Link: scan the QR code from HealthMax → My Devices (or paste server + key). The key is kept encrypted with
 *    the Android Keystore.
 * 2. Allow Health Connect read access, preview what would be sent, then press Sync now.
 */
class MainActivity : AppCompatActivity() {
    private lateinit var store: SecureStore
    private var pending: List<Reading> = emptyList()
    private var syncUntil: Instant = Instant.EPOCH

    private val status by lazy { findViewById<TextView>(R.id.status) }
    private val previewText by lazy { findViewById<TextView>(R.id.previewText) }
    private val syncButton by lazy { findViewById<Button>(R.id.sync) }

    private val scan = registerForActivityResult(ScanContract()) { result ->
        val text = result.contents ?: return@registerForActivityResult
        saveLink { LinkInfo.fromQr(text, allowHttpLocalhost = BuildConfig.DEBUG) }
    }

    private val askPermissions = registerForActivityResult(PermissionController.createRequestPermissionResultContract()) { granted ->
        show(
            if (granted.containsAll(HealthReader.PERMISSIONS)) "Health Connect access allowed (read only)."
            else "Some Health Connect types were not allowed. Only the allowed ones will be read."
        )
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        store = SecureStore(this)

        findViewById<Button>(R.id.scan).setOnClickListener {
            scan.launch(ScanOptions().setPrompt("Scan the QR code from HealthMax → My Devices").setBeepEnabled(false).setOrientationLocked(false))
        }
        findViewById<Button>(R.id.save).setOnClickListener {
            val server = findViewById<EditText>(R.id.server).text.toString()
            val key = findViewById<EditText>(R.id.key).text.toString()
            saveLink { LinkInfo.of(server, key, allowHttpLocalhost = BuildConfig.DEBUG) }
        }
        findViewById<Button>(R.id.permissions).setOnClickListener {
            if (!HealthReader.available(this)) show("Health Connect is not available on this phone. Install or update it from the Play Store.")
            else askPermissions.launch(HealthReader.PERMISSIONS)
        }
        findViewById<Button>(R.id.preview).setOnClickListener { preview() }
        syncButton.setOnClickListener { sync(pending, simulated = false) }
        findViewById<Button>(R.id.forget).setOnClickListener {
            store.clear()
            show("The key was removed from this phone. To stop it everywhere, unlink the device in HealthMax.")
            refresh()
        }
        val simulated = findViewById<Button>(R.id.simulated)
        if (BuildConfig.DEBUG) { // never in release builds
            simulated.visibility = View.VISIBLE
            simulated.setOnClickListener { sync(Simulated.readings(Instant.now()), simulated = true) }
        }
        refresh()
    }

    private fun refresh() {
        val link = store.load()
        findViewById<View>(R.id.linkSection).visibility = if (link == null) View.VISIBLE else View.GONE
        findViewById<View>(R.id.syncSection).visibility = if (link == null) View.GONE else View.VISIBLE
        if (link != null && status.text.isNullOrEmpty()) {
            val last = store.lastSyncMillis
            show("Linked to ${link.server}. " + if (last == 0L) "Not synced yet." else "Last sync: ${Instant.ofEpochMilli(last)}.")
        }
    }

    private fun saveLink(make: () -> LinkInfo) {
        try {
            store.save(make())
            show("Device linked. Next: allow Health Connect access, then preview.")
        } catch (e: IllegalArgumentException) {
            show(e.message ?: "That code or key is not valid.")
        }
        refresh()
    }

    private fun preview() {
        if (!HealthReader.available(this)) return show("Health Connect is not available on this phone.")
        lifecycleScope.launch {
            try {
                val reader = HealthReader(this@MainActivity)
                if (reader.missingPermissions().size == HealthReader.PERMISSIONS.size) {
                    return@launch show("Allow Health Connect access first.")
                }
                val now = Instant.now()
                val last = store.lastSyncMillis
                // First sync: the last 7 days. Later: from the previous sync (one hour of overlap is harmless,
                // the server skips readings it already has).
                val from = if (last == 0L) now.minus(Duration.ofDays(7)) else Instant.ofEpochMilli(last).minus(Duration.ofHours(1))
                pending = reader.read(from, now)
                syncUntil = now
                previewText.text = Batches.summary(pending)
                syncButton.isEnabled = pending.isNotEmpty()
            } catch (e: SecurityException) {
                show("Health Connect access was not allowed.")
            } catch (e: Exception) {
                show("Could not read Health Connect: ${e.message}")
            }
        }
    }

    private fun sync(readings: List<Reading>, simulated: Boolean) {
        val link = store.load() ?: return show("Link the device first.")
        if (readings.isEmpty()) return show("Nothing to send. Press Preview first.")
        syncButton.isEnabled = false
        show(if (simulated) "Sending fictional SIMULATED readings…" else "Sending ${readings.size} readings…")
        lifecycleScope.launch {
            try {
                val r = withContext(Dispatchers.IO) {
                    ApiClient(link).send(readings, simulated) { done, total ->
                        runOnUiThread { show("Sending… batch $done of $total") }
                    }
                }
                if (!simulated) {
                    store.lastSyncMillis = syncUntil.toEpochMilli()
                    pending = emptyList()
                    previewText.text = ""
                }
                show("Done: ${r.added} added, ${r.duplicates} already saved, ${r.rejected} rejected." + if (simulated) " (simulated)" else "")
            } catch (e: SyncError) {
                show(e.message ?: "Sync failed.")
                syncButton.isEnabled = pending.isNotEmpty()
            }
        }
    }

    private fun show(message: String) {
        status.text = message
    }
}
