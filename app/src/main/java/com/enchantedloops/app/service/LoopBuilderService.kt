package com.enchantedloops.app.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import com.enchantedloops.app.MainActivity
import com.enchantedloops.app.R
import com.enchantedloops.app.audio.AudioMerger
import com.enchantedloops.app.data.IncompetechRepository
import com.enchantedloops.app.data.SceneAnalyzer
import com.enchantedloops.app.meta.YouTubeMetaGenerator
import com.enchantedloops.app.model.BuildProgressState
import com.enchantedloops.app.model.BuildResult
import com.enchantedloops.app.model.CustomTrackAssessment
import com.enchantedloops.app.model.DurationOption
import com.enchantedloops.app.model.ThemeOption
import com.enchantedloops.app.model.TrackEntry
import com.enchantedloops.app.storage.DownloadsSaver
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

class LoopBuilderService : Service() {

    companion object {
        private const val CHANNEL_ID = "enchanted_loops_build"
        private const val NOTIFICATION_ID = 4102

        const val EXTRA_MEDIA_URI = "extra_media_uri"
        const val EXTRA_THEME_NAME = "extra_theme_name"
        const val EXTRA_DURATION_MIN = "extra_duration_min"
        const val EXTRA_MANUAL_SCENE = "extra_manual_scene"
        const val EXTRA_GEMINI_KEY = "extra_gemini_key"
        const val EXTRA_ONLY_CUSTOM = "extra_only_custom"

        private val _progressState = MutableStateFlow(BuildProgressState())
        val progressState: StateFlow<BuildProgressState> = _progressState.asStateFlow()

        @Volatile
        var pendingCustomTracks: List<CustomTrackAssessment> = emptyList()

        @Volatile
        var pendingSuggestedTracks: List<com.enchantedloops.app.model.SuggestedTrack> = emptyList()

        @Volatile
        var pendingChannelProfile: com.enchantedloops.app.model.ChannelProfile? = null

        fun clearErrorOrResult() {
            _progressState.value = BuildProgressState()
        }
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent == null) {
            stopSelf()
            return START_NOT_STICKY
        }

        val mediaUri = intent.getStringExtra(EXTRA_MEDIA_URI)?.let { Uri.parse(it) }
        val themeName = intent.getStringExtra(EXTRA_THEME_NAME) ?: ThemeOption.AUTO.name
        val theme = runCatching { ThemeOption.valueOf(themeName) }.getOrDefault(ThemeOption.AUTO)
        val durationMin = intent.getIntExtra(EXTRA_DURATION_MIN, 30)
        val duration = DurationOption.entries.firstOrNull { it.minutes == durationMin } ?: DurationOption.MIN_30
        val manualScene = intent.getStringExtra(EXTRA_MANUAL_SCENE).orEmpty()
        val geminiKey = intent.getStringExtra(EXTRA_GEMINI_KEY).orEmpty()
        val onlyCustom = intent.getBooleanExtra(EXTRA_ONLY_CUSTOM, false)
        val customTracks = pendingCustomTracks
        val selectedSuggested = pendingSuggestedTracks
        val channelProfile = pendingChannelProfile

        val initialNotification = buildNotification("Hazırlık başlıyor...", 5)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ServiceCompat.startForeground(
                this,
                NOTIFICATION_ID,
                initialNotification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
            )
        } else {
            startForeground(NOTIFICATION_ID, initialNotification)
        }

        acquireWakeLock()

        scope.launch {
            runPipeline(
                mediaUri = mediaUri,
                selectedTheme = theme,
                duration = duration,
                manualScene = manualScene,
                geminiKey = geminiKey,
                customTracks = customTracks,
                selectedSuggested = selectedSuggested,
                channelProfile = channelProfile,
                onlyCustom = onlyCustom
            )
            releaseWakeLock()
            stopForeground(STOP_FOREGROUND_DETACH)
            stopSelf()
        }

        return START_NOT_STICKY
    }

    private fun runPipeline(
        mediaUri: Uri?,
        selectedTheme: ThemeOption,
        duration: DurationOption,
        manualScene: String,
        geminiKey: String,
        customTracks: List<CustomTrackAssessment>,
        selectedSuggested: List<com.enchantedloops.app.model.SuggestedTrack>,
        channelProfile: com.enchantedloops.app.model.ChannelProfile?,
        onlyCustom: Boolean
    ) {
        try {
            updateProgress("Sahne ve tema belirleniyor...", "Video/görsel inceleniyor", 0.08f)
            val sceneAnalyzer = SceneAnalyzer(applicationContext)
            val sceneResult = sceneAnalyzer.analyzeMedia(mediaUri, manualScene, geminiKey)
            val mediaFileName = if (mediaUri != null) sceneAnalyzer.resolveDisplayName(mediaUri) else ""

            val resolvedTheme = if (selectedTheme == ThemeOption.AUTO) {
                sceneAnalyzer.autoTheme(sceneResult.scene, sceneResult.keywords, mediaFileName)
            } else {
                selectedTheme
            }

            val repo = IncompetechRepository(applicationContext)
            val poolTracks = mutableListOf<TrackEntry>()
            val targetSeconds = duration.targetSeconds

            if (selectedSuggested.isNotEmpty()) {
                updateProgress(
                    "Seçilen parçalar indiriliyor...",
                    "${selectedSuggested.size} parça hazırlanıyor",
                    0.22f
                )
                val downloaded = repo.downloadSuggestedTracks(selectedSuggested) { cur, total, title ->
                    val frac = 0.22f + (0.23f * (cur.toFloat() / total.coerceAtLeast(1)))
                    updateProgress("Seçilen parçalar indiriliyor ($cur/$total)...", title, frac)
                }
                poolTracks.addAll(downloaded)
            } else {
                val customEntries = customTracks
                    .filter { it.included }
                    .map { ct ->
                        TrackEntry(
                            id = ct.id,
                            title = ct.title,
                            artist = ct.artist,
                            isrc = ct.isrc,
                            licenseText = ct.licenseText,
                            sourceUrl = ct.sourceUrl,
                            artistUrl = if (ct.artist == "Kevin MacLeod") "http://incompetech.com/" else "",
                            localFilePath = ct.cachedPath,
                            durationSec = ct.durationSec.coerceAtLeast(15.0),
                            isCustom = true
                        )
                    }

                val customTotalSec = customEntries.sumOf { it.durationSec }.toInt()
                poolTracks.addAll(customEntries)

                val needInternetTracks = !(onlyCustom && customEntries.isNotEmpty()) &&
                    (customTotalSec < (targetSeconds * 1.25).toInt())

                if (needInternetTracks) {
                    updateProgress(
                        "Müzik kataloğu ve kanal uyumu araştırılıyor...",
                        "Tema: ${resolvedTheme.displayTr}",
                        0.18f
                    )
                    val catalog = repo.getCatalog()

                    val remainingRequired = (targetSeconds - customTotalSec).coerceAtLeast(120)
                    val sceneWords = (sceneResult.scene.lowercase().split(Regex("[^a-z0-9]+")) +
                        sceneResult.keywords.map { it.lowercase() }).filter { it.length >= 3 }
                    val downloaded = repo.downloadTracksForTarget(
                        theme = resolvedTheme,
                        requiredSeconds = remainingRequired,
                        catalog = catalog,
                        sceneWords = sceneWords,
                        sceneTitle = sceneResult.scene,
                        keywords = sceneResult.keywords,
                        channelProfile = channelProfile,
                        geminiApiKey = geminiKey
                    ) { current, total, trackTitle ->
                        val frac = 0.20f + (0.25f * (current.toFloat() / total.coerceAtLeast(1)))
                        updateProgress(
                            "Müzikler indiriliyor ($current/$total)...",
                            trackTitle,
                            frac.coerceIn(0.20f, 0.45f)
                        )
                    }
                    poolTracks.addAll(downloaded)
                }
            }

            if (poolTracks.isEmpty()) {
                throw IllegalStateException("Kullanılacak hiç müzik parçası bulunamadı.")
            }

            val merger = AudioMerger(applicationContext)
            val mergeOutput = merger.buildAudio(poolTracks, targetSeconds) { detail, frac ->
                updateProgress("Parçalar birleştiriliyor...", detail, frac)
            }

            updateProgress("YouTube metni ve dosyalar kaydediliyor...", "İndirilenler/EnchantedLoops", 0.96f)
            val meta = YouTubeMetaGenerator.makeMeta(
                scene = sceneResult.scene,
                keywords = sceneResult.keywords,
                theme = resolvedTheme,
                duration = duration,
                timeline = mergeOutput.timeline
            )

            val saver = DownloadsSaver(applicationContext)
            val saved = saver.saveOutputs(mergeOutput.mp3File, meta.fullTxtContent)
            mergeOutput.mp3File.delete()

            val result = BuildResult(
                audioPath = "${saved.displayFolder}/muzik.mp3",
                audioUri = saved.audioUri,
                txtUri = saved.txtUri,
                folderDisplay = saved.displayFolder,
                resolvedTheme = resolvedTheme,
                sceneTitle = sceneResult.scene,
                trackCount = mergeOutput.timeline.size,
                totalDurationSec = targetSeconds,
                metadata = meta
            )

            _progressState.value = BuildProgressState(
                isRunning = false,
                stepText = "Hazır!",
                detailText = "${saved.displayFolder} klasörüne kaydedildi.",
                progress = 1f,
                errorText = null,
                result = result
            )
            updateNotification("Hazır! muzik.mp3 ve youtube.txt kaydedildi.", 100, ongoing = false)
        } catch (e: Exception) {
            val friendlyMsg = e.message ?: "Beklenmeyen bir hata oluştu."
            _progressState.value = BuildProgressState(
                isRunning = false,
                stepText = "",
                detailText = "",
                progress = 0f,
                errorText = friendlyMsg,
                result = null
            )
            updateNotification("İşlem tamamlanamadı: $friendlyMsg", 0, ongoing = false)
        }
    }

    private fun updateProgress(step: String, detail: String, progress: Float) {
        _progressState.value = BuildProgressState(
            isRunning = true,
            stepText = step,
            detailText = detail,
            progress = progress
        )
        updateNotification("$step $detail", (progress * 100).toInt(), ongoing = true)
    }

    private fun createNotificationChannel() {
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Müzik Hazırlama",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description = "Enchanted Loops arka plan ses birleştirme bildirimi"
        }
        manager.createNotificationChannel(channel)
    }

    private fun buildNotification(text: String, progressPct: Int, ongoing: Boolean = true): Notification {
        val openIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP
        }
        val pendingIntent = PendingIntent.getActivity(
            this,
            0,
            openIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_launcher_foreground)
            .setContentTitle("Enchanted Loops")
            .setContentText(text)
            .setContentIntent(pendingIntent)
            .setOngoing(ongoing)
            .setOnlyAlertOnce(true)
            .apply {
                if (ongoing) setProgress(100, progressPct.coerceIn(0, 100), false)
            }
            .build()
    }

    private fun updateNotification(text: String, progressPct: Int, ongoing: Boolean) {
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.notify(NOTIFICATION_ID, buildNotification(text, progressPct, ongoing))
    }

    private fun acquireWakeLock() {
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "EnchantedLoops::BuildWakeLock").apply {
            acquire(45 * 60 * 1000L)
        }
    }

    private fun releaseWakeLock() {
        try {
            if (wakeLock?.isHeld == true) wakeLock?.release()
        } catch (_: Exception) {
        }
    }

    override fun onDestroy() {
        releaseWakeLock()
        scope.cancel()
        super.onDestroy()
    }
}
