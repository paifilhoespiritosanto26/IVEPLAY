package com.ive.play

import android.app.Activity
import android.content.Intent
import android.net.Uri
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
    private val portalBase = "https://iveplay-painel-homologacao.onrender.com/commercial-activation"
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

    fun refresh() = submit(false)

    /** Request a short-lived commercial ticket only after an explicit portal tap. */
    private fun requestCommercialPortal() {
        if (closed || busy || mac == null) return
        busy = true
        address = portalBase
        panel.render(mac, "Preparando ativação comercial...", address, false, true)
        worker.execute {
            var url: String? = null
            var message = "Portal comercial indisponível. Consulte seu revendedor."
            try {
                val ticket = client.commercialTicket()
                val path = ticket.getString("portal_path")
                val candidate = "https://iveplay-painel-homologacao.onrender.com" + path
                val uri = Uri.parse(candidate)
                if (uri.scheme == "https" && uri.host == "iveplay-painel-homologacao.onrender.com" &&
                    uri.path == "/commercial-activation" && uri.fragment == ticket.getString("ticket")) {
                    url = candidate
                    message = "QR comercial temporário. Conclua a ativação no portal."
                }
            } catch (e: LicenseHttpException) {
                message = "Portal comercial recusado (HTTP " + e.status + "). Consulte seu revendedor."
            } catch (_: Exception) { /* Never display unverified ticket or unlock playback. */ }
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                if (url != null) {
                    address = url
                    panel.render(mac, message, url, false, false)
                    try { activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))); returning = true }
                    catch (_: Exception) { Toast.makeText(activity, "Escaneie o QR exibido no aplicativo.", Toast.LENGTH_LONG).show() }
                } else panel.render(mac, message, address, false, false)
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
        panel.renderListOffer(null)
        worker.execute {
            var foundMac: String? = client.cachedMac()

            var priceCents: Int? = null
            var listTrialState: String? = null
            val started = android.os.SystemClock.elapsedRealtime()
            var deadline = 0L
            var allowed = false
            var trialAvailable = false
            var canPair = false
            var message = "Não foi possível verificar a ativação. Consulte novamente."
            try {
                val state = if (trial) client.startTrial() else client.activationStatus()
                foundMac = state.getString("mac").takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
                val blocked = state.getBoolean("blocked")
                canPair = foundMac != null && !blocked
                deadline = IveLicensePolicy.deadline(foundMac, state.getBoolean("active"), blocked,
                    if (state.isNull("expires_at")) 0L else state.getLong("expires_at"),
                    state.getLong("server_time"), started)
                allowed = deadline > android.os.SystemClock.elapsedRealtime()
                trialAvailable = foundMac != null && !blocked && !allowed && state.getBoolean("trial_available")
                message = when {
                    blocked -> "Licença bloqueada. Procure seu revendedor."
                    allowed && state.optBoolean("homologation_only", false) -> "Acesso de teste ativo. Licença comercial não ativada."
                    allowed -> if (state.optString("license_kind") == "trial") "Período de teste ativo" else "Licença ativa"
                    else -> "Ativação necessária"
                }
                if (!blocked) try {
                    val offer = client.streamingOffer()
                    if (offer.optBoolean("enabled",false) && offer.optInt("duration_days",0)==30) {
                        priceCents = offer.optInt("monthly_price_cents",0).takeIf { it in 1..10000000 }
                        listTrialState = offer.optJSONObject("trial")?.optString("state")
                    }
                } catch (_: Exception) { /* Hide unverified commercial information. */ }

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
                address = if (mac != null) portalBase else null
                panel.render(mac, message, address, trialAvailable, false)
                panel.renderListOffer(priceCents, listTrialState)
                pairingAllowed = canPair
                panel.enablePairing(pairingAllowed)
                onVerifiedAccess(allowed, deadline)
            }
        }
    }

    override fun close() {
        closed = true
        worker.shutdownNow()
    }
}
