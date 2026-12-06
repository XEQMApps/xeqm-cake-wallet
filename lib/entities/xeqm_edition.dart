/// The XEQM fork's own name, version and repository, shown on the About page under the upstream
/// Cake Wallet version. Kept apart from pubspec.yaml's version (6.5.4+86), which is the upstream
/// Cake version this fork is built on and is read by upstream scripts and migrations.
///
/// Bump [xeqmEditionVersion] for each release, or set it at build time with
/// `--dart-define=XEQM_EDITION_VERSION=1.0.3`.
const xeqmEditionName = 'XEQM Wallet';

const xeqmEditionVersion = String.fromEnvironment('XEQM_EDITION_VERSION', defaultValue: '1.0.3');

/// The maker's name: "by PeerLabX" on the welcome screen and the About card, and the label of
/// the About page's repository link.
const xeqmEditionAuthor = 'PeerLabX';
const xeqmEditionShortName = 'XEQM';

const xeqmEditionRepoHost = 'github.com';
const xeqmEditionRepoPath = 'XEQMApps/xeqm-cake-wallet';
