# Downfyn

A native desktop download manager in Blood. The integrated internal app owns a private aria2 helper, persists the queue and publishes checked downloads to a chosen local folder. It accepts HTTP and HTTPS fixtures on `127.0.0.1` only while [external transfers remain on hold](docs/decisions.md#input-review-on-29-december). The [0.8.0 pilot guide](docs/release.md) covers package verification, private backups and rollback. The separate feasibility demo still discards its temporary downloads on exit.

[Release decisions](docs/decisions.md) · [Test matrix and results](docs/qualification.md) · [Engine contract](docs/contract.md) · [Distribution terms](NOTICE.md)

## Run the integrated app

Build from source using the steps below. The internal installer is under `.local/artifacts/`. Use the DMG on Apple Silicon, the per-user installer on Windows or the Debian package on Ubuntu. These packages are for local testing. No external download service or system daemon is required.

Use **Add links** to paste one link per line. Review the filenames, folder and optional storage of each link. Choose **Start downloads** or **Add paused**. A remembered URL can contain secrets and is stored in the private profile. After quitting, a forgotten link needs a fresh transfer. Clearing history preserves downloaded files. **Options** accepts a trusted SHA-256 and one fallback mirror or a memory-only HTTPS test token. **Paste Metalink** imports a restricted Metalink 4 document for review. See [operation and recovery](docs/desktop.md) for the test procedure, limitations and upgrade checks.

Downfyn follows the system appearance by default. Choose **Downfyn → Settings…** (**⌘,**) on macOS or **Settings** (**Ctrl+,**) on Windows and Linux to switch to Light or Dark, reduce motion, or adjust [download limits](docs/desktop.md#settings).

## Run the separate packaged proof

Extract the matching proof archive, enter the extracted folder and use Python 3.13 or later. On Windows use `python` in place of `python3`.

```sh
python3 proof.py window
```

Select **Add download**. Pause, resume, stall the server or stop the helper. **Retry** starts a fresh copy. The note field lets you try typing or pasting during a stall. Use **Page Down** and **Page Up** to reach controls after shrinking the window. **Escape** closes the window. The proof controller supplies the server and private engine connection, so launch through the script. Python is a test dependency. The product target is a self-contained native install.

## Build from source

Use a clean checkout with LF line endings on a supported host. Prerequisites are in the [test matrix](docs/qualification.md). The first step needs network access. It verifies downloads in [the input inventory](build-inputs.json) and fetches the 16 locked Blood packages. Build dependencies and artifacts stay in `.local/` apart from Blood's own cache. Choose a private, absolute `BLOOD_CACHE_DIR` outside the checkout for an isolated run.

```sh
python3 tools/build.py fetch
bash engine/build.sh
python3 tools/build.py compile
python3 tools/build.py package
python3 -m tools.verify_manager
python3 -m tools.desktop
python3 -m tools.candidate freeze
python3 -m tools.candidate verify
python3 -m tools.qualify test
python3 -m tools.qualify smoke
```

Run the Bash step in MSYS2 UCRT64 on Windows, with `mingw-w64-ucrt-x86_64-python` installed. Run the other steps in a native shell. Use a source path without spaces for the upstream autotools build. The staged runtime deliberately has both spaces and non-ASCII characters.

- `compile` builds the upstream checklist, runs frozen check, lint, debug and release tests, and builds release binaries. For a quick offline test use `.local/build/blood --frozen test` or `.local/build/bin/blood.exe --frozen test` on Windows.
- `tools.verify_manager` runs the shared contract and restart cases through the integrated Blood worker. It uses disposable profiles and synthetic HTTPS origins.
- `tools.desktop` stages the integrated app from the verified build and produces a local installer and a JSON receipt. Test signing uses an ad hoc identity on macOS and an ephemeral untrusted certificate on Windows. Windows requires Inno Setup 6 and PowerShell 7. Ubuntu builds require libglib2.0-dev, libssl-dev and dpkg-deb.
- `tools.qualify` verifies both archive digests, unpacks a fresh proof and checks its manifest. `test` writes a local build inventory and runs the SQLite, certificate, redirect, fixture and real-helper contract checks over loopback. `smoke` opens a native window and automates the transfer. A working display and graphics backend are required. For just the shared scenarios run `python3 proof.py contract` in an extracted proof.
- On macOS run `bash tests/macos/run.sh` from the checkout for XCUITest. It requires Xcode and XcodeGen. Leave the test windows in front until they close. Append `testManager` for the queue workflow, `testBatch` for the picker, mixed links, partial deletion and Finder reveal, or `testIntegrity` for checksum validation and mirror recovery. The optional installed-upgrade case requires both retained DMGs.
- The [GitHub workflow](.github/workflows/native.yml) builds all three targets, with separate proof archives, matching helper source and SHA-256 lists. A manual run on main can collect them in a **draft** prerelease. Normal builds have read-only permissions. No signing keys are required.

Downfyn's own source is [MIT licensed](LICENSE). See [NOTICE.md](NOTICE.md) for the separate helper and other dependencies.
