package com.healthmax.sync

import java.net.URI
import java.net.URLDecoder

/** Server address + device key, from the QR code (`healthmax://link?v=1&server=…&key=…`) or typed in. */
data class LinkInfo(val server: String, val key: String) {
    companion object {
        private val LOCAL = setOf("localhost", "127.0.0.1")

        fun fromQr(text: String, allowHttpLocalhost: Boolean): LinkInfo {
            val uri = try { URI(text.trim()) } catch (e: Exception) { throw IllegalArgumentException("This QR code is not a HealthMax device code.") }
            require(uri.scheme == "healthmax" && uri.host == "link") { "This QR code is not a HealthMax device code." }
            val params = (uri.rawQuery ?: "").split("&").filter { it.contains("=") }.associate {
                val (k, v) = it.split("=", limit = 2)
                k to URLDecoder.decode(v, "UTF-8")
            }
            return of(params["server"] ?: "", params["key"] ?: "", allowHttpLocalhost)
        }

        /** Validates both values. Release builds pass allowHttpLocalhost = false: HTTPS only. */
        fun of(server: String, key: String, allowHttpLocalhost: Boolean): LinkInfo {
            val s = server.trim().trimEnd('/')
            val k = key.trim()
            require(k.startsWith("hmd_") && k.length in 20..100 && k.all { it.isLetterOrDigit() || it in "_-" }) {
                "The key should start with hmd_. Copy it again from HealthMax → My Devices."
            }
            val uri = try { URI(s) } catch (e: Exception) { throw IllegalArgumentException("The server address is not valid.") }
            val host = uri.host ?: throw IllegalArgumentException("The server address is not valid.")
            val ok = uri.scheme == "https" || (allowHttpLocalhost && uri.scheme == "http" && host in LOCAL)
            require(ok) { "The server address must start with https:// (http is only allowed for localhost in debug builds)." }
            return LinkInfo(s, k)
        }
    }
}
