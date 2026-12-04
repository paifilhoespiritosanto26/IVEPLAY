package com.ive.play

import android.os.Looper

/**
 * Adapter for the Firebase limited-use token task. No SDK initialization,
 * debug provider, or network calls are enabled by this class alone.
 * The supplied fetch function must obtain a fresh limited-use token, not a
 * cached standard App Check token, on the licensing worker thread.
 */
class IveAppCheckTokenProvider(private val fetchLimitedUseToken: () -> String) : () -> String {
    override fun invoke(): String {
        check(Looper.myLooper() != Looper.getMainLooper()) {
            "App Check must run off the UI thread"
        }
        val token = try {
            fetchLimitedUseToken()
        } catch (e: InterruptedException) {
            Thread.currentThread().interrupt()
            throw LicenseUnavailableException()
        } catch (e: Exception) {
            throw LicenseUnavailableException()
        }
        if (token.length !in 1..4096 ||
            !token.matches(Regex("[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+"))) {
            throw LicenseUnavailableException()
        }
        return token
    }
}
