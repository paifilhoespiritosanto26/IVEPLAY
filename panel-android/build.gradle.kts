plugins { id("com.android.application"); id("com.google.gms.google-services") version "4.4.2" }
dependencies { implementation(project(":chef-fcm")) }
android {
    namespace = "com.iveplay.fundador"
    compileSdk = 35
    buildToolsVersion = "35.0.0"
    defaultConfig {
        applicationId = "com.iveplay.fundador.alertas"
        minSdk = 23
        targetSdk = 35
        versionCode = 12
        versionName = "1.4.7"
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
dependencies { testImplementation("junit:junit:4.13.2") }
android.testOptions.unitTests.isIncludeAndroidResources = true
dependencies { testImplementation("org.robolectric:robolectric:4.14.1") }
tasks.withType<Test>().configureEach {
    systemProperty("robolectric.dependency.repo.url", "https://repo.maven.apache.org/maven2")
    testLogging { exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
}
