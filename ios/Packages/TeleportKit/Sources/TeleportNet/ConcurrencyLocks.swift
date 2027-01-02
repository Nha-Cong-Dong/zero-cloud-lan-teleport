import Foundation

/// Hộp đồng bộ luồng tổng quát tuân thủ Swift 5.10 `StrictConcurrency`.
internal final class LockedBox<Value>: @unchecked Sendable {
    private let lock = NSLock()
    private var storage: Value

    init(_ initial: Value) {
        self.storage = initial
    }

    func get() -> Value {
        lock.lock()
        defer { lock.unlock() }
        return storage
    }

    func set(_ newValue: Value) {
        lock.lock()
        storage = newValue
        lock.unlock()
    }

    func withLock<T>(_ body: (inout Value) -> T) -> T {
        lock.lock()
        defer { lock.unlock() }
        return body(&storage)
    }
}

/// Bảo đảm `CheckedContinuation<Value, Never>` chỉ được `resume` tối đa một lần, an toàn đa luồng.
internal final class OnceContinuation<Value>: @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<Value, Never>?

    init(_ continuation: CheckedContinuation<Value, Never>) {
        self.continuation = continuation
    }

    @discardableResult
    func resume(returning value: Value) -> Bool {
        lock.lock()
        guard let cont = continuation else {
            lock.unlock()
            return false
        }
        continuation = nil
        lock.unlock()
        cont.resume(returning: value)
        return true
    }
}

/// Bảo đảm `CheckedContinuation<Value, Error>` chỉ được `resume` tối đa một lần, an toàn đa luồng.
internal final class OnceThrowingContinuation<Value>: @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<Value, Error>?

    init(_ continuation: CheckedContinuation<Value, Error>) {
        self.continuation = continuation
    }

    @discardableResult
    func resume(returning value: Value) -> Bool {
        lock.lock()
        guard let cont = continuation else {
            lock.unlock()
            return false
        }
        continuation = nil
        lock.unlock()
        cont.resume(returning: value)
        return true
    }

    @discardableResult
    func resume(throwing error: Error) -> Bool {
        lock.lock()
        guard let cont = continuation else {
            lock.unlock()
            return false
        }
        continuation = nil
        lock.unlock()
        cont.resume(throwing: error)
        return true
    }
}

/// Điều phối continuation có hỗ trợ `withTaskCancellationHandler` và hẹn giờ `DispatchWorkItem`,
/// đảm bảo không bao giờ treo hoặc `resume` quá một lần dưới Swift 5.10 `StrictConcurrency`.
internal final class CancellableContinuationBox<Value>: @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<Value, Error>?
    private var timer: DispatchWorkItem?
    private var completed: Bool = false
    private var cancelled: Bool = false

    init() {}

    /// Cài đặt continuation; trả về `false` nếu đã bị hủy trước đó (và đã tự resume bằng `CancellationError`).
    func install(_ cont: CheckedContinuation<Value, Error>) -> Bool {
        lock.lock()
        if cancelled || completed {
            completed = true
            lock.unlock()
            cont.resume(throwing: CancellationError())
            return false
        }
        continuation = cont
        lock.unlock()
        return true
    }

    func setTimer(_ work: DispatchWorkItem) {
        lock.lock()
        if completed || cancelled {
            lock.unlock()
            work.cancel()
            return
        }
        timer = work
        lock.unlock()
    }

    func cancelTimer() {
        lock.lock()
        let work = timer
        timer = nil
        lock.unlock()
        work?.cancel()
    }

    @discardableResult
    func resume(returning value: Value) -> Bool {
        lock.lock()
        guard !completed, let cont = continuation else {
            lock.unlock()
            return false
        }
        completed = true
        continuation = nil
        let work = timer
        timer = nil
        lock.unlock()
        work?.cancel()
        cont.resume(returning: value)
        return true
    }

    @discardableResult
    func resume(throwing error: Error) -> Bool {
        lock.lock()
        guard !completed, let cont = continuation else {
            lock.unlock()
            return false
        }
        completed = true
        continuation = nil
        let work = timer
        timer = nil
        lock.unlock()
        work?.cancel()
        cont.resume(throwing: error)
        return true
    }

    /// Đánh dấu hủy: nếu chưa hoàn tất thì resume ngay với `error` và trả `true` để caller hủy `NWConnection`.
    @discardableResult
    func cancelAndResume(throwing error: Error) -> Bool {
        lock.lock()
        if completed {
            lock.unlock()
            return false
        }
        cancelled = true
        let cont = continuation
        let work = timer
        if cont != nil {
            completed = true
            continuation = nil
        }
        timer = nil
        lock.unlock()
        work?.cancel()
        cont?.resume(throwing: error)
        return true
    }
}
