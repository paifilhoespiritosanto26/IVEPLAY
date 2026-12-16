package com.ive.play

import android.graphics.SurfaceTexture
import android.view.Surface
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.exoplayer.ExoPlayer
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

@RunWith(AndroidJUnit4::class)
class IvePlaybackRegressionTest {
    private val host = "http://10.0.2.2:8765"
    @Test fun movieMp4Renders() = verify(requireNotNull(IveVodAddress.build(host, "test/test", "movie", "1", " .mp4 ")))
    @Test fun episodeMkvRenders() = verify(requireNotNull(IveVodAddress.build(host, "test/test", "series", "2", "mkv")))
    @Test fun missingMovieExtensionRenders() = verify(requireNotNull(IveVodAddress.build(host, "test/test", "movie", "1", null)))

    @Test fun hlsWithMovieExtensionRenders() = verify(requireNotNull(IveVodAddress.build(host, "test/test", "movie", "3", "mp4")))

    private fun verify(url: String) {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val firstFrame = CountDownLatch(1)
        val failure = AtomicReference<String?>(null)
        var player: ExoPlayer? = null
        var texture: SurfaceTexture? = null
        var surface: Surface? = null
        try {
            instrumentation.runOnMainSync {
                val t = SurfaceTexture(false).apply { setDefaultBufferSize(320, 180) }
                texture = t
                val s = Surface(t)
                surface = s
                val recovery = IveVodRecovery(url)
                val engine = IvePlaybackEngine.create(instrumentation.targetContext, recovery)
                player = engine
                engine.setVideoSurface(s)
                engine.addListener(object : Player.Listener {
                    override fun onRenderedFirstFrame() { firstFrame.countDown() }
                    override fun onPlayerError(error: PlaybackException) {
                        if (recovery.retry(engine, error)) return
                        failure.set(error.errorCodeName)
                        firstFrame.countDown()
                    }
                })
                engine.setMediaItem(MediaItem.fromUri(url))
                engine.prepare()
                engine.playWhenReady = true
            }
            assertTrue("No decoded video frame within 45 seconds", firstFrame.await(45, TimeUnit.SECONDS))
            assertNull("Playback error", failure.get())
            Thread.sleep(750)
            instrumentation.runOnMainSync {
                assertTrue("Playback did not advance", (player?.currentPosition ?: 0L) > 0L)
            }
            assertNull("Playback error after first frame", failure.get())
        } finally {
            instrumentation.runOnMainSync {
                player?.release()
                surface?.release()
                texture?.release()
            }
        }
    }
}
