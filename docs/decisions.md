# Release decisions · 29 December 2026

## Product and data

Target one local profile with a native, keyboard-operable Blood window. Paste HTTP(S) links in bulk, confirm filenames and local destinations, resolve duplicates, queue or start, monitor, pause, resume, retry and reveal only verified published files. Preserve order, concurrency, bandwidth controls, details, search, filters and settings. Use APFS on Apple Silicon macOS 15+, NTFS on Windows 11 x64 and ext4 on Ubuntu 24.04 x86-64. Defer network shares, removable volumes, other architectures, remote engines, peer protocols, authenticated sites and background services. The proof deliberately exercises a single synthetic job.

| Action | First release behavior |
| --- | --- |
| Close | Closing the only window when idle ends the app. With active transfers ask whether to quit or stay. |
| Quit | Stop accepting work, preserve intent, checkpoint and reap the owned helper. No background transfers. Restart empty and wait for explicit user action. |
| Cancel | Stop one attempt. Keep its partial data. Never auto-restart it. |
| Clear history | Remove finished records and their remembered links. Preserve recovery records while partial data remains. |
| Delete partial data | Confirm, check stopped state and fresh ownership, then remove only the staged payload and its control file. Never delete a completed download. |

Keep up to 1,000 finished entries for at most 30 days, whichever limit is reached first. Retain unfinished jobs until resolved. Retain no original URL by default. Persist a generic HTTP or HTTPS label. Paths, hostnames, signatures and query strings can contain secrets. Only explicit per-job consent permits retaining the complete URL in private local history. Exclude cookies, credentials and custom headers from the baseline. The isolated fixture extension below permits one memory-only synthetic bearer token. Keep URLs and tokens out of logs and notifications. Explain the restart consequence before saving. Without an original to compare, a re-entered link always starts from zero in new staging. Confirm every resume, including a pause during the current session. Checking the local checkpoint cannot detect a same-size change at the source. Show the filename and saved amount, and explain the risk before continuing. Refusal or lack of range support preserves the old partial.

## Engine and toolchain

[build-inputs.json](../build-inputs.json) pins compiler archives, source downloads, graphics library, roots and patch by SHA-256. [package.lock](../package.lock) pins published package trees to the same Blood revision. Build generic CPU code and use native platform graphics. Require ARM64 on Apple Silicon and provision Haswell or Zen or newer for the x64 build hosts. Qualify shipped CPU requirements on hardware independently. The SDK and host compiler entries are proposed baselines. Hosted images can drift. Record the actual versions and hashes on each qualification run.

- Use the [Blood 0.0.25 release](https://github.com/anomalyco/blood/releases/tag/v0.0.25) at `427981f4d5a53da52eaa1f70b75170bd23c2de46`. Seven [published advisories](https://github.com/anomalyco/blood/security/advisories) listed fixes in 0.0.23 at review. Respect the upstream [pre-alpha and TLS warning](https://github.com/anomalyco/blood/blob/v0.0.25/.github/SECURITY.md). Do not use Blood's TLS implementation for external downloads.
- Use [aria2 1.37.0](https://github.com/aria2/aria2/releases/tag/release-1.37.0) at `02f2d0d8472b3c38c29b4dba8c75ebd5fdd2899a` with [one local patch](../engine/redirect.patch). Resolve each redirect, parse it with aria2 and reject credentials, non-HTTP(S) or HTTPS downgrades before committing the next URI. HTTP may upgrade. Once secure, a chain stays secure. JSON-RPC is required. Expect exactly HTTPS and Message Digest in getVersion. Disable automatic dependency discovery for the unused libraries listed in [build.sh](../engine/build.sh). FTP remains compiled upstream. The app accepts no FTP input.
- Use a private static [OpenSSL 3.5.10](https://openssl-library.org/news/vulnerabilities-3.5/) on all hosts and the dated [Mozilla roots from curl](https://curl.se/docs/caextract.html) for product builds. Refresh at least monthly and on urgent revocation. The proof trusts only an ephemeral fixture certificate. No system trust edits. The [upstream GnuTLS change](https://github.com/aria2/aria2/commit/44aa33d40901b0f3751231c8029b6743cf31f789) is mandatory if that backend is ever considered. Check [Debian's tracker](https://security-tracker.debian.org/tracker/source-package/aria2) again before distribution. Retain CVE-2026-75421 and CVE-2026-71832 as open triage items. The proof makes no broad safety claim about 1.37.0.
- Never silently float tags, accept a system daemon, use a local TLS fallback or refresh a lock during CI. Review each patch against the exact upstream source, keep a dated diff and checksum, prefer upstream fixes and repeat all three desktop runs for compiler, TLS, helper or GPU changes.

## Input review on 29 December

Keep Blood 0.0.25 for this proof. [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) describes breaking pattern and package changes. Review the compiler and package update together before changing the archive and lock digests. The [advisory list](https://github.com/anomalyco/blood/security/advisories) still contains the seven entries reviewed on 28 December.

**TLS-UPDATE** blocks external transfers. The [OpenSSL 3.5 advisory list](https://openssl-library.org/news/vulnerabilities-3.5/) references fixes in 3.5.11. The [download inventory](https://openssl-library.org/source/) consulted for this build listed 3.5.10 and the upstream 3.5.11 release tag could not be verified. Retain 3.5.10 only for the controlled fixture. Reconcile the advisory list with a verified release archive, update the pin and repeat native tests before accepting external sources. [Debian's aria2 tracker](https://security-tracker.debian.org/tracker/source-package/aria2) still lists the three issues above, including the GnuTLS issue CVE-2026-8367.

The build compares the compiler with the executable in its pinned archive and checks the dependency lock against its recorded digest. A local receipt binds the helper source archives, redirect patch and build script to the resulting aria2c and OpenSSL executables. Packaging checks the receipt again. These checks detect accidental drift. Distribution still requires independent signature and source review.

## GitHub distribution

The project owner selected MIT for Downfyn and downloadable GitHub releases. Keep the engine independently built and replaceable across a documented RPC boundary. The [Blood license](https://github.com/anomalyco/blood/blob/v0.0.25/LICENSE) and its third-party notices accompany the application. The helper retains its own terms. See [distribution notices](../NOTICE.md).

The [aria2 header](https://github.com/aria2/aria2/blob/release-1.37.0/src/Request.cc) allows later GPL versions. The old [OpenSSL exception](https://github.com/aria2/aria2/blob/release-1.37.0/LICENSE.OpenSSL) should not be assumed to cover OpenSSL 3. Select GPLv3 for the combined helper subject to checking all compiled files and exceptions against [Apache's compatibility guidance](https://www.apache.org/licenses/GPL-compatibility.html). Require a redistribution review of this combination, process boundary, system libraries, MinGW runtimes and Linux renderer notices before public publication. This engineering review records the intended licensing path and leaves that sign-off open.

The project maintainer owns upstream advisory monitoring, signing identities and final publication. The native workflow produces corresponding source, original archives, patch, build instructions, notices and checksums for each target. The maintainer verifies them together before promoting a candidate. Keep production signing, notarization and Windows timestamping in separate protected release infrastructure. Never publish a fixture-only proof as an end-user build.


## Internal extension boundaries

The 0.8.0 helper adds a required policy marker, disables response cookie retention and sends application headers only on the original HTTPS request target before any redirect. A separate loopback HTTPS port receives the redirected request in the [isolation test](../tools/verify_manager.py). Sources, cookies and credentials never enter the UI snapshot apart from the consent marker. A credential cannot accompany a remembered link, a mirror or a Metalink import. The test mechanism does not qualify production authentication.

The [pinned XML scanner](../package.lock) runs without native or filesystem grants. Downfyn supports a narrow Metalink 4 subset by parsing the document before creating ordinary direct transfers. No XML, base64 metadata, document-provided paths or automatic follow options are exposed to aria2. The application stores only approved jobs and the common import number. Automatic Metalink handling in the helper remains disabled.

| Expansion | Current gate and required evidence |
| --- | --- |
| Multi-source and checksum | Two approved local URLs maximum, one object and a trusted SHA-256. Repeat interrupted mirror and rejection tests on all desktops. |
| Authenticated HTTPS | Synthetic local test only. Require reviewed external TLS and independent origin isolation on all targets before general sign-in. |
| FTP and SFTP | No FTP inputs or redirects. Unencrypted transport consent, server identity, a reviewed libssh2 build, native credential handling and controlled authentication tests are outstanding. |
| Torrents and magnets | No peer listener or upload permission. Require a peer-enabled helper, per-import sharing and seeding choices, bounded metadata, child identities, selection recovery and a controlled legal swarm. |
| Metalink | Only the local, checked direct-download subset. Other metadata, torrent children and automatic remote imports are rejected. |
| WebSocket notifications | The pinned helper has no WebSocket support. Keep authenticated HTTP snapshots authoritative. A new build needs verified ownership, bounded event parsing and drop, reorder and duplicate tests before enabling refresh hints. |
| More platforms | Intel Mac, Windows ARM64, Linux ARM64 and other distributions each need a pinned toolchain plus independent installation, publication, recovery and upgrade checks. |
| Lifecycle modes | Quit ends the owned process. A background owner would require exclusive profile handoff and explicit opt-in. Remote control needs independent transport authentication. Browser handoff must never accept commands or destinations from a page. Automatic updates need signature, rollback and downgrade protections. All remain disabled. |
