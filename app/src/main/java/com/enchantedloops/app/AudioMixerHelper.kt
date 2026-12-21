package com.enchantedloops.app

import android.os.Environment
import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.ReturnCode
import java.io.File

object AudioMixerHelper {
    fun getOutputDir(): File {
        val dir = File(
            Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
            "EnchantedLoops"
        )
        if (!dir.exists()) dir.mkdirs()
        return dir
    }

    fun mergeTracksToMp3(
        inputFiles: List<File>,
        outputFileName: String,
        targetMinutes: Int,
        onLog: (String) -> Unit
    ): File? {
        if (inputFiles.isEmpty()) return null
        val outFile = File(getOutputDir(), outputFileName)
        val totalSeconds = targetMinutes * 60

        val listFile = File(getOutputDir(), "concat_list.txt")
        listFile.writeText(
            inputFiles.joinToString("\n") { "file '${it.absolutePath.replace("'", "'\\''")}'" },
            Charsets.UTF_8
        )

        val cmd = "-y -f concat -safe 0 -stream_loop -1 -i \"${listFile.absolutePath}\" " +
            "-t $totalSeconds -af \"loudnorm=I=-16:TP=-1.5:LRA=11\" " +
            "-c:a libmp3lame -b:a 256k -ar 44100 \"${outFile.absolutePath}\""

        onLog("Ses birleştiriliyor ($targetMinutes dk, 256 kbps)...")
        val session = FFmpegKit.execute(cmd)
        listFile.delete()

        return if (ReturnCode.isSuccess(session.returnCode)) {
            onLog("Tamamlandı: ${outFile.absolutePath}")
            outFile
        } else {
            onLog("FFmpeg hatası: ${session.failStackTrace ?: "Bilinmeyen hata"}")
            null
        }
    }
}