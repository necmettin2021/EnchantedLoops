package com.enchantedloops.app.meta

import com.enchantedloops.app.model.DurationOption
import com.enchantedloops.app.model.ThemeOption
import com.enchantedloops.app.model.TimelinePlacement
import com.enchantedloops.app.model.YouTubeMetadata
import java.util.Locale
import kotlin.math.roundToInt

object YouTubeMetaGenerator {

    fun makeMeta(
        scene: String,
        keywords: List<String>,
        theme: ThemeOption,
        duration: DurationOption,
        timeline: List<TimelinePlacement>
    ): YouTubeMetadata {
        val targetSeconds = duration.targetSeconds
        val cleanScene = scene.trim().ifBlank { "Cozy Animated Loop" }

        // 1. Title (max 100 chars): "<Sahne> | <süre etiketi> Cozy Loop for Study, Sleep & Relaxation"
        val suffix = " | ${duration.titleLabelEn} Cozy Loop for Study, Sleep & Relaxation"
        val maxSceneLen = (100 - suffix.length).coerceAtLeast(12)
        val fittedScene = if (cleanScene.length <= maxSceneLen) {
            cleanScene
        } else {
            cleanScene.take((maxSceneLen - 3).coerceAtLeast(1)).trimEnd() + "..."
        }
        val title = fittedScene + suffix

        // 2. Tracklist (exclude tracks starting after targetSeconds - 10)
        val validTimeline = timeline.filter { it.startSec <= (targetSeconds - 10).toDouble() }
        val useHours = targetSeconds >= 3600

        val tracklistLines = validTimeline.map { item ->
            val ts = formatTimestamp(item.startSec.roundToInt().coerceAtLeast(0), useHours)
            "$ts ${item.track.title} - ${item.track.artist}"
        }

        // 3. Unique Credit Blocks in order of appearance
        val seenCreditIds = LinkedHashSet<String>()
        val creditBlocks = mutableListOf<String>()
        for (item in validTimeline) {
            val t = item.track
            val key = "${t.title.lowercase()}::${t.artist.lowercase()}"
            if (seenCreditIds.add(key)) {
                val block = buildString {
                    appendLine("Track: ${t.title}")
                    appendLine("Artist: ${t.artist}")
                    appendLine("License: ${t.licenseText}")
                    if (t.sourceUrl.isNotBlank()) {
                        appendLine("Source: ${t.sourceUrl}")
                    }
                    if (t.artistUrl.isNotBlank()) {
                        append("Artist link: ${t.artistUrl}")
                    }
                }.trimEnd()
                creditBlocks.add(block)
            }
        }

        // 4. Hashtags: #cozyloop #relaxingmusic #studymusic + max 2 theme hashtags
        val baseHashtags = listOf("#cozyloop", "#relaxingmusic", "#studymusic")
        val themeHashtags = theme.hashtagSuffixes.take(2)
        val hashtags = (baseHashtags + themeHashtags).joinToString(" ")

        // 5. Description
        val description = buildString {
            appendLine("$cleanScene — ${duration.titleLabelEn} cozy ambient loop.")
            appendLine()
            appendLine(
                "Relax with this ${duration.descLabelEn} cozy animated loop, designed for studying, " +
                    "sleeping, reading, or bringing calm background warmth to your space."
            )
            appendLine()
            appendLine("🎵 Tracklist:")
            tracklistLines.forEach { appendLine(it) }
            appendLine()
            appendLine("🎵 Music:")
            creditBlocks.forEachIndexed { idx, block ->
                appendLine(block)
                if (idx < creditBlocks.lastIndex) appendLine()
            }
            appendLine()
            appendLine("Visuals created with AI-assisted tools.")
            appendLine()
            appendLine("❤️ LIKE & SUBSCRIBE for more cozy loops.")
            appendLine()
            append(hashtags)
        }

        // 6. Tags (comma-separated, max 450 chars)
        val baseTags = listOf(
            "cozy loop",
            "relaxing music",
            "study music",
            "sleep music",
            "ambient",
            "cozy animation",
            "background music",
            "calming",
            "chill",
            "relax"
        )
        val rawTags = (keywords + theme.tagList + baseTags)
            .map { it.trim().lowercase() }
            .filter { it.isNotBlank() }
            .distinct()

        val tagBuilder = StringBuilder()
        for (tag in rawTags) {
            val addition = if (tagBuilder.isEmpty()) tag else ", $tag"
            if (tagBuilder.length + addition.length <= 450) {
                tagBuilder.append(addition)
            } else {
                break
            }
        }
        val tags = tagBuilder.toString()

        val reminder = "Hatırlatma: Yükleme ekranında 'Değiştirilmiş/sentetik içerik' sorusunu işaretle."

        val fullTxt = buildString {
            appendLine("=== BAŞLIK (TITLE) ===")
            appendLine(title)
            appendLine()
            appendLine("=== AÇIKLAMA (DESCRIPTION) ===")
            appendLine(description)
            appendLine()
            appendLine("=== HASHTAG ===")
            appendLine(hashtags)
            appendLine()
            appendLine("=== ETİKETLER (TAGS) ===")
            appendLine(tags)
            appendLine()
            appendLine("=== NOT ===")
            appendLine(reminder)
        }

        return YouTubeMetadata(
            title = title,
            description = description,
            hashtags = hashtags,
            tags = tags,
            fullTxtContent = fullTxt
        )
    }

    private fun formatTimestamp(totalSeconds: Int, useHours: Boolean): String {
        val h = totalSeconds / 3600
        val m = (totalSeconds % 3600) / 60
        val s = totalSeconds % 60
        return if (useHours) {
            String.format(Locale.US, "%d:%02d:%02d", h, m, s)
        } else {
            val totalMins = totalSeconds / 60
            String.format(Locale.US, "%02d:%02d", totalMins, s)
        }
    }
}
