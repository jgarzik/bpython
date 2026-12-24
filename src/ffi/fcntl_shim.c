#include <errno.h>
#include <fcntl.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <sys/file.h>
#include <sys/ioctl.h>
#include <unistd.h>

int64_t bp_lseek(int32_t fd, int64_t offset, int32_t whence) {
    return (int64_t)lseek((int)fd, (off_t)offset, (int)whence);
}

int32_t bp_fcntl_int(int32_t fd, int32_t cmd, int32_t arg) {
    return (int32_t)fcntl((int)fd, (int)cmd, (int)arg);
}

int32_t bp_fcntl_buf(int32_t fd, int32_t cmd, uint8_t *buf, size_t len) {
    _Alignas(8) uint8_t tmp[1024];
    if (len > sizeof(tmp)) {
        errno = EINVAL;
        return -1;
    }
    memset(tmp, 0, sizeof(tmp));
    if (len > 0 && buf != NULL) {
        memcpy(tmp, buf, len);
    }
    int r = fcntl((int)fd, (int)cmd, tmp);
    if (r >= 0 && len > 0 && buf != NULL) {
        memcpy(buf, tmp, len);
    }
    return (int32_t)r;
}

int32_t bp_ioctl_int(int32_t fd, uint64_t req, int32_t arg) {
    return (int32_t)ioctl((int)fd, (unsigned long)req, (int)arg);
}

int32_t bp_ioctl_buf(int32_t fd, uint64_t req, uint8_t *buf, size_t len) {
    uint8_t empty[1] = {0};
    void *ptr = (len > 0 && buf != NULL) ? (void *)buf : (void *)empty;
    return (int32_t)ioctl((int)fd, (unsigned long)req, ptr);
}

int32_t bp_flock(int32_t fd, int32_t op) {
    return (int32_t)flock((int)fd, (int)op);
}

int32_t bp_lockf(int32_t fd, int32_t fcmd, int32_t ltype, int32_t whence,
                 int64_t start, int64_t len) {
    struct flock fl;
    memset(&fl, 0, sizeof(fl));
    fl.l_type = (short)ltype;
    fl.l_whence = (short)whence;
    fl.l_start = (off_t)start;
    fl.l_len = (off_t)len;
    return (int32_t)fcntl((int)fd, (int)fcmd, &fl);
}
