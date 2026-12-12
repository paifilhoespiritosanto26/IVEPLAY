package com.ive.play

import android.content.Context
import com.google.android.gms.tasks.Tasks
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.appcheck.FirebaseAppCheck
import com.google.firebase.appcheck.playintegrity.PlayIntegrityAppCheckProviderFactory
import java.util.concurrent.TimeUnit

/** Attestation for the single-use device registration request; never a license grant. */
internal object IveAppCheckEnrollment {
    @Synchronized
    fun token(context: Context): String {
        val appId = BuildConfig.ENROLLMENT_FIREBASE_APP_ID
        val apiKey = BuildConfig.ENROLLMENT_FIREBASE_API_KEY
        val senderId = BuildConfig.ENROLLMENT_FIREBASE_SENDER_ID
        val projectId = BuildConfig.ENROLLMENT_FIREBASE_PROJECT_ID
        check(appId.isNotBlank() && apiKey.isNotBlank() && senderId.isNotBlank() && projectId.isNotBlank()) {
            "Firebase App Check enrollment is not configured"
        }
        val app = FirebaseApp.getApps(context).firstOrNull { it.name == "iveplay-pro-enrollment" }
            ?: FirebaseApp.initializeApp(
                context.applicationContext,
                FirebaseOptions.Builder()
                    .setApplicationId(appId)
                    .setApiKey(apiKey)
                    .setGcmSenderId(senderId)
                    .setProjectId(projectId)
                    .build(),
                "iveplay-pro-enrollment"
            )
        val check = FirebaseAppCheck.getInstance(app)
        check.installAppCheckProviderFactory(PlayIntegrityAppCheckProviderFactory.getInstance())
        return Tasks.await(check.getAppCheckToken(false), 20, TimeUnit.SECONDS).token
            .takeIf { it.isNotBlank() } ?: error("Firebase App Check returned an empty token")
    }
}
