package com.enchantedloops.app.ui

import android.app.Application
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.enchantedloops.app.data.ChannelAnalyzer
import com.enchantedloops.app.data.IncompetechRepository
import com.enchantedloops.app.data.LocalAudioInspector
import com.enchantedloops.app.data.SceneAnalyzer
import com.enchantedloops.app.model.BuildProgressState
import com.enchantedloops.app.model.ChannelProfile
import com.enchantedloops.app.model.CustomTrackAssessment
import com.enchantedloops.app.model.DurationOption
import com.enchantedloops.app.model.SuggestedTrack
import com.enchantedloops.app.model.ThemeOption
import com.enchantedloops.app.service.LoopBuilderService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

data class MainUiState(
    val selectedMediaUri: Uri? = null,
    val selectedMediaName: String = "",
    val selectedTheme: ThemeOption = ThemeOption.AUTO,
    val selectedDuration: DurationOption = DurationOption.MIN_30,
    val manualSceneTitle: String = "",
    val geminiApiKey: String = "",
    val isGeminiKeySaved: Boolean = false,
    val channelUrlInput: String = "",
    val channelProfile: ChannelProfile? = null,
    val isConnectingChannel: Boolean = false,
    val channelError: String? = null,
    val customTracks: List<CustomTrackAssessment> = emptyList(),
    val isAnalyzingCustomTracks: Boolean = false,
    val customTracksStatusMsg: String = "",
    val onlyCustomTracks: Boolean = false,
    val suggestedTracks: List<SuggestedTrack> = emptyList(),
    val isLoadingSuggestions: Boolean = false,
    val detectedSceneForList: String = "",
    val detectedThemeForList: ThemeOption? = null,
    val curatorNoteTr: String = "",
    val usedAiCurator: Boolean = false,
    val suggestionsError: String? = null,
    val playingTrackId: String? = null,
    val isPreparingAudio: Boolean = false
)

class MainViewModel(application: Application) : AndroidViewModel(application) {

    companion object {
        private const val PREFS_NAME = "enchanted_loops_prefs"
        private const val KEY_GEMINI_API = "gemini_api_key"
        private const val KEY_CHANNEL_URL = "youtube_channel_url"
        private const val KEY_CHANNEL_PROFILE_JSON = "youtube_channel_profile_json"
    }

    private val appContext = application.applicationContext
    private val prefs = appContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val sceneAnalyzer = SceneAnalyzer(appContext)
    private val channelAnalyzer = ChannelAnalyzer()
    private val incompetechRepo = IncompetechRepository(appContext)
    private val localAudioInspector = LocalAudioInspector(appContext, incompetechRepo)

    private var mediaPlayer: MediaPlayer? = null

    private val savedChannelProfile: ChannelProfile? = runCatching {
        val raw = prefs.getString(KEY_CHANNEL_PROFILE_JSON, null) ?: return@runCatching null
        json.decodeFromString<ChannelProfile>(raw)
    }.getOrNull()

    private val _uiState = MutableStateFlow(
        MainUiState(
            geminiApiKey = prefs.getString(KEY_GEMINI_API, "").orEmpty(),
            isGeminiKeySaved = !prefs.getString(KEY_GEMINI_API, "").isNullOrBlank(),
            channelUrlInput = prefs.getString(KEY_CHANNEL_URL, "").orEmpty()
                .ifBlank { savedChannelProfile?.channelUrl.orEmpty() },
            channelProfile = savedChannelProfile
        )
    )
    val uiState: StateFlow<MainUiState> = _uiState.asStateFlow()

    val buildProgress: StateFlow<BuildProgressState> = LoopBuilderService.progressState

    fun onMediaSelected(uri: Uri?) {
        if (uri == null) return
        try {
            appContext.contentResolver.takePersistableUriPermission(
                uri,
                Intent.FLAG_GRANT_READ_URI_PERMISSION
            )
        } catch (_: Exception) {
        }
        val name = sceneAnalyzer.resolveDisplayName(uri)
        _uiState.value = _uiState.value.copy(
            selectedMediaUri = uri,
            selectedMediaName = name
        )
    }

    fun onThemeSelected(theme: ThemeOption) {
        _uiState.value = _uiState.value.copy(selectedTheme = theme)
    }

    fun onDurationSelected(duration: DurationOption) {
        _uiState.value = _uiState.value.copy(selectedDuration = duration)
    }

    fun onManualSceneChanged(value: String) {
        _uiState.value = _uiState.value.copy(manualSceneTitle = value)
    }

    fun onGeminiKeyChanged(value: String) {
        _uiState.value = _uiState.value.copy(geminiApiKey = value)
        val trimmed = value.trim()
        prefs.edit().putString(KEY_GEMINI_API, trimmed).apply()
        _uiState.value = _uiState.value.copy(isGeminiKeySaved = trimmed.isNotBlank())
    }

    fun clearGeminiKey() {
        prefs.edit().remove(KEY_GEMINI_API).apply()
        _uiState.value = _uiState.value.copy(geminiApiKey = "", isGeminiKeySaved = false)
    }

    fun onChannelUrlChanged(value: String) {
        _uiState.value = _uiState.value.copy(channelUrlInput = value, channelError = null)
        prefs.edit().putString(KEY_CHANNEL_URL, value.trim()).apply()
    }

    fun connectChannel(overrideUrl: String? = null) {
        val targetUrl = (overrideUrl ?: _uiState.value.channelUrlInput).trim()
        if (targetUrl.isBlank()) {
            _uiState.value = _uiState.value.copy(
                channelError = "Lütfen bir YouTube kanal linki girin."
            )
            return
        }
        prefs.edit().putString(KEY_CHANNEL_URL, targetUrl).apply()
        _uiState.value = _uiState.value.copy(
            channelUrlInput = targetUrl,
            isConnectingChannel = true,
            channelError = null
        )

        val apiKey = _uiState.value.geminiApiKey
        viewModelScope.launch {
            try {
                val profile = withContext(Dispatchers.IO) {
                    channelAnalyzer.analyzeChannel(targetUrl, apiKey)
                }
                prefs.edit()
                    .putString(KEY_CHANNEL_URL, profile.channelUrl)
                    .putString(KEY_CHANNEL_PROFILE_JSON, json.encodeToString(profile))
                    .apply()
                _uiState.value = _uiState.value.copy(
                    channelUrlInput = profile.channelUrl,
                    channelProfile = profile,
                    isConnectingChannel = false,
                    channelError = null
                )
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    isConnectingChannel = false,
                    channelError = e.message ?: "Kanal bağlanamadı."
                )
            }
        }
    }

    fun disconnectChannel() {
        prefs.edit()
            .remove(KEY_CHANNEL_URL)
            .remove(KEY_CHANNEL_PROFILE_JSON)
            .apply()
        _uiState.value = _uiState.value.copy(
            channelUrlInput = "",
            channelProfile = null,
            channelError = null
        )
    }

    fun onOnlyCustomChanged(onlyCustom: Boolean) {
        _uiState.value = _uiState.value.copy(onlyCustomTracks = onlyCustom)
    }

    fun listSuggestedTracks() {
        val state = _uiState.value
        stopPreview()
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(
                isLoadingSuggestions = true,
                suggestionsError = null
            )
            try {
                val bundle = withContext(Dispatchers.IO) {
                    val sceneResult = sceneAnalyzer.analyzeMedia(
                        state.selectedMediaUri,
                        state.manualSceneTitle,
                        state.geminiApiKey
                    )
                    val fileName = state.selectedMediaUri?.let { sceneAnalyzer.resolveDisplayName(it) }.orEmpty()
                    val theme = if (state.selectedTheme == ThemeOption.AUTO) {
                        sceneAnalyzer.autoTheme(sceneResult.scene, sceneResult.keywords, fileName)
                    } else {
                        state.selectedTheme
                    }
                    val catalog = incompetechRepo.getCatalog()
                    val curated = incompetechRepo.suggestTracksForVisual(
                        scene = sceneResult.scene,
                        keywords = sceneResult.keywords,
                        theme = theme,
                        catalog = catalog,
                        channelProfile = state.channelProfile,
                        geminiApiKey = state.geminiApiKey,
                        limit = 35
                    )
                    val customSuggested = state.customTracks
                        .filter { it.included }
                        .map { ct ->
                            SuggestedTrack(
                                id = ct.id,
                                title = ct.title,
                                artist = ct.artist,
                                filename = ct.fileName,
                                mp3Url = "",
                                localFilePath = ct.cachedPath,
                                isrc = ct.isrc,
                                licenseText = ct.licenseText,
                                sourceUrl = ct.sourceUrl,
                                durationSec = ct.durationSec.toInt().coerceAtLeast(15),
                                feel = ct.genre,
                                instruments = ct.instruments,
                                description = ct.reasonTr,
                                reasonTr = ct.reasonTr,
                                isAiPick = false,
                                isCustom = true,
                                checked = true
                            )
                        }
                    Triple(sceneResult, theme, curated.copy(tracks = customSuggested + curated.tracks))
                }

                val sceneRes = bundle.first
                val resolvedTheme = bundle.second
                val curated = bundle.third

                val targetSec = state.selectedDuration.targetSeconds
                var acc = curated.tracks.filter { it.checked }.sumOf { it.durationSec }
                val prechecked = curated.tracks.map { item ->
                    if (item.checked) {
                        item
                    } else if (acc < targetSec) {
                        acc += item.durationSec
                        item.copy(checked = true)
                    } else {
                        item
                    }
                }

                _uiState.value = _uiState.value.copy(
                    suggestedTracks = prechecked,
                    isLoadingSuggestions = false,
                    detectedSceneForList = sceneRes.scene,
                    detectedThemeForList = resolvedTheme,
                    curatorNoteTr = curated.curatorNoteTr,
                    usedAiCurator = curated.usedAiCurator
                )
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(
                    isLoadingSuggestions = false,
                    suggestionsError = e.message ?: "Müzik listesi yüklenemedi."
                )
            }
        }
    }

    fun toggleSuggestedTrack(id: String) {
        _uiState.value = _uiState.value.copy(
            suggestedTracks = _uiState.value.suggestedTracks.map {
                if (it.id == id) it.copy(checked = !it.checked) else it
            }
        )
    }

    fun autoCheckToTargetDuration() {
        val targetSec = _uiState.value.selectedDuration.targetSeconds
        var acc = 0
        _uiState.value = _uiState.value.copy(
            suggestedTracks = _uiState.value.suggestedTracks.map { item ->
                if (acc < targetSec) {
                    acc += item.durationSec
                    item.copy(checked = true)
                } else {
                    item.copy(checked = false)
                }
            }
        )
    }

    fun clearAllSuggestedChecks() {
        _uiState.value = _uiState.value.copy(
            suggestedTracks = _uiState.value.suggestedTracks.map { it.copy(checked = false) }
        )
    }

    fun playOrStopPreview(track: SuggestedTrack) {
        if (_uiState.value.playingTrackId == track.id) {
            stopPreview()
            return
        }
        stopPreview()
        _uiState.value = _uiState.value.copy(playingTrackId = track.id, isPreparingAudio = true)

        try {
            val mp = MediaPlayer().apply {
                setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                        .build()
                )
                if (track.isCustom && track.localFilePath.isNotBlank()) {
                    setDataSource(track.localFilePath)
                } else {
                    setDataSource(appContext, Uri.parse(track.mp3Url), IncompetechRepository.previewHeaders())
                }
                setOnPreparedListener { player ->
                    _uiState.value = _uiState.value.copy(isPreparingAudio = false)
                    player.start()
                }
                setOnCompletionListener {
                    stopPreview()
                }
                setOnErrorListener { _, _, _ ->
                    stopPreview()
                    true
                }
                prepareAsync()
            }
            mediaPlayer = mp
        } catch (_: Exception) {
            stopPreview()
        }
    }

    fun stopPreview() {
        try {
            mediaPlayer?.stop()
        } catch (_: Exception) {
        }
        try {
            mediaPlayer?.release()
        } catch (_: Exception) {
        }
        mediaPlayer = null
        _uiState.value = _uiState.value.copy(playingTrackId = null, isPreparingAudio = false)
    }

    fun addAndEvaluateCustomTracks(uris: List<Uri>) {
        if (uris.isEmpty()) return
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(
                isAnalyzingCustomTracks = true,
                customTracksStatusMsg = "Kendi müziklerin inceleniyor ve bilgileri bulunuyor..."
            )
            val currentTheme = _uiState.value.selectedTheme
            val key = _uiState.value.geminiApiKey

            val newAssessments = withContext(Dispatchers.IO) {
                val catalog = runCatching { incompetechRepo.getCatalog() }.getOrDefault(emptyList())
                uris.mapNotNull { uri ->
                    runCatching {
                        localAudioInspector.inspectAndEvaluate(
                            uri = uri,
                            selectedTheme = currentTheme,
                            catalog = catalog,
                            geminiApiKey = key
                        )
                    }.getOrNull()
                }
            }

            _uiState.value = _uiState.value.copy(
                customTracks = _uiState.value.customTracks + newAssessments,
                isAnalyzingCustomTracks = false,
                customTracksStatusMsg = if (newAssessments.isNotEmpty()) {
                    "${newAssessments.size} parça incelendi."
                } else {
                    "Seçilen dosyalar okunamadı."
                }
            )
        }
    }

    fun toggleCustomTrackIncluded(id: String) {
        _uiState.value = _uiState.value.copy(
            customTracks = _uiState.value.customTracks.map {
                if (it.id == id) it.copy(included = !it.included) else it
            }
        )
    }

    fun removeCustomTrack(id: String) {
        _uiState.value = _uiState.value.copy(
            customTracks = _uiState.value.customTracks.filterNot { it.id == id }
        )
    }

    fun startAutoBuild() {
        stopPreview()
        val state = _uiState.value
        LoopBuilderService.clearErrorOrResult()
        LoopBuilderService.pendingCustomTracks = state.customTracks
        LoopBuilderService.pendingSuggestedTracks = emptyList()
        LoopBuilderService.pendingChannelProfile = state.channelProfile
        launchBuildService(state)
    }

    fun startSelectedBuild() {
        stopPreview()
        val state = _uiState.value
        val checked = state.suggestedTracks.filter { it.checked }
        if (checked.isEmpty()) {
            startAutoBuild()
            return
        }
        LoopBuilderService.clearErrorOrResult()
        LoopBuilderService.pendingCustomTracks = state.customTracks
        LoopBuilderService.pendingSuggestedTracks = checked
        LoopBuilderService.pendingChannelProfile = state.channelProfile
        launchBuildService(state)
    }

    private fun launchBuildService(state: MainUiState) {
        val intent = Intent(appContext, LoopBuilderService::class.java).apply {
            state.selectedMediaUri?.let { putExtra(LoopBuilderService.EXTRA_MEDIA_URI, it.toString()) }
            putExtra(LoopBuilderService.EXTRA_THEME_NAME, state.selectedTheme.name)
            putExtra(LoopBuilderService.EXTRA_DURATION_MIN, state.selectedDuration.minutes)
            putExtra(LoopBuilderService.EXTRA_MANUAL_SCENE, state.manualSceneTitle)
            putExtra(LoopBuilderService.EXTRA_GEMINI_KEY, state.geminiApiKey)
            putExtra(LoopBuilderService.EXTRA_ONLY_CUSTOM, state.onlyCustomTracks)
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            appContext.startForegroundService(intent)
        } else {
            appContext.startService(intent)
        }
    }

    override fun onCleared() {
        stopPreview()
        super.onCleared()
    }
}
