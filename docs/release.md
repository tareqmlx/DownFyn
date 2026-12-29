# Downfyn 0.8.0 internal pilot

This version is for local HTTP and HTTPS fixtures. Keep the installers private. Only Apple Silicon macOS has local desktop evidence. Windows 11 x64 and Ubuntu 24.04 x86-64 on Wayland and X11 still require native installation, upgrade, recovery, assistive technology and GPU testing.

## Changes and compatibility

The app checks an optional SHA-256 against both the transfer engine and the local file. A verified mirror can replace an interrupted source. A small Metalink 4 document can populate a batch. The patched helper strips custom headers on redirects and ignores cookies. Only use synthetic tokens in a controlled test. The worker requires the new helper policy identifier and schema 3. A previous app cannot interpret these new checks. Keep the app and helper together and retain a private pre-upgrade profile backup.

## Create and verify an internal candidate

Follow the [build instructions](../README.md#build-from-source). Run the commands below on the matching native host after building the installer.

```sh
python3 -m tools.candidate freeze
python3 -m tools.candidate verify
```

The installer, receipt, separate application and helper sources, manifest and SHA-256 list stay under the ignored artifact directory. The receipt binds the compiled binaries to the compiler, generic CPU target, lock, application inputs, installer recipes and helper build. The verifier reopens both source archives and rejects missing, extra, duplicated, linked or changed files. The manifest records the base revision and whether the working tree was modified. Reproduce the app from its source archive with the compiler and helper fetch steps from the README. Keep the matching helper archive for the exact patch and upstream sources. Local checksums detect drift. Require independent signature verification on a release machine.

For a large transfer, run `python3 -m tools.verify_manager 16` with at least 9 GiB available. For an overnight regression run, use `python3 -m tools.soak --minutes 480`. The runner finishes its last cycle, checks the driver digest before each case and records counts and elapsed time in ignored build storage. Monitor native process handles, memory, free space and GPU use separately. Run `bash tests/macos/run.sh` after creating both Mac images. Preserve raw logs locally. Share only reviewed aggregate results with the tester's consent.

## Upgrade and restore

1. Quit Downfyn, confirm its helper has exited and check for an outstanding running marker. If another copy owns the profile, stop here. Never signal a process on the strength of a PID file alone.
2. Preserve a private copy of the entire closed Downfyn profile, including any database sidecars, and the exact previous installer, receipt and checksums. Applications use the Downfyn directory under Library/Application Support on macOS, LocalAppData on Windows and XDG state on Linux. A saved link may contain credentials. Never upload a profile or place it in a release archive.
3. Install in an isolated test account. Upgrade a paused transfer and keep the original destination volume mounted. Verify no network activity before choosing an action. Check a known hash, a pre-existing file, the final origin policy and helper shutdown.
4. To roll back, quit again, preserve the newer profile separately, restore the previous app and its matching helper, then restore the closed baseline profile as a unit. Leave every destination, completed file and hidden partial directory in place. A newer or changed partial may require a fresh transfer. Do not merge queue databases or copy fragments between attempts.
5. Uninstall the application alone. Retain the profile unless the user opts to remove it. Use confirmed partial deletion inside the compatible app for unwanted pieces. Never recursively remove a selected download folder.

## Production hold

Require verified TLS inputs, redistribution review, hardware reports, clean same-revision builds, a passed overnight run and an independent pilot on every target. Retest any changed bytes on the installed artifact. Use protected infrastructure for Developer ID nested signing, hardened runtime, notarization and stapling on macOS, and for timestamped executable and installer signatures on Windows. Verify the Debian package contents and loader paths in both display sessions. Keep production credentials out of ordinary jobs. The internal identifiers, local test trust and fixture restriction prevent using these packages as a public release.

Start with a small consenting group. Stop rollout on data loss, unexpected requests, a surviving helper, startup failures or a broken resume. Offer the tested restore procedure. Publish the supported architectures, limitations, notices, matching sources and authenticated checksums together only after approval. Keep updates manual and requalify one dependency group at a time.
