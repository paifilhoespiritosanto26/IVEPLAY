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
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Transport failures are not evidence of an expired or blocked license. */
class LicenseUnavailableException : IOException("Licensing service temporarily unavailable")
class LicenseHttpException(val status: Int, val operation: String = "unknown") : IOException("Licensing HTTP " + status + " at " + operation)

/** Integration module: call network methods off the UI thread. No playback changes. */
class IveLicenseClient(context: Context, private val base: String, private val product: String, private val enrollmentTokenProvider: (() -> String)? = null) {
    private val appContext = context.applicationContext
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
    fun persistentDeviceHint(): String? {
        check((BuildConfig.DEBUG || (base == "https://iveplay-painel-homologacao.onrender.com" && base == BuildConfig.LICENSE_PILOT_URL)))
        if (android.os.Build.VERSION.SDK_INT < 26) return null
        val androidId = android.provider.Settings.Secure.getString(
            appContext.contentResolver, android.provider.Settings.Secure.ANDROID_ID
        )?.lowercase(java.util.Locale.ROOT) ?: return null
        if (!androidId.matches(Regex("[0-9a-f]{16}")) || androidId == "0000000000000000" || androidId == "9774d56d682e549c") return null
        return java.security.MessageDigest.getInstance("SHA-256")
            .digest(("iveplay:device-hint:v1:" + product + ":" + androidId).toByteArray(Charsets.US_ASCII))
            .joinToString("") { "%02x".format(it.toInt() and 255) }
    }

    private fun call(path: String, method: String = "GET", data: JSONObject? = null, authenticated: Boolean = true, enrollmentToken: String? = null): JSONObject {
        check(Looper.myLooper() != Looper.getMainLooper()) { "Licensing must run off the UI thread" }
        // Retry only read-only requests; never replay trial or pairing mutations.
        val attempts = if (method == "GET") 3 else 1
        for (attempt in 0 until attempts) {
            try {
                return callOnce(path, method, data, authenticated, enrollmentToken)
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
    /** Safe endpoint category for troubleshooting: never include device IDs or credentials. */
    private fun diagnosticOperation(path: String): String = when {
        path == "/api/device/register" -> "registro"
        path == "/api/device/portal-config" -> "configuracao_portal"
        path.matches(Regex("/api/device/[a-f0-9]{32}")) -> "consulta_licenca"
        path.endsWith("/trial") -> "teste"
        path.endsWith("/claim-code") -> "vinculacao"
        path == "/api/commercial/mac/device-status" -> "consulta_comercial"
        path == "/api/commercial/mac/ticket" -> "ticket_comercial"
        path.endsWith("/streaming-offer") || path.endsWith("/iptv-offer") -> "oferta"
        else -> "operacao"
    }

    private fun callOnce(path: String, method: String, data: JSONObject?, authenticated: Boolean, enrollmentToken: String?): JSONObject {
        val connection = URL(base.trimEnd('/') + path).openConnection() as HttpsURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 10000
            connection.readTimeout = if (path == "/api/streaming/mobile") 30000 else 10000
            connection.requestMethod = method
            connection.setRequestProperty("Accept","application/json")
            if (enrollmentToken != null) connection.setRequestProperty("X-Firebase-AppCheck", enrollmentToken)
            if (authenticated) connection.setRequestProperty("Authorization","Bearer " + deviceKey())
            if (data != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type","application/json")
                connection.outputStream.use { it.write(data.toString().toByteArray(Charsets.UTF_8)) }
            }
            val status = connection.responseCode
            // Same quota handling as the approved PRO: no immediate retry after HTTP 429.
            if (status == 429) throw LicenseHttpException(429, diagnosticOperation(path))
            if (status in listOf(408, 502, 503, 504)) throw LicenseUnavailableException()
            if (status !in 200..299) throw LicenseHttpException(status, diagnosticOperation(path))
            return JSONObject(connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() })
        } finally { connection.disconnect() }
    }
    @Synchronized fun register(): JSONObject {
        val config = portalConfig()
        val payload = JSONObject().put("app",product).put("device_key",deviceKey())
        if (config.optBoolean("registration_only_enabled", false)) {
            val hint = persistentDeviceHint() ?: throw EnrollmentDiagnosticException("IDENTIFICADOR_INDISPONIVEL")
            payload.put("device_hint", hint)
        }
        val token = if (config.optBoolean("app_check_registration_required", false)) {
            val provider = enrollmentTokenProvider ?: throw EnrollmentDiagnosticException("PROVEDOR_INDISPONIVEL")
            val value = provider()
            if (value.length !in 1..4096 || !value.matches(Regex("[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+"))) throw LicenseUnavailableException()
            value
        } else null
        val result = call("/api/device/register","POST",payload,false,token)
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
    fun mobileStream(kind: String, submit: Boolean, email: String?, confirmedHours: Int? = null): JSONObject {
        val installation = checkNotNull(prefs.getString("id", null))
        val mac = checkNotNull(prefs.getString("mac", null))
        val data = JSONObject().put("id", installation).put("mac", mac).put("app", product)
            .put("kind", kind).put("action", if (submit) "request" else "status")
        data.put("flow", "auto1")
        if (kind == "trial") data.put("trial_hours", IveStreamDelivery.trialHoursParam(submit, confirmedHours))
        if (submit) data.put("public", StreamMailbox.publicKey())
        if (submit && kind == "calendar") data.put("email", checkNotNull(email))
        val result = call("/api/streaming/mobile", "POST", data)
        check(result.getString("app") == product && result.getString("mac") == mac &&
            result.getString("kind") == kind && result.getInt("cents") == (if (kind == "trial") 0 else 2500))
        return result
    }

    fun streamingOffer(): JSONObject {
        val path = "/api/device/" + id()
        return try { call(path + "/streaming-offer") }
        catch (e: LicenseHttpException) {
            if (e.status != 404) throw e
            call(path + "/iptv-offer") // Compatibility with older panel deployments.
        }
    }
    private fun verifiedState(result: JSONObject): JSONObject {
        val expectedMac = prefs.getString("mac", null)
        check(expectedMac != null && result.getString("mac") == expectedMac) {
            "License response MAC mismatch"
        }
        check(result.getString("app") == product) {
            "License response application mismatch"
        }
        return result
    }
    /** A previously issued server identity is never replaced locally. */
    fun cachedMac(): String? {
        val ident = prefs.getString("id", null) ?: return null
        if (!ident.matches(Regex("[a-f0-9]{32}"))) return null
        return prefs.getString("mac", null)?.takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
    }
    fun status(): JSONObject = verifiedState(call("/api/device/" + id()))
    @Synchronized fun activationStatus(): JSONObject {
        // Registration errors must not retry registration through the commercial fallback.
        val installation = id()
        val local = try {
            verifiedState(call("/api/device/" + installation))
        } catch (e: LicenseHttpException) {
            if (e.operation != "consulta_licenca" || e.status !in listOf(400,409)) throw e
            null
        }
        if (local != null) {
            if (local.optBoolean("recovery_pending", false)) throw LicenseUnavailableException()
            if (!UltraRoute.consult(local.getBoolean("active"),local.getBoolean("blocked"),
                    local.optBoolean("homologation_only",false),local.optString("license_kind"))) return local
        }
        val state = commercialDeviceStatus()
        check(!state.optBoolean("homologation_only",false) && !state.optBoolean("recovery_pending",false))
        if (state.getBoolean("active")) {
            check(UltraRoute.paid(state.getString("license_kind"),state.getBoolean("blocked"),
                state.getLong("expires_at"),state.getLong("server_time")))
        }
        return state
    }
    fun startTrial(): JSONObject = verifiedState(call("/api/device/" + id() + "/trial","POST"))
    fun claimCode(): JSONObject = call("/api/device/" + id() + "/claim-code","POST")
    /** Commercial checkout uses the same installation ID and device secret; never creates another MAC. */
    fun commercialTicket(): JSONObject {
        val result = call("/api/commercial/mac/ticket", "POST",
            JSONObject().put("installation_id", id()))
        val ticket = result.getString("ticket")
        val portalPath = result.getString("portal_path")
        require(ticket.matches(Regex("[A-Za-z0-9_-]{43}")))
        require(portalPath == "/commercial-activation#" + ticket)
        require(result.getLong("expires_at") > 0L)
        return result
    }
    fun commercialDeviceStatus(): JSONObject = verifiedState(call("/api/commercial/mac/device-status",
        "POST", JSONObject().put("installation_id", id())))
    fun portalConfig(): JSONObject = call("/api/device/portal-config",authenticated=false)
}
