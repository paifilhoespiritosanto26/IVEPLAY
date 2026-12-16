package com.ive.play

import android.os.Looper

/** Safe diagnostic category only; never expose tokens, exception messages or device identifiers. */
class EnrollmentDiagnosticException(val category: String) : java.io.IOException(category)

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
            throw EnrollmentDiagnosticException("INTERROMPIDO")
        } catch (e: java.util.concurrent.TimeoutException) {
            throw EnrollmentDiagnosticException("TEMPO_LIMITE")
        } catch (e: Exception) {
            val cause = if (e is java.util.concurrent.ExecutionException) e.cause ?: e else e
            val category = cause.javaClass.simpleName.takeIf { it.matches(Regex("[A-Za-z0-9_]{1,60}")) } ?: "FALHA"
            throw EnrollmentDiagnosticException("APP_CHECK_" + category)
        }
        if (token.length !in 1..4096 ||
            !token.matches(Regex("[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+"))) {
            throw EnrollmentDiagnosticException("TOKEN_INVALIDO")
        }
        return token
    }
}


/** Use only an explicitly initialized Firebase app for the enrollment pilot.
 * Initialization and provider installation belong to the application startup.
 * Do not create a fallback debug provider or reuse ordinary App Check tokens.
 */
fun firebaseLimitedUseEnrollmentProvider(app: com.google.firebase.FirebaseApp): IveAppCheckTokenProvider {
    require(app.options.projectId == "iveplay") { "Unexpected Firebase project" }
    return IveAppCheckTokenProvider {
        val check = com.google.firebase.appcheck.FirebaseAppCheck.getInstance(app)
        com.google.android.gms.tasks.Tasks.await(
            check.getLimitedUseAppCheckToken(), 30, java.util.concurrent.TimeUnit.SECONDS
        ).token
    }
}
