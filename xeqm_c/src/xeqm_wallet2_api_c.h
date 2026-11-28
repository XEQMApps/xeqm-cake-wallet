// xeqm_wallet2_api_c.h: C interface to XEQM's wallet API (xeqm-core src/wallet/api/wallet2_api.h)
// for Cake Wallet's Dart FFI (package cw_xeqm).
//
// Conventions:
//  * All functions are prefixed XEQM_. Objects are passed as opaque void* handles.
//  * Every returned `const char*` is heap-allocated with malloc and must be released with
//    XEQM_free(). NULL is never returned for strings; on error an empty string is returned.
//  * Lists (txids, subaddress indices, multiple destinations) are joined/split with a caller
//    supplied `separator` string.
//  * No C++ exception crosses this boundary: on exception a safe default (0/false/NULL/"") is
//    returned and the message is available from XEQM_lastException().
//  * nettype: 0 = mainnet, 1 = testnet, 2 = devnet, 3 = stagenet.
#ifndef XEQM_WALLET2_API_C_H
#define XEQM_WALLET2_API_C_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// ---- library -------------------------------------------------------------------------------
const char* XEQM_version(void);                 // wrapper ABI version, e.g. "xeqm_c 1"
const char* XEQM_lastException(void);           // last caught C++ exception on this thread
void XEQM_free(void* ptr);

// ---- WalletManager -------------------------------------------------------------------------
void* XEQM_WalletManagerFactory_getWalletManager(void);
void XEQM_WalletManagerFactory_setLogLevel(int level);   // -1 silent .. 4
void XEQM_WalletManagerFactory_setLogCategories(const char* categories);

void* XEQM_WalletManager_createWallet(void* wm, const char* path, const char* password,
                                      const char* language, int nettype);
void* XEQM_WalletManager_openWallet(void* wm, const char* path, const char* password, int nettype);
void* XEQM_WalletManager_recoveryWallet(void* wm, const char* path, const char* password,
                                        const char* mnemonic, int nettype, uint64_t restoreHeight,
                                        uint64_t kdfRounds, const char* seedOffset);
void* XEQM_WalletManager_createWalletFromKeys(void* wm, const char* path, const char* password,
                                              const char* language, int nettype,
                                              uint64_t restoreHeight, const char* address,
                                              const char* viewKey, const char* spendKey,
                                              uint64_t kdfRounds);
bool XEQM_WalletManager_closeWallet(void* wm, void* wallet, bool store);
bool XEQM_WalletManager_walletExists(void* wm, const char* path);
bool XEQM_WalletManager_verifyWalletPassword(void* wm, const char* keysFileName,
                                             const char* password, bool noSpendKey,
                                             uint64_t kdfRounds);
const char* XEQM_WalletManager_findWallets(void* wm, const char* path, const char* separator);
const char* XEQM_WalletManager_errorString(void* wm);
void XEQM_WalletManager_setDaemonAddress(void* wm, const char* address);
bool XEQM_WalletManager_connected(void* wm);
uint64_t XEQM_WalletManager_blockchainHeight(void* wm);
uint64_t XEQM_WalletManager_blockchainTargetHeight(void* wm);
uint64_t XEQM_WalletManager_blockTarget(void* wm);

// ---- Wallet: status, seed, keys, addresses -------------------------------------------------
int XEQM_Wallet_status(void* wallet);           // 0 ok, 1 error, 2 critical
const char* XEQM_Wallet_errorString(void* wallet);
const char* XEQM_Wallet_seed(void* wallet);
const char* XEQM_Wallet_getSeedLanguage(void* wallet);
void XEQM_Wallet_setSeedLanguage(void* wallet, const char* language);
bool XEQM_Wallet_setPassword(void* wallet, const char* password);
const char* XEQM_Wallet_address(void* wallet, uint32_t accountIndex, uint32_t addressIndex);
const char* XEQM_Wallet_integratedAddress(void* wallet, const char* paymentId);
const char* XEQM_Wallet_path(void* wallet);
int XEQM_Wallet_nettype(void* wallet);
const char* XEQM_Wallet_secretViewKey(void* wallet);
const char* XEQM_Wallet_publicViewKey(void* wallet);
const char* XEQM_Wallet_secretSpendKey(void* wallet);
const char* XEQM_Wallet_publicSpendKey(void* wallet);
bool XEQM_Wallet_watchOnly(void* wallet);
bool XEQM_Wallet_store(void* wallet, const char* path);   // path "" = current file
const char* XEQM_Wallet_filename(void* wallet);
const char* XEQM_Wallet_keysFilename(void* wallet);

// ---- Wallet: daemon connection and sync ----------------------------------------------------
bool XEQM_Wallet_init(void* wallet, const char* daemonAddress, uint64_t upperTransactionSizeLimit,
                      const char* daemonUsername, const char* daemonPassword, bool useSsl);
bool XEQM_Wallet_connectToDaemon(void* wallet);
int XEQM_Wallet_connected(void* wallet);        // 0 disconnected, 1 connected, 2 wrong version
void XEQM_Wallet_setTrustedDaemon(void* wallet, bool trusted);
bool XEQM_Wallet_trustedDaemon(void* wallet);
void XEQM_Wallet_setDaemonSslAllowAnyCert(void* wallet, bool allow);
void XEQM_Wallet_setRefreshFromBlockHeight(void* wallet, uint64_t height);
uint64_t XEQM_Wallet_getRefreshFromBlockHeight(void* wallet);
void XEQM_Wallet_setRecoveringFromSeed(void* wallet, bool recovering);
void XEQM_Wallet_setSubaddressLookahead(void* wallet, uint32_t major, uint32_t minor);
uint64_t XEQM_Wallet_blockChainHeight(void* wallet);
uint64_t XEQM_Wallet_approximateBlockChainHeight(void* wallet);
uint64_t XEQM_Wallet_estimateBlockChainHeight(void* wallet);
uint64_t XEQM_Wallet_daemonBlockChainHeight(void* wallet);
uint64_t XEQM_Wallet_daemonBlockChainTargetHeight(void* wallet);
bool XEQM_Wallet_synchronized(void* wallet);
void XEQM_Wallet_startRefresh(void* wallet);
void XEQM_Wallet_pauseRefresh(void* wallet);
bool XEQM_Wallet_refresh(void* wallet);
void XEQM_Wallet_refreshAsync(void* wallet);
bool XEQM_Wallet_isRefreshing(void* wallet, uint64_t maxWaitMs);
bool XEQM_Wallet_rescanBlockchain(void* wallet);
void XEQM_Wallet_rescanBlockchainAsync(void* wallet);
void XEQM_Wallet_setAutoRefreshInterval(void* wallet, int millis);
int XEQM_Wallet_autoRefreshInterval(void* wallet);

// ---- Wallet: balances ----------------------------------------------------------------------
uint64_t XEQM_Wallet_balance(void* wallet, uint32_t accountIndex);
uint64_t XEQM_Wallet_unlockedBalance(void* wallet, uint32_t accountIndex);

// ---- Wallet: accounts and subaddresses -----------------------------------------------------
void XEQM_Wallet_addSubaddressAccount(void* wallet, const char* label);
size_t XEQM_Wallet_numSubaddressAccounts(void* wallet);
size_t XEQM_Wallet_numSubaddresses(void* wallet, uint32_t accountIndex);
void XEQM_Wallet_addSubaddress(void* wallet, uint32_t accountIndex, const char* label);
const char* XEQM_Wallet_getSubaddressLabel(void* wallet, uint32_t accountIndex, uint32_t addressIndex);
void XEQM_Wallet_setSubaddressLabel(void* wallet, uint32_t accountIndex, uint32_t addressIndex,
                                    const char* label);
void* XEQM_Wallet_subaddress(void* wallet);
void* XEQM_Wallet_subaddressAccount(void* wallet);

// ---- Wallet: transactions ------------------------------------------------------------------
// sweepAll = true ignores `amount` and sends the whole (unlocked) balance.
// priority: 0 default, 1 unimportant, 2 normal, 3 elevated, 4 priority, 5 blink.
// subaddrIndices: list of indices joined with `separator` ("" = automatic).
void* XEQM_Wallet_createTransaction(void* wallet, const char* dstAddress, uint64_t amount,
                                    bool sweepAll, uint32_t priority, uint32_t subaddrAccount,
                                    const char* subaddrIndices, const char* separator);
// dstAddresses / amounts: lists joined with `separator` (amounts as decimal atomic units).
void* XEQM_Wallet_createTransactionMultDest(void* wallet, const char* dstAddresses,
                                            const char* amounts, bool sweepAll,
                                            uint32_t priority, uint32_t subaddrAccount,
                                            const char* subaddrIndices, const char* separator);
void XEQM_Wallet_disposeTransaction(void* wallet, void* pendingTx);
uint64_t XEQM_Wallet_estimateTransactionFee(void* wallet, uint32_t priority, uint32_t recipients);
void* XEQM_Wallet_history(void* wallet);

// ---- Wallet: notes, proofs, messages, cache ------------------------------------------------
bool XEQM_Wallet_setCacheAttribute(void* wallet, const char* key, const char* value);
const char* XEQM_Wallet_getCacheAttribute(void* wallet, const char* key);
bool XEQM_Wallet_setUserNote(void* wallet, const char* txid, const char* note);
const char* XEQM_Wallet_getUserNote(void* wallet, const char* txid);
const char* XEQM_Wallet_getTxKey(void* wallet, const char* txid);
const char* XEQM_Wallet_signMessage(void* wallet, const char* message);
bool XEQM_Wallet_verifySignedMessage(void* wallet, const char* message, const char* address,
                                     const char* signature);

// ---- Wallet: static helpers ----------------------------------------------------------------
bool XEQM_Wallet_addressValid(const char* address, int nettype);
bool XEQM_Wallet_paymentIdValid(const char* paymentId);
const char* XEQM_Wallet_paymentIdFromAddress(const char* address, int nettype);
const char* XEQM_Wallet_genPaymentId(void);
const char* XEQM_Wallet_displayAmount(uint64_t amount);
uint64_t XEQM_Wallet_amountFromString(const char* amount);
uint64_t XEQM_Wallet_amountFromDouble(double amount);
uint64_t XEQM_Wallet_maximumAllowedAmount(void);

// ---- PendingTransaction --------------------------------------------------------------------
int XEQM_PendingTransaction_status(void* pendingTx);
const char* XEQM_PendingTransaction_errorString(void* pendingTx);
bool XEQM_PendingTransaction_commit(void* pendingTx, const char* filename, bool overwrite, bool blink);
uint64_t XEQM_PendingTransaction_amount(void* pendingTx);
uint64_t XEQM_PendingTransaction_dust(void* pendingTx);
uint64_t XEQM_PendingTransaction_fee(void* pendingTx);
const char* XEQM_PendingTransaction_txid(void* pendingTx, const char* separator);
uint64_t XEQM_PendingTransaction_txCount(void* pendingTx);

// ---- TransactionHistory / TransactionInfo --------------------------------------------------
int XEQM_TransactionHistory_count(void* history);
void* XEQM_TransactionHistory_transaction(void* history, int index);
void* XEQM_TransactionHistory_transactionById(void* history, const char* txid);
void XEQM_TransactionHistory_refresh(void* history);

int XEQM_TransactionInfo_direction(void* txInfo);    // 0 in, 1 out
bool XEQM_TransactionInfo_isPending(void* txInfo);
bool XEQM_TransactionInfo_isFailed(void* txInfo);
bool XEQM_TransactionInfo_isStake(void* txInfo);
bool XEQM_TransactionInfo_isServiceNodeReward(void* txInfo);
bool XEQM_TransactionInfo_isMinerReward(void* txInfo);
uint64_t XEQM_TransactionInfo_amount(void* txInfo);
uint64_t XEQM_TransactionInfo_fee(void* txInfo);
uint64_t XEQM_TransactionInfo_blockHeight(void* txInfo);
const char* XEQM_TransactionInfo_subaddrIndex(void* txInfo, const char* separator);
uint32_t XEQM_TransactionInfo_subaddrAccount(void* txInfo);
const char* XEQM_TransactionInfo_label(void* txInfo);
uint64_t XEQM_TransactionInfo_confirmations(void* txInfo);
uint64_t XEQM_TransactionInfo_unlockTime(void* txInfo);
const char* XEQM_TransactionInfo_hash(void* txInfo);
uint64_t XEQM_TransactionInfo_timestamp(void* txInfo);
const char* XEQM_TransactionInfo_paymentId(void* txInfo);
int XEQM_TransactionInfo_transfers_count(void* txInfo);
uint64_t XEQM_TransactionInfo_transfers_amount(void* txInfo, int index);
const char* XEQM_TransactionInfo_transfers_address(void* txInfo, int index);

// ---- Subaddress / SubaddressAccount --------------------------------------------------------
int XEQM_Subaddress_getAll_size(void* subaddress);
void* XEQM_Subaddress_getAll_byIndex(void* subaddress, int index);
void XEQM_Subaddress_addRow(void* subaddress, uint32_t accountIndex, const char* label);
void XEQM_Subaddress_setLabel(void* subaddress, uint32_t accountIndex, uint32_t addressIndex,
                              const char* label);
void XEQM_Subaddress_refresh(void* subaddress, uint32_t accountIndex);
const char* XEQM_SubaddressRow_getAddress(void* row);
const char* XEQM_SubaddressRow_getLabel(void* row);
size_t XEQM_SubaddressRow_getRowId(void* row);

int XEQM_SubaddressAccount_getAll_size(void* subaddressAccount);
void* XEQM_SubaddressAccount_getAll_byIndex(void* subaddressAccount, int index);
void XEQM_SubaddressAccount_addRow(void* subaddressAccount, const char* label);
void XEQM_SubaddressAccount_setLabel(void* subaddressAccount, uint32_t accountIndex, const char* label);
void XEQM_SubaddressAccount_refresh(void* subaddressAccount);
const char* XEQM_SubaddressAccountRow_getAddress(void* row);
const char* XEQM_SubaddressAccountRow_getLabel(void* row);
const char* XEQM_SubaddressAccountRow_getBalance(void* row);
const char* XEQM_SubaddressAccountRow_getUnlockedBalance(void* row);
size_t XEQM_SubaddressAccountRow_getRowId(void* row);

// ---- Cake wallet listener (polled from Dart; flags are set by the wallet's refresh thread) --
void* XEQM_cw_getWalletListener(void* wallet);       // installs the listener on the wallet
void XEQM_cw_WalletListener_resetNeedToRefresh(void* listener);
bool XEQM_cw_WalletListener_isNeedToRefresh(void* listener);
bool XEQM_cw_WalletListener_isNewTransactionExist(void* listener);
void XEQM_cw_WalletListener_resetIsNewTransactionExist(void* listener);
uint64_t XEQM_cw_WalletListener_height(void* listener);

#ifdef __cplusplus
}
#endif

#endif  // XEQM_WALLET2_API_C_H
