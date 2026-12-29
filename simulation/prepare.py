"""Prepare an ephemeral, networkless debug build only on the test runner."""
from pathlib import Path
from shutil import copyfile
def patch(path, old, new):
    p=Path(path)
    s=p.read_text()
    assert s.count(old)==1,old
    p.write_text(s.replace(old,new))
client="admin-platform/android-integration/IveLicenseClient.kt"
activity="app/src/main/java/com/ive/play/MainActivity.kt"
patch(client, 'return callOnce(path, method, data, authenticated, enrollmentToken)', 'return Fixture.respond(path, method, data)')
patch(activity, 'val connection = openCatalogConnection(link, connectMs, readMs, agent)', 'return Fixture.download(link)\n        val connection = openCatalogConnection(link, connectMs, readMs, agent)')
patch('app/build.gradle.kts','applicationId = "com.ive.play.ultrahd"','applicationId = "com.ive.play.ultrahd.simulation"')
manifest=Path('app/src/debug/AndroidManifest.xml')
manifest.parent.mkdir(parents=True,exist_ok=True)
manifest.write_text('<manifest xmlns:android="http://schemas.android.com/apk/res/android" xmlns:tools="http://schemas.android.com/tools"><uses-permission android:name="android.permission.INTERNET" tools:node="remove"/></manifest>')
copyfile('simulation/Fixture.kt','app/src/main/java/com/ive/play/Fixture.kt')
Path('app/src/androidTest/java/com/ive/play').mkdir(parents=True,exist_ok=True)
copyfile('simulation/RecoveryTest.kt','app/src/androidTest/java/com/ive/play/RecoveryTest.kt')
patch('app/build.gradle.kts','        release {','''        debug {
            buildConfigField("String", "LICENSE_PILOT_URL", "\\"https://fixture.invalid\\"")
        }
        release {''')

patch("app/build.gradle.kts","        applicationId = ", '        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"\n        applicationId = ')
patch("app/build.gradle.kts","dependencies {", 'dependencies {\n    androidTestImplementation("androidx.test:runner:1.6.2")\n    androidTestImplementation("androidx.test.ext:junit:1.2.1")')
