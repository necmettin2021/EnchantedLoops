package com.enchantedloops.app.data

import com.enchantedloops.app.model.ChannelProfile
import com.enchantedloops.app.model.IncompetechPiece
import com.enchantedloops.app.model.ThemeOption
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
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
import java.util.concurrent.TimeUnit

data class AiCuratedOrder(
    val rankedIds: List<String>,
    val reasonsById: Map<String, String>,
    val curatorNoteTr: String,
    val usedAi: Boolean
)

class AiMusicCurator {

    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val client = OkHttpClient.Builder()
        .connectTimeout(25, TimeUnit.SECONDS)
        .readTimeout(45, TimeUnit.SECONDS)
        .build()

    fun curateCandidates(
        candidates: List<IncompetechPiece>,
        scene: String,
        keywords: List<String>,
        resolvedTheme: ThemeOption,
        channelProfile: ChannelProfile?,
        geminiApiKey: String
    ): AiCuratedOrder {
        val trimmedKey = geminiApiKey.trim()
        if (trimmedKey.isBlank() || candidates.isEmpty()) {
            return AiCuratedOrder(
                rankedIds = candidates.map { it.uuid.ifBlank { it.filename } },
                reasonsById = emptyMap(),
                curatorNoteTr = "",
                usedAi = false
            )
        }

        val topPool = candidates.take(55)
        val catalogLines = topPool.joinToString("\n") { p ->
            val id = p.uuid.ifBlank { p.filename }
            val desc = p.description.replace("\n", " ").take(95)
            "$id | ${p.title} | ${p.length} | feel:${p.feel} | inst:${p.instruments} | $desc"
        }

        val channelContext = if (channelProfile != null && channelProfile.channelName.isNotBlank()) {
            val recent = channelProfile.recentTitles.take(8).joinToString("; ")
            """
            Connected YouTube Channel: "${channelProfile.channelName}"
            Channel Style: ${channelProfile.channelStyleTr}
            Channel Music Preference: ${channelProfile.musicPreferenceTr}
            Recent Channel Videos: $recent
            """.trimIndent()
        } else {
            "Connected YouTube Channel: Enchanted Loops (calm, cozy ambient & study/sleep loop channel)"
        }

        val prompt = """
            You are an expert music director for relaxing YouTube loop channels.
            Select and rank the best 25 tracks (ordered from #1 strongest fit to #25) from the candidate list below.

            Visual Scene: "$scene"
            Visual Keywords: ${keywords.joinToString(", ")}
            Selected Theme: ${resolvedTheme.displayTr} (${resolvedTheme.internalKey})
            $channelContext

            Rules:
            - Pick tracks that create an unforgettable, cohesive atmosphere matching BOTH the visual scene AND the channel's audience.
            - Prefer beloved, melodic, emotionally fitting, calming instrumental/wordless tracks. Avoid jarring or mismatched moods.
            - Only use IDs that exist in the candidate list.

            Candidate Tracks (id | title | length | feel | instruments | description):
            $catalogLines

            Return strict JSON:
            {
              "curatorNoteTr": "1-2 friendly Turkish sentences explaining why these tracks match both the visual and the channel",
              "picks": [
                { "id": "exact_id_from_list", "reasonTr": "short 4-7 word Turkish reason why it fits" }
              ]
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

        val models = listOf("gemini-3.5-flash-lite", "gemini-3.5-flash-lite")
        for (model in models) {
            val url = "https://generativelanguage.googleapis.com/v1beta/models/$model:generateContent?key=$trimmedKey"
            val req = Request.Builder()
                .url(url)
                .post(payload.toRequestBody("application/json; charset=utf-8".toMediaType()))
                .build()
            try {
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        if (resp.code == 404) continue
                        return fallbackOrder(candidates)
                    }
                    val bodyStr = resp.body?.string() ?: return fallbackOrder(candidates)
                    val root = json.parseToJsonElement(bodyStr).jsonObject
                    val text = root["candidates"]?.jsonArray?.firstOrNull()
                        ?.jsonObject?.get("content")
                        ?.jsonObject?.get("parts")?.jsonArray?.firstOrNull()
                        ?.jsonObject?.get("text")?.jsonPrimitive?.content ?: return fallbackOrder(candidates)

                    val clean = text.trim()
                        .removePrefix("```json")
                        .removePrefix("```")
                        .removeSuffix("```")
                        .trim()
                    val parsed = json.parseToJsonElement(clean).jsonObject
                    val noteTr = parsed["curatorNoteTr"]?.jsonPrimitive?.content?.trim().orEmpty()
                    val picksArr = parsed["picks"] as? JsonArray ?: return fallbackOrder(candidates)

                    val validIds = candidates.map { it.uuid.ifBlank { it.filename } }.toSet()
                    val rankedIds = mutableListOf<String>()
                    val reasons = mutableMapOf<String, String>()
                    for (item in picksArr) {
                        val obj = item.jsonObject
                        val id = obj["id"]?.jsonPrimitive?.content?.trim().orEmpty()
                        val reason = obj["reasonTr"]?.jsonPrimitive?.content?.trim().orEmpty()
                        if (id in validIds && id !in reasons) {
                            rankedIds.add(id)
                            if (reason.isNotBlank()) reasons[id] = reason
                        }
                    }

                    if (rankedIds.isNotEmpty()) {
                        return AiCuratedOrder(
                            rankedIds = rankedIds,
                            reasonsById = reasons,
                            curatorNoteTr = noteTr,
                            usedAi = true
                        )
                    }
                }
            } catch (_: Exception) {
                continue
            }
        }

        return fallbackOrder(candidates)
    }

    private fun fallbackOrder(candidates: List<IncompetechPiece>): AiCuratedOrder {
        return AiCuratedOrder(
            rankedIds = candidates.map { it.uuid.ifBlank { it.filename } },
            reasonsById = emptyMap(),
            curatorNoteTr = "",
            usedAi = false
        )
    }
}
