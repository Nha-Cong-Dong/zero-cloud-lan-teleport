// ZCL Teleport — Windows Share Target Host (C++/WinRT shim)
// Copyright (C) 2026 Nguyễn Hoàng Tùng. GPL-3.0-or-later.
//
// Nhận kích hoạt windows.shareTarget từ File Explorer / Photos / Edge, trích hoặc sao chép tạm
// danh sách StorageItems (hoặc lưu Text/WebLink thành tệp .txt tạm), gọi Teleport.exe --send-list
// và chỉ báo ShareOperation.ReportCompleted() sau khi dữ liệu đã được bàn giao an toàn.

#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <winrt/Windows.ApplicationModel.Activation.h>
#include <winrt/Windows.ApplicationModel.DataTransfer.ShareTarget.h>
#include <winrt/Windows.ApplicationModel.DataTransfer.h>
#include <winrt/Windows.ApplicationModel.h>
#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Storage.h>
#include <winrt/base.h>

#include <atomic>
#include <limits>
#include <string>
#include <vector>

namespace {

constexpr DWORD kMaxDynamicPathChars = 32768;
constexpr size_t kMaxCommandLineChars = 32767;
constexpr DWORD kHandoverWaitMs = 5000;
constexpr DWORD kHandoverPollMs = 50;

std::atomic<unsigned long> g_tempCounter{0};

std::wstring GetModuleDirectory() {
    std::wstring buf(MAX_PATH, L'\0');
    while (buf.size() <= kMaxDynamicPathChars) {
        DWORD len = GetModuleFileNameW(nullptr, buf.data(), static_cast<DWORD>(buf.size()));
        if (len == 0) {
            return L"";
        }
        if (len < buf.size()) {
            buf.resize(len);
            size_t pos = buf.find_last_of(L"\\/");
            return (pos == std::wstring::npos) ? L"" : buf.substr(0, pos);
        }
        if (buf.size() >= kMaxDynamicPathChars) {
            return L"";
        }
        buf.resize(buf.size() * 2);
    }
    return L"";
}

std::wstring GetTempDirectory() {
    DWORD needed = GetTempPathW(0, nullptr);
    if (needed == 0 || needed > kMaxDynamicPathChars) {
        return L"";
    }
    std::wstring dir(static_cast<size_t>(needed) + 1, L'\0');
    DWORD len = GetTempPathW(static_cast<DWORD>(dir.size()), dir.data());
    if (len == 0 || len >= dir.size()) {
        return L"";
    }
    dir.resize(len);
    if (!dir.empty() && dir.back() != L'\\' && dir.back() != L'/') {
        dir.push_back(L'\\');
    }
    return dir;
}

std::wstring QuoteArg(const std::wstring& arg) {
    std::wstring out = L"\"";
    size_t backslashes = 0;
    for (wchar_t ch : arg) {
        if (ch == L'\\') {
            ++backslashes;
        } else if (ch == L'"') {
            out.append(backslashes * 2 + 1, L'\\');
            out.push_back(L'"');
            backslashes = 0;
        } else {
            out.append(backslashes, L'\\');
            backslashes = 0;
            out.push_back(ch);
        }
    }
    out.append(backslashes * 2, L'\\');
    out.push_back(L'"');
    return out;
}

bool WriteAllBytes(HANDLE hFile, const std::string& content) {
    size_t offset = 0;
    while (offset < content.size()) {
        size_t remaining = content.size() - offset;
        DWORD chunk = (remaining > static_cast<size_t>(std::numeric_limits<DWORD>::max()))
                          ? std::numeric_limits<DWORD>::max()
                          : static_cast<DWORD>(remaining);
        DWORD written = 0;
        if (!WriteFile(hFile, content.data() + offset, chunk, &written, nullptr) || written == 0) {
            return false;
        }
        offset += static_cast<size_t>(written);
    }
    return true;
}

std::string ToUtf8(const std::wstring& ws) {
    if (ws.empty()) return {};
    if (ws.size() > static_cast<size_t>(std::numeric_limits<int>::max())) return {};
    int needed = WideCharToMultiByte(CP_UTF8, 0, ws.c_str(), static_cast<int>(ws.size()),
                                     nullptr, 0, nullptr, nullptr);
    if (needed <= 0) return {};
    std::string out(static_cast<size_t>(needed), '\0');
    int written = WideCharToMultiByte(CP_UTF8, 0, ws.c_str(), static_cast<int>(ws.size()),
                                      out.data(), needed, nullptr, nullptr);
    if (written != needed) return {};
    return out;
}

std::wstring CreateUniqueTempFileWithContent(const wchar_t* prefix,
                                             const wchar_t* ext,
                                             const std::string& content) {
    std::wstring tempDir = GetTempDirectory();
    if (tempDir.empty()) return L"";

    DWORD pid = GetCurrentProcessId();
    ULONGLONG tick = GetTickCount64();
    const wchar_t* safePrefix = (prefix && *prefix) ? prefix : L"zcl-";
    const wchar_t* safeExt = (ext && *ext) ? ext : L".txt";

    for (int attempt = 0; attempt < 128; ++attempt) {
        unsigned long seq = ++g_tempCounter;
        std::wstring candidate = tempDir + safePrefix + std::to_wstring(pid) + L"-" +
                                 std::to_wstring(tick) + L"-" + std::to_wstring(seq) + safeExt;
        HANDLE hFile = CreateFileW(candidate.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW,
                                   FILE_ATTRIBUTE_TEMPORARY, nullptr);
        if (hFile == INVALID_HANDLE_VALUE) {
            if (GetLastError() == ERROR_FILE_EXISTS) {
                continue;
            }
            return L"";
        }
        bool ok = WriteAllBytes(hFile, content);
        CloseHandle(hFile);
        if (!ok) {
            DeleteFileW(candidate.c_str());
            return L"";
        }
        return candidate;
    }
    return L"";
}

std::wstring CreateUniqueStageDirectory() {
    std::wstring tempDir = GetTempDirectory();
    if (tempDir.empty()) return L"";

    DWORD pid = GetCurrentProcessId();
    ULONGLONG tick = GetTickCount64();
    for (int attempt = 0; attempt < 128; ++attempt) {
        unsigned long seq = ++g_tempCounter;
        std::wstring candidate = tempDir + L"zcl-share-" + std::to_wstring(pid) + L"-" +
                                 std::to_wstring(tick) + L"-" + std::to_wstring(seq);
        if (CreateDirectoryW(candidate.c_str(), nullptr)) {
            return candidate;
        }
        if (GetLastError() != ERROR_ALREADY_EXISTS) {
            return L"";
        }
    }
    return L"";
}

bool IsDirectlyReadablePath(const std::wstring& path) {
    if (path.empty()) return false;
    DWORD attrs = GetFileAttributesW(path.c_str());
    if (attrs == INVALID_FILE_ATTRIBUTES) return false;
    if ((attrs & FILE_ATTRIBUTE_DIRECTORY) != 0) return true;
    HANDLE hFile = CreateFileW(path.c_str(), GENERIC_READ,
                               FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                               OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (hFile == INVALID_HANDLE_VALUE) return false;
    CloseHandle(hFile);
    return true;
}

struct TempCleanupGuard {
    std::vector<std::wstring> files;
    std::vector<std::wstring> dirs;
    bool committed = false;

    void Commit() { committed = true; }

    void CleanupNow() {
        for (const auto& f : files) {
            if (!f.empty()) {
                DeleteFileW(f.c_str());
            }
        }
        for (auto it = dirs.rbegin(); it != dirs.rend(); ++it) {
            if (!it->empty()) {
                RemoveDirectoryW(it->c_str());
            }
        }
        files.clear();
        dirs.clear();
    }

    ~TempCleanupGuard() {
        if (!committed) {
            CleanupNow();
        }
    }
};

bool WaitForManifestConsumed(const std::wstring& manifestPath, HANDLE hProcess) {
    ULONGLONG deadline = GetTickCount64() + kHandoverWaitMs;
    while (true) {
        if (GetFileAttributesW(manifestPath.c_str()) == INVALID_FILE_ATTRIBUTES) {
            return true;
        }
        DWORD waitRc = WaitForSingleObject(hProcess, kHandoverPollMs);
        if (waitRc == WAIT_OBJECT_0) {
            return GetFileAttributesW(manifestPath.c_str()) == INVALID_FILE_ATTRIBUTES;
        }
        if (GetTickCount64() >= deadline) {
            // Tiến trình Teleport.exe vẫn đang khởi động; để Teleport.exe đọc và tự xóa manifest.
            return true;
        }
    }
}

bool LaunchTeleportWithList(const std::vector<std::wstring>& paths) {
    if (paths.empty()) return false;
    std::wstring dir = GetModuleDirectory();
    if (dir.empty()) return false;

    std::string utf8;
    for (const auto& p : paths) {
        std::string encoded = ToUtf8(p);
        if (encoded.empty()) continue;
        utf8 += encoded;
        utf8.push_back('\n');
    }
    if (utf8.empty()) return false;

    std::wstring manifest = CreateUniqueTempFileWithContent(L"zcl-list-", L".txt", utf8);
    if (manifest.empty()) return false;

    std::wstring exe = dir + L"\\Teleport.exe";
    std::wstring cmd =
        QuoteArg(exe) + L" --send-list " + QuoteArg(manifest) + L" --delete-send-list";
    if (cmd.size() >= kMaxCommandLineChars) {
        DeleteFileW(manifest.c_str());
        return false;
    }

    STARTUPINFOW si{};
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi{};
    std::vector<wchar_t> cmdBuf(cmd.begin(), cmd.end());
    cmdBuf.push_back(L'\0');
    if (!CreateProcessW(exe.c_str(), cmdBuf.data(), nullptr, nullptr, FALSE,
                        DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP, nullptr, dir.c_str(), &si,
                        &pi)) {
        DeleteFileW(manifest.c_str());
        return false;
    }

    bool handedOver = WaitForManifestConsumed(manifest, pi.hProcess);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    if (!handedOver) {
        DeleteFileW(manifest.c_str());
        return false;
    }
    return true;
}

}  // namespace

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    // Dùng MTA vì host chạy nền không có vòng thông điệp UI STA; tránh deadlock/assert khi gọi .get().
    winrt::init_apartment(winrt::apartment_type::multi_threaded);
    winrt::Windows::ApplicationModel::DataTransfer::ShareTarget::ShareOperation op{nullptr};
    TempCleanupGuard tempGuard;
    try {
        auto activated = winrt::Windows::ApplicationModel::AppInstance::GetActivatedEventArgs();
        if (activated &&
            activated.Kind() ==
                winrt::Windows::ApplicationModel::Activation::ActivationKind::ShareTarget) {
            auto shareArgs = activated.as<
                winrt::Windows::ApplicationModel::Activation::ShareTargetActivatedEventArgs>();
            op = shareArgs.ShareOperation();
            op.ReportStarted();

            auto data = op.Data();
            std::vector<std::wstring> paths;

            if (data.Contains(
                    winrt::Windows::ApplicationModel::DataTransfer::StandardDataFormats::StorageItems())) {
                auto items = data.GetStorageItemsAsync().get();
                std::wstring stageDir;
                winrt::Windows::Storage::StorageFolder stageFolder{nullptr};
                for (auto const& item : items) {
                    std::wstring p = item.Path().c_str();
                    if (IsDirectlyReadablePath(p)) {
                        paths.push_back(p);
                        continue;
                    }
                    // StorageFile ảo hoặc chỉ có quyền tạm qua Share broker: sao chép ra thư mục tạm
                    // trước khi gọi ReportCompleted() để tránh mất quyền đọc sớm.
                    if (auto storageFile = item.try_as<winrt::Windows::Storage::IStorageFile>()) {
                        if (!stageFolder) {
                            stageDir = CreateUniqueStageDirectory();
                            if (!stageDir.empty()) {
                                tempGuard.dirs.push_back(stageDir);
                                stageFolder = winrt::Windows::Storage::StorageFolder::GetFolderFromPathAsync(
                                                  stageDir)
                                                  .get();
                            }
                        }
                        if (stageFolder) {
                            auto copied = storageFile
                                              .CopyAsync(
                                                  stageFolder, storageFile.Name(),
                                                  winrt::Windows::Storage::NameCollisionOption::
                                                      GenerateUniqueName)
                                              .get();
                            std::wstring copiedPath = copied.Path().c_str();
                            if (!copiedPath.empty()) {
                                tempGuard.files.push_back(copiedPath);
                                paths.push_back(copiedPath);
                            }
                        }
                    }
                }
            } else if (data.Contains(
                           winrt::Windows::ApplicationModel::DataTransfer::StandardDataFormats::WebLink())) {
                auto uri = data.GetWebLinkAsync().get();
                std::string encoded = ToUtf8(uri.AbsoluteUri().c_str());
                if (!encoded.empty()) {
                    std::wstring note = CreateUniqueTempFileWithContent(L"zcl-link-", L".txt", encoded);
                    if (!note.empty()) {
                        tempGuard.files.push_back(note);
                        paths.push_back(note);
                    }
                }
            } else if (data.Contains(
                           winrt::Windows::ApplicationModel::DataTransfer::StandardDataFormats::Text())) {
                auto text = data.GetTextAsync().get();
                std::string encoded = ToUtf8(text.c_str());
                if (!encoded.empty()) {
                    std::wstring note = CreateUniqueTempFileWithContent(L"zcl-text-", L".txt", encoded);
                    if (!note.empty()) {
                        tempGuard.files.push_back(note);
                        paths.push_back(note);
                    }
                }
            }

            if (!paths.empty() && LaunchTeleportWithList(paths)) {
                tempGuard.Commit();
                op.ReportDataRetrieved();
                op.ReportCompleted();
            } else {
                tempGuard.CleanupNow();
                op.ReportError(L"Không thể chuyển dữ liệu chia sẻ sang ZCL Teleport.");
            }
        }
    } catch (...) {
        tempGuard.CleanupNow();
        if (op) {
            try {
                op.ReportError(L"Đã xảy ra lỗi khi xử lý dữ liệu chia sẻ.");
            } catch (...) {
            }
        }
    }
    op = nullptr;
    winrt::uninit_apartment();
    return 0;
}
