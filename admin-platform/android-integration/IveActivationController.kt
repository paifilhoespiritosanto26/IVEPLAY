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
    private var pairingAllowed = false
    private var commercialEligible = false
    private var checkoutDialog: android.app.AlertDialog? = null
    private var dismissCheckout: Runnable? = null
    val panel = IveActivationPanel(activity, accent,
        onRefresh = { refresh() },
        onTrial = { submit(true) },
        onPair = { requestPairing() },
        onPortal = { _ ->
            openCommercialPortal()
        })

    private var awaitingPortalReturn = false
    private var refreshPendingAfterReturn = false
    private val returnHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private var returnChecksRemaining = 0
    private val retryAfterReturn = Runnable {
        if (!closed && !activity.isFinishing && !activity.isDestroyed && activity.hasWindowFocus()) {
            if (busy) refreshPendingAfterReturn = true else refresh()
        } else {
            returnChecksRemaining = 0
        }
    }

    private fun stopReturnChecks() {
        returnChecksRemaining = 0
        returnHandler.removeCallbacks(retryAfterReturn)
    }

    /** Browser return only requests a new server verification; it never grants a license. */
    fun refreshAfterPortalReturn() {
        if (closed || !awaitingPortalReturn) return
        awaitingPortalReturn = false
        stopReturnChecks()
        // Payment confirmation can arrive after the first browser-return GET.
        // Never create a charge or grant access merely because the browser returned.
        returnChecksRemaining = 3
        if (busy) refreshPendingAfterReturn = true else refresh()
    }

    fun refresh() = submit(false)

    /**
     * A user tap is required to request a short-lived, installation-bound ticket.
     * Never use a preview URL as a paid checkout or grant access on browser return.
     */
    private fun openCommercialPortal() {
        if (closed || busy || !commercialEligible || checkoutDialog != null) return
        stopReturnChecks()
        busy = true
        panel.render(mac, "Preparando ativação segura...", address, false, true)
        worker.execute {
            val requestedAt = android.os.SystemClock.elapsedRealtime()
            var portal: String? = null
            try {
                portal = client.requestCommercialPortal()
            } catch (_: Exception) {
                // Disabled commercial routes and network failures must fail closed.
            }
            activity.runOnUiThread {
                if (closed || activity.isFinishing || activity.isDestroyed) return@runOnUiThread
                busy = false
                val url = portal
                if (url == null || android.os.SystemClock.elapsedRealtime() - requestedAt >= 60000L) {
                    panel.render(mac, "Portal comercial indisponível. Consulte novamente.", address, false, false, commercialEligible = commercialEligible)
                    return@runOnUiThread
                }
                panel.render(mac, "QR comercial solicitado para este MAC.", address, false, false, commercialEligible = commercialEligible)
                showCheckout(url, requestedAt)
            }
        }
    }


    /** Only display the authenticated checkout returned by the licensing client.
     * The local display cap is not a claim about the server ticket lifetime.
     */
    private fun showCheckout(url: String, requestedAt: Long) {
        var openedBrowser = false
        val content = android.widget.LinearLayout(activity).apply {
            orientation = android.widget.LinearLayout.VERTICAL
            gravity = android.view.Gravity.CENTER_HORIZONTAL
            val pad = (16 * resources.displayMetrics.density).toInt()
            setPadding(pad, pad, pad, pad)
        }
        val hint = android.widget.TextView(activity).apply {
            text = "Escaneie com o celular ou abra o portal neste aparelho. Se expirar, gere outro QR."
        }
        content.addView(hint)
        try {
            val matrix = com.google.zxing.qrcode.QRCodeWriter().encode(url, com.google.zxing.BarcodeFormat.QR_CODE, 512, 512)
            val pixels = IntArray(matrix.width * matrix.height) { i ->
                if (matrix[i % matrix.width, i / matrix.width]) android.graphics.Color.BLACK else android.graphics.Color.WHITE
            }
            val image = android.widget.ImageView(activity).apply {
                contentDescription = "QR comercial de ativação"
                scaleType = android.widget.ImageView.ScaleType.FIT_CENTER
                setImageBitmap(android.graphics.Bitmap.createBitmap(pixels, matrix.width, matrix.height, android.graphics.Bitmap.Config.ARGB_8888))
            }
            val size = minOf((260 * activity.resources.displayMetrics.density).toInt(), (activity.resources.displayMetrics.widthPixels * 0.65f).toInt())
            content.addView(image, android.widget.LinearLayout.LayoutParams(size, size))
        } catch (_: Exception) {
            hint.text = "QR indisponível. Abra o portal neste aparelho ou tente novamente."
        }
        val dialog = android.app.AlertDialog.Builder(activity)
            .setTitle("Ativação do MAC")
            .setView(content)
            .setPositiveButton("Abrir portal") { _, _ ->
                if (android.os.SystemClock.elapsedRealtime() - requestedAt < 60000L) {
                    try {
                        activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                        openedBrowser = true
                        awaitingPortalReturn = true
                    } catch (_: Exception) {
                        Toast.makeText(activity, "Navegador indisponível. Gere o QR e escaneie com o celular.", Toast.LENGTH_LONG).show()
                    }
                }
            }
            .setNegativeButton("Consultar ativação", null)
            .create()
        checkoutDialog = dialog
        dialog.setOnDismissListener {
            dismissCheckout?.let { returnHandler.removeCallbacks(it) }
            dismissCheckout = null
            checkoutDialog = null
            if (!closed && !openedBrowser) {
                awaitingPortalReturn = true
                refreshAfterPortalReturn()
            }
        }
        dialog.show()
        val remaining = (60000L - (android.os.SystemClock.elapsedRealtime() - requestedAt)).coerceAtLeast(0L)
        val timeout = Runnable { if (checkoutDialog === dialog) dialog.dismiss() }
        dismissCheckout = timeout
        returnHandler.postDelayed(timeout, remaining)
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
        if (trial) stopReturnChecks()
        returnHandler.removeCallbacks(retryAfterReturn)
        busy = true
        pairingAllowed = false
        commercialEligible = false
        panel.enablePairing(false)
        onVerifiedAccess(false, 0L)
        panel.render(mac, "Consultando ativação...", address, false, true)
        panel.renderListOffer(null)
        worker.execute {
            var foundMac: String? = null
            var foundAddress: String? = null
            var priceCents: Int? = null
            var listTrialState: String? = null
            var sellerSupportPhone: String? = null
            val started = android.os.SystemClock.elapsedRealtime()
            var deadline = 0L
            var allowed = false
            var trialAvailable = false
            var canPair = false
            var canCheckout = false
            var message = "Não foi possível verificar a ativação. Consulte novamente."
            try {
                try { foundAddress = client.portalConfig().optString("portal_url").takeIf { it.isNotBlank() } }
                catch (_: Exception) { /* Portal discovery is independent of license verification. */ }
                val state = if (trial) client.startTrial() else client.status()
                // Support identity is server-derived from the authenticated installation only.
                sellerSupportPhone = state.optString("seller_support_whatsapp", "").takeIf { it.isNotBlank() }
                // The trial endpoint may not include seller contact. Refresh only the
                // authenticated status; never trust a client-supplied seller identity.
                if (trial && sellerSupportPhone == null) {
                    try {
                        sellerSupportPhone = client.status()
                            .optString("seller_support_whatsapp", "")
                            .takeIf { it.isNotBlank() }
                    } catch (_: Exception) { /* Trial verification remains authoritative. */ }
                }
                foundMac = state.getString("mac").takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
                val blocked = state.getBoolean("blocked")
                val recoveryPending = state.optBoolean("recovery_pending", false)
                canPair = foundMac != null && !blocked && !recoveryPending
                canCheckout = canPair && !state.getBoolean("active")
                deadline = IveLicensePolicy.deadline(foundMac, state.getBoolean("active"), blocked,
                    if (state.isNull("expires_at")) 0L else state.getLong("expires_at"),
                    state.getLong("server_time"), started)
                allowed = !recoveryPending && deadline > android.os.SystemClock.elapsedRealtime()
                trialAvailable = foundMac != null && !blocked && !recoveryPending && !allowed && state.getBoolean("trial_available")
                message = when {
                    blocked -> "Licença bloqueada. Procure seu revendedor."
                    recoveryPending -> "Recuperação pendente. Consulte seu revendedor."
                    allowed -> if (state.optString("license_kind") == "trial") "Período de teste ativo" else "Licença ativa"
                    else -> "Ativação necessária"
                }
                if (!blocked) try {
                    val offer = client.streamingOffer()
                    // Older deployed device APIs expose the authenticated seller's
                    // support contact in the offer rather than the license status.
                    if (sellerSupportPhone == null && offer.optBoolean("enabled", false)) {
                        sellerSupportPhone = offer.optString("support_whatsapp", "")
                            .takeIf { it.matches(Regex("\\+[1-9][0-9]{9,14}")) }
                            ?.substring(1)
                    }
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
                message = "Registro ou consulta recusada (HTTP " + e.status + "). Consulte novamente."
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
                commercialEligible = canCheckout && !allowed
                panel.render(mac, message, address, trialAvailable, false, commercialEligible = commercialEligible)
                panel.setSellerSupportPhone(sellerSupportPhone)
                panel.renderListOffer(priceCents, listTrialState)
                pairingAllowed = canPair
                panel.enablePairing(pairingAllowed)
                onVerifiedAccess(allowed, deadline)
                if (allowed || !canPair || trial) stopReturnChecks()
                if (refreshPendingAfterReturn && !closed) {
                    refreshPendingAfterReturn = false
                    refresh()
                } else if (returnChecksRemaining > 0 && !closed) {
                    returnChecksRemaining--
                    returnHandler.postDelayed(retryAfterReturn, 5000L)
                }
            }
        }
    }

    override fun close() {
        closed = true
        stopReturnChecks()
        dismissCheckout?.let { returnHandler.removeCallbacks(it) }
        dismissCheckout = null
        checkoutDialog?.dismiss()
        checkoutDialog = null
        worker.shutdownNow()
    }
}
