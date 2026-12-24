package dev.anis.sprinthub

import android.os.Build
import android.security.keystore.KeyProperties
import android.security.keystore.KeyProtection
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.KeyStore
import java.security.ProviderException
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * The key shared with the laptop, in the app's private [folder], encrypted. The key that decrypts it is in the Android
 * Keystore, which uses it only after the finger, once per touch, and never again when a finger is added to the phone.
 * Nothing of the app is backed up (`res/xml/no_backup.xml`).
 */
class Secret(folder: File) {
    private val file = File(folder, "finger.key")

    /** As 0.9.0 kept it: encrypted, but without a finger. */
    private val old = File(folder, "phone.key")

    /** False: this phone was never paired, or not since 0.9.0. */
    val there get() = file.exists()

    /** What the finger has to allow. Null: Android made the key unusable, or lost it. */
    fun cipher(): Cipher? = tried { decrypting(ALIAS, file.readBytes()) }

    /** [cipher] after the finger. Null: it does not fit the file. */
    fun open(cipher: Cipher): String? = tried { cipher.text(file.readBytes()) }

    /** The key of 0.9.0, from now on behind the finger. Null: there is none. When that fails, the next time tries again. */
    fun takeOver(): String? = tried { old.readBytes().let { decrypting(OLD_ALIAS, it).text(it) } }?.also(::save)

    /**
     * False: it could not be kept. The key that encrypts is made here and then given to the Keystore: a key the Keystore
     * makes would ask for the finger to encrypt too.
     */
    fun save(key: String): Boolean = tried {
        val wrapper = SecretKeySpec(ByteArray(32).also(SecureRandom()::nextBytes), "AES")
        val cipher = Cipher.getInstance(CIPHER).apply { init(Cipher.ENCRYPT_MODE, wrapper) }
        val tmp = File(file.path + ".tmp")
        tmp.writeBytes(cipher.iv + cipher.doFinal(key.toByteArray()))
        store().setEntry(
            ALIAS,
            KeyStore.SecretKeyEntry(wrapper),
            KeyProtection.Builder(KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setUserAuthenticationRequired(true)
                .setInvalidatedByBiometricEnrollment(true)
                // Android 10 has only this by itself: a strong finger or face, for each use.
                .apply { if (Build.VERSION.SDK_INT >= 30) setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG) }
                .build(),
        )
        if (!tmp.renameTo(file)) throw IOException("cannot write $file")
        old.delete()
        store().deleteEntry(OLD_ALIAS)
    } != null

    private fun store() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    private fun decrypting(alias: String, data: ByteArray) = Cipher.getInstance(CIPHER).apply {
        val key = store().getKey(alias, null) ?: throw GeneralSecurityException("no key $alias")
        init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, data, 0, IV))
    }

    private fun Cipher.text(data: ByteArray) = String(doFinal(data, IV, data.size - IV))
}

/** Null when it fails: the app must still open its locked page. */
private fun <T> tried(work: () -> T): T? = try {
    work()
} catch (_: IOException) {
    null
} catch (_: GeneralSecurityException) {
    null
} catch (_: IllegalArgumentException) {
    null // a file cut short
} catch (_: ProviderException) {
    null // some phones' Keystore fails like this
}

private const val ALIAS = "finger"
private const val OLD_ALIAS = "phone"
private const val CIPHER = "AES/GCM/NoPadding"
private const val IV = 12
