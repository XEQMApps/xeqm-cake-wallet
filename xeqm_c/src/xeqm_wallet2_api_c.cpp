// xeqm_wallet2_api_c.cpp: implementation of xeqm_wallet2_api_c.h on top of XEQM's
// wallet2_api.h (namespace Wallet). See the header for conventions.
#include "xeqm_wallet2_api_c.h"

#include "wallet2_api.h"

#include <atomic>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <vector>

namespace W = Wallet;

namespace {

thread_local std::string g_last_exception;

// malloc'ed copy of a std::string; released by XEQM_free.
char* dup(const std::string& s) {
    char* p = static_cast<char*>(std::malloc(s.size() + 1));
    if (!p) return nullptr;
    std::memcpy(p, s.c_str(), s.size() + 1);
    return p;
}

std::string str(const char* s) { return s ? std::string(s) : std::string(); }

std::vector<std::string> split(const char* list, const char* separator) {
    std::vector<std::string> out;
    std::string s = str(list), sep = str(separator);
    if (s.empty()) return out;
    if (sep.empty()) { out.push_back(s); return out; }
    size_t start = 0, pos;
    while ((pos = s.find(sep, start)) != std::string::npos) {
        out.push_back(s.substr(start, pos - start));
        start = pos + sep.size();
    }
    out.push_back(s.substr(start));
    return out;
}

template <typename Container>
std::string join(const Container& items, const char* separator) {
    std::ostringstream os;
    bool first = true;
    for (const auto& item : items) {
        if (!first) os << str(separator);
        os << item;
        first = false;
    }
    return os.str();
}

std::set<uint32_t> parse_indices(const char* list, const char* separator) {
    std::set<uint32_t> out;
    for (const auto& s : split(list, separator))
        if (!s.empty()) out.insert(static_cast<uint32_t>(std::stoul(s)));
    return out;
}

W::NetworkType net(int nettype) { return static_cast<W::NetworkType>(nettype); }
W::WalletManagerBase* wm_(void* p) { return static_cast<W::WalletManagerBase*>(p); }
W::Wallet* w_(void* p) { return static_cast<W::Wallet*>(p); }
W::PendingTransaction* ptx_(void* p) { return static_cast<W::PendingTransaction*>(p); }
W::TransactionHistory* hist_(void* p) { return static_cast<W::TransactionHistory*>(p); }
W::TransactionInfo* txi_(void* p) { return static_cast<W::TransactionInfo*>(p); }
W::Subaddress* sub_(void* p) { return static_cast<W::Subaddress*>(p); }
W::SubaddressRow* subrow_(void* p) { return static_cast<W::SubaddressRow*>(p); }
W::SubaddressAccount* acc_(void* p) { return static_cast<W::SubaddressAccount*>(p); }
W::SubaddressAccountRow* accrow_(void* p) { return static_cast<W::SubaddressAccountRow*>(p); }

void record(const char* fn, const char* what) {
    g_last_exception = std::string(fn) + ": " + what;
    std::cerr << "[xeqm_c] exception in " << g_last_exception << std::endl;
}

// Listener polled by Cake's Dart code. Callbacks arrive on the wallet's refresh thread.
struct CwWalletListener : W::WalletListener {
    std::atomic<uint64_t> height{0};
    std::atomic<bool> need_to_refresh{false};
    std::atomic<bool> new_transaction{false};

    void moneySpent(const std::string&, uint64_t) override { new_transaction = true; }
    void moneyReceived(const std::string&, uint64_t) override { new_transaction = true; }
    void unconfirmedMoneyReceived(const std::string&, uint64_t) override { new_transaction = true; }
    void newBlock(uint64_t h) override { height = h; }
    void updated() override { new_transaction = true; }
    void refreshed() override { need_to_refresh = true; }
};

std::mutex g_listeners_mutex;
std::map<void*, CwWalletListener*> g_listeners;  // wallet -> listener we installed

}  // namespace

// Wraps a function body: exceptions never cross into Dart.
#define XEQM_TRY try {
#define XEQM_CATCH(fallback)                                   \
    }                                                          \
    catch (const std::exception& e) {                          \
        record(__func__, e.what());                            \
        return fallback;                                       \
    }                                                          \
    catch (...) {                                              \
        record(__func__, "unknown exception");                 \
        return fallback;                                       \
    }
#define XEQM_CATCH_VOID                                        \
    }                                                          \
    catch (const std::exception& e) {                          \
        record(__func__, e.what());                            \
    }                                                          \
    catch (...) {                                              \
        record(__func__, "unknown exception");                 \
    }
#define XEQM_STR(expr) XEQM_TRY return dup(expr); XEQM_CATCH(dup(""))

extern "C" {

// ---- library -------------------------------------------------------------------------------
const char* XEQM_version(void) { return dup("xeqm_c 1"); }
const char* XEQM_lastException(void) { return dup(g_last_exception); }
void XEQM_free(void* ptr) { std::free(ptr); }

// ---- WalletManager -------------------------------------------------------------------------
void* XEQM_WalletManagerFactory_getWalletManager(void) {
    XEQM_TRY return W::WalletManagerFactory::getWalletManager(); XEQM_CATCH(nullptr)
}
void XEQM_WalletManagerFactory_setLogLevel(int level) {
    XEQM_TRY W::WalletManagerFactory::setLogLevel(level); XEQM_CATCH_VOID
}
void XEQM_WalletManagerFactory_setLogCategories(const char* categories) {
    XEQM_TRY W::WalletManagerFactory::setLogCategories(str(categories)); XEQM_CATCH_VOID
}

void* XEQM_WalletManager_createWallet(void* wm, const char* path, const char* password,
                                      const char* language, int nettype) {
    XEQM_TRY
    return wm_(wm)->createWallet(str(path), str(password), str(language), net(nettype));
    XEQM_CATCH(nullptr)
}
void* XEQM_WalletManager_openWallet(void* wm, const char* path, const char* password, int nettype) {
    XEQM_TRY return wm_(wm)->openWallet(str(path), str(password), net(nettype)); XEQM_CATCH(nullptr)
}
void* XEQM_WalletManager_recoveryWallet(void* wm, const char* path, const char* password,
                                        const char* mnemonic, int nettype, uint64_t restoreHeight,
                                        uint64_t kdfRounds, const char* seedOffset) {
    XEQM_TRY
    return wm_(wm)->recoveryWallet(str(path), str(password), str(mnemonic), net(nettype),
                                   restoreHeight, kdfRounds, str(seedOffset));
    XEQM_CATCH(nullptr)
}
void* XEQM_WalletManager_createWalletFromKeys(void* wm, const char* path, const char* password,
                                              const char* language, int nettype,
                                              uint64_t restoreHeight, const char* address,
                                              const char* viewKey, const char* spendKey,
                                              uint64_t kdfRounds) {
    XEQM_TRY
    return wm_(wm)->createWalletFromKeys(str(path), str(password), str(language), net(nettype),
                                         restoreHeight, str(address), str(viewKey), str(spendKey),
                                         kdfRounds);
    XEQM_CATCH(nullptr)
}
bool XEQM_WalletManager_closeWallet(void* wm, void* wallet, bool store) {
    XEQM_TRY
    CwWalletListener* listener = nullptr;
    {
        std::lock_guard lock{g_listeners_mutex};
        auto it = g_listeners.find(wallet);
        if (it != g_listeners.end()) { listener = it->second; g_listeners.erase(it); }
    }
    if (listener) w_(wallet)->setListener(nullptr);
    bool ok = wm_(wm)->closeWallet(w_(wallet), store);  // deletes the wallet object
    delete listener;
    return ok;
    XEQM_CATCH(false)
}
bool XEQM_WalletManager_walletExists(void* wm, const char* path) {
    XEQM_TRY return wm_(wm)->walletExists(str(path)); XEQM_CATCH(false)
}
bool XEQM_WalletManager_verifyWalletPassword(void* wm, const char* keysFileName,
                                             const char* password, bool noSpendKey,
                                             uint64_t kdfRounds) {
    XEQM_TRY
    return wm_(wm)->verifyWalletPassword(str(keysFileName), str(password), noSpendKey, kdfRounds);
    XEQM_CATCH(false)
}
const char* XEQM_WalletManager_findWallets(void* wm, const char* path, const char* separator) {
    XEQM_STR(join(wm_(wm)->findWallets(str(path)), separator))
}
const char* XEQM_WalletManager_errorString(void* wm) { XEQM_STR(wm_(wm)->errorString()) }
void XEQM_WalletManager_setDaemonAddress(void* wm, const char* address) {
    XEQM_TRY wm_(wm)->setDaemonAddress(str(address)); XEQM_CATCH_VOID
}
bool XEQM_WalletManager_connected(void* wm) { XEQM_TRY return wm_(wm)->connected(); XEQM_CATCH(false) }
uint64_t XEQM_WalletManager_blockchainHeight(void* wm) {
    XEQM_TRY return wm_(wm)->blockchainHeight(); XEQM_CATCH(0)
}
uint64_t XEQM_WalletManager_blockchainTargetHeight(void* wm) {
    XEQM_TRY return wm_(wm)->blockchainTargetHeight(); XEQM_CATCH(0)
}
uint64_t XEQM_WalletManager_blockTarget(void* wm) { XEQM_TRY return wm_(wm)->blockTarget(); XEQM_CATCH(0) }

// ---- Wallet: status, seed, keys, addresses -------------------------------------------------
int XEQM_Wallet_status(void* wallet) { XEQM_TRY return w_(wallet)->status().first; XEQM_CATCH(W::Wallet::Status_Critical) }
const char* XEQM_Wallet_errorString(void* wallet) { XEQM_STR(w_(wallet)->status().second) }
const char* XEQM_Wallet_seed(void* wallet) { XEQM_STR(w_(wallet)->seed()) }
const char* XEQM_Wallet_getSeedLanguage(void* wallet) { XEQM_STR(w_(wallet)->getSeedLanguage()) }
void XEQM_Wallet_setSeedLanguage(void* wallet, const char* language) {
    XEQM_TRY w_(wallet)->setSeedLanguage(str(language)); XEQM_CATCH_VOID
}
bool XEQM_Wallet_setPassword(void* wallet, const char* password) {
    XEQM_TRY return w_(wallet)->setPassword(str(password)); XEQM_CATCH(false)
}
const char* XEQM_Wallet_address(void* wallet, uint32_t accountIndex, uint32_t addressIndex) {
    XEQM_STR(w_(wallet)->address(accountIndex, addressIndex))
}
const char* XEQM_Wallet_integratedAddress(void* wallet, const char* paymentId) {
    XEQM_STR(w_(wallet)->integratedAddress(str(paymentId)))
}
const char* XEQM_Wallet_path(void* wallet) { XEQM_STR(w_(wallet)->path()) }
int XEQM_Wallet_nettype(void* wallet) { XEQM_TRY return w_(wallet)->nettype(); XEQM_CATCH(0) }
const char* XEQM_Wallet_secretViewKey(void* wallet) { XEQM_STR(w_(wallet)->secretViewKey()) }
const char* XEQM_Wallet_publicViewKey(void* wallet) { XEQM_STR(w_(wallet)->publicViewKey()) }
const char* XEQM_Wallet_secretSpendKey(void* wallet) { XEQM_STR(w_(wallet)->secretSpendKey()) }
const char* XEQM_Wallet_publicSpendKey(void* wallet) { XEQM_STR(w_(wallet)->publicSpendKey()) }
bool XEQM_Wallet_watchOnly(void* wallet) { XEQM_TRY return w_(wallet)->watchOnly(); XEQM_CATCH(false) }
bool XEQM_Wallet_store(void* wallet, const char* path) {
    XEQM_TRY return w_(wallet)->store(str(path)); XEQM_CATCH(false)
}
const char* XEQM_Wallet_filename(void* wallet) { XEQM_STR(w_(wallet)->filename()) }
const char* XEQM_Wallet_keysFilename(void* wallet) { XEQM_STR(w_(wallet)->keysFilename()) }

// ---- Wallet: daemon connection and sync ----------------------------------------------------
bool XEQM_Wallet_init(void* wallet, const char* daemonAddress, uint64_t upperTransactionSizeLimit,
                      const char* daemonUsername, const char* daemonPassword, bool useSsl) {
    XEQM_TRY
    return w_(wallet)->init(str(daemonAddress), upperTransactionSizeLimit, str(daemonUsername),
                            str(daemonPassword), useSsl);
    XEQM_CATCH(false)
}
bool XEQM_Wallet_connectToDaemon(void* wallet) {
    XEQM_TRY return w_(wallet)->connectToDaemon(); XEQM_CATCH(false)
}
int XEQM_Wallet_connected(void* wallet) {
    XEQM_TRY return w_(wallet)->connected(); XEQM_CATCH(W::Wallet::ConnectionStatus_Disconnected)
}
void XEQM_Wallet_setTrustedDaemon(void* wallet, bool trusted) {
    XEQM_TRY w_(wallet)->setTrustedDaemon(trusted); XEQM_CATCH_VOID
}
bool XEQM_Wallet_trustedDaemon(void* wallet) { XEQM_TRY return w_(wallet)->trustedDaemon(); XEQM_CATCH(false) }
void XEQM_Wallet_setDaemonSslAllowAnyCert(void* wallet, bool allow) {
    XEQM_TRY w_(wallet)->setDaemonSslAllowAnyCert(allow); XEQM_CATCH_VOID
}
void XEQM_Wallet_setRefreshFromBlockHeight(void* wallet, uint64_t height) {
    XEQM_TRY w_(wallet)->setRefreshFromBlockHeight(height); XEQM_CATCH_VOID
}
uint64_t XEQM_Wallet_getRefreshFromBlockHeight(void* wallet) {
    XEQM_TRY return w_(wallet)->getRefreshFromBlockHeight(); XEQM_CATCH(0)
}
void XEQM_Wallet_setRecoveringFromSeed(void* wallet, bool recovering) {
    XEQM_TRY w_(wallet)->setRecoveringFromSeed(recovering); XEQM_CATCH_VOID
}
void XEQM_Wallet_setSubaddressLookahead(void* wallet, uint32_t major, uint32_t minor) {
    XEQM_TRY w_(wallet)->setSubaddressLookahead(major, minor); XEQM_CATCH_VOID
}
uint64_t XEQM_Wallet_blockChainHeight(void* wallet) { XEQM_TRY return w_(wallet)->blockChainHeight(); XEQM_CATCH(0) }
uint64_t XEQM_Wallet_approximateBlockChainHeight(void* wallet) {
    XEQM_TRY return w_(wallet)->approximateBlockChainHeight(); XEQM_CATCH(0)
}
uint64_t XEQM_Wallet_estimateBlockChainHeight(void* wallet) {
    XEQM_TRY return w_(wallet)->estimateBlockChainHeight(); XEQM_CATCH(0)
}
uint64_t XEQM_Wallet_daemonBlockChainHeight(void* wallet) {
    XEQM_TRY return w_(wallet)->daemonBlockChainHeight(); XEQM_CATCH(0)
}
uint64_t XEQM_Wallet_daemonBlockChainTargetHeight(void* wallet) {
    XEQM_TRY return w_(wallet)->daemonBlockChainTargetHeight(); XEQM_CATCH(0)
}
bool XEQM_Wallet_synchronized(void* wallet) { XEQM_TRY return w_(wallet)->synchronized(); XEQM_CATCH(false) }
void XEQM_Wallet_startRefresh(void* wallet) { XEQM_TRY w_(wallet)->startRefresh(); XEQM_CATCH_VOID }
void XEQM_Wallet_pauseRefresh(void* wallet) { XEQM_TRY w_(wallet)->pauseRefresh(); XEQM_CATCH_VOID }
bool XEQM_Wallet_refresh(void* wallet) { XEQM_TRY return w_(wallet)->refresh(); XEQM_CATCH(false) }
void XEQM_Wallet_refreshAsync(void* wallet) { XEQM_TRY w_(wallet)->refreshAsync(); XEQM_CATCH_VOID }
bool XEQM_Wallet_isRefreshing(void* wallet, uint64_t maxWaitMs) {
    XEQM_TRY return w_(wallet)->isRefreshing(std::chrono::milliseconds{maxWaitMs}); XEQM_CATCH(false)
}
bool XEQM_Wallet_rescanBlockchain(void* wallet) { XEQM_TRY return w_(wallet)->rescanBlockchain(); XEQM_CATCH(false) }
void XEQM_Wallet_rescanBlockchainAsync(void* wallet) { XEQM_TRY w_(wallet)->rescanBlockchainAsync(); XEQM_CATCH_VOID }
void XEQM_Wallet_setAutoRefreshInterval(void* wallet, int millis) {
    XEQM_TRY w_(wallet)->setAutoRefreshInterval(millis); XEQM_CATCH_VOID
}
int XEQM_Wallet_autoRefreshInterval(void* wallet) { XEQM_TRY return w_(wallet)->autoRefreshInterval(); XEQM_CATCH(0) }

// ---- Wallet: balances ----------------------------------------------------------------------
uint64_t XEQM_Wallet_balance(void* wallet, uint32_t accountIndex) {
    XEQM_TRY return w_(wallet)->balance(accountIndex); XEQM_CATCH(0)
}
uint64_t XEQM_Wallet_unlockedBalance(void* wallet, uint32_t accountIndex) {
    XEQM_TRY return w_(wallet)->unlockedBalance(accountIndex); XEQM_CATCH(0)
}

// ---- Wallet: accounts and subaddresses -----------------------------------------------------
void XEQM_Wallet_addSubaddressAccount(void* wallet, const char* label) {
    XEQM_TRY w_(wallet)->addSubaddressAccount(str(label)); XEQM_CATCH_VOID
}
size_t XEQM_Wallet_numSubaddressAccounts(void* wallet) {
    XEQM_TRY return w_(wallet)->numSubaddressAccounts(); XEQM_CATCH(0)
}
size_t XEQM_Wallet_numSubaddresses(void* wallet, uint32_t accountIndex) {
    XEQM_TRY return w_(wallet)->numSubaddresses(accountIndex); XEQM_CATCH(0)
}
void XEQM_Wallet_addSubaddress(void* wallet, uint32_t accountIndex, const char* label) {
    XEQM_TRY w_(wallet)->addSubaddress(accountIndex, str(label)); XEQM_CATCH_VOID
}
const char* XEQM_Wallet_getSubaddressLabel(void* wallet, uint32_t accountIndex, uint32_t addressIndex) {
    XEQM_STR(w_(wallet)->getSubaddressLabel(accountIndex, addressIndex))
}
void XEQM_Wallet_setSubaddressLabel(void* wallet, uint32_t accountIndex, uint32_t addressIndex,
                                    const char* label) {
    XEQM_TRY w_(wallet)->setSubaddressLabel(accountIndex, addressIndex, str(label)); XEQM_CATCH_VOID
}
void* XEQM_Wallet_subaddress(void* wallet) { XEQM_TRY return w_(wallet)->subaddress(); XEQM_CATCH(nullptr) }
void* XEQM_Wallet_subaddressAccount(void* wallet) {
    XEQM_TRY return w_(wallet)->subaddressAccount(); XEQM_CATCH(nullptr)
}

// ---- Wallet: transactions ------------------------------------------------------------------
void* XEQM_Wallet_createTransaction(void* wallet, const char* dstAddress, uint64_t amount,
                                    bool sweepAll, uint32_t priority, uint32_t subaddrAccount,
                                    const char* subaddrIndices, const char* separator) {
    XEQM_TRY
    std::optional<uint64_t> amt;
    if (!sweepAll) amt = amount;
    return w_(wallet)->createTransaction(str(dstAddress), amt, priority, subaddrAccount,
                                         parse_indices(subaddrIndices, separator));
    XEQM_CATCH(nullptr)
}
void* XEQM_Wallet_createTransactionMultDest(void* wallet, const char* dstAddresses,
                                            const char* amounts, bool sweepAll,
                                            uint32_t priority, uint32_t subaddrAccount,
                                            const char* subaddrIndices, const char* separator) {
    XEQM_TRY
    std::optional<std::vector<uint64_t>> amts;
    if (!sweepAll) {
        std::vector<uint64_t> v;
        for (const auto& s : split(amounts, separator)) v.push_back(std::stoull(s));
        amts = std::move(v);
    }
    return w_(wallet)->createTransactionMultDest(split(dstAddresses, separator), amts, priority,
                                                 subaddrAccount,
                                                 parse_indices(subaddrIndices, separator));
    XEQM_CATCH(nullptr)
}
void XEQM_Wallet_disposeTransaction(void* wallet, void* pendingTx) {
    XEQM_TRY w_(wallet)->disposeTransaction(ptx_(pendingTx)); XEQM_CATCH_VOID
}
uint64_t XEQM_Wallet_estimateTransactionFee(void* wallet, uint32_t priority, uint32_t recipients) {
    XEQM_TRY return w_(wallet)->estimateTransactionFee(priority, recipients); XEQM_CATCH(0)
}
void* XEQM_Wallet_history(void* wallet) { XEQM_TRY return w_(wallet)->history(); XEQM_CATCH(nullptr) }

// ---- Wallet: notes, proofs, messages, cache ------------------------------------------------
bool XEQM_Wallet_setCacheAttribute(void* wallet, const char* key, const char* value) {
    XEQM_TRY return w_(wallet)->setCacheAttribute(str(key), str(value)); XEQM_CATCH(false)
}
const char* XEQM_Wallet_getCacheAttribute(void* wallet, const char* key) {
    XEQM_STR(w_(wallet)->getCacheAttribute(str(key)))
}
bool XEQM_Wallet_setUserNote(void* wallet, const char* txid, const char* note) {
    XEQM_TRY return w_(wallet)->setUserNote(str(txid), str(note)); XEQM_CATCH(false)
}
const char* XEQM_Wallet_getUserNote(void* wallet, const char* txid) {
    XEQM_STR(w_(wallet)->getUserNote(str(txid)))
}
const char* XEQM_Wallet_getTxKey(void* wallet, const char* txid) { XEQM_STR(w_(wallet)->getTxKey(str(txid))) }
const char* XEQM_Wallet_signMessage(void* wallet, const char* message) {
    XEQM_STR(w_(wallet)->signMessage(str(message)))
}
bool XEQM_Wallet_verifySignedMessage(void* wallet, const char* message, const char* address,
                                     const char* signature) {
    XEQM_TRY
    return w_(wallet)->verifySignedMessage(str(message), str(address), str(signature));
    XEQM_CATCH(false)
}

// ---- Wallet: static helpers ----------------------------------------------------------------
bool XEQM_Wallet_addressValid(const char* address, int nettype) {
    XEQM_TRY return W::Wallet::addressValid(str(address), net(nettype)); XEQM_CATCH(false)
}
bool XEQM_Wallet_paymentIdValid(const char* paymentId) {
    XEQM_TRY return W::Wallet::paymentIdValid(str(paymentId)); XEQM_CATCH(false)
}
const char* XEQM_Wallet_paymentIdFromAddress(const char* address, int nettype) {
    XEQM_STR(W::Wallet::paymentIdFromAddress(str(address), net(nettype)))
}
const char* XEQM_Wallet_genPaymentId(void) { XEQM_STR(W::Wallet::genPaymentId()) }
const char* XEQM_Wallet_displayAmount(uint64_t amount) { XEQM_STR(W::Wallet::displayAmount(amount)) }
uint64_t XEQM_Wallet_amountFromString(const char* amount) {
    XEQM_TRY return W::Wallet::amountFromString(str(amount)); XEQM_CATCH(0)
}
uint64_t XEQM_Wallet_amountFromDouble(double amount) {
    XEQM_TRY return W::Wallet::amountFromDouble(amount); XEQM_CATCH(0)
}
uint64_t XEQM_Wallet_maximumAllowedAmount(void) {
    XEQM_TRY return W::Wallet::maximumAllowedAmount(); XEQM_CATCH(0)
}

// ---- PendingTransaction --------------------------------------------------------------------
int XEQM_PendingTransaction_status(void* pendingTx) {
    XEQM_TRY return ptx_(pendingTx)->status().first; XEQM_CATCH(W::PendingTransaction::Status_Critical)
}
const char* XEQM_PendingTransaction_errorString(void* pendingTx) { XEQM_STR(ptx_(pendingTx)->status().second) }
bool XEQM_PendingTransaction_commit(void* pendingTx, const char* filename, bool overwrite, bool blink) {
    XEQM_TRY return ptx_(pendingTx)->commit(str(filename), overwrite, blink); XEQM_CATCH(false)
}
uint64_t XEQM_PendingTransaction_amount(void* pendingTx) { XEQM_TRY return ptx_(pendingTx)->amount(); XEQM_CATCH(0) }
uint64_t XEQM_PendingTransaction_dust(void* pendingTx) { XEQM_TRY return ptx_(pendingTx)->dust(); XEQM_CATCH(0) }
uint64_t XEQM_PendingTransaction_fee(void* pendingTx) { XEQM_TRY return ptx_(pendingTx)->fee(); XEQM_CATCH(0) }
const char* XEQM_PendingTransaction_txid(void* pendingTx, const char* separator) {
    XEQM_STR(join(ptx_(pendingTx)->txid(), separator))
}
uint64_t XEQM_PendingTransaction_txCount(void* pendingTx) { XEQM_TRY return ptx_(pendingTx)->txCount(); XEQM_CATCH(0) }

// ---- TransactionHistory / TransactionInfo --------------------------------------------------
int XEQM_TransactionHistory_count(void* history) { XEQM_TRY return hist_(history)->count(); XEQM_CATCH(0) }
void* XEQM_TransactionHistory_transaction(void* history, int index) {
    XEQM_TRY return hist_(history)->transaction(index); XEQM_CATCH(nullptr)
}
void* XEQM_TransactionHistory_transactionById(void* history, const char* txid) {
    XEQM_TRY return hist_(history)->transaction(std::string_view{txid ? txid : ""}); XEQM_CATCH(nullptr)
}
void XEQM_TransactionHistory_refresh(void* history) { XEQM_TRY hist_(history)->refresh(); XEQM_CATCH_VOID }

int XEQM_TransactionInfo_direction(void* txInfo) { XEQM_TRY return txi_(txInfo)->direction(); XEQM_CATCH(0) }
bool XEQM_TransactionInfo_isPending(void* txInfo) { XEQM_TRY return txi_(txInfo)->isPending(); XEQM_CATCH(false) }
bool XEQM_TransactionInfo_isFailed(void* txInfo) { XEQM_TRY return txi_(txInfo)->isFailed(); XEQM_CATCH(false) }
bool XEQM_TransactionInfo_isStake(void* txInfo) { XEQM_TRY return txi_(txInfo)->isStake(); XEQM_CATCH(false) }
bool XEQM_TransactionInfo_isServiceNodeReward(void* txInfo) {
    XEQM_TRY return txi_(txInfo)->isServiceNodeReward(); XEQM_CATCH(false)
}
bool XEQM_TransactionInfo_isMinerReward(void* txInfo) { XEQM_TRY return txi_(txInfo)->isMinerReward(); XEQM_CATCH(false) }
uint64_t XEQM_TransactionInfo_amount(void* txInfo) { XEQM_TRY return txi_(txInfo)->amount(); XEQM_CATCH(0) }
uint64_t XEQM_TransactionInfo_fee(void* txInfo) { XEQM_TRY return txi_(txInfo)->fee(); XEQM_CATCH(0) }
uint64_t XEQM_TransactionInfo_blockHeight(void* txInfo) { XEQM_TRY return txi_(txInfo)->blockHeight(); XEQM_CATCH(0) }
const char* XEQM_TransactionInfo_subaddrIndex(void* txInfo, const char* separator) {
    XEQM_STR(join(txi_(txInfo)->subaddrIndex(), separator))
}
uint32_t XEQM_TransactionInfo_subaddrAccount(void* txInfo) { XEQM_TRY return txi_(txInfo)->subaddrAccount(); XEQM_CATCH(0) }
const char* XEQM_TransactionInfo_label(void* txInfo) { XEQM_STR(txi_(txInfo)->label()) }
uint64_t XEQM_TransactionInfo_confirmations(void* txInfo) { XEQM_TRY return txi_(txInfo)->confirmations(); XEQM_CATCH(0) }
uint64_t XEQM_TransactionInfo_unlockTime(void* txInfo) { XEQM_TRY return txi_(txInfo)->unlockTime(); XEQM_CATCH(0) }
const char* XEQM_TransactionInfo_hash(void* txInfo) { XEQM_STR(txi_(txInfo)->hash()) }
uint64_t XEQM_TransactionInfo_timestamp(void* txInfo) {
    XEQM_TRY return static_cast<uint64_t>(txi_(txInfo)->timestamp()); XEQM_CATCH(0)
}
const char* XEQM_TransactionInfo_paymentId(void* txInfo) { XEQM_STR(txi_(txInfo)->paymentId()) }
int XEQM_TransactionInfo_transfers_count(void* txInfo) {
    XEQM_TRY return static_cast<int>(txi_(txInfo)->transfers().size()); XEQM_CATCH(0)
}
uint64_t XEQM_TransactionInfo_transfers_amount(void* txInfo, int index) {
    XEQM_TRY return txi_(txInfo)->transfers().at(index).amount; XEQM_CATCH(0)
}
const char* XEQM_TransactionInfo_transfers_address(void* txInfo, int index) {
    XEQM_STR(txi_(txInfo)->transfers().at(index).address)
}

// ---- Subaddress / SubaddressAccount --------------------------------------------------------
int XEQM_Subaddress_getAll_size(void* subaddress) {
    XEQM_TRY return static_cast<int>(sub_(subaddress)->getAll().size()); XEQM_CATCH(0)
}
void* XEQM_Subaddress_getAll_byIndex(void* subaddress, int index) {
    XEQM_TRY return sub_(subaddress)->getAll().at(index); XEQM_CATCH(nullptr)
}
void XEQM_Subaddress_addRow(void* subaddress, uint32_t accountIndex, const char* label) {
    XEQM_TRY sub_(subaddress)->addRow(accountIndex, str(label)); XEQM_CATCH_VOID
}
void XEQM_Subaddress_setLabel(void* subaddress, uint32_t accountIndex, uint32_t addressIndex,
                              const char* label) {
    XEQM_TRY sub_(subaddress)->setLabel(accountIndex, addressIndex, str(label)); XEQM_CATCH_VOID
}
void XEQM_Subaddress_refresh(void* subaddress, uint32_t accountIndex) {
    XEQM_TRY sub_(subaddress)->refresh(accountIndex); XEQM_CATCH_VOID
}
const char* XEQM_SubaddressRow_getAddress(void* row) { XEQM_STR(subrow_(row)->getAddress()) }
const char* XEQM_SubaddressRow_getLabel(void* row) { XEQM_STR(subrow_(row)->getLabel()) }
size_t XEQM_SubaddressRow_getRowId(void* row) { XEQM_TRY return subrow_(row)->getRowId(); XEQM_CATCH(0) }

int XEQM_SubaddressAccount_getAll_size(void* subaddressAccount) {
    XEQM_TRY return static_cast<int>(acc_(subaddressAccount)->getAll().size()); XEQM_CATCH(0)
}
void* XEQM_SubaddressAccount_getAll_byIndex(void* subaddressAccount, int index) {
    XEQM_TRY return acc_(subaddressAccount)->getAll().at(index); XEQM_CATCH(nullptr)
}
void XEQM_SubaddressAccount_addRow(void* subaddressAccount, const char* label) {
    XEQM_TRY acc_(subaddressAccount)->addRow(str(label)); XEQM_CATCH_VOID
}
void XEQM_SubaddressAccount_setLabel(void* subaddressAccount, uint32_t accountIndex, const char* label) {
    XEQM_TRY acc_(subaddressAccount)->setLabel(accountIndex, str(label)); XEQM_CATCH_VOID
}
void XEQM_SubaddressAccount_refresh(void* subaddressAccount) {
    XEQM_TRY acc_(subaddressAccount)->refresh(); XEQM_CATCH_VOID
}
const char* XEQM_SubaddressAccountRow_getAddress(void* row) { XEQM_STR(accrow_(row)->getAddress()) }
const char* XEQM_SubaddressAccountRow_getLabel(void* row) { XEQM_STR(accrow_(row)->getLabel()) }
const char* XEQM_SubaddressAccountRow_getBalance(void* row) { XEQM_STR(accrow_(row)->getBalance()) }
const char* XEQM_SubaddressAccountRow_getUnlockedBalance(void* row) {
    XEQM_STR(accrow_(row)->getUnlockedBalance())
}
size_t XEQM_SubaddressAccountRow_getRowId(void* row) { XEQM_TRY return accrow_(row)->getRowId(); XEQM_CATCH(0) }

// ---- Cake wallet listener ------------------------------------------------------------------
void* XEQM_cw_getWalletListener(void* wallet) {
    XEQM_TRY
    std::lock_guard lock{g_listeners_mutex};
    auto it = g_listeners.find(wallet);
    if (it != g_listeners.end()) return it->second;  // one listener per wallet
    auto* listener = new CwWalletListener();
    w_(wallet)->setListener(listener);
    g_listeners[wallet] = listener;
    return listener;
    XEQM_CATCH(nullptr)
}
static CwWalletListener* lis_(void* p) { return static_cast<CwWalletListener*>(p); }
void XEQM_cw_WalletListener_resetNeedToRefresh(void* listener) { if (listener) lis_(listener)->need_to_refresh = false; }
bool XEQM_cw_WalletListener_isNeedToRefresh(void* listener) { return listener && lis_(listener)->need_to_refresh; }
bool XEQM_cw_WalletListener_isNewTransactionExist(void* listener) { return listener && lis_(listener)->new_transaction; }
void XEQM_cw_WalletListener_resetIsNewTransactionExist(void* listener) { if (listener) lis_(listener)->new_transaction = false; }
uint64_t XEQM_cw_WalletListener_height(void* listener) { return listener ? lis_(listener)->height.load() : 0; }

}  // extern "C"
