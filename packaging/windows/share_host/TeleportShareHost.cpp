// ZCL Teleport — Windows Share Target Host (C++/WinRT shim)
// Copyright (C) 2026 Nguyễn Hoàng Tùng. GPL-3.0-or-later.
//
// Nhận kích hoạt windows.shareTarget từ File Explorer / Photos / Edge, trích danh sách
// StorageItems (hoặc lưu Text/WebLink thành tệp .txt tạm), gọi Teleport.exe --send-list
// rồi báo ShareOperation.ReportCompleted().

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

#include <string>
#include <vector>

namespace {

std::wstring GetModuleDirectory() {
    wchar_t buf[MAX_PATH * 4]{};
    DWORD len = GetModuleFileNameW(nullptr, buf, static_cast<DWORD>(std::size(buf)));
    if (len == 0 || len >= std::size(buf)) return L"";
    std::wstring path(buf, len);
    size_t pos = path.find_last_of(L"\\/");
    return (pos == std::wstring::npos) ? L"" : path.substr(0, pos);
}

bool WriteUtf8File(const std::wstring& path, const std::string& content) {
    HANDLE hFile = CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS,
                               FILE_ATTRIBUTE_TEMPORARY, nullptr);
    if (hFile == INVALID_HANDLE_VALUE) return false;
    DWORD written = 0;
    BOOL ok = WriteFile(hFile, content.data(), static_cast<DWORD>(content.size()), &written, nullptr);
    CloseHandle(hFile);
    return ok && written == content.size();
}

std::string ToUtf8(const std::wstring& ws) {
    if (ws.empty()) return {};
    int needed = WideCharToMultiByte(CP_UTF8, 0, ws.c_str(), static_cast<int>(ws.size()),
                                     nullptr, 0, nullptr, nullptr);
    if (needed <= 0) return {};
    std::string out(static_cast<size_t>(needed), '\0');
    WideCharToMultiByte(CP_UTF8, 0, ws.c_str(), static_cast<int>(ws.size()),
                        out.data(), needed, nullptr, nullptr);
    return out;
}

std::wstring CreateTempFilePath(const wchar_t* prefix, const wchar_t* ext) {
    wchar_t tempDir[MAX_PATH]{};
    if (GetTempPathW(MAX_PATH, tempDir) == 0) return L"";
    wchar_t tempFile[MAX_PATH]{};
    if (GetTempFileNameW(tempDir, prefix, 0, tempFile) == 0) return L"";
    if (!ext || !*ext) return tempFile;
    std::wstring renamed = std::wstring(tempFile) + ext;
    MoveFileExW(tempFile, renamed.c_str(), MOVEFILE_REPLACE_EXISTING);
    return renamed;
}

void LaunchTeleportWithList(const std::vector<std::wstring>& paths) {
    if (paths.empty()) return;
    std::wstring dir = GetModuleDirectory();
    if (dir.empty()) return;
    std::wstring manifest = CreateTempFilePath(L"zcl", L".txt");
    if (manifest.empty()) return;

    std::string utf8;
    for (const auto& p : paths) {
        utf8 += ToUtf8(p);
        utf8.push_back('\n');
    }
    if (!WriteUtf8File(manifest, utf8)) {
        DeleteFileW(manifest.c_str());
        return;
    }

    std::wstring exe = dir + L"\\Teleport.exe";
    std::wstring cmd =
        L"\"" + exe + L"\" --send-list \"" + manifest + L"\" --delete-send-list";
    STARTUPINFOW si{};
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi{};
    std::vector<wchar_t> cmdBuf(cmd.begin(), cmd.end());
    cmdBuf.push_back(L'\0');
    if (CreateProcessW(exe.c_str(), cmdBuf.data(), nullptr, nullptr, FALSE,
                       DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP, nullptr, dir.c_str(), &si, &pi)) {
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    }
}

}  // namespace

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) {
    winrt::init_apartment(winrt::apartment_type::single_threaded);
    try {
        auto activated = winrt::Windows::ApplicationModel::AppInstance::GetActivatedEventArgs();
        if (activated &&
            activated.Kind() ==
                winrt::Windows::ApplicationModel::Activation::ActivationKind::ShareTarget) {
            auto shareArgs = activated.as<
                winrt::Windows::ApplicationModel::Activation::ShareTargetActivatedEventArgs>();
            auto op = shareArgs.ShareOperation();
            auto data = op.Data();
            std::vector<std::wstring> paths;

            if (data.Contains(
                    winrt::Windows::ApplicationModel::DataTransfer::StandardDataFormats::StorageItems())) {
                auto items = data.GetStorageItemsAsync().get();
                for (auto const& item : items) {
                    std::wstring p = item.Path().c_str();
                    if (!p.empty()) paths.push_back(p);
                }
            } else if (data.Contains(
                           winrt::Windows::ApplicationModel::DataTransfer::StandardDataFormats::WebLink())) {
                auto uri = data.GetWebLinkAsync().get();
                std::wstring note = CreateTempFilePath(L"zcl-link-", L".txt");
                if (!note.empty() && WriteUtf8File(note, ToUtf8(uri.AbsoluteUri().c_str()))) {
                    paths.push_back(note);
                }
            } else if (data.Contains(
                           winrt::Windows::ApplicationModel::DataTransfer::StandardDataFormats::Text())) {
                auto text = data.GetTextAsync().get();
                std::wstring note = CreateTempFilePath(L"zcl-text-", L".txt");
                if (!note.empty() && WriteUtf8File(note, ToUtf8(text.c_str()))) {
                    paths.push_back(note);
                }
            }

            if (!paths.empty()) {
                LaunchTeleportWithList(paths);
            }
            op.ReportCompleted();
        }
    } catch (...) {
    }
    return 0;
}
