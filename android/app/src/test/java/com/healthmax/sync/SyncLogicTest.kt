package com.healthmax.sync

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant

class SyncLogicTest {
    private val key = "hmd_" + "a".repeat(43)

    @Test fun qrCodeIsParsed() {
        val link = LinkInfo.fromQr("healthmax://link?v=1&server=https%3A%2F%2Fexample.org&key=$key", allowHttpLocalhost = false)
        assertEquals("https://example.org", link.server)
        assertEquals(key, link.key)
    }

    @Test fun httpIsRefusedExceptLocalhostInDebug() {
        assertThrows(IllegalArgumentException::class.java) { LinkInfo.of("http://example.org", key, allowHttpLocalhost = true) }
        assertThrows(IllegalArgumentException::class.java) { LinkInfo.of("http://localhost:3000", key, allowHttpLocalhost = false) }
        assertEquals("http://localhost:3000", LinkInfo.of("http://localhost:3000/", key, allowHttpLocalhost = true).server)
    }

    @Test fun badKeysAndOtherQrCodesAreRefused() {
        assertThrows(IllegalArgumentException::class.java) { LinkInfo.of("https://example.org", "not-a-key", false) }
        assertThrows(IllegalArgumentException::class.java) { LinkInfo.fromQr("https://example.org/?key=$key", false) }
    }

    @Test fun simulatedBatchesAreLabelled() {
        val body = JSONObject(Batches.body(Simulated.readings(Instant.parse("2026-12-28T10:30:00Z"), hours = 2), simulated = true))
        assertEquals("simulated_device", body.getString("source"))
        assertEquals(6, body.getJSONArray("measurements").length())
    }

    @Test fun batchesOf500RetryAndAddUp() {
        val readings = (1..1200).map { Reading("heart_rate", 70.0, "bpm", Instant.parse("2026-12-20T00:00:00Z").plusSeconds(it * 60L)) }
        var calls = 0
        val client = ApiClient(LinkInfo("https://example.org", key), sleep = {}) { _, sentKey, body ->
            calls++
            assertEquals(key, sentKey)
            if (calls == 2) 503 to "" else {
                val n = JSONObject(body).getJSONArray("measurements").length()
                200 to """{"created":$n,"duplicates":0,"rejected":0,"errors":[]}"""
            }
        }
        val r = client.send(readings, simulated = false)
        assertEquals(1200, r.added)
        assertEquals(4, calls) // 3 batches + 1 retry
    }

    @Test fun unlinkedKeyGivesAClearMessageAndNoRetry() {
        var calls = 0
        val client = ApiClient(LinkInfo("https://example.org", key), sleep = {}) { _, _, _ -> calls++; 401 to "{}" }
        val e = assertThrows(SyncError::class.java) { client.send(Simulated.readings(Instant.now(), 1), true) }
        assertTrue(e.message!!.contains("unlinked"))
        assertEquals(1, calls)
    }
}
