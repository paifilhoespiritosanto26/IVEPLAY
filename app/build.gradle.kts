
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.ive.play"
    compileSdk = 35
    buildFeatures { buildConfig = true }
    val pilotUrl = providers.gradleProperty("iveLicensePilotUrl").orElse("").get()
    require(pilotUrl.isEmpty() || Regex("https://[A-Za-z0-9.-]+(:[0-9]+)?").matches(pilotUrl))
    // Public Firebase client identifiers are opt-in; no service-account secrets in APKs.
    val firebaseAppId = providers.gradleProperty("iveFirebaseAppId").orElse("").get()
    val firebaseApiKey = providers.gradleProperty("iveFirebaseApiKey").orElse("").get()
    val firebaseSenderId = providers.gradleProperty("iveFirebaseSenderId").orElse("").get()
    val firebaseProjectId = providers.gradleProperty("iveFirebaseProjectId").orElse("").get()
    val firebaseValues = listOf(firebaseAppId, firebaseApiKey, firebaseSenderId, firebaseProjectId)
    require(firebaseValues.all { it.isEmpty() } || (
        Regex("1:[0-9]+:android:[a-f0-9]+").matches(firebaseAppId) &&
        Regex("AIza[A-Za-z0-9_-]{35}").matches(firebaseApiKey) &&
        Regex("[0-9]+").matches(firebaseSenderId) &&
        firebaseAppId.split(":")[1] == firebaseSenderId &&
        Regex("[a-z][a-z0-9-]{4,62}").matches(firebaseProjectId)
    )) { "Incomplete Firebase client configuration" }
    buildTypes {
        debug {
            // Technical builds must never replace the installed IVEPLAY application.
            applicationIdSuffix = ".technical"
            buildConfigField("String", "ENROLLMENT_FIREBASE_APP_ID", "\"" + firebaseAppId + "\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_API_KEY", "\"" + firebaseApiKey + "\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_SENDER_ID", "\"" + firebaseSenderId + "\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_PROJECT_ID", "\\\"" + firebaseProjectId + "\\\"")
            buildConfigField("String", "LICENSE_PILOT_URL", "\"" + pilotUrl + "\"")
        }
        release {
            buildConfigField("String", "LICENSE_PILOT_URL", "\"\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_APP_ID", "\"\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_API_KEY", "\"\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_SENDER_ID", "\"\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_PROJECT_ID", "\\\"" + firebaseProjectId + "\\\"")
        }
    }

    // Compile the shared licensing client without enabling a production endpoint.
    sourceSets.getByName("main").java.srcDir("../admin-platform/android-integration")


    defaultConfig {
        applicationId = "com.ive.play"
        minSdk = 23
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation(platform("com.google.firebase:firebase-bom:34.11.0"))
    implementation("com.google.firebase:firebase-appcheck-playintegrity")
    implementation("com.google.android.gms:play-services-tasks:18.2.0")

    implementation("com.google.zxing:core:3.5.3")
    implementation("androidx.media3:media3-exoplayer-dash:1.4.1")
    implementation("androidx.media3:media3-exoplayer-hls:1.4.1")
    implementation("androidx.media3:media3-exoplayer:1.4.1")
    implementation("androidx.media3:media3-ui:1.4.1")
}
