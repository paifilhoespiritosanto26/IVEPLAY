package com.ive.play

internal object ProLicenseRoute {
    fun needsCommercial(active: Boolean, blocked: Boolean, pending: Boolean, kind: String) =
        !active && !blocked && !pending && kind != "founder_permanent"

    fun retryCommercial(status: Int, hasIdentity: Boolean) =
        hasIdentity && (status == 400 || status == 409)

    fun validPaid(kind: String, blocked: Boolean, pending: Boolean, expiry: Long, server: Long) =
        kind == "paid" && !blocked && !pending && server > 0 && expiry > server
}
