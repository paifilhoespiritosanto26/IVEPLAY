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
    private val onVerifiedAccess: (Boolean) -> Unit
) : AutoCloseable {
    private val worker = Executors.newSingleThreadExecutor()
    private var closed = false
    private var busy = false
    private var mac: String? = null
    private var address: String? = null
    val panel = IveActivationPanel(activity, accent,
        onRefresh = { refresh() },
        onTrial = { submit(true) },
        onPortal = { openActivationCheckout() })

    /** Open only the authenticated checkout, never the unauthenticated visual preview. */
    private fun openActivationCheckout() {
        if (closed || busy) return
        busy = true
        onVerifiedAccess(false)
        worker.execute {
            // Reuse the QR ticket already displayed. Issuing another ticket would invalidate it.
            val checkout = address ?: try { client.activationCheckoutUrl() } catch (_: Exception) { null }
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                if (checkout == null) {
                    Toast.makeText(activity, "Checkout indisponível. Consulte novamente sua licença.", Toast.LENGTH_LONG).show()
                    refresh()
                    return@runOnUiThread
                }
                try {
                    activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(checkout)))
                } catch (_: Exception) {
                    Toast.makeText(activity, "Não foi possível abrir o checkout.", Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    fun refresh() = submit(false)

    private fun submit(trial: Boolean) {
        if (closed || busy) return
        busy = true
        onVerifiedAccess(false)
        panel.render(mac, "Consultando ativação...", address, false, true)
        panel.renderListOffer(null)
        worker.execute {
            var foundMac: String? = null
            var foundAddress: String? = null
            var priceCents: Int? = null
            var listTrialState: String? = null
            var allowed = false
            var trialAvailable = false
            var message = "Não foi possível verificar a ativação. Consulte novamente."
            try {
                val state = if (trial) client.startTrial() else client.status()
                foundMac = state.getString("mac").takeIf { IveActivationContract.validMac(it) }
                val blocked = state.getBoolean("blocked")
                val recoveryPending = state.optBoolean("recovery_pending", false)
                val permanentFounder = state.optString("app") == "pro" &&
                    state.optString("license_kind") == "founder_permanent" &&
                    state.has("expires_at") && state.isNull("expires_at")
                val expiringLicense = !state.isNull("expires_at") &&
                    state.optLong("expires_at", 0L) > state.optLong("server_time", Long.MAX_VALUE)
                allowed = foundMac != null && !blocked && !recoveryPending &&
                    state.optBoolean("active", false) && (permanentFounder || expiringLicense)
                trialAvailable = foundMac != null && !blocked && !allowed && state.getBoolean("trial_available")
                message = when {
                    blocked -> "Licença bloqueada. Procure seu revendedor."
                    allowed -> "Licença ativa"
                    else -> "Ativação necessária"
                }
                if (!blocked) try {
                    val offer = client.iptvOffer()
                    if (offer.optBoolean("enabled",false) && offer.optInt("duration_days",0)==30) {
                        priceCents = offer.optInt("monthly_price_cents",0).takeIf { it in 1..10000000 }
                        listTrialState = offer.optJSONObject("trial")?.optString("state")
                    }
                } catch (_: Exception) { /* Hide unverified commercial information. */ }
                // QR uses an authenticated, installation-bound checkout URL, not the visual preview.
                // Ticket failures must not change the verified license state.
                if (foundMac != null && !blocked && !allowed) {
                    foundAddress = try { client.activationCheckoutUrl() } catch (_: Exception) { null }
                }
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
                // Do not keep an old MAC visible or checkout enabled after failed verification.
                mac = foundMac
                address = foundAddress
                panel.render(mac, message, address, trialAvailable, false)
                panel.renderListOffer(priceCents, listTrialState)
                onVerifiedAccess(allowed)
            }
        }
    }

    override fun close() {
        closed = true
        worker.shutdownNow()
    }
}
