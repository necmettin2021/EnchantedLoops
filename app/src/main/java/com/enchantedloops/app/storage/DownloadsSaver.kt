package com.enchantedloops.app.storage

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.core.content.FileProvider
import java.io.File
import java.io.FileInputStream

class DownloadsSaver(private val context: Context) {

    data class SavedFiles(
        val audioUri: Uri?,
        val txtUri: Uri?,
        val displayFolder: String
    )

    fun saveOutputs(mp3Source: File, youtubeTxtContent: String): SavedFiles {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            saveViaMediaStore(mp3Source, youtubeTxtContent)
        } else {
            saveLegacyExternal(mp3Source, youtubeTxtContent)
        }
    }

    private fun saveViaMediaStore(mp3Source: File, youtubeTxtContent: String): SavedFiles {
        val resolver = context.contentResolver
        val relPath = "${Environment.DIRECTORY_DOWNLOADS}/EnchantedLoops"

        deleteExistingIfOwned(relPath, "muzik.mp3")
        deleteExistingIfOwned(relPath, "youtube.txt")

        val mp3Values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, "muzik.mp3")
            put(MediaStore.MediaColumns.MIME_TYPE, "audio/mpeg")
            put(MediaStore.MediaColumns.RELATIVE_PATH, relPath)
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val mp3Uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, mp3Values)
            ?: throw IllegalStateException("İndirilenler klasörüne muzik.mp3 kaydedilemedi.")

        resolver.openOutputStream(mp3Uri)?.use { out ->
            FileInputStream(mp3Source).use { input ->
                input.copyTo(out)
            }
        }
        mp3Values.clear()
        mp3Values.put(MediaStore.MediaColumns.IS_PENDING, 0)
        resolver.update(mp3Uri, mp3Values, null, null)

        val txtValues = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, "youtube.txt")
            put(MediaStore.MediaColumns.MIME_TYPE, "text/plain")
            put(MediaStore.MediaColumns.RELATIVE_PATH, relPath)
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val txtUri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, txtValues)
        if (txtUri != null) {
            resolver.openOutputStream(txtUri)?.use { out ->
                out.write(youtubeTxtContent.toByteArray(Charsets.UTF_8))
            }
            txtValues.clear()
            txtValues.put(MediaStore.MediaColumns.IS_PENDING, 0)
            resolver.update(txtUri, txtValues, null, null)
        }

        return SavedFiles(
            audioUri = mp3Uri,
            txtUri = txtUri,
            displayFolder = "İndirilenler/EnchantedLoops"
        )
    }

    private fun deleteExistingIfOwned(relPath: String, displayName: String) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return
        try {
            val resolver = context.contentResolver
            val selection = "${MediaStore.MediaColumns.RELATIVE_PATH} LIKE ? AND ${MediaStore.MediaColumns.DISPLAY_NAME} = ?"
            val args = arrayOf("$relPath%", displayName)
            resolver.query(
                MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                arrayOf(MediaStore.MediaColumns._ID),
                selection,
                args,
                null
            )?.use { cursor ->
                val idCol = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns._ID)
                while (cursor.moveToNext()) {
                    val id = cursor.getLong(idCol)
                    val uri = Uri.withAppendedPath(MediaStore.Downloads.EXTERNAL_CONTENT_URI, id.toString())
                    resolver.delete(uri, null, null)
                }
            }
        } catch (_: Exception) {
        }
    }

    @Suppress("DEPRECATION")
    private fun saveLegacyExternal(mp3Source: File, youtubeTxtContent: String): SavedFiles {
        val downloadsDir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
        val outDir = File(downloadsDir, "EnchantedLoops").apply { mkdirs() }

        val mp3Dest = File(outDir, "muzik.mp3")
        mp3Source.copyTo(mp3Dest, overwrite = true)

        val txtDest = File(outDir, "youtube.txt")
        txtDest.writeText(youtubeTxtContent, Charsets.UTF_8)

        val authority = "${context.packageName}.fileprovider"
        val mp3Uri = FileProvider.getUriForFile(context, authority, mp3Dest)
        val txtUri = FileProvider.getUriForFile(context, authority, txtDest)

        return SavedFiles(
            audioUri = mp3Uri,
            txtUri = txtUri,
            displayFolder = "İndirilenler/EnchantedLoops"
        )
    }
}
