#include "md5.h"

#include <array>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string_view>

namespace {

class Fixture {
public:
    bool create() {
        if (!mkdtemp(directory)) {
            return false;
        }
        created = true;
        const std::filesystem::path root(directory);
        std::ofstream output(root / "file", std::ios::binary);
        output << "abc";
        output.close();
        return output && symlink("file", (root / "file-link").c_str()) == 0 &&
               mkfifo((root / "fifo").c_str(), 0600) == 0 &&
               symlink("fifo", (root / "fifo-link").c_str()) == 0;
    }

    ~Fixture() {
        if (created) {
            std::error_code error;
            std::filesystem::remove_all(directory, error);
        }
    }

    char directory[sizeof("file-wait-XXXXXX")] = "file-wait-XXXXXX";
    bool created = false;
};

bool rejected(const std::filesystem::path &path) {
    std::array<char, MD5_STR_LEN + 1> digest;
    digest.fill('x');
    const auto before = digest;
    return md::Compute_file_md5(path.c_str(), digest.data()) == -1 && digest == before;
}

} // namespace

int main() {
    Fixture fixture;
    if (!fixture.create()) {
        return 1;
    }
    const std::filesystem::path root(fixture.directory);
    std::array<char, MD5_STR_LEN + 1> digest{};
    std::array<char, MD5_STR_LEN + 1> linked{};
    if (md::Compute_file_md5((root / "file").c_str(), digest.data()) != 0 ||
        md::Compute_file_md5((root / "file-link").c_str(), linked.data()) != 0 ||
        digest != linked || std::string_view(digest.data(), MD5_STR_LEN) !=
                               "900150983cd24fb0d6963f7d28e17f72" || digest.back() != '\0') {
        return 2;
    }
    if (!rejected(root)) {
        return 3;
    }
    std::fputs("checking FIFO link without a writer\n", stderr);
    if (!rejected(root / "fifo-link") || !rejected(root / "fifo")) {
        return 4;
    }
    std::puts("PASS file_wait");
    return 0;
}
