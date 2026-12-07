package io.github.tungkernel.teleport.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.LifecycleOwner
import io.github.tungkernel.teleport.core.DiscoveredDevice
import io.github.tungkernel.teleport.ui.UiCopy
import io.github.tungkernel.teleport.ui.parseManualHostPort

/** Màn hình Radar mDNS (tự bật/tắt `MulticastLock` theo vòng đời) và nhập IP:cổng thủ công. */
@Composable
fun RadarScreen(
    discovered: List<DiscoveredDevice>,
    localEndpoints: List<String>,
    copy: UiCopy,
    onStartRadar: () -> Unit,
    onStopRadar: () -> Unit,
    onPairDiscovered: (DiscoveredDevice) -> Unit,
    onPairManual: (String, Int) -> Unit,
    onInvalidManualAddress: () -> Unit,
) {
    RadarLifecycleEffect(onStartRadar = onStartRadar, onStopRadar = onStopRadar)
    var manualInput by rememberSaveable { mutableStateOf("") }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            LocalEndpointsCard(localEndpoints = localEndpoints, copy = copy)
        }
        item {
            Text(
                text = copy.radarScanning,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.primary,
            )
        }
        if (discovered.isEmpty()) {
            item {
                Text(
                    text = copy.radarEmpty,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        } else {
            items(discovered, key = { it.deviceId }) { device ->
                DiscoveredDeviceCard(device = device, copy = copy, onPair = { onPairDiscovered(device) })
            }
        }
        item {
            HorizontalDivider(modifier = Modifier.padding(vertical = 8.dp))
            ManualPairSection(
                input = manualInput,
                copy = copy,
                onInputChange = { manualInput = it },
                onPairClick = {
                    val endpoint = parseManualHostPort(manualInput)
                    if (endpoint == null) {
                        onInvalidManualAddress()
                    } else {
                        onPairManual(endpoint.ip, endpoint.port)
                    }
                },
            )
        }
    }
}

@Composable
private fun RadarLifecycleEffect(
    onStartRadar: () -> Unit,
    onStopRadar: () -> Unit,
) {
    val lifecycleOwner = LocalContext.current as? LifecycleOwner
    DisposableEffect(lifecycleOwner) {
        val lifecycle = lifecycleOwner?.lifecycle
        if (lifecycle == null) {
            onStartRadar()
        }
        val observer =
            LifecycleEventObserver { _, event ->
                when (event) {
                    Lifecycle.Event.ON_START -> onStartRadar()
                    Lifecycle.Event.ON_STOP -> onStopRadar()
                    else -> Unit
                }
            }
        lifecycle?.addObserver(observer)
        onDispose {
            lifecycle?.removeObserver(observer)
            onStopRadar()
        }
    }
}

@Composable
private fun LocalEndpointsCard(
    localEndpoints: List<String>,
    copy: UiCopy,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(modifier = Modifier.fillMaxWidth().padding(14.dp)) {
            Text(text = copy.localEndpointLabel, style = MaterialTheme.typography.titleSmall)
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = localEndpoints.joinToString(", ").ifEmpty { copy.localEndpointEmpty },
                style = MaterialTheme.typography.bodyMedium,
                fontFamily = FontFamily.Monospace,
                color = MaterialTheme.colorScheme.primary,
            )
        }
    }
}

@Composable
private fun DiscoveredDeviceCard(
    device: DiscoveredDevice,
    copy: UiCopy,
    onPair: () -> Unit,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = device.name,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                val primaryAddr = device.addresses.firstOrNull().orEmpty()
                Text(
                    text = "${device.os} - $primaryAddr:${device.port}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Button(onClick = onPair) {
                Text(text = copy.pairButtonLabel)
            }
        }
    }
}

@Composable
private fun ManualPairSection(
    input: String,
    copy: UiCopy,
    onInputChange: (String) -> Unit,
    onPairClick: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxWidth()) {
        Text(
            text = copy.manualAddressLabel,
            style = MaterialTheme.typography.titleSmall,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(modifier = Modifier.height(8.dp))
        OutlinedTextField(
            value = input,
            onValueChange = onInputChange,
            placeholder = { Text(text = copy.manualAddressHint) },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
        )
        Spacer(modifier = Modifier.height(8.dp))
        Button(onClick = onPairClick, modifier = Modifier.align(Alignment.End)) {
            Text(text = copy.pairButtonLabel)
        }
    }
}
