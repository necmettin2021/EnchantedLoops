package com.enchantedloops.app.audio

import android.content.Context
import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.FFprobeKit
import com.arthenica.ffmpegkit.ReturnCode
import com.enchantedloops.app.model.TimelinePlacement
import com.enchantedloops.app.model.TrackEntry
import java.io.File
import java.util.Locale

class AudioMerger(private val context: Context) {

    companion object {
        private const val CROSSFADE_SEC = 3.0
        private const val FADE_OUT_SEC = 6.0
        private const val CHUNK_SIZE = 8
    }

    data class MergeOutput(
        val mp3File: File,
        val timeline: List<TimelinePlacement>,
        val targetSeconds: Int
    )

    fun buildAudio(
        poolTracks: List<TrackEntry>,
        targetSeconds: Int,
        onStatus: (String, Float) -> Unit
    ): MergeOutput {
        if (poolTracks.isEmpty()) {
            throw IllegalStateException("Birleştirilecek parça listesi boş.")
        }

        val workDir = File(context.cacheDir, "ffmpeg_work").apply {
            if (exists()) deleteRecursively()
            mkdirs()
        }

        // Step 1: Normalize each unique track (loudnorm=-18 LUFS, 44100 Hz, stereo) to lossless FLAC
        val normalizedById = LinkedHashMap<String, Pair<File, Double>>()
        val uniqueTracks = poolTracks.distinctBy { it.id }

        uniqueTracks.forEachIndexed { idx, track ->
            val progress = 0.45f + (0.25f * (idx.toFloat() / uniqueTracks.size.coerceAtLeast(1)))
            onStatus("Ses dengeleniyor (${idx + 1}/${uniqueTracks.size}): ${track.title}", progress)

            val normFile = File(workDir, "norm_$idx.flac")
            val cmd = listOf(
                "-y",
                "-i", quoteArg(track.localFilePath),
                "-vn",
                "-af", "loudnorm=I=-18:TP=-1.5:LRA=11,aresample=44100",
                "-ar", "44100",
                "-ac", "2",
                "-c:a", "flac",
                quoteArg(normFile.absolutePath)
            ).joinToString(" ")

            val session = FFmpegKit.execute(cmd)
            if (!ReturnCode.isSuccess(session.returnCode) || !normFile.exists()) {
                throw IllegalStateException(
                    "Parça işlenemedi (${track.title}): ${session.failStackTrace ?: session.output?.takeLast(240)}"
                )
            }

            val exactDur = probeDurationSeconds(normFile).coerceAtLeast(10.0)
            normalizedById[track.id] = normFile to exactDur
        }

        // Step 2: Build randomized sequence with no consecutive duplicate tracks
        val sequence = mutableListOf<TrackEntry>()
        val timeline = mutableListOf<TimelinePlacement>()
        var coveredSec = 0.0
        var lastTrackId: String? = null
        var availablePool = poolTracks.shuffled().toMutableList()

        // Ensure we exceed targetSeconds enough to cleanly trim + crossfade
        while (coveredSec < targetSeconds.toDouble() + CROSSFADE_SEC) {
            if (availablePool.isEmpty()) {
                availablePool = poolTracks.shuffled().toMutableList()
            }
            val pickIdx = if (availablePool.size > 1 && availablePool[0].id == lastTrackId) 1 else 0
            val chosen = availablePool.removeAt(pickIdx)
            val normInfo = normalizedById[chosen.id]
                ?: throw IllegalStateException("Normalize edilmiş parça bulunamadı: ${chosen.title}")
            val dur = normInfo.second

            val startSec = if (sequence.isEmpty()) 0.0 else (coveredSec)
            val updatedTrack = chosen.copy(
                localFilePath = normInfo.first.absolutePath,
                durationSec = dur
            )
            sequence.add(updatedTrack)
            timeline.add(TimelinePlacement(track = updatedTrack, startSec = startSec, durationSec = dur))

            coveredSec = if (sequence.size == 1) {
                dur
            } else {
                coveredSec + dur - CROSSFADE_SEC
            }
            lastTrackId = chosen.id
        }

        // Step 3: Merge with 3s acrossfade (chunked if > CHUNK_SIZE for low RAM safety)
        onStatus("Parçalar 3 sn geçişle birleştiriliyor (${sequence.size} parça)...", 0.78f)
        val outMp3 = File(workDir, "muzik.mp3")

        if (sequence.size <= CHUNK_SIZE) {
            runCrossfadeCommand(
                inputFiles = sequence.map { File(it.localFilePath) },
                outputFile = outMp3,
                applyTrimAndFadeOut = true,
                targetSeconds = targetSeconds,
                isFinalMp3 = true
            )
        } else {
            val chunks = sequence.chunked(CHUNK_SIZE)
            val chunkFiles = mutableListOf<File>()
            chunks.forEachIndexed { cIdx, chunk ->
                val chunkProgress = 0.75f + (0.15f * (cIdx.toFloat() / chunks.size))
                onStatus("Bölüm birleştiriliyor (${cIdx + 1}/${chunks.size})...", chunkProgress)
                val chunkOut = File(workDir, "chunk_$cIdx.flac")
                if (chunk.size == 1) {
                    File(chunk[0].localFilePath).copyTo(chunkOut, overwrite = true)
                } else {
                    runCrossfadeCommand(
                        inputFiles = chunk.map { File(it.localFilePath) },
                        outputFile = chunkOut,
                        applyTrimAndFadeOut = false,
                        targetSeconds = targetSeconds,
                        isFinalMp3 = false
                    )
                }
                chunkFiles.add(chunkOut)
            }

            onStatus("Son MP3 dosyası oluşturuluyor (256 kbps)...", 0.92f)
            runCrossfadeCommand(
                inputFiles = chunkFiles,
                outputFile = outMp3,
                applyTrimAndFadeOut = true,
                targetSeconds = targetSeconds,
                isFinalMp3 = true
            )
        }

        if (!outMp3.exists() || outMp3.length() < 10_000L) {
            throw IllegalStateException("Çıktı muzik.mp3 dosyası oluşturulamadı.")
        }

        // Clean up temporary FLAC intermediates immediately, keep muzik.mp3 until saved
        workDir.listFiles()?.forEach { f ->
            if (f.name != "muzik.mp3") f.delete()
        }

        return MergeOutput(
            mp3File = outMp3,
            timeline = timeline,
            targetSeconds = targetSeconds
        )
    }

    private fun runCrossfadeCommand(
        inputFiles: List<File>,
        outputFile: File,
        applyTrimAndFadeOut: Boolean,
        targetSeconds: Int,
        isFinalMp3: Boolean
    ) {
        val inputsArgs = inputFiles.flatMap { listOf("-i", quoteArg(it.absolutePath)) }

        val filterChain = StringBuilder()
        if (inputFiles.size == 1) {
            filterChain.append("[0:a]anull[merged]")
        } else {
            var prevLabel = "[0:a]"
            for (i in 1 until inputFiles.size) {
                val outLabel = if (i == inputFiles.size - 1) "[merged]" else "[m$i]"
                filterChain.append("${prevLabel}[$i:a]acrossfade=d=3:c1=tri:c2=tri${outLabel}")
                if (i < inputFiles.size - 1) filterChain.append(";")
                prevLabel = outLabel
            }
        }

        val finalLabel = if (applyTrimAndFadeOut) {
            val fadeStart = (targetSeconds - FADE_OUT_SEC).coerceAtLeast(0.0)
            val fadeStartStr = String.format(Locale.US, "%.2f", fadeStart)
            filterChain.append(";[merged]atrim=0:${targetSeconds},asetpts=PTS-STARTPTS,afade=t=out:st=${fadeStartStr}:d=6[outa]")
            "[outa]"
        } else {
            "[merged]"
        }

        val codecArgs = if (isFinalMp3) {
            listOf("-c:a", "libmp3lame", "-b:a", "256k")
        } else {
            listOf("-c:a", "flac")
        }

        val fullCmd = (listOf("-y") +
            inputsArgs +
            listOf("-filter_complex", quoteArg(filterChain.toString()), "-map", finalLabel) +
            codecArgs +
            listOf(quoteArg(outputFile.absolutePath))).joinToString(" ")

        val session = FFmpegKit.execute(fullCmd)
        if (!ReturnCode.isSuccess(session.returnCode) || !outputFile.exists()) {
            throw IllegalStateException(
                "FFmpeg birleştirme hatası: ${session.output?.takeLast(350) ?: session.failStackTrace}"
            )
        }
    }

    private fun probeDurationSeconds(file: File): Double {
        val info = FFprobeKit.getMediaInformation(file.absolutePath).mediaInformation
        return info?.duration?.toDoubleOrNull() ?: 0.0
    }

    private fun quoteArg(arg: String): String {
        val escaped = arg.replace("\"", "\\\"")
        return "\"$escaped\""
    }
}
