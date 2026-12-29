// A single-hop numeric loopback transport. No resolver, proxy, redirect or
// persistent pool. Verify the listener *after* connect, before the first byte.
#ifndef _WIN32
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <fcntl.h>
#include <poll.h>
#include <unistd.h>
#include <time.h>
#include <errno.h>
typedef int SOCKET;
#define INVALID_SOCKET (-1)
#define closesocket close
#else
#include <winsock2.h>
#include <ws2tcpip.h>
#include <iphlpapi.h>
#define poll WSAPoll
#endif
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

#ifdef __APPLE__
#include <libproc.h>
#include <sys/proc_info.h>
#include <netinet/tcp_fsm.h>
static int owned(uint32_t pid, int port) {
    struct proc_fdinfo fds[1024];
    int bytes = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, fds, sizeof fds);
    if (bytes <= 0 || bytes == sizeof fds) return 0;
    int found = 0;
    for (int i = 0; i < bytes / (int)sizeof(*fds); i++) {
        if (fds[i].proc_fdtype != PROX_FDTYPE_SOCKET) continue;
        struct socket_fdinfo fd;
        if (proc_pidfdinfo(pid, fds[i].proc_fd, PROC_PIDFDSOCKETINFO, &fd, sizeof fd) != sizeof fd) continue;
        struct tcp_sockinfo *tcp = &fd.psi.soi_proto.pri_tcp;
        if (fd.psi.soi_kind != SOCKINFO_TCP || tcp->tcpsi_state != TCPS_LISTEN) continue;
        if (fd.psi.soi_family != AF_INET || ntohs(tcp->tcpsi_ini.insi_lport) != port ||
            ntohl(tcp->tcpsi_ini.insi_laddr.ina_46.i46a_addr4.s_addr) != INADDR_LOOPBACK) return 0;
        found++;
    }
    return found == 1;
}
#elif defined(_WIN32)
static int owned(uint32_t pid, int port) {
    DWORD size = 0;
    GetExtendedTcpTable(NULL, &size, FALSE, AF_INET, TCP_TABLE_OWNER_PID_LISTENER, 0);
    PMIB_TCPTABLE_OWNER_PID rows = malloc(size);
    int found = 0;
    if (rows && !GetExtendedTcpTable(rows, &size, FALSE, AF_INET, TCP_TABLE_OWNER_PID_LISTENER, 0)) {
        for (DWORD i = 0; i < rows->dwNumEntries; i++) {
            MIB_TCPROW_OWNER_PID r = rows->table[i];
            if (r.dwOwningPid == pid && ntohl(r.dwLocalAddr) == INADDR_LOOPBACK &&
                ntohs((u_short)r.dwLocalPort) == port) found++;
        }
    }
    free(rows);
    return found == 1;
}
#else
#include <dirent.h>
static int owned(uint32_t pid, int port) {
    char path[80], line[1024], want[64] = {0};
    snprintf(path, sizeof path, "/proc/%u/net/tcp", pid);
    FILE *fp = fopen(path, "r");
    if (!fp) return 0;
    while (fgets(line, sizeof line, fp)) {
        unsigned ip, p, state;
        unsigned long inode;
        if (sscanf(line, " %*d: %x:%x %*s %x %*s %*s %*s %*s %*s %lu",
                   &ip, &p, &state, &inode) == 4 && ip == 0x0100007f && p == (unsigned)port && state == 10)
            snprintf(want, sizeof want, "socket:[%lu]", inode);
    }
    fclose(fp);
    if (!*want) return 0;
    snprintf(path, sizeof path, "/proc/%u/fd", pid);
    DIR *d = opendir(path);
    if (!d) return 0;
    struct dirent *e;
    int match = 0;
    while ((e = readdir(d))) {
        ssize_t n = readlinkat(dirfd(d), e->d_name, line, sizeof line);
        if (n == (ssize_t)strlen(want) && !memcmp(line, want, n)) { match = 1; break; }
    }
    closedir(d);
    return match;
}
#endif

static int64_t millis(void) {
#ifdef _WIN32
    return GetTickCount64();
#else
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
#endif
}

static int ready(SOCKET s, short event, int64_t until) {
    struct pollfd p = {s, event, 0};
    int left = (int)(until - millis());
    return left > 0 && poll(&p, 1, left) == 1 && (p.revents & event);
}

static int post(SOCKET s, uint32_t pid, int port, const char *data, int n, char *out, int cap) {
    int64_t until = millis() + 3000;
    struct sockaddr_in addr = {0};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(port);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
#ifdef _WIN32
    u_long yes = 1;
    if (ioctlsocket(s, FIONBIO, &yes)) return 0;
    int flags = 0;
#else
    if (fcntl(s, F_SETFL, O_NONBLOCK)) return 0;
    int flags = MSG_NOSIGNAL;
#endif
    connect(s, (struct sockaddr *)&addr, sizeof addr);
    if (!ready(s, POLLOUT, until) || !owned(pid, port)) return 0;
    char header[256];
    int len = snprintf(header, sizeof header, "POST /jsonrpc HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n"
        "Connection: close\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n", port, n);
    for (int i = 0; i < 2; i++) {
        const char *p = i ? data : header;
        int left = i ? n : len;
        while (left) {
            if (!ready(s, POLLOUT, until)) return 0;
            int sent = (int)send(s, p, left, flags);
            if (sent <= 0) return 0;
            p += sent;
            left -= sent;
        }
    }
    int used = 0, status = 0;
    while (used < cap - 1 && ready(s, POLLIN, until)) {
        int got = (int)recv(s, out + used, cap - 1 - used, 0);
        if (got <= 0) break;
        used += got;
        out[used] = 0;
        char *end = strstr(out, "\r\n\r\n");
        if (!end) continue;
        if (sscanf(out, "HTTP/1.%*d %d", &status) != 1 ||
            (status != 200 && status != 400 && status != 404 && status != 500)) return 0;
        char *length = strstr(out, "\r\nContent-Length:");
        unsigned size;
        if (!length || length >= end || sscanf(length, "\r\nContent-Length: %u", &size) != 1 ||
            !size || size > 65536) return 0;
        int body = (int)(end + 4 - out);
        if (body + size == (unsigned)used) {
            memmove(out, out + body, size);
            return status == 200 ? (int)size : -(int)size;
        }
    }
    return 0;
}

int32_t df_post(uint32_t pid, uint32_t port, const char *data, size_t n, char *out, size_t cap) {
    if (!pid || port < 49152 || port > 65535 || !n || n > 65536 || cap > 73728) return 0;
#ifdef _WIN32
    WSADATA w;
    if (WSAStartup(MAKEWORD(2,2), &w)) return 0;
#endif
    SOCKET s = socket(AF_INET, SOCK_STREAM, 0);
    int result = 0;
    if (s != INVALID_SOCKET) {
        result = post(s, pid, port, data, (int)n, out, (int)cap);
        closesocket(s);
    }
#ifdef _WIN32
    WSACleanup();
#endif
    return result;
}
