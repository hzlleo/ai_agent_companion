# 债项 T11：Telegram 429 延迟重发——任务书（审计 S7）

**状态。** Delivered on `aedc6eb`，两处装配转交补了钉之后量矩阵于 `64f050c`——十七行全部一致；两轮评审各判过一次 FAIL（九条 + 五条），全部改正；三轮评审 PASS，它的两条 P3 已改。修前实测于 `fa63163`（`/tmp/opencode/s7-probe/probe_pre.log`）；钉点由一次调研取齐（`/tmp/opencode/s7-probe/pins.md`），设计由一次架构咨询定下（`.omo/handoff/s7/design.md`，其报告从第 255 行起），本书引用的每一行在入册前由核对脚本对树核过。

**一片一句话。** 用户拍板甲 + 丙（`docs/LEDGER.md:257`）：Telegram 出站 429 改为路由器层的延迟重发——不阻塞轮询与其他聊天、预算内可多次、改编排契约面；runner 改成队列加两个 worker（与其他通道同形）。补充拍板：附件不参与延迟重发（`docs/LEDGER.md:276`）；值班报告与提醒投递纳入；重发预算不写死——按用户原则做成可配置、当前值为缺省（`docs/LEDGER.md:275`；审计建议定义成次数 + 时间，`docs/plans/hardcoded-limits-verdicts.md:980`）。今天：429 机制整个在客户端里（一次请求、客户端内睡一觉再试一次、再失败抛错——附件也走这条链）；runner 的轮询循环内联串行分发，没有队列没有 worker。

## 1. 修前实测（`fa63163`）

**1.1 客户端。** `tg_client.py` 的模块文档串写着出站 429 的单次重试规则（`:30`；错误表 `:66`「客户端单次重试」）。整个机制在一个方法里：`_post_send_method`（`:493`）——一次 `_post_once`（`:553`），响应是带 `parameters.retry_after` 的 429 就 `await self._sleep(夹取值)`（`:540`）再请求一次（日志 `:536`「单次重试」；判定 `:533`），再失败按既有映射抛错。夹取在 `_retry_after_seconds`（`:585`，下界 / 上界来自构造参数）。休眠函数是注入的测试缝（`:116-117` 的 `SleepFn`，构造缺省 `:179`，保存 `:218`）。构造器 `:170` 起收 `poll_timeout_seconds`（`:176`）与两个夹取键（`:177`）。三个发送方法都走这条链：`send_message`（`:275`；按 `split_tg_message_text` 分段逐段发送 `:320-331`，每段 `_send_single` `:330`；`Raises` 见 `:299`）、`send_media_ref`（`:333`）、`send_media_upload`（`:380`）——**附件今天也重试一次**。429 浮到调用方的形态：`CHANNEL_API_ERROR`、`details.status_code == 429`（`ok=False` 的抛出 `:675`；`_api_error` `:702` 起到返回 `:730`；`status_code` 进详情 `:755`）。这条路径上还写着的数：`TG_MESSAGE_MAX_CHARS` 4096（`:110`）与 `_POLL_TIMEOUT_MARGIN_SECONDS` 5.0（`:114`）——平台契约常量与传输余量，本片不动。

**修前探针**：429（`retry_after` 7）后 200 → 两次 POST、客户端内一次 7.0 秒休眠；一直 429 → 两次 POST 后抛 `CHANNEL_API_ERROR`；媒体同链。

**1.2 runner。** `tg_runner.py` 的模块文档串第 ③ 步写着长轮询循环的链路：取更新、逐条去重与映射、交给路由器、批末推进 offset 并持久化（`:14`）。模块常量 `:96`（offset 状态文件名）与 `:104`（上传的缺省 MIME）不动。`TelegramChannelRunner`（`:241`；发送面 `:248`）的构造器 `:253` 起收 `backoff_base_seconds`（`:258`）等与休眠缝（`:262`），持客户端（`:278`）、停机事件（`:285`）、`request_stop`（`:294`）与 `stop_requested`（`:299`）。循环 `run`（`:308`；`:322`）取到更新后**内联串行**分发：`_process_updates`（`:491`）逐条 `await self._router.handle_inbound(inbound)`（`:512`）、记住已见（`_remember_update` `:518`）并推进 offset（`_persist_offset` `:581`）——发送慢会卡住轮询。没有队列、没有 worker。发送面 `send_message`（`:345`）是适配器，调客户端 `:369`；文本失败上抛给路由器兜底（文档串 `:362`），附件逐个投递（`_deliver_attachment` `:391`；三个调用点 `:417`、`:426`、`:437`）且失败被收容（`:454`）。附件的方法映射 `_tg_media_method_for`（`:110`）、附件抽取 `extract_tg_attachments`（`:151`）、入站映射 `map_tg_message_to_inbound`（`:210`）、轮询退避 `_backoff_delay`（`:535`）不动。

**1.3 其他通道的队列形。** WhatsApp runner 的构造器收 `inbound_queue_size` / `worker_count` 等必填参数（`whatsapp_runner.py:61`），队列为有界 `asyncio.Queue`（`:96`），worker 数 `max(1, n)`（`:99`），循环里起 worker（`:213`），worker 体是 `next_inbound_or_stop`（`:244-247`）；QQ 同形（`qq_runner.py:75`、`:104`）。共用的停机排空在 `inbound_workers.py`（`next_inbound_or_stop` `:105`、`stop_inbound_workers` `:219`；排空超时 3.0 秒 `:59`）。这些参数来自 `ChannelCommonSettings`（`models.py:1650`；文档串 `:1655`；`dedup_window_size` `:1675`、`inbound_queue_size` `:1678`、`inbound_worker_count` `:1681`），QQ 的装配在 `main.py:921`；TG 的装配只传去重窗（`:900`）。

**1.4 路由器与契约面。** `ChannelRouter`（`channel_service.py:244`；注册 `:337`、取适配器 `:351`、入口 `handle_inbound` `:412`）在两处调适配器的发送面：单人人格回复 `_send_single_reply`（`:880`；调用 `:927`，构造出站消息 `:928`）与兜底 `_send_fallback`（`:1349`；调用 `:1366`；任何异常后 `:561`）。回复路径在每聊天锁内（`:470`）。适配器协议 `ChannelAdapterProtocol`（`:222`；`send_message` `:228`；`Raises` `:237`）。契约类型在 `channel_models.py`：`OutboundMessageModel`（`:251`；字段 `chat_id` `:268`、`attachments` `:273`、`silent` `:276`）、`AttachmentDeliveryResult`（`:279`）、`ChannelDeliveryResultModel`（`:303`）。唯一的延迟机制是入站侧心流门控用的 `DelayedSchedulerFace`（`channel_service.py:199`；`schedule_once` `:206`；在用 `:709`、`:717`），背后是中央调度器（`scheduler.py:194` 的 1 秒 tick；`schedule_once` `:290`；停机时未到期的作业不再执行 `:297`；在途作业排水 `:477`、`request_stop` `:391`）。全仓没有出站重发队列。

**1.5 值班报告、提醒投递与附件。** 值班报告经 `resolve_telegram_send_face`（`duty_service.py:101`）取适配器，直接调发送面（`:438`），异常被吞成 `FAILED`（`:439`）。提醒投递自己取适配器（`job.py:94`）、调发送面（`:139`）、异常走 `mark_failed`（`:145`，受 `REMINDER_DELIVERY_FAILURE_LIMIT` 限制——`reminders/service.py:127`）；它的发送面协议 `OutboundSenderFace`（`reminders/models.py:66`）。两处都靠异常的抛与不抛来观察结局。

**1.6 设置族与登记面。** `TelegramSettings`（`models.py:1093`；`Attributes` `:1106`；前缀 `:1155`）有 `poll_timeout_seconds`（`:1132`）、退避两键（`:1138`）与夹取两键 `retry_after_min_seconds` / `_max_seconds`（`:1140`、`:1145`——上一片由两个常量转成，`docs/plans/hardcoded-limits-verdicts.md:317`），跨字段校验器 `_verify_retry_after_bounds`（`models.py:1195`；比较 `:1206`）。次数预算的先例：`LLM_RETRY_ATTEMPTS`（`models.py:561`，「含首次调用；≥1，1 即不重试」）与 `REMINDER_DELIVERY_FAILURE_LIMIT`（`models.py:918`）。登记面：硬覆盖块 `backend/src/conftest.py:198` 起（夹取两键 `:209`、`:210`）；模板 `backend/.env.example:266` 起（`:290`、`:293`）；生成器 `generate_examples_env.py:81`（导入 `:52`）；向导 `wizard_generators.py:67`；配置表 `config.md:54`（LLM 重试一行在 `:50`）。装配：`main.py:885` 起建客户端（`:886`，传夹取两键 `:891`）与 runner（`:894`）、注册适配器（`:902`）、挂到 `app.state`（`:905`）；调度器经 provider 供给（`:879`）；通道关停点 `main.py:1392`；值班服务 `:1521`、提醒任务 `:1561`。

**1.7 钉着今天行为的测试与文档。** `test_tg_client.py` 的 `TestOutboundRateLimit`（`:601`；助手 `_client` `:92` 可注入夹取与休眠）七条：单次重试带延迟 `:623`、夹到上界 `:640`、夹到下界 `:655`、按注入的界夹取 `:670`、重试仍失败抛错 `:708`、无 `retry_after` 不重试 `:727`、媒体共用重试链 `:743`。`test_tg_runner.py`：轮询与分发 `:297`（令牌无效即败）、`:332`（offset 推进并持久化）、`:388`（重复更新只路由一次）、`:556`（发送面映射结果）、`:929`（文本失败上抛给路由器兜底）。其他 runner 的队列形钉在 `test_whatsapp_runner.py:153`（缺省 64 / 2）与 `:465`（注入 7 / 3）。文档：`channels.md:450` 的「单次重试」一节（范围注 `:461`）、错误表 `:470`、去重与退避 `:431-432`。清单：红探针覆盖清单里三个 TG 文件（`backend/red_manifest.toml:44`、`:46`）；断言基线条目 `test_tg_client.py`（`.assertion_baseline.json:1090`）与 `test_tg_runner.py`（`.assertion_baseline.json:1095`）。

## 2. 设计（架构咨询定下；每条附理由）

**2.1 延迟重发放在适配器边界。** 新类 `TelegramResendAdapter`（新文件 `channels/telegram/tg_resend.py`）包住 runner，**注册为路由器的 Telegram 适配器**（装配里 `register_adapter` 的实参从 runner 换成它）。理由：路由器的两处调用、值班报告、提醒投递四处都经 `get_adapter` 拿到它——四处一处不改路由。客户端去掉客户端内的休眠与重试：`_post_send_method` 只请求一次；429 仍抛今天的 `CHANNEL_API_ERROR`（`details.status_code == 429`），另加 `details["retry_after"]`（夹取后的秒数）——不新增异常类或错误码。这里的第一次尝试，就是适配器对 runner 发送面的第一次调用。夹取留在客户端（两个夹取键不动）。

**2.2 契约面。** `ChannelAdapterProtocol` 签名不变，文档串加一句说明 `deferred=True` 是延迟重发已受理、不是失败。`OutboundMessageModel` 加一个字段 `wait_delivery: bool = False`——True 表示调用方在预算内等待最终结局；只有支持延迟重发的适配器理会它，其余六个忽略。`ChannelDeliveryResultModel` 加 `deferred: bool = False`（此时 `message_ids` 为空，最终结局在通道日志里）。七个实现者不改代码。四个调用方：路由器构造消息不带这个标记；值班报告（`duty_service.py:438`）与提醒投递（`job.py:139`）设 `wait_delivery=True`。理由：路由器的回复路径在每聊天锁里、在 worker 上——内联等待会让两个 worker 都卡住、所有聊天停摆（Telegram 的 429 是按 bot 的），所以它必须首次 429 就返回、重发交给调度器排程；值班报告与提醒需要最终结局——把延迟当成送达会静默丢提醒，留着待发又会被下一轮扫描重发成重复，所以它们在预算内等（与今天的形状相同：今天它们也等客户端里那次休眠）。内联等待的只有首次尝试；每一次重试延迟都经 `schedule_once` 排到中央调度器（作业名 `tg-resend:{seq}`，照心流门控的命名形）。调度器不可用（provider 返回 `None`）或 `schedule_once` 抛错时降级为内联等待并记一次 WARNING（心流门控的兜底形）。关停：`resend_adapter.request_stop()` 之后 429 直接抛（不再排一个永远烧不到的重发）并记录未决数；在途的重发作业随调度器有界排水，未到期的不再执行（调度器既有的停机语义）——丢弃并计数。

**2.3 预算键。** `TelegramSettings` 加两键（夹取两键不动）：`TELEGRAM_RETRY_ATTEMPTS`——字段 `retry_attempts`，缺省 2，`ge=1`——含首次的发送总次数上限，1 即不重发（沿用 `LLM_RETRY_ATTEMPTS` 的措辞）；`TELEGRAM_RETRY_BUDGET_SECONDS`——字段 `retry_budget_seconds`，缺省 30.0，`gt=0`——一条消息累计**计划**延迟的上限。跨字段校验器 `_verify_retry_budget`：预算低于 `retry_after_min_seconds` 即拒（点名两个键——否则每次 429 都立即耗尽，重发形同虚设）；预算低于 `retry_after_max_seconds` 是合法的。算术：第 k 次尝试（从 1 数）后遇可重试的 429，夹取后的延迟 d、累计等待 w——`k >= retry_attempts` 即按次数耗尽；`w + d > retry_budget_seconds` 即按预算耗尽；否则等 d、`w += d`、`k += 1`、再发。平台要的延迟放不进剩余预算：不缩短、不早发——那次重发不开始，按预算耗尽、不等。预算按计划延迟累计，不含调度器 tick 的迟到（至多 1 秒）。缺省复现今天：一次夹取后的延迟（≤ 30 秒）、一次重发、再失败即失败。耗尽（路由器路径）：ERROR 日志「Telegram 出站重发预算耗尽（放弃，消息未送达）」带 chat_id、次数、累计等待与原因（`count` / `budget`），消息丢弃；等待面抛最后一次 429 的异常。每次延迟记 WARNING、每次重发送达记 INFO。不可重试的（无 `retry_after` 的 429、其他状态、传输错误、令牌缺失）两个面都立即抛。**分段消息**（咨询里标明是定稿时决定、未对树核）：客户端分段逐段发送时中途 429，异常详情带 `segments_sent`（失败前已送达的段数）与 `segments_total`；重发的单位是未送达的剩余段（`split_tg_message_text(text)[segments_sent:]` 以换行拼接，不带 `reply_to_message_id`，附件保留）——次数与等待骑在未决记录上，一条逻辑消息一份预算。理由：整条重发会重复文字。

**2.4 附件退出。** 不加标记、不另开方法：客户端那次重试删掉后，`send_media_ref` / `send_media_upload` 自然只请求一次、失败即抛。runner 的收容不变（`tg_runner.py:454`）——异常到不了适配器，什么都不会被排程。文本 429 后重发剩余段时带上从未尝试过的附件（不会重复）；文本送达后附件 429 → 报告失败、不重发。媒体的单次重试也去掉，理由：一套重试机制、一份看得见的预算——客户端里再留一次没有预算的重试会让两个键失真，而且它的休眠会卡住一个 worker 最多 30 秒（正是本片要除的阻塞）；附件本来就有失败收容。**代价照记**：今天第二次能成功的附件，今后会报失败。

**2.5 runner 的队列与两个 worker。** 构造器加必填的 `inbound_queue_size` / `worker_count` / `stats_interval_ms` 与 `worker_drain_timeout_seconds`（缺省取 `INBOUND_WORKER_DRAIN_TIMEOUT_SECONDS`）、`clock`——WhatsApp 那一族。来源是公共设置（`ChannelCommonSettings` 的 64 / 2 / 60000 与 `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`），不设 TG 专键（拍板丙的说法是与其它通道同形）。内部照 WhatsApp：有界队列、`_worker_count = max(1, n)`、`InboundStop`、丢弃计数。每条更新：先去重、映射、`put_nowait`；队列满则丢弃、计数、ERROR（webhook runner 的先例）。offset 在整批入队后、任何处理函数运行前推进并持久化。worker 在轮询循环之前起；worker 体照 WhatsApp（`next_inbound_or_stop` 后 `await self._router.handle_inbound(inbound)`，try/except 收容）。每聊天顺序靠三条先进先出：同批同步入队保序、`asyncio.Queue` 先把早的更新交给 worker、该 worker 先到路由器的每聊天锁。关停：`request_stop()` 置 `InboundStop`（替换 `_stop_event`）；`run()` 的 `finally` 调 `stop_inbound_workers`（通道名 "Telegram"）。`app.state.channels_runner = runner` 不变；通道关停点旁边加 `resend_adapter.request_stop()`。

**2.6 测试。** 客户端七条改指（客户端不再收休眠）：`:623` → 适配器：429（7）后 200——首次调用返回 `deferred=True`、一次 POST，假调度器记下 `delay_ms == 7000`，触发作业后两次 POST；`:640` → 客户端：`retry_after` 120 抛错且 `details["retry_after"] == 30.0`、一次 POST；`:655` → 0.2 → 1.0；`:670` → 注入 2.0 / 5.0 → 2.0 与 5.0；`:708` → 客户端 429（5）抛 `CHANNEL_API_ERROR`、`status_code == 429`、`retry_after == 5.0`、一次 POST（适配器：缺省下一直 429 → 恰两次 POST、一次 5000 毫秒延迟、不再排第二次）；`:727` → 留在客户端（无 `retry_after` 详情、一次 POST；适配器立即抛、不排程）；`:743` → 改为媒体 429 单次尝试：`send_media_ref` 429 即抛、一次 POST。新文件 `test_tg_resend.py`（全异步；`FakeScheduler` 记录 `schedule_once`、由测试手动触发）——下面十四组，落地为十八个用例（非阻塞 / 调度器降级 / 附件 / 提醒四组各拆成两条）：多次重发（次数 4、预算 10、429(3) ×3 → 延迟 [3000, 3000, 3000]、四次 POST）；时间耗尽（次数 4、预算 10、429(6) ×2 → 一次 6000、两次 POST、原因 `budget`）；边界（预算 6、429(3) ×2 都放得下；预算 5.9 第二次不放）；夹取流（界 2.0 / 5.0 → 120 给 5000、1 给 2000）；非阻塞（`wait_delivery=False` 在假时钟未动、作业未触发前返回；第一个聊天未决时第二个聊天被路由）；等待面（429(7) 后 200 → 注入的休眠记下 7.0、`deferred=False`、两次 POST）；等待面耗尽（抛 `CHANNEL_API_ERROR`、POST 数等于 `retry_attempts`）；不可重试（无 `retry_after` 的 429、500、令牌缺失 → 抛、调度器未被碰）；调度器为 `None` / 抛错 → 内联休眠 7.0、送达、一次 WARNING；请求停机后 → 429 抛、不排程、未决数入日志；附件（文本好 + 附件 429 → `attachment_results[0].ok is False`、不排程；文本 429 后好 → 附件全程只 POST 一次）；剩余段（三段文本、第二段 429 → 第一段的文字只出现在一次 POST 体里；重发不带 `reply_to_message_id`）；值班（429 → 200 给成功的值；一直 429 → `FAILED`）与提醒（429 → 200 标已发不标失败；一直 429 → `mark_failed` 一次）。`test_tg_runner.py`：缺省来自公共设置（`maxsize == 64`、`_worker_count == 2`；注入 7 / 3——照 `test_whatsapp_runner.py:153` 与 `:465`）；同一聊天两条更新同一批、第一个处理函数卡在 Event 上 → `handle_inbound` 的调用序 [A, B]；第一个聊天被卡时第二个聊天被路由；整批入队后 offset 推进并持久化一次；队列满 → 丢弃、计数、offset 照样推进；停机 → worker 经 `stop_inbound_workers` 排空；既有 `test_tg_runner.py:332` 与 `:388` 改为等一个路由 Event、不再假定返回即已分发。`test_config_settings.py`：缺省 2 / 30.0；`retry_attempts=0` 被拒；`test_telegram_retry_budget_below_floor_is_refused`。

**2.7 登记与文档。** 两键各六面：字段（`models.py:1145` 之后）与校验器（`:1206` 所在的校验器之后）；硬覆盖（`backend/src/conftest.py:210` 之后）；模板重新生成（键落在 `backend/.env.example:293` 之后）；配置表 `config.md:54`；生成器与向导按类 / 前缀驱动、只核不改。装配 `main.py:886` 起把两键给适配器、队列 / worker 参数给 runner。要改准的说法：`channels.md:450` 一节、`:470`、`:431-432`；`tg_client.py:30`、`:66`、`:299`、`:507`；`tg_runner.py:14`、`:362`；`channel_service.py:237`（调度器文档串 `scheduler.py:290` 只点心流门控是消费方——本片后多一个）；值班 `duty_service.py:439` 的注释与提醒 `job.py:139` 附近的文档串；台账与裁决表只改状态。新源文件按硬规则登记红探针（`backend/red_manifest.toml:46` 之后）；断言基线带评审更新。

## 3. 白名单与门禁

**新建**：`backend/src/packages/harness/channels/telegram/tg_resend.py`、`backend/src/tests/unit/test_tg_resend.py`。**源码**：`tg_client.py`、`tg_runner.py`、`channel_models.py`、`channel_service.py`（文档串）、`scheduler.py`（文档串）、`inbound_workers.py`（模块文档串——§6 的修订）、`config/models.py`、`app/main.py`、`duty/duty_service.py`、`reminders/job.py`。**登记**：`backend/src/conftest.py`、`backend/.env.example`（生成）、`docs/backend/config.md`、`backend/red_manifest.toml`、`scripts/.assertion_baseline.json`（只经 `--update`）。**测试**：`test_tg_client.py`、`test_tg_resend.py`、`test_tg_runner.py`、`test_config_settings.py`、`test_app_channels_lifespan.py`（§6 的修订——假 runner 的构造参数与两条转交用例）、`test_inbound_workers.py`（§6 的修订——一条文档串）。**文档**：`docs/backend/channels.md`；台账与裁决表的状态。其余一律不碰。

**门禁**：后端 `pixi run lint` / `typecheck` / `comment-gates` / `conftest-env` / `docs-truth` / `doc-counts` / `surface-check` / `coverage-gates`；根 `pixi run gates`（同步测试棘轮、断言基线、哈希根门、红探针门）。

## 4. 用例与矩阵

**4.1 用例**：§2.6 所列——客户端七条改指、`test_tg_resend.py` 十八条、`test_tg_runner.py` 七条、`test_config_settings.py` 三条。每条新用例 `async def`；假调度器与注入的时钟 / 休眠让每条确定性；等事件、不等时间——用例里每一次等待都等一个事件（既有助手 `_run_until` 的有界轮询只留给无法发信号的假件，且在记录里点名）。

**4.2 矩阵**（量到的表——`.omo/handoff/s7/rows_t11.py`，十七行；每行的变异与必须变红的用例；§6 记每一跑）。

| # | 变异 | 必须变红 |
|---|---|---|
| 1 | 适配器的次数检查删掉 | A8 |
| 2 | 预算比较 `>` 写成 `>=` | A3 |
| 3 | 路由器路径内联等待（调度器被强制为 None → 降级为内联等；排程路径的用例随之都红） | A5、A1、A2、A3、A4、A6、A12、A14、A15 |
| 4 | 媒体重试恢复（附件失败收容的用例也红） | M1、A13 |
| 5 | 剩余段被忽略（整条重发） | A15 |
| 6 | runner 的 worker 数被无视（第二个聊天在第一个被卡时被路由靠两个 worker；装配用例断言 worker 数为 3） | R1、R2、R4、W1 |
| 7 | 排空被跳过 | R7 |
| 8 | 预算下界的校验器删掉 | C3 |
| 9 | 次数键的缺省被改（2 → 7） | C1 |
| 10 | 预算键的缺省被改（30.0 → 31.0） | C1 |
| 11 | 去重删掉 | `test_duplicate_update_routed_once` |
| 12 | offset 不持久化（队列满与 offset 往返的用例也读持久化的 offset） | R5、`test_offset_advances_and_persists`、R6、`test_persisted_offset_round_trip` |
| 13 | 适配器的停机标记被无视 | A12 |
| 14 | 等待面被无视（`wait_delivery` 分流到排程） | A7、A8 |
| 15 | 调度器降级删掉（降级路径直接抛） | A10、A11 |
| 16 | 装配给 runner 传队列参数的字面量 | W1 |
| 17 | 装配给适配器传两个预算键的字面量 | W2 |

A / R / C / M 是 §2.6 的用例；W1 是 `test_app_channels_lifespan.py` 里那条断言公共设置传到每个 runner 的用例（补了三行断言），W2 是补的那条断言装配把两个预算键交给适配器的用例（§6）。

## 5. 不在本片

同一聊天在重发未决期间的出站顺序（新回复可能在一个 tick 的窗口内先到——不做每聊天的出站队列）；队列满时的背压与未到期重发的排空；其他通道的 429；`TG_MESSAGE_MAX_CHARS` 与 `_POLL_TIMEOUT_MARGIN_SECONDS`；前端。

## 6. 状态

**状态。** Delivered on `aedc6eb`，两处装配转交补了钉之后量矩阵于 `64f050c`——十七行全部一致；两轮评审各判过一次 FAIL（九条 + 五条），全部改正；三轮评审 PASS，两条 P3 已改。修前实测于 `fa63163`（`/tmp/opencode/s7-probe/probe_pre.log`）；钉点由一次调研取齐（`/tmp/opencode/s7-probe/pins.md`），设计由一次架构咨询定下（`.omo/handoff/s7/design.md`），本书引用的每一行在入册前由核对脚本对树核过。

**设计咨询。** Oracle（category oracle，2026-12-20 11:23 派出）的末条是一块 531 行、134 KB 的推理——撞了消息的长度上限，报告没有写出来；续接同一会话、要求不再读之后得到报告：`.omo/handoff/s7/design.md`（`wc -l` 373；推理块的标记在第 2 行与第 254 行，`DESIGN:` 在第 255 行；自报 13 次调用；导出 `/tmp/opencode/s7-probe/oracle-design2/` 7 条消息，报告在末条 `message-6`，与存件逐字节相同）。§2 的七条决定都出自它；它引用的行号有 19 处偏一两行，由机械核对抓出并取准后才写进 §1。

**交付。** 实现者（category deep；报告 12:29 导出）留下十六个改动文件与两个新文件未提交——主 Agent 在读报告之前先落了日志：`/tmp/opencode/s7-probe/intake-status.log` 与 `intake-stat.log`（16 文件、658 行增、217 行删，另两个新文件未跟踪）。它的报告照原样存自其会话的末条：`.omo/handoff/s7/impl-report.md`（`wc -l` 122；推理块的标记在第 2 行与第 12 行，报告从第 13 行起；导出 197 条消息，第 193 条首版、报告在末条 `message-196`；没有一条被拒的确认）。它申报了：七条客户端用例的改指与每条断言的去向、五条既有 runner 用例改成等路由 Event、二十八条新用例（A1–A18、R1–R7、C1–C3）、九处变异自检各红→绿（排空那条的用例先加固再红）、两处设计偏差（三条设置键用例落在 `test_config_settings.py`——夹取键的下界用例其实住在白名单外的 `test_channels_settings.py`；runner 保留了 WhatsApp 的统计日志机制）；**两处白名单外的连带面，它按规矩停下报了、没有自己改**：`test_app_channels_lifespan.py` 的假 runner 不认新的四个构造参数（九条用例红）、`inbound_workers.py` 的模块文档串还说三个 runner。主 Agent 派修补（category quick；报告 `.omo/handoff/s7/fix-report.md`，`wc -l` 70，标记在第 2 行与第 9 行、报告从第 10 行起；导出 17 条消息）——只动那两个文件，九条转绿。

**红探针。** 工具只打桩模块顶层的符号：方法级的限定名被拒（报 `模块顶层未找到符号`）；类符号 `TelegramResendAdapter` 打桩后两条用例是断言红（一次性模式：`failed=2, errors=0`，`/tmp/opencode/s7-probe/gatesC/redprobe-class.log`）——登记在 `backend/red_manifest.toml:836`。

**交付代码的落点**（行号按修正后的树 `432fc4a`）：适配器 `tg_resend.py`——类 `:93`、构造器 `:102`、适配器面 `:143`、停机后的 429 直接上抛 `:163`、等待面的分流 `:178-179`、`request_stop` `:182`、调度器的取用 `:222`、作业名 `:224`、降级的回落 `:259`、剩余段 `:380`、次数检查 `:401`、预算比较 `:403`。客户端 `tg_client.py:498`（`_post_send_method` 只请求一次 `:537`，夹取后的延迟进详情 `:543`）。runner `tg_runner.py:267`（构造器）、`:314`（worker 数）、`:407`（排空）、`:602`（去重）、`:611-612`（入队与队列满）、`:625`（整批入队后持久化 offset）。契约 `channel_models.py:281`（`wait_delivery`）、`:336`（`deferred`）。两个键 `models.py:1155-1156`、`:1160-1161`，校验器 `:1230`、比较 `:1245`。装配 `main.py:898`（runner 的队列参数）、`:909-910`（两个预算键）、`:913`（注册适配器）、`:918`（挂到应用状态）。登记 `backend/src/conftest.py:211-212`、`backend/.env.example:296`、`:299`；`inbound_workers.py:1`（四个 runner）。

**矩阵抓到的两处缺口与修补。** 行定义 `.omo/handoff/s7/rows_t11.py` 十七行；锚点核对时发现装配把两个预算键交给适配器这一行没有用例经过（lifespan 测试的假 runner 不记适配器的参数）——补用例（category quick；`fix2-report.md`，`wc -l` 28，标记在第 2 行与第 15 行、报告从第 16 行起；导出 23 条消息；`test_app_channels_lifespan.py:710`（类）与 `:711`（用例），注入 4 / 12.5、读应用状态里的适配器；变异自检红→绿）——提交 `d23aab9`。首跑（`run1`，树 `d23aab9`，基线 175）十二行一致、五行差：第 3、4、6、12 行多红了同一事实的另一枚钉（排程被关掉时所有排程路径的用例都红；附件失败收容；第二个聊天在被卡时靠两个 worker 被路由；队列满与 offset 往返读持久化的 offset）；**第 16 行——真发现**：装配给 Telegram runner 传队列容量、worker 数与统计间隔这一处没有用例钉住——那条断言公共设置传到每个 runner 的用例对另外四个 runner 都断言了这三个值，对 Telegram 只断言了去重窗。补三行断言（category quick；`fix3-report.md`，`wc -l` 28，标记在第 2 行与第 6 行、报告从第 7 行起；导出 22 条消息；它有一条因自己拼错路径被拒的命令，如实报了、没有换手段；`test_app_channels_lifespan.py:668` 起）——提交 `64f050c`。第二跑（`run2`）在提交落地的同时启动、树不干净，不算；第三跑（`run3`，树 `64f050c`，基线 175）十四行一致、三行差——都在必红列：第 7 行错带了属于第 12 行的两条、第 12 行缺它们、第 6 行缺自补断言后变红的 W1（首跑的输出里相邻两行的判定被主 Agent 读串了）。第四跑（`run4`）：**十七行全部一致**——第 3 行九红，第 6、12 行各四红，第 4、14、15 行各两红，其余十一行各一红。每一行都报告真实树未被碰。

**用例。** 这一节点名三十二条（行号按修正后的树 `8d35e6f`）：`test_tg_resend.py:326`（A1）、`:353`（A2）、`:365`（A3）、`:428`（A5）、`:482`（A7）、`:497`（A8）、`:655`（A15）、`:687`（A16）、`:774`（A17）与另九条；`test_tg_runner.py:551`（R1）、`:623`（R5）、`:665`（R7）与另四条；`test_tg_client.py:604`（夹到上界——改指）与 `:706`（媒体单次尝试——改指）；`test_config_settings.py:391`（C1）、`:420`（C3）与 `:409`（C2）；`test_app_channels_lifespan.py:668`（runner 的队列容量）与 `:711`（两个预算键）。

**已核。**（`/tmp/opencode/s7-probe/gatesC/rc.log`，十三个退出码全 0：后端九道 + 基线 + todo + 文案钉 + 根门禁）lint；typecheck 241 文件；comment-gates 0 违例；conftest-env；docs-truth；doc-counts；surface-check；定向 174 条（五个文件）；全量带覆盖率 4681 条、24 组；断言基线 260 文件 12948 / 1019 → 261 文件 13072 / 1029（新文件入基线、改指的用例——评审过的变化）；todo 0；文案钉 71；根门禁 0（哈希根 947——两个新文件入索引）。两次补钉之后：`gatesD/rc.log` 六个全 0（定向 34 条；基线 13074 / 1029）、`gatesE/rc.log` 五个全 0（定向 16 条；基线终值 13077 / 1029）。三个提交：`aedc6eb` 22 文件 +1988 / −229（不含基线 21 文件 +1972 / −218）；`d23aab9` 2 文件 +84 / −3（不含基线 1 文件 +81）；`64f050c` 2 文件 +6 / −3（不含基线 1 文件 +3）。

**评审一轮——FAIL（树 `58113b4`；P2 ×4、P3 ×5、零 P1；自报 15 次调用；41 个工具部件、13 条带工具的消息、共 14 条（`/tmp/opencode/s7-probe/recount-r1.log`）；结论不在末条的第一行——第 2 行到第 43 行是推理块，`VERDICT: FAIL` 在第 44 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/s7/oracle-round-1.md`（`wc -l` 134），与导出逐字节相同。它把适配器整读了一遍（474 行）并判与 §2.1–2.3 无一处偏差，客户端、runner、契约、两键、装配、登记、五条用例整读、矩阵的行定义与四跑、§6 的每一个数也都判实。九条发现，每条对载体核实后处理：

1. **P2——`inbound_workers.py` 只改了第 1 行，第 34 行与第 57 行还说三个 runner**（四个 runner 今天都用它）。修补派工时我只点了模块文档串的第一行——我的漏。*已改准*（两处都写四个）。
2. **P2——`docs/backend/channels.md` 的测试表里 `test_tg_client.py` 一行还写着单次重试与伪休眠**（第 8 条：新文件 `test_tg_resend.py` 没有行）。书 §2.7 的清单没列这一行。*已改准*：那一行的尾句改写、新文件加一行。
3. **P2——「用例」段写四十五条，段里点名的是三十二条**（树的全部新用例是四十二条——五条改指的客户端用例与五条改成等路由 Event 的 runner 用例没点名；四十五只有把 C1–C3 数两遍才够得着）。*已改准*：三十二条，并写明这一节点名的是哪些。
4. **P2——关停排水键 `shutdown_channel_worker_drain_seconds` 的说明（`models.py` 的类文档串与字段描述——向导会打印）只列企微 / QQ / WhatsApp**，Telegram runner 今天也从它取排空上限。*已改准*：两处都加上 Telegram；模板随之重新生成（生成的三件套测试与 surface-check 先红后绿）。
5. **P3——停机后的未决数被重复计数**：`request_stop()` 把全部未决记录计入丢弃数并清空；之后到期的一次性作业在停机分支里又加一——同一条消息记两次。*已改准*：停机分支不再计数（记录已在 `request_stop()` 计过），用例补了一条断言停机后到期的作业不把记录重复计数（变异自检红→绿）。
6. **P3——A6 按 10 毫秒轮询等第二个聊天被路由**（`_wait_until`，5 秒上限），不是等事件——与书 §4.1 的「等事件、不等时间」相悖。*已改准*：假路由器在两个聊天都处理过后置一个 Event，用例 `wait_for` 它；`_wait_until` 没有别的使用者，删除。
7. **P3——排空用例的名字许诺了计数却没读、失败时泄漏任务**。*已改准*：用例读停机时 `stop_inbound_workers` 的那一条 WARNING 记录（runner 与其它通道一样丢弃结局读数——计数只能从日志面读），并套上 try/finally。
8. **P3——文档测试表缺 `test_tg_resend.py` 一行**（并入第 2 条）。
9. **P3——§4.1 写 `test_tg_resend.py` 十四条、文件里是十八条，书没对上**（四组各拆成两条）。*已改准*。

修正落在两个提交里：`603d04c`（适配器的停机分支、两个测试文件、`inbound_workers.py` 两行、`models.py` 两处说明、`channels.md` 两行；7 文件 +43 / −33——门禁 `gatesG/rc.log`：lint、typecheck 241、comment-gates 0、docs-truth、doc-counts、定向 116 条（四个文件）、基线 13080 / 1029、todo、文案钉 71 全 0；surface-check 与 coverage-gates 各红一次——`test_generated_trio_matches_committed_files`：说明文字是生成三件套的一部分，提交里的模板落后了）→ `432fc4a`（模板重新生成，1 文件 +1 / −1；surface-check 0、三件套用例 10 条、根门禁 0）。它列为未核：「19 处偏一两行」（载体是机械核对的首次输出——`pairs=164 ok=145 fail=19`，主 Agent 的终端、没有日志）；九处变异自检与九条 lifespan 转绿；`模块顶层未找到符号`；「注入 4 / 12.5」与第三跑的基线；七条之外的用例体；`comment-gates 0 违例`的计数（主 Agent 此后读了日志：`violations=0`）；另外三处 `worker_drain_timeout_seconds` 调用点属于谁；机器的时区。

**修正后的矩阵**：在记录入册的提交 `155067d` 上重跑（`run5`，基线 175）——十七行全部一致，红数分布与第四跑相同（第 3 行九红，第 6、12 行各四红，第 4、14、15 行各两红，其余十一行各一红）；每一行都报告真实树未被碰。那一跑的树是主 Agent 终端里启动前打印的 HEAD，日志本身不记树。

**评审二轮——FAIL（树 `8783182`；P2 ×3、P3 ×2、零 P1；自报 12 次调用；22 个工具部件、5 条带工具的消息、共 6 条（`/tmp/opencode/s7-probe/recount-r2.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/s7/oracle-round-2.md`（`wc -l` 76），与导出逐字节相同。它逐条核了一轮的九条修正——八条按要求改了（排空用例那条带着下面的限度）、一轮记录的每个数、两段状态、修正后的矩阵、核对脚本与两个测试文件（56 条）。五条发现，每条对载体核实后处理：

1. **P2——一轮第 9 条点名的是 §4.1 那一行的「十四条」，我改的却是 §2.6**：被点名的那一行原封未动；记录里的复述还写着 §2.6。我的疏漏——改的是印象里相近的行，不是评审点名的那一行。*已改准*：§4.1 写十八条；复述改回 §4.1。
2. **P2——我为对上数补的括号把第四个拆分的组写成了值班**：值班落地为一条用例（同时断言 `SENT` 与 `FAILED`），第四个拆分的是调度器降级（缺失与抛错各一条）。*已改准*。
3. **P2——`test_inbound_workers.py:87` 的文档串还说三个 runner**（全源码树里最后一处；白名单外，与一轮第 1 条同型）。*已改准*：四个 runner；文件补进 §3 的白名单。
4. **P3——排空用例只断言停机时有一条 WARNING、没断言丢弃的数字**：消息里的数字不对用例也不会红。*已改准*：从那条 WARNING 的消息里读出数字、断言为 1（修补者先试了 `record["args"]`——loguru 的记录没有这个键，只有格式化后的消息）。
5. **P3——三条新 runner 用例的第二次等待用的是既有的有界轮询 `_run_until`（10 毫秒一步）**，与 §4.1 的「等事件、不等时间」相悖。*已改准*：假客户端与假路由器各发自己的事件，三条用例等事件；修补者把旧用例里的十七处轮询也一并改成了等事件——`_run_until` 再无调用者（保留定义）。

两次修补合在一个提交里：`8d35e6f`（`test_tg_runner.py` 与 `test_inbound_workers.py`；3 文件 +48 / −25，含基线——门禁 `gatesI/rc.log` 七个全 0：lint、typecheck 241、comment-gates 0、定向 71 条、全量 4682 条、基线 13081 / 1029、根门禁；修补者自跑三遍 38 / 38 / 38、变异自检红→绿）。它列为未核：第五跑在哪棵树上（见上）、`432fc4a` 之后 coverage-gates 有没有重跑（此刻有了：4682 条）、两处变异自检与一轮列出的未核项、修正 diff 之外的六个用例行、`test_tg_resend.py` 前 299 行、`tg_resend.py` 的 `request_stop` 正文、`wecom_fakes.py` 的「伪休眠」一行（片外）；二轮记录点名的那几个门禁数字（`gatesG/rc.log` 十五个退出码里三个非零，那句只点名了两个红——第三个是 `603d04c` 入仓后、模板重新生成前的那次根门禁）；`test_tg_runner.py` 在二轮报告点名的那两段范围之外。

**评审三轮——PASS（树 `64b9ba5`；P3 ×2、零 P1、零 P2；自报 12 次调用；22 个工具部件、5 条带工具的消息、共 6 条（`/tmp/opencode/s7-probe/recount-r3.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/s7/oracle-round-3.md`（`wc -l` 53），与导出逐字节相同。它逐条核了二轮的五条修正与补强的用例（从代码推出：去重删掉后 `handled` 是三条、断言必红；第七跑的日志 `rows_mismatched=0` 与其启动时刻同提交吻合——「并发启动」属实）、矩阵第六 / 八跑的日志、二轮记录逐数、两段状态、核对脚本（63 个行号引用）与 runner 测试文件（38 条）。两条 P3，每条核实后处理：

1. 二轮记录里一个叠字（「缺缺失」）。*已改准*。
2. **二轮记录的未核清单少列两项**——其中一项有分量：`gatesG/rc.log` 十五个退出码里三个非零，那句只点名了两个红。*已补全*（上面）。

它列为未核：停机 WARNING 的原文（丢弃数只有一个数字串、等于 1 靠用例通过）、`gatesG` 的门禁数字（只核了计数）、`gatesI` / `gatesJ` 的内部计数与两处变异自检、三跑各自的树（日志不记树，只靠时刻吻合）、行定义文件的内容（只核了修改时刻与 `rows=17`）、补强前的用例正文、七段范围之外的 runner 测试与前两轮已判实的一切。

**通过轮。** 第三次派出，评审树 `64b9ba5`；它覆盖的代码在 `aedc6eb` 到 `4e63537`。通过轮之后树只因本书改动；此后只在拉取请求开出来之后因台账的切片记录再变。

**二轮修正后的矩阵。** 第六跑（`run6`，树 `da52f22`，基线 175）十六行一致、第 11 行差：去重删掉后 `test_duplicate_update_routed_once` 不再红——那条旧用例在改等事件之后等的是第二次处理，去重没了第二次处理恰好是重复的那条（文本相同），断言照样过；**改等待点把旧用例削弱了**。补强（category quick；报告 `.omo/handoff/s7/fix6-report.md`，`wc -l` 49，推理块的标记在第 2 行与第 10 行、报告从第 11 行起；导出 16 条消息，报告在末条 `message-15`；零被拒）：第二批的 update 6 用不同的文本、断言精确的文本序列（两行）；变异自检红→绿；它逐条复查了改过等待点的十七条用例，没有第二处薄弱——提交 `4e63537`（2 文件 +3 / −3，含基线；门禁 `gatesJ/rc.log` 七个全 0：lint、typecheck、comment-gates、定向 56 条、基线 13081 / 1029、文案钉 71、根门禁）。第七跑（`run7`）与那次提交并发启动、树不干净，不算。第八跑（`run8`，树 `4e63537`，基线 175）：**十七行全部一致**，红数分布与第四跑相同。
