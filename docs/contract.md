# Worker contract

[domain](../pkg/domain/jobs.blood) keeps durable job IDs, engine session IDs, full nonzero 16-hex GIDs and per-attempt serials separate. The worker must supply the helper’s canonical lowercase hexadecimal GID, including leading zeroes, before staging. Issuing a request never rewrites the identity. A worker binds a validated source and staging directory to an attempt before submission. The helper-facing adapter translates serials into string RPC IDs. The proof uses one controlled fixture per attempt and a bounded opcode pipe.

| Request | Confirmed result |
| --- | --- |
| AddPaused | Matching GID, destination and paused snapshot |
| Observe | Current snapshot, with unknown total distinct from zero |
| Resume / Pause | A resume cannot confirm a still-paused job. Pause requires the job to leave active or waiting. Completion wins either race. |
| Cancel | Removed or the winning complete snapshot if completion raced cancellation |
| Move(index) | Confirmed waiting snapshot after a valid reorder. Queue ordering is for the production adapter. |
| Shutdown | Stopped after reaping. Fence pending commands and reject new work. |

Map waiting to Queued, active to Running, paused to Paused, complete to Finalizing, error to Failed and removed to Cancelled. Only file verification and publication can advance Finalizing to Completed. Reveal is then allowed. Draft accepts Add, Queued accepts reorder, pause and cancel, Running accepts pause and cancel, Paused accepts resume and cancel. Retry creates a new attempt after failure. NeedsSource permits supplying a link or cancelling. Conflict requires a new name. Quit is available until stopping. A cancelled attempt stays terminal.

Reject invalid identities and incompatible commands before dispatch. Busy blocks concurrent mutations. One confirmation or explicit reconciliation at a time is authoritative. Suppress duplicates, obsolete serials and other jobs, sessions or GIDs. Timeouts, disconnection, stale sessions and busy or invalid-state refusals of pause, resume, cancel or move enter Reconnecting. A status that cannot confirm AddPaused, Cancel or Move leaves the command pending for confirmation or explicit reconciliation. Reconcile an uncertain Add by GID. Never retry it blindly. Distinguish missing, disk, authorization, protocol, incompatible, conflict and closed failures without including raw errors. Failed shutdown remains Stopping for the lifecycle owner.

[ports](../pkg/ports/services.blood) declares replaceable engine, time, file, desktop and store services. Domain, ports, [simulator](../pkg/sim) and [contract tests](../pkg/contract/scenarios.blood) have no host grants. Both proof adapters [bind one attempt](../pkg/contract/binding.blood) and reject another job, GID or session before dispatch. They refuse Move until the production queue exists. A known total must match the byte count on completion. Unknown totals remain valid.

The delivery queue injects missing, delayed, repeated and reordered results in logical time. Eight scenarios run against both the simulator and the [live proof layer](../pkg/probe/main.blood). They cover lost replies to Add and paused Cancel, completion racing Cancel or Pause, old-session replies, shutdown during Add, foreign commands and late observations after Pause. The live bridge sends the 16-byte GID with AddPaused. The controller holds the server after the first chunk until the scenario allows completion. Its session labels are logical and the controller separately checks real helper session rotation.

When aria2 removes a paused job, it drops the reserved group without retaining a stopped record. In this isolated one-job proof the controller checks the returned GID, the waiting count going from one to zero, zero active jobs, unchanged stopped total and the same session before reporting Removed. A missing status alone cannot confirm cancellation. Both adapters retain the confirmed removal for the bound attempt. If the reply is lost, Observe or a duplicate Cancel returns Removed without querying the erased group or removing it again. The controller rechecks the helper session and discards the confirmation on restart or a new Add.

The script controlling aria2 and the fixture server lives outside the product. Phase 3 replaces that test bridge with a supervised Blood adapter.

Only the UI entry and probe use the stdio bridge. The window also gets arguments, scheduling and time. UI native code is enabled explicitly on the official ui and ui.app dependencies, with only the live relayout callback allowed on ui. The host links AppKit/Metal, Win32/D3D12 or Wayland/XCB/wgpu. The SQLite probe alone grants file access and clock/stdio to sql.sqlite and via it to bsqlite. No application package receives general process, network or randomness grants. Native code bypasses Blood's capability model and needs review on every upgrade.
