plugins { id("com.android.application") }
android {
    namespace = "com.iveplay.fundador"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.iveplay.fundador"
        minSdk = 23
        targetSdk = 35
        versionCode = 3
        versionName = "1.2"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

val founderIcon = tasks.register<Copy>("prepareFounderIcon") {
    from(rootProject.file("admin-platform/static/logos/chef-fundador.png"))
    into(layout.buildDirectory.dir("generated/founder-res/drawable-nodpi"))
    rename { "panel_icon.png" }
}
android.sourceSets.getByName("main").res.srcDir(layout.buildDirectory.dir("generated/founder-res"))
tasks.named("preBuild").configure { dependsOn(founderIcon) }

val founderIntro = tasks.register<Copy>("prepareFounderIntro") {
    from(rootProject.file("admin-platform/static/chef-fundador-intro.mp4"))
    into(layout.buildDirectory.dir("generated/founder-intro/raw"))
    rename { "founder_intro.mp4" }
}
android.sourceSets.getByName("main").res.srcDir(layout.buildDirectory.dir("generated/founder-intro"))
tasks.named("preBuild").configure { dependsOn(founderIntro) }
