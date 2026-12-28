package com.healthmax.sync

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Keeps the device key encrypted with an AES-256-GCM key that lives in the Android Keystore (it never leaves the
 * secure hardware / keystore daemon). Only the encrypted bytes are written to app-private storage, which is also
 * excluded from backups (see data_extraction_rules.xml).
 */
class SecureStore(context: Context) {
    private val prefs = context.getSharedPreferences("healthmax_sync", Context.MODE_PRIVATE)

    private fun secretKey(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return gen.generateKey()
    }

    fun save(link: LinkInfo) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, secretKey()) }
        val enc = cipher.doFinal(link.key.toByteArray())
        prefs.edit()
            .putString("server", link.server)
            .putString("key_iv", Base64.encodeToString(cipher.iv, Base64.NO_WRAP))
            .putString("key_enc", Base64.encodeToString(enc, Base64.NO_WRAP))
            .remove("last_sync")
            .apply()
    }

    fun load(): LinkInfo? {
        val server = prefs.getString("server", null) ?: return null
        val iv = prefs.getString("key_iv", null) ?: return null
        val enc = prefs.getString("key_enc", null) ?: return null
        return try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(128, Base64.decode(iv, Base64.NO_WRAP)))
            LinkInfo(server, String(cipher.doFinal(Base64.decode(enc, Base64.NO_WRAP))))
        } catch (e: Exception) {
            null // keystore key lost (e.g. lock screen removed): link again
        }
    }

    fun clear() {
        prefs.edit().clear().apply()
        KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(ALIAS)
    }

    var lastSyncMillis: Long
        get() = prefs.getLong("last_sync", 0L)
        set(v) = prefs.edit().putLong("last_sync", v).apply()

    private companion object {
        const val ALIAS = "healthmax_device_key"
    }
}
