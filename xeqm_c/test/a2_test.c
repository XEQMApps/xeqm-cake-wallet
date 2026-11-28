/* A2 test: exercises libxeqm_wallet2_api_c.so through its C API only (as Dart FFI will).
 * Offline: create, store, reopen, restore from seed, validate addresses, placeholder daemon.
 * Usage: a2_test <empty-dir> */
#include "xeqm_wallet2_api_c.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int failures = 0;
#define CHECK(cond, ...)                                     \
    do {                                                     \
        if (cond) { printf("  ok   "); }                    \
        else { printf("  FAIL "); failures++; }              \
        printf(__VA_ARGS__); printf("\n");                   \
    } while (0)

static char* take(const char* s) { /* copy into a plain buffer, free the library string */
    char* out = strdup(s ? s : "");
    XEQM_free((void*)s);
    return out;
}

static int count_words(const char* s) {
    int n = 0, in = 0;
    for (; *s; s++) {
        if (*s == ' ') in = 0;
        else if (!in) { in = 1; n++; }
    }
    return n;
}

int main(int argc, char** argv) {
    if (argc < 2) { fprintf(stderr, "usage: %s <empty-dir>\n", argv[0]); return 2; }
    char p1[1024], p2[1024];
    snprintf(p1, sizeof p1, "%s/wallet_a", argv[1]);
    snprintf(p2, sizeof p2, "%s/wallet_restored", argv[1]);

    char* ver = take(XEQM_version());
    printf("library: %s\n", ver);
    free(ver);

    XEQM_WalletManagerFactory_setLogLevel(-1);
    void* wm = XEQM_WalletManagerFactory_getWalletManager();
    CHECK(wm != NULL, "getWalletManager");

    /* 1. create */
    void* w = XEQM_WalletManager_createWallet(wm, p1, "pw", "English", 0);
    CHECK(w && XEQM_Wallet_status(w) == 0, "createWallet (mainnet)");
    char* addr = take(XEQM_Wallet_address(w, 0, 0));
    char* seed = take(XEQM_Wallet_seed(w));
    printf("  address: %s\n", addr);
    CHECK(strncmp(addr, "XEQ", 3) == 0 && strlen(addr) == 98, "address starts XEQ, 98 chars");
    CHECK(count_words(seed) == 25, "seed has 25 words");
    CHECK(XEQM_Wallet_addressValid(addr, 0), "addressValid(own address, mainnet)");
    CHECK(!XEQM_Wallet_addressValid("4BadMoneroStyleAddress", 0), "addressValid rejects garbage");

    /* integrated address */
    char* pid = take(XEQM_Wallet_genPaymentId());
    char* integ = take(XEQM_Wallet_integratedAddress(w, pid));
    CHECK(strlen(integ) == 109 && XEQM_Wallet_addressValid(integ, 0), "integrated address 109 chars, valid");

    /* subaddresses */
    XEQM_Wallet_addSubaddress(w, 0, "test sub");
    CHECK(XEQM_Wallet_numSubaddresses(w, 0) == 2, "addSubaddress -> 2 subaddresses");
    char* label = take(XEQM_Wallet_getSubaddressLabel(w, 0, 1));
    CHECK(strcmp(label, "test sub") == 0, "subaddress label round-trip");

    /* amounts */
    CHECK(XEQM_Wallet_amountFromString("1.5") == 1500000000ULL, "amountFromString(1.5) = 1.5e9 (9 decimals)");
    char* disp = take(XEQM_Wallet_displayAmount(1500000000ULL));
    printf("  displayAmount(1500000000) = %s\n", disp);

    /* listener install + placeholder daemon (no node running: must fail gracefully) */
    void* lis = XEQM_cw_getWalletListener(w);
    CHECK(lis != NULL && XEQM_cw_getWalletListener(w) == lis, "listener installed once per wallet");
    XEQM_Wallet_init(w, "127.0.0.1:9231", 0, "", "", false);
    CHECK(XEQM_Wallet_connected(w) == 0, "placeholder daemon 127.0.0.1:9231 reports disconnected");

    CHECK(XEQM_Wallet_store(w, ""), "store");
    CHECK(XEQM_WalletManager_closeWallet(wm, w, true), "closeWallet (also frees listener)");

    /* 2. reopen */
    CHECK(XEQM_WalletManager_walletExists(wm, p1), "walletExists");
    w = XEQM_WalletManager_openWallet(wm, p1, "pw", 0);
    CHECK(w && XEQM_Wallet_status(w) == 0, "openWallet");
    char* addr2 = take(XEQM_Wallet_address(w, 0, 0));
    CHECK(strcmp(addr, addr2) == 0, "reopened wallet has same address");
    XEQM_WalletManager_closeWallet(wm, w, false);

    void* bad = XEQM_WalletManager_openWallet(wm, p1, "wrong-password", 0);
    CHECK(bad == NULL || XEQM_Wallet_status(bad) != 0, "wrong password rejected");
    if (bad) XEQM_WalletManager_closeWallet(wm, bad, false);

    /* 3. restore from seed */
    void* r = XEQM_WalletManager_recoveryWallet(wm, p2, "pw2", seed, 0, 0, 1, "");
    CHECK(r && XEQM_Wallet_status(r) == 0, "recoveryWallet from 25-word seed");
    char* addr3 = take(XEQM_Wallet_address(r, 0, 0));
    CHECK(strcmp(addr, addr3) == 0, "restored wallet has same address");
    XEQM_WalletManager_closeWallet(wm, r, false);

    free(addr); free(seed); free(pid); free(integ); free(label); free(disp); free(addr2); free(addr3);
    printf(failures ? "A2 TEST: FAIL (%d)\n" : "A2 TEST: PASS\n", failures);
    return failures ? 1 : 0;
}
