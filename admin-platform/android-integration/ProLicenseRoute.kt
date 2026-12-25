package com.ive.play

internal object ProLicenseRoute {
    fun needsCommercial(active: Boolean, blocked: Boolean, pending: Boolean, kind: String, sandbox: Boolean = false) =
        (!active || sandbox) && !blocked && !pending && kind != "founder_permanent"

    fun allowPortalTap(blocked: Boolean, pending: Boolean, kind: String, entering: Boolean,
                       sandbox: Boolean, ready: Boolean) =
        !blocked && !pending && kind != "founder_permanent" && !entering && (!sandbox || ready)

    fun offerCheckout(active: Boolean, sandbox: Boolean, ready: Boolean, entering: Boolean) =
        if (sandbox) ready && !entering else !active

    fun keepTestAccess(sandbox: Boolean, priorPurchase: Boolean, kind: String, active: Boolean,
                       blocked: Boolean, pending: Boolean, noExpiry: Boolean) =
        sandbox && !priorPurchase && kind == "unknown" && !active && !blocked && !pending && noExpiry

    fun retryCommercial(status: Int, hasIdentity: Boolean) =
        hasIdentity && (status == 400 || status == 409)

    fun validPaid(kind: String, blocked: Boolean, pending: Boolean, expiry: Long, server: Long) =
        kind == "paid" && !blocked && !pending && server > 0 && expiry > server
}
