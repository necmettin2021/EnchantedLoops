package com.enchantedloops.app.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Base64
import com.enchantedloops.app.model.SceneAnalysisResult
import com.enchantedloops.app.model.ThemeOption
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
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
import java.io.ByteArrayOutputStream
import java.util.concurrent.TimeUnit
import kotlin.math.roundToInt

class SceneAnalyzer(private val context: Context) {

    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val client = OkHttpClient.Builder()
        .connectTimeout(25, TimeUnit.SECONDS)
        .readTimeout(45, TimeUnit.SECONDS)
        .build()

    fun resolveDisplayName(uri: Uri): String {
        context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
            ?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if (idx >= 0) return cursor.getString(idx) ?: "cozy_loop"
                }
            }
        return uri.lastPathSegment?.substringAfterLast('/') ?: "cozy_loop"
    }

    fun isVideoUri(uri: Uri, filename: String): Boolean {
        val mime = context.contentResolver.getType(uri)?.lowercase().orEmpty()
        if (mime.startsWith("video/")) return true
        if (mime.startsWith("image/")) return false
        val ext = filename.substringAfterLast('.', "").lowercase()
        return ext in setOf("mp4", "mov", "mkv", "webm", "avi", "m4v")
    }

    fun filenameToSceneTitle(filename: String): String {
        val base = filename.substringBeforeLast('.')
        val cleaned = base.replace('_', ' ').replace('-', ' ')
            .replace(Regex("\\s+"), " ")
            .trim()
        if (cleaned.isBlank()) return "Cozy Animated Room"
        return cleaned.split(" ").joinToString(" ") { word ->
            word.replaceFirstChar { if (it.isLowerCase()) it.titlecase() else it.toString() }
        }
    }

    fun autoTheme(sceneTitle: String, keywords: List<String>, filename: String): ThemeOption {
        val combined = (sceneTitle + " " + keywords.joinToString(" ") + " " + filename).lowercase()

        val christmasTriggers = listOf(
            "christmas", "santa", "reindeer", "sleigh", "xmas", "noel",
            "snow", "winter", "fireplace", "cabin", "gift", "tree",
            "yılbaşı", "kar", "şömine"
        )
        if (christmasTriggers.any { combined.contains(it) }) {
            return ThemeOption.CHRISTMAS_CALM
        }

        val natureTriggers = listOf(
            "rain", "forest", "waterfall", "river", "nature", "ocean",
            "lake", "mountain", "yağmur", "orman"
        )
        if (natureTriggers.any { combined.contains(it) }) {
            return ThemeOption.NATURE_CALM
        }

        if (combined.contains("piano")) {
            return ThemeOption.CALM_PIANO
        }

        return ThemeOption.CALM
    }

    fun analyzeMedia(
        mediaUri: Uri?,
        manualSceneTitle: String,
        geminiApiKey: String
    ): SceneAnalysisResult {
        val filename = if (mediaUri != null) resolveDisplayName(mediaUri) else ""
        val fallbackScene = if (manualSceneTitle.isNotBlank()) {
            manualSceneTitle.trim()
        } else if (filename.isNotBlank()) {
            filenameToSceneTitle(filename)
        } else {
            "Cozy Animated Loop"
        }

        val trimmedKey = geminiApiKey.trim()
        if (mediaUri == null || trimmedKey.isBlank()) {
            val words = fallbackScene.lowercase().split(Regex("\\s+")).filter { it.length > 2 }.take(6)
            return SceneAnalysisResult(scene = fallbackScene, keywords = words, usedGemini = false)
        }

        val framesBase64 = try {
            if (isVideoUri(mediaUri, filename)) {
                extractVideoFrames(mediaUri)
            } else {
                extractScaledImage(mediaUri)
            }
        } catch (_: Exception) {
            emptyList()
        }

        if (framesBase64.isEmpty()) {
            val words = fallbackScene.lowercase().split(Regex("\\s+")).filter { it.length > 2 }.take(6)
            return SceneAnalysisResult(scene = fallbackScene, keywords = words, usedGemini = false)
        }

        val aiResult = callGeminiForScene(trimmedKey, framesBase64)
        if (aiResult != null) {
            val finalScene = if (manualSceneTitle.isNotBlank()) manualSceneTitle.trim() else aiResult.scene
            return SceneAnalysisResult(
                scene = finalScene,
                keywords = aiResult.keywords,
                usedGemini = true
            )
        }

        val words = fallbackScene.lowercase().split(Regex("\\s+")).filter { it.length > 2 }.take(6)
        return SceneAnalysisResult(scene = fallbackScene, keywords = words, usedGemini = false)
    }

    private fun extractVideoFrames(uri: Uri): List<String> {
        val retriever = MediaMetadataRetriever()
        val encodedFrames = mutableListOf<String>()
        try {
            retriever.setDataSource(context, uri)
            val durationMs = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)
                ?.toLongOrNull() ?: 0L
            val percentages = listOf(0.10, 0.50, 0.90)
            for (p in percentages) {
                val timeUs = ((durationMs * p).toLong().coerceAtLeast(0L)) * 1000L
                val bmp = if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O_MR1) {
                    retriever.getScaledFrameAtTime(
                        timeUs,
                        MediaMetadataRetriever.OPTION_CLOSEST_SYNC,
                        640,
                        640
                    )
                } else {
                    retriever.getFrameAtTime(timeUs, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)
                        ?.let { scaleBitmapMax640(it) }
                }
                if (bmp != null) {
                    encodedFrames.add(bitmapToBase64Jpeg(bmp))
                    bmp.recycle()
                }
            }
        } finally {
            retriever.release()
        }
        return encodedFrames
    }

    private fun extractScaledImage(uri: Uri): List<String> {
        val rawBmp = context.contentResolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it)
        } ?: return emptyList()
        val scaled = scaleBitmapMax640(rawBmp)
        if (scaled !== rawBmp) rawBmp.recycle()
        val b64 = bitmapToBase64Jpeg(scaled)
        scaled.recycle()
        return listOf(b64)
    }

    private fun scaleBitmapMax640(bmp: Bitmap): Bitmap {
        val w = bmp.width
        val h = bmp.height
        val maxDim = maxOf(w, h)
        if (maxDim <= 640) return bmp
        val ratio = 640f / maxDim.toFloat()
        return Bitmap.createScaledBitmap(bmp, (w * ratio).roundToInt(), (h * ratio).roundToInt(), true)
    }

    private fun bitmapToBase64Jpeg(bmp: Bitmap): String {
        val out = ByteArrayOutputStream()
        bmp.compress(Bitmap.CompressFormat.JPEG, 82, out)
        return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
    }

    private fun callGeminiForScene(apiKey: String, framesBase64: List<String>): SceneAnalysisResult? {
        val models = listOf("gemini-3.5-flash-lite", "gemini-3.5-flash-lite")
        val prompt = """
            Analyze these frames from a cozy relaxing loop video.
            Return strict JSON with exactly two fields:
            {
              "scene": "concise evocative English title of max 8 words describing the visual scene",
              "keywords": ["6 short lowercase English keywords for YouTube tags and mood"]
            }
        """.trimIndent()

        val partsJson = buildJsonArray {
            for (b64 in framesBase64) {
                add(buildJsonObject {
                    put("inlineData", buildJsonObject {
                        put("mimeType", "image/jpeg")
                        put("data", b64)
                    })
                })
            }
            add(buildJsonObject { put("text", prompt) })
        }

        val payload = buildJsonObject {
            put("contents", buildJsonArray {
                add(buildJsonObject {
                    put("parts", partsJson)
                })
            })
            put("generationConfig", buildJsonObject {
                put("responseMimeType", "application/json")
            })
        }.toString()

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
                    val text = root["candidates"]
                        ?.jsonArray?.firstOrNull()
                        ?.jsonObject?.get("content")
                        ?.jsonObject?.get("parts")
                        ?.jsonArray?.firstOrNull()
                        ?.jsonObject?.get("text")
                        ?.jsonPrimitive?.content ?: return null

                    val cleanJson = text.trim()
                        .removePrefix("```json")
                        .removePrefix("```")
                        .removeSuffix("```")
                        .trim()

                    val parsed: JsonObject = json.parseToJsonElement(cleanJson).jsonObject
                    val scene = parsed["scene"]?.jsonPrimitive?.content?.trim().orEmpty()
                    val keywords = (parsed["keywords"] as? JsonArray)
                        ?.mapNotNull { it.jsonPrimitive.content.trim().takeIf(String::isNotBlank) }
                        ?.take(6) ?: emptyList()

                    if (scene.isNotBlank()) {
                        return SceneAnalysisResult(scene = scene, keywords = keywords, usedGemini = true)
                    }
                }
            } catch (_: Exception) {
                continue
            }
        }
        return null
    }
}
