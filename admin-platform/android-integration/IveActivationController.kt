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
    private val onVerifiedAccess: (Boolean, Long) -> Unit
) : AutoCloseable {
    private val worker = Executors.newSingleThreadExecutor()
    private var closed = false
    private var busy = false
    private var mac: String? = null
    private var address: String? = null
    private var returning = false
    fun onHostResume() {
        if (returning) {
            returning = false
            refresh()
        }
    }
    private var pairingAllowed = false
    val panel = IveActivationPanel(activity, accent,
        onRefresh = { refresh() },
        onTrial = { submit(true) },
        onPair = { requestPairing() },
        onPortal = { _ -> requestCommercialPortal() })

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
        qrDialog = IveMacLinks.show(activity, link, started, { returning = true }, { refresh() }) { done ->
            if (closed || busy || mac != expected) {
                done(null)
            } else {
                // Observe only. Never request a second ticket or authorize playback here.
                worker.execute {
                    val paid = try {
                        val status = client.activationStatus()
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

    private fun requestCommercialPortal() {
        if (closed || busy || mac == null || address != IveMacLinks.PORTAL) return
        busy = true
        Toast.makeText(activity, "Gerando acesso para ativar o MAC…", Toast.LENGTH_SHORT).show()
        worker.execute {
            val started = android.os.SystemClock.elapsedRealtime()
            val link = try { IveMacLinks.PORTAL + "#" + client.commercialTicket().getString("ticket") } catch (_: Exception) { null }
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
                if (code != null) {
                    android.app.AlertDialog.Builder(activity)
                        .setTitle("Código de vinculação")
                        .setMessage("MAC: " + mac + "\nCódigo: " + code + "\nEntregue apenas ao seu revendedor de confiança. Válido por até 10 minutos.")
                        .setPositiveButton("Fechar",null).show()
                } else Toast.makeText(activity,"Código indisponível. Consulte seu revendedor.",Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun submit(trial: Boolean) {
        if (closed || busy) return
        busy = true
        pairingAllowed = false
        panel.enablePairing(false)
        onVerifiedAccess(false, 0L)
        panel.render(mac, "Consultando ativação...", address, false, true)
        streamOrders.enable(false)
        worker.execute {
            var foundMac: String? = client.cachedMac()

            val started = android.os.SystemClock.elapsedRealtime()
            var deadline = 0L
            var allowed = false
            var resumeTime = 0L
            var observedPaidUntil = 0L
            var trialAvailable = false
            var canPair = false
            var message = "Não foi possível verificar a ativação. Consulte novamente."
            try {
                val state = if (trial) client.startTrial() else client.activationStatus()
                foundMac = state.getString("mac").takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
                val blocked = state.getBoolean("blocked")
                if (state.optString("license_kind") == "paid") observedPaidUntil = state.optLong("expires_at", 0L)
                canPair = foundMac != null && !blocked && !state.optBoolean("recovery_pending", false)
                deadline = IveLicensePolicy.deadline(foundMac, state.getBoolean("active"), blocked,
                    if (state.isNull("expires_at")) 0L else state.getLong("expires_at"),
                    state.getLong("server_time"), started)
                allowed = !state.optBoolean("recovery_pending", false) && deadline > android.os.SystemClock.elapsedRealtime()
                if (allowed && !state.optBoolean("recovery_pending", false) &&
                    !state.optBoolean("homologation_only", false) &&
                    state.optString("license_kind") == "paid") resumeTime = state.getLong("server_time")
                trialAvailable = foundMac != null && !blocked && !allowed && state.getBoolean("trial_available")
                message = when {
                    blocked -> "Licença bloqueada. Procure seu revendedor."
                    allowed && state.optBoolean("homologation_only", false) -> "Acesso de teste ativo. Licença comercial não ativada."
                    allowed -> if (state.optString("license_kind") == "trial") "Período de teste ativo" else "Licença ativa"
                    else -> "Ativação necessária"
                }

            } catch (e: EnrollmentDiagnosticException) {
                allowed = false
                trialAvailable = false
                message = "Falha de identificação (" + e.category + "). Consulte novamente."
            } catch (e: LicenseHttpException) {
                allowed = false
                trialAvailable = false
                message = if (e.operation == "registro")
                    "Cadastro do MAC recusado (HTTP " + e.status + "). Informe este código ao suporte."
                else if (e.status == 409 && e.operation == "consulta_comercial")
                    "Consulta comercial recusada (HTTP 409). Peça ao suporte para conferir o vínculo deste MAC."
                else "Consulta recusada (HTTP " + e.status + "; etapa: " + e.operation + "). Consulte novamente."
            } catch (_: LicenseUnavailableException) {
                allowed = false
                trialAvailable = false
                message = if (client.cachedMac() == null) "Identificação indisponível. Confira a conexão e toque em Consultar ativação." else "Servidor temporariamente indisponível. Consulte novamente."
            } catch (_: Exception) {
                allowed = false
                trialAvailable = false
            }
            // Registration may have succeeded before the status endpoint failed.
            // Display only the server-issued saved MAC, never grant access from cache.
            if (!allowed && foundMac == null) foundMac = client.cachedMac()
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                if (allowed && deadline <= android.os.SystemClock.elapsedRealtime()) {
                    allowed = false
                    message = "Validação expirada. Consulte a ativação novamente."
                }
                mac = foundMac ?: mac
                paidUntil = observedPaidUntil
                address = if (canPair) IveMacLinks.PORTAL else null
                panel.render(mac, message, address, trialAvailable, false)
                streamOrders.enable(allowed && foundMac != null)
                pairingAllowed = canPair
                panel.enablePairing(pairingAllowed)
                onVerifiedAccess(allowed, deadline)
                if (allowed && resumeTime > 0L && !streamOrders.hasPendingOrder()) {
                    foundMac?.let { resumeSaved?.invoke(it, resumeTime) }
                }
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
