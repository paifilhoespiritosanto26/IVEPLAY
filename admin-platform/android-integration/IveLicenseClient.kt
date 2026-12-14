package com.ive.play

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.net.URL
import java.io.IOException
import java.net.SocketTimeoutException
import java.net.ConnectException
import java.net.UnknownHostException
import android.os.Looper
import javax.net.ssl.HttpsURLConnection
import java.security.KeyStore
import java.security.SecureRandom
import java.security.MessageDigest
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Transport failures are not evidence of an expired or blocked license. */
class LicenseUnavailableException : IOException("Licensing service temporarily unavailable")
class LicenseHttpException(val status: Int) : IOException("Licensing HTTP " + status)

/** Integration module: call network methods off the UI thread. No playback changes. */
class IveLicenseClient(context: Context, private val base: String, private val product: String, private val registrationAppCheckToken: (() -> String)? = null, val commercialMode: Boolean = false) {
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
        // Never silently replace an established installation identity.
        check(!prefs.contains("id") && !prefs.contains("mac")) {
            "Stored licensing identity needs recovery"
        }
        val bytes = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val secret = bytes.joinToString("") { "%02x".format(it.toInt() and 255) }
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.ENCRYPT_MODE, key())
        check(prefs.edit().putString("secret",Base64.encodeToString(c.iv+c.doFinal(secret.toByteArray()),Base64.NO_WRAP)).commit())
        return secret
    }
    private fun call(path: String, method: String = "GET", data: JSONObject? = null, authenticated: Boolean = true, appCheckToken: String? = null): JSONObject {
        check(Looper.myLooper() != Looper.getMainLooper()) { "Licensing must run off the UI thread" }
        // Retry only read-only requests; never replay trial or pairing mutations.
        val attempts = if (method == "GET") 3 else 1
        for (attempt in 0 until attempts) {
            try {
                return callOnce(path, method, data, authenticated, appCheckToken)
            } catch (e: IOException) {
                val temporary = e is LicenseUnavailableException || e is SocketTimeoutException ||
                    e is ConnectException || e is UnknownHostException
                if (!temporary) throw e
                if (attempt == attempts - 1) throw LicenseUnavailableException()
                Thread.sleep(if (attempt == 0) 2000L else 5000L)
            }
        }
        throw LicenseUnavailableException()
    }
    private fun callOnce(path: String, method: String, data: JSONObject?, authenticated: Boolean, appCheckToken: String?): JSONObject {
        val connection = URL(base.trimEnd('/') + path).openConnection() as HttpsURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 10000
            connection.readTimeout = 10000
            connection.requestMethod = method
            connection.setRequestProperty("Accept","application/json")
            if (appCheckToken != null) connection.setRequestProperty("X-Firebase-AppCheck", appCheckToken)
            if (authenticated) connection.setRequestProperty("Authorization","Bearer " + deviceKey())
            if (data != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type","application/json")
                connection.outputStream.use { it.write(data.toString().toByteArray(Charsets.UTF_8)) }
            }
            val status = connection.responseCode
            if (status in listOf(408, 429, 502, 503, 504)) throw LicenseUnavailableException()
            if (status !in 200..299) throw LicenseHttpException(status)
            return JSONObject(connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() })
        } finally { connection.disconnect() }
    }
    /** Stable non-secret registration hint; server hashes it for replay restrictions. */
    private fun deviceHint(): String {
        val bytes = MessageDigest.getInstance("SHA-256").digest(("iveplay-registration-v1:" + product + ":" + deviceKey()).toByteArray(Charsets.UTF_8))
        return bytes.joinToString("") { "%02x".format(it.toInt() and 255) }
    }
    @Synchronized fun register(): JSONObject {
        check(!commercialMode) { "Commercial enrollment is not enabled" }
        // Registration tokens are single-use; never retry this POST with a consumed token.
        val token = registrationAppCheckToken?.invoke()?.takeIf { it.length in 1..4096 }
        val result = call("/api/device/register","POST",JSONObject().put("app",product).put("device_key",deviceKey()).put("device_hint",deviceHint()),false, token)
        val id = result.getString("id")
        val mac = result.getString("mac")
        require(id.matches(Regex("[a-f0-9]{32}")))
        require(mac.matches(Regex("02(?::[0-9A-F]{2}){5}")))
        check(prefs.getString("id", null)?.let { it == id } ?: true) {
            "Server returned a different installation identity"
        }
        check(prefs.getString("mac", null)?.let { it == mac } ?: true) {
            "Server returned a different MAC"
        }
        check(prefs.edit().putString("id",id).putString("mac",mac).commit())
        return result
    }
    private fun id(): String = prefs.getString("id",null)?.takeIf { it.matches(Regex("[a-f0-9]{32}")) } ?: register().getString("id")
    fun iptvOffer(): JSONObject {
        check(!commercialMode) { "Commercial list offers are not enabled" }
        return call("/api/device/" + id() + "/streaming-offer")
    }
    // Commercial mode must never register against the old homologation database.
    private fun commercialId(): String = prefs.getString("id",null)
        ?.takeIf { it.matches(Regex("[a-f0-9]{32}")) }
        ?: throw LicenseUnavailableException()
    fun status(): JSONObject {
        if (!commercialMode) return call("/api/device/" + id())
        val result = call("/api/commercial/mac/device-status","POST",
            JSONObject().put("installation_id",commercialId()))
        require(result.getString("app") == product)
        require(result.getString("mac") == prefs.getString("mac",null))
        return result
    }
    fun startTrial(): JSONObject {
        check(!commercialMode) { "Commercial trial is not enabled" }
        return call("/api/device/" + id() + "/trial","POST")
    }
    fun claimCode(): JSONObject {
        check(!commercialMode)
        return call("/api/device/" + id() + "/claim-code","POST")
    }
    /** A short-lived checkout URL bound to this authenticated installation, never to a typed MAC. */
    fun activationCheckoutUrl(): String {
        val response = if (commercialMode)
            call("/api/commercial/mac/ticket","POST",JSONObject().put("installation_id",commercialId()))
        else call("/api/device/" + id() + "/activation-ticket","POST",JSONObject())
        val path = response.getString("portal_path")
        val prefix = if (commercialMode) "/commercial-activation#" else "/activation-checkout#"
        require(Regex("^" + prefix + "[A-Za-z0-9_-]{43}$").matches(path)) {
            "Invalid activation checkout URL"
        }
        return base.trimEnd('/') + path
    }
    fun portalConfig(): JSONObject {
        check(!commercialMode)
        return call("/api/device/portal-config",authenticated=false)
    }
}
