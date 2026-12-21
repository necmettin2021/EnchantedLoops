package com.enchantedloops.app.data

import com.enchantedloops.app.model.ChannelProfile
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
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
import org.xmlpull.v1.XmlPullParser
import org.xmlpull.v1.XmlPullParserFactory
import java.io.StringReader
import java.util.concurrent.TimeUnit

class ChannelAnalyzer {

    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val client = OkHttpClient.Builder()
        .connectTimeout(25, TimeUnit.SECONDS)
        .readTimeout(35, TimeUnit.SECONDS)
        .followRedirects(true)
        .build()

    companion object {
        private const val DESKTOP_UA =
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    }

    fun analyzeChannel(rawUrl: String, geminiApiKey: String): ChannelProfile {
        val normalizedUrl = normalizeChannelUrl(rawUrl)
            .replace(Regex("/(videos|streams|shorts|playlists|featured|about)/?$", RegexOption.IGNORE_CASE), "")
            .trimEnd('/')
        if (normalizedUrl.isBlank()) {
            throw IllegalStateException("Lütfen bir YouTube kanal linki girin.")
        }

        var channelId = Regex("/channel/(UC[a-zA-Z0-9_-]{18,})").find(normalizedUrl)?.groupValues?.get(1).orEmpty()
        var channelName = ""
        val entries = mutableListOf<Pair<String, String>>()

        // Primary: fetch /videos HTML & parse ytInitialData
        runCatching {
            val videosReq = Request.Builder()
                .url("$normalizedUrl/videos")
                .header("User-Agent", DESKTOP_UA)
                .header("Accept-Language", "en-US,en;q=0.9")
                .build()
            client.newCall(videosReq).execute().use { resp ->
                if (resp.isSuccessful) {
                    val html = resp.body?.string().orEmpty()
                    val dataMatch = Regex("var\\s+ytInitialData\\s*=\\s*(\\{[\\s\\S]*?\\});\\s*</script>").find(html)
                    if (dataMatch != null) {
                        val ytData = json.parseToJsonElement(dataMatch.groupValues[1]).jsonObject
                        val meta = ytData["metadata"]?.jsonObject?.get("channelMetadataRenderer")?.jsonObject
                        val titleStr = meta?.get("title")?.jsonPrimitive?.content?.trim().orEmpty()
                        val extId = meta?.get("externalId")?.jsonPrimitive?.content?.trim().orEmpty()
                        val chanDesc = meta?.get("description")?.jsonPrimitive?.content?.trim().orEmpty().take(180)
                        if (titleStr.isNotBlank()) channelName = titleStr
                        if (extId.isNotBlank() && channelId.isBlank()) channelId = extId

                        val foundTitles = LinkedHashSet<String>()
                        collectVideoTitles(ytData["contents"], foundTitles)
                        foundTitles.take(12).forEach { t ->
                            entries.add(t to chanDesc)
                        }
                    }

                    if (channelId.isBlank()) {
                        val idPatterns = listOf(
                            Regex("\"externalId\"\\s*:\\s*\"(UC[a-zA-Z0-9_-]{18,})\""),
                            Regex("\"channelId\"\\s*:\\s*\"(UC[a-zA-Z0-9_-]{18,})\""),
                            Regex("https://www\\.youtube\\.com/channel/(UC[a-zA-Z0-9_-]{18,})")
                        )
                        for (p in idPatterns) {
                            p.find(html)?.let {
                                channelId = it.groupValues[1]
                            }
                            if (channelId.isNotBlank()) break
                        }
                    }
                }
            }
        }

        // Secondary fallback: RSS feed
        if (channelId.isNotBlank() && entries.isEmpty()) {
            runCatching {
                val feedReq = Request.Builder()
                    .url("https://www.youtube.com/feeds/videos.xml?channel_id=$channelId")
                    .header("User-Agent", DESKTOP_UA)
                    .build()
                client.newCall(feedReq).execute().use { resp ->
                    if (resp.isSuccessful) {
                        val parsed = parseRssFeed(resp.body?.string().orEmpty())
                        if (channelName.isBlank() && parsed.first.isNotBlank()) channelName = parsed.first
                        entries.addAll(parsed.second.take(12))
                    }
                }
            }
        }

        if (channelId.isBlank() && channelName.isBlank()) {
            throw IllegalStateException("YouTube kanalı bulunamadı. Lütfen geçerli bir kanal linki girin (örn: https://www.youtube.com/@EnchantedLoops).")
        }

        val finalName = channelName.ifBlank { "YouTube Kanalı" }
        val recentTitles = entries.map { it.first }.take(12)

        val trimmedKey = geminiApiKey.trim()
        if (trimmedKey.isNotBlank() && entries.isNotEmpty()) {
            val aiAnalysis = callGeminiForChannel(trimmedKey, finalName, entries.take(12))
            if (aiAnalysis != null) {
                return ChannelProfile(
                    channelUrl = normalizedUrl,
                    channelId = channelId,
                    channelName = finalName,
                    recentTitles = recentTitles,
                    channelStyleTr = aiAnalysis.styleTr,
                    musicPreferenceTr = aiAnalysis.musicPrefTr,
                    keywords = aiAnalysis.keywords,
                    usedGemini = true,
                    updatedAtMs = System.currentTimeMillis()
                )
            }
        }

        val fallbackKeywords = extractFallbackKeywords(recentTitles)
        return ChannelProfile(
            channelUrl = normalizedUrl,
            channelId = channelId,
            channelName = finalName,
            recentTitles = recentTitles,
            channelStyleTr = if (recentTitles.isNotEmpty()) {
                "$finalName kanalının son ${recentTitles.size} videosuna göre sakin loop tarzı."
            } else {
                "$finalName kanalı bağlandı."
            },
            musicPreferenceTr = if (fallbackKeywords.isNotEmpty()) {
                "Öne çıkan temalar: ${fallbackKeywords.take(5).joinToString(", ")}"
            } else {
                "Sakin, sözsüz arka plan müzikleri"
            },
            keywords = fallbackKeywords,
            usedGemini = false,
            updatedAtMs = System.currentTimeMillis()
        )
    }

    private fun collectVideoTitles(element: JsonElement?, out: LinkedHashSet<String>) {
        if (element == null || out.size >= 15) return
        when (element) {
            is JsonArray -> {
                for (item in element) {
                    collectVideoTitles(item, out)
                    if (out.size >= 15) break
                }
            }
            is JsonObject -> {
                val lockupTitle = element["lockupMetadataViewModel"]?.jsonObject
                    ?.get("title")?.jsonObject
                    ?.get("content")?.jsonPrimitive?.content?.trim()
                if (!lockupTitle.isNullOrBlank()) {
                    out.add(lockupTitle)
                    return
                }
                val vidTitle = element["videoRenderer"]?.jsonObject
                    ?.get("title")?.jsonObject
                    ?.get("runs")?.jsonArray?.firstOrNull()?.jsonObject
                    ?.get("text")?.jsonPrimitive?.content?.trim()
                if (!vidTitle.isNullOrBlank()) {
                    out.add(vidTitle)
                    return
                }
                for (value in element.values) {
                    collectVideoTitles(value, out)
                    if (out.size >= 15) break
                }
            }
            else -> Unit
        }
    }

    private fun normalizeChannelUrl(raw: String): String {
        val t = raw.trim()
        if (t.isBlank()) return ""
        if (t.startsWith("http://") || t.startsWith("https://")) return t
        if (t.startsWith("@")) return "https://www.youtube.com/$t"
        if (t.startsWith("UC") && t.length >= 20 && !t.contains(" ")) {
            return "https://www.youtube.com/channel/$t"
        }
        return "https://www.youtube.com/@$t"
    }

    private fun parseRssFeed(xml: String): Pair<String, List<Pair<String, String>>> {
        if (xml.isBlank()) return "" to emptyList()
        var channelTitle = ""
        val videos = mutableListOf<Pair<String, String>>()

        val factory = XmlPullParserFactory.newInstance()
        factory.isNamespaceAware = false
        val parser = factory.newPullParser()
        parser.setInput(StringReader(xml))

        var inEntry = false
        var currentTitle = ""
        var currentDesc = ""
        var currentTag = ""

        var eventType = parser.eventType
        while (eventType != XmlPullParser.END_DOCUMENT) {
            when (eventType) {
                XmlPullParser.START_TAG -> {
                    currentTag = parser.name.orEmpty().lowercase()
                    if (currentTag == "entry") {
                        inEntry = true
                        currentTitle = ""
                        currentDesc = ""
                    }
                }
                XmlPullParser.TEXT -> {
                    val txt = parser.text.orEmpty()
                    if (!inEntry && currentTag == "title" && channelTitle.isBlank()) {
                        channelTitle = txt.trim()
                    } else if (inEntry) {
                        when (currentTag) {
                            "title" -> currentTitle += txt
                            "media:description" -> currentDesc += txt
                        }
                    }
                }
                XmlPullParser.END_TAG -> {
                    val endTag = parser.name.orEmpty().lowercase()
                    if (endTag == "entry" && inEntry) {
                        if (currentTitle.isNotBlank()) {
                            videos.add(currentTitle.trim() to currentDesc.trim().take(240))
                        }
                        inEntry = false
                    }
                    currentTag = ""
                }
            }
            eventType = parser.next()
        }

        return channelTitle to videos
    }

    private data class ChannelAiSummary(
        val styleTr: String,
        val musicPrefTr: String,
        val keywords: List<String>
    )

    private fun callGeminiForChannel(
        apiKey: String,
        channelName: String,
        entries: List<Pair<String, String>>
    ): ChannelAiSummary? {
        val models = listOf("gemini-3.5-flash-lite", "gemini-3.5-flash-lite")
        val videoListText = entries.mapIndexed { idx, (title, desc) ->
            val snippet = desc.replace("\n", " ").take(140)
            "${idx + 1}. $title" + if (snippet.isNotBlank()) " — $snippet" else ""
        }.joinToString("\n")

        val prompt = """
            Analyze this YouTube channel's recent videos to understand its audience, visual atmosphere, and musical taste.
            Channel Name: $channelName
            Recent Videos:
            $videoListText

            Return strict JSON with exactly 3 fields:
            {
              "channelStyleTr": "1 short Turkish sentence describing the channel's niche and atmosphere",
              "musicPreferenceTr": "1 short Turkish sentence describing what instruments, tempo, and mood fit this channel best",
              "keywords": ["6 to 8 short lowercase English musical/mood keywords matching this channel"]
            }
        """.trimIndent()

        val payload = buildJsonObject {
            put("contents", buildJsonArray {
                add(buildJsonObject {
                    put("parts", buildJsonArray {
                        add(buildJsonObject { put("text", prompt) })
                    })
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
                    val text = root["candidates"]?.jsonArray?.firstOrNull()
                        ?.jsonObject?.get("content")
                        ?.jsonObject?.get("parts")?.jsonArray?.firstOrNull()
                        ?.jsonObject?.get("text")?.jsonPrimitive?.content ?: return null

                    val clean = text.trim()
                        .removePrefix("```json")
                        .removePrefix("```")
                        .removeSuffix("```")
                        .trim()
                    val parsed = json.parseToJsonElement(clean).jsonObject
                    val styleTr = parsed["channelStyleTr"]?.jsonPrimitive?.content?.trim().orEmpty()
                    val prefTr = parsed["musicPreferenceTr"]?.jsonPrimitive?.content?.trim().orEmpty()
                    val kw = (parsed["keywords"] as? JsonArray)
                        ?.mapNotNull { it.jsonPrimitive.content.trim().lowercase().takeIf(String::isNotBlank) }
                        ?.take(8) ?: emptyList()
                    if (styleTr.isNotBlank()) {
                        return ChannelAiSummary(styleTr = styleTr, musicPrefTr = prefTr, keywords = kw)
                    }
                }
            } catch (_: Exception) {
                continue
            }
        }
        return null
    }

    private fun extractFallbackKeywords(titles: List<String>): List<String> {
        val stop = setOf(
            "the", "and", "for", "with", "this", "that", "from", "your",
            "hour", "hours", "minutes", "minute", "loop", "music", "video",
            "enchanted", "loops", "study", "sleep", "relaxing", "cozy"
        )
        val counts = mutableMapOf<String, Int>()
        for (title in titles) {
            title.lowercase().split(Regex("[^a-z0-9]+"))
                .filter { it.length >= 3 && it !in stop }
                .forEach { word -> counts[word] = (counts[word] ?: 0) + 1 }
        }
        return counts.entries
            .sortedByDescending { it.value }
            .take(8)
            .map { it.key }
    }
}
