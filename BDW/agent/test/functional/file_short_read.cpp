#include "md5.h"

#include <array>
#include <cerrno>
#include <cstdio>
#include <string_view>

namespace {
enum class Mode { Normal, Short, Interrupted, Error };
Mode mode = Mode::Normal;
int calls = 0;

bool checkFile(const char *path, Mode next) {
    mode = next;
    calls = 0;
    std::array<char, MD5_STR_LEN + 1> digest;
    digest.fill('x');
    const auto untouched = digest;
    const int result = md::Compute_file_md5(path, digest.data());
    mode = Mode::Normal;
    if (next == Mode::Error)
        return result == -1 && digest == untouched && calls == 2;
    return result == 0 && calls >= 3 && digest[MD5_STR_LEN] == '\0' &&
           std::string_view(digest.data(), MD5_STR_LEN) == "900150983cd24fb0d6963f7d28e17f72";
}
}

extern "C" ssize_t __real_read(int, void *, size_t);
extern "C" ssize_t __wrap_read(int fd, void *buf, size_t size) {
    if (mode == Mode::Normal || size != READ_DATA_SIZE) return __real_read(fd, buf, size);
    ++calls;
    if (calls == 1) return __real_read(fd, buf, 1);
    if (calls == 2 && (mode == Mode::Interrupted || mode == Mode::Error)) {
        errno = mode == Mode::Interrupted ? EINTR : EIO;
        return -1;
    }
    return __real_read(fd, buf, size);
}

int main() {
    char path[] = "file-short-read-XXXXXX";
    const int fd = mkstemp(path);
    if (fd < 0) return 1;
    const bool written = write(fd, "abc", 3) == 3;
    const bool closed = close(fd) == 0;
    const bool shortRead = checkFile(path, Mode::Short);
    const bool interrupted = checkFile(path, Mode::Interrupted);
    const bool error = checkFile(path, Mode::Error);
    if (unlink(path) != 0 || !closed || !written) return 2;
    if (!shortRead) std::puts("FAIL short-read");
    if (!interrupted) std::puts("FAIL short-then-interrupted");
    if (!error) std::puts("FAIL short-then-error");
    if (!shortRead || !interrupted || !error) return 3;
    std::puts("PASS short-read");
    return 0;
}
