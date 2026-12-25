package dev.anis.sprinthub

import java.net.URLEncoder
import java.security.GeneralSecurityException
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec
import org.json.JSONException
import org.json.JSONObject

/** Try a step on the PC's own screen: docs/phone-format.md, "The screen of the PC". */

private fun hmac(key: ByteArray, data: ByteArray): ByteArray =
    Mac.getInstance("HmacSHA256").run {
        init(SecretKeySpec(key, "HmacSHA256"))
        doFinal(data)
    }

/**
 * The link for the VNC app, out of `screen.secret`. Host, port and password are only in there, so nobody can point the
 * phone at another PC. Null: another key, somebody changed it, or its time is over.
 */
fun vncLink(key: String, secret: String, now: OffsetDateTime): String? = try {
    val data = Base64.getDecoder().decode(secret)
    // HKDF-SHA256 with no salt, one block.
    val aes = hmac(hmac(ByteArray(32), key.toByteArray()), "sprint-hub screen v1".toByteArray() + 1.toByte())
    val cipher = Cipher.getInstance("AES/GCM/NoPadding")
    cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(aes, "AES"), GCMParameterSpec(128, data, 0, 12))
    val what = JSONObject(String(cipher.doFinal(data, 12, data.size - 12)))
    fun part(name: String) = URLEncoder.encode(what.getString(name), "UTF-8")
    "vnc://${what.getString("host")}:${what.getInt("port")}?VncUsername=${part("user")}&VncPassword=${part("password")}&ConnectionName=laptop"
        .takeIf { OffsetDateTime.parse(what.getString("until")).isAfter(now) }
} catch (_: GeneralSecurityException) {
    null
} catch (_: IllegalArgumentException) {
    null // not Base64, or too short
} catch (_: JSONException) {
    null
} catch (_: DateTimeParseException) {
    null
}
