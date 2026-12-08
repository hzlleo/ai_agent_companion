# Task book — the stop path of the channel runners: three steps, in-flight replies finished (T29 + T30 scheme A + T31 + T32)

## Summary (12 lines)

1. Scope: ledger T29–T32 as the user decided them. T29: a stop request during the WeCom handshake or the subscribe wait no longer sends a command, waits for a timeout or reports a rejection. T30, scheme A: the WeCom runner stops in three steps — stop accepting, let in-flight replies finish while the connection and the receive loop stay up (bounded), then close; the same worker stop is folded into the WhatsApp and QQ runners. T31: a background task that ends with an exception is logged when it ends. T32: the shutdown counts are measured and returned. Branch `fix/stop-path-t30a` on main `ce7b0c7`; slice name `stop-path-t30a`. The slice absorbs the shelved branch `fix/stop-path-t29-t32`, whose T29, T31 and T32 implementations were reviewed twice; its T30 implementation was shown not to deliver what it claimed and is replaced here.
2. Why the shelved T30 could not work: the runner's `request_stop()` stops the client at once; the client's receive loop exits and the connection closes before the runner's workers are awaited — measured again on this tree (§0.2): an in-flight reply is cancelled outright today. Under the shelved sentinel-first drain the reply would have finished only to fail to send, as that slice's second review showed with the real router.
3. Scheme A in the runner: `request_stop()` only stops accepting (the runner's own stop); `run()` awaits either the client's supervisor or the stop request; on a stop request it finishes the in-flight workers within the bound while the client is untouched, and only then calls `client.request_stop()` and awaits the supervisor. When the supervisor ends first — kicked, rejected, failed, before the stop request or during the drain — the workers are cancelled at once and the supervisor's exception is re-raised as today.
4. One worker stop for three runners: a new module `channels/inbound_workers.py` holds `InboundStop` (the stop request and the ledger of messages taken but never delivered), `next_inbound_or_stop` (the stop-aware take a worker loop uses) and `stop_inbound_workers` (four steps: bounded wait → cancel those still running → gather → drain the queue, add the ledger, count once; one WARNING with the count when it is not zero, one INFO with the outcome). WeCom, QQ and WhatsApp use all three; WeCom loses its `None` sentinels.
5. The bound is a configuration key, as the limit audit classified it: `ServerConfig.shutdown_channel_worker_drain_seconds` — env `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`, default 3.0 — passed to the three runners at assembly; one assembly-time check rejects a value that is not below the channel stop wait, which stays the constant five seconds in this slice.
6. What three seconds means: an in-flight reply completes a whole generation and its send. A generation usually takes longer than that on the deployment machine (the audit's estimate; not measured) — the bound rescues fast replies and cancels slow ones at the bound, counted and without a false error; that is why it is configurable.
7. T31 and T32 as shelved: `register()` attaches one terminal callback (ERROR for an exception, nothing for completion or cancellation); `shutdown()` counts from a snapshot, logs what happened, returns `ShutdownOutcome`; the app-level hooks that would now duplicate the manager's lines are removed.
8. Tests: thirty-eight cases are added and four rewritten across eleven files, with a new file for the shared module; the core case runs the real client on fake transport and proves that a reply is sent during the drain and that the client is stopped only afterwards. Eight of the thirty-eight and a conservation probe were added after the first review, which found that the first shape of the take could lose an accepted message (§7).
9. Not changed: the heartbeat loop and the backoff (ledger T28), the kicked state, the five-second channel stop wait and the other stop numbers (left to the audit's later slice), the Telegram, Douyin, GUI WeChat and SmsForwarder runners, any wire format.
10. Out of this slice: the audit's other findings on this path — the three remaining `ServerConfig` stop keys, the scheduler's drain timeout, the `shutdown` default that nobody uses — and the dead `TaskQueue` / `core/cache.py` decision.
11. The matrix has fifty-one rows — forty-eight on the unit cases, three on probes, one of them a conservation check on the real QQ and WhatsApp runners; the acceptance runs the real `ChannelRouter` as the audit asked.
12. Commits as landed: ledger first (`c7d80c5`), then this book, the first delivery (`3d28140`), the fixes of the first review with this record, the review records; the LEDGER slice record last.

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

class InboundStop:
    """The stop request and the ledger of messages taken but never delivered."""
    event: asyncio.Event
    undelivered: list[InboundMessageModel]
    def set(self) -> None: …
    def is_set(self) -> bool: …
    async def wait(self) -> bool: …

async def next_inbound_or_stop(
    queue: asyncio.Queue[InboundMessageModel], stop: InboundStop
) -> InboundMessageModel | None: …

class WorkerStopOutcome: …  # finished: int, cancelled: int, dropped: int — the TaskRecord style

async def stop_inbound_workers(
    workers: list[asyncio.Task[None]],
    queue: asyncio.Queue[InboundMessageModel],
    *,
    timeout: float,
    channel: str,
    stop: InboundStop,
    abort_on: asyncio.Task[None] | None = None,
) -> WorkerStopOutcome: …
```

- **Where a message can be when the stop is requested.** In the queue; taken off the queue but not yet delivered to its handler; or delivered — in flight, entitled to the bounded wait. The first review measured the previous shape of this module losing messages of the second kind (§7): a message put back into a bounded queue can meet a full queue, and the put-back hands it to the next idle worker's take, which may be cancelled before it decides. So the second kind never goes back to the queue. `InboundStop` is the stop request and, on the same object, the ledger of such messages — `undelivered` — which the take and the stop share. The three runners hold one instead of a bare `asyncio.Event`.
- `next_inbound_or_stop`: when the stop is already requested it returns `None` at once and leaves the queue alone. Otherwise it races `queue.get()` against `stop.wait()`; once the take has completed it looks at `stop.is_set()` again before delivering — decided at the moment of the decision, not on the set `asyncio.wait` returned — and does not deliver once the stop is requested. Between the function returning a message and the first line of the handler there is no suspension, so delivered means started. On every exit on which it holds a message and does not deliver it — a cancellation landing at any of its suspension points included — the message goes to `stop.undelivered`; the two waits it creates are cancelled and gathered on the normal paths and cancelled on the cancellation path.
- `stop_inbound_workers`, four steps: (1) the bounded wait for the workers, `asyncio.wait(workers, timeout=timeout)`; with `abort_on` given — the WeCom supervisor — the wait also ends when that task ends, because a connection that is gone can no longer deliver a reply; with no workers there is no wait at all, `abort_on` or not; (2) cancel every worker still running; (3) gather them all with `return_exceptions=True` — by then every worker has handed over what it held; (4) drain the queue, add the ledger, count once, clear both. Steps 2 to 4 sit in the `finally`, so a cancellation that lands in the wait still cancels and collects the workers and still counts; one that lands in step 3 — after the wait has already ended — ends the stop before the count (§5.9). It clears the caller's list on every path but that one. One WARNING names the channel and the count when it is not zero; one INFO always carries the outcome, for all three runners — the QQ and WhatsApp `run()` lines used to say nothing about a message cancelled at the bound. `WorkerStopOutcome` carries `finished` (done, not cancelled), `cancelled` and `dropped`.
- On the abort path the wait is a `gather` wrapper that is **never cancelled**: when the wait ends — by the bound or by the abort task — the workers are left to the collect step, which cancels them in the same synchronous stretch, and the wrapper completes by itself once they do. There is one cancel site. The first fix cancelled the wrapper, and a cancelled gather ends with a `CancelledError` exception rather than in the cancelled state; nobody retrieved it, and the main agent's probe found the event loop reporting "exception was never retrieved" once per run with a reply cancelled at the bound — invisible to every case. A retrieval callback closed that; the second review showed the cancel itself to be redundant and the only source of that exception (§7), so both are gone and the class of defect with them. The cases keep their assertion that the loop reports nothing.
- `INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS` is the default of the three runners' constructor parameter; the configuration field's default is the same three seconds. The two are defined in layers that cannot import each other, so a same-value test keeps them equal.

**Why one module:** the three runners had three copies of the same shutdown, and the defect lived in all three; the audit records the bound as one key for the three ("同一上限"). **Why one count at the end and no drain before the wait:** the first review showed that both reasons the first drain claimed were false — the take already refuses a queued message once the stop is requested, and no producer has an `await` between its stop check and its `put_nowait`, so no call can straddle the stop; on every reachable path the first drain was dead weight. What the count has to cover is the queue and the ledger, and both are complete only once the workers are collected.

### §1.3 The WeCom runner — scheme A

- `request_stop()` sets the runner's own stop — `self._stop.set()` — and nothing else. Its docstring: 停止接单——在途回复的有界收尾与连接关闭由 `run()` 完成.
- `_handle_callback` begins with a stop check: once a stop is requested a callback frame is not enqueued, not deduplicated and registers no reply context — one DEBUG line with the command name.
- `run()`:

```python
self._client.set_callback_handler(self._handle_callback)
# workers as today
supervisor = asyncio.create_task(self._client.run(), name="wecom-supervisor")
stop_waiter = asyncio.create_task(self._stop.wait())
try:
    await asyncio.wait({supervisor, stop_waiter}, return_when=asyncio.FIRST_COMPLETED)
    if stop_waiter.done() and not supervisor.done():
        await stop_inbound_workers(               # step 2 — the client is untouched
            self._workers, self._inbound_queue,
            timeout=self._worker_drain_timeout_seconds, channel="企微",
            stop=self._stop, abort_on=supervisor,  # a supervisor that ends here ends the wait
        )
        self._client.request_stop()                 # step 3
        await supervisor                            # the supervisor is still running here
    supervisor.result()                             # re-raised as before
finally:
    stop_waiter.cancel()
    if not supervisor.done():
        supervisor.cancel()
    await asyncio.gather(stop_waiter, supervisor, return_exceptions=True)
    if self._workers:
        await stop_inbound_workers(                 # supervisor ended first, or a forced cancel
            self._workers, self._inbound_queue, timeout=0.0, channel="企微", stop=self._stop,
        )
    logger.info("企微通道 runner 已停止: dropped_inbound={}", self._dropped_inbound)
```

- `_worker_loop` takes its message from `next_inbound_or_stop(self._inbound_queue, self._stop)`; the queue holds `InboundMessageModel` only; `_shutdown_workers` and the sentinels are gone.
- The constructor gains keyword-only `worker_drain_timeout_seconds: float = INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS`, stored, with an `Args` line; a read-only property `worker_drain_timeout_seconds` exposes it for the assembly tests.
- The client is not changed by scheme A. During the drain its receive loop keeps resolving acknowledgements and its heartbeat keeps running; a stop request during the handshake or the subscribe wait is handled by T29 when step 3 arrives.
- The `run()` docstring lists the three steps as the user decided them — stop accepting; the connection and the receive loop stay until the workers are done; then the client is stopped and the supervisor awaited — and names the two paths that are not the three steps: a supervisor that ended before the stop request, and a forced cancel.

**Why the runner owns the sequence and not a hook inside the client:** the runner knows when its workers are done; the client should not call back into it. **Why `await supervisor` before `supervisor.result()`:** the supervisor is still running after the drain; `result()` on a pending task raises `InvalidStateError` instead of the supervisor's exception. **Why `abort_on`:** a supervisor that dies during the drain — kicked, a rejected reconnect, any failure — leaves no connection to deliver through; without it the runner waits the whole bound for nothing (the first review measured 599.8 ms against a 0.6 s bound, §7). **Why zero on the supervisor-first path:** a kicked or failed supervisor has no connection to deliver through; waiting would only delay the shutdown. **Why no outcome variable in the runner:** the helper writes the outcome itself, once, on every path; the runner's `else WorkerStopOutcome(0, 0, 0)` of the first delivery was unreachable and is gone.

### §1.4 The QQ and WhatsApp runners

- The constructor parameter and the property as in §1.3; the bare stop event becomes an `InboundStop`; `_worker_loop` uses `next_inbound_or_stop`; `_shutdown_workers` becomes a call of `stop_inbound_workers(..., timeout=self._worker_drain_timeout_seconds, channel="QQ" / "WhatsApp", stop=self._stop)`. `run()` and `submit` do not change otherwise — every `self._stop_event` became `self._stop`.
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

**Why the check is at assembly and not on the model:** the five seconds is an application constant in this slice, and the configuration layer does not import the application; the audit leaves moving that constant to a later slice. A bound at or above the wait would let the application cancel the runner's task in the middle of its drain — the very defect scheme A removes. The message formats the constant once, in both places where it appears — the first delivery wrote 「5 秒」 literally and then the constant, which under a test's 0.05 s override read "须小于通道停机等待 5 秒（当前 3.0s ≥ 0.05s". **Why `>=` and not a margin:** the close of the connection is not bounded by the margin but by the application's wait and its forced cancel. The first review measured it on a loopback with the project's `open_websocket_connection`: a healthy peer closes in 0.3 ms; a half-dead peer takes 10.01 s — the websockets library's `close_timeout`, which the client does not set — longer than any margin below five seconds whatever the bound. So the margin need not be measured for the check to be right, and that ten-second timeout belongs with the audit's later slice.

### §1.6 T31 — one terminal log callback at registration (as shelved)

`register()` attaches `self._log_task_termination` after the discard callback: a task that ended with an exception is logged at ERROR with its name; completion and cancellation log nothing. In `app/main.py` the function `_log_channel_task_termination`, its seven registrations, the scheduler's hook `_log_scheduler_task_termination`, its registration and its explicit call in `_shutdown_scheduler` are deleted — each of those tasks is registered with the manager right before the hook was attached, so the manager's callback reports the same exception; `_shutdown_scheduler` returns at once for a task that is already done.

### §1.7 T32 — truthful shutdown counts, returned as well as logged (as shelved)

`ShutdownOutcome(waited, late_cancelled)` in the `TaskRecord` style, placed right after the manager class; `shutdown()` returns it. The body: no tasks → zero; `awaited = list(self._tasks)` as the snapshot and the number in the "等待 … 个" line; the same `wait_for(gather(*awaited, return_exceptions=True), timeout)`; on success `ShutdownOutcome(waited=len(awaited), late_cancelled=0)`; on `TimeoutError` the late tasks are those in the current set and not done — they can only have been registered during the wait — cancelled and gathered when there are any, with one WARNING that says the grace period timed out, that every task of the round has ended (the ones still running at the timeout had been sent a cancellation — a task that swallows it ends its own way) and how many late tasks are being cancelled; `ShutdownOutcome(waited=len(awaited), late_cancelled=len(late))`, or `late_cancelled=0` with the same WARNING minus its last clause. No further line on the timeout path. The success line says that the round's tasks have ended, not that they "exited naturally": the first review showed the old wording counting a task that had failed in the grace period (§7).

### §1.8 Documents

The implementer edits the cited text after reading the whole paragraph (LEDGER 15.3–15.4); the main agent regenerates the env table.

1. `docs/backend/channels.md`: the sentence at 122 about the backoff sleep (Telegram's cannot be interrupted by `request_stop`; WeCom's, Douyin's and GUI WeChat's can); the `优雅停机` row at about 880 and the two neighbouring rows — the WeCom stop in three steps, the handshake and subscribe windows, the bound from the configuration key, messages not started dropped and counted (in the queue or just taken), the outcome's INFO line, and a supervisor that ends during the drain ending the wait; the QQ and WhatsApp stop passages say that an in-flight message finishes within the bound and queued ones are dropped and counted, and name the WARNING and the INFO line.
2. `docs/backend/core.md` at about 256–258: the registration line gains the terminal callback; the timeout sentence says that the round's tasks have been sent a cancellation and have all ended when the timeout fires — a task that swallows the cancellation ends its own way — and that only late-registered tasks are cancelled by the branch; the return value.
3. `docs/backend/config.md`: the generated table is regenerated; the hand-written part of the section gains one sentence naming the new key, the three runners it covers — WeCom, QQ, WhatsApp — and the rule that it must stay below the channel stop wait. The field's description names the same three, and the template's comment line is regenerated from it.

---

## §2 Implementation checklist

### §2.1 New — `backend/src/packages/harness/channels/inbound_workers.py`

- §1.2 in full: the constant, `InboundStop`, `next_inbound_or_stop`, `WorkerStopOutcome`, `stop_inbound_workers`; `__all__` with the five names; a module docstring that states where a message can be at a stop, the four steps, and why a taken message goes to the ledger and not back to the queue.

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

- The `ServerConfig` field (§1.5), its description naming WeCom, QQ and WhatsApp; the hard override; two `[[probes]]` entries for the new module, one per public function — `stop_inbound_workers` with eight cases of `TestStopInboundWorkers`, `next_inbound_or_stop` with four of `TestNextInboundOrStop` and the case that hands a message to the stop — each id carrying its class, and no case listed that does not call the function.

### §2.8 Tests — §3. `backend/src/tests/wecom_fakes.py`: `FakeWeComClient` gains `run_error: Exception | None` and a `fail_now` event — `run()` waits for the event and then raises; `FakeRouter` gains an `entered` event set when a handler starts. Two shared helpers under `tests/` (LEDGER 1.7 — the first delivery had six copies of the loguru sink): `tests/log_capture.py` with `capture_log_records()`, a context manager that keeps every record's `message.record`; and, in `tests/async_wait.py`, `capture_loop_exceptions()` with `unretrieved_exceptions()` for the event loop's exception reports.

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

Expected on the final tree: exit 0, `200 passed` — the 162 that existed before the slice and the thirty-eight added (§0.2 counts the ten files); the first delivery had thirty of them.

### §3.2 Cases

Every case is `async def`, waits through events (`wait_until`, `drain_loop`, `asyncio.wait_for` with a two-second budget — five in the QQ and WhatsApp files, whose `_WAIT_TIMEOUT` is 5.0; a real timeout only where the timeout is the subject, as in the existing `test_shutdown_timeout_force_cancels`), and asserts machine values — never log text. Log records are observed through the shared `capture_log_records()` (`tests/log_capture.py`), which keeps `message.record`; the cases filter by `record["level"].name` and `record["function"]`, and where a case proves that nothing is logged the sink captures every level. The event loop's own exception reports are captured with `capture_loop_exceptions()` (`tests/async_wait.py`) in the cases whose path once held a cancelled gather — T10, R2, R5 and R6 — and there `unretrieved_exceptions()` must come back empty. The fake connection sets `subscribed_event` once the subscribe acknowledgement is queued — the gate the WeCom cases wait on instead of polling.

**`tests/unit/test_inbound_workers.py`** (new) — a local harness: a coroutine that loops over `next_inbound_or_stop` and calls a handler that either records, waits on a gate, or counts its cancellation; and a queue subclass whose `get()` sets a `taken` event right after it removes a message. `taken` is the pin for the window between the take and the delivery: `Event.set()` runs inside the take task before that task completes, so the test's wakeup is queued ahead of the worker's, and the test's next line — `stop.set()` or `worker.cancel()` — runs first in every run.

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_next_returns_the_message_when_the_queue_has_one` | one item queued, stop not requested | the item; the queue is empty; the ledger is empty |
| `test_next_returns_none_when_a_stop_is_requested_on_an_empty_queue` | empty queue, stop requested | `None` |
| `test_next_leaves_the_message_when_a_stop_is_requested_first` | one item queued, the stop requested before the call | `None`; the item is still in the queue; the ledger is empty |
| `test_a_worker_holding_a_message_hands_it_to_the_stop_when_cancelled` | one worker; the message taken, `taken` awaited; the worker cancelled before it resumed | `CancelledError`; the handler never ran; the ledger holds exactly that message; the queue is empty |
| `test_stop_lets_an_inflight_worker_finish_and_ends_idle_workers` | two workers: one held in its handler, one idle; `stop_inbound_workers(timeout=2.0)` as a task; the gate opened during the wait; a sink captures every level | `finished == 2`, `cancelled == 0`, `dropped == 0`; the handler completed; the caller's list is empty; no WARNING |
| `test_stop_drops_a_queued_message_before_an_idle_worker_takes_it` | one worker held, one idle, one message queued; bound two seconds; gate opened during the wait | the queued message was never handled; `dropped == 1`; exactly one WARNING from `stop_inbound_workers` |
| `test_stop_cancels_a_worker_that_exceeds_the_bound` | one worker held for good; `timeout=0.0` | `cancelled == 1`, `finished == 0`; the handler saw its cancellation |
| `test_stop_counts_what_was_enqueued_during_the_wait` | one worker held; the stop as a task with a two-second bound; after `drain_loop()` one message is queued; the gate opened; the worker, done with its handler, finds the stop and returns without starting the new message | `dropped == 1`; the new message was never handled; the first was |
| `test_stop_cancelled_during_the_wait_still_cancels_and_counts` | one worker held and one message queued; the stop as a task with a two-second bound; `drain_loop()`; the stop task cancelled | `CancelledError`; the worker is cancelled; the queue is empty; exactly one WARNING — the count is written although the stop itself was cancelled |
| `test_stop_without_workers_reports_the_dropped_count` | no workers; one message queued | `finished == 0`, `cancelled == 0`, `dropped == 1` |
| `test_a_stop_requested_right_after_the_take_is_not_delivered` | one worker; the message taken; then `stop.set()`; then `stop_inbound_workers(timeout=2.0)` | the handler never ran; `dropped == 1`, `finished == 1`; one WARNING; the queue is empty; the ledger is empty after the count |
| `test_bound_zero_with_two_workers_counts_the_taken_message` | two workers idle; one message put and taken by the first; then `stop.set()`; `stop_inbound_workers(timeout=0.0)` | the handler never ran; `dropped == 1`; one WARNING |
| `test_a_taken_message_is_counted_even_when_the_queue_is_full` | a queue of two; one message taken, then two more put, so the queue is full again; then `stop.set()`; the stop with a two-second bound | the handler never ran; `dropped == 3`; the queue is empty |
| `test_the_abort_task_ends_the_wait` | one worker held; `stop_inbound_workers(timeout=5.0, abort_on=<a task waiting on a gate>)` as a task; `drain_loop()`; the gate opened | the task is not done before the gate; `finished == 0`, `cancelled == 1`; the handler saw its cancellation; no exception reported as never retrieved |
| `test_the_outcome_is_logged_once_per_stop` | one worker held and one message queued; the gate opened during the wait | exactly one INFO record whose function is `stop_inbound_workers` |

The three shapes the first review measured as losses are T7, T8 and T9: a stop requested one loop batch after the take; bound zero with a second idle worker; a queue refilled to full after the take (§7).

**`tests/unit/test_wecom_client.py`**, class `TestSubscribeAndLifecycle` — the client is built like `_client()` with `request_timeout_seconds=30.0`:

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_stop_during_handshake_skips_subscribe_and_closes` | a wrapper around `FakeWeComConnector.__call__` sets an "entered" event and waits on a gate before returning the connection; `run()` started; "entered" awaited; `request_stop()`; the gate opened | `run()` returns within the budget with `task.exception() is None`; no subscribe command on the connection; the connection is closed; the state is `STOPPED`; one connector attempt |
| `test_stop_during_subscribe_wait_returns_without_error` | a wrapper that adds the subscribe command to the connection's `silent_commands` before returning it, so the acknowledgement never comes; `run()` started; wait until the subscribe command was sent; the one in-flight future taken from `client._pending`; `request_stop()` | `run()` returns within the budget with `task.exception() is None`; the connection is closed; the state is `STOPPED`; no ERROR record whose function is `_subscribe`; the captured future is cancelled and `client._pending` is empty |
| `test_cancel_during_subscribe_wait_cancels_the_inflight_future` | the same wrapper and start; the future taken; the run task cancelled | the future is cancelled; `client._pending` is empty |

`test_stop_during_subscribe_wait_returns_without_error` and `test_cancel_during_subscribe_wait_cancels_the_inflight_future` await `connector.connected_event` before they take the first connection — it does not exist before the first connection attempt.

`test_subscribe_rejection_raises` keeps passing unchanged.

**`tests/unit/test_wecom_runner.py`**, class `TestLifecycle` — a local `_ReplyRouter` holds each message on a gate, then calls `client.send_markdown_reply(callback_req_id="cb-req-1", …)` through the real client, counting sends, send failures and cancellations. The real client is built as in `test_wecom_client.py` with `request_timeout_seconds=2.0`; a frame reaches it through `connection.push(make_callback_frame(body))` with the body of `_text_frame`. **The wait for "the worker holds the message" is an event, not an empty queue**: the routers set an `entered` event when a handler starts (`FakeRouter` in the fakes module, the local routers too), and the cases wait on it. The queue becomes empty the moment the take completes — before the worker has decided whether a stop request arrived with it — so `pending_inbound == 0` is not a signal that the reply is in flight; under the stop-first rule a stop that lands in that window makes the worker hand the message to the ledger and leave, and a case that waited on the queue would then measure the wrong thing.

| Case | Arrangement and action | Expected |
|---|---|---|
| `test_stop_keeps_the_client_until_inflight_replies_finish` | one worker; the first message held, a second queued; `runner.request_stop()`; while the gate is closed: the client's state read; the gate opened | while closed: `client.stop_requested is False`, the connection is open, the runner's task is not done; after: one reply command on the connection, `_ReplyRouter.sent == 1`, `cancelled == 0`; the runner's task finishes within the budget; then `client.stop_requested is True`, the connection is closed, the state is `STOPPED`; `runner.pending_inbound == 0` |
| `test_stop_cancels_a_reply_that_exceeds_the_bound` | the same with `worker_drain_timeout_seconds=0.0`; the gate never opened | the task finishes within the budget; no reply command; `cancelled == 1`; the client is stopped and the connection closed afterwards; exactly one WARNING from `stop_inbound_workers`; no exception reported as never retrieved |
| `test_stop_drops_callbacks_arriving_after_the_stop` | `FakeWeComClient` and `FakeRouter`; `request_stop()`; then `client.emit_frame(_text_frame())`; the task awaited | `router.received == []`; `runner.pending_inbound == 0` |
| `test_supervisor_failure_stops_workers_at_once` | `FakeWeComClient` with `run_error=RuntimeError("boom")` — its `run()` waits for the fake's `fail_now` event before it raises; a held `FakeRouter`; `worker_drain_timeout_seconds=5.0`; one frame emitted; the router's `entered` awaited; then `fail_now` set | `runner.run()` raises `RuntimeError`; the task ends within the two-second budget; `router` saw one cancellation; `client.stop_requested is False` — a failed supervisor is not stopped by the runner |
| `test_forced_cancel_during_the_drain_collects_workers_and_supervisor` | the real client; one held reply; `request_stop()`; `drain_loop()`; the runner's task cancelled | the worker saw its cancellation; the fake connection is closed; no task named `wecom-supervisor` remains; no exception reported as never retrieved |
| `test_a_supervisor_that_ends_during_the_drain_ends_the_wait` | `FakeWeComClient` with `run_error=RuntimeError("boom")`; a held `_CountingRouter`; `worker_drain_timeout_seconds=5.0`; `request_stop()`; `drain_loop()` — the task is not done; then `fail_now` set | the task raises `RuntimeError` within the two-second budget — it does not wait the bound; `router.cancelled == 1`; no exception reported as never retrieved |
| `test_cancel_without_a_stop_collects_inflight_workers` | the real client; one held reply; no stop requested; the runner's task cancelled | `CancelledError`; `runner.stop_requested is False`; the worker saw its cancellation; the fake connection is closed; no task named `wecom-supervisor` remains |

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
| `test_app_channels_lifespan.py` | `test_a_crashed_channel_task_is_reported_once` — a `GatedCrashRunner` whose `run()` raises only once the case releases it; the sink is attached after startup; then the release, `wait_until(task.done())`, `drain_loop()`, and the shutdown | exactly one ERROR record in the window, and its function is `_log_task_termination` — a hook that was kept would add a second one from another function. No real time: the first delivery used `DelayedCrashRunner`'s 50 ms sleep, which happened to end after the sink was attached (§7) |
| `test_app_channels_lifespan.py` | `test_hanging_task_cancelled_after_bounded_wait` (rewritten) — it lowers the channel stop wait to 0.05, which the new check would reject against the default bound; its settings now carry the key at 0.0 | unchanged: the task is cancelled after the bounded wait |
| `test_config_settings.py` | `test_server_worker_drain_bound_defaults_to_three_seconds` — the hard override of the key removed first, so that the field's default is what takes effect | the effective value, the field's default and `INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS` are all `3.0` |

### §3.3 Mutation matrix (one row per clause of §1; written before the implementation, rewritten after the first review; observed by the main agent with a local executor, then reverted)

Codes: N1–N4 the four cases of `TestNextInboundOrStop` and T1–T11 the eleven of `TestStopInboundWorkers`, in the order of §3.2; C1–C3 the three client cases; R1–R7 the seven runner cases (R5 the forced cancel during the drain, R6 the supervisor that ends during the drain, R7 the cancel without a stop); P is `test_stop_propagates_to_client`; Q1–Q2 and H1–H2 the QQ and WhatsApp cases; B1–B5 the five manager cases; A1–A5 the five assembly cases in their order above; S1 the settings case.

| Row | Clause | Mutation | Must fail |
|---|---|---|---|
| 1 | no command after a stop in the handshake window | `wecom_client`: the check after the connector removed | C1 |
| 2 | the subscribe wait is interrupted by a stop | `wecom_client`: `_execute` always takes the plain `wait_for` | C2 |
| 3 | a cancel leaves no unretrieved future | `wecom_client`: the `CancelledError` branch removed | C3 |
| 4 | the delivery is decided on the stop at the moment of the decision | `inbound_workers`: the `not stop.is_set()` condition of the delivery removed | T7, T8, T9 |
| 5 | a stop that precedes the take leaves the message in the queue | `inbound_workers`: the early return removed | N3 |
| 6 | a held message is handed over on every exit that does not deliver it | `inbound_workers`: the hand-over in the `finally` removed | T7, T8, T9, N4 |
| 7 | the wait is bounded when no abort task is given | `inbound_workers`: `asyncio.wait(workers)` without a timeout | T3, R4, R7, Q2, H2 |
| 8 | and when one is | `inbound_workers`: the abort path's wait with `timeout=None` | R2 |
| 9 | stragglers are cancelled | `inbound_workers`: the cancel loop of the collect step removed, gather kept | T3, T5, T10, Q2, H2, R2, R4, R5, R6, R7 — it is the only cancel site |
| 10 | and collected | `inbound_workers`: neither cancel nor gather in the collect step | T3, T5, T10, Q2, H2, R2, R4, R5, R6, R7 |
| 11 | what is left in the queue is counted at the end | `inbound_workers`: the final drain removed, the ledger alone counted | T2, T4, T5, T6, T9, Q1, H1, R1, R2 |
| 12 | and so is what the take handed over | `inbound_workers`: the ledger not counted | T7, T8, T9 |
| 13 | the ledger is cleared once counted | `inbound_workers`: `undelivered.clear()` removed | T7, T8 |
| 14 | the drop is reported | `inbound_workers`: the WARNING removed | T2, T5, T7, T8, R2, Q1, H1 |
| 15 | the outcome leaves a line | `inbound_workers`: the INFO removed | T11 |
| 16 | the counts are measured | `inbound_workers`: `finished` computed from the cancelled workers | T1, T3; and T7, T10, which read `finished` |
| 17 | steps 2–4 run even when the stop itself is cancelled | `inbound_workers`: the `try/finally` unfolded into a sequence | T5 |
| 18 | the abort task ends the wait | `inbound_workers`: the abort task left out of the wait | T10, R6 |
| 19 | the client is not stopped by `request_stop` | `wecom_runner`: `request_stop` calls `client.request_stop()` again | R1, P, R5 |
| 20 | the client is stopped after the drain | `wecom_runner`: the order of the drain and `client.request_stop()` swapped | R1; and P, R5, which read the client or the task right after the stop |
| 21 | callbacks after the stop are not queued | `wecom_runner`: the stop check in `_handle_callback` removed | R3 |
| 22 | a supervisor that ended before the stop means no wait | `wecom_runner`: the `finally` uses the configured bound instead of zero | R4, R7 |
| 23 | its exception is re-raised | `wecom_runner`: `supervisor.result()` wrapped in `try/except Exception: pass` | R4 |
| 24 | a forced cancel collects the supervisor | `wecom_runner`: the supervisor not cancelled in the `finally` | R5, R7 |
| 25 | and the workers | `wecom_runner`: the workers not stopped in the `finally` | R4, R7 |
| 26 | a supervisor that ends during the drain ends the wait | `wecom_runner`: `abort_on` not passed | R6 |
| 27 | QQ: in flight finishes | `qq_runner`: workers cancelled before the helper's wait | Q1 |
| 28 | QQ: within the bound | `qq_runner`: the helper called with `timeout=0.0` | Q1 |
| 29 | QQ: what is not started is counted | `qq_runner`: the helper replaced by the old cancel-and-clear | Q1 |
| 30 | WhatsApp: in flight finishes | `whatsapp_runner`: as row 27 | H1 |
| 31 | WhatsApp: within the bound | `whatsapp_runner`: as row 28 | H1 |
| 32 | WhatsApp: what is not started is counted | `whatsapp_runner`: as row 29 | H1 |
| 33 | the default is three seconds | `models.py`: the field's default changed to `1.0` | S1 |
| 34 | the two defaults agree | `inbound_workers`: the constant changed to `2.0` | S1 |
| 35 | QQ receives the setting | `main.py`: the QQ construction without the argument | A1 |
| 36 | WeCom receives it | `main.py`: the WeCom construction without the argument | A2 |
| 37 | WhatsApp receives it | `main.py`: the WhatsApp construction without the argument | A3 |
| 38 | the bound is checked | `main.py`: the cross-value check removed | A4 |
| 39 | at the boundary | `main.py`: `>=` replaced by `>` | A4 |
| 40 | a crash is reported once | `main.py`: `_log_channel_task_termination` kept with one registration | A5 |
| 41 | a failed task is logged at registration | `background_tasks`: the callback not attached | B1; and A5, which counts that callback's line |
| 42 | only failures | `background_tasks`: the callback logs cancelled tasks too | B2 |
| 43 | the waited count is a snapshot | `background_tasks`: `awaited` is the live set | B3, B4 |
| 44 | late tasks are cancelled | `background_tasks`: the timeout branch does not cancel them | B4 |
| 45 | late means registered during the drain | `background_tasks`: `late` computed from `awaited` | B4 |
| 46 | no tasks is a zero outcome | `background_tasks`: the early return reports `waited=1` | B5 |
| 47 | the gather wrapper of the abort path is not cancelled | `inbound_workers`: `every_worker.cancel()` put back after the wait — a cancelled gather ends with a `CancelledError` exception nobody retrieves | T10, R2, R6 — the loop's report, captured; R5 is cancelled inside the wait and never reaches that line |
| 48 | no in-flight workers means no wait | `inbound_workers`: the early return removed | T6 — the plain wait would then call `asyncio.wait` on an empty set; with an `abort_on` an empty gather is already complete, so that shape returns at once either way (a case for it could not fail, and was not kept) |
| 49 | every accepted message is accounted for | the conservation probe on the real QQ and WhatsApp runners — 1000 rounds each at bound 3.0 and at 0.0, with random worker counts, queue sizes, holds and stop offsets | LOST 0 in all four, handled twice 0, accepted after stop 0, leftover tasks 0; the shape before the fix of the first review lost 2 and 108 of 500 |
| 50 | the runner drains before it closes | the probe of §0.2 re-run on the implementation | as §3.4 |
| 51 | the real router delivers during the drain | the probe with the real `ChannelRouter` | reply command 1 before the client is stopped; ERROR 0; no exception never retrieved |

Rows 49–51 are observed by the main agent with the probes, not by the unit executor.

### §3.4 Observed

Rows 1–48 were run by the main agent with a local executor (`.omo/handoff/t30a/mutate.py`; not in the repository) on the final tree, after the fixes of the second review: each row applied to one file with its anchor required to match exactly once, the eleven test files run in a process group of their own without fail-fast under a limit, the file restored and its digest compared, the working tree's status compared before and after — `rows=48 rows_mismatched=0`, every row restored clean. The reviewer of the second round ran the forty-seven rows that existed then, and row 47 four more times. The executor kills the whole process group when a row exceeds its limit; until it did, a row that hung left its pytest process behind — four were found and terminated after the first review.

How the sets moved, in order. The first pass on the first delivery corrected ten rows of the list written before it (§7, row 9); the first review showed that list wrong in one more place — its row 21 named R5 where the case that failed was R4 — which is why R7 exists. After the fix of the first review, six rows differed from what the main agent wrote before running them (row 7 — R7 goes through the wait without an abort task; rows 9 and 10 — which cases see which cancel site; row 16 — T7 and T10 read `finished`; row 20 — R5 as well as P; row 23 — R6's exception surfaces at `await supervisor`). After the fix of the second review, three more — rows 9, 10 and 47: rows 9 and 10 gained R2, R5 and R6, and row 9 T10, because the collect step is now the only cancel site; row 47 changed its meaning — it used to remove the retrieval callback, it now puts the wrapper's cancel back — and lost R5, which is cancelled inside the wait and never reaches that line. Row 7's anchor moved with the code; its set did not change. A case added for row 48 — no workers, an abort task pending, a five-second bound — could not fail: an empty `gather` is already complete, so the wait returns at once with or without the early return; it was removed before it could be shipped as a test that cannot fail, and the row is pinned by T6, whose plain wait would otherwise call `asyncio.wait` on an empty set. A row added after the first review for R6's exception stayed green and was dropped: `supervisor.result()` follows the `if` in both branches, so one mutation cannot hide the exception.

The probes (`.omo/handoff/t30a/probe_conservation.py` — the first reviewer's stress probe, kept; `probe_stop.py`; `probe_router.py`); before = main `ce7b0c7`, after = this tree:

| Probe | Before | After |
|---|---|---|
| row 49 — conservation on the real QQ and WhatsApp runners, 1000 rounds × two bounds each | not measured on main; on the first delivery, 500 rounds: 2 lost at bound 3.0 and 108 at bound 0.0, on each runner | LOST 0, handled twice 0, accepted after stop 0, leftover tasks 0, runner not finished 0 — in all four, on the tree of the first fix and again after the second |
| row 51 — the real router, a reply in flight, stop, then the gate | the client stopped and the connection closed before the gate; reply commands 0; no log | the client not stopped and the connection open before the gate; reply commands 1; ERROR 0, WARNING 0 |
| row 50 — the runner, a reply in flight and one queued, stop, the gate opened at once | the reply frame written but its send cancelled; one message and one sentinel left in the queue; no log | reply frames 1; sent 1; cancelled 0; the queue empty |
| the bound at 0.0 and the gate never opened | not measured on main | stop in 0.4 ms; reply frames 0; cancelled 1; one WARNING; the queue empty; ERROR 0 |
| the bound at 3.0 and the gate never opened | stop in 0.2 ms; nothing logged | stop in 3000.4–3000.5 ms; reply frames 0; cancelled 1; one WARNING; the queue empty; ERROR 0 |
| the event loop's exception reports, every scenario | not looked at | none — no "exception was never retrieved" in any run, on either tree. On the tree between the two fixes — the wrapper cancelled, no callback yet — one per run with a reply cancelled at the bound: ten tracebacks in five rounds |

---

## §4 Acceptance (machine-checkable; main agent)

| Check | Command | Expected |
|---|---|---|
| Unit (targeted) | §3.1 | exit 0, 200 passed |
| Conservation | `cd backend && PYTHONPATH=src pixi run python ../.omo/handoff/t30a/probe_conservation.py 1000` | LOST 0 in all four runs |
| Repo gates | `TMPDIR=/dev/shm/aac-tmp pixi run gates` (after the assertion baseline refresh and the regeneration of the env table) | exit 0 |
| Static | `cd backend && pixi run lint`; `pixi run typecheck` | clean |
| Coverage gate | `cd backend && TMPDIR=/dev/shm/aac-tmp pixi run coverage-gates` | exit 0; every `harness/channels` and `harness/core` group ≥ 80 % |
| Configuration surfaces | `pixi run conftest-env`, `pixi run docs-truth`, `pixi run surface-check` as the `gates` chain runs them | exit 0 each; the example template and `docs/backend/config.md` list the new key |
| Mutations | §3.3 | every row red for the stated reason |
| Full chain | `cd backend && TMPDIR=/dev/shm/aac-tmp VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice stop-path-t30a` | 8/8 PASS on the final tree |

Acceptance narrative for the LEDGER: "A stop request that lands during the WeCom handshake no longer sends a subscribe command, and one that lands while the subscribe acknowledgement is pending interrupts that wait instead of timing out as a rejection. The WeCom runner stops in three steps: it stops accepting, lets in-flight replies finish within `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS` (default 3 s) while the connection and the receive loop stay up, and only then stops the client; a reply that needs longer is cancelled at the bound and counted, without an error line. The QQ and WhatsApp runners give an in-flight message the same bound and drop the queued ones with one warning that counts them. A message the runners accepted before a stop is handled, counted as dropped, or cancelled in flight — a thousand rounds on each of QQ and WhatsApp at both bounds lose none. A background task that ends with an exception is logged when it ends, once; the shutdown counts in the log and in the returned record are measured."

---

## §5 Risks and mitigations

1. **Three seconds may be shorter than a generation.** The bound rescues fast replies; a slow one is still cancelled, now at a known point and counted. It is configurable for that reason, and the audit's estimate is unmeasured — the acceptance runs both a fast and a slow reply.
2. **The runner's task now takes up to three seconds longer to stop when a reply is in flight.** Intended (the user's decision), bounded, and below the application's five-second wait; the cross-value check keeps any configured bound below it.
3. **A message that has not started is dropped, where the shelved design would have let idle workers process it.** Intended: no new generation begins inside the drain, and the drop is counted and reported.
4. **The application cancels the runner's task when a stop lands in a handshake that does not return.** Unchanged from today: the handshake is not interrupted by a stop (the user's remedy is the check after it), and the application's five-second wait ends the task; the `finally` now collects the workers and the supervisor on that path.
5. **Every registered task now logs on failure, and two application hooks are gone.** Tasks that failed silently before produce one ERROR line; the hooks' INFO line for a cancelled channel task is superseded by the warning `_stop_managed_channel_task` already writes.
6. **`shutdown` changes its return type.** Callers ignore the value; strict mypy confirms.
7. **The supervisor runs as a nested task of the runner.** A forced cancel must collect it; rows 24 and 25 and the cases R5 and R7 pin that.
8. **A generation that finishes after the bound was cancelled still wrote nothing.** The cancellation lands inside the router's generation or the client's send; the reply context expires with the runner.
9. **A cancellation that lands in the collection step** — after the wait has already ended by the bound or by the abort task — ends the stop before the count, the WARNING and the INFO: the workers are cancelled, the queue is not drained. It is the *first* cancellation that does this, not a second one; the first wording of this risk named a second one, which `_stop_managed_channel_task` never issues (§7, round 2, N1). Reachable only when a worker is still unwinding when the application's five seconds are up — a handler that takes at least five seconds minus the bound to absorb its cancellation, two seconds with the default. The collection is not shielded; the docstrings of the module say which cancellation still counts and which does not. The count is lost on QQ, on WhatsApp and on a bare call of the helper; on WeCom, `run()`'s `finally` makes a second stop on the workers still listed, and that one writes the WARNING and the INFO (§7, round 3).
10. **One cancel site.** The collect step cancels the in-flight workers on every path; the first fix also cancelled the `gather` wrapper of the abort path, which the second review showed to be redundant (§7, N2). With it gone, the module cancels no gather and leaves none unretrieved — the gathers it does cancel, in the collect step and on the take's cancellation path, are awaited — and the cases' assertion that the loop reports no unretrieved exception is a guard against bringing the wrapper's cancel back (row 47).

---

## §6 Discipline (verbatim constraints for implementers)

- Hard constraints `docs/LEDGER.md` §2 constraints 1.1-1.19, 2.1-2.3, 3.1-3.6, 4.1-4.3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15.1-15.4, 16-20 apply in full.
- **3.4 / 3.6**: touch only the whitelist below, run only the commands named in §3.1, run **no** git commands, no stash, and never run concurrently with another implementer.
- **1.4 / 4.1**: every new test is `async def`; no sleep-and-hope — a real timeout only where the timeout mechanism is the subject of the case.
- **1.5 / 15.x**: Google-style Chinese docstrings; no metadata in comments (no date, no slice or ledger identifier such as T30 / stop-path, no review reference); read the whole docstring or comment block before editing it; no mechanical replacement.
- **16**: evidence files stay in `docs/evidence/` (git-ignored); nothing there is created by the implementer.
- Do **not** run `assertion_freeze.py --update`, `coverage-gates`, `verify-slice`, `gates`, `docs-truth`, or any gate other than the named commands — the main agent does that.
- Do **not** create any file other than `backend/src/packages/harness/channels/inbound_workers.py`, `backend/src/tests/unit/test_inbound_workers.py` and `backend/src/tests/log_capture.py`.
- **Whitelist (edit only these)**: `backend/src/packages/harness/channels/inbound_workers.py` (new), `backend/src/packages/harness/channels/wecom/wecom_client.py`, `backend/src/packages/harness/channels/wecom/wecom_runner.py`, `backend/src/packages/harness/channels/qq/qq_runner.py`, `backend/src/packages/harness/channels/whatsapp/whatsapp_runner.py`, `backend/src/packages/harness/core/background_tasks.py`, `backend/src/app/main.py`, `backend/src/packages/harness/config/models.py` (the `ServerConfig` field only), `backend/src/conftest.py` (the one hard override), `backend/red_manifest.toml` (the two probe entries), `backend/.env.example` (regenerated from the field's description), `backend/src/tests/wecom_fakes.py`, `backend/src/tests/async_wait.py` (the two loop helpers), `backend/src/tests/log_capture.py` (new), `backend/src/tests/unit/test_inbound_workers.py` (new), `test_wecom_client.py`, `test_wecom_runner.py`, `test_qq_runner.py`, `test_whatsapp_runner.py`, `test_core_background_tasks.py`, `test_app_channels_lifespan.py`, `test_app_qq_channels_lifespan.py`, `test_app_wecom_channels_lifespan.py`, `test_app_whatsapp_lifespan.py`, `test_config_settings.py`, `docs/backend/channels.md`, `docs/backend/core.md`, `docs/backend/config.md` (the hand-written sentence only).
- **Out of scope**: every other module — the heartbeat loop of `wecom_client.py`, the Telegram / Douyin / GUI WeChat / SmsForwarder runners, `scheduler.py`, the other stop constants of `app/main.py` — `docs/LEDGER.md`, `scripts/.assertion_baseline.json`, `scripts/.scale_baseline.json`, `frontend/`.
- The shelved material under `.omo/handoff/t30a/` may be read for the designs of T29, T31 and T32 and for the arrangements of their cases; it must not be applied by patch or by git.

---

## §7 Review record

### Main-agent review before Oracle

The delivery was read against this book before any gate was run: thirty cases added and four rewritten inside the whitelist, `192 passed`, lint and typecheck clean. The implementer reported six points where the book and the code disagreed; each was judged on the code, and the outcome is below. The case codes (W1–W9), the row numbers and the counts in this table are those of the first delivery and its matrix, at `3d28140` — not those of §3.3.

| # | Finding | Resolution |
|---|---|---|
| 1 | §1.3's code block called `supervisor.result()` while the supervisor was still running — it raises `InvalidStateError` instead of re-raising the supervisor's exception. | The implementer's `await supervisor` before `result()` is right; the book's block corrected. |
| 2 | The book's tie-break — the message wins when a message and a stop are ready together — contradicted its own rule that no message starts after a stop, and W7's arrangement could not hold under it. The implementer kept the rule and bent the case into a real two-second wait. | Root fix, in the rule: the stop wins. `next_inbound_or_stop` returned `None` once the stop was requested, and when the take had already completed it put the message back so that the second drain counted it. W3 flipped, W7's arrangement restored, rows 4 and 5 rewritten. The module's docstrings follow. **That put-back was itself a defect — it could lose the message; the first review replaced it with the ledger (below).** |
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

#### Round 1 — FAIL: P0 1, P1 1, P2 1, P3 11 (the report is kept verbatim in `.omo/handoff/t30a/oracle-round-1.md`)

The reviewer re-ran the targeted command (192 passed), lint and typecheck, the whole unit tree (3979 passed), all forty-one rows of the first matrix, both probes and both red probes, and walked every path of `run()` with probes of its own. What held: the paths of `run()`, QQ and WhatsApp, the six surfaces of the key, T29, T31 and T32 (all eight hook sites registered with the manager), every added case failing for its stated reason, the documents, the record's counts and anchors.

| # | Sev | Finding | Fix |
|---|---|---|---|
| 1 | P0 | `next_inbound_or_stop` could lose an accepted message with no count and no log, and could start one after the stop. The decision read the set `asyncio.wait` returned — frozen one batch too early; the `QueueFull` branch dropped the message and counted nothing; with bound 0 the put-back woke the next idle worker's getter, which took the message and was cancelled before its own put-back. Measured on the real QQ and WhatsApp runners: 2 lost of 500 at bound 3.0 and 108 at bound 0.0, on each. | The ledger (§1.2): a stop is an `InboundStop` carrying the request and `undelivered`; the delivery is decided on `stop.is_set()` at the moment of the decision; a held message goes to the ledger on every exit that does not deliver it. Reproduced with the reviewer's probe before the fix (2 and 108 of 500) and measured after it (0 of 1000, four runs). One case per shape — T7, T8, T9 — and N4 for the cancellation path. |
| 2 | P1 | Both stated reasons for draining before the wait were false of the code; the first drain was dead weight on every reachable path. | The first drain removed; one count at the end, in the `finally`, covering the queue and the ledger. The two sentences rewritten in the module docstring and in §1.2. Rows 11–13. |
| 3 | P2 | The matrix's row 21 said R5 must fail where the case that failed was R4 — R5 did not pin "a forced cancel collects the workers" — and the record claimed every failure was in the stated set. | The row corrected (rows 22 and 25 now); R7 added — a cancel with no stop requested, asserting that the worker saw its cancellation; §3.4 says what the record got wrong. |
| 4 | P3 | A supervisor that dies during the drain was not noticed; the runner waited the whole bound (599.8 ms against a 0.6 s bound). | `abort_on=supervisor` on the drain; R6; row 26. |
| 5 | P3 | QQ and WhatsApp discarded the outcome — a message cancelled at the bound left no line. | The helper writes one INFO with the outcome, for all three runners; T11; row 15. |
| 6 | P3 | A docstring said steps 2–4 were in the `finally`; only 3–4 were. | Rewritten with the module — steps 2–4 are now. |
| 7 | P3 | `run()`'s "three steps" listed a branch as the third step. | The docstring lists the three steps as decided and names the two paths that are not the three steps. |
| 8 | P3 | An unreachable `else WorkerStopOutcome(0, 0, 0)` default. | Gone with the outcome variable — the helper logs the outcome itself. |
| 9 | P3 | The cross-value message wrote 「5 秒」 literally and then the constant. | Formatted once, with `:g`. |
| 10 | P3 | A5's window depended on `DelayedCrashRunner`'s real 50 ms sleep. | A `GatedCrashRunner` that raises when the case releases it. |
| 11 | P3 | Six copies of the loguru sink capture. | `tests/log_capture.py`; the six sites use it. |
| 12 | P3 | A cancel inside the drain propagated before the count and the WARNING. | Steps 2–4 in the `finally`; T5 reads the WARNING after a cancelled stop. |
| 13 | P3 | 「所有后台任务已自然退出」 counted tasks that had failed in the grace period; 「已被取消」 described a task that had swallowed the cancel. | Reworded in the code and in `core.md`. |
| 14 | P3 | 「通道 runner」 without naming the three. | Named in the field's description, the template's comment and `config.md`. |

Found by the main agent while re-running the probes after these fixes, and by no case: the cancelled gather wrapper of the abort path ended with a `CancelledError` exception that nobody retrieved — the event loop reported "exception was never retrieved" once per run with a reply cancelled at the bound. The first fix added a done callback to retrieve it and three cases asserting that the loop reported nothing (T10, R2, R6). The second review showed the wrapper's cancel itself to be redundant and the only source of that exception; the cancel and the callback are gone, and the four cases — R5 joined them — now guard against bringing a cancelled gather back (row 47). Row 49, the conservation probe, is the first reviewer's, kept.

#### Round 2 — PASS: P0 0, P1 0, P2 3, P3 3 (the report is kept verbatim in `.omo/handoff/t30a/oracle-round-2.md`)

The first attempt of this round ended after ninety seconds without a report — twelve messages, a few reads, an empty last message. No verdict, so it was recorded and the same brief was sent again. The second attempt ran the targeted command (200 passed), lint and typecheck, the whole unit tree (3987 passed), the coverage gate (3989 passed), the conservation probe at a thousand rounds, both behaviour probes, all forty-seven rows of the matrix that existed then — row 47 five times — twelve gates and both red probes, the path walk of the first round unmodified, and nine probes of its own: a 1500-scenario stress of the ledger with the loop's exception handler captured, a sweep of the take window, ordering proofs of the `taken` pin and of the abort path, the wrapper with and without its cancel and its callback, the visibility of the retrieval report, and the application's `_stop_managed_channel_task` on the real WeCom runner. All fourteen findings of the first round held.

| # | Sev | Finding | Fix |
|---|---|---|---|
| N1 | P2 | A cancellation that lands in step 3 of the stop — after the wait has already ended by the bound or by the abort task — ends the stop before the count, the WARNING and the INFO. §5.9 called it a second cancellation, which `_stop_managed_channel_task` never issues, and the docstrings promised the count for any cancelled stop. | The two docstrings and §5.9 state the true precondition: a cancellation in the wait still counts, one in the collection does not. The collection stays unshielded, as the reviewer allowed. |
| N2 | P3 | The cancel of the `gather` wrapper of the abort path is redundant — the collect step cancels the same workers in the same synchronous stretch — and is the only source of the `CancelledError` the retrieval callback existed for. | The cancel, its `finally` and the callback are gone; one cancel site — the module cancels no gather and leaves none unretrieved. Rows 9 and 10 re-observed, row 47 inverted, §5.10 rewritten. |
| N3 | P2 | Three statements of §3.2 were false: the QQ and WhatsApp cases wait five seconds, not two; R5 went through the cancelled wrapper and captured nothing; the three shapes of the first review are T7–T9, not "the last four". | Corrected; R5 now captures the loop's reports. |
| N4 | P2 | The book said the QQ passage of `channels.md` names the INFO line; it named the WARNING only. | The INFO clause added to the passage. |
| N5 | P3 | 「超过上限」 described workers that are also cancelled on the abort and the forced-cancel paths. | 「仍在运行的 worker」 and 「被取消的 worker 数」. |
| N6 | P3 | With no workers and an `abort_on`, the stop was said to wait for the abort task or the bound. | An early return when there are no workers. The reviewer's reading does not hold for that shape — an empty `gather` is already complete, so the wait returned at once before — but the return also replaces the old guard of the plain wait, which would otherwise call `asyncio.wait` on an empty set. A case written for it could not fail and was removed (§3.4); the row is pinned by T6. |

N2 and N6 change behaviour, so the tree goes back for a third, narrow review after the full matrix — forty-eight rows — and the probes were run again on it.

#### Round 3 — PASS: P0 0, P1 0, P2 1, P3 4 (the report is kept verbatim in `.omo/handoff/t30a/oracle-round-3.md`)

The scope was the delta `5b88eda..a287c90`. The reviewer ran the targeted command (200 passed), lint and typecheck, the whole unit tree (3987 passed), seven gates, the conservation probe at a thousand rounds, both behaviour probes, thirty-six rows of the matrix — row 47 five times, and twelve more times in memory as a pytest plugin — the probes of the second round that still run on this tree, and five new ones: seventeen named paths and six hundred random rounds for the uncancelled wrapper, with the loop's handler captured and the wrapper tracked by a weak reference; the early return with and without the code and against the module of `5b88eda`; row 47 against four variants of the helper, 750 rounds each; and a forced cancel landing in the collect step, on WeCom and on QQ. All six fixes of the second round held. The round also settled a reading of the second one: the "returned at the timeout" of its N6 was an unconditional line in that reviewer's probe, not a measurement.

| # | Sev | Finding | Fix |
|---|---|---|---|
| F1 | P2 | The paragraph after the Round-1 table still described the retrieval callback as present, three cases instead of four, and the conservation probe as row 48 — the renumbering of §3.3 and §3.4 had missed it. | Rewritten in the past tense, pointing to row 49. |
| F2 | P3 | 「调用方的 worker 列表被清空」 was stated without the exception the sentence before it carves out. | Qualified in the two docstrings and in §1.2: on every path but a cancel in the collect step. |
| F3 | P3 | "three more" was followed by four rows; row 7's set did not change, only its anchor. | §3.4 says which three, and that row 7's anchor moved with its set unchanged. |
| F4 | P3 | "nothing in the module is a cancelled gather" — the collect step's own gather and the take's gather are cancelled on the paths §5.9 names, and awaited. | "the module cancels no gather and leaves none unretrieved", in §5.10 and in the table of round 2. |
| F5 | P3 | §5.9 did not say which runners lose the count when a cancellation lands in the collect step. | One sentence: QQ, WhatsApp and a bare call of the helper do; on WeCom `run()`'s `finally` makes a second stop on the workers still listed, and that one writes the lines. |

The reviewer's verdict: no code change, no further round needed. The five fixes above are wording — two of them in docstrings — and were made by the main agent in the commit that records this round, on the precedent of the second review of the seekdb slice.
