/*
 * Pure C11 shim for Python's `_socket` module: the name lookups of the C
 * library, and socket calls whose addresses are plain `sockaddr` bytes.
 * `src/modules/socket_addr.blood` packs and unpacks those bytes.
 *
 * Text arguments end in a NUL that their lengths include; an empty one
 * stands for a null pointer.
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <linux/can.h>
#include <linux/if_alg.h>
#include <linux/if_packet.h>
#include <linux/netlink.h>
#include <linux/qrtr.h>
#include <linux/tipc.h>
#include <linux/vm_sockets.h>
#include <net/if.h>
#include <netdb.h>
#include <netinet/in.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

/* The layouts that socket_addr.blood writes. */
_Static_assert(offsetof(struct sockaddr_un, sun_path) == 2
    && sizeof(struct sockaddr_un) == 110, "sockaddr_un");
_Static_assert(offsetof(struct sockaddr_in, sin_addr) == 4
    && sizeof(struct sockaddr_in) == 16, "sockaddr_in");
_Static_assert(offsetof(struct sockaddr_in6, sin6_flowinfo) == 4
    && offsetof(struct sockaddr_in6, sin6_addr) == 8
    && offsetof(struct sockaddr_in6, sin6_scope_id) == 24
    && sizeof(struct sockaddr_in6) == 28, "sockaddr_in6");
_Static_assert(offsetof(struct sockaddr_nl, nl_pid) == 4
    && offsetof(struct sockaddr_nl, nl_groups) == 8
    && sizeof(struct sockaddr_nl) == 12, "sockaddr_nl");
_Static_assert(offsetof(struct sockaddr_qrtr, sq_node) == 4
    && offsetof(struct sockaddr_qrtr, sq_port) == 8
    && sizeof(struct sockaddr_qrtr) == 12, "sockaddr_qrtr");
_Static_assert(offsetof(struct sockaddr_vm, svm_port) == 4
    && offsetof(struct sockaddr_vm, svm_cid) == 8
    && sizeof(struct sockaddr_vm) == 16, "sockaddr_vm");
_Static_assert(offsetof(struct sockaddr_ll, sll_ifindex) == 4
    && offsetof(struct sockaddr_ll, sll_hatype) == 8
    && offsetof(struct sockaddr_ll, sll_pkttype) == 10
    && offsetof(struct sockaddr_ll, sll_halen) == 11
    && offsetof(struct sockaddr_ll, sll_addr) == 12
    && sizeof(struct sockaddr_ll) == 20, "sockaddr_ll");
_Static_assert(offsetof(struct sockaddr_tipc, addrtype) == 2
    && offsetof(struct sockaddr_tipc, scope) == 3
    && offsetof(struct sockaddr_tipc, addr) == 4
    && offsetof(struct tipc_socket_addr, ref) == 0
    && sizeof(struct sockaddr_tipc) == 16, "sockaddr_tipc");
_Static_assert(offsetof(struct sockaddr_can, can_ifindex) == 4
    && offsetof(struct sockaddr_can, can_addr) == 8
    && offsetof(struct sockaddr_can, can_addr.j1939.pgn) == 16
    && offsetof(struct sockaddr_can, can_addr.j1939.addr) == 20
    && sizeof(struct sockaddr_can) == 24, "sockaddr_can");
_Static_assert(offsetof(struct sockaddr_alg, salg_type) == 2
    && offsetof(struct sockaddr_alg, salg_feat) == 16
    && offsetof(struct sockaddr_alg, salg_mask) == 20
    && offsetof(struct sockaddr_alg, salg_name) == 24
    && sizeof(struct sockaddr_alg) == 88, "sockaddr_alg");

/* ---- answers ------------------------------------------------------------- */

/* The bytes of this thread's last lookup, until bp_so_take fetches them. */
static _Thread_local struct {
    uint8_t *bytes;
    size_t len, cap;
    int failed;
} t_answer;

static void answer_drop(void) {
    free(t_answer.bytes);
    memset(&t_answer, 0, sizeof(t_answer));
}

static void answer_add(const void *bytes, size_t len) {
    if (t_answer.failed) { return; }
    if (len > t_answer.cap - t_answer.len) {
        size_t cap = 2 * t_answer.cap + len;
        uint8_t *grown = realloc(t_answer.bytes, cap);
        if (grown == NULL) {
            t_answer.failed = 1;
            return;
        }
        t_answer.bytes = grown;
        t_answer.cap = cap;
    }
    if (len > 0) { memcpy(t_answer.bytes + t_answer.len, bytes, len); }
    t_answer.len += len;
}

static void answer_add_int(int32_t value) {
    answer_add(&value, sizeof(value));
}

/* Adds the length of an item, then the item. */
static void answer_add_item(const void *bytes, size_t len) {
    answer_add_int((int32_t)len);
    answer_add(bytes, len);
}

static void answer_add_text(const char *text) {
    answer_add_item(text, text != NULL ? strlen(text) : 0);
}

uint64_t bp_so_answer_size(void) { return t_answer.len; }

/* Copies the answer and forgets it. */
void bp_so_take(uint8_t *out, size_t cap) {
    size_t len = t_answer.len < cap ? t_answer.len : cap;
    if (len > 0) { memcpy(out, t_answer.bytes, len); }
    answer_drop();
}

static const char *c_text(const uint8_t *text, size_t len) {
    return len > 0 ? (const char *)text : NULL;
}

/* Copies a text without its NUL. Returns its length, cut to `cap`. */
static int32_t copy_text(const char *text, uint8_t *out, size_t cap) {
    size_t len = text != NULL ? strlen(text) : 0;
    if (len > cap) { len = cap; }
    if (len > 0) { memcpy(out, text, len); }
    return (int32_t)len;
}

/* ---- the system's own name ----------------------------------------------- */

int32_t bp_so_hostname(uint8_t *out, size_t cap) {
    char name[1024];
    if (gethostname(name, sizeof(name) - 1) < 0) { return -1; }
    name[sizeof(name) - 1] = '\0';
    return copy_text(name, out, cap);
}

int32_t bp_so_close(int32_t fd) { return close(fd); }

/* ---- hosts --------------------------------------------------------------- */

/* Leaves a record for each address: family, type, protocol, canonical name,
 * sockaddr. `hints` has the family, type, protocol and flags. Returns 0 or an
 * EAI_ number; `errnum` is the errno behind EAI_SYSTEM. */
int32_t bp_so_getaddrinfo(const uint8_t *host, size_t host_len,
    const uint8_t *service, size_t service_len, const int32_t *hints,
    size_t hint_count, int32_t *errnum) {
    struct addrinfo want = { 0 }, *found = NULL;
    if (hint_count < 4) { return EAI_BADFLAGS; }
    want.ai_family = hints[0];
    want.ai_socktype = hints[1];
    want.ai_protocol = hints[2];
    want.ai_flags = hints[3];
    answer_drop();
    int err = getaddrinfo(c_text(host, host_len),
        c_text(service, service_len), &want, &found);
    *errnum = errno;
    if (err != 0) { return err; }
    for (struct addrinfo *at = found; at != NULL; at = at->ai_next) {
        answer_add_int(at->ai_family);
        answer_add_int(at->ai_socktype);
        answer_add_int(at->ai_protocol);
        answer_add_text(at->ai_canonname);
        answer_add_item(at->ai_addr, at->ai_addrlen);
    }
    freeaddrinfo(found);
    return t_answer.failed ? EAI_MEMORY : 0;
}

/* Leaves the host and the service behind. Returns as bp_so_getaddrinfo. */
int32_t bp_so_getnameinfo(const uint8_t *address, size_t len, int32_t flags,
    int32_t *errnum) {
    char host[NI_MAXHOST], service[NI_MAXSERV];
    struct sockaddr_storage storage = { 0 };
    if (len > sizeof(storage)) { return EAI_FAMILY; }
    memcpy(&storage, address, len);
    answer_drop();
    int err = getnameinfo((struct sockaddr *)&storage, (socklen_t)len, host,
        sizeof(host), service, sizeof(service), flags);
    *errnum = errno;
    if (err != 0) { return err; }
    answer_add_text(host);
    answer_add_text(service);
    return t_answer.failed ? EAI_MEMORY : 0;
}

/* Leaves a host entry behind: its family, name, number of aliases, aliases,
 * and addresses. */
static int32_t answer_host(const struct hostent *host, int h_err) {
    if (host == NULL) { return h_err; }
    int aliases = 0;
    while (host->h_aliases != NULL && host->h_aliases[aliases] != NULL) {
        aliases++;
    }
    answer_add_int(host->h_addrtype);
    answer_add_text(host->h_name);
    answer_add_int(aliases);
    for (int i = 0; i < aliases; i++) { answer_add_text(host->h_aliases[i]); }
    for (char **at = host->h_addr_list; *at != NULL; at++) {
        answer_add_item(*at, (size_t)host->h_length);
    }
    return t_answer.failed ? NO_RECOVERY : 0;
}

/* The next two return 0 or an h_errno number. */
int32_t bp_so_host_by_name(const uint8_t *name, size_t len) {
    struct hostent entry, *found = NULL;
    char buf[16384];
    int h_err = 0;
    answer_drop();
    (void)gethostbyname_r(c_text(name, len), &entry, buf, sizeof(buf) - 1,
        &found, &h_err);
    return answer_host(found, h_err);
}

int32_t bp_so_host_by_address(const uint8_t *address, size_t len,
    int32_t family) {
    struct hostent entry, *found = NULL;
    _Alignas(8) char buf[16384];
    int h_err = 0;
    answer_drop();
    (void)gethostbyaddr_r(address, (socklen_t)len, family, &entry, buf,
        sizeof(buf) - 1, &found, &h_err);
    return answer_host(found, h_err);
}

int32_t bp_so_gai_text(int32_t err, uint8_t *out, size_t cap) {
    return copy_text(gai_strerror(err), out, cap);
}

int32_t bp_so_host_error_text(int32_t err, uint8_t *out, size_t cap) {
    return copy_text(hstrerror(err), out, cap);
}

/* ---- services and protocols ---------------------------------------------- */

/* Each returns -1 if there is no such entry. */
int32_t bp_so_service_port(const uint8_t *name, size_t name_len,
    const uint8_t *protocol, size_t protocol_len) {
    struct servent entry, *found = NULL;
    char buf[4096];
    (void)getservbyname_r(c_text(name, name_len),
        c_text(protocol, protocol_len), &entry, buf, sizeof(buf), &found);
    return found != NULL ? ntohs((uint16_t)found->s_port) : -1;
}

int32_t bp_so_service_name(int32_t port, const uint8_t *protocol,
    size_t protocol_len, uint8_t *out, size_t cap) {
    struct servent entry, *found = NULL;
    char buf[4096];
    (void)getservbyport_r(htons((uint16_t)port),
        c_text(protocol, protocol_len), &entry, buf, sizeof(buf), &found);
    return found != NULL ? copy_text(found->s_name, out, cap) : -1;
}

int32_t bp_so_protocol(const uint8_t *name, size_t len) {
    struct protoent entry, *found = NULL;
    char buf[4096];
    (void)getprotobyname_r(c_text(name, len), &entry, buf, sizeof(buf),
        &found);
    return found != NULL ? found->p_proto : -1;
}

/* ---- numeric addresses --------------------------------------------------- */

/* Whether `text` is an address in one of the forms of inet_aton. */
int32_t bp_so_aton(const uint8_t *text, size_t len, uint8_t *out,
    size_t cap) {
    struct in_addr address;
    if (len == 0 || cap < sizeof(address)) { return 0; }
    if (!inet_aton((const char *)text, &address)) { return 0; }
    memcpy(out, &address, sizeof(address));
    return 1;
}

/* Returns 1, 0 for text that is no address, or -1 with errno set. */
int32_t bp_so_pton(int32_t family, const uint8_t *text, size_t len,
    uint8_t *out, size_t cap) {
    uint8_t address[sizeof(struct in6_addr)] = { 0 };
    if (len == 0 || cap < sizeof(address)) { return 0; }
    int res = inet_pton(family, (const char *)text, address);
    if (res == 1) { memcpy(out, address, sizeof(address)); }
    return res;
}

int32_t bp_so_ntop(int32_t family, const uint8_t *address, size_t len,
    uint8_t *out, size_t cap) {
    char text[INET6_ADDRSTRLEN];
    size_t need = family == AF_INET ? 4 : 16;
    if (len < need) {
        errno = EINVAL;
        return -1;
    }
    if (inet_ntop(family, address, text, sizeof(text)) == NULL) { return -1; }
    return copy_text(text, out, cap);
}

/* A Bluetooth device address, written highest byte first. Stores its bytes
 * lowest first. Returns 0 if the text is not one. */
int32_t bp_so_bdaddr(const uint8_t *text, size_t len, uint8_t *out,
    size_t cap) {
    unsigned b[6];
    char rest;
    if (len == 0 || cap < 6) { return 0; }
    int n = sscanf((const char *)text, "%X:%X:%X:%X:%X:%X%c", &b[5], &b[4],
        &b[3], &b[2], &b[1], &b[0], &rest);
    if (n != 6) { return 0; }
    for (int i = 0; i < 6; i++) {
        if (b[i] > 0xFF) { return 0; }
        out[i] = (uint8_t)b[i];
    }
    return 1;
}

/* ---- network interfaces -------------------------------------------------- */

/* Leaves the index and name of each interface behind. */
int32_t bp_so_interfaces(void) {
    answer_drop();
    struct if_nameindex *all = if_nameindex();
    if (all == NULL) { return -1; }
    for (struct if_nameindex *at = all; at->if_index != 0; at++) {
        answer_add_int((int32_t)at->if_index);
        answer_add_text(at->if_name);
    }
    if_freenameindex(all);
    if (t_answer.failed) {
        errno = ENOMEM;
        return -1;
    }
    return 0;
}

/* The index of an interface, or 0. */
uint32_t bp_so_interface_index(const uint8_t *name, size_t len) {
    return len > 0 ? if_nametoindex((const char *)name) : 0;
}

int32_t bp_so_interface_name(uint32_t index, uint8_t *out, size_t cap) {
    char name[IF_NAMESIZE + 1] = { 0 };
    if (if_indextoname(index, name) == NULL) { return -1; }
    return copy_text(name, out, cap);
}

/* The same through a socket, whose network namespace need not be ours. */
int32_t bp_so_socket_interface_index(int32_t fd, const uint8_t *name,
    size_t len) {
    struct ifreq request = { 0 };
    size_t most = sizeof(request.ifr_name) - 1;
    if (len > 0) { memcpy(request.ifr_name, name, len < most ? len : most); }
    if (ioctl(fd, SIOCGIFINDEX, &request) < 0) { return -1; }
    return request.ifr_ifindex;
}

/* The name of an interface, or nothing if it is unknown. */
int32_t bp_so_socket_interface_name(int32_t fd, int32_t index, uint8_t *out,
    size_t cap) {
    struct ifreq request = { 0 };
    request.ifr_ifindex = index;
    if (ioctl(fd, SIOCGIFNAME, &request) != 0) { return 0; }
    request.ifr_name[sizeof(request.ifr_name) - 1] = '\0';
    return copy_text(request.ifr_name, out, cap);
}
