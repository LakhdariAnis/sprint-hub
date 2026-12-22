package dev.anis.sprinthub

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.io.IOException
import java.security.GeneralSecurityException
import java.security.KeyStore
import java.security.ProviderException
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * The key shared with the laptop, in [file] in the app's private storage, encrypted with a key that never leaves the
 * Android Keystore. Nothing of the app is backed up (`res/xml/no_backup.xml`).
 */
class Secret(private val file: File) {
    /** Null: not paired, or the Keystore lost its key and the phone has to be paired again. */
    fun load(): String? = try {
        val data = file.readBytes()
        val cipher = Cipher.getInstance(CIPHER)
        cipher.init(Cipher.DECRYPT_MODE, wrapper(), GCMParameterSpec(128, data, 0, IV))
        String(cipher.doFinal(data, IV, data.size - IV))
    } catch (_: IOException) {
        null
    } catch (_: GeneralSecurityException) {
        null
    } catch (_: IllegalArgumentException) {
        null // a file cut short
    } catch (_: ProviderException) {
        null // some phones' Keystore fails like this: the app must still open
    }

    /** False: it could not be kept. */
    fun save(key: String): Boolean = try {
        val cipher = Cipher.getInstance(CIPHER)
        cipher.init(Cipher.ENCRYPT_MODE, wrapper())
        file.writeBytes(cipher.iv + cipher.doFinal(key.toByteArray()))
        true
    } catch (_: IOException) {
        false
    } catch (_: GeneralSecurityException) {
        false
    } catch (_: ProviderException) {
        false
    }

    private fun wrapper(): SecretKey {
        val store = KeyStore.getInstance(STORE).apply { load(null) }
        (store.getKey(ALIAS, null) as SecretKey?)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE)
        generator.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build(),
        )
        return generator.generateKey()
    }
}

private const val STORE = "AndroidKeyStore"
private const val ALIAS = "phone"
private const val CIPHER = "AES/GCM/NoPadding"
private const val IV = 12
