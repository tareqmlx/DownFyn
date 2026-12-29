# Integrated desktop validation · 29 December 2026

Local Apple Silicon development build on the [Mac reference host](../qualification.md), using Blood 0.0.25, the checked-in lock, Xcode 27.3 and the private patched helper. The helper, trust files and all test data were local. These results describe the working tree on the feature branch.

| Check | Local result |
| --- | --- |
| Frozen build | Check and lint passed with zero lint findings. All 37 Blood tests passed in both profiles, including migration rollback, headless UI, queue backpressure, strict RPC envelopes and 64-bit counters. |
| Python suite | 19 passed. The Windows-only file alias test was skipped on macOS. Native adapter tests covered missing, modified and empty files, hard and symbolic links, substituted directories, changed checkpoint pairs, publication conflicts and verification after the move. |
| Production worker | All eight [shared scenarios](../../pkg/contract/scenarios.blood) passed through the [test driver](../../pkg/driver/main.blood). This includes losing the paused add reply, cancellation races, stale sessions, shutdown with work pending, duplicate delivery and foreign requests. |
| Restart | The [recovery suite](../../tools/verify_manager.py) paused a known fixture and retained the original link for one of two jobs. A dismissed restart produced zero requests. A subsequent choice resumed the retained link with a range request and restarted the forgotten link in new staging. Both files matched the expected bytes. Confirmed partial deletion left the final files intact. |
| Interrupted operations | The driver reopened disposable queues with an interrupted file check and pending partial deletions. Cancel and Start over left unverified files intact. The new attempt published the expected bytes. Startup and explicit deletion both cleared already absent pairs from jobs and archives without sending a request. |
| Source changes | A refused range left a failed job with its partials and no published file. Choosing Start over for a same-size replacement sent a full request and produced the replacement bytes. The warning remains necessary for manual resume. |
| Separate proof harness | The relocated archive passed SQLite interruption, ownership and port collision, authentication, invalid transport, crash and retry, redirect, certificate and shared scenario checks. These fault injections use the proof controller. |
| XCUITest | All six tests passed without skips or failures in 116.826 seconds. The cases covered the checklist, pending close, proof transfer, installed upgrade, integrated app and resize with paging. |
| Native manager window | The integrated XCUITest entered a synthetic HTTPS URL, confirmed it, paused and resumed, searched and filtered, cleared history, saved settings, handled a collision, added a paused job, dismissed quit and cancelled. The independent fixture controller verified final bytes, quarantine, history privacy and shutdown. |

The installed upgrade XCUITest verified both signed images and copied their apps into an isolated installation. It added a paused job to 0.5.0 and quit. After replacing the app with 0.7.0, the original job appeared with Start over available and Resume disabled for the forgotten link. No live user profile or system Applications folder was used.

## Internal installer receipts

| Version | Format and test trust | SHA-256 |
| --- | --- | --- |
| 0.5.0 | Apple Silicon DMG, local ad hoc signing | `f3de280a02f3741f321ab804335620e3458f6390fe87a182530799fddaf44cf3` |
| 0.7.0 | Apple Silicon DMG, local ad hoc signing | `70387bc03f9ffe0aec4a7d6494fa6b55593bd13688e4ae1a3e436e9972468283` |

Both DMGs passed image checksum and nested signature verification. The baseline is a retained internal snapshot. Its receipt identifies the locally built artifact. These images have no Developer ID signature, notarization or distribution approval.

## Open checks

The [desktop checklist](../desktop.md#desktop-checks) still requires Windows 11, Ubuntu Wayland and X11, minimum macOS and clean-account runs. Windows Attachment Services, the Linux portal and both non-Mac installer recipes require native verification. Manual assistive-technology, hardware, denied-access, picker and file-manager testing remains open. Fault testing has yet to cover every persistent transition, live version-change race, scanner decision and process-failure path in the integrated app. The cross-platform exit gates remain open.
