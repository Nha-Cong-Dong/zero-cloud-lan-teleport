// ZCL Teleport — Windows 11 File Explorer Context Menu (IExplorerCommand COM DLL)
// Copyright (C) 2026 Nguyễn Hoàng Tùng. GPL-3.0-or-later.
//
// CLSID cố định: {7E4A6D21-9C3B-4F82-B105-6F8E2A1D4C90}
// Không phụ thuộc runtime ngoài (biên dịch với /MT). Gọi Teleport.exe --send hoặc
// Teleport.exe --send-list <temp> --delete-send-list khi người dùng chọn nhiều tệp.

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shobjidl_core.h>
#include <shlwapi.h>

#include <atomic>
#include <new>
#include <string>
#include <vector>

#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "shlwapi.lib")

namespace {

// {7E4A6D21-9C3B-4F82-B105-6F8E2A1D4C90}
static const CLSID CLSID_TeleportSendCommand = {
    0x7e4a6d21, 0x9c3b, 0x4f82, {0xb1, 0x05, 0x6f, 0x8e, 0x2a, 0x1d, 0x4c, 0x90}};

std::atomic<long> g_dllRefCount{0};
HMODULE g_module = nullptr;

std::wstring GetModuleDirectory() {
    wchar_t buf[MAX_PATH * 4]{};
    DWORD len = GetModuleFileNameW(g_module, buf, static_cast<DWORD>(std::size(buf)));
    if (len == 0 || len >= std::size(buf)) {
        return L"";
    }
    std::wstring path(buf, len);
    size_t pos = path.find_last_of(L"\\/");
    return (pos == std::wstring::npos) ? L"" : path.substr(0, pos);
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

bool WriteUtf8Manifest(const std::vector<std::wstring>& paths, std::wstring& outPath) {
    wchar_t tempDir[MAX_PATH]{};
    if (GetTempPathW(MAX_PATH, tempDir) == 0) {
        return false;
    }
    wchar_t tempFile[MAX_PATH]{};
    if (GetTempFileNameW(tempDir, L"zcl", 0, tempFile) == 0) {
        return false;
    }
    HANDLE hFile = CreateFileW(
        tempFile, GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY, nullptr);
    if (hFile == INVALID_HANDLE_VALUE) {
        DeleteFileW(tempFile);
        return false;
    }
    std::string utf8;
    for (const auto& p : paths) {
        int needed = WideCharToMultiByte(CP_UTF8, 0, p.c_str(), static_cast<int>(p.size()),
                                         nullptr, 0, nullptr, nullptr);
        if (needed <= 0) continue;
        size_t offset = utf8.size();
        utf8.resize(offset + static_cast<size_t>(needed));
        WideCharToMultiByte(CP_UTF8, 0, p.c_str(), static_cast<int>(p.size()),
                            utf8.data() + offset, needed, nullptr, nullptr);
        utf8.push_back('\n');
    }
    DWORD written = 0;
    BOOL ok = WriteFile(hFile, utf8.data(), static_cast<DWORD>(utf8.size()), &written, nullptr);
    CloseHandle(hFile);
    if (!ok || written != utf8.size()) {
        DeleteFileW(tempFile);
        return false;
    }
    outPath = tempFile;
    return true;
}

void LaunchTeleportWithPaths(const std::vector<std::wstring>& paths) {
    if (paths.empty()) return;
    std::wstring dir = GetModuleDirectory();
    if (dir.empty()) return;
    std::wstring exe = dir + L"\\Teleport.exe";

    std::wstring cmd = QuoteArg(exe) + L" --send";
    for (const auto& p : paths) {
        cmd += L" ";
        cmd += QuoteArg(p);
    }

    // Nếu vượt ngưỡng an toàn dòng lệnh Windows (~28 KiB), dùng --send-list + tự xóa tệp tạm.
    constexpr size_t kMaxInlineCmd = 28000;
    if (cmd.size() > kMaxInlineCmd) {
        std::wstring manifest;
        if (!WriteUtf8Manifest(paths, manifest)) {
            return;
        }
        cmd = QuoteArg(exe) + L" --send-list " + QuoteArg(manifest) + L" --delete-send-list";
    }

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

class TeleportExplorerCommand final : public IExplorerCommand {
   public:
    TeleportExplorerCommand() { ++g_dllRefCount; }
    ~TeleportExplorerCommand() { --g_dllRefCount; }

    // IUnknown
    IFACEMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == IID_IExplorerCommand) {
            *ppv = static_cast<IExplorerCommand*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }

    IFACEMETHODIMP_(ULONG) AddRef() override { return static_cast<ULONG>(++refCount_); }

    IFACEMETHODIMP_(ULONG) Release() override {
        long c = --refCount_;
        if (c == 0) delete this;
        return static_cast<ULONG>(c);
    }

    // IExplorerCommand
    IFACEMETHODIMP GetTitle(IShellItemArray* /*psiItemArray*/, LPWSTR* ppszName) override {
        if (!ppszName) return E_POINTER;
        LANGID lang = GetUserDefaultUILanguage();
        const wchar_t* title =
            (PRIMARYLANGID(lang) == LANG_VIETNAMESE) ? L"G\u1eedi b\u1eb1ng ZCL Teleport"
                                                     : L"Send with ZCL Teleport";
        return SHStrDupW(title, ppszName);
    }

    IFACEMETHODIMP GetIcon(IShellItemArray* /*psiItemArray*/, LPWSTR* ppszIcon) override {
        if (!ppszIcon) return E_POINTER;
        std::wstring icon = GetModuleDirectory() + L"\\Teleport.exe,0";
        return SHStrDupW(icon.c_str(), ppszIcon);
    }

    IFACEMETHODIMP GetToolTip(IShellItemArray* /*psiItemArray*/, LPWSTR* ppszInfotip) override {
        if (!ppszInfotip) return E_POINTER;
        *ppszInfotip = nullptr;
        return E_NOTIMPL;
    }

    IFACEMETHODIMP GetCanonicalName(GUID* pguidCommandName) override {
        if (!pguidCommandName) return E_POINTER;
        *pguidCommandName = CLSID_TeleportSendCommand;
        return S_OK;
    }

    IFACEMETHODIMP GetState(IShellItemArray* psiItemArray, BOOL /*fOkToBeSlow*/,
                            EXPCMDSTATE* pCmdState) override {
        if (!pCmdState) return E_POINTER;
        DWORD count = 0;
        if (!psiItemArray || FAILED(psiItemArray->GetCount(&count)) || count == 0) {
            *pCmdState = ECS_HIDDEN;
            return S_OK;
        }
        *pCmdState = ECS_ENABLED;
        return S_OK;
    }

    IFACEMETHODIMP Invoke(IShellItemArray* psiItemArray, IBindCtx* /*pbc*/) override {
        if (!psiItemArray) return S_OK;
        DWORD count = 0;
        if (FAILED(psiItemArray->GetCount(&count)) || count == 0) return S_OK;
        std::vector<std::wstring> paths;
        paths.reserve(count);
        for (DWORD i = 0; i < count; ++i) {
            IShellItem* item = nullptr;
            if (SUCCEEDED(psiItemArray->GetItemAt(i, &item)) && item) {
                PWSTR fsPath = nullptr;
                if (SUCCEEDED(item->GetDisplayName(SIGDN_FILESYSPATH, &fsPath)) && fsPath) {
                    paths.emplace_back(fsPath);
                    CoTaskMemFree(fsPath);
                }
                item->Release();
            }
        }
        LaunchTeleportWithPaths(paths);
        return S_OK;
    }

    IFACEMETHODIMP GetFlags(EXPCMDFLAGS* pFlags) override {
        if (!pFlags) return E_POINTER;
        *pFlags = ECF_DEFAULT;
        return S_OK;
    }

    IFACEMETHODIMP EnumSubCommands(IEnumExplorerCommand** ppEnum) override {
        if (!ppEnum) return E_POINTER;
        *ppEnum = nullptr;
        return E_NOTIMPL;
    }

   private:
    std::atomic<long> refCount_{1};
};

class TeleportClassFactory final : public IClassFactory {
   public:
    TeleportClassFactory() { ++g_dllRefCount; }
    ~TeleportClassFactory() { --g_dllRefCount; }

    IFACEMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == IID_IClassFactory) {
            *ppv = static_cast<IClassFactory*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }

    IFACEMETHODIMP_(ULONG) AddRef() override { return static_cast<ULONG>(++refCount_); }

    IFACEMETHODIMP_(ULONG) Release() override {
        long c = --refCount_;
        if (c == 0) delete this;
        return static_cast<ULONG>(c);
    }

    IFACEMETHODIMP CreateInstance(IUnknown* pUnkOuter, REFIID riid, void** ppv) override {
        if (pUnkOuter) return CLASS_E_NOAGGREGATION;
        auto* cmd = new (std::nothrow) TeleportExplorerCommand();
        if (!cmd) return E_OUTOFMEMORY;
        HRESULT hr = cmd->QueryInterface(riid, ppv);
        cmd->Release();
        return hr;
    }

    IFACEMETHODIMP LockServer(BOOL fLock) override {
        if (fLock) {
            ++g_dllRefCount;
        } else {
            --g_dllRefCount;
        }
        return S_OK;
    }

   private:
    std::atomic<long> refCount_{1};
};

}  // namespace

BOOL APIENTRY DllMain(HMODULE hModule, DWORD reason, LPVOID /*reserved*/) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_module = hModule;
        DisableThreadLibraryCalls(hModule);
    }
    return TRUE;
}

STDAPI DllCanUnloadNow(void) {
    return (g_dllRefCount.load() == 0) ? S_OK : S_FALSE;
}

STDAPI DllGetClassObject(REFCLSID rclsid, REFIID riid, void** ppv) {
    if (!ppv) return E_POINTER;
    *ppv = nullptr;
    if (rclsid != CLSID_TeleportSendCommand) {
        return CLASS_E_CLASSNOTAVAILABLE;
    }
    auto* factory = new (std::nothrow) TeleportClassFactory();
    if (!factory) return E_OUTOFMEMORY;
    HRESULT hr = factory->QueryInterface(riid, ppv);
    factory->Release();
    return hr;
}
