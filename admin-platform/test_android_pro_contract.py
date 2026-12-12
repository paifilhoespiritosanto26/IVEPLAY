"""Static contract for isolated PRO licensing; no network or Firestore writes."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

class AndroidProContractTests(unittest.TestCase):
    def test_pro_launcher_identity(self):
        manifest = (ROOT / "app/src/main/AndroidManifest.xml").read_text()
        main = (ROOT / "app/src/main/java/com/ive/play/MainActivity.kt").read_text()
        self.assertIn('android:label="IVEPLAY PRO"', manifest)
        self.assertIn('contentDescription = "IVEPLAY PRO"', main)
        self.assertNotIn('contentDescription = "IVEPLAY ORIGINAL"', main)

    def test_pro_product_is_used(self):
        main = (ROOT / "app/src/main/java/com/ive/play/MainActivity.kt").read_text()
        self.assertIn('IveLicenseClient(this, BuildConfig.LICENSE_PILOT_URL, "pro") { IveAppCheckEnrollment.token(this) }', main)
        self.assertNotIn('IveLicenseClient(this, BuildConfig.LICENSE_PILOT_URL, "original")', main)

    def test_technical_build_fails_closed_without_server(self):
        main = (ROOT / "app/src/main/java/com/ive/play/MainActivity.kt").read_text()
        self.assertIn('if (BuildConfig.LICENSE_PILOT_URL.isEmpty())', main)
        self.assertIn('Acesso bloqueado até a homologação.', main)
        self.assertIn('xtreamLogin(showEntry = true)', main)

    def test_alternate_navigation_requires_verified_session(self):
        main = (ROOT / "app/src/main/java/com/ive/play/MainActivity.kt").read_text()
        self.assertIn('private var verifiedLicenseForSession = false', main)
        self.assertIn('verifiedLicenseForSession = allowed', main)
        self.assertIn('BuildConfig.LICENSE_PILOT_URL.isNotEmpty() && !verifiedLicenseForSession', main)
        self.assertNotIn('BuildConfig.DEBUG && !verifiedLicenseForSession', main)
        self.assertNotIn('BuildConfig.DEBUG && BuildConfig.LICENSE_PILOT_URL.isNotEmpty()', main)
        self.assertIn('if (!verifiedLicenseForSession)', main)

    def test_app_check_enrollment_is_required(self):
        main = (ROOT / "app/src/main/java/com/ive/play/MainActivity.kt").read_text()
        attestation = (ROOT / "admin-platform/android-integration/IveAppCheckEnrollment.kt").read_text()
        self.assertIn("IveAppCheckEnrollment.token(this)", main)
        self.assertIn("PlayIntegrityAppCheckProviderFactory.getInstance()", attestation)
        self.assertIn("getAppCheckToken(false)", attestation)
        self.assertIn("ENROLLMENT_FIREBASE_PROJECT_ID", attestation)

    def test_response_requires_pro_app(self):
        controller = (ROOT / "admin-platform/android-integration/IveActivationController.kt").read_text()
        self.assertIn('state.optString("app") == "pro" && state.getBoolean("active")', controller)
        self.assertIn('state.optString("license_kind") == "founder_permanent"', controller)

    def test_homologation_does_not_offer_unsupported_trial(self):
        controller = (ROOT / "admin-platform/android-integration/IveActivationController.kt").read_text()
        panel = (ROOT / "admin-platform/android-integration/IveActivationPanel.kt").read_text()
        self.assertNotIn("client.startTrial()", controller)
        self.assertIn("trialAvailable = false", controller)
        self.assertIn("trialButton.visibility = View.GONE", panel)

    def test_debug_package_is_separate_and_endpoint_opt_in(self):
        gradle = (ROOT / "app/build.gradle.kts").read_text()
        self.assertIn('applicationIdSuffix = ".technical"', gradle)
        self.assertIn('providers.gradleProperty("iveLicensePilotUrl").orElse("").get()', gradle)
        release_block = gradle.split("        release {", 1)[1].split("\n        }", 1)[0]
        self.assertIn('buildConfigField("String", "LICENSE_PILOT_URL", "\\\"\\\"")', release_block)
        self.assertIn('buildConfigField("String", "ENROLLMENT_FIREBASE_APP_ID", "\\\"\\\"")', release_block)
        self.assertIn('buildConfigField("String", "ENROLLMENT_FIREBASE_API_KEY", "\\\"\\\"")', release_block)
        self.assertIn('buildConfigField("String", "ENROLLMENT_FIREBASE_SENDER_ID", "\\\"\\\"")', release_block)
        self.assertIn('buildConfigField("String", "ENROLLMENT_FIREBASE_PROJECT_ID", "\\\"\\\"")', release_block)

if __name__ == "__main__":
    unittest.main()
