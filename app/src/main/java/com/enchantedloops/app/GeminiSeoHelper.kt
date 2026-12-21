package com.enchantedloops.app

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class SeoMetadata(
    val title: String,
    val description: String,
    val tags: String,
    val hashtags: String
)

object GeminiSeoHelper {
    private val client = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(45, TimeUnit.SECONDS)
        .build()

    private val models = listOf(
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash-lite"
    )

    suspend fun generateSeo(
        apiKey: String,
        theme: String,
        durationMinutes: Int,
        trackListAttribution: String
    ): SeoMetadata = withContext(Dispatchers.IO) {
        val prompt = """
            You are a YouTube SEO expert targeting the US English audience.
            Generate metadata for a $durationMinutes-minute ambient loop video.
            Theme: $theme
            Return ONLY a valid JSON object (no markdown fences, no extra text) with these keys:
            "title": catchy US English SEO title under 90 chars,
            "description": engaging English description with natural keywords,
            "tags": comma-separated tags under 450 chars,
            "hashtags": 3 to 5 hashtags separated by spaces
        """.trimIndent()

        for (model in models) {
            try {
                val url = "https://generativelanguage.googleapis.com/v1beta/models/$model:generateContent?key=$apiKey"
                val bodyJson = JSONObject().apply {
                    put("contents", JSONArray().put(
                        JSONObject().put("parts", JSONArray().put(JSONObject().put("text", prompt)))
                    ))
                    put("generationConfig", JSONObject().apply {
                        put("responseMimeType", "application/json")
                        put("temperature", 0.7)
                    })
                }

                val request = Request.Builder()
                    .url(url)
                    .post(bodyJson.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
                    .build()

                client.newCall(request).execute().use { resp ->
                    val raw = resp.body?.string().orEmpty()
                    if (resp.code == 503 || resp.code == 429 || !resp.isSuccessful) {
                        return@use
                    }

                    val root = JSONObject(raw)
                    val text = root.getJSONArray("candidates")
                        .getJSONObject(0)
                        .getJSONObject("content")
                        .getJSONArray("parts")
                        .getJSONObject(0)
                        .getString("text")

                    val cleanJson = extractFirstJsonObject(text)
                    val parsed = JSONObject(cleanJson)

                    val fullDesc = buildString {
                        append(parsed.optString("description").trim())
                        if (trackListAttribution.isNotBlank()) {
                            append("\n\n---\nMusic Credits (CC BY 4.0):\n")
                            append(trackListAttribution)
                        }
                    }

                    return@withContext SeoMetadata(
                        title = parsed.optString("title", "Cozy $theme Ambience ($durationMinutes Min)"),
                        description = fullDesc,
                        tags = parsed.optString("tags", "ambience, relaxing music, $theme"),
                        hashtags = parsed.optString("hashtags", "#ambience #relaxing #enchantedloops")
                    )
                }
            } catch (_: Exception) {}
        }

        SeoMetadata(
            title = "Cozy ${theme.replaceFirstChar { it.uppercase() }} Ambience | $durationMinutes Minutes",
            description = "Relax and unwind with this $durationMinutes-minute $theme ambient soundscape.\n\n$trackListAttribution",
            tags = "ambience, $theme, relaxing music, sleep, study, background music",
            hashtags = "#ambience #relaxing #enchantedloops"
        )
    }

    private fun extractFirstJsonObject(raw: String): String {
        val start = raw.indexOf('{')
        val end = raw.lastIndexOf('}')
        return if (start != -1 && end != -1 && end > start) {
            raw.substring(start, end + 1)
        } else raw.trim()
    }
}