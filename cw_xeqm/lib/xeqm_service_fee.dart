/// Optional tip to XEQMApps on XEQM sends ("Tip to XEQMApps").
///
/// On by default; users can turn it off in XEQM Settings -> "Tip XEQMApps" (app preference
/// PreferencesKey.xeqmTipEnabled, passed in as XeqmTransactionCreationCredentials.includeTip).
/// When on, each XEQM send adds one extra output to the same transaction paying the tip to
/// [xeqmServiceFeeAddress], shown as its own "Tip to XEQMApps" line on the send review screen.
/// Amounts are in atomic units (1 XEQM = 1,000,000,000).

/// XEQMApps fee wallet (mainnet), same address as the XEQM Node Panel's developer tip. Changed 2026-12-05.
const xeqmServiceFeeAddress =
    'XEQMNnbLP4AhmgjZsREnbPV3ySnZQL4Gw5AvwXN97hJNNaX8Ja7fjxm7kERN4kn6kNGR6kw6ReDDSS9TzuqwRGTE6rq5Hkkvhz';

/// 0.25% of the amount sent (basis points: 1 bp = 0.01%).
const xeqmServiceFeeBasisPoints = 25;

/// Shown in the UI next to the tip (keep in sync with the constants here).
const xeqmServiceFeePercentLabel = '0.25%, min 0.015 XEQM';

/// Minimum tip: 0.015 XEQM (applies to sends below 6 XEQM) -- about what the extra tip output
/// adds to the network fee (measured 2026-11-29), so a tip is never worth less than it costs.
/// The UI states it ("0.25%, min 0.015 XEQM"); keep those strings in sync if this changes.
const xeqmServiceFeeMinimum = 15000000;

/// Hard limits, enforced at runtime whatever the constants above are set to, so a mistaken
/// edit can never overcharge: at most 2% and at most 0.1 XEQM for the minimum.
const _maxBasisPoints = 200;
const _maxMinimum = 100000000;

/// Service fee (atomic units) for sending [amount] atomic units in total.
int xeqmServiceFeeFor(int amount) {
  if (amount <= 0) return 0;
  final bps = xeqmServiceFeeBasisPoints.clamp(0, _maxBasisPoints);
  final minimum = xeqmServiceFeeMinimum.clamp(0, _maxMinimum);
  final percentage = (BigInt.from(amount) * BigInt.from(bps) ~/ BigInt.from(10000)).toInt();
  return percentage > minimum ? percentage : minimum;
}

/// For "send all" once the network fee is known exactly: splits [available] (balance minus that
/// fee) into [amount, tip] with amount + tip == available, so the account ends at exactly 0.
/// amount is the largest A with A + fee(A) <= available; the tip is the rest: the 0.25% (or the
/// minimum) plus the few atomic units the percentage rounds away. Null if nothing can be sent.
/// (A list, not a record: cw_xeqm's SDK constraint predates Dart 3.)
List<int>? xeqmSendAllSplit(int available) {
  final amount = xeqmSendAllAmount(available);
  if (amount == null) return null;
  return [amount, available - amount];
}

/// For "send all": the largest recipient amount A with A + fee(A) <= [available].
/// Returns null if [available] can't cover even the minimum fee plus something to send.
int? xeqmSendAllAmount(int available) {
  if (available <= 0) return null;
  final bps = xeqmServiceFeeBasisPoints.clamp(0, _maxBasisPoints);
  // Percentage regime: A * (1 + bps/10000) <= available.
  var amount =
      (BigInt.from(available) * BigInt.from(10000) ~/ BigInt.from(10000 + bps)).toInt();
  // Minimum-fee regime (or rounding): make sure A + fee(A) fits.
  while (amount > 0 && amount + xeqmServiceFeeFor(amount) > available) {
    amount = available - xeqmServiceFeeFor(amount);
  }
  return amount > 0 ? amount : null;
}

/// Exact decimal string for atomic units (no floating point), e.g. 10000000 -> "0.010000000".
String xeqmAtomicToString(int atomic) {
  final whole = atomic ~/ 1000000000;
  final frac = (atomic % 1000000000).toString().padLeft(9, '0');
  return '$whole.$frac';
}
