package com.ive.play

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.net.URL
import javax.net.ssl.HttpsURLConnection
import java.security.KeyStore
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Integration module: call network methods off the UI thread. No playback changes. */
class IveLicenseClient(context: Context, private val base: String, private val product: String) {
    private val prefs = context.getSharedPreferences("ive_license_v1", Context.MODE_PRIVATE)
    private val alias = "ive_license_device_v1"
    init {
        val url = URL(base)
        require(url.protocol == "https" && url.userInfo == null && url.host.isNotBlank())
        require(product in setOf("original", "premium", "pro", "ultra_hd"))
    }
    private fun key(): SecretKey {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
            generateKey()
        }
    }
    @Synchronized private fun deviceKey(): String {
        prefs.getString("secret", null)?.let {
            val raw = Base64.decode(it, Base64.NO_WRAP)
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, raw.copyOfRange(0,12)))
            return c.doFinal(raw.copyOfRange(12,raw.size)).toString(Charsets.UTF_8)
        }
        val bytes = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val secret = bytes.joinToString("") { "%02x".format(it.toInt() and 255) }
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, key())
        check(prefs.edit().putString("secret",Base64.encodeToString(c.iv+c.doFinal(secret.toByteArray()),Base64.NO_WRAP)).commit())
        return secret
    }
    private fun call(path: String, method: String = "GET", data: JSONObject? = null, authenticated: Boolean = true): JSONObject {
        val connection = URL(base.trimEnd('/') + path).openConnection() as HttpsURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 10000
            connection.readTimeout = 10000
            connection.requestMethod = method
            connection.setRequestProperty("Accept","application/json")
            if (authenticated) connection.setRequestProperty("Authorization","Bearer " + deviceKey())
            if (data != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type","application/json")
                connection.outputStream.use { it.write(data.toString().toByteArray(Charsets.UTF_8)) }
            }
            val status = connection.responseCode
            check(status in 200..299) { "Licensing HTTP " + status }
            return JSONObject(connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() })
        } finally { connection.disconnect() }
    }
    @Synchronized fun register(): JSONObject {
        val result = call("/api/device/register","POST",JSONObject().put("app",product).put("device_key",deviceKey()),false)
        val id = result.getString("id")
        require(id.matches(Regex("[a-f0-9]{32}")))
        check(prefs.edit().putString("id",id).putString("mac",result.getString("mac")).commit())
        return result
    }
    private fun id(): String = prefs.getString("id",null)?.takeIf { it.matches(Regex("[a-f0-9]{32}")) } ?: register().getString("id")
    fun status(): JSONObject = call("/api/device/" + id())
    fun startTrial(): JSONObject = call("/api/device/" + id() + "/trial","POST")
    fun claimCode(): JSONObject = call("/api/device/" + id() + "/claim-code","POST")
    fun portalConfig(): JSONObject = call("/api/config",authenticated=false)
}
