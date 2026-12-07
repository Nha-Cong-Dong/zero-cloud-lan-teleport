package io.github.tungkernel.teleport.net

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import java.net.Socket

/** Gắn socket TCP ra đúng card mạng LAN (Wi-Fi/Ethernet) trước khi kết nối. */
fun interface SocketBinder {
    fun bind(socket: Socket)
}

/** Không ràng buộc giao diện mạng (dùng trong unit test JVM hoặc môi trường thuần loopback). */
object NoOpSocketBinder : SocketBinder {
    override fun bind(socket: Socket) {
        // Không can thiệp định tuyến loopback.
    }
}

/**
 * Ràng buộc socket vào `Network` có `TRANSPORT_WIFI` hoặc `TRANSPORT_ETHERNET` đang hoạt động.
 *
 * Ngăn Android tự đẩy lưu lượng LAN/hotspot không có Internet sang mạng di động (4G/5G).
 */
class AndroidWifiSocketBinder(
    context: Context,
) : SocketBinder {
    private val connectivity =
        context.applicationContext.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager

    override fun bind(socket: Socket) {
        val lanNetwork =
            connectivity.allNetworks.firstOrNull { network ->
                val caps = connectivity.getNetworkCapabilities(network)
                val hasWifi = caps?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
                val hasEth = caps?.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) == true
                hasWifi || hasEth
            }
        lanNetwork?.bindSocket(socket)
    }
}
