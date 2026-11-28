// A1 smoke test: links against XEQM's libwallet_merged.a and creates a mainnet wallet
// offline (no daemon needed), then checks the address format.
// Usage: a1_smoke <empty-dir>
#include "wallet2_api.h"

#include <cstdio>
#include <filesystem>
#include <sstream>
#include <string>

int main(int argc, char** argv) {
    if (argc < 2) {
        std::fprintf(stderr, "usage: %s <empty-dir>\n", argv[0]);
        return 2;
    }
    std::filesystem::create_directories(argv[1]);
    const std::string path = std::string(argv[1]) + "/a1_smoke_wallet";

    Wallet::WalletManagerFactory::setLogLevel(Wallet::WalletManagerFactory::LogLevel_Silent);
    Wallet::WalletManagerBase* wm = Wallet::WalletManagerFactory::getWalletManager();
    if (!wm) {
        std::fprintf(stderr, "FAIL: getWalletManager returned null\n");
        return 1;
    }

    Wallet::Wallet* w = wm->createWallet(path, "a1-test", "English", Wallet::MAINNET);
    if (!w) {
        std::fprintf(stderr, "FAIL: createWallet returned null\n");
        return 1;
    }
    auto [code, err] = w->status();
    if (code != 0) {
        std::fprintf(stderr, "FAIL: createWallet status %d: %s\n", code, err.c_str());
        return 1;
    }

    const std::string addr = w->address(0, 0);
    std::istringstream seed(w->seed());
    int words = 0;
    for (std::string s; seed >> s;) ++words;

    std::printf("address: %s\n", addr.c_str());
    std::printf("address length: %zu\n", addr.size());
    std::printf("seed words: %d\n", words);

    bool ok = addr.rfind("XEQ", 0) == 0 && addr.size() == 98 && words == 25;
    wm->closeWallet(w, false);
    std::printf(ok ? "A1 SMOKE TEST: PASS\n" : "A1 SMOKE TEST: FAIL (expected XEQ..., 98 chars, 25 words)\n");
    return ok ? 0 : 1;
}
