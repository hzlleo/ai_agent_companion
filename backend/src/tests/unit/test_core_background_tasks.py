"""``core.background_tasks`` 单元测试——后台任务管理器（内存任务队列已注释）。

覆盖矩阵：

    - ``BackgroundTaskManager``：注册幂等 / done_callback 自动移除 /
      异常终态恰一条 ERROR（完成与取消零日志）/ ``mark_shutting_down`` /
      ``shutdown``（无任务零读数 / 自然退出按快照计数 / 超时本轮已收尾、
      迟到注册任务强制取消并计数）；
    - 死代码裁定：``TaskQueue`` / ``TaskRecord`` / ``task_queue`` /
      ``_QueueItem`` 相关用例（十五条）与全局单例用例的队列半句已按裁定
      注释保留（待产品确认不做多实例后随模块一并删除）；
    - 模块导出面：仅 ``BackgroundTaskManager`` / ``ShutdownOutcome`` /
      ``background_task_manager``（死名字不再暴露）。
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from packages.harness.core.background_tasks import (
    BackgroundTaskManager,
    ShutdownOutcome,
    background_task_manager,
)
from tests.async_wait import drain_loop
from tests.log_capture import capture_log_records


def _termination_records(records: list[Any], *, level: str | None = None) -> list[Any]:
    """筛出终态回调的记录（按来源函数；可选再按级别过滤）。"""
    return [
        record
        for record in records
        if record["function"] == "_log_task_termination"
        and (level is None or record["level"].name == level)
    ]


class TestBackgroundTaskManagerRegistration:
    """注册面：任务登记幂等且完成后自动摘除，异常终态恰报一次、正常与取消零日志。"""
    async def test_register_and_tasks_view(self) -> None:
        """注册后 tasks 视图可见。"""
        mgr = BackgroundTaskManager()

        async def _noop() -> None:
            pass

        task = asyncio.create_task(_noop())
        mgr.register(task)
        assert task in mgr.tasks
        await task
        # done_callback 自动移除
        assert task not in mgr.tasks

    async def test_register_is_idempotent(self) -> None:
        """同一 task 重复注册幂等（集合去重，单回调）。"""
        mgr = BackgroundTaskManager()

        started = asyncio.Event()

        async def _wait_gate() -> None:
            await started.wait()

        task = asyncio.create_task(_wait_gate())
        mgr.register(task)
        mgr.register(task)
        assert len(mgr.tasks) == 1
        started.set()
        await mgr.shutdown(timeout=1.0)

    async def test_mark_shutting_down_flag(self) -> None:
        """``mark_shutting_down`` 立即置位（幂等可重复调用）。"""
        mgr = BackgroundTaskManager()
        assert mgr.is_shutting_down is False
        mgr.mark_shutting_down()
        assert mgr.is_shutting_down is True
        mgr.mark_shutting_down()
        assert mgr.is_shutting_down is True

    async def test_failed_registered_task_logs_error_once(self) -> None:
        """异常终态的注册任务：终态回调恰落一条 ERROR（不重复）。"""
        mgr = BackgroundTaskManager()

        async def _boom() -> None:
            raise RuntimeError("注册任务崩溃")

        task = asyncio.create_task(_boom(), name="boom-task")
        with capture_log_records() as records:
            mgr.register(task)
            with pytest.raises(RuntimeError, match="注册任务崩溃"):
                await task
            await drain_loop()
        errors = _termination_records(records, level="ERROR")
        assert len(errors) == 1

    async def test_cancelled_and_completed_tasks_log_nothing(self) -> None:
        """完成与取消的注册任务：终态回调零记录（sink 捕获每一级别）。"""
        mgr = BackgroundTaskManager()

        async def _quick() -> None:
            await asyncio.sleep(0)

        gate = asyncio.Event()

        async def _wait_gate() -> None:
            await gate.wait()

        completed = asyncio.create_task(_quick(), name="quick-task")
        cancelled = asyncio.create_task(_wait_gate(), name="cancelled-task")
        with capture_log_records() as records:
            try:
                mgr.register(completed)
                mgr.register(cancelled)
                await completed
                cancelled.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await cancelled
                await drain_loop()
            finally:
                gate.set()
        assert _termination_records(records) == []


class TestBackgroundTaskManagerShutdown:
    """停机收口：宽限窗内自然排空，逾时强取消且迟到注册一并清点，读数如实回填。"""
    async def test_shutdown_without_tasks_returns(self) -> None:
        """无在途任务直接返回。"""
        mgr = BackgroundTaskManager()
        await mgr.shutdown(timeout=1.0)
        assert mgr.is_shutting_down is True

    async def test_shutdown_drains_tasks_naturally(self) -> None:
        """宽限期内自然退出（无强制 cancel）。"""
        mgr = BackgroundTaskManager()
        done_order: list[str] = []

        async def _worker(name: str) -> None:
            await asyncio.sleep(0)
            done_order.append(name)

        for i in range(3):
            mgr.register(asyncio.create_task(_worker(f"w{i}")))
        await mgr.shutdown(timeout=5.0)
        assert sorted(done_order) == ["w0", "w1", "w2"]
        assert mgr.tasks == set()

    async def test_shutdown_timeout_force_cancels(self) -> None:
        """超时未退出的任务被强制 cancel（CancelledError 不上抛）。"""
        mgr = BackgroundTaskManager()
        cancelled_flags: list[bool] = []

        async def _hang_forever() -> None:
            try:
                await asyncio.sleep(30.0)
            except asyncio.CancelledError:
                cancelled_flags.append(True)
                raise

        task = asyncio.create_task(_hang_forever())
        mgr.register(task)
        # 超时机制本身是被测对象——短宽限期 + 长挂起任务
        await mgr.shutdown(timeout=0.05)
        assert task.cancelled() is True
        assert cancelled_flags == [True]

    async def test_shutdown_reports_the_tasks_it_waited_for(self) -> None:
        """自然退出路径：读数按快照计（本轮等待数 / 零迟到取消）。"""
        mgr = BackgroundTaskManager()

        async def _quick() -> None:
            await asyncio.sleep(0)

        for index in range(3):
            mgr.register(asyncio.create_task(_quick(), name=f"quick-{index}"))
        outcome = await mgr.shutdown(timeout=5.0)
        assert isinstance(outcome, ShutdownOutcome)
        assert outcome.waited == 3
        assert outcome.late_cancelled == 0

    async def test_shutdown_timeout_cancels_tasks_registered_during_the_drain(self) -> None:
        """超时路径：本轮任务已被收尾，等待期间新注册的迟到任务被取消并计数。"""
        mgr = BackgroundTaskManager()
        late_tasks: list[asyncio.Task[None]] = []

        async def _hang() -> None:
            await asyncio.sleep(30.0)

        async def _register_late_then_hang() -> None:
            late = asyncio.create_task(_hang(), name="late-hang")
            late_tasks.append(late)
            mgr.register(late)
            await asyncio.sleep(30.0)

        outer = asyncio.create_task(_register_late_then_hang(), name="outer-hang")
        mgr.register(outer)
        # 超时机制本身是被测对象——短宽限期 + 长挂起任务（既有用例同口径）
        outcome = await mgr.shutdown(timeout=0.05)
        assert outcome.waited == 1
        assert outcome.late_cancelled == 1
        assert len(late_tasks) == 1
        assert late_tasks[0].cancelled() is True

    async def test_shutdown_without_tasks_reports_zero(self) -> None:
        """无在途任务：零读数。"""
        mgr = BackgroundTaskManager()
        outcome = await mgr.shutdown(timeout=1.0)
        assert outcome.waited == 0
        assert outcome.late_cancelled == 0

    async def test_global_singleton_importable(self) -> None:
        """全局单例可导入且为管理器实例。"""
        assert isinstance(background_task_manager, BackgroundTaskManager)
        # 已注释：生产零消费——按死代码裁定先只注释并标明原因，待产品确认不做多实例后完整删除（见台账硬约束 2.2）。
        # assert isinstance(task_queue, TaskQueue)

    async def test_shutdown_requires_its_timeout(self) -> None:
        """shutdown 缺 timeout：TypeError（必填形态——运行时由 app 层传配置值）。"""
        mgr = BackgroundTaskManager()
        with pytest.raises(TypeError):
            await mgr.shutdown()


# 已注释：生产零消费——按死代码裁定先只注释并标明原因，待产品确认不做多实例后完整删除（见台账硬约束 2.2）。
# class TestTaskRecord:
#     async def test_initial_state_is_pending(self) -> None:
#         """初始记录：pending / 无结果 / 无错误 / 时间戳未落。"""
#         rec = TaskRecord(task_id="t1", name="test")
#         assert rec.task_id == "t1"
#         assert rec.status == TaskStatus.PENDING
#         assert rec.result is None
#         assert rec.error is None
#         assert rec.started_at is None
#         assert rec.completed_at is None
#         assert rec.name == "test"
#         assert rec.created_at > 0
#
#
# class TestTaskQueueLifecycle:
#     async def test_start_is_idempotent(self) -> None:
#         """二次 start 为 no-op；is_shutting_down 标志随 start/stop 流转。"""
#         q = TaskQueue(workers=2)
#         assert q.is_shutting_down is False
#         await q.start()
#         assert q.started is True
#         await q.start()
#         assert q.started is True
#         await q.stop(timeout=1.0)
#         # stop 后停机标志保持（下次 start 复位）
#         assert q.is_shutting_down is True
#         await q.start()
#         assert q.is_shutting_down is False
#         await q.stop(timeout=1.0)
#
#     async def test_stop_without_start_is_safe(self) -> None:
#         """未启动直接 stop 不抛异常。"""
#         q = TaskQueue()
#         await q.stop(timeout=1.0)
#         assert q.started is False
#
#     async def test_submit_before_start_raises(self) -> None:
#         """未启动 submit 拒绝（INTERNAL_ERROR）。"""
#
#         async def _noop() -> None:
#             pass
#
#         q = TaskQueue()
#         with pytest.raises(BusinessException, match="未启动"):
#             await q.submit("test", _noop)
#
#     async def test_submit_during_shutdown_raises(self) -> None:
#         """停机期 submit 拒绝（INTERNAL_ERROR——队列仍标记 started 时）。"""
#         q = TaskQueue(workers=1)
#         await q.start()
#         # 模拟停机中：stop 半程状态（_shutting_down=True 且 _started=True）
#         q._shutting_down = True
#         try:
#
#             async def _noop() -> None:
#                 pass
#
#             with pytest.raises(BusinessException, match="停机"):
#                 await q.submit("test", _noop)
#         finally:
#             q._shutting_down = False
#             await q.stop(timeout=1.0)
#
#
# class TestTaskQueueExecution:
#     async def test_submit_and_complete(self) -> None:
#         """submit → worker 消费 → completed（result / 时间戳落位）。"""
#         q = TaskQueue(workers=2)
#         await q.start()
#
#         async def _add(a: int, b: int) -> int:
#             return a + b
#
#         task_id = await q.submit("add", _add, 1, 2)
#         # stop() 先等待队列排空（join）——确定性收口，无轮询
#         await q.stop(timeout=5.0)
#
#         record = q.get_status(task_id)
#         assert record is not None
#         assert record.status == TaskStatus.COMPLETED
#         assert record.result == 3
#         assert record.started_at is not None
#         assert record.completed_at is not None
#         assert record.error is None
#
#     async def test_failed_task_records_error(self) -> None:
#         """任务抛异常 → failed（error 携带原因，worker 不死）。"""
#         q = TaskQueue(workers=1)
#         await q.start()
#
#         async def _boom() -> None:
#             raise RuntimeError("kaboom")
#
#         task_id = await q.submit("boom", _boom)
#         await q.stop(timeout=5.0)
#
#         record = q.get_status(task_id)
#         assert record is not None
#         assert record.status == TaskStatus.FAILED
#         assert "kaboom" in (record.error or "")
#         assert record.completed_at is not None
#
#     async def test_worker_survives_failure_and_consumes_next(self) -> None:
#         """失败任务后 worker 继续消费后续任务（best-effort 吞异常语义）。"""
#         q = TaskQueue(workers=1)
#         await q.start()
#
#         async def _boom() -> None:
#             raise RuntimeError("first-fails")
#
#         async def _ok() -> int:
#             return 42
#
#         bad_id = await q.submit("boom", _boom)
#         good_id = await q.submit("ok", _ok)
#         await q.stop(timeout=5.0)
#
#         bad_record = q.get_status(bad_id)
#         good_record = q.get_status(good_id)
#         assert bad_record is not None and bad_record.status == TaskStatus.FAILED
#         assert good_record is not None and good_record.status == TaskStatus.COMPLETED
#         assert good_record.result == 42
#
#     async def test_timeout_stop_cancels_running_task(self) -> None:
#         """stop 超时 → worker 被 cancel → 在途任务落 cancelled 态。"""
#         q = TaskQueue(workers=1)
#         await q.start()
#
#         async def _hang() -> None:
#             await asyncio.sleep(30.0)
#
#         task_id = await q.submit("hang", _hang)
#         # 超时机制本身是被测对象：join 短超时触发 worker 强杀
#         await q.stop(timeout=0.05)
#
#         record = q.get_status(task_id)
#         assert record is not None
#         assert record.status == TaskStatus.CANCELLED
#
#     async def test_get_status_unknown_returns_none(self) -> None:
#         """未知 task_id → None。"""
#         q = TaskQueue()
#         assert q.get_status("nonexistent") is None
#
#     async def test_list_tasks_recent_first(self) -> None:
#         """list_tasks 倒序（最近入队在前）。"""
#         q = TaskQueue(workers=1)
#         await q.start()
#
#         async def _noop(tag: str) -> str:
#             return tag
#
#         ids = [await q.submit(f"n{i}", _noop, f"n{i}") for i in range(3)]
#         await q.stop(timeout=5.0)
#
#         listed = q.list_tasks(limit=3)
#         assert [rec.task_id for rec in listed] == list(reversed(ids))
#
#     async def test_list_tasks_limit_and_empty(self) -> None:
#         """limit 截断；空队列返回空列表。"""
#         q = TaskQueue(workers=1)
#         await q.start()
#
#         async def _noop() -> None:
#             pass
#
#         for i in range(5):
#             await q.submit(f"n{i}", _noop)
#         await q.stop(timeout=5.0)
#         assert len(q.list_tasks(limit=2)) == 2
#         assert TaskQueue().list_tasks() == []
#
#
# class TestTaskQueueContextPropagation:
#     async def test_submit_context_snapshot_restored_in_task(self) -> None:
#         """提交方 ContextVar 随任务传递（worker 侧 ctx.run 恢复）。"""
#         q = TaskQueue(workers=1)
#         await q.start()
#
#         captured: list[str | None] = []
#
#         async def _capture() -> None:
#             captured.append(session_id_var.get())
#
#         token = session_id_var.set("session-from-submitter")
#         try:
#             task_id = await q.submit("capture", _capture)
#         finally:
#             session_id_var.reset(token)
#         await q.stop(timeout=5.0)
#
#         record = q.get_status(task_id)
#         assert record is not None
#         assert record.status == TaskStatus.COMPLETED
#         assert captured == ["session-from-submitter"]
#         # worker 上下文不泄漏回提交方之外的任务
#         assert session_id_var.get() is None
#
#
# class TestTaskQueueRecordEviction:
#     async def test_max_results_fifo_eviction(self) -> None:
#         """max_results 淘汰：最旧记录被移除（新记录保留）。"""
#         q = TaskQueue(workers=1, max_results=3)
#         await q.start()
#
#         async def _noop(tag: str) -> str:
#             return tag
#
#         first_id = await q.submit("first", _noop, "first")
#         for i in range(3):
#             await q.submit(f"evict-{i}", _noop, f"evict-{i}")
#         await q.stop(timeout=5.0)
#
#         assert q.get_status(first_id) is None
#         assert len(q.list_tasks(limit=10)) == 3


class TestDeadCodeRemovalFace:
    """死代码裁定面：队列与缓存旧公开名不再导出，活接口保持可导入。"""
    async def test_background_tasks_module_no_longer_exposes_queue_names(self) -> None:
        """模块仅暴露活的管理器面（队列四名字按死代码裁定不再导出）。"""
        import packages.harness.core.background_tasks as module

        assert not hasattr(module, "TaskQueue")
        assert not hasattr(module, "TaskRecord")
        assert not hasattr(module, "task_queue")
        assert not hasattr(module, "_QueueItem")
        assert hasattr(module, "BackgroundTaskManager")
        assert hasattr(module, "ShutdownOutcome")
        assert hasattr(module, "background_task_manager")

    async def test_cache_module_importable_without_former_public_names(self) -> None:
        """cache 模块可导入且不再暴露六个公开名（模块体已整体注释）。"""
        import packages.harness.core.cache as module

        assert not hasattr(module, "MemoryTTLCache")
        assert not hasattr(module, "CacheEntry")
        assert not hasattr(module, "async_ttl_cache")
        assert not hasattr(module, "init_default_cache")
        assert not hasattr(module, "get_default_cache")
        assert not hasattr(module, "reset_default_cache")
