# Downfyn

A native desktop download manager in Blood. This checkout implements the first feasibility build, a controlled HTTPS transfer in a native window. The demo accepts only local fixtures. It removes its temporary downloads when you close the window.

[Release decisions](docs/decisions.md) · [Test matrix and results](docs/qualification.md) · [Engine contract](docs/contract.md) · [Distribution terms](NOTICE.md)

## Run a packaged proof

Extract the matching proof archive, enter the extracted folder and use Python 3.13 or later. On Windows use `python` in place of `python3`.

```sh
python3 proof.py window
```

Select **Add download**. Pause, resume, stall the server or stop the helper. **Retry** starts a fresh copy. The note field lets you try typing or pasting during a stall. Use **Page Down** and **Page Up** to reach controls after shrinking the window. **Escape** closes the window. The proof controller supplies the server and private engine connection, so launch through the script. Python is a test dependency. The product target is a self-contained native install.

## Build from source

Use a clean checkout with LF line endings on a supported host. Prerequisites are in the [test matrix](docs/qualification.md). The first step needs network access. It verifies downloads in [the input inventory](build-inputs.json) and fetches the 14 locked Blood packages. Build dependencies and artifacts stay in `.local/` apart from Blood's own cache. Choose a private, absolute `BLOOD_CACHE_DIR` outside the checkout for an isolated run.

```sh
python3 tools/build.py fetch
bash engine/build.sh
python3 tools/build.py compile
python3 tools/build.py package
python3 -m tools.qualify test
python3 -m tools.qualify smoke
```

Run the Bash step in MSYS2 UCRT64 on Windows, with `mingw-w64-ucrt-x86_64-python` installed. Run the other steps in a native shell. Use a source path without spaces for the upstream autotools build. The staged runtime deliberately has both spaces and non-ASCII characters.

- `compile` builds the upstream checklist, runs frozen check, lint, debug and release tests, and builds release binaries. For a quick offline test use `.local/build/blood --frozen test` or `.local/build/bin/blood.exe --frozen test` on Windows.
- `tools.qualify` verifies both archive digests, unpacks a fresh proof and checks its manifest. `test` writes a local build inventory and runs the SQLite, certificate, redirect, fixture and real-helper contract checks over loopback. `smoke` opens a native window and automates the transfer. A working display and graphics backend are required. For just the shared scenarios run `python3 proof.py contract` in an extracted proof.
- On macOS run `bash tests/macos/run.sh` from the checkout for XCUITest. It requires Xcode and XcodeGen. Leave the test windows in front until they close. Append a case name such as `testResizeAndScroll` to run one case.
- The [GitHub workflow](.github/workflows/native.yml) builds all three targets, with separate proof archives, matching helper source and SHA-256 lists. A manual run on main can collect them in a **draft** prerelease. Normal builds have read-only permissions. No signing keys are required.

Downfyn's own source is [MIT licensed](LICENSE). See [NOTICE.md](NOTICE.md) for the separate helper and other dependencies.
