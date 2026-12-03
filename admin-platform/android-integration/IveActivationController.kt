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
    private var address: String? = null
    val panel = IveActivationPanel(activity, accent,
        onRefresh = { refresh() },
        onTrial = { submit(true) },
        onPortal = { url ->
            try { activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
            catch (_: Exception) { Toast.makeText(activity, "Abra o endereço exibido em outro aparelho.", Toast.LENGTH_LONG).show() }
        })

    fun refresh() = submit(false)

    private fun submit(trial: Boolean) {
        if (closed || busy) return
        busy = true
        onVerifiedAccess(false, 0L)
        panel.render(mac, "Consultando ativação...", address, false, true)
        panel.renderListOffer(null)
        worker.execute {
            var foundMac: String? = null
            var foundAddress: String? = null
            var priceCents: Int? = null
            var listTrialState: String? = null
            val started = android.os.SystemClock.elapsedRealtime()
            var deadline = 0L
            var allowed = false
            var trialAvailable = false
            var message = "Não foi possível verificar a ativação. Consulte novamente."
            try {
                val state = if (trial) client.startTrial() else client.status()
                foundMac = state.getString("mac").takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
                val blocked = state.getBoolean("blocked")
                deadline = IveLicensePolicy.deadline(foundMac, state.getBoolean("active"), blocked,
                    if (state.isNull("expires_at")) 0L else state.getLong("expires_at"),
                    state.getLong("server_time"), started)
                allowed = deadline > android.os.SystemClock.elapsedRealtime()
                trialAvailable = foundMac != null && !blocked && !allowed && state.getBoolean("trial_available")
                message = when {
                    blocked -> "Licença bloqueada. Procure seu revendedor."
                    allowed -> "Licença ativa"
                    else -> "Ativação necessária"
                }
                if (!blocked) try {
                    val offer = client.streamingOffer()
                    if (offer.optBoolean("enabled",false) && offer.optInt("duration_days",0)==30) {
                        priceCents = offer.optInt("monthly_price_cents",0).takeIf { it in 1..10000000 }
                        listTrialState = offer.optJSONObject("trial")?.optString("state")
                    }
                } catch (_: Exception) { /* Hide unverified commercial information. */ }
                try { foundAddress = client.portalConfig().optString("portal_url").takeIf { it.isNotBlank() } }
                catch (_: Exception) { /* Status remains authoritative; portal may be unavailable. */ }
            } catch (_: LicenseUnavailableException) {
                allowed = false
                trialAvailable = false
                message = "Servidor temporariamente indisponível. Consulte novamente."
            } catch (_: Exception) {
                allowed = false
                trialAvailable = false
            }
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                if (allowed && deadline <= android.os.SystemClock.elapsedRealtime()) {
                    allowed = false
                    message = "Validação expirada. Consulte a ativação novamente."
                }
                mac = foundMac ?: mac
                address = foundAddress
                panel.render(mac, message, address, trialAvailable, false)
                panel.renderListOffer(priceCents, listTrialState)
                onVerifiedAccess(allowed, deadline)
            }
        }
    }

    override fun close() {
        closed = true
        worker.shutdownNow()
    }
}
