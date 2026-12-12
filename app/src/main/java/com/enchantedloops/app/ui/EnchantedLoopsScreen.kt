package com.enchantedloops.app.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AudioFile
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material.icons.rounded.Key
import androidx.compose.material.icons.rounded.LibraryMusic
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.QueueMusic
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material.icons.rounded.VideoLibrary
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.enchantedloops.app.model.CustomTrackAssessment
import com.enchantedloops.app.model.DurationOption
import com.enchantedloops.app.model.SuggestedTrack
import com.enchantedloops.app.model.SuitabilityStatus
import com.enchantedloops.app.model.ThemeOption
import java.util.Locale

private val BgDark = Color(0xFF0B0F17)
private val SurfaceCard = Color(0xFF131924)
private val SurfaceMuted = Color(0xFF1A2232)
private val BorderSubtle = Color(0xFF263042)
private val AccentAmber = Color(0xFFF59E0B)
private val TextPrimary = Color(0xFFF1F5F9)
private val TextSecondary = Color(0xFF94A3B8)
private val StatusGreen = Color(0xFF22C55E)
private val StatusRed = Color(0xFFEF4444)

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun EnchantedLoopsScreen(viewModel: MainViewModel) {
    val ui by viewModel.uiState.collectAsState()
    val progress by viewModel.buildProgress.collectAsState()
    val context = LocalContext.current
    val scrollState = rememberScrollState()

    var showApiKeyInput by remember { mutableStateOf(!ui.isGeminiKeySaved) }
    var maskKey by remember { mutableStateOf(true) }

    val mediaPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument()
    ) { uri: Uri? ->
        viewModel.onMediaSelected(uri)
    }

    val audioPicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenMultipleDocuments()
    ) { uris: List<Uri> ->
        if (uris.isNotEmpty()) {
            viewModel.addAndEvaluateCustomTracks(uris)
        }
    }

    val checkedTracks = ui.suggestedTracks.filter { it.checked }
    val selectedTotalSec = checkedTracks.sumOf { it.durationSec }

    Scaffold(
        containerColor = BgDark
    ) { paddingValues ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(paddingValues)
                .verticalScroll(scrollState)
                .padding(horizontal = 16.dp, vertical = 18.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            // Header
            Column {
                Text(
                    text = "Enchanted Loops",
                    fontSize = 24.sp,
                    fontWeight = FontWeight.Bold,
                    color = TextPrimary
                )
                Text(
                    text = "Görsele göre müzikleri listele, dinle, tik at ve birleştir",
                    fontSize = 13.sp,
                    color = TextSecondary
                )
            }

            // 1. Video / Image Selection
            SectionCard(title = "1. Video veya Görsel Seç") {
                OutlinedButton(
                    onClick = { mediaPicker.launch(arrayOf("video/*", "image/*")) },
                    modifier = Modifier.fillMaxWidth().height(48.dp),
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, if (ui.selectedMediaUri != null) AccentAmber else BorderSubtle),
                    colors = ButtonDefaults.outlinedButtonColors(
                        containerColor = SurfaceMuted,
                        contentColor = TextPrimary
                    )
                ) {
                    Icon(
                        imageVector = Icons.Rounded.VideoLibrary,
                        contentDescription = null,
                        tint = AccentAmber,
                        modifier = Modifier.size(20.dp)
                    )
                    Spacer(Modifier.width(10.dp))
                    Text(
                        text = if (ui.selectedMediaName.isNotBlank()) {
                            ui.selectedMediaName
                        } else {
                            "Video veya görsel seç (isteğe bağlı)"
                        },
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }

            // 2. Duration Selection
            SectionCard(title = "2. Süre") {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    DurationOption.entries.forEach { dur ->
                        val selected = ui.selectedDuration == dur
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .height(44.dp)
                                .background(
                                    color = if (selected) AccentAmber else SurfaceMuted,
                                    shape = RoundedCornerShape(10.dp)
                                )
                                .clickable(enabled = !progress.isRunning) {
                                    viewModel.onDurationSelected(dur)
                                },
                            contentAlignment = Alignment.Center
                        ) {
                            Text(
                                text = dur.displayTr,
                                fontSize = 14.sp,
                                fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                                color = if (selected) Color(0xFF0B0F17) else TextPrimary
                            )
                        }
                    }
                }
            }

            // 3. Theme Selection
            SectionCard(title = "3. Müzik Teması") {
                FlowRow(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    ThemeOption.entries.forEach { theme ->
                        val selected = ui.selectedTheme == theme
                        Box(
                            modifier = Modifier
                                .background(
                                    color = if (selected) AccentAmber else SurfaceMuted,
                                    shape = RoundedCornerShape(10.dp)
                                )
                                .clickable(enabled = !progress.isRunning) {
                                    viewModel.onThemeSelected(theme)
                                }
                                .padding(horizontal = 14.dp, vertical = 10.dp)
                        ) {
                            Text(
                                text = theme.displayTr,
                                fontSize = 13.sp,
                                fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                                color = if (selected) Color(0xFF0B0F17) else TextPrimary
                            )
                        }
                    }
                }
            }

            // 4. Optional Scene Title, YouTube Channel Link & Gemini API Key
            var showChannelInput by remember(ui.channelProfile) { mutableStateOf(ui.channelProfile == null) }
            SectionCard(title = "4. Kanal Bağlantısı, Sahne ve Yapay Zekâ (İsteğe Bağlı)") {
                OutlinedTextField(
                    value = ui.manualSceneTitle,
                    onValueChange = viewModel::onManualSceneChanged,
                    label = { Text("Sahne başlığı (boş bırakırsan otomatik bulunur)") },
                    placeholder = { Text("Örn: Cozy Fireplace Cabin in Snow") },
                    singleLine = true,
                    enabled = !progress.isRunning,
                    modifier = Modifier.fillMaxWidth(),
                    colors = textFieldColors()
                )

                Spacer(Modifier.height(10.dp))

                // YouTube Channel Connection (Saved once on device)
                val channelProf = ui.channelProfile
                if (channelProf != null && !showChannelInput) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(SurfaceMuted, RoundedCornerShape(10.dp))
                            .padding(10.dp)
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                text = "Bağlı Kanal: ${channelProf.channelName}",
                                fontSize = 13.sp,
                                fontWeight = FontWeight.SemiBold,
                                color = StatusGreen,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.weight(1f)
                            )
                            Row {
                                TextButton(
                                    onClick = { viewModel.connectChannel(channelProf.channelUrl) },
                                    enabled = !ui.isConnectingChannel
                                ) {
                                    Text("Yenile", fontSize = 11.sp, color = AccentAmber)
                                }
                                TextButton(onClick = { showChannelInput = true }) {
                                    Text("Değiştir", fontSize = 11.sp, color = TextSecondary)
                                }
                            }
                        }
                        if (channelProf.channelStyleTr.isNotBlank()) {
                            Text(
                                text = channelProf.channelStyleTr,
                                fontSize = 11.sp,
                                color = TextPrimary
                            )
                        }
                        if (channelProf.musicPreferenceTr.isNotBlank()) {
                            Text(
                                text = channelProf.musicPreferenceTr,
                                fontSize = 11.sp,
                                color = TextSecondary,
                                modifier = Modifier.padding(top = 2.dp)
                            )
                        }
                    }
                } else {
                    OutlinedTextField(
                        value = ui.channelUrlInput,
                        onValueChange = viewModel::onChannelUrlChanged,
                        label = { Text("YouTube Kanal Linki (müzikleri kanala göre seçer)") },
                        placeholder = { Text("https://www.youtube.com/@EnchantedLoops") },
                        singleLine = true,
                        enabled = !progress.isRunning && !ui.isConnectingChannel,
                        modifier = Modifier.fillMaxWidth(),
                        colors = textFieldColors()
                    )
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Button(
                            onClick = { viewModel.connectChannel() },
                            enabled = !ui.isConnectingChannel && !progress.isRunning,
                            shape = RoundedCornerShape(8.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = AccentAmber,
                                contentColor = BgDark
                            )
                        ) {
                            if (ui.isConnectingChannel) {
                                CircularProgressIndicator(
                                    modifier = Modifier.size(14.dp),
                                    strokeWidth = 2.dp,
                                    color = BgDark
                                )
                                Spacer(Modifier.width(6.dp))
                                Text("İnceleniyor...", fontSize = 12.sp)
                            } else {
                                Text("Kanalı Bağla", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                            }
                        }
                        TextButton(
                            onClick = { viewModel.connectChannel("https://www.youtube.com/@EnchantedLoops") },
                            enabled = !ui.isConnectingChannel && !progress.isRunning
                        ) {
                            Text("@EnchantedLoops Bağla", fontSize = 11.sp, color = AccentAmber)
                        }
                        if (channelProf != null) {
                            TextButton(onClick = { showChannelInput = false }) {
                                Text("İptal", fontSize = 11.sp, color = TextSecondary)
                            }
                        }
                    }
                }

                ui.channelError?.let { chErr ->
                    Text(
                        text = chErr,
                        fontSize = 11.sp,
                        color = StatusRed,
                        modifier = Modifier.padding(top = 4.dp)
                    )
                }

                Spacer(Modifier.height(10.dp))

                if (ui.isGeminiKeySaved && !showApiKeyInput) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(
                                imageVector = Icons.Rounded.Key,
                                contentDescription = null,
                                tint = StatusGreen,
                                modifier = Modifier.size(16.dp)
                            )
                            Spacer(Modifier.width(6.dp))
                            Text(
                                text = "Gemini anahtarı cihazda kayıtlı",
                                fontSize = 12.sp,
                                color = StatusGreen
                            )
                        }
                        Row {
                            TextButton(onClick = { showApiKeyInput = true }) {
                                Text("Değiştir", fontSize = 12.sp, color = AccentAmber)
                            }
                            TextButton(onClick = {
                                viewModel.clearGeminiKey()
                                showApiKeyInput = true
                            }) {
                                Text("Sil", fontSize = 12.sp, color = TextSecondary)
                            }
                        }
                    }
                } else {
                    OutlinedTextField(
                        value = ui.geminiApiKey,
                        onValueChange = viewModel::onGeminiKeyChanged,
                        label = { Text("Ücretsiz Gemini API Anahtarı (bir kere sorulur)") },
                        placeholder = { Text("AIza...") },
                        singleLine = true,
                        visualTransformation = if (maskKey) PasswordVisualTransformation() else VisualTransformation.None,
                        trailingIcon = {
                            TextButton(onClick = { maskKey = !maskKey }) {
                                Text(if (maskKey) "Göster" else "Gizle", fontSize = 11.sp, color = AccentAmber)
                            }
                        },
                        modifier = Modifier.fillMaxWidth(),
                        colors = textFieldColors()
                    )
                    Text(
                        text = "Anahtar girildiğinde görsel ve kanal videoları incelenip en uygun müzikler özenle seçilir.",
                        fontSize = 11.sp,
                        color = TextSecondary,
                        modifier = Modifier.padding(top = 4.dp)
                    )
                }
            }

            // Primary Automatic CTA Button: HER ZAMAN OTOMATİK HAZIRLA
            Button(
                onClick = { viewModel.startAutoBuild() },
                enabled = !progress.isRunning && !ui.isAnalyzingCustomTracks,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(56.dp),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = AccentAmber,
                    contentColor = Color(0xFF0B0F17),
                    disabledContainerColor = AccentAmber.copy(alpha = 0.45f)
                )
            ) {
                if (progress.isRunning) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(20.dp),
                        strokeWidth = 2.5.dp,
                        color = Color(0xFF0B0F17)
                    )
                    Spacer(Modifier.width(12.dp))
                    Text("Hazırlanıyor...", fontSize = 16.sp, fontWeight = FontWeight.Bold)
                } else {
                    Icon(Icons.Rounded.PlayArrow, contentDescription = null)
                    Spacer(Modifier.width(8.dp))
                    Text(
                        text = "Hazırla (Tam Otomatik)",
                        fontSize = 16.sp,
                        fontWeight = FontWeight.Bold
                    )
                }
            }

            // Optional Joker Section: Kendin dinle & seç veya kendi müziğini ekle
            var jokerExpanded by remember { mutableStateOf(false) }
            SectionCard(title = "Joker (İsteğe Bağlı: Kendin Dinle, Seç veya Kendi Müziğini Ekle)") {
                OutlinedButton(
                    onClick = { jokerExpanded = !jokerExpanded },
                    modifier = Modifier.fillMaxWidth().height(42.dp),
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, BorderSubtle),
                    colors = ButtonDefaults.outlinedButtonColors(
                        containerColor = SurfaceMuted,
                        contentColor = TextPrimary
                    )
                ) {
                    Text(
                        text = if (jokerExpanded) "Joker Seçenekleri Gizle" else "Joker Seçenekleri Aç (Müzik Dinle / Ekle)",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium
                    )
                }

                if (jokerExpanded || ui.suggestedTracks.isNotEmpty() || ui.customTracks.isNotEmpty()) {
                    Spacer(Modifier.height(12.dp))

                    OutlinedButton(
                        onClick = { audioPicker.launch(arrayOf("audio/*")) },
                        enabled = !ui.isAnalyzingCustomTracks && !progress.isRunning,
                        modifier = Modifier.fillMaxWidth().height(46.dp),
                        shape = RoundedCornerShape(10.dp),
                        border = BorderStroke(1.dp, BorderSubtle),
                        colors = ButtonDefaults.outlinedButtonColors(
                            containerColor = SurfaceMuted,
                            contentColor = TextPrimary
                        )
                    ) {
                        if (ui.isAnalyzingCustomTracks) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(18.dp),
                                strokeWidth = 2.dp,
                                color = AccentAmber
                            )
                            Spacer(Modifier.width(10.dp))
                            Text("Parçalar analiz ediliyor...")
                        } else {
                            Icon(
                                imageVector = Icons.Rounded.LibraryMusic,
                                contentDescription = null,
                                tint = AccentAmber,
                                modifier = Modifier.size(20.dp)
                            )
                            Spacer(Modifier.width(10.dp))
                            Text("Kendi Müziğini Ekle ve Programa Sor")
                        }
                    }

                    if (ui.customTracksStatusMsg.isNotBlank()) {
                        Text(
                            text = ui.customTracksStatusMsg,
                            fontSize = 12.sp,
                            color = TextSecondary,
                            modifier = Modifier.padding(top = 6.dp)
                        )
                    }

                    if (ui.customTracks.isNotEmpty()) {
                        Spacer(Modifier.height(10.dp))
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            ui.customTracks.forEach { track ->
                                CustomTrackRow(
                                    track = track,
                                    onToggle = { viewModel.toggleCustomTrackIncluded(track.id) },
                                    onRemove = { viewModel.removeCustomTrack(track.id) }
                                )
                            }
                        }

                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(top = 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text(
                                text = "Sadece kendi seçtiğim müzikleri kullan",
                                fontSize = 13.sp,
                                color = TextPrimary
                            )
                            Switch(
                                checked = ui.onlyCustomTracks,
                                onCheckedChange = viewModel::onOnlyCustomChanged,
                                colors = SwitchDefaults.colors(
                                    checkedThumbColor = BgDark,
                                    checkedTrackColor = AccentAmber
                                )
                            )
                        }
                    }

                    Spacer(Modifier.height(10.dp))

                    OutlinedButton(
                        onClick = { viewModel.listSuggestedTracks() },
                        enabled = !ui.isLoadingSuggestions && !progress.isRunning,
                        modifier = Modifier.fillMaxWidth().height(48.dp),
                        shape = RoundedCornerShape(10.dp),
                        border = BorderStroke(1.dp, AccentAmber.copy(alpha = 0.7f)),
                        colors = ButtonDefaults.outlinedButtonColors(
                            containerColor = SurfaceMuted,
                            contentColor = AccentAmber
                        )
                    ) {
                        if (ui.isLoadingSuggestions) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(18.dp),
                                strokeWidth = 2.dp,
                                color = AccentAmber
                            )
                            Spacer(Modifier.width(10.dp))
                            Text("Görsele göre en etkili müzikler aranıyor...")
                        } else {
                            Icon(Icons.Rounded.QueueMusic, contentDescription = null)
                            Spacer(Modifier.width(8.dp))
                            Text("Müzikleri Listele ve Dinle", fontWeight = FontWeight.SemiBold)
                        }
                    }

                    ui.suggestionsError?.let { err ->
                        Text(
                            text = err,
                            fontSize = 12.sp,
                            color = StatusRed,
                            modifier = Modifier.padding(top = 8.dp)
                        )
                    }

                    if (ui.suggestedTracks.isNotEmpty()) {
                        Spacer(Modifier.height(10.dp))

                        if (ui.curatorNoteTr.isNotBlank()) {
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .background(SurfaceMuted, RoundedCornerShape(10.dp))
                                    .padding(10.dp)
                            ) {
                                Text(
                                    text = ui.curatorNoteTr,
                                    fontSize = 12.sp,
                                    color = AccentAmber,
                                    lineHeight = 17.sp
                                )
                            }
                            Spacer(Modifier.height(8.dp))
                        }

                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Column {
                                Text(
                                    text = "Seçilen: ${formatMmSs(selectedTotalSec)} / Hedef: ${ui.selectedDuration.minutes}:00 (${checkedTracks.size} parça)",
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    color = if (selectedTotalSec >= ui.selectedDuration.targetSeconds) StatusGreen else AccentAmber
                                )
                                ui.detectedThemeForList?.let { dt ->
                                    Text(
                                        text = "Algılanan: ${ui.detectedSceneForList} · ${dt.displayTr}",
                                        fontSize = 11.sp,
                                        color = TextSecondary,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                }
                            }
                        }

                        Row(
                            modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            TextButton(onClick = { viewModel.autoCheckToTargetDuration() }) {
                                Text("Süreye Göre Seç", fontSize = 12.sp, color = AccentAmber)
                            }
                            TextButton(onClick = { viewModel.clearAllSuggestedChecks() }) {
                                Text("Tümünü Temizle", fontSize = 12.sp, color = TextSecondary)
                            }
                        }

                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            ui.suggestedTracks.forEach { track ->
                                SuggestedTrackRow(
                                    track = track,
                                    isPlaying = ui.playingTrackId == track.id,
                                    isPreparing = ui.playingTrackId == track.id && ui.isPreparingAudio,
                                    onToggleCheck = { viewModel.toggleSuggestedTrack(track.id) },
                                    onTogglePlay = { viewModel.playOrStopPreview(track) }
                                )
                            }
                        }

                        if (checkedTracks.isNotEmpty()) {
                            Spacer(Modifier.height(12.dp))
                            Button(
                                onClick = { viewModel.startSelectedBuild() },
                                enabled = !progress.isRunning,
                                modifier = Modifier.fillMaxWidth().height(48.dp),
                                shape = RoundedCornerShape(10.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = StatusGreen,
                                    contentColor = Color(0xFF052E16)
                                )
                            ) {
                                Icon(Icons.Rounded.PlayArrow, contentDescription = null)
                                Spacer(Modifier.width(8.dp))
                                Text(
                                    text = "Joker: Seçilenleri Birleştir (${checkedTracks.size} parça)",
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.Bold
                                )
                            }
                        }
                    }
                }
            }

            // Progress Section
            if (progress.isRunning) {
                Card(
                    colors = CardDefaults.cardColors(containerColor = SurfaceCard),
                    border = BorderStroke(1.dp, BorderSubtle),
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.padding(14.dp)) {
                        Text(
                            text = progress.stepText,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = AccentAmber
                        )
                        if (progress.detailText.isNotBlank()) {
                            Text(
                                text = progress.detailText,
                                fontSize = 12.sp,
                                color = TextSecondary,
                                modifier = Modifier.padding(top = 2.dp)
                            )
                        }
                        Spacer(Modifier.height(10.dp))
                        LinearProgressIndicator(
                            progress = { progress.progress.coerceIn(0f, 1f) },
                            modifier = Modifier.fillMaxWidth().height(6.dp),
                            color = AccentAmber,
                            trackColor = SurfaceMuted
                        )
                    }
                }
            }

            // Error Card
            progress.errorText?.let { err ->
                Card(
                    colors = CardDefaults.cardColors(containerColor = Color(0xFF281216)),
                    border = BorderStroke(1.dp, StatusRed.copy(alpha = 0.6f)),
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Row(
                        modifier = Modifier.padding(14.dp),
                        verticalAlignment = Alignment.Top
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.ErrorOutline,
                            contentDescription = null,
                            tint = StatusRed,
                            modifier = Modifier.size(20.dp)
                        )
                        Spacer(Modifier.width(10.dp))
                        Text(text = err, fontSize = 13.sp, color = Color(0xFFFECACA))
                    }
                }
            }

            // Results Area
            progress.result?.let { res ->
                Card(
                    colors = CardDefaults.cardColors(containerColor = Color(0xFF0E2219)),
                    border = BorderStroke(1.dp, StatusGreen.copy(alpha = 0.5f)),
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.padding(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(
                                imageVector = Icons.Rounded.CheckCircle,
                                contentDescription = null,
                                tint = StatusGreen
                            )
                            Spacer(Modifier.width(8.dp))
                            Text(
                                text = "Hazır! (${res.resolvedTheme.displayTr} · ${res.trackCount} parça)",
                                fontWeight = FontWeight.Bold,
                                fontSize = 15.sp,
                                color = TextPrimary
                            )
                        }
                        Text(
                            text = "Kaydedildi: ${res.folderDisplay}/muzik.mp3 ve youtube.txt",
                            fontSize = 12.sp,
                            color = Color(0xFFA7F3D0),
                            modifier = Modifier.padding(top = 4.dp)
                        )

                        Spacer(Modifier.height(10.dp))
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Button(
                                onClick = {
                                    res.audioUri?.let { uri ->
                                        val share = Intent(Intent.ACTION_SEND).apply {
                                            type = "audio/mpeg"
                                            putExtra(Intent.EXTRA_STREAM, uri)
                                            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                                        }
                                        context.startActivity(Intent.createChooser(share, "muzik.mp3 Paylaş"))
                                    }
                                },
                                modifier = Modifier.weight(1f),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = StatusGreen,
                                    contentColor = Color(0xFF052E16)
                                )
                            ) {
                                Icon(Icons.Rounded.Share, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Müziği Paylaş", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                            }

                            OutlinedButton(
                                onClick = {
                                    res.audioUri?.let { uri ->
                                        val open = Intent(Intent.ACTION_VIEW).apply {
                                            setDataAndType(uri, "audio/mpeg")
                                            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                                        }
                                        runCatching { context.startActivity(open) }
                                            .onFailure {
                                                Toast.makeText(
                                                    context,
                                                    "İndirilenler/EnchantedLoops klasöründen açabilirsiniz.",
                                                    Toast.LENGTH_LONG
                                                ).show()
                                            }
                                    }
                                },
                                modifier = Modifier.weight(1f),
                                border = BorderStroke(1.dp, StatusGreen.copy(alpha = 0.6f)),
                                colors = ButtonDefaults.outlinedButtonColors(contentColor = TextPrimary)
                            ) {
                                Icon(Icons.Rounded.FolderOpen, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(Modifier.width(6.dp))
                                Text("Müziği Aç", fontSize = 13.sp)
                            }
                        }
                    }
                }

                CopyMetaCard(
                    title = "YouTube Başlığı (${res.metadata.title.length}/100)",
                    content = res.metadata.title,
                    onCopy = { copyToClipboard(context, "Başlık", res.metadata.title) }
                )

                CopyMetaCard(
                    title = "YouTube Açıklaması (Zaman Damgalı & Kredili)",
                    content = res.metadata.description,
                    monospace = true,
                    onCopy = { copyToClipboard(context, "Açıklama", res.metadata.description) }
                )

                CopyMetaCard(
                    title = "Hashtagler",
                    content = res.metadata.hashtags,
                    onCopy = { copyToClipboard(context, "Hashtag", res.metadata.hashtags) }
                )

                CopyMetaCard(
                    title = "Etiketler (${res.metadata.tags.length}/450)",
                    content = res.metadata.tags,
                    onCopy = { copyToClipboard(context, "Etiketler", res.metadata.tags) }
                )

                Card(
                    colors = CardDefaults.cardColors(containerColor = SurfaceCard),
                    border = BorderStroke(1.dp, AccentAmber.copy(alpha = 0.5f)),
                    shape = RoundedCornerShape(10.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        text = "Hatırlatma: Yükleme ekranında 'Değiştirilmiş/sentetik içerik' sorusunu işaretle.",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                        color = AccentAmber,
                        modifier = Modifier.padding(12.dp)
                    )
                }
            }

            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun SuggestedTrackRow(
    track: SuggestedTrack,
    isPlaying: Boolean,
    isPreparing: Boolean,
    onToggleCheck: () -> Unit,
    onTogglePlay: () -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(
                if (track.checked) AccentAmber.copy(alpha = 0.12f) else SurfaceMuted,
                RoundedCornerShape(10.dp)
            )
            .clickable { onToggleCheck() }
            .padding(horizontal = 8.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Checkbox(
            checked = track.checked,
            onCheckedChange = { onToggleCheck() },
            colors = CheckboxDefaults.colors(
                checkedColor = AccentAmber,
                checkmarkColor = BgDark
            )
        )
        Column(modifier = Modifier.weight(1f).padding(horizontal = 4.dp)) {
            Text(
                text = track.title,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
                color = TextPrimary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
            Text(
                text = buildString {
                    append(formatMmSs(track.durationSec))
                    if (track.feel.isNotBlank()) append(" · ${track.feel}")
                    if (track.instruments.isNotBlank()) append(" · ${track.instruments}")
                    if (track.isCustom) append(" · Kendi Müziğin")
                },
                fontSize = 11.sp,
                color = TextSecondary,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
            if (track.reasonTr.isNotBlank()) {
                Text(
                    text = track.reasonTr,
                    fontSize = 11.sp,
                    color = AccentAmber,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.padding(top = 2.dp)
                )
            }
        }
        OutlinedButton(
            onClick = onTogglePlay,
            shape = RoundedCornerShape(8.dp),
            border = BorderStroke(1.dp, if (isPlaying) AccentAmber else BorderSubtle),
            colors = ButtonDefaults.outlinedButtonColors(
                containerColor = if (isPlaying) AccentAmber else BgDark,
                contentColor = if (isPlaying) BgDark else TextPrimary
            )
        ) {
            if (isPreparing) {
                CircularProgressIndicator(
                    modifier = Modifier.size(14.dp),
                    strokeWidth = 2.dp,
                    color = if (isPlaying) BgDark else AccentAmber
                )
            } else {
                Icon(
                    imageVector = if (isPlaying) Icons.Rounded.Stop else Icons.Rounded.PlayArrow,
                    contentDescription = if (isPlaying) "Durdur" else "Dinle",
                    modifier = Modifier.size(16.dp)
                )
                Spacer(Modifier.width(4.dp))
                Text(if (isPlaying) "Durdur" else "Dinle", fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

@Composable
private fun SectionCard(
    title: String,
    content: @Composable () -> Unit
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = SurfaceCard),
        border = BorderStroke(1.dp, BorderSubtle),
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            Text(
                text = title,
                fontSize = 14.sp,
                fontWeight = FontWeight.SemiBold,
                color = TextPrimary,
                modifier = Modifier.padding(bottom = 10.dp)
            )
            content()
        }
    }
}

@Composable
private fun CustomTrackRow(
    track: CustomTrackAssessment,
    onToggle: () -> Unit,
    onRemove: () -> Unit
) {
    val statusColor = when (track.status) {
        SuitabilityStatus.SUITABLE -> StatusGreen
        SuitabilityStatus.WARNING -> AccentAmber
        SuitabilityStatus.REJECTED -> StatusRed
    }
    val statusIcon = when (track.status) {
        SuitabilityStatus.SUITABLE -> Icons.Rounded.CheckCircle
        SuitabilityStatus.WARNING -> Icons.Rounded.WarningAmber
        SuitabilityStatus.REJECTED -> Icons.Rounded.ErrorOutline
    }
    val statusLabel = when (track.status) {
        SuitabilityStatus.SUITABLE -> "Uygun"
        SuitabilityStatus.WARNING -> "Kontrol Et"
        SuitabilityStatus.REJECTED -> "Uygun Değil"
    }

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(SurfaceMuted, RoundedCornerShape(10.dp))
            .padding(10.dp),
        verticalAlignment = Alignment.Top
    ) {
        Checkbox(
            checked = track.included,
            onCheckedChange = { onToggle() },
            colors = CheckboxDefaults.colors(
                checkedColor = AccentAmber,
                checkmarkColor = BgDark
            )
        )
        Column(modifier = Modifier.weight(1f).padding(start = 4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    imageVector = Icons.Rounded.AudioFile,
                    contentDescription = null,
                    tint = AccentAmber,
                    modifier = Modifier.size(16.dp)
                )
                Spacer(Modifier.width(6.dp))
                Text(
                    text = "${track.title} — ${track.artist}",
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = TextPrimary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
            Text(
                text = "${formatMmSs(track.durationSec.toInt())} · ${track.genre} · ${track.licenseText}",
                fontSize = 11.sp,
                color = TextSecondary,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(top = 2.dp)
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.padding(top = 4.dp)
            ) {
                Icon(
                    imageVector = statusIcon,
                    contentDescription = null,
                    tint = statusColor,
                    modifier = Modifier.size(14.dp)
                )
                Spacer(Modifier.width(4.dp))
                Text(
                    text = "$statusLabel: ${track.reasonTr}",
                    fontSize = 11.sp,
                    color = statusColor
                )
            }
        }
        IconButton(onClick = onRemove, modifier = Modifier.size(28.dp)) {
            Icon(
                imageVector = Icons.Rounded.Close,
                contentDescription = "Kaldır",
                tint = TextSecondary,
                modifier = Modifier.size(16.dp)
            )
        }
    }
}

@Composable
private fun CopyMetaCard(
    title: String,
    content: String,
    monospace: Boolean = false,
    onCopy: () -> Unit
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = SurfaceCard),
        border = BorderStroke(1.dp, BorderSubtle),
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = title,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = AccentAmber
                )
                OutlinedButton(
                    onClick = onCopy,
                    shape = RoundedCornerShape(8.dp),
                    border = BorderStroke(1.dp, BorderSubtle),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = TextPrimary)
                ) {
                    Icon(
                        imageVector = Icons.Rounded.ContentCopy,
                        contentDescription = null,
                        modifier = Modifier.size(14.dp)
                    )
                    Spacer(Modifier.width(6.dp))
                    Text("Kopyala", fontSize = 12.sp)
                }
            }
            Spacer(Modifier.height(8.dp))
            Text(
                text = content,
                fontSize = 12.sp,
                fontFamily = if (monospace) FontFamily.Monospace else FontFamily.Default,
                color = TextPrimary,
                lineHeight = 18.sp
            )
        }
    }
}

@Composable
private fun textFieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = AccentAmber,
    unfocusedBorderColor = BorderSubtle,
    focusedTextColor = TextPrimary,
    unfocusedTextColor = TextPrimary,
    focusedLabelColor = AccentAmber,
    unfocusedLabelColor = TextSecondary,
    cursorColor = AccentAmber
)

private fun formatMmSs(totalSec: Int): String {
    val safe = totalSec.coerceAtLeast(0)
    val m = safe / 60
    val s = safe % 60
    return String.format(Locale.US, "%d:%02d", m, s)
}

private fun copyToClipboard(context: Context, label: String, text: String) {
    val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
    cm.setPrimaryClip(ClipData.newPlainText(label, text))
    Toast.makeText(context, "$label kopyalandı", Toast.LENGTH_SHORT).show()
}
