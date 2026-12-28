package com.healthmax.sync

import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI

/** Result of a whole sync: totals over all batches. */
data class SyncResult(val added: Int, val duplicates: Int, val rejected: Int)

class SyncError(message: String, val retryable: Boolean = false) : Exception(message)

/**
 * Sends readings to `POST /api/v1/devices/ingest` with the device key in `X-Device-Key`. Batches of 500; each batch
 * is retried up to 3 times on network errors, 429 and 5xx (waiting longer each time, or as long as Retry-After
 * says). Retrying is safe: the server skips readings it already has (same metric, time and source).
 */
class ApiClient(
    private val link: LinkInfo,
    private val sleep: (Long) -> Unit = { Thread.sleep(it) },
    private val post: (String, String, String) -> Pair<Int, String> = { u, k, b -> httpPost(u, k, b) },
) {
    fun send(readings: List<Reading>, simulated: Boolean, progress: (Int, Int) -> Unit = { _, _ -> }): SyncResult {
        var added = 0
        var duplicates = 0
        var rejected = 0
        val batches = readings.chunked(Batches.SIZE)
        batches.forEachIndexed { i, batch ->
            val res = withRetry { sendOnce(Batches.body(batch, simulated)) }
            added += res.optInt("created")
            duplicates += res.optInt("duplicates")
            rejected += res.optInt("rejected")
            progress(i + 1, batches.size)
        }
        return SyncResult(added, duplicates, rejected)
    }

    private fun sendOnce(body: String): JSONObject {
        val (code, text) = try {
            post(link.server + "/api/v1/devices/ingest", link.key, body)
        } catch (e: IOException) {
            throw SyncError("Could not reach ${link.server}. Check the internet connection and try again.", retryable = true)
        }
        val message = try { JSONObject(text).optJSONObject("error")?.optString("message") } catch (e: Exception) { null }
        return when {
            code in 200..299 -> JSONObject(text)
            code == 401 -> throw SyncError("This key no longer works (the device was unlinked). Link the device again in HealthMax → My Devices.")
            code == 429 -> throw SyncError("The server asked to slow down. Try again in a minute.", retryable = true)
            code == 422 -> throw SyncError("The server did not accept the readings: ${message ?: "invalid data"}.")
            code >= 500 -> throw SyncError("The server had a problem (error $code). Try again later.", retryable = true)
            else -> throw SyncError(message ?: "The server refused the request (error $code).")
        }
    }

    private fun withRetry(block: () -> JSONObject): JSONObject {
        var wait = 2_000L
        repeat(3) {
            try {
                return block()
            } catch (e: SyncError) {
                if (!e.retryable) throw e
                sleep(wait)
                wait *= 3
            }
        }
        return block()
    }

    companion object {
        fun httpPost(url: String, key: String, body: String): Pair<Int, String> {
            val conn = URI(url).toURL().openConnection() as HttpURLConnection
            try {
                conn.requestMethod = "POST"
                conn.connectTimeout = 15_000
                conn.readTimeout = 60_000
                conn.doOutput = true
                conn.instanceFollowRedirects = false // never resend the key to another address
                conn.setRequestProperty("Content-Type", "application/json")
                conn.setRequestProperty("X-Device-Key", key)
                conn.setRequestProperty("User-Agent", "HealthMaxSync/0.1")
                conn.outputStream.use { it.write(body.toByteArray()) }
                val code = conn.responseCode
                val stream = if (code >= 400) conn.errorStream else conn.inputStream
                val text = stream?.bufferedReader()?.use { it.readText() } ?: ""
                return code to text
            } finally {
                conn.disconnect()
            }
        }
    }
}
