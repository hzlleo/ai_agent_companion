# Task book — the stop path of the channel runners: three steps, in-flight replies finished (T29 + T30 scheme A + T31 + T32)

## Summary (12 lines)

1. Scope: ledger T29–T32 as the user decided them. T29: a stop request during the WeCom handshake or the subscribe wait no longer sends a command, waits for a timeout or reports a rejection. T30, scheme A: the WeCom runner stops in three steps — stop accepting, let in-flight replies finish while the connection and the receive loop stay up (bounded), then close; the same worker stop is folded into the WhatsApp and QQ runners. T31: a background task that ends with an exception is logged when it ends. T32: the shutdown counts are measured and returned. Branch `fix/stop-path-t30a` on main `ce7b0c7`; slice name `stop-path-t30a`. The slice absorbs the shelved branch `fix/stop-path-t29-t32`, whose T29, T31 and T32 implementations were reviewed twice; its T30 implementation was shown not to deliver what it claimed and is replaced here.
2. Why the shelved T30 could not work: the runner's `request_stop()` stops the client at once; the client's receive loop exits and the connection closes before the runner's workers are awaited — measured again on this tree (§0.2): an in-flight reply is cancelled outright today. Under the shelved sentinel-first drain the reply would have finished only to fail to send, as that slice's second review showed with the real router.
3. Scheme A in the runner: `request_stop()` only stops accepting (the runner's own event); `run()` awaits either the client's supervisor or the stop request; on a stop request it finishes the in-flight workers within the bound while the client is untouched, and only then calls `client.request_stop()` and awaits the supervisor. When the supervisor ends first — kicked, rejected, failed — the workers are cancelled at once and the supervisor's exception is re-raised as today.
4. One worker stop for three runners: a new module `channels/inbound_workers.py` holds `next_inbound_or_stop` (the stop-aware take a worker loop uses) and `stop_inbound_workers` (five steps: drain and count → bounded wait → cancel those still running → gather → drain and count again; one WARNING with the dropped count when it is not zero). WeCom, QQ and WhatsApp use both; WeCom loses its `None` sentinels.
5. The bound is a configuration key, as the limit audit classified it: `ServerConfig.shutdown_channel_worker_drain_seconds` — env `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`, default 3.0 — passed to the three runners at assembly; one assembly-time check rejects a value that is not below the channel stop wait, which stays the constant five seconds in this slice.
6. What three seconds means: an in-flight reply completes a whole generation and its send. A generation usually takes longer than that on the deployment machine (the audit's estimate; not measured) — the bound rescues fast replies and cancels slow ones at the bound, counted and without a false error; that is why it is configurable.
7. T31 and T32 as shelved: `register()` attaches one terminal callback (ERROR for an exception, nothing for completion or cancellation); `shutdown()` counts from a snapshot, logs what happened, returns `ShutdownOutcome`; the app-level hooks that would now duplicate the manager's lines are removed.
8. Tests: thirty cases are added and four rewritten across eleven files, with a new file for the shared module; the core case runs the real client on fake transport and proves that a reply is sent during the drain and that the client is stopped only afterwards.
9. Not changed: the heartbeat loop and the backoff (ledger T28), the kicked state, the five-second channel stop wait and the other stop numbers (left to the audit's later slice), the Telegram, Douyin, GUI WeChat and SmsForwarder runners, any wire format.
10. Out of this slice: the audit's other findings on this path — the three remaining `ServerConfig` stop keys, the scheduler's drain timeout, the `shutdown` default that nobody uses — and the dead `TaskQueue` / `core/cache.py` decision.
11. The matrix has forty-four rows, listed before the implementation; the acceptance runs the real `ChannelRouter` as the audit asked.
12. Commits as landed: ledger first (`c7d80c5`), then this book, the implementer's changes with the refreshed assertion baseline, the documents, the review records; the LEDGER slice record last.

---

## §0 Background and measured data

### §0.1 Why these are root fixes

- **T29.** Broken invariant: *after a stop request no command is sent to the platform, and the supervisor returns without an error — promptly once the handshake has returned.* Two windows break it today: while the handshake is in flight the subscribe command is still sent once the connector returns, and while the subscribe acknowledgement is pending the wait runs to the response timeout, is logged as "订阅被拒" and ends the supervisor with an exception. The remedy is the user's: a check at the one point where the handshake has returned and nothing was sent yet, and a stop-aware wait for the one command whose acknowledgement can still be pending.
- **T30.** Broken invariant: *shutdown lets an in-flight reply finish.* Today the stop closes the connection before the workers are awaited, so a reply being generated is cancelled and never sent; the messages queued behind it stay in a queue nobody reads, and nothing is logged. Scheme A reverses the order: the runner owns the sequence, and the connection lives until the workers are done.
- **T31.** Broken invariant: *a background task that dies with an exception is reported.* `register()` only discards finished tasks; the exception is swallowed by `gather(return_exceptions=True)` or surfaces as the interpreter's late "exception was never retrieved" line. The remedy reports it when the task ends, for every registered task.
- **T32.** Broken invariant: *the shutdown log states what happened.* The counts come from a set that the done callbacks shrink while `shutdown` waits, so the log says "0 个任务未退出，强制 cancel" on every timeout. The remedy counts from a snapshot, says what really happened, and returns the counts.

### §0.2 Measured facts (main agent; tree `c7d80c5`, which equals main `ce7b0c7` for code)

**The stop with an in-flight reply, today.** A probe (`.omo/handoff/t30a/probe_stop.py`) ran the real `WeComLongConnectionClient` and the real `WeComChannelRunner` on the test fakes: the router holds the first message, a second is queued, then `runner.request_stop()`. Eight rounds, identical:

| Scenario | Result |
|---|---|
| control: the reply finishes, then the stop | reply frame on the connection 1; sent 1; ERROR 0 |
| one in flight, one queued, then the stop | connection closed; reply frames **0**; workers cancelled **1**; left in the queue **1 message + 1 sentinel**; WARNING 0, ERROR 0; stop takes 0.2 ms |
| the stop, then the gate opened at once | the reply frame is written, but the send is cancelled while it waits for the acknowledgement; the queue is left as above |

**Anchors.** `backend/src/packages/harness/channels/wecom/wecom_runner.py`: `request_stop` 273–276 (sets the runner's event and calls `client.request_stop()` at once); `run` 283–307 (handler, workers, `await self._client.run()`, `finally: _shutdown_workers()`); `_shutdown_workers` 309–320 (one `None` sentinel per worker, then cancel, gather, clear; the queue is never drained); `_handle_callback` 326–368 (no stop check); `_worker_loop` 423–436 (`queue.get()`, `None` returns); constants 112–123.

`backend/src/packages/harness/channels/wecom/wecom_client.py`: `request_stop` 314–316; `run` 327–379 (the supervisor loop; `STOPPED` in the `finally` unless `KICKED`); `_connect_and_serve` 381–425 (the `finally` cancels heartbeat and receive, clears `_connection`, fails pending requests, closes the connection); `_receive_loop` 470–489 (leaves as soon as the stop event is set); `_recv_frame_or_stop` 491–516 (the stop-aware wait the new helper follows); `_dispatch_callback` 518–539 (a disconnect event sets `KICKED` and the stop event itself); `_execute` 817 and its `wait_for` at 861 — a reply is sent on the current connection and its acknowledgement is resolved by the receive loop, so a stopped receive loop means a reply cannot complete.

`backend/src/packages/harness/channels/qq/qq_runner.py`: module docstring 1–23 (lines 21–22: 关闭时取消 worker 并清空队列); `__init__` 81–110; `submit` 127–163 (refuses after a stop, 137–139); `request_stop` 165–167; `run` 169–190; `_shutdown_workers` 192–203 (cancel, gather, clear the queue, no count); `_worker_loop` 205–216. `backend/src/packages/harness/channels/whatsapp/whatsapp_runner.py`: the same shape — `request_stop` 192–194, `run` 196–219, `_shutdown_workers` 221–232, `_worker_loop` 234–245, `submit` 127–190 with the stop checks at 137 and 157.

`backend/src/app/main.py`: `_CHANNELS_STOP_TIMEOUT_SECONDS = 5.0` (260); `_startup_channels` from 576 (QQ runner at 882, WhatsApp runner at 923–927); `_startup_wecom_channel` 981–1041 (runner at 1027–1032, `reply_window_seconds=wecom.reply_window_seconds` is the shape a setting takes into a runner); `_stop_managed_channel_task` 1294–1315; `_log_channel_task_termination` from 1318 with seven registrations (865, 885, 904, 936, 1036, 1100, 1194); the scheduler hook registered at 1501 and called from `_shutdown_scheduler` (1586, the call at 1606), defined at 1620. No test refers to either hook.

`backend/src/packages/harness/core/background_tasks.py`: `register` 99–114; `shutdown` 150–205; `TaskRecord` at 217 is the file's precedent for a small record type. With `return_exceptions=True` the gather `shutdown` waits for completes only when every child is done, and `wait_for` cancels what it waits for on a timeout — so on `TimeoutError` every task of the round has finished; only tasks registered during the drain can remain (the existing `test_shutdown_timeout_force_cancels` shows it).

**The configuration key's surfaces.** `ServerConfig` (`backend/src/packages/harness/config/models.py:164`, env prefix `SERVER_`; fields `host` 191, `port` 192, `workers` 193, `cors_origins` 194, `admin_token_env` 201). The test root `backend/src/conftest.py` hard-overrides every key of the section (53–64). The example env template and the env table of `docs/backend/config.md` (line 46) are generated from `_ENV_SECTIONS` (`scripts/generate_examples_env.py:66–67` already lists `ServerConfig`) by `pixi run docs-truth`, which then runs the todo gate. The hand-written part of `config.md` that touches this section is 100–109 (多 worker 语义). A new source file under `backend/src/packages` needs a `[[probes]]` entry in `backend/red_manifest.toml` (the entries end at 498–512: `name`, `symbol`, `tests`). The gate that reads it, `scripts/red_probe.py`, takes the first segment after `::` of each test id as a top-level name of the test file — a case inside a class is written `tests/unit/test_x.py::TestX::test_y` — and then stubs the symbol and runs the listed cases: the probe holds when at least one of them fails.

**Tests that exist.** Baseline of the ten files the slice touches — `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run pytest src/tests/unit/test_wecom_client.py src/tests/unit/test_wecom_runner.py src/tests/unit/test_qq_runner.py src/tests/unit/test_whatsapp_runner.py src/tests/unit/test_core_background_tasks.py src/tests/unit/test_app_channels_lifespan.py src/tests/unit/test_app_qq_channels_lifespan.py src/tests/unit/test_app_wecom_channels_lifespan.py src/tests/unit/test_app_whatsapp_lifespan.py src/tests/unit/test_config_settings.py -q --asyncio-mode=auto` → **162 passed** (29 + 42 + 11 + 14 + 21 + 11 + 7 + 4 + 2 + 21). `test_wecom_runner.py`: `_runner` 86–124, `_text_frame` 127–160, `TestLifecycle.test_stop_propagates_to_client` 787–796 (asserts the client was stopped once the runner's task has finished — true under scheme A as well). `test_qq_runner.py`: `RecordingRouter` 42–57 (`received`, `started`, an optional hold), `test_stop_cancels_inflight_worker_and_clears_queue` 205–220. `test_whatsapp_runner.py`: the same case at 359–374. Fakes (`backend/src/tests/wecom_fakes.py`): `FakeWeComConnection` 111–241 (`commands_for` 210, `closed`, `subscribed_event`), `FakeWeComConnector` 244–291, `FakeRouter` 331–361 (`hold`), `FakeWeComClient` 364–430 (`run` 408–411 returns when stopped; `request_stop` 403–406). `tests/async_wait.py`: `wait_until` 20, `drain_loop` 45.

**The audit's word on this path** (`.omo/handoff/audit/VERDICTS.md`, the section "T30-A 要遵循的口径"; summary in `.omo/handoff/audit/oracle-result.md`): the bound is class B — not a function of the model's capability; one new key in `ServerConfig`, default 3.0, shared by the three runners; one cross-value check against the channel stop wait; the other stop numbers on the path are class B too and are left to a later slice so that the section is not taken through its six surfaces twice.

**The shelved material** (`.omo/handoff/t30a/`): `shelved-task-book.md` — the full design of T29, T31 and T32 with the arrangements of their cases and the fourteen-row matrix; `shelved-code.diff` — their implementation as it stood on `fix/stop-path-t29-t32` at `01b1859`; `shelved-tests-docs.diff`. None of the code files has changed on main since that branch forked.

### §0.3 Out of this slice

T28 (the heartbeat keeps its two stop mechanisms), the three remaining `ServerConfig` stop keys, the scheduler's drain timeout and the unused `shutdown` default (the audit's S3), `TaskQueue` and `core/cache.py` (a decision pending), the Telegram, Douyin, GUI WeChat and SmsForwarder runners (短信转发只进不出，不做；抖音 / GUI 微信另议), the compose `stop_grace_period` (deployment side).

---

## §1 Design decisions

### §1.1 T29 — the two stop windows (as shelved, plus the reviewer's P2)

**Handshake window.** In `_connect_and_serve`, between the connector call and the assignment of `_connection`: if the stop event is set, close the fresh connection and return. The `finally` of `run()` then reports `STOPPED`.

**Subscribe window.** `_execute` gains a keyword-only `stop_interrupts: bool = False`. When it is true the acknowledgement wait goes through a new private method `_await_ack_or_stop(future, wait_seconds)`, which races the future against `self._stop_event.wait()` with `asyncio.wait(..., FIRST_COMPLETED)` and a timeout — the shape of `_recv_frame_or_stop` — cancels and gathers the stop task in its `finally`, returns the future's result when it is done, raises `TimeoutError` when neither is, and otherwise raises a new private exception `_CommandWaitInterrupted`. `_execute` handles that exception next to its other handlers (remove the pending entry, cancel the future, re-raise) and `_subscribe` passes `stop_interrupts=True`. The heartbeat loop does not pass it.

**The forced-cancel branch (the second review's P2).** `_execute` also gets `except asyncio.CancelledError`: remove the pending entry, cancel the future, re-raise. Without it a cancel that lands in `_await_ack_or_stop` leaves a future that `_fail_pending` later sets an exception on, and nobody retrieves it.

**Why the interrupt needs no catch of its own:** the supervisor loop already leaves when any exception arrives while a stop is requested, and the per-connection `finally` already closes the connection — the shelved slice removed a dedicated catch after a mutation showed it did nothing.

### §1.2 The shared worker stop — `backend/src/packages/harness/channels/inbound_workers.py` (new)

```python
INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS: Final[float] = 3.0

async def next_inbound_or_stop(
    queue: asyncio.Queue[InboundMessageModel], stop_event: asyncio.Event
) -> InboundMessageModel | None: …

class WorkerStopOutcome: …  # finished: int, cancelled: int, dropped: int — the TaskRecord style

async def stop_inbound_workers(
    workers: list[asyncio.Task[None]],
    queue: asyncio.Queue[InboundMessageModel],
    *,
    timeout: float,
    channel: str,
) -> WorkerStopOutcome: …
```

- `next_inbound_or_stop` races `queue.get()` against `stop_event.wait()`; once the stop is requested it returns `None` — no message starts after a stop — and when the take had already completed at that moment it puts the message back, so that the stop's second drain counts it. A worker loop that receives `None` returns. Every wait it creates is cancelled and gathered before it returns.
- `stop_inbound_workers`, in this order: (1) drain the queue and count what it drops; (2) `asyncio.wait(workers, timeout=timeout)`; (3) cancel every worker still running; (4) gather them all with `return_exceptions=True`; (5) drain the queue again and count. Steps 2 to 4 sit in a `try` whose `finally` performs 3 and 4, so a cancellation that lands in the wait still collects the workers. It clears the caller's list. When the two counts add up to more than zero it writes one WARNING that names the channel and the number of messages that were queued and never started. `WorkerStopOutcome` carries `finished` (done, not cancelled), `cancelled` and `dropped`.
- `INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS` is the default of the three runners' constructor parameter; the configuration field's default is the same three seconds. The two are defined in layers that cannot import each other, so a same-value test keeps them equal.

**Why one module:** the three runners had three copies of the same shutdown, and the defect lived in all three; the audit records the bound as one key for the three ("同一上限"). **Why drain before the wait:** a message that has not started when the stop arrives must not start — an idle worker would otherwise take it during the wait; that is the user's wording for WhatsApp and QQ (队列中未开始的照旧丢弃并计数), and WeCom follows it so that no new generation begins inside the drain. **Why the second drain:** `submit` checks the stop event before it enqueues, but a call that passed the check just before the stop can land just after the first drain.

### §1.3 The WeCom runner — scheme A

- `request_stop()` sets the runner's own event and nothing else. Its docstring: 停止接单——在途回复的有界收尾与连接关闭由 `run()` 完成.
- `_handle_callback` begins with a stop check: once a stop is requested a callback frame is not enqueued, not deduplicated and registers no reply context — one DEBUG line with the command name.
- `run()`:

```python
self._client.set_callback_handler(self._handle_callback)
# workers as today
supervisor = asyncio.create_task(self._client.run(), name="wecom-supervisor")
stop_waiter = asyncio.create_task(self._stop_event.wait())
outcome: WorkerStopOutcome | None = None
try:
    await asyncio.wait({supervisor, stop_waiter}, return_when=asyncio.FIRST_COMPLETED)
    if stop_waiter.done() and not supervisor.done():
        outcome = await stop_inbound_workers(  # step 2 — the client is untouched
            self._workers, self._inbound_queue,
            timeout=self._worker_drain_timeout_seconds, channel="企微",
        )
        self._client.request_stop()             # step 3
        await supervisor                         # the supervisor is still running here
    supervisor.result()                           # re-raised as before
finally:
    stop_waiter.cancel()
    if not supervisor.done():
        supervisor.cancel()
    await asyncio.gather(stop_waiter, supervisor, return_exceptions=True)
    if self._workers:
        outcome = await stop_inbound_workers(   # supervisor ended first, or a forced cancel
            self._workers, self._inbound_queue, timeout=0.0, channel="企微",
        )
    logger.info("企微通道 runner 已停止: dropped_inbound={}, finished={}, cancelled={}, dropped_by_stop={}", …)
```

- `_worker_loop` takes its message from `next_inbound_or_stop(self._inbound_queue, self._stop_event)`; the queue holds `InboundMessageModel` only; `_shutdown_workers` and the sentinels are gone.
- The constructor gains keyword-only `worker_drain_timeout_seconds: float = INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS`, stored, with an `Args` line; a read-only property `worker_drain_timeout_seconds` exposes it for the assembly tests.
- The client is not changed by scheme A. During the drain its receive loop keeps resolving acknowledgements and its heartbeat keeps running; a stop request during the handshake or the subscribe wait is handled by T29 when step 3 arrives.

**Why the runner owns the sequence and not a hook inside the client:** the runner knows when its workers are done; the client should not call back into it. **Why `supervisor.result()`:** keeps the contract that a rejected subscription ends the runner's task with that exception. **Why zero on the supervisor-first path:** a kicked or failed supervisor has no connection to deliver through; waiting would only delay the shutdown.

### §1.4 The QQ and WhatsApp runners

- The constructor parameter and the property as in §1.3; `_worker_loop` uses `next_inbound_or_stop`; `_shutdown_workers` becomes a call of `stop_inbound_workers(..., timeout=self._worker_drain_timeout_seconds, channel="QQ" / "WhatsApp")`. `run()` and `submit` do not change.
- The module docstrings' sentence 关闭时取消 worker 并清空队列（会话级资源零残留）becomes 关闭时在途消息有界做完、未开始的丢弃并计数，队列清空（会话级资源零残留）; the docstrings of `request_stop` say the same.

### §1.5 The configuration key and the cross-value check

- `ServerConfig.shutdown_channel_worker_drain_seconds: float = Field(default=3.0, ge=0.0, description=…)` — env `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`; zero means no wait. `backend/src/conftest.py` hard-overrides it to `"3.0"` in the SERVER block. The generated template and table follow from the registry; the main agent regenerates them.
- `app/main.py`: the three constructions pass `worker_drain_timeout_seconds=settings.server.shutdown_channel_worker_drain_seconds`. At the top of `_startup_channels`, before any channel is assembled:

```python
if settings.server.shutdown_channel_worker_drain_seconds >= _CHANNELS_STOP_TIMEOUT_SECONDS:
    raise BusinessException(
        code=ErrorCode.CONFIG_INVALID,
        message=(…names the key, the value and the five-second wait…),
        details={"worker_drain_seconds": …, "channels_stop_timeout_seconds": …},
    )
```

**Why the check is at assembly and not on the model:** the five seconds is an application constant in this slice, and the configuration layer does not import the application; the audit leaves moving that constant to a later slice. A bound at or above the wait would let the application cancel the runner's task in the middle of its drain — the very defect scheme A removes. **Why `>=` and not a margin:** five seconds minus the bound must leave room for closing the connection; how much room that takes is not measured, so the rule states only what is certainly false.

### §1.6 T31 — one terminal log callback at registration (as shelved)

`register()` attaches `self._log_task_termination` after the discard callback: a task that ended with an exception is logged at ERROR with its name; completion and cancellation log nothing. In `app/main.py` the function `_log_channel_task_termination`, its seven registrations, the scheduler's hook `_log_scheduler_task_termination`, its registration and its explicit call in `_shutdown_scheduler` are deleted — each of those tasks is registered with the manager right before the hook was attached, so the manager's callback reports the same exception; `_shutdown_scheduler` returns at once for a task that is already done.

### §1.7 T32 — truthful shutdown counts, returned as well as logged (as shelved)

`ShutdownOutcome(waited, late_cancelled)` in the `TaskRecord` style, placed right after the manager class; `shutdown()` returns it. The body: no tasks → zero; `awaited = list(self._tasks)` as the snapshot and the number in the "等待 … 个" line; the same `wait_for(gather(*awaited, return_exceptions=True), timeout)`; on success `ShutdownOutcome(waited=len(awaited), late_cancelled=0)`; on `TimeoutError` the late tasks are those in the current set and not done — they can only have been registered during the wait — cancelled and gathered when there are any, with one WARNING that says the grace period timed out, that every task of the round has finished (the ones still running at the timeout were cancelled) and how many late tasks are being cancelled; `ShutdownOutcome(waited=len(awaited), late_cancelled=len(late))`, or `late_cancelled=0` with the same WARNING minus its last clause. No further line on the timeout path.

### §1.8 Documents

The implementer edits the cited text after reading the whole paragraph (LEDGER 15.3–15.4); the main agent regenerates the env table.

1. `docs/backend/channels.md`: the sentence at 122 about the backoff sleep (Telegram's cannot be interrupted by `request_stop`; WeCom's, Douyin's and GUI WeChat's can); the `优雅停机` row at about 880 and the two neighbouring rows — the WeCom stop in three steps, the handshake and subscribe windows, the bound from the configuration key, queued messages dropped and counted; the QQ and WhatsApp stop rows say that an in-flight message finishes within the bound and queued ones are dropped and counted.
2. `docs/backend/core.md` at about 256–258: the registration line gains the terminal callback; the timeout sentence says that the round's tasks have been cancelled and finished when the timeout fires and that only late-registered tasks are cancelled by the branch; the return value.
3. `docs/backend/config.md`: the generated table is regenerated; the hand-written part of the section gains one sentence naming the new key and the rule that it must stay below the channel stop wait.

---

## §2 Implementation checklist

### §2.1 New — `backend/src/packages/harness/channels/inbound_workers.py`

- §1.2 in full: the constant, `next_inbound_or_stop`, `WorkerStopOutcome`, `stop_inbound_workers`; `__all__` with the four names; a module docstring that states the five steps and why the queue is drained first.

### §2.2 `backend/src/packages/harness/channels/wecom/wecom_client.py`

- §1.1 in full: the handshake check, `_CommandWaitInterrupted`, `_await_ack_or_stop`, the `stop_interrupts` parameter, the `_CommandWaitInterrupted` and `CancelledError` branches of `_execute`, `_subscribe` passing it. Chinese Google-style docstrings on the new class and method and `Args` / `Raises` lines where signatures change.

### §2.3 `backend/src/packages/harness/channels/wecom/wecom_runner.py`

- §1.3 in full.

### §2.4 `backend/src/packages/harness/channels/qq/qq_runner.py`, `backend/src/packages/harness/channels/whatsapp/whatsapp_runner.py`

- §1.4 in full.

### §2.5 `backend/src/packages/harness/core/background_tasks.py`

- §1.6 and §1.7: the callback, `ShutdownOutcome`, the rewritten `shutdown`.

### §2.6 `backend/src/app/main.py`

- §1.5: the three constructor arguments and the cross-value check at the top of `_startup_channels`.
- §1.6: the two hooks deleted with their registrations and the explicit call.

### §2.7 `backend/src/packages/harness/config/models.py`, `backend/src/conftest.py`, `backend/red_manifest.toml`

- The `ServerConfig` field (§1.5); the hard override; two `[[probes]]` entries for the new module, one per public function — `stop_inbound_workers` with the six cases of `TestStopInboundWorkers`, `next_inbound_or_stop` with the three of `TestNextInboundOrStop` — each id carrying its class, and no case listed that does not call the function.

### §2.8 Tests — §3. `backend/src/tests/wecom_fakes.py`: `FakeWeComClient` gains `run_error: Exception | None` and a `fail_now` event — `run()` waits for the event and then raises; `FakeRouter` gains an `entered` event set when a handler starts.

### §2.9 Documents — §1.8. The main agent regenerates the two generated surfaces of the key: the env table of `docs/backend/config.md` with `cd backend && pixi run python ../scripts/generate_examples_env.py --sync-docs`, and the template `backend/.env.example` with `cd backend && pixi run gen-examples` (a task of `backend/`, not of the root). `pixi run docs-truth` only checks the table.

---

## §3 Tests

### §3.1 Targeted command (the implementer runs this, `cd backend && pixi run lint` and `pixi run typecheck` — nothing else)

```bash
cd backend && mkdir -p /dev/shm/aac-tmp && TMPDIR=/dev/shm/aac-tmp pixi run pytest \
  src/tests/unit/test_inbound_workers.py \
  src/tests/unit/test_wecom_client.py src/tests/unit/test_wecom_runner.py \
  src/tests/unit/test_qq_runner.py src/tests/unit/test_whatsapp_runner.py \
  src/tests/unit/test_core_background_tasks.py \
  src/tests/unit/test_app_channels_lifespan.py \
  src/tests/unit/test_app_qq_channels_lifespan.py \
  src/tests/unit/test_app_wecom_channels_lifespan.py \
  src/tests/unit/test_app_whatsapp_lifespan.py \
  src/tests/unit/test_config_settings.py -q --asyncio-mode=auto
```

Expected for the implementer: exit 0, `192 passed` — the 162 that exist today and the thirty added (§0.2 counts the ten files).

### §3.2 Cases

Every case is `async def`, waits through events (`wait_until`, `drain_loop`, `asyncio.wait_for` with a two-second budget; a real timeout only where the timeout is the subject, as in the existing `test_shutdown_timeout_force_cancels`), and asserts machine values — never log text. Log records are observed through a loguru sink that keeps `message.record` and filters by `record["level"].name` and `record["function"]`; where a case proves that nothing is logged, the sink captures every level. The fake connection sets `subscribed_event` once the subscribe acknowledgement is queued — the gate the WeCom cases wait on instead of polling.

**`tests/unit/test_inbound_workers.py`** (new) — a local harness: a coroutine that loops over `next_inbound_or_stop` and calls a handler that either records, waits on a gate, or counts its cancellation.

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_next_returns_the_message_when_the_queue_has_one` | one item queued, stop not requested | the item; the queue is empty |
| `test_next_returns_none_when_a_stop_is_requested_on_an_empty_queue` | empty queue, stop requested | `None` |
| `test_next_returns_none_when_a_stop_is_requested_and_a_message_is_queued` | one item queued and stop requested | `None`; the item is back in the queue |
| `test_stop_lets_an_inflight_worker_finish_and_ends_idle_workers` | two workers: one held in its handler, one idle; `stop_inbound_workers(timeout=2.0)` as a task; the gate opened during the wait; a sink captures every level | `finished == 2`, `cancelled == 0`, `dropped == 0`; the handler completed; the caller's list is empty; no WARNING |
| `test_stop_drops_a_queued_message_before_an_idle_worker_takes_it` | one worker held, one idle, one message queued; bound two seconds; gate opened during the wait | the queued message was never handled; `dropped == 1`; exactly one WARNING from `stop_inbound_workers` |
| `test_stop_cancels_a_worker_that_exceeds_the_bound` | one worker held for good; `timeout=0.0` | `cancelled == 1`, `finished == 0`; the handler saw its cancellation |
| `test_stop_counts_what_was_enqueued_during_the_wait` | one worker held; the stop as a task with a two-second bound; after `drain_loop()` one message is queued; the gate opened; the worker, done with its handler, finds the stop and returns without starting the new message | `dropped == 1`; the new message was never handled; the first was |
| `test_stop_cancelled_during_the_wait_still_cancels_the_worker` | one worker held; the stop as a task with a two-second bound; `drain_loop()`; the stop task is cancelled | the worker is cancelled; no task of the harness is left pending |
| `test_stop_without_workers_reports_the_dropped_count` | no workers; one message queued | `finished == 0`, `cancelled == 0`, `dropped == 1` |

**`tests/unit/test_wecom_client.py`**, class `TestSubscribeAndLifecycle` — the client is built like `_client()` with `request_timeout_seconds=30.0`:

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_stop_during_handshake_skips_subscribe_and_closes` | a wrapper around `FakeWeComConnector.__call__` sets an "entered" event and waits on a gate before returning the connection; `run()` started; "entered" awaited; `request_stop()`; the gate opened | `run()` returns within the budget with `task.exception() is None`; no subscribe command on the connection; the connection is closed; the state is `STOPPED`; one connector attempt |
| `test_stop_during_subscribe_wait_returns_without_error` | a wrapper that adds the subscribe command to the connection's `silent_commands` before returning it, so the acknowledgement never comes; `run()` started; wait until the subscribe command was sent; the one in-flight future taken from `client._pending`; `request_stop()` | `run()` returns within the budget with `task.exception() is None`; the connection is closed; the state is `STOPPED`; no ERROR record whose function is `_subscribe`; the captured future is cancelled and `client._pending` is empty |
| `test_cancel_during_subscribe_wait_cancels_the_inflight_future` | the same wrapper and start; the future taken; the run task cancelled | the future is cancelled; `client._pending` is empty |

`test_stop_during_subscribe_wait_returns_without_error` and `test_cancel_during_subscribe_wait_cancels_the_inflight_future` await `connector.connected_event` before they take the first connection — it does not exist before the first connection attempt.

`test_subscribe_rejection_raises` keeps passing unchanged.

**`tests/unit/test_wecom_runner.py`**, class `TestLifecycle` — a local `_ReplyRouter` holds each message on a gate, then calls `client.send_markdown_reply(callback_req_id="cb-req-1", …)` through the real client, counting sends, send failures and cancellations. The real client is built as in `test_wecom_client.py` with `request_timeout_seconds=2.0`; a frame reaches it through `connection.push(make_callback_frame(body))` with the body of `_text_frame`. **The wait for "the worker holds the message" is an event, not an empty queue**: the routers set an `entered` event when a handler starts (`FakeRouter` in the fakes module, the local routers too), and the cases wait on it. The queue becomes empty the moment the take completes — before the worker has decided whether a stop request arrived with it — so `pending_inbound == 0` is not a signal that the reply is in flight; under the stop-first rule a stop that lands in that window makes the worker put the message back and leave, and a case that waited on the queue would then measure the wrong thing.

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_stop_keeps_the_client_until_inflight_replies_finish` | one worker; the first message held, a second queued; `runner.request_stop()`; while the gate is closed: the client's state read; the gate opened | while closed: `client.stop_requested is False`, the connection is open, the runner's task is not done; after: one reply command on the connection, `_ReplyRouter.sent == 1`, `cancelled == 0`; the runner's task finishes within the budget; then `client.stop_requested is True`, the connection is closed, the state is `STOPPED`; `runner.pending_inbound == 0` |
| `test_stop_cancels_a_reply_that_exceeds_the_bound` | the same with `worker_drain_timeout_seconds=0.0`; the gate never opened | the task finishes within the budget; no reply command; `cancelled == 1`; the client is stopped and the connection closed afterwards; exactly one WARNING from `stop_inbound_workers` |
| `test_stop_drops_callbacks_arriving_after_the_stop` | `FakeWeComClient` and `FakeRouter`; `request_stop()`; then `client.emit_frame(_text_frame())`; the task awaited | `router.received == []`; `runner.pending_inbound == 0` |
| `test_supervisor_failure_stops_workers_at_once` | `FakeWeComClient` with `run_error=RuntimeError("boom")` — its `run()` waits for the fake's `fail_now` event before it raises; a held `FakeRouter`; `worker_drain_timeout_seconds=5.0`; one frame emitted; the router's `entered` awaited; then `fail_now` set | `runner.run()` raises `RuntimeError`; the task ends within the two-second budget; `router` saw one cancellation; `client.stop_requested is False` — a failed supervisor is not stopped by the runner |
| `test_forced_cancel_during_the_drain_collects_workers_and_supervisor` | the real client; one held reply; `request_stop()`; `drain_loop()`; the runner's task cancelled | the worker saw its cancellation; the fake connection is closed; no task named `wecom-supervisor` remains |

`test_stop_propagates_to_client` keeps its final assertion and gains one in the middle, with a held `FakeRouter` so that a reply is in flight: right after `request_stop()` the client is not yet stopped.

**`tests/unit/test_qq_runner.py`** and **`tests/unit/test_whatsapp_runner.py`** — `RecordingRouter` counts the cancellations it sees. In each file:

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_stop_lets_the_inflight_message_finish_and_drops_the_queued` (rewritten from `test_stop_cancels_inflight_worker_and_clears_queue`) | one worker held, a second message queued; `request_stop()`; the gate opened while the stop is awaited | the handled list holds exactly the first message; `pending_inbound == 0`; exactly one WARNING from `stop_inbound_workers` |
| `test_stop_cancels_a_handler_that_exceeds_the_bound` | `worker_drain_timeout_seconds=0.0`; one held message; `request_stop()` | nothing handled; one cancellation seen; `pending_inbound == 0` |

**`tests/unit/test_core_background_tasks.py`**:

| Case | Class | Arrangement and action | Expected |
|---|---|---|---|
| `test_failed_registered_task_logs_error_once` | `TestBackgroundTaskManagerRegistration` | a sink for ERROR records whose function is `_log_task_termination`; a registered task that raises `RuntimeError`; the task awaited and the callbacks run | exactly one record, level ERROR |
| `test_cancelled_and_completed_tasks_log_nothing` | same | one task that completes and one that is cancelled; every level captured | no record |
| `test_shutdown_reports_the_tasks_it_waited_for` | `TestBackgroundTaskManagerShutdown` | three quick tasks | `outcome.waited == 3`, `outcome.late_cancelled == 0` |
| `test_shutdown_timeout_cancels_tasks_registered_during_the_drain` | same | one hanging task that registers a second hanging task once it runs; `shutdown(timeout=0.05)` | `outcome.waited == 1`, `outcome.late_cancelled == 1`; the late task is cancelled |
| `test_shutdown_without_tasks_reports_zero` | same | a fresh manager | `waited == 0`, `late_cancelled == 0` |

**The assembly** — one case in each of the three channel lifespan files and one in the generic one:

| File | Case | Expected |
|---|---|---|
| `test_app_qq_channels_lifespan.py` | `test_runner_receives_the_configured_worker_drain_bound` — the server section built with the key at 1.5; the app started | `app.state.channels_qq_runner.worker_drain_timeout_seconds == 1.5` |
| `test_app_wecom_channels_lifespan.py` | the same name for the WeCom runner — the file's `FakeWeComRunner` stands in for the real one, which would open a connection; it stores the keyword argument the assembly passes | `app.state.channels_wecom_runner.worker_drain_timeout_seconds == 1.5` |
| `test_app_whatsapp_lifespan.py` | the same name for the WhatsApp runner | `app.state.channels_whatsapp_runner.worker_drain_timeout_seconds == 1.5` |
| `test_app_channels_lifespan.py` | `test_worker_drain_bound_not_below_the_channel_stop_wait_is_rejected` — the server section with the key at 5.0 and a channel enabled; `startup_app_state`; then `shutdown_app_state` | `BusinessException` with `CONFIG_INVALID`; the message names the key; the shutdown is idempotent |
| `test_app_channels_lifespan.py` | `test_a_crashed_channel_task_is_reported_once` — the shape of `test_inflight_crash_harvested_during_shutdown_wait`; a sink for every record | exactly one ERROR record in the window, and its function is `_log_task_termination` — a hook that was kept would add a second one from another function |
| `test_app_channels_lifespan.py` | `test_hanging_task_cancelled_after_bounded_wait` (rewritten) — it lowers the channel stop wait to 0.05, which the new check would reject against the default bound; its settings now carry the key at 0.0 | unchanged: the task is cancelled after the bounded wait |
| `test_config_settings.py` | `test_server_worker_drain_bound_defaults_to_three_seconds` — the hard override of the key removed first, so that the field's default is what takes effect | the effective value, the field's default and `INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS` are all `3.0` |

### §3.3 Mutation matrix (one row per clause of §1; listed before the implementation; observed by the main agent with a local executor, then reverted)

Codes: W1–W9 are the cases of `test_inbound_workers.py` in the order of §3.2; C1–C3 the three client cases; R1–R5 the five runner cases; P is `test_stop_propagates_to_client`; Q1–Q2 and H1–H2 the QQ and WhatsApp cases; B1–B5 the five manager cases; A1–A5 the five assembly cases in their order above; S1 the settings case.

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | no command after a stop in the handshake window | `wecom_client`: the check after the connector removed | C1 |
| 2 | the subscribe wait is interrupted by a stop | `wecom_client`: `_execute` always takes the plain `wait_for` | C2 |
| 3 | a cancel leaves no unretrieved future | `wecom_client`: the `CancelledError` branch removed | C3 |
| 4 | the take is where a worker honours a stop | `inbound_workers`: `next_inbound_or_stop` always `queue.get()` | W2, W4, W5, W7; W3; and the nineteen cases of `test_wecom_runner.py` that stop the runner within a two-second budget — with the stop ignored, every stop waits for the bound |
| 5 | the stop wins a tie | `inbound_workers`: the take wins when it has completed | W3, W7 |
| 6 | the queue is drained when there are no workers | `inbound_workers`: the first drain removed | W9 — with workers present the stop-first take already keeps an idle worker from a queued message, which is why W5 stays green here and no row of its own pins it |
| 7 | the wait is bounded | `inbound_workers`: `timeout=None` | W6; and the four cases of a reply or a handler that exceeds the bound — H2, Q2, R2, R4 — whose budgets expire when nothing cancels a stuck worker |
| 8 | stragglers are cancelled | `inbound_workers`: the cancel loop removed, gather kept | W6, W8 — both bounded at two seconds; without the cancel neither wait ends — and the five cases of the bound: H2, Q2, R2, R4, R5 |
| 9 | and collected | `inbound_workers`: neither cancel nor gather for pending workers | W6, W8, and the five cases of the bound — H2, Q2, R2, R4, R5 |
| 10 | what arrives during the wait is counted | `inbound_workers`: the second drain removed | W7 |
| 11 | the drop is reported | `inbound_workers`: the WARNING removed | W5, R2, Q1, H1 |
| 12 | and only when something was dropped | `inbound_workers`: the WARNING written unconditionally | W4 |
| 13 | a cancel in the wait still collects | `inbound_workers`: the `try/finally` removed | W8 |
| 14 | the counts are measured | `inbound_workers`: `finished` computed from the cancelled workers | W4, W6 |
| 15 | the client is not stopped by `request_stop` | `wecom_runner`: `request_stop` calls `client.request_stop()` again | R1, P, R5 |
| 16 | the client is stopped after the drain | `wecom_runner`: the order of the drain and `client.request_stop()` swapped | R1; and P, which reads the client right after the stop |
| 17 | callbacks after the stop are not queued | `wecom_runner`: the stop check in `_handle_callback` removed | R3 |
| 18 | a supervisor that ends first means no wait | `wecom_runner`: the `finally` uses the configured bound instead of zero | R4 |
| 19 | its exception is re-raised | `wecom_runner`: `supervisor.result()` replaced by `await supervisor` inside a `try/except Exception` | R4 |
| 20 | a forced cancel collects the supervisor | `wecom_runner`: the supervisor not cancelled in the `finally` | R5 |
| 21 | and the workers | `wecom_runner`: the workers not stopped in the `finally` | R5 |
| 22 | QQ: in flight finishes | `qq_runner`: workers cancelled before the helper's wait | Q1 |
| 23 | QQ: within the bound | `qq_runner`: the helper called with `timeout=0.0` | Q1 |
| 24 | QQ: queued dropped | `qq_runner`: `_shutdown_workers` no longer calls the helper's drain (the call removed, queue left) | Q1 |
| 25 | WhatsApp: in flight finishes | `whatsapp_runner`: as row 22 | H1 |
| 26 | WhatsApp: within the bound | `whatsapp_runner`: as row 23 | H1 |
| 27 | WhatsApp: queued dropped | `whatsapp_runner`: as row 24 | H1 |
| 28 | the default is three seconds | `models.py`: the field's default changed to `1.0` | S1 |
| 29 | the two defaults agree | `inbound_workers`: the constant changed to `2.0` | S1 |
| 30 | QQ receives the setting | `main.py`: the QQ construction without the argument | A1 |
| 31 | WeCom receives it | `main.py`: the WeCom construction without the argument | A2 |
| 32 | WhatsApp receives it | `main.py`: the WhatsApp construction without the argument | A3 |
| 33 | the bound is checked | `main.py`: the cross-value check removed | A4 |
| 34 | at the boundary | `main.py`: `>=` replaced by `>` | A4 |
| 35 | a crash is reported once | `main.py`: `_log_channel_task_termination` kept with one registration | A5 |
| 36 | a failed task is logged at registration | `background_tasks`: the callback not attached | B1; and A5, which counts that callback's line |
| 37 | only failures | `background_tasks`: the callback logs cancelled tasks too | B2 |
| 38 | the waited count is a snapshot | `background_tasks`: `awaited` is the live set | B3, B4 |
| 39 | late tasks are cancelled | `background_tasks`: the timeout branch does not cancel them | B4 |
| 40 | late means registered during the drain | `background_tasks`: `late` computed from `awaited` | B4 |
| 41 | no tasks is a zero outcome | `background_tasks`: the early return reports `waited=1` | B5 |
| 42 | the runner drains before it closes | the probe of §0.2 re-run on the implementation: the reply frame count with a held reply | 1 reply frame, 0 workers cancelled |
| 43 | the bound rescues fast replies only | the probe with the bound at 0.0 | 0 reply frames, 1 cancellation, one WARNING |
| 44 | the real router delivers during the drain | a probe with the real `ChannelRouter` on a fake chat service whose reply is gated: the reply reaches the fake connection before the client is stopped | reply command 1; ERROR records 0 |

Rows 42–44 are observed by the main agent with the probe, not by the unit executor.

### §3.4 Observed

Rows 1–41 were run by the main agent with a local executor (`.omo/handoff/t30a/mutate.py`; not in the repository) on the final tree: each row applied to one file with its anchor required to match exactly once, the eleven test files run without fail-fast under a limit, the file restored and its digest compared, the working tree's status compared before and after. Every row was red, and every failure was in the stated set or in the explained one. The sets in §3.3 are the observed ones; the list written before the implementation differed in ten rows and was corrected here — row 4 (W8 stays green; W3 and nineteen cases of `test_wecom_runner.py` go red), row 5 (the rule itself was reversed, §7), row 6 (W5 stays green; W9 is the pin), rows 7, 8 and 9 (the cases of the bound), row 14 (W6 as well), row 15 (R4 stays green — it never calls `request_stop` before the failure — and R5 goes red), row 16 (P as well), row 36 (A5 as well).

The probes (`.omo/handoff/t30a/probe_stop.py` and `probe_router.py`), five rounds each, identical within a scenario; before = main `ce7b0c7`, after = this tree:

| Probe | Before (§0.2) | After |
|---|---|---|
| row 44 — the real router, a reply in flight, stop, then the gate | the client stopped and the connection closed before the gate; reply commands 0; no log | the client not stopped and the connection open before the gate; reply commands 1; ERROR 0, WARNING 0 |
| row 42 — the runner, a reply in flight and one queued, stop, the gate opened at once | the reply frame written but its send cancelled; one message and one sentinel left in the queue; no log | reply frames 1; sent 1; cancelled 0; the queue empty |
| row 43 — the same with the bound at 0.0 | not measured | stop in 0.4 ms; reply frames 0; cancelled 1; one WARNING; the queue empty; ERROR 0 |
| the bound at 3.0 and the gate never opened | stop in 0.2 ms; nothing logged | stop in 3000.4 ms; reply frames 0; cancelled 1; one WARNING; the queue empty; ERROR 0 |

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 192 passed |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` (after the assertion baseline refresh and the regeneration of the env table) | exit 0 |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | clean |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0; every `harness/channels` and `harness/core` group ≥ 80 % |
| Configuration surfaces | `pixi run conftest-env`, `pixi run docs-truth`, `pixi run surface-check` as the `gates` chain runs them | exit 0 each; the example template and `docs/backend/config.md` list the new key |
| Mutations | §3.3 | every row red for the stated reason |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice stop-path-t30a` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "A stop request that lands during the WeCom handshake no longer sends a subscribe command, and one that lands while the subscribe acknowledgement is pending interrupts that wait instead of timing out as a rejection. The WeCom runner stops in three steps: it stops accepting, lets in-flight replies finish within `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS` (default 3 s) while the connection and the receive loop stay up, and only then stops the client; a reply that needs longer is cancelled at the bound and counted, without an error line. The QQ and WhatsApp runners give an in-flight message the same bound and drop the queued ones with one warning that counts them. A background task that ends with an exception is logged when it ends, once; the shutdown counts in the log and in the returned record are measured."

---

## §5 Risks and mitigations

1. **Three seconds may be shorter than a generation.** The bound rescues fast replies; a slow one is still cancelled, now at a known point and counted. It is configurable for that reason, and the audit's estimate is unmeasured — the acceptance runs both a fast and a slow reply.
2. **The runner's task now takes up to three seconds longer to stop when a reply is in flight.** Intended (the user's decision), bounded, and below the application's five-second wait; the cross-value check keeps any configured bound below it.
3. **A message that has not started is dropped, where the shelved design would have let idle workers process it.** Intended: no new generation begins inside the drain, and the drop is counted and reported.
4. **The application cancels the runner's task when a stop lands in a handshake that does not return.** Unchanged from today: the handshake is not interrupted by a stop (the user's remedy is the check after it), and the application's five-second wait ends the task; the `finally` now collects the workers and the supervisor on that path.
5. **Every registered task now logs on failure, and two application hooks are gone.** Tasks that failed silently before produce one ERROR line; the hooks' INFO line for a cancelled channel task is superseded by the warning `_stop_managed_channel_task` already writes.
6. **`shutdown` changes its return type.** Callers ignore the value; strict mypy confirms.
7. **The supervisor runs as a nested task of the runner.** A forced cancel must collect it; the case and rows 20–21 pin that.
8. **A generation that finishes after the bound was cancelled still wrote nothing.** The cancellation lands inside the router's generation or the client's send; the reply context expires with the runner.

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new test is `async def`; no sleep-and-hope — a real timeout only where the timeout mechanism is the subject of the case.
- **1.5 / 15.x**: Google-style Chinese docstrings; no metadata in comments (no date, no slice or ledger identifier such as T30 / stop-path, no review reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- **16**: evidence files stay in `docs/evidence/` (git-ignored); nothing there is created by the implementer.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `gates`, `docs-truth`, or any gate other than the named commands — the main agent does that.
- Do **not** create any file other than `backend/src/packages/harness/channels/inbound_workers.py` and `backend/src/tests/unit/test_inbound_workers.py`.
- **Whitelist (edit only these)**: `backend/src/packages/harness/channels/inbound_workers.py` (new), `backend/src/packages/harness/channels/wecom/wecom_client.py`, `backend/src/packages/harness/channels/wecom/wecom_runner.py`, `backend/src/packages/harness/channels/qq/qq_runner.py`, `backend/src/packages/harness/channels/whatsapp/whatsapp_runner.py`, `backend/src/packages/harness/core/background_tasks.py`, `backend/src/app/main.py`, `backend/src/packages/harness/config/models.py` (the `ServerConfig` field only), `backend/src/conftest.py` (the one hard override), `backend/red_manifest.toml` (the two probe entries), `backend/src/tests/wecom_fakes.py`, `backend/src/tests/unit/test_inbound_workers.py` (new), `test_wecom_client.py`, `test_wecom_runner.py`, `test_qq_runner.py`, `test_whatsapp_runner.py`, `test_core_background_tasks.py`, `test_app_channels_lifespan.py`, `test_app_qq_channels_lifespan.py`, `test_app_wecom_channels_lifespan.py`, `test_app_whatsapp_lifespan.py`, `test_config_settings.py`, `docs/backend/channels.md`, `docs/backend/core.md`, `docs/backend/config.md` (the hand-written sentence only).
- **Out of scope**: every other module — the heartbeat loop of `wecom_client.py`, the Telegram / Douyin / GUI WeChat / SmsForwarder runners, `scheduler.py`, the other stop constants of `app/main.py` — `docs/LEDGER.md`, `scripts/.assertion_baseline.json`, `scripts/.scale_baseline.json`, `frontend/`.
- The shelved material under `.omo/handoff/t30a/` may be read for the designs of T29, T31 and T32 and for the arrangements of their cases; it must not be applied by patch or by git.

---

## §7 Review record

### Main-agent review before Oracle

The delivery was read against this book before any gate was run: thirty cases added and four rewritten inside the whitelist, `192 passed`, lint and typecheck clean. The implementer reported six points where the book and the code disagreed; each was judged on the code, and the outcome is below.

| # | Finding | Resolution |
|---|---|---|
| 1 | §1.3's code block called `supervisor.result()` while the supervisor was still running — it raises `InvalidStateError` instead of re-raising the supervisor's exception. | The implementer's `await supervisor` before `result()` is right; the book's block corrected. |
| 2 | The book's tie-break — the message wins when a message and a stop are ready together — contradicted its own rule that no message starts after a stop, and W7's arrangement could not hold under it. The implementer kept the rule and bent the case into a real two-second wait. | Root fix, in the rule: the stop wins. `next_inbound_or_stop` returns `None` once the stop is requested, and when the take had already completed it puts the message back so that the second drain counts it. W3 flipped, W7's arrangement restored, rows 4 and 5 rewritten. The module's docstrings follow. |
| 3 | The new rule exposed a race in five WeCom runner cases: they took "the queue is empty" as "the worker holds the message". The queue empties the moment the take completes — before the worker knows whether a stop arrived with it. Two went red at once. A third, `test_supervisor_failure_stops_workers_at_once`, had passed by scheduling order only: the fake's `run()` raised at once, so the runner's cleanup could cancel the worker before it entered the handler, and the case waited for a queue that the first drain itself emptied. | The routers expose an `entered` event, set when a handler starts; the cases wait on it. The fake client's `run()` raises only after a `fail_now` event, so the reply is in flight when the supervisor fails. Six consecutive runs green. |
| 4 | W4 had no sink, so row 12 could not fail it. | The implementer's no-WARNING assertion kept; the book's table corrected. |
| 5 | `test_hanging_task_cancelled_after_bounded_wait` lowers the channel stop wait to 0.05 s, which the new check rejects against the default bound. | Its settings carry the key at 0.0; no assertion weakened. Listed as the fourth rewritten case. |
| 6 | C2/C3 await `connected_event` before taking the first connection; the WeCom lifespan assembly case asserts on the file's `FakeWeComRunner`, which stores the keyword argument the assembly passes. | Kept; the book says so. |
| 7 | Rows 28 and 35 stayed green on the first pass of the matrix — blind spots in two cases. S1 read the hard-overridden env value, not the field's default; A5 counted only the records of one function, so a second ERROR from a kept hook was invisible. | S1 removes the override and reads `model_fields[...].default` as well; A5 counts every ERROR record in the window and then names the function. Both rows red since. |
| 8 | Rows 8 and 20 hung until the executor's limit: the waits in W8 and R5 had no bound. | Both bounded at two seconds; the rows now fail inside the budget. |
| 9 | Eight further rows differed from the pre-implementation list in which cases go red: 7, 8, 9, 16 and 36 fail the cases of the bound, P or A5 as well; 6 and 14 are pinned by other cases than listed (W9; W6); 15 loses R4 and gains R5. | Same mechanisms; listed in §3.3. The first drain turned out to be pinned by W9 alone, since the stop-first take already keeps an idle worker from a queued message. |
| 10 | The gates chain stopped at the red-probe gate: the delivery's registration named nine cases without their class, three of them cases that never call `stop_inbound_workers`, and one of a case renamed since. | Two entries, one per public function of the new module, each listing only the cases that call it. Both probes red through assertion failures — six and three, no collection error. |
| 11 | The book named `pixi run docs-truth` as the regeneration of the env table; it only checks. The table is written by `--sync-docs` and the template `backend/.env.example` by `gen-examples`, a task of `backend/`. The first coverage run failed on the template's drift. | Both surfaces regenerated; §2.9 states the two commands. |

### Oracle reviews

Recorded when they happen.
