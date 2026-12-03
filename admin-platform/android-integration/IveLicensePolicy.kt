package com.ive.play

/** A short, fail-closed lease based on server time and monotonic request start. */
object IveLicensePolicy {
    private val macPattern = Regex("02(?::[0-9A-F]{2}){5}")
    /** Renew within the last 15 seconds, but never authorize an expired lease. */
    fun shouldRenew(deadline: Long, now: Long): Boolean =
        now >= 0L && deadline > now && deadline - now <= 15000L

    fun deadline(mac: String?, active: Boolean, blocked: Boolean,
                 expiresAt: Long, serverTime: Long, started: Long): Long {
        if (mac == null || !macPattern.matches(mac) || !active || blocked ||
            serverTime <= 0L || expiresAt <= serverTime || started < 0L) return 0L
        val duration = (expiresAt - serverTime).coerceAtMost(30L) * 1000L
        if (started > Long.MAX_VALUE - duration) return 0L
        return started + duration
    }
}
