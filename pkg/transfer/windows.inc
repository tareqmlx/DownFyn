// UTF-8 ABI, wide Win32 file APIs. The internal build rejects network paths,
// paths outside the classic length limit, and every reparse-point component.
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <sddl.h>
#include <bcrypt.h>
#include <errno.h>
#include <wchar.h>

static char profile[4096];
static wchar_t profile_w[MAX_PATH];
static HANDLE owner = INVALID_HANDLE_VALUE;
static int root;

static int wide(const char *s, wchar_t *out) {
    return MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, out, MAX_PATH) > 0;
}
static int utf8(const wchar_t *s, char *out) {
    return WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, s, -1, out, 4096, NULL, NULL) > 0;
}
static int random_bytes(unsigned char *s, size_t n) {
    return !BCryptGenRandom(NULL, s, (ULONG)n, BCRYPT_USE_SYSTEM_PREFERRED_RNG);
}
static int child_path(wchar_t *out, const wchar_t *base, const wchar_t *leaf) {
    if (wcslen(base) + 1 + wcslen(leaf) >= MAX_PATH) return 0;
    return swprintf_s(out, MAX_PATH, L"%ls\\%ls", base, leaf) > 0;
}

static int local_dir(const wchar_t *folder) {
    if (wcslen(folder) < 3 || folder[1] != ':' || folder[2] != '\\' ||
        wcspbrk(folder + 2, L"/:") || wcsstr(folder, L"\\..") || wcsstr(folder, L"\\.\\")) return 0;
    wchar_t path[MAX_PATH];
    wcscpy_s(path, MAX_PATH, folder);
    path[3] = 0;
    if (GetDriveTypeW(path) != DRIVE_FIXED) return 0;
    wcscpy_s(path, MAX_PATH, folder);
    for (int i = 3; ; i++) {
        if (path[i] && path[i] != '\\') continue;
        wchar_t saved = path[i];
        path[i] = 0;
        DWORD attrs = GetFileAttributesW(path);
        if (attrs == INVALID_FILE_ATTRIBUTES || (attrs & FILE_ATTRIBUTE_REPARSE_POINT) ||
            !(attrs & FILE_ATTRIBUTE_DIRECTORY)) return 0;
        if (!saved) return 1;
        path[i] = saved;
    }
}

static int create_private(const wchar_t *dir, int existing) {
    PSECURITY_DESCRIPTOR desc = NULL;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(
            L"D:P(A;OICI;FA;;;OW)", SDDL_REVISION_1, &desc, NULL)) return 0;
    SECURITY_ATTRIBUTES sa = {sizeof sa, desc, FALSE};
    int ok = CreateDirectoryW(dir, &sa) || (existing && GetLastError() == ERROR_ALREADY_EXISTS);
    LocalFree(desc);
    return ok && local_dir(dir);
}

static void release_lock(void) {
    if (owner != INVALID_HANDLE_VALUE) CloseHandle(owner);
    owner = INVALID_HANDLE_VALUE;
}

static int unlinkat(int unused, const char *name, int flags) {
    wchar_t path[MAX_PATH], leaf[MAX_PATH];
    if (wide(name, leaf) && child_path(path, profile_w, leaf) && DeleteFileW(path)) return 0;
    errno = GetLastError() == ERROR_FILE_NOT_FOUND ? ENOENT : EACCES;
    return -1;
}

static int acquire(void) {
    wchar_t home[MAX_PATH], path[MAX_PATH];
    DWORD len = GetEnvironmentVariableW(L"LOCALAPPDATA", home, MAX_PATH);
    if (owner != INVALID_HANDLE_VALUE || !len || len >= MAX_PATH || !local_dir(home) ||
        !child_path(profile_w, home, L"Downfyn") || !create_private(profile_w, 1) ||
        !utf8(profile_w, profile) || !child_path(path, profile_w, L"owner")) return 0;
    owner = CreateFileW(path, GENERIC_READ|GENERIC_WRITE, 0, NULL, OPEN_ALWAYS, FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    if (owner == INVALID_HANDLE_VALUE) return 0;
    // Non-detached IoChild uses a kill-on-close job on Windows.
    unlinkat(0, "running", 0);
    unlinkat(0, "launch.conf", 0);
    return 1;
}

static int exclusive(const char *name, const char *data) {
    wchar_t path[MAX_PATH], leaf[MAX_PATH];
    if (!wide(name, leaf) || !child_path(path, profile_w, leaf)) return 0;
    PSECURITY_DESCRIPTOR desc = NULL;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(
            L"D:P(A;;FA;;;OW)", SDDL_REVISION_1, &desc, NULL)) return 0;
    SECURITY_ATTRIBUTES sa = {sizeof sa, desc, FALSE};
    HANDLE f = CreateFileW(path, GENERIC_WRITE, 0, &sa, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    LocalFree(desc);
    if (f == INVALID_HANDLE_VALUE) return 0;
    DWORD count = 0;
    int ok = WriteFile(f, data, (DWORD)strlen(data), &count, NULL) && count == strlen(data) && FlushFileBuffers(f);
    CloseHandle(f);
    if (!ok) DeleteFileW(path);
    return ok;
}

static int hash(HANDLE f, char *out) {
    BCRYPT_ALG_HANDLE provider = NULL;
    BCRYPT_HASH_HANDLE h = NULL;
    BYTE buf[65536], sum[32];
    DWORD n;
    int ok = 0;
    if (BCryptOpenAlgorithmProvider(&provider, BCRYPT_SHA256_ALGORITHM, NULL, 0)) return 0;
    if (BCryptCreateHash(provider, &h, NULL, 0, NULL, 0, 0)) goto done;
    for (;;) {
        if (!ReadFile(f, buf, sizeof buf, &n, NULL)) goto done;
        if (!n) break;
        if (BCryptHashData(h, buf, n, 0)) goto done;
    }
    if (!BCryptFinishHash(h, sum, sizeof sum, 0)) { hex(sum, 32, out); ok = 1; }
done:
    if (h) BCryptDestroyHash(h);
    BCryptCloseAlgorithmProvider(provider, 0);
    return ok;
}

static HANDLE open_checked(const wchar_t *path, DWORD access, int directory, char *out, uint64_t *size) {
    HANDLE f = CreateFileW(path, GENERIC_READ|access, FILE_SHARE_READ, NULL, OPEN_EXISTING,
        FILE_FLAG_OPEN_REPARSE_POINT | (directory ? FILE_FLAG_BACKUP_SEMANTICS : 0), NULL);
    if (f == INVALID_HANDLE_VALUE) return f;
    BY_HANDLE_FILE_INFORMATION info;
    char sum[65] = {0};
    if (!GetFileInformationByHandle(f, &info) || (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) ||
        !!(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != directory ||
        (!directory && (info.nNumberOfLinks != 1 || !hash(f, sum)))) {
        CloseHandle(f);
        SetLastError(ERROR_ACCESS_DENIED);
        return INVALID_HANDLE_VALUE;
    }
    *size = ((uint64_t)info.nFileSizeHigh << 32) | info.nFileSizeLow;
    sprintf(out, "%lx:%lx:%lx:%s", info.dwVolumeSerialNumber, info.nFileIndexHigh, info.nFileIndexLow, sum);
    return f;
}

static int bundle(char *out) {
    wchar_t dir[MAX_PATH], path[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, dir, MAX_PATH);
    if (!n || n >= MAX_PATH || !wcsrchr(dir, '\\')) return 0;
    *wcsrchr(dir, '\\') = 0;
    if (!local_dir(dir) || !utf8(dir, out) || !child_path(path, dir, L"runtime.sha256")) return 0;
    FILE *receipt = _wfopen(path, L"rb");
    if (!receipt) return 0;
    char expected[129], sum[65];
    int ok = fread(expected, 1, 129, receipt) == 128;
    fclose(receipt);
    for (int i = 0; ok && i < 2; i++) {
        if (!child_path(path, dir, i ? L"roots.crt" : L"aria2c.exe")) return 0;
        HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT, NULL);
        if (f == INVALID_HANDLE_VALUE) return 0;
        ok = hash(f, sum) && !memcmp(expected + 64*i, sum, 64);
        CloseHandle(f);
    }
    return ok;
}

static int attachment(const wchar_t *path, const wchar_t *filename) {
    HRESULT init = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    if (FAILED(init) && init != RPC_E_CHANGED_MODE) return 0;
    IAttachmentExecute *a = NULL;
    int ok = 0;
    if (SUCCEEDED(CoCreateInstance(&CLSID_AttachmentServices, NULL, CLSCTX_INPROC_SERVER,
            &IID_IAttachmentExecute, (void **)&a))) {
        ok = SUCCEEDED(IAttachmentExecute_SetLocalPath(a, path)) &&
            SUCCEEDED(IAttachmentExecute_SetFileName(a, filename)) &&
            SUCCEEDED(IAttachmentExecute_SetSource(a, L"https://download.invalid/")) &&
            IAttachmentExecute_Save(a) == S_OK;
        IAttachmentExecute_Release(a);
    }
    if (SUCCEEDED(init)) CoUninitialize();
    return ok;
}

static int absent(const wchar_t *path) {
    return GetFileAttributesW(path) == INVALID_FILE_ATTRIBUTES && GetLastError() == ERROR_FILE_NOT_FOUND;
}
static int files(int op, char **a, uint64_t expected, char *out) {
    wchar_t folder[MAX_PATH], name[MAX_PATH], sub[MAX_PATH], stage[MAX_PATH], final[MAX_PATH];
    wchar_t file[MAX_PATH], control[MAX_PATH];
    if (!wide(a[0], folder) || !wide(a[2], name) || !local_dir(folder) ||
        swprintf_s(sub, MAX_PATH, L".downfyn-%hs", a[1]) < 0 || !child_path(stage, folder, sub) ||
        !child_path(final, folder, name) || !child_path(file, stage, L"payload") ||
        !child_path(control, stage, L"payload.aria2")) return 0;
    if (op == 11) return absent(final);
    if (op == 10 && !create_private(stage, 0)) return 0;
    char id[128], proof[128], aux[128];
    uint64_t size, ctrl_size = 0;
    HANDLE dir = open_checked(stage, 0, 1, id, &size), f = INVALID_HANDLE_VALUE, c = INVALID_HANDLE_VALUE;
    if (dir == INVALID_HANDLE_VALUE) return 0;
    int ok = 0;
    if (op == 10) { strcpy(out, id); ok = 1; goto done; }
    if (strcmp(id, a[3])) goto done;
    if (op == 20) {
        CloseHandle(dir);
        return RemoveDirectoryW(stage);
    }
    if (op == 12 || op == 19 || op == 21) {
        ULARGE_INTEGER available;
        ok = (op == 19 || (GetDiskFreeSpaceExW(stage, &available, NULL, NULL) && available.QuadPart)) &&
             (op == 21 || (absent(file) && absent(control)));
        goto done;
    }
    f = open_checked(op == 16 ? final : file, (op == 17 || op == 15) ? DELETE : 0, 0, proof, &size);
    if (f == INVALID_HANDLE_VALUE) goto done;
    if (op == 13 || op == 17 || op == 18) {
        c = open_checked(control, op == 17 ? DELETE : 0, 0, aux, &ctrl_size);
        if (c == INVALID_HANDLE_VALUE) {
            if (op == 18 || !absent(control)) goto done;
            strcpy(aux, "-");
        }
        sprintf(out, "%s/%s", proof, aux);
        if (op == 13) { ok = 1; goto done; }
        if (strcmp(out, a[4])) goto done;
        if (op == 18) {
            ULARGE_INTEGER free_bytes;
            if (!size || size > expected || !ctrl_size || ctrl_size > 1048576) goto done;
            DWORD read = 0;
            unsigned char *raw = malloc((size_t)ctrl_size);
            int valid_control = raw && SetFilePointer(c, 0, NULL, FILE_BEGIN) == 0 &&
                ReadFile(c, raw, (DWORD)ctrl_size, &read, NULL) && read == ctrl_size &&
                checkpoint(raw, read, expected);
            free(raw);
            ok = valid_control && GetDiskFreeSpaceExW(stage, &free_bytes, NULL, NULL) &&
                (expected <= size || expected - size <= free_bytes.QuadPart);
        } else {
            FILE_DISPOSITION_INFO drop = {TRUE};
            ok = SetFileInformationByHandle(f, FileDispositionInfo, &drop, sizeof drop) &&
                (c == INVALID_HANDLE_VALUE || SetFileInformationByHandle(c, FileDispositionInfo, &drop, sizeof drop));
        }
    } else if (size == expected && op == 14) {
        CloseHandle(f);
        f = INVALID_HANDLE_VALUE;
        if (!attachment(file, name)) goto done;
        f = open_checked(file, 0, 0, out, &size);
        ok = f != INVALID_HANDLE_VALUE && size == expected && !strcmp(proof, out);
    } else if (size == expected && !strcmp(proof, a[4])) {
        if (op == 16) ok = absent(file);
        if (op == 15) {
            size_t bytes = wcslen(final) * sizeof(wchar_t);
            FILE_RENAME_INFO *move = calloc(1, sizeof(*move) + bytes);
            if (move) {
                move->ReplaceIfExists = FALSE;
                move->FileNameLength = (DWORD)bytes;
                memcpy(move->FileName, final, bytes);
                ok = SetFileInformationByHandle(f, FileRenameInfo, move, (DWORD)(sizeof(*move) + bytes));
                free(move);
            }
        }
    }
done:
    if (c != INVALID_HANDLE_VALUE) CloseHandle(c);
    if (f != INVALID_HANDLE_VALUE) CloseHandle(f);
    CloseHandle(dir);
    return ok;
}
