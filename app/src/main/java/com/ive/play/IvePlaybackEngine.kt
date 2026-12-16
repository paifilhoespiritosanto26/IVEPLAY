package com.ive.play

import android.content.Context
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory

/** Same media transport and decoders for the UI and Android playback regression tests.
 * License checks remain in MainActivity before playback. */
object IvePlaybackEngine {
    @androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
    fun create(context: Context, recovery: IveVodRecovery? = null): ExoPlayer {
        val http = DefaultHttpDataSource.Factory()
            .setUserAgent("IVEPLAY/2.0")
            .setAllowCrossProtocolRedirects(true)
            .setConnectTimeoutMs(15000)
            .setReadTimeoutMs(30000)
        val base = DefaultDataSource.Factory(context, http)
        val source = DefaultMediaSourceFactory(context)
            .setDataSourceFactory(if (recovery == null) base else recovery.wrap(base))
        return ExoPlayer.Builder(context).setMediaSourceFactory(source).build()
    }
}
