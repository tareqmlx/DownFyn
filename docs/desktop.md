# Internal desktop build

This build accepts numeric IPv4 loopback HTTP and HTTPS fixtures. [TLS-UPDATE](decisions.md#input-review-on-29-december) remains open. The form and worker validate the host, and the [helper patch](../engine/redirect.patch) checks resolved redirects. The application never contacts an external origin to restore a job.

## Try a local transfer

Use the [build instructions](../README.md#build-from-source) and the internal installer. In a disposable folder containing only test data, start a temporary server with `python3 -m http.server 8080 --bind 127.0.0.1`. Add `http://127.0.0.1:8080/fixture.bin` for a file named `fixture.bin`. Stop the server after the test. For HTTPS use the automated test harness, which trusts only its temporary certificate.

Use **Paste links** for a batch of up to 64 URLs. The proposed names are generic because URL paths can contain secrets. Change names before confirming. **Add paused** submits to the private queue without authorizing a transfer. The app stores remembered URLs as plaintext inside the private local profile. Never use personal links in tests.

The list renders five rows at a time. Use **Previous**, **Next** or Page Up and Page Down. Select a filename to see details. A total of zero during transfer displays as unknown. No speed estimate appears when speed is zero. Global limits accept 1–10 simultaneous jobs and 0–1,048,576 KiB/s. Zero disables the bandwidth cap. Each file has one connection and its own optional cap.

## Ownership and recovery

The [Blood worker](../pkg/transfer/worker.blood) owns the profile lock, one SQLite writer and a non-detached child. The UI sends bounded commands, consumes snapshots on its timer and keeps edits until acknowledgement. There is one synchronous HTTP request in flight on the worker. Requests use a numeric loopback socket with an ownership check before sending the token. The transport rejects oversized bodies and unexpected statuses. The helper discards both output streams. The launch configuration is exclusive and short-lived. A local digest receipt detects bundle drift. It is insufficient as a distribution signature.

The store uses WAL with FULL synchronization and serialized queue transactions. A version change retains a transactional backup. A failure to read the schema or save intent stops the worker. Profiles live under Application Support on macOS, LocalAppData on Windows and the XDG state directory on Linux. The payload and checkpoint stay together in a private attempt directory on the destination volume.

| Event | Expected outcome |
| --- | --- |
| Lost add reply | Query the original GID and confirm paused state and output. Never issue a second add on timeout. |
| Temporary disconnect | Block conflicting actions, check the session, refresh active and paged waiting and stopped results, then query missing IDs. |
| Helper failure | Reap the old process and retry startup with a new endpoint and token. The user can request another attempt after bounded failures. |
| Quit or restart | Stop admission, checkpoint, shut down and reap. On launch reconcile unfinished moves before inspecting sources. New helpers start empty. |
| Remembered original and intact checkpoint | Let the user choose Resume or Start over. Validate the checkpoint format and identity before replay. A range refusal stops the transfer. |
| Forgotten link or unusable partial | Supply a new link or start over in separate staging. A same-length remote change may be undetectable when reusing bytes. |
| Completed transfer | Match byte count, inspect a regular staged file with an OS digest on both sides of platform processing, persist proof and move without replacement. Recovery requires identity and digest. Ambiguity leaves a conflict. |
| Failed or interrupted file check | Without verified proof, cancel or start over in a new staging folder. Neither action touches the unverified files. Only a verified conflict offers Save as. |
| Cancel or clear history | Cancel retains partial bytes. Clear removes finished rows and keeps recovery entries for retained bytes. Confirming partial deletion rechecks the attempt and file pair. Completed files stay on disk. |
| Interrupted partial deletion | On restart, reconcile a pending deletion only if the original staging directory is present and both files are gone. If either file remains, recovery leaves it untouched. |

A digest comparison across local processing detects changes during that operation. Only an independently known digest establishes that the downloaded content matches the intended object. Failed policy checks, revoked permissions and uncertain file ownership require review. Do not remove a staging folder to resolve a conflict.

## Desktop checks

Use a standard user and synthetic files. Verify tab order, visible focus, activation, long and right-to-left names, multiline paste, reduced motion, search and all filters. Check the close prompt with pending work, cancel the prompt, then quit and relaunch. Test the warning and fresh-start path after replacing a fixture with same-length content. Verify that no request is sent before a decision.

| Platform | Integration and remaining manual checks |
| --- | --- |
| macOS | Blood desktop dialogs, Finder reveal, quarantine and a File menu. Command-N adds links, Command-1 shows the queue and Command-comma opens settings. Verify VoiceOver, keyboard-only operation, physical scrolling, denied folders, sleep and wake, Dock quit and scaling. |
| Windows | Win32 dialogs, Explorer reveal, owner-restricted files, reparse checks, native no-replace move and Attachment Services. Verify the actual final extension, rejection and scanner removal, Narrator, Ctrl shortcuts, high contrast, DPI changes, long paths and hidden console. |
| Linux | GIO session bus calls the XDG folder portal and FileManager1. Test both Wayland and X11 with services available and disabled. Verify manual entry, Copy path, keyboard input, scaling, fonts and missing Vulkan. Blood's incomplete AT-SPI support and Wayland input require an explicit release decision. |

## Packages and qualification

Run `python3 -m tools.desktop` after `compile` and `package`. The [recipes](../tools/desktop.py) produce an ad hoc signed DMG, a [per-user Windows installer](../tools/windows.ps1) signed by a disposable untrusted test identity, or a Debian package with a local SHA-256 receipt. Keep receipts alongside their matching installers in ignored storage. The installer build step in CI does not upload internal installers or certificates.

Run `python3 -m tools.verify_manager` for the real worker. Run `bash tests/macos/run.sh` on a Mac with Xcode and XcodeGen. The upgrade case requires the retained 0.5.0 and current 0.7.0 images and their JSON receipts. It mounts each read-only and copies both into a temporary installation. The integrated HTTPS test uses an isolated test bundle with the same application executable. [Local results and open gates](evidence/macos-manager.md) distinguish the cases from the older feasibility proof.
