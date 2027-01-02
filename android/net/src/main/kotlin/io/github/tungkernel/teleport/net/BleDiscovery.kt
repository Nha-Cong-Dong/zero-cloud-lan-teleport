package io.github.tungkernel.teleport.net

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothManager
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.ParcelUuid
import io.github.tungkernel.teleport.core.BleBeacon
import io.github.tungkernel.teleport.core.BleProtocol
import java.util.UUID

data class BleSeenPeer(
    val address: String,
    val rssi: Int,
    val beacon: BleBeacon,
)

/**
 * Quản lý quét (Central) và quảng bá beacon 14 byte (Peripheral) qua BLE trên Android.
 *
 * Luôn kiểm tra quyền opt-in (`BLUETOOTH_SCAN` / `BLUETOOTH_ADVERTISE` trên Android 12+,
 * `ACCESS_FINE_LOCATION` cho quét BLE trên Android < 12) trước khi chạm vào API hệ thống
 * để đảm bảo không crash khi người dùng chưa cấp quyền.
 */
class BleDiscoveryManager(context: Context) {
    private val appContext = context.applicationContext
    private val serviceUuid = ParcelUuid(UUID.fromString(BleProtocol.SERVICE_UUID))

    @Volatile
    private var scanCallback: ScanCallback? = null

    @Volatile
    private var advertiseCallback: AdvertiseCallback? = null

    private fun bluetoothAdapter(): BluetoothAdapter? {
        val manager = appContext.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager
        return manager?.adapter
    }

    fun hasScanPermission(): Boolean =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            appContext.checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN) ==
                PackageManager.PERMISSION_GRANTED
        } else {
            appContext.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) ==
                PackageManager.PERMISSION_GRANTED
        }

    fun hasAdvertisePermission(): Boolean =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            appContext.checkSelfPermission(Manifest.permission.BLUETOOTH_ADVERTISE) ==
                PackageManager.PERMISSION_GRANTED
        } else {
            true
        }

    fun isBluetoothEnabled(): Boolean = bluetoothAdapter()?.isEnabled == true

    @SuppressLint("MissingPermission")
    fun startScanning(onBeacon: (BleSeenPeer) -> Unit): Boolean {
        if (!hasScanPermission() || !isBluetoothEnabled()) return false
        val scanner = bluetoothAdapter()?.bluetoothLeScanner ?: return false
        stopScanning()
        val filter = ScanFilter.Builder().setServiceUuid(serviceUuid).build()
        val settings =
            ScanSettings.Builder()
                .setScanMode(ScanSettings.SCAN_MODE_LOW_POWER)
                .build()
        val cb =
            object : ScanCallback() {
                override fun onScanResult(
                    callbackType: Int,
                    result: ScanResult,
                ) {
                    val data = result.scanRecord?.getServiceData(serviceUuid) ?: return
                    val beacon = runCatching { BleProtocol.decodeBeacon(data) }.getOrNull() ?: return
                    val address = result.device?.address?.takeIf { it.isNotBlank() } ?: return
                    onBeacon(BleSeenPeer(address = address, rssi = result.rssi, beacon = beacon))
                }
            }
        return runCatching {
            scanner.startScan(listOf(filter), settings, cb)
            scanCallback = cb
            true
        }.getOrDefault(false)
    }

    @SuppressLint("MissingPermission")
    fun stopScanning() {
        val cb = scanCallback ?: return
        scanCallback = null
        if (!hasScanPermission()) return
        runCatching { bluetoothAdapter()?.bluetoothLeScanner?.stopScan(cb) }
    }

    @SuppressLint("MissingPermission")
    fun startAdvertising(beaconBytes: ByteArray): Boolean {
        if (!hasAdvertisePermission() || !isBluetoothEnabled()) return false
        val advertiser = bluetoothAdapter()?.bluetoothLeAdvertiser ?: return false
        stopAdvertising()
        val settings =
            AdvertiseSettings.Builder()
                .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_POWER)
                .setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_MEDIUM)
                .setConnectable(true)
                .build()
        val data =
            AdvertiseData.Builder()
                .setIncludeDeviceName(false)
                .addServiceUuid(serviceUuid)
                .addServiceData(serviceUuid, beaconBytes)
                .build()
        val cb =
            object : AdvertiseCallback() {
                override fun onStartFailure(errorCode: Int) {
                    advertiseCallback = null
                }
            }
        return runCatching {
            advertiser.startAdvertising(settings, data, cb)
            advertiseCallback = cb
            true
        }.getOrDefault(false)
    }

    @SuppressLint("MissingPermission")
    fun stopAdvertising() {
        val cb = advertiseCallback ?: return
        advertiseCallback = null
        if (!hasAdvertisePermission()) return
        runCatching { bluetoothAdapter()?.bluetoothLeAdvertiser?.stopAdvertising(cb) }
    }
}
