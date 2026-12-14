package io.github.tungkernel.teleport.ui

import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService

/** Ô cài đặt nhanh trên thanh trạng thái Android để bật/tắt dịch vụ lắng nghe nền tức thì. */
class TeleportQuickTileService : TileService() {
    override fun onStartListening() {
        super.onStartListening()
        syncTileVisual()
    }

    override fun onClick() {
        super.onClick()
        val host = TeleportAppHost.getInstance(applicationContext)
        host.updateSettings { cur -> cur.copy(backgroundListen = !cur.backgroundListen) }
        syncTileVisual()
    }

    private fun syncTileVisual() {
        val tile = qsTile ?: return
        val settings = TeleportAppHost.getInstance(applicationContext).settings.value
        val copy = copyForLanguage(settings.language)
        val active = settings.backgroundListen
        tile.label = copy.appTitle
        tile.state = if (active) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            tile.subtitle = if (active) copy.statusReadyLabel else copy.switchOff
        }
        tile.updateTile()
    }
}
