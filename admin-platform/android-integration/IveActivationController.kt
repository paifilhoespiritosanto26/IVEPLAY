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
    private var addressIssuedAtMs: Long = 0L
    private var awaitingCheckoutReturn = false
    val panel = IveActivationPanel(activity, accent,
        onRefresh = { refresh() },
        onTrial = { refresh() },
        onPortal = { openActivationCheckout() })

    /** Open only the authenticated checkout, never the unauthenticated visual preview. */
    private fun openActivationCheckout() {
        if (closed || busy) return
        busy = true
        onVerifiedAccess(false)
        val cachedCheckout = address?.takeIf {
            android.os.SystemClock.elapsedRealtime() - addressIssuedAtMs < 60_000L
        }
        worker.execute {
            // Reuse the short-lived URL already issued during refresh when present.
            // Avoid consuming another activation ticket for the same tap.
            val checkout = cachedCheckout ?: try { client.activationCheckoutUrl() } catch (_: Exception) { null }
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                if (checkout == null) {
                    address = null
                    addressIssuedAtMs = 0L
                    panel.render(mac, "Checkout indisponível. Consulte novamente.", null, false, false)
                    Toast.makeText(activity, "Checkout indisponível. Consulte novamente sua licença.", Toast.LENGTH_LONG).show()
                    refresh()
                    return@runOnUiThread
                }
                try {
                    activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(checkout)))
                    awaitingCheckoutReturn = true
                    // A browser ticket may be redeemed or expire while the app is away.
                    address = null
                    addressIssuedAtMs = 0L
                    panel.render(mac, "Confira a ativação ao retornar ao aplicativo.", null, false, false)
                } catch (_: Exception) {
                    Toast.makeText(activity, "Não foi possível abrir o checkout.", Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    fun onActivityResumed() {
        if (awaitingCheckoutReturn && !closed) {
            awaitingCheckoutReturn = false
            refresh() // Verify server state after browser checkout; never assume payment.
        }
    }

    fun refresh() = submit()

    private fun submit() {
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
                val state = client.status()
                foundMac = state.getString("mac").takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
                val blocked = state.getBoolean("blocked")
                val founderPermanent = state.optString("app") == "pro" &&
                    state.optString("license_kind") == "founder_permanent" &&
                    state.has("expires_at") && state.isNull("expires_at")
                allowed = foundMac != null && !blocked && state.optString("app") == "pro" && state.getBoolean("active") &&
                    (founderPermanent || (!state.isNull("expires_at") &&
                        state.getLong("expires_at") > state.getLong("server_time")))
                trialAvailable = false // Homologation host does not expose trial mutation.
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
                addressIssuedAtMs = if (foundAddress != null) android.os.SystemClock.elapsedRealtime() else 0L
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
