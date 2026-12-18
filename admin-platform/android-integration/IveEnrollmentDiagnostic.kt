package com.ive.play

import java.security.MessageDigest

internal object IveEnrollmentDiagnostic {
    fun validIdentity(id: String, mac: String): Boolean =
        id.matches(Regex("[a-f0-9]{32}")) && mac.matches(Regex("02(?::[0-9A-F]{2}){5}"))

    fun fingerprint(secret: ByteArray): String? {
        if (secret.size != 64 || secret.any { it.toInt() !in 48..57 && it.toInt() !in 97..102 }) return null
        return MessageDigest.getInstance("SHA-256").digest(secret)
            .joinToString("") { "%02x".format(it.toInt() and 255) }
    }
}
