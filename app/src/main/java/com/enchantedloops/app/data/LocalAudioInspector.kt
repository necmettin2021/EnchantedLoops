package com.enchantedloops.app.data

import android.content.Context
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Base64
import com.arthenica.ffmpegkit.FFprobeKit
import com.enchantedloops.app.model.CustomTrackAssessment
import com.enchantedloops.app.model.IncompetechPiece
import com.enchantedloops.app.model.SuitabilityStatus
import com.enchantedloops.app.model.ThemeOption
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.File
import java.io.FileOutputStream
import java.util.UUID
import java.util.concurrent.TimeUnit

class LocalAudioInspector(
    private val context: Context,
    private val incompetechRepo: IncompetechRepository
) {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val client = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .build()

    fun inspectAndEvaluate(
        uri: Uri,
        selectedTheme: ThemeOption,
        catalog: List<IncompetechPiece>,
        geminiApiKey: String
    ): CustomTrackAssessment {
        val displayName = resolveFileName(uri)
        val customDir = File(context.filesDir, "custom_tracks").apply { mkdirs() }
        val safeName = "${UUID.randomUUID().toString().take(8)}_${displayName.replace(Regex("[^a-zA-Z0-9._-]"), "_")}"
        val cachedFile = File(customDir, safeName)

        context.contentResolver.openInputStream(uri)?.use { input ->
            FileOutputStream(cachedFile).use { output ->
                input.copyTo(output)
            }
        } ?: throw IllegalStateException("Dosya okunamadı: $displayName")

        var title = ""
        var artist = ""
        var genre = ""
        var comment = ""
        var copyright = ""
        var isrc = ""
        var durationSec = 0.0

        // 1. FFprobe metadata inspection
        val mediaInfoSession = FFprobeKit.getMediaInformation(cachedFile.absolutePath)
        val info = mediaInfoSession.mediaInformation
        if (info != null) {
            durationSec = info.duration?.toDoubleOrNull() ?: 0.0
            val tags = info.tags
            if (tags != null) {
                title = tags.optString("title", "").ifBlank { tags.optString("TITLE", "") }
                artist = tags.optString("artist", "").ifBlank { tags.optString("ARTIST", "") }
                genre = tags.optString("genre", "").ifBlank { tags.optString("GENRE", "") }
                comment = tags.optString("comment", "").ifBlank { tags.optString("COMMENT", "") }
                copyright = tags.optString("copyright", "").ifBlank { tags.optString("COPYRIGHT", "") }
                isrc = tags.optString("isrc", "").ifBlank { tags.optString("ISRC", "") }
            }
        }

        // 2. Fallback MediaMetadataRetriever
        if (durationSec <= 0.0 || title.isBlank() || artist.isBlank()) {
            val mmr = MediaMetadataRetriever()
            try {
                mmr.setDataSource(cachedFile.absolutePath)
                if (durationSec <= 0.0) {
                    val ms = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toDoubleOrNull() ?: 0.0
                    durationSec = ms / 1000.0
                }
                if (title.isBlank()) {
                    title = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_TITLE).orEmpty()
                }
                if (artist.isBlank()) {
                    artist = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_ARTIST).orEmpty()
                }
                if (genre.isBlank()) {
                    genre = mmr.extractMetadata(MediaMetadataRetriever.METADATA_KEY_GENRE).orEmpty()
                }
            } catch (_: Exception) {
            } finally {
                mmr.release()
            }
        }

        // 3. Parse filename if title/artist missing (e.g., "Artist - Track Title.mp3")
        val baseName = displayName.substringBeforeLast('.')
            .replace('_', ' ')
            .replace(Regex("\\s+"), " ")
            .trim()
        if (title.isBlank()) {
            if (baseName.contains(" - ")) {
                val parts = baseName.split(" - ", limit = 2)
                if (artist.isBlank()) artist = parts[0].trim()
                title = parts[1].trim()
            } else {
                title = baseName
            }
        }
        if (artist.isBlank()) artist = "Bilinmeyen Sanatçı"

        // 4. Cross-lookup with Incompetech catalog
        val matchedPiece = incompetechRepo.findMatchingPiece(title, catalog)
            ?: incompetechRepo.findMatchingPiece(baseName, catalog)

        var licenseText = copyright.ifBlank { "Yerel ses dosyası (lisans bilgisini kontrol edin)" }
        var sourceUrl = ""
        var instruments = ""
        if (matchedPiece != null) {
            title = matchedPiece.title
            artist = "Kevin MacLeod"
            if (isrc.isBlank()) isrc = matchedPiece.isrc
            genre = genre.ifBlank { matchedPiece.genre }
            instruments = matchedPiece.instruments
            licenseText = "Creative Commons Attribution 4.0 (https://creativecommons.org/licenses/by/4.0/)"
            sourceUrl = if (matchedPiece.isrc.isNotBlank()) {
                "https://incompetech.com/music/royalty-free/index.html?isrc=${matchedPiece.isrc}"
            } else {
                "https://incompetech.com/music/royalty-free/music.html"
            }
        }

        // 5. Rule-based suitability evaluation
        val hay = "$title $artist $genre $comment $baseName ${matchedPiece?.description.orEmpty()} ${matchedPiece?.feel.orEmpty()}".lowercase()
        val hasExcluded = IncompetechRepository.EXCLUDED_WORDS.any { hay.contains(it) }
        val hasLyricsFlag = IncompetechRepository.LYRIC_WORDS.any { hay.contains(it) } &&
            IncompetechRepository.WORDLESS_SAFE_WORDS.none { hay.contains(it) }

        var status = SuitabilityStatus.SUITABLE
        var reasonTr = if (matchedPiece != null) {
            "Incompetech kataloğunda doğrulandı, sakin loop için uygun."
        } else {
            "Sakin loop birleştirmeye uygun görünüyor."
        }
        var suggestedTheme = detectThemeFromText(hay)
        var analyzedByAi = false

        if (durationSec < 30.0) {
            status = SuitabilityStatus.REJECTED
            reasonTr = "Parça çok kısa (${durationSec.toInt()} sn). En az 30 sn önerilir."
        } else if (hasExcluded) {
            status = SuitabilityStatus.REJECTED
            reasonTr = "Korku/gerilim veya sert içerik etiketi algılandı."
        } else if (hasLyricsFlag) {
            status = SuitabilityStatus.REJECTED
            reasonTr = "Sözlü (vocal/lyrics) parça olabilir, kanal kuralına uymuyor."
        } else if (selectedTheme != ThemeOption.AUTO && suggestedTheme != null &&
            suggestedTheme != selectedTheme &&
            !(selectedTheme == ThemeOption.CHRISTMAS_ALL && suggestedTheme == ThemeOption.CHRISTMAS_CALM)
        ) {
            status = SuitabilityStatus.WARNING
            reasonTr = "Parça daha çok '${suggestedTheme.displayTr}' havasında, yine de eklenebilir."
        }

        // 6. Optional Gemini audio + metadata inspection ("programa sor")
        val trimmedKey = geminiApiKey.trim()
        if (trimmedKey.isNotBlank() && cachedFile.exists() && cachedFile.length() <= 14 * 1024 * 1024L) {
            val aiEval = evaluateWithGemini(trimmedKey, cachedFile, title, artist, genre, durationSec, selectedTheme)
            if (aiEval != null) {
                analyzedByAi = true
                if (aiEval.title.isNotBlank() && matchedPiece == null) title = aiEval.title
                if (aiEval.artist.isNotBlank() && artist == "Bilinmeyen Sanatçı") artist = aiEval.artist
                if (aiEval.genre.isNotBlank()) genre = aiEval.genre
                if (aiEval.instruments.isNotBlank()) instruments = aiEval.instruments
                if (aiEval.licenseHint.isNotBlank() && matchedPiece == null) {
                    licenseText = aiEval.licenseHint
                }
                if (aiEval.suggestedTheme != null) suggestedTheme = aiEval.suggestedTheme
                status = when {
                    !aiEval.suitable || aiEval.hasLyrics || aiEval.isHorrorOrTense -> SuitabilityStatus.REJECTED
                    else -> SuitabilityStatus.SUITABLE
                }
                reasonTr = aiEval.reasonTr
            }
        }

        return CustomTrackAssessment(
            id = UUID.randomUUID().toString(),
            sourceUri = uri,
            cachedPath = cachedFile.absolutePath,
            fileName = displayName,
            title = title,
            artist = artist,
            genre = genre.ifBlank { "Ambient" },
            instruments = instruments,
            durationSec = durationSec,
            licenseText = licenseText,
            sourceUrl = sourceUrl,
            isrc = isrc,
            status = status,
            reasonTr = reasonTr,
            suggestedTheme = suggestedTheme,
            included = status != SuitabilityStatus.REJECTED,
            analyzedByAi = analyzedByAi
        )
    }

    private fun detectThemeFromText(text: String): ThemeOption? {
        return when {
            IncompetechRepository.CHRISTMAS_WORDS.any { text.contains(it) } -> ThemeOption.CHRISTMAS_CALM
            IncompetechRepository.NATURE_WORDS.any { text.contains(it) } -> ThemeOption.NATURE_CALM
            text.contains("piano") -> ThemeOption.CALM_PIANO
            IncompetechRepository.CALM_WORDS.any { text.contains(it) } -> ThemeOption.CALM
            else -> null
        }
    }

    private data class GeminiTrackEval(
        val suitable: Boolean,
        val hasLyrics: Boolean,
        val isHorrorOrTense: Boolean,
        val reasonTr: String,
        val title: String,
        val artist: String,
        val genre: String,
        val instruments: String,
        val licenseHint: String,
        val suggestedTheme: ThemeOption?
    )

    private fun evaluateWithGemini(
        apiKey: String,
        audioFile: File,
        title: String,
        artist: String,
        genre: String,
        durationSec: Double,
        selectedTheme: ThemeOption
    ): GeminiTrackEval? {
        val ext = audioFile.extension.lowercase()
        val mime = when (ext) {
            "wav" -> "audio/wav"
            "ogg" -> "audio/ogg"
            "flac" -> "audio/flac"
            "m4a", "aac" -> "audio/mp4"
            else -> "audio/mp3"
        }

        val audioBytes = audioFile.readBytes()
        val b64 = Base64.encodeToString(audioBytes, Base64.NO_WRAP)

        val prompt = """
            Listen to this audio track and inspect its metadata.
            Filename/Title: "$title", Artist: "$artist", Genre: "$genre", Duration: ${durationSec.toInt()}s.
            Target YouTube channel: "Enchanted Loops" (calm/cozy/sleep/study/ambient instrumental loops, selected theme: "${selectedTheme.displayTr}").
            Rules:
            - Must be wordless / instrumental (wordless choir like "ooh/aah" is okay, sung lyrics are NOT suitable).
            - Must NOT be horror, scary, tense, aggressive, or suspenseful.
            - Identify track title, artist, genre, instruments, and likely license/royalty-free status if recognizable.
            Return strict JSON:
            {
              "suitable": true,
              "hasLyrics": false,
              "isHorrorOrTense": false,
              "reasonTr": "1 sentence explanation in Turkish",
              "title": "clean track title",
              "artist": "artist or creator name if known, else keep current",
              "genre": "music genre",
              "instruments": "main instruments",
              "licenseHint": "credit/license info if known or 'Kullanıcı tarafından sağlanan parça'",
              "suggestedTheme": "calm | christmas calm | nature calm | calm piano"
            }
        """.trimIndent()

        val payload = buildJsonObject {
            put("contents", buildJsonArray {
                add(buildJsonObject {
                    put("parts", buildJsonArray {
                        add(buildJsonObject {
                            put("inlineData", buildJsonObject {
                                put("mimeType", mime)
                                put("data", b64)
                            })
                        })
                        add(buildJsonObject { put("text", prompt) })
                    })
                })
            })
            put("generationConfig", buildJsonObject {
                put("responseMimeType", "application/json")
            })
        }.toString()

        val models = listOf("gemini-3.5-flash-lite", "gemini-3.5-flash-lite")
        for (model in models) {
            val url = "https://generativelanguage.googleapis.com/v1beta/models/$model:generateContent?key=$apiKey"
            val req = Request.Builder()
                .url(url)
                .post(payload.toRequestBody("application/json; charset=utf-8".toMediaType()))
                .build()
            try {
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        if (resp.code == 404) continue
                        return null
                    }
                    val bodyStr = resp.body?.string() ?: return null
                    val root = json.parseToJsonElement(bodyStr).jsonObject
                    val text = root["candidates"]?.jsonArray?.firstOrNull()
                        ?.jsonObject?.get("content")?.jsonObject?.get("parts")
                        ?.jsonArray?.firstOrNull()?.jsonObject?.get("text")
                        ?.jsonPrimitive?.content ?: return null

                    val clean = text.trim()
                        .removePrefix("```json").removePrefix("```").removeSuffix("```").trim()
                    val obj = json.parseToJsonElement(clean).jsonObject
                    val themeStr = obj["suggestedTheme"]?.jsonPrimitive?.content?.lowercase().orEmpty()
                    val mappedTheme = when {
                        themeStr.contains("christmas") -> ThemeOption.CHRISTMAS_CALM
                        themeStr.contains("nature") -> ThemeOption.NATURE_CALM
                        themeStr.contains("piano") -> ThemeOption.CALM_PIANO
                        else -> ThemeOption.CALM
                    }
                    return GeminiTrackEval(
                        suitable = obj["suitable"]?.jsonPrimitive?.content?.toBooleanStrictOrNull() ?: true,
                        hasLyrics = obj["hasLyrics"]?.jsonPrimitive?.content?.toBooleanStrictOrNull() ?: false,
                        isHorrorOrTense = obj["isHorrorOrTense"]?.jsonPrimitive?.content?.toBooleanStrictOrNull() ?: false,
                        reasonTr = obj["reasonTr"]?.jsonPrimitive?.content ?: "Analiz tamamlandı.",
                        title = obj["title"]?.jsonPrimitive?.content.orEmpty(),
                        artist = obj["artist"]?.jsonPrimitive?.content.orEmpty(),
                        genre = obj["genre"]?.jsonPrimitive?.content.orEmpty(),
                        instruments = obj["instruments"]?.jsonPrimitive?.content.orEmpty(),
                        licenseHint = obj["licenseHint"]?.jsonPrimitive?.content.orEmpty(),
                        suggestedTheme = mappedTheme
                    )
                }
            } catch (_: Exception) {
                continue
            }
        }
        return null
    }

    private fun resolveFileName(uri: Uri): String {
        context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
            ?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if (idx >= 0) return cursor.getString(idx) ?: "audio.mp3"
                }
            }
        return uri.lastPathSegment?.substringAfterLast('/') ?: "audio.mp3"
    }
}
