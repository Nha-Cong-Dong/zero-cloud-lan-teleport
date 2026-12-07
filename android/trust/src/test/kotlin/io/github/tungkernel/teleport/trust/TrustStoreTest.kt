package io.github.tungkernel.teleport.trust

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.Instant
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

class TrustStoreTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    @Test
    fun addRenameSetAddressReloadAndRemove() {
        val peerDir = tempFolder.newFolder("peer")
        val peerId = DeviceIdentity.loadOrCreateIdentity(peerDir, PassthroughKeyWrapper())
        val peerCert = DeviceIdentity.peerCertFromPem(peerId.certPem)

        val storeDir = tempFolder.newFolder("store")
        val store = TrustStore.load(storeDir)
        assertTrue(store.devices().isEmpty())

        val added = store.add(peerCert, "Laptop", Instant.parse("2026-12-01T10:30:00Z"))
        assertEquals("Laptop", added.name)
        assertTrue(store.isTrusted(peerCert.fingerprint))

        store.setLastAddress(peerCert.deviceId, "192.168.1.42", 47474)
        store.rename(peerCert.deviceId, "Laptop Mới")

        val reloaded = TrustStore.load(storeDir)
        val item = reloaded.get(peerCert.deviceId)!!
        assertEquals("Laptop Mới", item.name)
        assertEquals("192.168.1.42" to 47474, item.lastAddress)

        // Ghép đôi lại cùng fingerprint giữ nguyên last_address
        val reAdded = reloaded.add(peerCert, "Laptop 2", Instant.parse("2026-12-02T10:30:00Z"))
        assertEquals("192.168.1.42" to 47474, reAdded.lastAddress)

        reloaded.remove(peerCert.deviceId)
        assertFalse(reloaded.isTrusted(peerCert.fingerprint))
        assertNull(TrustStore.load(storeDir).get(peerCert.deviceId))
    }

    @Test
    fun invalidLastAddressIsIgnoredWhileInvalidStoreThrows() {
        val peerDir = tempFolder.newFolder("peer2")
        val peerId = DeviceIdentity.loadOrCreateIdentity(peerDir, PassthroughKeyWrapper())
        val peerCert = DeviceIdentity.peerCertFromPem(peerId.certPem)

        val storeDir = tempFolder.newFolder("store2")
        val store = TrustStore.load(storeDir)
        store.add(peerCert, "Peer")
        val file = File(storeDir, TrustStore.TRUSTED_FILE)
        val mutated =
            file.readText(Charsets.UTF_8).replace(
                "\"paired_at\"",
                "\"last_address\": {\"ip\": \"999.999.1.1\", \"port\": 99999},\n      \"paired_at\"",
            )
        file.writeText(mutated, Charsets.UTF_8)

        val reloaded = TrustStore.load(storeDir)
        assertNull(reloaded.get(peerCert.deviceId)!!.lastAddress)
    }

    @Test(expected = TrustStoreError::class)
    fun corruptedStoreJsonThrowsTrustStoreError() {
        val dir = tempFolder.newFolder("badstore")
        File(dir, TrustStore.TRUSTED_FILE).writeText("{not json", Charsets.UTF_8)
        TrustStore.load(dir)
    }

    @Test
    fun concurrentReadsAndWritesRemainConsistent() {
        val peerDir = tempFolder.newFolder("peer_conc")
        val peerId = DeviceIdentity.loadOrCreateIdentity(peerDir, PassthroughKeyWrapper())
        val peerCert = DeviceIdentity.peerCertFromPem(peerId.certPem)
        val storeDir = tempFolder.newFolder("store_conc")
        val store = TrustStore.load(storeDir)
        store.add(peerCert, "Peer")

        val pool = Executors.newFixedThreadPool(4)
        val start = CountDownLatch(1)
        val done = CountDownLatch(4)
        val failure = AtomicReference<Throwable?>(null)

        repeat(2) { worker ->
            pool.execute {
                try {
                    start.await()
                    for (i in 1..25) {
                        store.setLastAddress(peerCert.deviceId, "192.168.1.${10 + worker}", 47474 + i)
                        store.rename(peerCert.deviceId, "Peer-$worker-$i")
                    }
                } catch (t: Throwable) {
                    failure.compareAndSet(null, t)
                } finally {
                    done.countDown()
                }
            }
        }
        repeat(2) {
            pool.execute {
                try {
                    start.await()
                    repeat(50) {
                        assertTrue(store.isTrusted(peerCert.fingerprint))
                        assertEquals(1, store.devices().size)
                    }
                } catch (t: Throwable) {
                    failure.compareAndSet(null, t)
                } finally {
                    done.countDown()
                }
            }
        }
        start.countDown()
        assertTrue(done.await(15, TimeUnit.SECONDS))
        pool.shutdownNow()
        assertNull(failure.get())
        assertEquals(1, TrustStore.load(storeDir).devices().size)
    }
}
