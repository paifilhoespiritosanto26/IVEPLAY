package com.ive.play

import org.junit.Assert.assertEquals
import org.junit.Test

class IveVodRecoveryTest {
    private fun classify(s: String): IveVodRecovery.Format {
        val data = s.toByteArray()
        return IveVodRecovery.classify(data, data.size)
    }
    @Test fun distinguishesManifestFromNonVideoResponse() {
        assertEquals(IveVodRecovery.Format.HLS, classify("#EXTM3U\n#EXT-X-VERSION:3\n"))
        assertEquals(IveVodRecovery.Format.DASH, classify("<?xml version=\"1.0\"?><MPD xmlns=\"urn:mpeg:dash:schema:mpd:2011\">"))
        assertEquals(IveVodRecovery.Format.HTML, classify("<!DOCTYPE html><html>"))
        assertEquals(IveVodRecovery.Format.JSON, classify("{\"error\":\"not available\"}"))
        assertEquals(IveVodRecovery.Format.UNKNOWN, classify("#EXTM3U\n#EXTINF:0,Title\n"))
    }
}
