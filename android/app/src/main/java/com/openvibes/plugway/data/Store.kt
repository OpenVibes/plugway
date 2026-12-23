package com.openvibes.plugway.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.core.content.edit
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** What the phone remembers. The session token is encrypted with a key that never leaves the Android Keystore. */
class Store(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("plugway", Context.MODE_PRIVATE)

    val server: String get() = prefs.getString("server", "").orEmpty()
    val email: String get() = prefs.getString("email", "").orEmpty()
    private val token: String? get() = prefs.getString("token", null)?.let(::decrypt)

    var theme: String
        get() = prefs.getString("theme", "system").orEmpty()
        set(value) = prefs.edit { putString("theme", value) }

    var stayConnected: Boolean
        get() = prefs.getBoolean("stay_connected", false)
        set(value) = prefs.edit { putBoolean("stay_connected", value) }

    var askedNotifications: Boolean
        get() = prefs.getBoolean("asked_notifications", false)
        set(value) = prefs.edit { putBoolean("asked_notifications", value) }

    fun api(): Api? {
        val address = server
        val secret = token
        return if (address.isNotBlank() && !secret.isNullOrBlank()) Api(address, secret) else null
    }

    fun saveSession(base: String, session: Session) = prefs.edit(commit = true) {
        putString("server", base)
        putString("token", encrypt(session.token))
        putString("email", session.user.email)
    }

    /** Keeps the server, the address book entry a person typed, and the look they chose. */
    fun clearSession() = prefs.edit(commit = true) {
        remove("token")
        remove("stay_connected")
    }

    private fun secretKey(): SecretKey {
        val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (keys.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        val make = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        make.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return make.generateKey()
    }

    private fun encrypt(plain: String): String {
        val cipher = Cipher.getInstance(TRANSFORM)
        cipher.init(Cipher.ENCRYPT_MODE, secretKey())
        return Base64.encodeToString(cipher.iv + cipher.doFinal(plain.toByteArray()), Base64.NO_WRAP)
    }

    private fun decrypt(stored: String): String? = runCatching {
        val raw = Base64.decode(stored, Base64.NO_WRAP)
        val cipher = Cipher.getInstance(TRANSFORM)
        cipher.init(Cipher.DECRYPT_MODE, secretKey(), GCMParameterSpec(128, raw, 0, 12))
        String(cipher.doFinal(raw, 12, raw.size - 12))
    }.getOrNull()

    private companion object {
        const val ALIAS = "plugway-session"
        const val TRANSFORM = "AES/GCM/NoPadding"
    }
}
