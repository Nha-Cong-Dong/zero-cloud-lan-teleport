package io.github.tungkernel.teleport.ui

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import io.github.tungkernel.teleport.app.AppModuleMarker

private val ScreenPadding = 24.dp
private val SubtitleTopPadding = 8.dp
private val VersionTopPadding = 12.dp

/** Màn hình khởi đầu tối giản của giai đoạn G0. */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                Surface(modifier = Modifier.fillMaxSize()) {
                    ScaffoldPlaceholder(protocolVersion = AppModuleMarker.PROTOCOL_VERSION)
                }
            }
        }
    }
}

@Composable
private fun ScaffoldPlaceholder(protocolVersion: Int) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(ScreenPadding),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Text(
            text = stringResource(id = R.string.app_name),
            style = MaterialTheme.typography.headlineSmall,
        )
        Text(
            text = stringResource(id = R.string.scaffold_subtitle),
            style = MaterialTheme.typography.bodyMedium,
            modifier = Modifier.padding(top = SubtitleTopPadding),
        )
        Text(
            text = "protocol=$protocolVersion",
            style = MaterialTheme.typography.labelMedium,
            modifier = Modifier.padding(top = VersionTopPadding),
        )
    }
}
