package com.enchantedloops.app.model

import android.net.Uri
import kotlinx.serialization.Serializable

enum class ThemeOption(
    val displayTr: String,
    val internalKey: String,
    val tagList: List<String>,
    val hashtagSuffixes: List<String>
) {
    AUTO(
        displayTr = "Otomatik",
        internalKey = "auto",
        tagList = emptyList(),
        hashtagSuffixes = emptyList()
    ),
    CHRISTMAS_CALM(
        displayTr = "Yılbaşı sakin",
        internalKey = "christmas calm",
        tagList = listOf("christmas music", "cozy christmas", "christmas ambience", "holiday music"),
        hashtagSuffixes = listOf("#christmasmusic", "#cozychristmas")
    ),
    CHRISTMAS_ALL(
        displayTr = "Yılbaşı hepsi",
        internalKey = "christmas all",
        tagList = listOf("christmas music", "holiday music", "festive christmas", "christmas songs"),
        hashtagSuffixes = listOf("#christmasmusic", "#holidaymusic")
    ),
    CALM(
        displayTr = "Sakin-uyku",
        internalKey = "calm",
        tagList = listOf("calm music", "sleep music", "peaceful music", "ambient sleep"),
        hashtagSuffixes = listOf("#sleepmusic", "#calmmusic")
    ),
    CALM_PIANO(
        displayTr = "Piyano",
        internalKey = "calm piano",
        tagList = listOf("piano music", "calm piano", "soft piano", "relaxing piano"),
        hashtagSuffixes = listOf("#pianomusic", "#calmpiano")
    ),
    NATURE_CALM(
        displayTr = "Doğa-yağmur",
        internalKey = "nature calm",
        tagList = listOf("nature ambience", "rain ambience", "peaceful nature", "forest sounds"),
        hashtagSuffixes = listOf("#natureambience", "#ambientmusic")
    )
}

enum class DurationOption(
    val minutes: Int,
    val displayTr: String,
    val titleLabelEn: String,
    val descLabelEn: String
) {
    MIN_15(15, "15 dk", "15 Minutes", "15-minute"),
    MIN_30(30, "30 dk", "30 Minutes", "30-minute"),
    MIN_60(60, "60 dk", "1 Hour", "1-hour"),
    MIN_120(120, "120 dk", "2 Hours", "2-hour");

    val targetSeconds: Int get() = minutes * 60
}

@Serializable
data class IncompetechPiece(
    val uuid: String = "",
    val title: String = "",
    val filename: String = "",
    val length: String = "00:00",
    val instruments: String = "",
    val genre: String = "",
    val bpm: String? = null,
    val description: String = "",
    val feel: String = "",
    val isrc: String = "",
    val collection: String = "",
    val sheetmusic: String? = null,
    val video: String? = null,
    val itunes: String? = null,
    val filmmusicURL: String? = null
)

data class TrackEntry(
    val id: String,
    val title: String,
    val artist: String,
    val isrc: String,
    val licenseText: String,
    val sourceUrl: String,
    val artistUrl: String,
    val localFilePath: String,
    val durationSec: Double,
    val isCustom: Boolean = false
)

data class SuggestedTrack(
    val id: String,
    val title: String,
    val artist: String,
    val filename: String,
    val mp3Url: String,
    val localFilePath: String = "",
    val isrc: String = "",
    val licenseText: String,
    val sourceUrl: String,
    val durationSec: Int,
    val feel: String = "",
    val instruments: String = "",
    val description: String = "",
    val reasonTr: String = "",
    val isAiPick: Boolean = false,
    val isCustom: Boolean = false,
    val checked: Boolean = false
)

@Serializable
data class ChannelProfile(
    val channelUrl: String = "",
    val channelId: String = "",
    val channelName: String = "",
    val recentTitles: List<String> = emptyList(),
    val channelStyleTr: String = "",
    val musicPreferenceTr: String = "",
    val keywords: List<String> = emptyList(),
    val usedGemini: Boolean = false,
    val updatedAtMs: Long = 0L
)

data class CuratedTracksResult(
    val tracks: List<SuggestedTrack>,
    val curatorNoteTr: String = "",
    val usedAiCurator: Boolean = false
)

enum class SuitabilityStatus {
    SUITABLE,
    WARNING,
    REJECTED
}

data class CustomTrackAssessment(
    val id: String,
    val sourceUri: Uri,
    val cachedPath: String,
    val fileName: String,
    val title: String,
    val artist: String,
    val genre: String,
    val instruments: String,
    val durationSec: Double,
    val licenseText: String,
    val sourceUrl: String,
    val isrc: String,
    val status: SuitabilityStatus,
    val reasonTr: String,
    val suggestedTheme: ThemeOption?,
    val included: Boolean,
    val analyzedByAi: Boolean
)

data class TimelinePlacement(
    val track: TrackEntry,
    val startSec: Double,
    val durationSec: Double
)

data class SceneAnalysisResult(
    val scene: String,
    val keywords: List<String>,
    val usedGemini: Boolean
)

data class YouTubeMetadata(
    val title: String,
    val description: String,
    val hashtags: String,
    val tags: String,
    val fullTxtContent: String
)

data class BuildResult(
    val audioPath: String,
    val audioUri: Uri?,
    val txtUri: Uri?,
    val folderDisplay: String,
    val resolvedTheme: ThemeOption,
    val sceneTitle: String,
    val trackCount: Int,
    val totalDurationSec: Int,
    val metadata: YouTubeMetadata
)

data class BuildProgressState(
    val isRunning: Boolean = false,
    val stepText: String = "",
    val detailText: String = "",
    val progress: Float = 0f,
    val errorText: String? = null,
    val result: BuildResult? = null
)
