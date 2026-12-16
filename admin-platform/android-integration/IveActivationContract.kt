package com.ive.play

/** Shared activation contract for ORIGINAL, PRO, PREMIUM and ULTRA HD.
 * A MAC is a server-issued identifier, not proof of an active license.
 * The QR must encode only an authenticated, short-lived activation checkout URL.
 */
object IveActivationContract {
    private val products = setOf("original", "pro", "premium", "ultra_hd")
    private val macPattern = Regex("02(?::[0-9A-F]{2}){5}")
    private val ticketPath = Regex("^/(?:activation-checkout|commercial-activation)#[A-Za-z0-9_-]{43}$")

    /** Public read-only portal information; never a checkout or payment ticket. */
    fun informationalPortal(url: String?): String? = url?.takeIf {
        it in setOf(
            "https://iveplay-activation-homologacao.onrender.com/activation-preview",
            "https://iveplay-painel-homologacao.onrender.com/activation-preview",
            "https://iveplay-painel-homologacao.onrender.com/activation-visual"
        )
    }

    fun validProduct(product: String): Boolean = product in products
    fun validMac(mac: String?): Boolean = mac != null && macPattern.matches(mac)

    fun validOrigin(base: String): Boolean = try {
        val root = java.net.URI(base)
        root.scheme == "https" && root.host != null && root.userInfo == null &&
            root.query == null && root.fragment == null &&
            (root.rawPath.isNullOrEmpty() || root.rawPath == "/")
    } catch (_: Exception) { false }

    fun checkoutUrl(base: String, path: String): String {
        val root = java.net.URI(base)
        require(validOrigin(base)) {
            "Invalid licensing server origin"
        }
        require(ticketPath.matches(path)) { "Invalid authenticated activation ticket" }
        return root.toString().trimEnd('/') + path
    }
}
