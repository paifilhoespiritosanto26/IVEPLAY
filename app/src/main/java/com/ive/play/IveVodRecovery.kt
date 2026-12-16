package com.ive.play

import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.PlaybackException
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import androidx.media3.exoplayer.ExoPlayer

/** Observe the bytes already read by Media3. No additional HTTP probe, URL rewrite or credential logging. */
@androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
class IveVodRecovery(private val url: String) {
    enum class Format { UNKNOWN, HLS, DASH, HTML, JSON, MP4, MKV }
    @Volatile private var format = Format.UNKNOWN
    private var attempted = false

    companion object {
        fun classify(bytes: ByteArray, length: Int): Format {
            if (length >= 8 && String(bytes, 4, 4, Charsets.US_ASCII) == "ftyp") return Format.MP4
            if (length >= 4 && bytes[0] == 0x1a.toByte() && bytes[1] == 0x45.toByte() &&
                bytes[2] == 0xdf.toByte() && bytes[3] == 0xa3.toByte()) return Format.MKV
            val text = String(bytes, 0, length, Charsets.UTF_8).trimStart('\uFEFF', ' ', '\r', '\n', '\t')
            val lower = text.lowercase(java.util.Locale.ROOT)
            return when {
                text.startsWith("#EXTM3U") && text.contains("#EXT-X-") -> Format.HLS
                (lower.startsWith("<?xml") || lower.startsWith("<mpd")) && Regex("<mpd(?:\\s|>)").containsMatchIn(lower) -> Format.DASH
                lower.startsWith("<!doctype html") || lower.startsWith("<html") -> Format.HTML
                text.startsWith("{") || text.startsWith("[") -> Format.JSON
                else -> Format.UNKNOWN
            }
        }
    }

    fun wrap(base: DataSource.Factory): DataSource.Factory = DataSource.Factory {
        val delegate = base.createDataSource()
        object : DataSource by delegate {
            private val prefix = ByteArray(2048)
            private var count = 0
            private var capture = false
            override fun open(dataSpec: DataSpec): Long {
                count = 0
                capture = dataSpec.position == 0L && dataSpec.uri.toString() == url && format == Format.UNKNOWN
                return delegate.open(dataSpec)
            }
            override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
                val n = delegate.read(buffer, offset, length)
                if (capture && n > 0 && count < prefix.size) {
                    val take = minOf(n, prefix.size - count)
                    buffer.copyInto(prefix, count, offset, offset + take)
                    count += take
                    val observed = classify(prefix, count)
                    if (observed != Format.UNKNOWN) {
                        format = observed
                        capture = false
                    }
                }
                return n
            }
            override fun close() {
                capture = false
                prefix.fill(0)
                delegate.close()
            }
        }
    }

    fun retry(player: ExoPlayer, error: PlaybackException): Boolean {
        if (attempted || error.errorCode != PlaybackException.ERROR_CODE_PARSING_CONTAINER_UNSUPPORTED) return false
        val mime = when (format) {
            Format.HLS -> MimeTypes.APPLICATION_M3U8
            Format.DASH -> MimeTypes.APPLICATION_MPD
            else -> return false
        }
        attempted = true
        player.setMediaItem(MediaItem.Builder().setUri(url).setMimeType(mime).build())
        player.prepare()
        return true
    }

    fun description(): String = when (format) {
        Format.HTML -> "HTML (página, não vídeo)"
        Format.JSON -> "JSON (resposta de dados, não vídeo)"
        Format.HLS -> "HLS / M3U8"
        Format.DASH -> "DASH / MPD"
        Format.MP4 -> "MP4"
        Format.MKV -> "Matroska / MKV"
        Format.UNKNOWN -> "não identificado"
    }
}
