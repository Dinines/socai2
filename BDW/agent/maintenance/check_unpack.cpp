#include "unpack.h"
#include <cassert>
#include <cstdio>
#include <filesystem>
#include <fstream>

namespace fs = std::filesystem;
using namespace bdw_update;

namespace {
template<class F> void reject(F run) {
    try { run(); } catch (const std::exception&) { return; }
    assert(false);
}

std::string digest(const std::string& bytes) {
    unsigned char out[32];
    unsigned int length;
    assert(EVP_Digest(bytes.data(), bytes.size(), out, &length, EVP_sha256(), nullptr) == 1);
    return detail::encodeHex(out, length);
}

std::string entry(const std::string& name, const std::string& data, char type = '0') {
    char header[512]{};
    std::memcpy(header, name.data(), name.size());
    std::snprintf(header+100, 8, "%07o", 0755);
    std::snprintf(header+108, 8, "%07o", 0);
    std::snprintf(header+116, 8, "%07o", 0);
    std::snprintf(header+124, 12, "%011zo", data.size());
    std::snprintf(header+136, 12, "%011o", 0);
    std::memset(header+148, ' ', 8);
    header[156] = type;
    if (type != '0') std::memcpy(header+157, "bdw_client", 10);
    std::memcpy(header+257, "ustar\0" "00", 8);
    unsigned int sum = 0;
    for (unsigned char c : header) sum += c;
    std::snprintf(header+148, 7, "%06o", sum);
    return std::string(header, sizeof(header)) + data + std::string((512-data.size()%512)%512, '\0');
}
} // namespace

int main(int argc, char** argv) {
    Json ids={{"bdw_sch","scheduler1"},{"bdw_client","collector1"}};
    detail::checkInstances(ids);
    reject([&]{auto bad=ids;bad.erase("bdw_sch");detail::checkInstances(bad);});
    reject([&]{auto bad=ids;bad["bdw_daemon"]="other";detail::checkInstances(bad);});
    reject([&]{auto bad=ids;bad["bdw_sch"]="collector1";detail::checkInstances(bad);});
    char buffer[] = "unpack-test.XXXXXX";
    assert(mkdtemp(buffer));
    const auto root = fs::absolute(buffer);
    const auto archive = root / "test.tar";
    const auto destination = root / "release";
    const auto end = detail::unixSeconds()+120;
    const std::string first(65537, 'a');
    const auto head = entry("bdw_client", first) + entry("bdw_sch", "scheduler");
    const auto tail = entry("bdw_shell", "shell");
    const std::string padding(1024, '\0');
    auto valid = head + tail + padding;
    valid.resize(((valid.size()+10239)/10240)*10240, '\0');
    auto prepare = [&](const std::string& bytes) {
        std::ofstream(archive, std::ios::binary) << bytes;
        Json manifest = {{"expires_at",end}, {"size",bytes.size()}, {"sha256",digest(bytes)},
            {"components",{{"bdw_client",digest(first)},
                           {"bdw_sch",digest("scheduler")}, {"bdw_shell",digest("shell")}}}};
        return VerifiedPackage{manifest, end};
    };
    auto deny = [&](const VerifiedPackage& package) {
        reject([&]{ unpackRelease(archive, destination, package); });
        assert(!fs::exists(destination));
        assert(std::distance(fs::directory_iterator(root), fs::directory_iterator()) == 1);
    };
    for (const auto& last : {entry("../bdw_shell", "shell"), entry("bdw_client", "shell"),
                             entry("bdw_shell", "shell", '1'), entry("bdw_shell", "shell", '2'),
                             entry("bdw_shell", "wrong"), entry("bdw_daemon", "daemon"),
                             std::string(), tail + tail})
        deny(prepare(head + last + padding));
    // No format inference, no mixed contents, no partial replacement of base.
    auto pair = prepare(head + padding);
    pair.manifest["components"].erase("bdw_shell");
    deny(pair);
    pair.manifest["bundle_format"]="unexpected";
    deny(pair);
    pair.manifest["bundle_format"]="workers-v2";
    assert(verifyReleaseSet(pair.manifest) && !verifyReleaseSet(pair.manifest,true));
    unpackRelease(archive, destination, pair);
    for (auto name: managedNames) {
        assert(fileSha256(destination/name)==pair.manifest.at("components").at(name));
        assert(fs::remove(destination/name));
    }
    assert(fs::remove(destination));
    auto mixed=prepare(valid);
    mixed.manifest["bundle_format"]="workers-v2";
    deny(mixed);
    mixed.manifest["components"].erase("bdw_shell");
    deny(mixed);
    auto damaged = valid;
    damaged[148] ^= 1;
    deny(prepare(damaged));
    deny(prepare(head + tail));
    deny(prepare(valid + std::string(512,'x')));
    auto invalid = prepare(valid);
    invalid.manifest["components"]["bdw_daemon"]=digest("daemon");
    deny(invalid);
    invalid = prepare(valid);
    invalid.manifest["sha256"] = std::string(64,'0');
    deny(invalid);
    invalid = prepare(valid);
    invalid.until = detail::unixSeconds();
    deny(invalid);
    auto package = prepare(valid);
    const auto link = root/"link";
    fs::create_symlink(archive, link);
    reject([&]{ fileSha256(link); });
    reject([&]{ unpackRelease(link, destination, package); });
    fs::remove(link);
    fs::create_directory_symlink(root, link);
    reject([&]{ fileSha256(link/"test.tar"); });
    reject([&]{ unpackRelease(archive, link/"release", package); });
    fs::remove(link);
    assert(fs::create_directory(destination));
    reject([&]{ unpackRelease(archive, destination, package); });
    assert(fs::is_empty(destination) && fs::remove(destination));
    // Python versions differ in the encoding of unused device fields. Verify
    // the supplied USTAR archive against its own digest and the same members.
    fs::path source = archive;
    if (argc == 2) {
        source = argv[1];
        package.manifest["sha256"] = fileSha256(source);
        package.manifest["size"] = fs::file_size(source);
    }
    unpackRelease(source, destination, package);
    reject([&]{ unpackRelease(source, destination, package); });
    for (const auto* name : releaseNames) {
        const auto path = destination/name;
        struct stat st{};
        assert(lstat(path.c_str(), &st)==0 && S_ISREG(st.st_mode) && (st.st_mode&07777)==0500);
        assert(fileSha256(path)==package.manifest.at("components").at(name));
        assert(fs::remove(path));
    }
    assert(fs::remove(destination) && fs::remove(archive) && fs::remove(root));
}
