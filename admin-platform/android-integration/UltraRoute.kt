package com.ive.play

internal object UltraRoute {
    fun consult(active: Boolean, blocked: Boolean, sandbox: Boolean, kind: String) =
        !blocked && kind != "founder_permanent" && (!active || sandbox || kind == "trial")

    fun paid(kind: String, blocked: Boolean, expiry: Long, server: Long) =
        kind == "paid" && !blocked && server > 0 && expiry > server
}
