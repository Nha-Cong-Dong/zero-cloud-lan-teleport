package io.github.tungkernel.teleport.app

import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Bộ thực thi đĩa đơn luồng tuần tự (tương đương `DiskExecutor` trên bản Desktop).
 *
 * Mọi thao tác đọc/ghi `.part`, `.state` và xuất tệp đích của phiên truyền đều chạy qua đây
 * để tránh xung đột đóng/xóa handle khi hủy hoặc nối lại.
 */
class DiskExecutor {
    @OptIn(ExperimentalCoroutinesApi::class)
    private val singleThreadDispatcher: CoroutineDispatcher = Dispatchers.IO.limitedParallelism(1)
    private val enqueueScope = CoroutineScope(singleThreadDispatcher + SupervisorJob())

    /** Chạy tuần tự một tác vụ I/O đĩa trên luồng đơn và trả kết quả về coroutine gọi. */
    suspend fun <T> submit(block: () -> T): T = withContext(singleThreadDispatcher) { block() }

    /** Đẩy tác vụ dọn dẹp vào cuối hàng đợi đĩa đơn luồng mà không chặn coroutine gọi. */
    fun enqueue(block: () -> Unit) {
        enqueueScope.launch {
            runCatching(block)
        }
    }

    /** Chờ mọi tác vụ I/O đã xếp hàng trước thời điểm này chạy xong hoàn toàn. */
    suspend fun settle() {
        withContext(singleThreadDispatcher) {
            // Khối rỗng đẩy cuối hàng đợi đơn luồng để bảo đảm các lệnh trước đã hoàn tất.
        }
    }
}
