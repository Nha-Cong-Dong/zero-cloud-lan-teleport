package io.github.tungkernel.teleport.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat

/** Activity chính của ZCL Teleport; tiếp nhận Share Sheet và hiển thị giao diện Compose. */
class MainActivity : ComponentActivity() {
    private lateinit var host: TeleportAppHost

    private val notificationPermissionLauncher =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { _ -> }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        host = TeleportAppHost.getInstance(applicationContext)
        if (savedInstanceState == null) {
            host.onIncomingShare(intent)
        }
        requestNotificationPermissionIfNeeded()
        setContent {
            TeleportAppRoot(host = host)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        host.onIncomingShare(intent)
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            return
        }
        val perm = Manifest.permission.POST_NOTIFICATIONS
        if (ContextCompat.checkSelfPermission(this, perm) != PackageManager.PERMISSION_GRANTED) {
            notificationPermissionLauncher.launch(perm)
        }
    }
}
