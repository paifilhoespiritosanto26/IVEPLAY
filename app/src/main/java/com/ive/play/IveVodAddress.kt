package com.ive.play

/** VOD addresses use the existing Xtream server, never an arbitrary direct_source host. */
object IveVodAddress {
    fun build(host: String, credentials: String, kind: String, id: String, extension: String?): String? {
        if (kind !in setOf("movie", "series")) return null
        val root = try { java.net.URI(host) } catch (_: Exception) { return null }
        if (root.scheme?.lowercase() !in setOf("http", "https") || root.host == null ||
            root.userInfo != null || root.rawQuery != null || root.rawFragment != null) return null
        val parts = credentials.split('/')
        if (parts.size != 2 || parts.any { it.isBlank() || it.contains('?') || it.contains('#') }) return null
        val safeId = id.trim()
        if (!safeId.matches(Regex("[A-Za-z0-9_-]+")) || safeId.equals("null", true)) return null
        val pathCredentials = parts.joinToString("/") { it.replace("+", "%20") }
        val raw = extension.orEmpty().trim().removePrefix(".")
        val ext = if (raw.isBlank() || raw.equals("null", true)) "mp4" else raw
        if (!ext.matches(Regex("[A-Za-z0-9]{1,12}"))) return null
        return host.trimEnd('/') + "/" + kind + "/" + pathCredentials + "/" + safeId + "." + ext
    }
}
