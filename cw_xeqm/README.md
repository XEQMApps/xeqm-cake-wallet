# cw_xeqm

XEQM wallet support for Cake Wallet.

- Native library: `libxeqm_wallet2_api_c.so`, built from `xeqm_c/` (our C wrapper) and XEQM's
  `libwallet_merged.a` (from `xeqm-core/`). See `scripts/linux/build_xeqm.sh` and
  `scripts/linux/build_xeqm_c.sh`.
- `lib/api/xeqm_bindings.dart` is generated from `xeqm_c/src/xeqm_wallet2_api_c.h` by
  `xeqm_c/tools/gen_dart_bindings.py`. Do not edit it by hand.
- Structure follows `cw_wownero`. XEQM has no Polyseed and no coin control (unspent outputs),
  and uses 25-word seeds.
