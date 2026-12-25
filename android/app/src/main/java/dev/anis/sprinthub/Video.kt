package dev.anis.sprinthub

import android.graphics.Bitmap
import android.media.AudioManager
import android.media.MediaMetadataRetriever
import android.media.MediaPlayer
import android.widget.VideoView
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import java.io.File

/** The first frame: what is shown before the tap, and its shape is the video's. */
fun firstFrame(file: File): Bitmap? = try {
    MediaMetadataRetriever().use {
        it.setDataSource(file.path)
        it.getScaledFrameAtTime(0, MediaMetadataRetriever.OPTION_CLOSEST_SYNC, 960, 960)
    }
} catch (_: RuntimeException) {
    null // not a video, or half of one
}

/** A video on the whole screen: it plays while it is the one shown, else its first frame stands there. */
@Composable
fun BigVideo(folder: File, video: Shown, change: Int, playing: Boolean, sound: Boolean) {
    val loaded = fromFile(folder, video.name, change, ::firstFrame)
    val frame = loaded?.value
    Box(Modifier.fillMaxSize(), Alignment.Center) {
        if (frame == null) {
            if (loaded != null) Words(mediaText("video", video.name, loaded.missing), Modifier.padding(14.dp), Ink.soft)
        } else {
            val box = Modifier.aspectRatio(frame.width.toFloat() / frame.height)
            if (playing) {
                Player(File(folder, video.name), box, sound)
            } else {
                Image(frame.asImageBitmap(), video.caption.ifEmpty { video.name }, box, contentScale = ContentScale.Fit)
            }
        }
    }
}

/** Android's own player, without sound until Anis asks for it. */
@Composable
private fun Player(file: File, modifier: Modifier, sound: Boolean) {
    var player by remember { mutableStateOf<MediaPlayer?>(null) }
    AndroidView(
        { context ->
            VideoView(context).apply {
                // Anis's music goes on: a silent video has no reason to stop it.
                setAudioFocusRequest(AudioManager.AUDIOFOCUS_NONE)
                setOnPreparedListener {
                    it.setVolume(0f, 0f) // before the first frame; update() turns it up
                    player = it
                    start()
                }
                setOnClickListener { if (isPlaying) pause() else start() }
                contentDescription = "Video. Tap to pause or play."
                setVideoPath(file.path)
            }
        },
        modifier,
        onRelease = { it.stopPlayback() },
        update = {
            val volume = if (sound) 1f else 0f
            try {
                player?.setVolume(volume, volume)
            } catch (_: IllegalStateException) {
                // Released while the app was away: the next prepared one gets it.
            }
        },
    )
}
