package com.ive.play

import android.app.Activity
import android.widget.Toast
import java.util.concurrent.Executors

/** Single controller per entry screen. Close when leaving the screen.
 * No implicit activation, no automatic playback authorization on failures.
 */
class IveActivationController(
    private val activity: Activity,
    private val client: IveLicenseClient,
    accent: Int,
    private val onVerifiedAccess: (Boolean, Long, Boolean, Boolean) -> Unit
) : AutoCloseable {
    private val worker = Executors.newSingleThreadExecutor()
    private var closed = false
    private var busy = false
    private var mac: String? = null
    private var address: String? = null
    private var pairingAllowed = false
    private var recoveryAllowed = false
    val panel = IveActivationPanel(activity, accent,
        onRefresh = { refresh() },
        onTrial = { submit(true) },
        onPair = { requestPairing() },
        onPortal = { requestCommercialPortal() }, onRecovery = { promptRecovery() }, onSaveRecovery = { saveRecoveryCode() })

    private var appCheckProbeAttempted = false
    private var expiryNoticeShown = false
    private var pendingEntry: (() -> Unit)? = null
    private var awaitingPortalReturn = false
    private var refreshPendingAfterReturn = false
    /** Only the browser opened by this controller may trigger an automatic recheck. */
    fun refreshAfterPortalReturn() {
        if (closed || !awaitingPortalReturn) return
        awaitingPortalReturn = false
        if (busy) refreshPendingAfterReturn = true else refresh()
    }
    fun openAfterVerification(onAllowed: () -> Unit) {
        if (closed) return
        pendingEntry = onAllowed
        if (!busy) submit(false)
    }
    private val streamOrders = IveStreamOrders(activity, client, panel)
    fun onStreamReady(hasList: () -> Boolean, callback: (Array<String>, Long, Boolean) -> Unit) {
        streamOrders.hasList = hasList
        streamOrders.receive = callback
    }
    var resumeSaved: ((String, Long) -> Unit)? = null
    fun onStreamFocus() = streamOrders.onFocus()
    fun resumeStream() = streamOrders.resume()

    private var qrDialog: android.app.AlertDialog? = null
    private var paidUntil = 0L

    private fun showMacQr(link: String, started: Long) {
        val expected = mac ?: return
        val previousExpiry = paidUntil
        qrDialog?.dismiss()
        qrDialog = IveMacLinks.show(activity, link, started, { awaitingPortalReturn = true }, { refresh() }) { done ->
            if (closed || busy || mac != expected) {
                done(null)
            } else {
                // Observe only. Never request a second ticket or authorize playback here.
                worker.execute {
                    val paid = try {
                        val status = client.status()
                        val now = status.getLong("server_time")
                        status.getString("mac") == expected &&
                            status.getBoolean("active") && !status.getBoolean("blocked") &&
                            !status.optBoolean("recovery_pending", false) &&
                            !status.optBoolean("homologation_only", false) &&
                            status.getString("license_kind") == "paid" &&
                            now > 0 && status.getLong("expires_at") > maxOf(now, previousExpiry)
                    } catch (_: Exception) { null }
                    activity.runOnUiThread {
                        if (!closed && !activity.isFinishing && !activity.isDestroyed) {
                            done(if (busy || mac != expected) null else paid)
                        }
                    }
                }
            }
        }
    }

    fun refresh() = submit(false)

    private fun promptRecovery() {
        if (closed || busy || !recoveryAllowed) return
        val fields = android.widget.LinearLayout(activity).apply {
            orientation = android.widget.LinearLayout.VERTICAL
            setPadding(24, 12, 24, 12)
        }
        val originalMac = android.widget.EditText(activity).apply {
            hint = "MAC original"
            isSingleLine = true
            inputType = android.text.InputType.TYPE_CLASS_TEXT
        }
        val code = android.widget.EditText(activity).apply {
            hint = "Código secreto de recuperação"
            isSingleLine = true
            inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD
        }
        fields.addView(originalMac)
        fields.addView(code)
        val dialog = android.app.AlertDialog.Builder(activity)
            .setTitle("Recuperar minha licença")
            .setMessage("Informe o MAC original e o código guardado anteriormente. A recuperação não reinicia o teste.")
            .setView(fields)
            .setPositiveButton("Recuperar", null)
            .setNegativeButton("Voltar", null).create()
        dialog.setOnShowListener {
            dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                val m = originalMac.text.toString().trim().uppercase(java.util.Locale.ROOT)
                val k = code.text.toString().trim()
                if (!m.matches(Regex("02(?::[0-9A-F]{2}){5}")) || !k.matches(Regex("[A-Za-z0-9_-]{43}"))) {
                    code.error = "Confira o MAC e o código"
                } else {
                    code.text.clear()
                    dialog.dismiss()
                    recover(m,k)
                }
            }
        }
        dialog.show()
    }
    private fun recover(originalMac: String, code: String) {
        if (closed || busy) return
        busy = true
        pendingEntry = null
        onVerifiedAccess(false,0L,false,false)
        panel.enablePairing(false)
        panel.render(mac,"Recuperando licença...",address,false,true)
        worker.execute {
            val ok = try { client.recoverLicense(originalMac,code); true } catch (_: Exception) { false }
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                Toast.makeText(activity,if (ok) "Identificação recuperada. Verificando licença." else "Recuperação indisponível. Confira os dados ou procure seu revendedor.",Toast.LENGTH_LONG).show()
                if (ok || client.hasLocalIdentity()) {
                    submit(false)
                } else {
                    // An unsuccessful recovery must not consume the opportunity
                    // to retry by registering a fresh identity automatically.
                    panel.render(null,"Recuperação indisponível. Tente novamente ou consulte a ativação para novo cadastro.",null,false,false)
                    panel.enableRecovery(false,false)
                }
            }
        }
    }
    private fun saveRecoveryCode() {
        if (closed || busy || mac == null || !recoveryAllowed) return
        android.app.AlertDialog.Builder(activity)
            .setTitle("Gerar código de recuperação")
            .setMessage("Guarde o MAC e o novo código em local seguro, fora do aplicativo. O código anterior será invalidado. Não compartilhe com terceiros.")
            .setNegativeButton("Voltar",null)
            .setPositiveButton("Gerar") { _, _ -> issueRecoveryCode() }.show()
    }
    private fun issueRecoveryCode() {
        if (closed || busy || mac == null || !recoveryAllowed) return
        busy = true
        panel.enablePairing(false)
        panel.render(mac,"Gerando código de recuperação...",address,false,true)
        worker.execute {
            val code = try { client.issueRecoveryCode() } catch (_: Exception) { null }
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                if (code != null) {
                    val dialog = android.app.AlertDialog.Builder(activity)
                        .setTitle("Guarde seu código de recuperação")
                        .setMessage("MAC: " + mac + "\nCódigo: " + code + "\nGuarde fora do aplicativo em local seguro.")
                        .setPositiveButton("Fechar",null).create()
                    dialog.window?.addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)
                    dialog.show()
                } else Toast.makeText(activity,"Código indisponível neste servidor.",Toast.LENGTH_LONG).show()
                submit(false)
            }
        }
    }

    private fun requestCommercialPortal() {
        if (closed || busy || mac == null || address != IveMacLinks.PORTAL) return
        busy = true
        Toast.makeText(activity, "Gerando acesso para ativar o MAC…", Toast.LENGTH_SHORT).show()
        worker.execute {
            val started = android.os.SystemClock.elapsedRealtime()
            val link = try { client.activationCheckoutUrl(commercialOnly = true) } catch (_: Exception) { null }
            activity.runOnUiThread {
                busy = false
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                if (link == null) IveMacLinks.unavailable(activity)
                else showMacQr(link, started)
            }
        }
    }

    private fun requestPairing() {
        if (closed || busy || !pairingAllowed) return
        busy = true
        panel.enablePairing(false)
        panel.render(mac,"Solicitando código de vinculação...",address,false,true)
        worker.execute {
            val started = android.os.SystemClock.elapsedRealtime()
            var code: String? = null
            try {
                val result = client.claimCode()
                val value = result.getString("claim_code")
                if (value.matches(Regex("[A-Za-z0-9_-]{24}")) && result.getLong("expires_at") > 0L &&
                    android.os.SystemClock.elapsedRealtime() - started < 30000L) code = value
            } catch (_: Exception) { /* No code on failure. */ }
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                pairingAllowed = false
                panel.render(mac,"Consulte a ativação para atualizar o estado.",address,false,false)
                if (pendingEntry != null) { submit(false) }
                if (code != null) {
                    android.app.AlertDialog.Builder(activity)
                        .setTitle("Código de vinculação")
                        .setMessage("MAC: " + mac + "\nCódigo: " + code + "\nEntregue apenas ao seu revendedor de confiança. Válido por até 10 minutos.")
                        .setPositiveButton("Fechar",null).show()
                } else Toast.makeText(activity,"Código indisponível. Consulte seu revendedor.",Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun showPilotIdentification(enrollmentId: String?) {
        if (!BuildConfig.DEBUG || enrollmentId == null || closed || activity.isFinishing || activity.isDestroyed) return
        val persistentHint = try { client.persistentDeviceHint() } catch (_: Exception) { null }
        val diagnostic = "Identificação da instalação (muda após reinstalação):\n" + enrollmentId +
            "\n\nIdentificação persistente do aparelho (somente diagnóstico):\n" +
            (persistentHint ?: "Indisponível neste aparelho")
        android.app.AlertDialog.Builder(activity)
            .setTitle("Identificação de homologação PRO")
            .setMessage(diagnostic)
            .setPositiveButton("Copiar") { _, _ ->
                val clipboard = activity.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
                clipboard.setPrimaryClip(android.content.ClipData.newPlainText("Identificação de homologação", diagnostic))
            }
            .setNegativeButton("Fechar", null).show()
    }

    private fun submit(trial: Boolean) {
        if (closed || busy) return
        busy = true
        pairingAllowed = false
        panel.enablePairing(false)
        onVerifiedAccess(false, 0L, false, false)
        mac = client.cachedDisplayMac() ?: mac
        // Do not reuse a cached preview or expired checkout ticket during refresh.
        address = null
        panel.render(mac, "Consultando ativação...", null, false, true)
        streamOrders.enable(false)
        val entryRequested = pendingEntry != null
        worker.execute {
            var fingerprint: String? = null
            if (BuildConfig.DEBUG) try { fingerprint = client.enrollmentFingerprint() } catch (_: Exception) { }
            var foundMac: String? = null
            var foundAddress: String? = null
            var deadline = 0L
            var allowed = false
            var resumeTime = 0L
            var observedPaidUntil = 0L
            var activeTrial = false
            var trialAvailable = false
            var trialExpired = false
            var paidExpired = false
            var otherExpired = false
            var canRecover = false
            var enrollmentDenied = false
            var message = "Não foi possível verificar a ativação. Consulte novamente."
            try {
                // Reuse configuration only during this refresh, never across license checks.
                var refreshConfig: org.json.JSONObject? = null
                fun configForRefresh(): org.json.JSONObject = refreshConfig ?: client.portalConfig().also { refreshConfig = it }
                // Only a server explicitly allowing new enrollment may bypass recovery-first mode.
                if (!trial && !client.hasLocalIdentity() && configForRefresh().optBoolean("customer_recovery_enabled", false) &&
                    !configForRefresh().optBoolean("automatic_registration_enabled", false) && !client.resolvePrivatePilotIdentity()) {
                    activity.runOnUiThread {
                        if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                        busy = false
                        pendingEntry = null
                        recoveryAllowed = true
                        panel.render(null, "Identificação não reconhecida. Solicite a recuperação ao seu revendedor responsável.", null, false, false)
                        panel.enableRecovery(false, false)
                        showPilotIdentification(fingerprint)
                    }
                    return@execute
                }
                val started = android.os.SystemClock.elapsedRealtime()
                var state = if (trial) client.startTrial() else client.status()
                // Existing eligible installations can start their trial automatically,
                // but only after the server verifies identity and advertises this policy.
                if (!trial && !state.optBoolean("recovery_pending", false) && !state.getBoolean("blocked") && !state.getBoolean("active") &&
                    state.getBoolean("trial_available") && configForRefresh().optBoolean("automatic_app_trial_enabled", false)) {
                    state = client.startTrial()
                }
                foundMac = state.getString("mac").takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
                val blocked = state.getBoolean("blocked")
                if (state.optString("license_kind") == "paid") observedPaidUntil = state.optLong("expires_at", 0L)
                val recoveryPending = state.optBoolean("recovery_pending", false)
                deadline = IveLicensePolicy.deadline(foundMac, state.getBoolean("active"), blocked,
                    if (state.isNull("expires_at")) 0L else state.getLong("expires_at"),
                    state.getLong("server_time"), started,
                    state.optString("app") == "pro" && state.optString("license_kind") == "founder_permanent" &&
                        state.has("expires_at") && state.isNull("expires_at"))
                allowed = !recoveryPending && deadline > android.os.SystemClock.elapsedRealtime()
                trialAvailable = foundMac != null && !blocked && !recoveryPending && !allowed && state.getBoolean("trial_available")
                val expired = foundMac != null && !blocked && !recoveryPending && !state.getBoolean("active") &&
                    !state.isNull("expires_at") && state.getLong("expires_at") <= state.getLong("server_time")
                val sandbox = state.optBoolean("homologation_only", false)
                val kind = state.optString("license_kind", "unknown")
                if (allowed && !state.optBoolean("recovery_pending", false) &&
                    !state.optBoolean("homologation_only", false) &&
                    kind in setOf("paid", "trial", "founder_permanent")) resumeTime = state.getLong("server_time")
                activeTrial = allowed && kind == "trial"
                trialExpired = expired && kind == "trial"
                paidExpired = expired && kind == "paid"
                otherExpired = expired && !trialExpired && !paidExpired
                message = when {
                    blocked -> "Licença bloqueada. Procure seu revendedor."
                    recoveryPending -> "Recuperação pendente. Aguarde a autorização do seu revendedor e consulte novamente."
                    allowed && sandbox -> "Acesso de teste ativo. Licença comercial não ativada."
                    allowed && kind == "trial" -> "Período de teste ativo"
                    allowed -> "Licença ativa"
                    trialExpired -> "Teste do aplicativo encerrado. Ative o aplicativo; sua lista tem validade independente."
                    paidExpired -> "Licença do aplicativo vencida. Renove a licença."
                    otherExpired -> "Licença do aplicativo encerrada. Consulte a ativação."
                    else -> "Ativação necessária"
                }
                // An authorized entry must not wait on optional commercial information.
                if (!(allowed && entryRequested)) try {
                    val config = configForRefresh()
                    if (BuildConfig.DEBUG && !trial && !blocked && foundMac != null &&
                        !appCheckProbeAttempted && config.optBoolean("app_check_probe_enabled", false)) {
                        appCheckProbeAttempted = true
                        val verified = try { client.verifyAppCheckProbe() } catch (_: Exception) { false }
                        activity.runOnUiThread {
                            if (!closed && !activity.isFinishing && !activity.isDestroyed) {
                                Toast.makeText(activity, if (verified) "Diagnóstico Firebase aprovado" else "Diagnóstico Firebase indisponível", Toast.LENGTH_LONG).show()
                            }
                        }
                    }
                    canRecover = !blocked && config.optBoolean("customer_recovery_enabled", false)
                    if (config.optBoolean("registration_only_enabled", false)) {
                        trialAvailable = false
                        canRecover = false
                    }
                }
                catch (_: Exception) { /* Status remains authoritative; portal may be unavailable. */ }
                // Never exchange a preview URL or request a ticket while refreshing status.
                // Registration-only disables pairing and local trials, not the separate commercial route.
                if (foundMac != null && ProLicenseRoute.allowPortalTap(blocked, recoveryPending, kind,
                        allowed && entryRequested, sandbox, state.optBoolean("commercial_checkout_ready", false))) {
                    foundAddress = IveMacLinks.PORTAL
                }
            } catch (_: LicenseUnavailableException) {
                allowed = false
                trialAvailable = false
                message = "Servidor temporariamente indisponível. Consulte novamente."
            } catch (e: LicenseHttpException) {
                allowed = false
                trialAvailable = false
                if (e.status == 403 && !client.hasLocalIdentity()) {
                    enrollmentDenied = true
                    message = if (BuildConfig.DEBUG) "Novo aparelho aguardando autorização de homologação. Consulte novamente após a autorização." else "Cadastro temporariamente indisponível. Consulte seu revendedor."
                }
            } catch (_: Exception) {
                allowed = false
                trialAvailable = false
            }
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                if (refreshPendingAfterReturn) {
                    refreshPendingAfterReturn = false
                    submit(false)
                    return@runOnUiThread
                }
                if (allowed && deadline <= android.os.SystemClock.elapsedRealtime()) {
                    allowed = false
                    message = "Validação expirada. Consulte a ativação novamente."
                }
                mac = foundMac ?: mac
                paidUntil = observedPaidUntil
                address = foundAddress
                panel.render(mac, message, address, trialAvailable, false, trialExpired)
                streamOrders.enable(allowed && foundMac != null)
                pairingAllowed = false
                panel.enablePairing(false)
                recoveryAllowed = false
                panel.enableRecovery(false, false)
                onVerifiedAccess(allowed, deadline, allowed && activeTrial, trialExpired)
                val entry = pendingEntry
                pendingEntry = null
                if (entry != null) {
                    if (allowed) { entry(); return@runOnUiThread }
                    if (!trialExpired && !paidExpired && !otherExpired) Toast.makeText(activity,message,Toast.LENGTH_LONG).show()
                }

                if (allowed && resumeTime > 0L && !streamOrders.hasPendingOrder()) {
                    foundMac?.let { resumeSaved?.invoke(it, resumeTime) }
                }
                // Only verified server status can trigger this notice, never a network failure.
                if ((trialExpired || paidExpired || otherExpired) && (!expiryNoticeShown || entry != null)) {
                    expiryNoticeShown = true
                    if (trialExpired) panel.showTrialEnded()
                    else panel.showLicenseEnded(paidExpired)
                } else if (allowed) {
                    expiryNoticeShown = false
                }
                if (enrollmentDenied && !allowed && foundMac == null && !client.hasLocalIdentity()) showPilotIdentification(fingerprint)
            }
        }
    }

    override fun close() {
        qrDialog?.dismiss()
        qrDialog = null
        streamOrders.close()
        closed = true
        worker.shutdownNow()
    }
}
