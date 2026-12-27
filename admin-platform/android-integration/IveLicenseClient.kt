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
class LicenseHttpException(val status: Int) : IOException("Licensing HTTP " + status)

/** Integration module: call network methods off the UI thread. No playback changes. */
class IveLicenseClient(context: Context, private val base: String, private val product: String, private val enrollmentTokenProvider: (() -> String)? = null, private val checkoutOrigin: String = base) {
    private val appContext = context.applicationContext
    private val prefs = context.getSharedPreferences("ive_license_v1", Context.MODE_PRIVATE)
    private val alias = "ive_license_device_v1"
    init {
        val url = URL(base)
        require(url.protocol == "https" && url.userInfo == null && url.host.isNotBlank())
        require(IveActivationContract.validProduct(product))
        // The authenticated device API and public checkout may use separate HTTPS hosts.
        // Reject invalid origins before any registration or ticket request.
        require(IveActivationContract.validOrigin(checkoutOrigin)) { "Invalid checkout origin" }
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
    /**
     * Homologation-only correlation hint. ANDROID_ID is not a credential,
     * proof of device ownership, or permission to restore a license.
     * Return only an app-scoped digest; never transmit or log the raw ID.
     */
    fun persistentDeviceHint(): String? {
        check((BuildConfig.DEBUG || (base == "https://iveplay-painel-homologacao.onrender.com" && base == BuildConfig.LICENSE_PILOT_URL)) && product == "pro")
        if (android.os.Build.VERSION.SDK_INT < 26) return null
        val androidId = android.provider.Settings.Secure.getString(
            appContext.contentResolver, android.provider.Settings.Secure.ANDROID_ID
        )?.lowercase(java.util.Locale.ROOT) ?: return null
        if (!androidId.matches(Regex("[0-9a-f]{16}")) || androidId == "0000000000000000" || androidId == "9774d56d682e549c") return null
        return java.security.MessageDigest.getInstance("SHA-256")
            .digest(("iveplay:device-hint:v1:" + product + ":" + androidId).toByteArray(Charsets.US_ASCII))
            .joinToString("") { "%02x".format(it.toInt() and 255) }
    }

    /** Debug enrollment fingerprint; never expose the underlying device secret. */
    fun enrollmentFingerprint(): String {
        check(BuildConfig.DEBUG && product == "pro")
        return java.security.MessageDigest.getInstance("SHA-256")
            .digest(deviceKey().toByteArray(Charsets.US_ASCII))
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
            // A quota denial is not a transient transport error: do not retry it immediately.
            if (status == 429) throw LicenseHttpException(429)
            if (status in listOf(408, 502, 503, 504)) throw LicenseUnavailableException()
            if (status !in 200..299) throw LicenseHttpException(status)
            return JSONObject(connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() })
        } finally { connection.disconnect() }
    }
    @Synchronized fun register(): JSONObject {
        check(!prefs.getBoolean("seller_recovery_pending_v1", false)) { "Recovery pending" }
        val config = portalConfig()
        val payload = JSONObject().put("app",product).put("device_key",deviceKey())
        if (config.optBoolean("registration_only_enabled", false)) {
            val hint = persistentDeviceHint() ?: throw LicenseUnavailableException()
            payload.put("device_hint", hint)
        }
        val token = if (config.optBoolean("app_check_registration_required", false)) {
            val provider = enrollmentTokenProvider ?: throw LicenseUnavailableException()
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
    /** Read-only lookup of the existing scoped installation, never enrolls a device. */
    @Synchronized fun resolvePrivatePilotIdentity(): Boolean {
        if (product != "pro" || !prefs.contains("secret")) return false
        if (!portalConfig().optBoolean("private_identity_enabled", false)) return false
        val result = try { call("/api/device/private-identity") }
            catch (e: LicenseHttpException) {
                if (e.status in listOf(400,403,404)) return false
                throw e
            }
        val ident = result.getString("id")
        val mac = result.getString("mac")
        require(ident.matches(Regex("[a-f0-9]{32}")))
        require(mac.matches(Regex("02(?::[0-9A-F]{2}){5}")))
        val state = call("/api/device/" + ident)
        check(state.getString("mac") == mac && state.getString("app") == product)
        check(prefs.getString("id",null)?.let { it == ident } ?: true)
        check(prefs.getString("mac",null)?.let { it == mac } ?: true)
        check(prefs.edit().putString("id",ident).putString("mac",mac).commit())
        return true
    }
    /** Inspect locally without registering a replacement installation. */
    fun hasLocalIdentity(): Boolean = prefs.getString("id",null)?.matches(Regex("[a-f0-9]{32}")) == true
    /** Public capability query is independent of device registration. */
    fun recoveryAvailable(): Boolean = portalConfig().optBoolean("customer_recovery_enabled",false)

    /** Explicitly advertised isolated recovery preview. Never registers a
     * replacement installation or starts a trial as a side effect. */
    @Synchronized fun requestSellerRecoveryPreview(sellerId: String): JSONObject {
        require(sellerId.matches(Regex("[A-Za-z0-9_-]{1,128}")))
        val ident = prefs.getString("id", null)
            ?.takeIf { it.matches(Regex("[a-f0-9]{32}")) }
            ?: throw IllegalStateException("Existing temporary installation required")
        if (!portalConfig().optBoolean("seller_recovery_preview_enabled", false))
            throw IllegalStateException("Seller recovery preview unavailable")
        // Persist before sending: a lost HTTP response may still mean the request exists.
        check(prefs.edit().putBoolean("seller_recovery_pending_v1", true).commit())
        return call("/api/device/" + ident + "/recovery-request-preview",
            "POST", JSONObject().put("seller_id", sellerId))
    }

    private fun id(): String = prefs.getString("id",null)?.takeIf { it.matches(Regex("[a-f0-9]{32}")) }
        ?: if (prefs.getBoolean("seller_recovery_pending_v1", false)) throw LicenseUnavailableException()
        else register().getString("id")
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
    @Synchronized fun status(): JSONObject {
        val privateState = try {
            privateStatus()
        } catch (e: LicenseHttpException) {
            if (!ProLicenseRoute.retryCommercial(e.status, hasLocalIdentity())) throw e
            null
        }
        val sandbox = privateState?.optBoolean("homologation_only", false) == true
        if (privateState != null && !ProLicenseRoute.needsCommercial(
                privateState.getBoolean("active"), privateState.getBoolean("blocked"),
                privateState.optBoolean("recovery_pending", false),
                privateState.optString("license_kind"), sandbox)) return privateState

        if (prefs.getBoolean("seller_recovery_pending_v1", false)) throw LicenseUnavailableException()
        val installation = prefs.getString("id", null)?.takeIf { it.matches(Regex("[a-f0-9]{32}")) }
            ?: throw LicenseUnavailableException()
        val priorPurchase = prefs.getString("commercial_paid_id", null) == installation
        privateState?.remove("commercial_checkout_ready")
        val commercial = try {
            verifiedState(call("/api/commercial/mac/device-status", "POST",
                JSONObject().put("installation_id", installation)))
        } catch (e: LicenseHttpException) {
            // An unlinked pilot can retain its inactive state and registration options.
            if (privateState != null && !sandbox && e.status == 409) return privateState
            throw e
        }
        check(!commercial.optBoolean("homologation_only", false))
        if (privateState != null && ProLicenseRoute.keepTestAccess(sandbox, priorPurchase,
                commercial.getString("license_kind"), commercial.getBoolean("active"),
                commercial.getBoolean("blocked"), commercial.optBoolean("recovery_pending", false),
                commercial.has("expires_at") && commercial.isNull("expires_at"))) {
            return privateState.put("commercial_checkout_ready", true)
        }
        if (commercial.getBoolean("active")) {
            check(ProLicenseRoute.validPaid(commercial.getString("license_kind"),
                commercial.getBoolean("blocked"), commercial.optBoolean("recovery_pending", false),
                commercial.getLong("expires_at"), commercial.getLong("server_time")))
        }
        if (commercial.optString("license_kind") == "paid" && !priorPurchase) {
            check(prefs.edit().putString("commercial_paid_id", installation).commit())
        }
        return commercial
    }

    private fun privateStatus(): JSONObject {
        val currentId = id()
        try {
            return verifiedState(call("/api/device/" + currentId))
        } catch (e: LicenseHttpException) {
            // Only an authenticated, server-approved recovery may replace the
            // locally stored identity. Network and quota failures never do so.
            if (e.status != 400 && e.status != 404) throw e
            val recovered = try { call("/api/device/" + currentId + "/recovery-identity") }
                catch (_: LicenseHttpException) { throw e }
            val originalId = recovered.getString("id")
            val originalMac = recovered.getString("mac")
            require(originalId.matches(Regex("[a-f0-9]{32}")) && originalId != currentId)
            require(originalMac.matches(Regex("02(?::[0-9A-F]{2}){5}")))
            require(recovered.getString("app") == product)
            val state = call("/api/device/" + originalId)
            check(state.getString("mac") == originalMac && state.getString("app") == product)
            check(prefs.edit().putString("id",originalId).putString("mac",originalMac).remove("seller_recovery_pending_v1").commit())
            return verifiedState(state)
        }
    }
    /** Explicit customer action; never log or persist the recovery code. */
    @Synchronized fun issueRecoveryCode(): String {
        val code = call("/api/device/" + id() + "/recovery-code", "POST").getString("recovery_code")
        require(code.matches(Regex("[A-Za-z0-9_-]{43}")))
        return code
    }

    /** Recover before registration. Verify the original MAC and server status
     * before replacing any local identity. A lost response can be retried
     * explicitly with the same secret and installation key.
     */
    @Synchronized fun recoverLicense(mac: String, code: String): JSONObject {
        val expectedMac = mac.trim().uppercase(java.util.Locale.ROOT)
        require(expectedMac.matches(Regex("02(?::[0-9A-F]{2}){5}")))
        require(code.matches(Regex("[A-Za-z0-9_-]{43}")))
        val result = call("/api/device/recover", "POST",
            JSONObject().put("app",product).put("mac",expectedMac).put("recovery_code",code))
        val originalId = result.getString("id")
        require(originalId.matches(Regex("[a-f0-9]{32}")))
        check(result.getString("mac") == expectedMac && result.getString("app") == product)
        val state = call("/api/device/" + originalId)
        check(state.getString("mac") == expectedMac && state.getString("app") == product)
        check(prefs.edit().putString("id",originalId).putString("mac",expectedMac).commit())
        return verifiedState(state)
    }
    @Synchronized fun startTrial(): JSONObject {
        check(!prefs.getBoolean("seller_recovery_pending_v1", false)) { "Recovery pending" }
        return verifiedState(call("/api/device/" + id() + "/trial","POST"))
    }
    fun claimCode(): JSONObject = call("/api/device/" + id() + "/claim-code","POST")
    /** Restricted diagnostic: never registers a device or changes a license. */
    fun verifyAppCheckProbe(): Boolean {
        check(BuildConfig.DEBUG && product == "pro" && hasLocalIdentity())
        val hint = persistentDeviceHint()
        // Successful diagnostic is remembered for this installation only.
        // It never authorizes playback or replaces a fresh license check.
        if (hint != null && prefs.getString("diagnostic_hint_v1", null) == hint) return true
        val provider = enrollmentTokenProvider ?: throw LicenseUnavailableException()
        val token = provider()
        val payload = hint?.let { JSONObject().put("device_hint", it) }
        val result = call("/api/device/app-check-probe", "POST", data = payload, authenticated = true, enrollmentToken = token)
        val verified = result.optBoolean("ok", false) && result.optString("mode") == "app-check-probe" &&
            (hint == null || result.optString("device_hint") == hint)
        if (verified && hint != null) prefs.edit().putString("diagnostic_hint_v1", hint).apply()
        return verified
    }

    // Display cache only: never used as proof of activation or playback permission.
    fun cachedDisplayMac(): String? = if (hasLocalIdentity())
        prefs.getString("mac", null)?.takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
        else null
    fun cachedDisplayPortal(): String? = if (cachedDisplayMac() != null)
        prefs.getString("display_portal_v1", null)?.takeIf { it == "https://iveplay-activation-homologacao.onrender.com/activation-preview" }
        else null

    /** Authenticated, short-lived checkout URL bound to this installation. Never use a visual preview. */
    fun activationCheckoutUrl(commercialOnly: Boolean = false): String {
        // Ticket issuance must never implicitly register or replace an installation.
        if (prefs.getBoolean("seller_recovery_pending_v1", false)) throw LicenseUnavailableException()
        val installationId = prefs.getString("id", null)?.takeIf { it.matches(Regex("[a-f0-9]{32}")) }
            ?: throw LicenseUnavailableException()
        val response = try {
            call("/api/commercial/mac/ticket", "POST", JSONObject().put("installation_id", installationId))
        } catch (e: LicenseHttpException) {
            // Legacy licensing servers may not expose the commercial route yet.
            if (commercialOnly || e.status != 404) throw e
            call("/api/device/" + installationId + "/activation-ticket", "POST", JSONObject())
        }
        val path = response.getString("portal_path")
        if (commercialOnly) check(path.startsWith("/commercial-activation#"))
        return IveActivationContract.checkoutUrl(checkoutOrigin, path)
    }

    fun portalConfig(): JSONObject {
        val config = call("/api/device/portal-config",authenticated=false)
        val url = config.optString("portal_url")
        if (url == "https://iveplay-activation-homologacao.onrender.com/activation-preview")
            prefs.edit().putString("display_portal_v1", url).apply()
        else prefs.edit().remove("display_portal_v1").apply()
        return config
    }
}
