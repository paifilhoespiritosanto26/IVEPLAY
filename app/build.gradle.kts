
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
    val checkoutOrigin = providers.gradleProperty("iveCheckoutOrigin").orElse("").get()
    require(checkoutOrigin.isEmpty() || Regex("https://[A-Za-z0-9.-]+(:[0-9]+)?").matches(checkoutOrigin))
    // Public Firebase client configuration, never a service account credential.
    val firebaseAppId = providers.gradleProperty("iveFirebaseAppId").orElse("").get()
    val firebaseApiKey = providers.gradleProperty("iveFirebaseApiKey").orElse("").get()
    val firebaseSenderId = providers.gradleProperty("iveFirebaseSenderId").orElse("").get()
    val firebaseValues = listOf(firebaseAppId, firebaseApiKey, firebaseSenderId)
    require(firebaseValues.all { it.isEmpty() } || (
        Regex("1:[0-9]+:android:[a-f0-9]+").matches(firebaseAppId) &&
        Regex("AIza[A-Za-z0-9_-]{35}").matches(firebaseApiKey) &&
        Regex("[0-9]+").matches(firebaseSenderId) &&
        firebaseAppId.split(":")[1] == firebaseSenderId
    )) { "Incomplete or invalid Firebase client configuration" }
    defaultConfig {
        buildConfigField("String", "ENROLLMENT_FIREBASE_APP_ID", "\"\"")
        buildConfigField("String", "ENROLLMENT_FIREBASE_API_KEY", "\"\"")
        buildConfigField("String", "ENROLLMENT_FIREBASE_SENDER_ID", "\"\"")
    }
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
        configureEach {
            buildConfigField("String", "LICENSE_PILOT_URL", "\"" + pilotUrl + "\"")
            buildConfigField("String", "CHECKOUT_ORIGIN", "\"" + checkoutOrigin + "\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_APP_ID", "\"" + firebaseAppId + "\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_API_KEY", "\"" + firebaseApiKey + "\"")
            buildConfigField("String", "ENROLLMENT_FIREBASE_SENDER_ID", "\"" + firebaseSenderId + "\"")
            if (stableSigning != null) signingConfig = stableSigning
        }
        release {
            isDebuggable = false
            require(pilotUrl.isEmpty() || pilotUrl == "https://iveplay-painel-homologacao.onrender.com")
            require(checkoutOrigin.isEmpty() || checkoutOrigin == pilotUrl)
        }
    }

    // Compile the shared licensing client for the signed catalog and internal development.
    sourceSets.getByName("main").java.srcDir("../admin-platform/android-integration")


    defaultConfig {
        applicationId = "com.ive.play.pro"
        minSdk = 23
        targetSdk = 35
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        versionCode = 12
        versionName = "1.0.11"
        val revision = System.getenv("GITHUB_SHA")?.take(8)?.takeIf { it.matches(Regex("[a-f0-9]{8}")) } ?: "local"
        buildConfigField("String", "PILOT_BUILD", "\"$revision\"")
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
    // App Check SDK only; initialization requires explicit Firebase project configuration.
    implementation(platform("com.google.firebase:firebase-bom:34.11.0"))
    implementation("com.google.firebase:firebase-appcheck-playintegrity")
    testImplementation("junit:junit:4.13.2")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    implementation("com.google.zxing:core:3.5.3")
    implementation("androidx.media3:media3-exoplayer-dash:1.4.1")
    implementation("androidx.media3:media3-exoplayer-hls:1.4.1")
    implementation("androidx.media3:media3-exoplayer:1.4.1")
    implementation("androidx.media3:media3-ui:1.4.1")
}
