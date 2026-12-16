package com.ive.play

import org.junit.Assert.*
import org.junit.Test

class IveActivationContractTest {
    private val token = "A".repeat(43)
    private val path = "/activation-checkout#" + token

    @Test fun productsAreExplicit() {
        for (product in listOf("original", "pro", "premium", "ultra_hd")) {
            assertTrue(IveActivationContract.validProduct(product))
        }
        for (product in listOf("", "PRO", "adult", "unknown")) {
            assertFalse(IveActivationContract.validProduct(product))
        }
    }

    @Test fun macMustBeServerFormat() {
        assertTrue(IveActivationContract.validMac("02:CC:13:F9:99:BE"))
        for (mac in listOf(null, "", "02:cc:13:f9:99:be", "00:CC:13:F9:99:BE", "02:CC:13:F9:99")) {
            assertFalse(IveActivationContract.validMac(mac))
        }
    }

    @Test fun distinctCheckoutHostMustBeStrictHttpsOrigin() {
        assertTrue(IveActivationContract.validOrigin("https://checkout.example.org"))
        assertTrue(IveActivationContract.validOrigin("https://checkout.example.org/"))
        for (invalid in listOf("http://checkout.example.org", "https://user@checkout.example.org",
            "https://checkout.example.org/path", "https://checkout.example.org?x=1",
            "https://checkout.example.org/#fragment", "not a URL")) {
            assertFalse(IveActivationContract.validOrigin(invalid))
        }
    }

    @Test fun checkoutUsesOnlyValidHttpsOriginAndTicket() {
        assertEquals("https://example.org" + path, IveActivationContract.checkoutUrl("https://example.org/", path))
        for (base in listOf("http://example.org", "https://user@example.org", "https://example.org/other", "https://example.org?x=1", "https://example.org/#fragment")) {
            expectRejected { IveActivationContract.checkoutUrl(base, path) }
        }
        for (badPath in listOf("/activation-visual", "/activation-checkout", "/activation-checkout#short", "//evil.org", "/activation-checkout#" + "A".repeat(44))) {
            expectRejected { IveActivationContract.checkoutUrl("https://example.org", badPath) }
        }
    }

    @Test fun commercialTicketAcceptsOnlyAuthenticatedFragment() {
        val commercial = "/commercial-activation#" + token
        assertEquals("https://example.org" + commercial,
            IveActivationContract.checkoutUrl("https://example.org", commercial))
        for (bad in listOf("/commercial-activation", "/commercial-activation#short",
            "/commercial-activation?ticket=" + token, "/commercial-activation#" + "A".repeat(44),
            "//evil.org/commercial-activation#" + token, "/activation-preview#" + token)) {
            expectRejected { IveActivationContract.checkoutUrl("https://example.org", bad) }
        }
    }

    @Test fun informationalPortalIsExplicitAndNeverACheckout() {
        for (url in listOf(
            "https://iveplay-activation-homologacao.onrender.com/activation-preview",
            "https://iveplay-painel-homologacao.onrender.com/activation-preview",
            "https://iveplay-painel-homologacao.onrender.com/activation-visual"
        )) assertEquals(url, IveActivationContract.informationalPortal(url))
        for (url in listOf(null, "", "http://iveplay-painel-homologacao.onrender.com/activation-preview",
            "https://evil.example/activation-preview",
            "https://iveplay-painel-homologacao.onrender.com/activation-preview?mac=example",
            "https://iveplay-painel-homologacao.onrender.com/activation-preview#token",
            "https://iveplay-painel-homologacao.onrender.com/activation-checkout#" + token,
            "https://iveplay-painel-homologacao.onrender.com/commercial-activation#" + token
        )) assertNull(IveActivationContract.informationalPortal(url))
    }

    private fun expectRejected(block: () -> Unit) {
        try {
            block()
            fail("Invalid activation input was accepted")
        } catch (_: IllegalArgumentException) {
            // Required validation.
        }
    }
}
