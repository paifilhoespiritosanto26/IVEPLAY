package com.ive.play

import org.junit.Assert.*
import org.junit.Test

class IveVodAddressTest {
    private val host = "https://media.example.org:8443/base"
    @Test fun buildsMovieAndEpisodePaths() {
        assertEquals("$host/movie/u/p/17.mp4", IveVodAddress.build(host, "u/p", "movie", "17", "mp4"))
        assertEquals("$host/series/u/p/22.mkv", IveVodAddress.build(host, "u/p", "series", "22", "mkv"))
    }
    @Test fun normalizesMissingExtension() {
        for (ext in listOf(null, "", "null", "NULL", " .mp4 ")) {
            assertEquals("$host/movie/u/p/17.mp4", IveVodAddress.build(host, "u/p", "movie", "17", ext))
        }
        assertNull(IveVodAddress.build(host, "u/p", "series", "null", "mp4"))
        assertNull(IveVodAddress.build(host, "u/p", "series", "../22", "mp4"))
        assertNull(IveVodAddress.build(host, "u/p", "movie", "17", "mp4?bad=1"))
    }
    @Test fun encodesSpacesForPathSegments() {
        assertEquals("$host/movie/first%20last/a%2Bb%2Fc/17.mp4",
            IveVodAddress.build(host, "first+last/a%2Bb%2Fc", "movie", "17", "mp4"))
    }
    @Test fun keepsLiveAndUntrustedHostsOutOfVodBuilder() {
        assertNull(IveVodAddress.build("https://user@media.example.org", "u/p", "movie", "17", "mp4"))
        assertNull(IveVodAddress.build(host + "?x=1", "u/p", "movie", "17", "mp4"))
        assertNull(IveVodAddress.build(host, "u/p", "live", "17", "ts"))
    }
}
