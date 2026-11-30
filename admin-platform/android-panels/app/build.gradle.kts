plugins { id("com.android.application") }
val portal = providers.gradleProperty("iveplayPortal").orElse("").get()
require(portal.matches(Regex("https://[A-Za-z0-9.-]+/?"))) { "Configure -PiveplayPortal=https://your-real-host" }
android {
    namespace = "com.iveplay.panel"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.iveplay.panel"
        minSdk = 23
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
        buildConfigField("String", "PORTAL", "\""+portal.trimEnd('/')+"\"")
    }
    buildFeatures { buildConfig = true }
    flavorDimensions += "role"
    productFlavors {
        create("chef") { dimension = "role"; applicationIdSuffix = ".chef"; resValue("string","app_name","CHEF ULTRA MASTER"); buildConfigField("String","ROLE","\"super_admin\"") }
        create("ultra") { dimension = "role"; applicationIdSuffix = ".ultra"; resValue("string","app_name","ULTRA MASTER"); buildConfigField("String","ROLE","\"ultra_master\"") }
        create("revenda") { dimension = "role"; applicationIdSuffix = ".revenda"; resValue("string","app_name","MASTER REVENDA"); buildConfigField("String","ROLE","\"master_revenda\"") }
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
}
