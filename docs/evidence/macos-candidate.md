# Downfyn 0.8.0 local Mac report · 29 December 2026

This is an internal fixture build from the modified feature branch based on `83eb1b9`. The host was Apple Silicon running macOS 27.3.1 with Xcode 27.3, SDK 27.3 and Python 3.15.3. Blood 0.0.25 used its generic CPU profile and [16 locked packages](../../package.lock). The helper used [pinned inputs](../../build-inputs.json), aria2 1.37.0, OpenSSL 3.5.10 and the [loopback and header policy patch](../../engine/redirect.patch).

## Reproduction and results

| Check | Observed locally |
| --- | --- |
| Build | Frozen check and lint passed. Both Blood profiles passed all 41 tests. Of 25 Python tests, 24 passed and the Windows short-path check skipped on macOS. The workflow passed actionlint. |
| Relocated proof | The extracted archive passed the SQLite recovery, wrong-owner and port collision, authentication, malformed response, certificate rejection, redirect, empty file and shared contract tests. The controller confirmed helper exit. |
| Native worker | All 22 numbered cases passed across the [worker runs](../../tools/verify_manager.py), including the separate large transfer. An additional [mixed queue run](../../tools/soak.py) completed one eight-case cycle in 85 seconds with `--minutes 1`. Overnight resource measurements remain open. |
| XCUITest | `bash tests/macos/run.sh` ran all [eight window tests](../../tests/macos/WindowTests.swift) in 201.394 seconds with zero failures or skips. The four proof cases covered the checklist, resize and paging, closing with a reply pending, and a stalled transfer with helper loss and retry. |
| Integrated app | Three XCUITests covered native folder selection, correcting an invalid batch row, keeping then deleting a partial, Finder reveal, checksum and mirror validation, pause and resume, search, clearing history, settings and filename conflicts. The [fixture controller](../../tests/macos/manager.py) independently checked published bytes, quarantine, request logs, private history and clean shutdown for each test. |
| Installed upgrade | The eighth XCUITest used [isolated copies from both DMGs](../../tests/macos/upgrade.py). A paused job survived the 0.5.0 to 0.8.0 upgrade and the return to 0.5.0 with the closed profile backup. Both versions required a fresh source. The test preserved the upgraded profile during rollback and verified a completed file stayed unchanged. |
| Large object | The native worker downloaded 4,294,967,333 bytes over local HTTPS. The independently generated expected SHA-256 was `005b49d9e8fd1a9326d0d669051f573d274a0cb154a7820451b60cc82cc34b7e`. The published file matched. |
| Headless latency | The [queue test](../../pkg/manager/view_tests.blood) alternates search and filtering and runs a headless scene step with 1,000 queue entries, 10 of them active, plus 10,000 synthetic history entries. The final uncached release run measured 156 µs at p95 across 40 samples after warmup, below the 100 ms target. An earlier run measured 921 µs. This excludes input dispatch, display and GPU latency. The synthetic history bypasses the normal retention cap. |
| Ownership and recovery | The [worker fixture](../../tools/verify_manager.py) exercised the shared contract, paused restart, forgotten URLs, refusal of ranges and fresh staging for same-size replacements. [Fault cases](../../tools/faults.py) tested abrupt application and helper termination and reopened 12 simulated persistent states twice. No automatic replay was observed. |
| File policy | Tests rejected changed file bytes, unexpected hard and symbolic links, an executable bit set after inspection, removed quarantine, an occupied destination and an invalid expected digest. The Mac filename key treats canonical Unicode aliases as duplicates. |
| Optional transfers | An interrupted origin recovered through a second URL. An incorrect digest prevented publication. Starting over on a paused job retained its mirror under a new GID. A synthetic bearer reached the first local TLS endpoint. The redirected endpoint on a different port received neither the bearer nor a cookie. The unremembered URLs and token were absent from the tested database files. A paused two-file Metalink import recovered with a single request per file. |
| Package | The ad hoc signed DMG passed image and nested signature checks. The [candidate verifier](../../tools/candidate.py) checked the archives and receipts. Extracting the application source into a new temporary directory, running frozen check and lint, then rebuilding the manager with the cached locked compiler and dependencies produced byte-identical application code. |

## Measurement scope

Use the [build and test commands](../../README.md#build-from-source) and the [pilot procedure](../release.md#create-and-verify-an-internal-candidate). To repeat the latency measurement with the locked compiler, run `BLOOD_NO_VERDICT_CACHE=1 blood --frozen test --release --show-output -k 'search and redraw'`. The benchmark sorts 40 elapsed times from the monotonic clock and takes the 38th. The separate live concurrency check runs ten slow HTTPS jobs, waits until all ten show partial progress, records the largest interval between worker updates and compares each published file to the fixture digest. The maximum observed interval in the final regression was 1,000 ms. The two workloads run separately.

## Internal artifact identifiers

| Artifact | SHA-256 |
| --- | --- |
| Release-profile manager before installer signing | `4199879955bd9ce521d8b5cb583b83a1ef9c527e3bc806f4926fb5fd5cf39b60` |
| Private helper before installer signing | `50b17674a933bc8f7249c64ad6d1783d6ab6c4d60095c57abe6f686ff9a63d57` |
| Apple Silicon DMG | `47238fdecd615ea285fd53cc95e959bb8dd0a25c67ce6473157e032e93c010bc` |
| Application sources | `58b3155bcbe850928eb06c7d53e009e544efdebfd60e380cb7ff22a2a88c3261` |
| Helper sources | `47ecd15f4107174e4003964dad419a3829fa4cd61414b8ff6e25c15d8c00e1e4` |

## Outstanding qualification

Keep [external transfers and unsupported extensions](../decisions.md#internal-extension-boundaries) disabled. The [target matrix](../qualification.md) still requires matched clean CI results, macOS 15 and clean-account tests, Windows 11 hardware and Ubuntu 24.04 on Wayland and X11. Native assistive technology, power management, physical input, device and scanner interventions, every actual crash timing and the overnight resource soak are open. A development machine and local signatures cannot establish production trust, redistribution approval or independent pilot results. Follow the [release and restore guide](../release.md) before considering promotion. Raw profiles, temporary certificates, logs, archives and Xcode results stay private.
