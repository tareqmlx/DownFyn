# Internal desktop build

This build accepts numeric IPv4 loopback HTTP and HTTPS fixtures. [TLS-UPDATE](decisions.md#input-review-on-29-december) remains open. The form and worker validate the host, and the [helper patch](../engine/redirect.patch) checks resolved redirects. The application never contacts an external origin to restore a job.

## Try a local transfer

Use the [build instructions](../README.md#build-from-source) and the internal installer. In a disposable folder containing only test data, start a temporary server with `python3 -m http.server 8080 --bind 127.0.0.1`. Add `http://127.0.0.1:8080/fixture.bin` for a file named `fixture.bin`. Stop the server after the test. For HTTPS use the automated test harness, which trusts only its temporary certificate.

Copy one URL per line and choose **Paste links** for a batch of up to 64 URLs and 512 KiB. Blank lines are ignored. Pasting a single link into a prepared row keeps its filename and checksum. Changing the link removes any attached token and resets **Remember link**. The proposed names are generic because URL paths can contain secrets. Change names before confirming. **Add paused** submits to the private queue without authorizing a transfer. The app stores remembered URLs as plaintext inside the private local profile. Never use personal links in tests.

The editor shows two links per page. Use **Next links** and **Previous links** for longer batches. The final confirmation appears on the last review page. **Options** accepts a 64-digit SHA-256 from a trusted source and one different fallback mirror. The mirror stays in memory and cannot downgrade an HTTPS source. The worker submits both sources for one object and verifies the OS digest again before publication.

To start a different batch without quitting, choose **Discard links…** and confirm. This removes the draft links, checksums and tokens and leaves an empty form. Jobs already in the queue are unchanged.

**Paste Metalink** accepts a restricted Metalink 4 document of up to 64 KiB on an empty form. Each file needs a safe leaf name, a SHA-256 and one or two approved local URLs. Only the default Metalink namespace, file, hash and URL elements are supported. The parser rejects DTDs, external source URLs and unsupported elements. Verify each hash independently of the document. The app keeps an import number for the group and a separate attempt per file. Use **Remember link** separately for each primary source. The document itself never enters storage.

For a controlled test with a trusted fixture certificate, enter a local HTTPS link, leave **Remember link** off and choose **Options** and **Paste test bearer token**. The app accepts an unpadded synthetic token and sends it only on requests to the original resource. It ignores cookies and strips the header even on same-origin redirects. Editing the link removes the token. Clear the clipboard. Real sign-ins and persistent credentials remain outside this build. After losing the helper, create a new authenticated job. The app cannot silently restore credentials.

The list shows five rows at a time. Use **Previous** and **Next** to move between groups of five. Page Up and Page Down scroll the window without changing the selected download. Use Tab and Shift-Tab to move between visible controls. Select a filename for details. **Needs attention** collects failures, conflicts and jobs that need a source or a restart decision. When a status change removes the selection from a filter, its details stay open. Use **Reset** or Escape on the queue to clear the search and filter.

A total of zero during transfer displays as unknown. No speed estimate appears when speed is zero. Each file has one connection and its own optional cap.

## Settings

On macOS, choose **Downfyn → Settings…** or press **⌘,**. The Settings button opens the same window. Changes apply automatically. Press Return or leave the bandwidth field to apply its value. Close Settings with **⌘W** to return to the current download or draft.

**System** follows the desktop appearance at launch and while Downfyn is open. Select **Light** or **Dark** to keep one appearance. On macOS the app saves this choice in user defaults, so it works even when the queue is unavailable. **Reduce motion** limits animations.

**Downloads** accepts 1–10 simultaneous downloads and a total bandwidth limit of 0–1,048,576 KiB/s. Set the limit to 0 for unlimited bandwidth.

On Windows and Linux, use **Settings** or **Ctrl+,**. Appearance and motion preview immediately. Choose **Save settings** to store your choices and apply download limits. System uses the Windows app color mode or the GNOME color scheme. Linux desktops without that setting default to dark.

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
| Cancel or clear history | Cancel retains partial bytes. Clear removes finished rows and keeps recovery entries for retained bytes. Compare the filename, folder, byte count and attempt ID before confirming. Confirming partial deletion rechecks the attempt and file pair. Completed files stay on disk. |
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

Run `python3 -m tools.verify_manager` for the real worker. Run `bash tests/macos/run.sh` on a Mac with Xcode and XcodeGen. The upgrade case requires the retained 0.5.0 and current 0.8.0 images and their JSON receipts. It mounts each read-only and copies both into a temporary installation. It also restores the closed pre-upgrade profile with the baseline app while preserving the newer profile and completed files. The integrated HTTPS test uses an isolated test bundle with the same application executable. [Local results and open gates](evidence/macos-candidate.md) distinguish the cases from the older feasibility proof.
