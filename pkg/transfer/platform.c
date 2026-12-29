// Narrow OS operations. Only the serial transfer worker owns this profile.
// Inputs are length-delimited UTF-8. No shell expansion or server paths.
#ifndef _WIN32
#define _GNU_SOURCE
#include <unistd.h>
#include <sys/stat.h>
#include <sys/file.h>
#include <sys/statvfs.h>
#include <signal.h>
#include <fcntl.h>
#include <errno.h>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#include <sys/xattr.h>
#include <CommonCrypto/CommonDigest.h>
#include <CoreFoundation/CoreFoundation.h>
#else
#include <openssl/evp.h>
#include <sys/random.h>
#endif
#endif
#include <stdint.h>
#include <stdatomic.h>
#include <stdio.h>
#include <time.h>
#include <stdlib.h>
#include <string.h>

static void hex(const unsigned char *src, int n, char *dst) {
    for (int i = 0; i < n; i++) sprintf(dst + i*2, "%02x", src[i]);
}
static int valid(const char *s) {
    if (!s || !*s) return 0;
    for (; *s; s++) if ((unsigned char)*s < 32 || *s == 127) return 0;
    return 1;
}

// Version 1 aria2 HTTP checkpoint, network byte order. Reject incompatible
// layouts and truncated bitfields before a user is offered a range resume.
static uint32_t word(const unsigned char *p) {
    return ((uint32_t)p[0]<<24) | ((uint32_t)p[1]<<16) | ((uint32_t)p[2]<<8) | p[3];
}
static int checkpoint(const unsigned char *p, size_t n, uint64_t expected) {
    static const unsigned char header[10] = {0, 1};
    if (n < 38 || memcmp(p, header, sizeof header)) return 0;
    uint32_t piece = word(p + 10), bits = word(p + 30);
    uint64_t total = ((uint64_t)word(p + 14)<<32) | word(p + 18);
    if (!piece || !total || total != expected || bits > n - 38) return 0;
    uint64_t pieces = 1 + (total - 1)/piece;
    if (bits != 1 + (pieces - 1)/8) return 0;
    uint32_t inflight = word(p + 34 + bits);
    size_t at = 38 + bits;
    if (inflight > pieces) return 0;
    for (uint32_t i = 0; i < inflight; i++) {
        if (n - at < 12) return 0;
        uint32_t index = word(p + at), len = word(p + at + 4), bytes = word(p + at + 8);
        at += 12;
        if (index >= pieces || !len || len > piece || !bytes || bytes > n - at) return 0;
        at += bytes;
    }
    return at == n;
}

#ifdef _WIN32
#include "windows.inc"
#else
static char profile[4096];
static int owner = -1, root = -1;

static int random_bytes(unsigned char *buf, size_t n) {
#ifdef __APPLE__
    arc4random_buf(buf, n);
    return 1;
#else
    return getrandom(buf, n, 0) == (ssize_t)n;
#endif
}

static int digest(int fd, char *dst) {
    unsigned char sum[32], buf[65536];
#ifdef __APPLE__
    CC_SHA256_CTX ctx;
    CC_SHA256_Init(&ctx);
#else
    EVP_MD_CTX *ctx = EVP_MD_CTX_new();
    if (!ctx || !EVP_DigestInit_ex(ctx, EVP_sha256(), NULL)) { EVP_MD_CTX_free(ctx); return 0; }
#endif
    ssize_t n;
    while ((n = read(fd, buf, sizeof buf)) > 0) {
#ifdef __APPLE__
        CC_SHA256_Update(&ctx, buf, (CC_LONG)n);
#else
        if (!EVP_DigestUpdate(ctx, buf, n)) { EVP_MD_CTX_free(ctx); return 0; }
#endif
    }
#ifdef __APPLE__
    CC_SHA256_Final(sum, &ctx);
#else
    int ok = EVP_DigestFinal_ex(ctx, sum, NULL);
    EVP_MD_CTX_free(ctx);
    if (!ok) return 0;
#endif
    hex(sum, 32, dst);
    return n == 0;
}

static int private_dir(int fd) {
    struct stat st;
    return fd >= 0 && !fstat(fd, &st) && S_ISDIR(st.st_mode) &&
        st.st_uid == geteuid() && !(st.st_mode & 077);
}

static int exclusive(const char *name, const char *value) {
    int f = openat(root, name, O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC, 0600);
    if (f < 0) return 0;
    int ok = write(f, value, strlen(value)) == (ssize_t)strlen(value) && !fsync(f);
    close(f);
    if (!ok) unlinkat(root, name, 0);
    return ok;
}

static void release_lock(void) {
    if (owner >= 0) close(owner);
    if (root >= 0) close(root);
    owner = root = -1;
}

static int acquire(void) {
    if (owner >= 0 || !valid(getenv("HOME"))) return 0;
    char base[4096];
#ifdef __APPLE__
    const char *suffix = "/Library/Application Support";
    const char *home = getenv("HOME");
#else
    const char *home = getenv("XDG_STATE_HOME");
    const char *suffix = "";
    if (!home || *home != '/') { home = getenv("HOME"); suffix = "/.local/state"; }
#endif
    if (*home != '/' || snprintf(base, sizeof base, "%s%s", home, suffix) >= (int)sizeof base ||
        snprintf(profile, sizeof profile, "%s/Downfyn", base) >= (int)sizeof profile || !valid(profile)) return 0;
    for (char *p = base + strlen(home); *p; p++) {
        if (*p == '/') { *p = 0; mkdir(base, 0700); *p = '/'; }
    }
    mkdir(base, 0700);
    mkdir(profile, 0700);
    root = open(profile, O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    if (!private_dir(root)) goto bad;
    owner = openat(root, "owner", O_CREAT|O_RDWR|O_NOFOLLOW|O_CLOEXEC, 0600);
    if (owner < 0 || flock(owner, LOCK_EX|LOCK_NB)) goto bad;
    // Do not start a replacement until the orphan stop-with-process guard fired.
    int pidfile = openat(root, "running", O_RDONLY|O_NOFOLLOW|O_CLOEXEC);
    if (pidfile >= 0) {
        char buf[32] = {0};
        ssize_t n = read(pidfile, buf, sizeof buf - 1);
        close(pidfile);
        int pid = atoi(buf);
        if (n <= 0 || pid <= 1 || !kill(pid, 0) || errno != ESRCH) goto bad;
        unlinkat(root, "running", 0);
    } else if (errno != ENOENT) goto bad;
    unlinkat(root, "launch.conf", 0);
    return 1;
bad:
    release_lock();
    return 0;
}

static int bundle(char *dir) {
    char exe[4096];
#ifdef __APPLE__
    uint32_t len = sizeof exe;
    if (_NSGetExecutablePath(exe, &len)) return 0;
#else
    ssize_t n = readlink("/proc/self/exe", exe, sizeof exe - 1);
    if (n <= 0) return 0;
    exe[n] = 0;
#endif
    if (!realpath(exe, dir) || !strrchr(dir, '/')) return 0;
    *strrchr(dir, '/') = 0;
    int d = open(dir, O_RDONLY|O_DIRECTORY|O_CLOEXEC);
    if (d < 0) return 0;
    int resources = d;
#ifdef __APPLE__
    const char *suffix = "/Contents/MacOS";
    if (strlen(dir) >= strlen(suffix) && !strcmp(dir + strlen(dir) - strlen(suffix), suffix))
        resources = openat(d, "../Resources", O_RDONLY|O_DIRECTORY|O_CLOEXEC|O_NOFOLLOW);
#endif
    int receipt = openat(resources, "runtime.sha256", O_RDONLY|O_NOFOLLOW|O_CLOEXEC);
    char expected[129], sum[65];
    int ok = receipt >= 0 && read(receipt, expected, sizeof expected) == 128;
    if (receipt >= 0) close(receipt);
    for (int i = 0; ok && i < 2; i++) {
        int f = openat(i ? resources : d, i ? "roots.crt" : "aria2c", O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
        struct stat st;
        ok = f >= 0 && !fstat(f, &st) && S_ISREG(st.st_mode) && digest(f, sum) &&
            !memcmp(expected + 64*i, sum, 64);
        if (f >= 0) close(f);
    }
    if (resources != d && resources >= 0) close(resources);
    close(d);
    return ok && valid(dir);
}

// Open each component without following links. All payload operations thereafter
// use directory descriptors, even if the chosen pathname is concurrently moved.
static int directory(const char *path) {
    if (!valid(path) || *path != '/') return -1;
    int fd = open("/", O_RDONLY|O_DIRECTORY|O_CLOEXEC);
    char buf[4096], *rest = buf, *part;
    if (strlen(path) >= sizeof buf) { close(fd); return -1; }
    strcpy(buf, path);
    while (fd >= 0 && (part = strsep(&rest, "/"))) {
        if (!*part) continue;
        if (!strcmp(part, ".") || !strcmp(part, "..")) { close(fd); return -1; }
        int next = openat(fd, part, O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
        close(fd);
        fd = next;
    }
    return fd;
}

static int policy(int fd) {
#ifdef __APPLE__
    char tag[128], readback[128];
    int len = snprintf(tag, sizeof tag, "0081;%lx;Downfyn;", (long)time(NULL));
    if (fsetxattr(fd, "com.apple.quarantine", tag, len, 0, 0) ||
        fgetxattr(fd, "com.apple.quarantine", readback, sizeof readback, 0, 0) != len ||
        memcmp(tag, readback, len)) return 0;
#endif
    struct stat st;
    return !fchmod(fd, 0600) && !fstat(fd, &st) && !(st.st_mode & 0177) && !fsync(fd);
}

// Check the policy again on both sides of the move. A digest alone cannot
// detect a stripped quarantine attribute or a changed executable bit.
static int protected_file(int fd, const struct stat *st) {
    if ((st->st_mode & 07777) != 0600) return 0;
#ifdef __APPLE__
    char tag[128];
    ssize_t len = fgetxattr(fd, "com.apple.quarantine", tag, sizeof tag, 0, 0);
    if (len < 15 || len >= (ssize_t)sizeof tag || memcmp(tag, "0081;", 5)) return 0;
    tag[len] = 0;
    size_t digits = strspn(tag + 5, "0123456789abcdef");
    if (!digits || 5 + digits + 9 != (size_t)len || strcmp(tag + 5 + digits, ";Downfyn;")) return 0;
#endif
    return 1;
}

static int stamp(int dir, const char *name, int scan, char *out, uint64_t *size) {
    int fd = openat(dir, name, O_RDONLY|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
    if (fd < 0) return 0;
    struct stat st, after;
    char before[65], sum[65];
    int ok = !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_nlink == 1 && st.st_uid == geteuid() &&
        (scan != 2 || protected_file(fd, &st)) &&
        (scan != 1 || (digest(fd, before) && policy(fd) && lseek(fd, 0, SEEK_SET) == 0)) &&
        digest(fd, sum) && (scan != 1 || !strcmp(before, sum)) &&
        !fstatat(dir, name, &after, AT_SYMLINK_NOFOLLOW) && st.st_dev == after.st_dev &&
        st.st_ino == after.st_ino && st.st_size == after.st_size && after.st_nlink == 1;
    close(fd);
    if (!ok) return 0;
    *size = st.st_size;
    sprintf(out, "%llu:%llu:%s", (unsigned long long)st.st_dev, (unsigned long long)st.st_ino, sum);
    return 1;
}

static int files(int op, char **a, uint64_t expected, char *out) {
    const char *folder = a[0], *name = a[2], *id = a[3], *proof = a[4];
    char sub[48], identity[128], payload[160], control[160];
    snprintf(sub, sizeof sub, ".downfyn-%s", a[1]);
    int dest = directory(folder), stage = -1, ok = 0;
    if (dest < 0) return 0;
    struct stat parent, child, st;
    struct statvfs space;
    uint64_t size = 0, aux = 0;
    if (fstat(dest, &parent)) goto done;
    if (op == 11) {
        ok = fstatat(dest, name, &st, AT_SYMLINK_NOFOLLOW) && errno == ENOENT;
        goto done;
    }
    if (op == 10 && mkdirat(dest, sub, 0700)) goto done;
    stage = openat(dest, sub, O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC|O_RDONLY);
    if (!private_dir(stage) || fstat(stage, &child) || parent.st_dev != child.st_dev) goto done;
    snprintf(identity, sizeof identity, "%llu:%llu:%llu", (unsigned long long)parent.st_dev,
             (unsigned long long)parent.st_ino, (unsigned long long)child.st_ino);
    if (op == 10) { strcpy(out, identity); ok = 1; goto done; }
    if (strcmp(id, identity)) goto done;
    if (op == 20) {
        // Only rmdir on the verified, empty attempt. Never recurse.
        ok = !unlinkat(dest, sub, AT_REMOVEDIR);
        goto done;
    }
    if (op == 21) {
        ok = !fstatvfs(stage, &space) && space.f_bavail && !faccessat(stage, ".", W_OK, 0);
        goto done;
    }
    if (op == 12 || op == 19) {
        // A completed deletion needs no write access or free space.
        if (op == 12 && (fstatvfs(stage, &space) || !space.f_bavail || faccessat(stage, ".", W_OK, 0))) goto done;
        ok = fstatat(stage, "payload", &st, AT_SYMLINK_NOFOLLOW) && errno == ENOENT &&
            fstatat(stage, "payload.aria2", &st, AT_SYMLINK_NOFOLLOW) && errno == ENOENT;
        goto done;
    }
    if (op == 16) {
        ok = fstatat(stage, "payload", &st, AT_SYMLINK_NOFOLLOW) && errno == ENOENT &&
            stamp(dest, name, 2, payload, &size) && size == expected && !strcmp(payload, proof);
        goto done;
    }
    if (!stamp(stage, "payload", op == 14 ? 1 : op == 15 ? 2 : 0, payload, &size)) goto done;
    if (op == 13 || op == 17 || op == 18) {
        if (!stamp(stage, "payload.aria2", 0, control, &aux)) {
            if (op == 18 || !fstatat(stage, "payload.aria2", &st, AT_SYMLINK_NOFOLLOW) || errno != ENOENT) goto done;
            strcpy(control, "-");
        }
        sprintf(out, "%s/%s", payload, control);
        if (op == 13) { ok = 1; goto done; }
        if (strcmp(out, proof)) goto done;
        if (op == 18) {
            if (!size || size > expected || aux > 1048576 || !aux) goto done;
            int fd = openat(stage, "payload.aria2", O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK);
            unsigned char *raw = malloc(aux);
            int valid_control = fd >= 0 && raw && read(fd, raw, aux) == (ssize_t)aux &&
                                checkpoint(raw, aux, expected);
            if (fd >= 0) close(fd);
            free(raw);
            ok = valid_control && !fstatvfs(stage, &space) &&
                (size >= expected || (expected - size) <= space.f_bavail * space.f_frsize);
            goto done;
        }
        if (unlinkat(stage, "payload", 0) || (strcmp(control, "-") && unlinkat(stage, "payload.aria2", 0))) goto done;
        ok = 1;
    } else if (size == expected && op == 14) {
        strcpy(out, payload);
        ok = 1;
    } else if (op == 15 && size == expected && !strcmp(proof, payload)) {
#ifdef __APPLE__
        ok = !renameatx_np(stage, "payload", dest, name, RENAME_EXCL);
#else
        ok = !renameat2(stage, "payload", dest, name, RENAME_NOREPLACE);
#endif
        if (ok) { fsync(dest); fsync(stage); }
    }
done:
    if (stage >= 0) close(stage);
    close(dest);
    return ok;
}
#endif

static int32_t host_operation(int32_t op, const char *input, size_t n, uint64_t expected, char *out, size_t cap) {
    if (n >= 16384 || cap < 4096 || (n && memchr(input, 0, n))) return 0;
    char buf[16384];
    if (n) memcpy(buf, input, n);
    buf[n] = 0;
    strcpy(out, "ok");
    switch (op) {
        case 0: if (!acquire()) return 0; strcpy(out, profile); break;
        case 1: if (!bundle(out)) return 0; break;
        case 2: {
            unsigned char bytes[32];
            if (!random_bytes(bytes, sizeof bytes)) return 0;
            hex(bytes, sizeof bytes, out);
            break;
        }
        case 3: if (!exclusive("launch.conf", buf)) return 0; break;
        case 4: if (unlinkat(root, "launch.conf", 0) && errno != ENOENT) return 0; break;
        case 5: release_lock(); break;
        case 6: sprintf(out, "%lld", (long long)time(NULL)); break;
        case 7: if (!exclusive("running", buf)) return 0; break;
        case 8: if (unlinkat(root, "running", 0) && errno != ENOENT) return 0; break;
#ifdef _WIN32
        case 9: {
            wchar_t dir[MAX_PATH];
            if (!GetWindowsDirectoryW(dir, MAX_PATH) || !utf8(dir, out)) return 0;
            break;
        }
#endif
#ifdef __APPLE__
        case 22: {
            // APFS may alias canonically equivalent names before either exists.
            CFStringRef name = CFStringCreateWithCString(NULL, buf, kCFStringEncodingUTF8);
            if (!name) return 0;
            CFMutableStringRef key = CFStringCreateMutableCopy(NULL, 0, name);
            CFRelease(name);
            if (!key) return 0;
            CFStringNormalize(key, kCFStringNormalizationFormC);
            CFStringLowercase(key, NULL);
            int ok = CFStringGetCString(key, out, cap, kCFStringEncodingUTF8);
            CFRelease(key);
            if (!ok) return 0;
            break;
        }
#endif
        default: {
            char *parts[5] = {buf};
            for (int i = 1; i < 5; i++) {
                char *sep = strchr(parts[i-1], '\n');
                if (!sep) return 0;
                *sep = 0;
                parts[i] = sep + 1;
            }
            if (strlen(parts[1]) != 16 || strspn(parts[1], "0123456789abcdef") != 16 ||
                !valid(parts[2]) || strpbrk(parts[2], "/\\:") || !strcmp(parts[2], ".") ||
                !strcmp(parts[2], "..") || !files(op, parts, expected, out)) return 0;
        }
    }
    return (int32_t)strlen(out);
}

// The worker is the sole lifecycle owner. Refuse overlapping native calls
// even if another worker is mistakenly wired to the same shared binding.
int32_t df_host(int32_t op, const char *input, size_t n, uint64_t expected, char *out, size_t cap) {
    static atomic_flag busy = ATOMIC_FLAG_INIT;
    if (atomic_flag_test_and_set(&busy)) return 0;
    int32_t length = host_operation(op, input, n, expected, out, cap);
    atomic_flag_clear(&busy);
    return length;
}
