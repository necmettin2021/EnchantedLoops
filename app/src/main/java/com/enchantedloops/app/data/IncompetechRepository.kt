package com.enchantedloops.app.data

import android.content.Context
import com.enchantedloops.app.model.IncompetechPiece
import com.enchantedloops.app.model.ThemeOption
import com.enchantedloops.app.model.TrackEntry
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

class IncompetechRepository(private val context: Context) {

    companion object {
        private const val CATALOG_URL = "https://incompetech.com/music/royalty-free/pieces.json"
        private const val MP3_BASE_URL = "https://incompetech.com/music/royalty-free/mp3-royaltyfree/"
        private const val REFERER = "https://incompetech.com/music/royalty-free/music.html"
        private const val USER_AGENT =
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
        private const val CACHE_TTL_MS = 7L * 24L * 60L * 60L * 1000L
        private const val MIN_MP3_BYTES = 102_400L

        val CHRISTMAS_WORDS = listOf(
            "christmas", "xmas", "jingle", "carol", "noel", "holiday", "santa", "sleigh",
            "bethlehem", "sugar plum", "deck the halls", "we wish you", "silent night",
            "joy to the world", "manger", "first noel", "wenceslas", "nutcracker",
            "angels we have", "o come", "drummer boy"
        )

        val CALM_WORDS = listOf(
            "calm", "peaceful", "relax", "dreamy", "sleep", "soft", "gentle", "tender",
            "serene", "ambient", "lullaby", "quiet"
        )

        val NATURE_WORDS = listOf(
            "rain", "forest", "waterfall", "river", "nature", "ocean", "lake",
            "mountain", "water", "wind", "ambient", "peaceful", "calm", "gentle", "serene"
        )

        val PIANO_WORDS = listOf("piano")

        val EXCLUDED_WORDS = listOf(
            "horror", "scary", "creepy", "tense", "aggressive", "sinister",
            "battle", "suspense", "evil"
        )

        val HIGH_ENERGY_EXCLUDES = listOf(
            "dubstep", "metal", "punk", "death", "gore"
        )

        val POPULAR_COZY_TITLES = listOf(
            "gymnopedie", "clear air", "touching moments", "dreamy flashback",
            "meditation impromptu", "relaxing piano", "winter reflections",
            "silent night", "noel", "morning", "evening", "ethereal relaxation",
            "fluidscape", "clean soul", "air prelude", "almost in f", "heartbreaking",
            "infinite perspective", "moonlight hall", "sovereign", "angels we have heard",
            "we wish you", "jingle bells calm", "deck the halls", "o holy night",
            "away in a manger", "enchanted valley", "magic forest", "wind of the rainforest",
            "deep relaxation", "deep haze", "luminous rain", "frost waltz", "dreamer",
            "with the sea", "laid back guitars", "achaidh cheide", "that zen moment",
            "study and relax", "almost new", "port horizon", "carefree", "easy lemon"
        )

        val LYRIC_WORDS = listOf("lyrics", "singer", "sung", "vocals")
        val WORDLESS_SAFE_WORDS = listOf("choir", "wordless", "instrumental")

        fun previewHeaders(): Map<String, String> = mapOf(
            "User-Agent" to USER_AGENT,
            "Referer" to REFERER
        )
    }

    private val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        coerceInputValues = true
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS)
        .followRedirects(true)
        .build()

    fun buildMp3Url(filename: String): String {
        val encodedName = URLEncoder.encode(filename, "UTF-8").replace("+", "%20")
        return MP3_BASE_URL + encodedName
    }

    fun getCatalog(forceRefresh: Boolean = false): List<IncompetechPiece> {
        val cacheFile = File(context.cacheDir, "incompetech_pieces.json")
        val isFresh = cacheFile.exists() &&
            cacheFile.length() > 10_000L &&
            (System.currentTimeMillis() - cacheFile.lastModified()) < CACHE_TTL_MS

        val rawJson = if (isFresh && !forceRefresh) {
            cacheFile.readText(Charsets.UTF_8)
        } else {
            val req = Request.Builder()
                .url(CATALOG_URL)
                .header("User-Agent", USER_AGENT)
                .header("Referer", REFERER)
                .header("Accept", "application/json, text/plain, */*")
                .build()

            try {
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        if (cacheFile.exists() && cacheFile.length() > 10_000L) {
                            cacheFile.readText(Charsets.UTF_8)
                        } else {
                            throw IllegalStateException("Müzik kataloğu indirilemedi (HTTP ${resp.code}).")
                        }
                    } else {
                        val body = resp.body?.string()
                            ?: throw IllegalStateException("Müzik kataloğu boş döndü.")
                        cacheFile.writeText(body, Charsets.UTF_8)
                        body
                    }
                }
            } catch (e: Exception) {
                if (cacheFile.exists() && cacheFile.length() > 10_000L) {
                    cacheFile.readText(Charsets.UTF_8)
                } else {
                    throw IllegalStateException("İnternet bağlantısı veya katalog hatası: ${e.message}", e)
                }
            }
        }

        return json.decodeFromString<List<IncompetechPiece>>(rawJson)
    }

    fun parseLengthSeconds(lengthStr: String): Int {
        val parts = lengthStr.trim().split(":").mapNotNull { it.toIntOrNull() }
        return when (parts.size) {
            3 -> parts[0] * 3600 + parts[1] * 60 + parts[2]
            2 -> parts[0] * 60 + parts[1]
            1 -> parts[0]
            else -> 0
        }
    }

    fun isSafePiece(piece: IncompetechPiece): Boolean {
        val hay = listOf(
            piece.title,
            piece.description,
            piece.feel,
            piece.genre,
            piece.instruments,
            piece.collection
        ).joinToString(" ").lowercase()

        if (EXCLUDED_WORDS.any { hay.contains(it) }) return false
        if (HIGH_ENERGY_EXCLUDES.any { "${piece.title} ${piece.feel}".lowercase().contains(it) }) return false

        val hasLyrics = LYRIC_WORDS.any { hay.contains(it) }
        if (hasLyrics && WORDLESS_SAFE_WORDS.none { hay.contains(it) }) {
            return false
        }
        return true
    }

    private fun sceneAndPopularityScore(
        piece: IncompetechPiece,
        sceneWords: List<String>,
        themeWords: List<String>
    ): Int {
        var score = 0
        val hay = listOf(
            piece.title,
            piece.description,
            piece.feel,
            piece.genre,
            piece.instruments,
            piece.collection
        ).joinToString(" ").lowercase()
        val titleLow = piece.title.lowercase()
        val feelLow = piece.feel.lowercase()

        // Visual / scene keyword relevance
        for (w in sceneWords) {
            if (w.length >= 3 && hay.contains(w)) score += 22
        }
        // Theme relevance
        for (w in themeWords) {
            if (hay.contains(w)) score += 14
        }

        // Popularity & quality
        if (POPULAR_COZY_TITLES.any { titleLow.contains(it) }) score += 35
        if (!piece.itunes.isNullOrBlank()) score += 16
        if (!piece.video.isNullOrBlank()) score += 12
        if (!piece.filmmusicURL.isNullOrBlank()) score += 6
        if (!piece.sheetmusic.isNullOrBlank()) score += 5

        if (feelLow.contains("calming") || feelLow.contains("relaxed") || feelLow.contains("dreamy")) {
            score += 12
        }
        val bpmNum = piece.bpm?.toIntOrNull()
        if (bpmNum == null || bpmNum in 40..100) score += 8

        return score
    }

    fun suggestTracksForVisual(
        scene: String,
        keywords: List<String>,
        theme: ThemeOption,
        catalog: List<IncompetechPiece>,
        channelProfile: com.enchantedloops.app.model.ChannelProfile? = null,
        geminiApiKey: String = "",
        limit: Int = 35
    ): com.enchantedloops.app.model.CuratedTracksResult {
        val channelWords = channelProfile?.keywords.orEmpty().map { it.lowercase() }
        val sceneWords = (scene.lowercase().split(Regex("[^a-z0-9]+")) +
            keywords.map { it.lowercase() } + channelWords)
            .filter { it.length >= 3 }
            .distinct()

        val themeWords = when (theme) {
            ThemeOption.CHRISTMAS_CALM -> CHRISTMAS_WORDS + CALM_WORDS
            ThemeOption.CHRISTMAS_ALL -> CHRISTMAS_WORDS
            ThemeOption.CALM_PIANO -> PIANO_WORDS + CALM_WORDS
            ThemeOption.NATURE_CALM -> NATURE_WORDS + CALM_WORDS
            ThemeOption.CALM, ThemeOption.AUTO -> CALM_WORDS
        }

        val valid = catalog.filter { piece ->
            if (piece.filename.isBlank()) return@filter false
            val sec = parseLengthSeconds(piece.length)
            sec in 60..720 && isSafePiece(piece)
        }

        val preRanked = valid
            .sortedByDescending { sceneAndPopularityScore(it, sceneWords, themeWords) }
            .take(maxOf(limit, 55))

        val curatedOrder = AiMusicCurator().curateCandidates(
            candidates = preRanked,
            scene = scene,
            keywords = keywords,
            resolvedTheme = theme,
            channelProfile = channelProfile,
            geminiApiKey = geminiApiKey
        )

        val pieceById = preRanked.associateBy { it.uuid.ifBlank { it.filename } }
        val orderedPieces = mutableListOf<IncompetechPiece>()
        val seenIds = mutableSetOf<String>()

        for (id in curatedOrder.rankedIds) {
            val piece = pieceById[id]
            if (piece != null && seenIds.add(id)) {
                orderedPieces.add(piece)
            }
        }
        for (piece in preRanked) {
            val id = piece.uuid.ifBlank { piece.filename }
            if (seenIds.add(id)) {
                orderedPieces.add(piece)
            }
        }

        val finalList = orderedPieces.take(limit).map { piece ->
            val id = piece.uuid.ifBlank { piece.filename }
            val sec = parseLengthSeconds(piece.length)
            val reason = curatedOrder.reasonsById[id].orEmpty()
            com.enchantedloops.app.model.SuggestedTrack(
                id = id,
                title = piece.title.ifBlank { piece.filename.removeSuffix(".mp3") },
                artist = "Kevin MacLeod",
                filename = piece.filename,
                mp3Url = buildMp3Url(piece.filename),
                isrc = piece.isrc,
                licenseText = "Creative Commons Attribution 4.0 (https://creativecommons.org/licenses/by/4.0/)",
                sourceUrl = if (piece.isrc.isNotBlank()) {
                    "https://incompetech.com/music/royalty-free/index.html?isrc=${piece.isrc}"
                } else {
                    "https://incompetech.com/music/royalty-free/music.html"
                },
                durationSec = sec,
                feel = piece.feel,
                instruments = piece.instruments,
                description = piece.description,
                reasonTr = reason,
                isAiPick = curatedOrder.usedAi && reason.isNotBlank(),
                isCustom = false,
                checked = false
            )
        }

        return com.enchantedloops.app.model.CuratedTracksResult(
            tracks = finalList,
            curatorNoteTr = curatedOrder.curatorNoteTr,
            usedAiCurator = curatedOrder.usedAi
        )
    }

    fun downloadSuggestedTracks(
        selected: List<com.enchantedloops.app.model.SuggestedTrack>,
        onProgress: (current: Int, total: Int, title: String) -> Unit
    ): List<TrackEntry> {
        val trackCacheDir = File(context.filesDir, "track_cache").apply { mkdirs() }
        val result = mutableListOf<TrackEntry>()
        selected.forEachIndexed { idx, item ->
            onProgress(idx + 1, selected.size, item.title)
            if (item.isCustom && item.localFilePath.isNotBlank()) {
                result.add(
                    TrackEntry(
                        id = item.id,
                        title = item.title,
                        artist = item.artist,
                        isrc = item.isrc,
                        licenseText = item.licenseText,
                        sourceUrl = item.sourceUrl,
                        artistUrl = if (item.artist == "Kevin MacLeod") "http://incompetech.com/" else "",
                        localFilePath = item.localFilePath,
                        durationSec = item.durationSec.toDouble().coerceAtLeast(15.0),
                        isCustom = true
                    )
                )
            } else {
                val piece = IncompetechPiece(
                    uuid = item.id,
                    title = item.title,
                    filename = item.filename,
                    length = "${item.durationSec / 60}:${item.durationSec % 60}",
                    isrc = item.isrc
                )
                val file = downloadAndValidatePiece(piece, trackCacheDir)
                if (file != null) {
                    result.add(
                        TrackEntry(
                            id = item.id,
                            title = item.title,
                            artist = item.artist,
                            isrc = item.isrc,
                            licenseText = item.licenseText,
                            sourceUrl = item.sourceUrl,
                            artistUrl = "http://incompetech.com/",
                            localFilePath = file.absolutePath,
                            durationSec = item.durationSec.toDouble().coerceAtLeast(60.0),
                            isCustom = false
                        )
                    )
                }
            }
        }
        return result
    }

    fun fetchCandidatePieces(
        theme: ThemeOption,
        targetSeconds: Int,
        catalog: List<IncompetechPiece>,
        sceneWords: List<String> = emptyList()
    ): List<IncompetechPiece> {
        val groups: List<List<String>> = when (theme) {
            ThemeOption.CHRISTMAS_CALM -> listOf(CHRISTMAS_WORDS, CALM_WORDS)
            ThemeOption.CHRISTMAS_ALL -> listOf(CHRISTMAS_WORDS)
            ThemeOption.CALM_PIANO -> listOf(PIANO_WORDS, CALM_WORDS)
            ThemeOption.NATURE_CALM -> listOf(NATURE_WORDS, CALM_WORDS)
            ThemeOption.CALM, ThemeOption.AUTO -> listOf(CALM_WORDS)
        }

        val validLengthAndSafe = catalog.filter { piece ->
            if (piece.filename.isBlank()) return@filter false
            val sec = parseLengthSeconds(piece.length)
            sec in 60..720 && isSafePiece(piece)
        }

        fun matchesGroup(piece: IncompetechPiece, words: List<String>): Boolean {
            val hay = listOf(
                piece.title,
                piece.description,
                piece.feel,
                piece.genre,
                piece.instruments,
                piece.collection
            ).joinToString(" ").lowercase()
            return words.any { hay.contains(it) }
        }

        val themeWords = groups.flatten()
        val topWindowSize = maxOf(18, ((targetSeconds / 150.0) * 2.5).toInt())
        fun pickPopularShuffled(list: List<IncompetechPiece>): List<IncompetechPiece> {
            val ranked = list.sortedByDescending {
                sceneAndPopularityScore(it, sceneWords, themeWords)
            }
            val topWindow = ranked.take(minOf(ranked.size, topWindowSize))
            val rest = ranked.drop(topWindow.size)
            return topWindow.shuffled() + rest.shuffled()
        }

        val primary = pickPopularShuffled(
            validLengthAndSafe.filter { piece -> groups.all { g -> matchesGroup(piece, g) } }
        )

        val targetPoolSeconds = (targetSeconds * 1.25).toInt()
        val chosen = primary.toMutableList()
        var accumulated = chosen.sumOf { parseLengthSeconds(it.length) }

        if (accumulated < targetPoolSeconds && groups.size > 1) {
            val firstGroup = groups.first()
            val seenIds = chosen.map { it.filename }.toHashSet()
            val secondary = pickPopularShuffled(
                validLengthAndSafe.filter { it.filename !in seenIds && matchesGroup(it, firstGroup) }
            )
            for (item in secondary) {
                chosen.add(item)
                accumulated += parseLengthSeconds(item.length)
                if (accumulated >= targetPoolSeconds) break
            }
        }

        if (accumulated < targetPoolSeconds) {
            val seenIds = chosen.map { it.filename }.toHashSet()
            val calmFallback = pickPopularShuffled(
                validLengthAndSafe.filter { it.filename !in seenIds && matchesGroup(it, CALM_WORDS) }
            )
            for (item in calmFallback) {
                chosen.add(item)
                accumulated += parseLengthSeconds(item.length)
                if (accumulated >= targetPoolSeconds) break
            }
        }

        return chosen
    }

    fun downloadTracksForTarget(
        theme: ThemeOption,
        requiredSeconds: Int,
        catalog: List<IncompetechPiece>,
        sceneWords: List<String> = emptyList(),
        sceneTitle: String = "",
        keywords: List<String> = emptyList(),
        channelProfile: com.enchantedloops.app.model.ChannelProfile? = null,
        geminiApiKey: String = "",
        onProgress: (downloadedCount: Int, estimatedTotal: Int, currentTitle: String) -> Unit
    ): List<TrackEntry> {
        if (requiredSeconds <= 0) return emptyList()

        val channelWords = channelProfile?.keywords.orEmpty().map { it.lowercase() }
        val combinedSceneWords = (sceneWords + channelWords).distinct()
        val rawCandidates = fetchCandidatePieces(theme, requiredSeconds, catalog, combinedSceneWords)
        if (rawCandidates.isEmpty()) {
            throw IllegalStateException("Seçilen tema için uygun parça bulunamadı.")
        }

        val candidates = if (geminiApiKey.isNotBlank() && sceneTitle.isNotBlank()) {
            val curated = AiMusicCurator().curateCandidates(
                candidates = rawCandidates,
                scene = sceneTitle,
                keywords = keywords,
                resolvedTheme = theme,
                channelProfile = channelProfile,
                geminiApiKey = geminiApiKey
            )
            val byId = rawCandidates.associateBy { it.uuid.ifBlank { it.filename } }
            val picked = curated.rankedIds.mapNotNull { byId[it] }.shuffled()
            val pickedIds = picked.map { it.uuid.ifBlank { it.filename } }.toHashSet()
            picked + rawCandidates.filter { it.uuid.ifBlank { it.filename } !in pickedIds }
        } else {
            rawCandidates
        }

        val targetWithBuffer = (requiredSeconds * 1.25).toInt()
        val trackCacheDir = File(context.filesDir, "track_cache").apply { mkdirs() }
        val result = mutableListOf<TrackEntry>()
        var totalSec = 0

        val estimatedCount = (targetWithBuffer / 180).coerceAtLeast(3)

        for (piece in candidates) {
            if (totalSec >= targetWithBuffer) break
            onProgress(result.size + 1, estimatedCount.coerceAtLeast(result.size + 1), piece.title)

            val file = downloadAndValidatePiece(piece, trackCacheDir) ?: continue
            val sec = parseLengthSeconds(piece.length).toDouble().coerceAtLeast(60.0)
            result.add(
                TrackEntry(
                    id = piece.uuid.ifBlank { piece.filename },
                    title = piece.title.ifBlank { piece.filename.removeSuffix(".mp3") },
                    artist = "Kevin MacLeod",
                    isrc = piece.isrc,
                    licenseText = "Creative Commons Attribution 4.0 (https://creativecommons.org/licenses/by/4.0/)",
                    sourceUrl = if (piece.isrc.isNotBlank()) {
                        "https://incompetech.com/music/royalty-free/index.html?isrc=${piece.isrc}"
                    } else {
                        "https://incompetech.com/music/royalty-free/music.html"
                    },
                    artistUrl = "http://incompetech.com/",
                    localFilePath = file.absolutePath,
                    durationSec = sec,
                    isCustom = false
                )
            )
            totalSec += sec.toInt()
        }

        if (result.isEmpty()) {
            throw IllegalStateException("Müzik dosyaları indirilemedi veya doğrulanamadı. İnternet bağlantınızı kontrol edin.")
        }

        return result
    }

    private fun downloadAndValidatePiece(piece: IncompetechPiece, cacheDir: File): File? {
        val safeName = piece.filename.replace(Regex("[^a-zA-Z0-9._-]"), "_")
        val destFile = File(cacheDir, safeName)
        if (destFile.exists() && isValidMp3(destFile)) {
            return destFile
        }
        if (destFile.exists()) {
            destFile.delete()
        }

        val encodedName = URLEncoder.encode(piece.filename, "UTF-8").replace("+", "%20")
        val url = MP3_BASE_URL + encodedName
        val req = Request.Builder()
            .url(url)
            .header("User-Agent", USER_AGENT)
            .header("Referer", REFERER)
            .build()

        val tempFile = File(cacheDir, "$safeName.tmp")
        return try {
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val body = resp.body ?: return null
                body.byteStream().use { input ->
                    FileOutputStream(tempFile).use { output ->
                        input.copyTo(output)
                    }
                }
            }
            if (isValidMp3(tempFile)) {
                if (destFile.exists()) destFile.delete()
                tempFile.renameTo(destFile)
                destFile
            } else {
                tempFile.delete()
                null
            }
        } catch (_: Exception) {
            tempFile.delete()
            null
        }
    }

    fun isValidMp3(file: File): Boolean {
        if (!file.exists() || file.length() <= MIN_MP3_BYTES) return false
        val header = ByteArray(16)
        val read = try {
            FileInputStream(file).use { it.read(header) }
        } catch (_: Exception) {
            return false
        }
        if (read < 3) return false

        val b0 = header[0].toInt() and 0xFF
        val b1 = header[1].toInt() and 0xFF
        val b2 = header[2].toInt() and 0xFF

        // ID3v2 header
        if (b0 == 0x49 && b1 == 0x44 && b2 == 0x33) return true
        // Raw MP3 frame sync (11 bits set)
        if (b0 == 0xFF && (b1 and 0xE0) == 0xE0) return true

        return false
    }

    fun findMatchingPiece(titleOrFilename: String, catalog: List<IncompetechPiece>): IncompetechPiece? {
        val normInput = normalizeForMatch(titleOrFilename)
        if (normInput.length < 3) return null
        return catalog.firstOrNull { piece ->
            val normTitle = normalizeForMatch(piece.title)
            val normFile = normalizeForMatch(piece.filename.substringBeforeLast("."))
            normTitle == normInput || normFile == normInput ||
                (normTitle.length >= 5 && normInput.contains(normTitle))
        }
    }

    private fun normalizeForMatch(value: String): String {
        return value.lowercase()
            .replace(Regex("[^a-z0-9]+"), " ")
            .trim()
    }
}
