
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
    // Public Firebase Android app identity, restricted to homologation.
    defaultConfig {
        buildConfigField("String", "ENROLLMENT_FIREBASE_APP_ID", "\"\"")
        buildConfigField("String", "ENROLLMENT_FIREBASE_API_KEY", "\"\"")
        buildConfigField("String", "ENROLLMENT_FIREBASE_SENDER_ID", "\"\"")
    }
    // Explicit signing for authorized homologation builds only.
    val signingPath = System.getenv("IVEPLAY_SIGNING_FILE")
    val stableSigning = signingPath?.let { path ->
        signingConfigs.create("stablePilot") {
            storeFile = file(path)
            storePassword = requireNotNull(System.getenv("IVEPLAY_SIGNING_STORE_PASSWORD"))
            keyAlias = requireNotNull(System.getenv("IVEPLAY_SIGNING_ALIAS"))
            keyPassword = requireNotNull(System.getenv("IVEPLAY_SIGNING_KEY_PASSWORD"))
        }
    }
    buildTypes {
        debug {
            // Separate install identity: never overwrite or conflict with the stable PREMIUM.
            applicationIdSuffix = ".experimental"
            versionNameSuffix = "-experimental"
            buildConfigField("String", "LICENSE_PILOT_URL", "\"" + pilotUrl + "\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_APP_ID", "\"1:370715519704:android:54a44ed465aceb3c5e05ad\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_API_KEY", "\"AIzaSyC83eX2uZrG0Nm6k87yyCkmT4m6MZYRFkQ\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_SENDER_ID", "\"370715519704\"")
            if (stableSigning != null) signingConfig = stableSigning
        }
        release { buildConfigField("String", "LICENSE_PILOT_URL", "\"\"") }
    }

    // Compile the shared licensing client without enabling a production endpoint.
    sourceSets.getByName("main").java.srcDir("../admin-platform/android-integration")


    defaultConfig {
        applicationId = "com.ive.play.premium"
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
    testImplementation("junit:junit:4.13.2")
    implementation("com.google.zxing:core:3.5.3")
    implementation("androidx.media3:media3-exoplayer-dash:1.4.1")
    implementation("androidx.media3:media3-exoplayer-hls:1.4.1")
    implementation("androidx.media3:media3-exoplayer:1.4.1")
    implementation("androidx.media3:media3-ui:1.4.1")
}
