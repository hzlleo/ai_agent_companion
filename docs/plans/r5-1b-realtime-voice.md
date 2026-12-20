# 切片 R5-1b：实时语音两个既有缺陷（T36 + T35）——任务书

**状态。** Delivered on `4c0f965`——T36 在 `2df5eda`、T35 在 `4c0f965`，六条新用例，矩阵九行第二、三跑全部一致；两轮评审——一轮 FAIL 的四条已改正，二轮 PASS（它的一条 P3 放行前改掉）。修前实测于 `3ecd3a8`（`/tmp/opencode/r51b-probe/probe_pre.log`），钉点由一次调研取齐（`.omo/handoff/r51b/inquiry.md`，报告从第 59 行起），设计由一次架构咨询定下（`.omo/handoff/r51b/design.md`，报告在其第一行起、共 48 行；首条撞了长度上限，续接后写出——§6），本书引用的每一行在入册前由核对脚本对树核过。

**一片一句话。** 用户拍板（`docs/LEDGER.md:282`）：实时语音的两个既有缺陷都纳入、合成一个小片、T36 在前——债表行 `docs/LEDGER.md:4996`（T36，打断之后排队话语停滞）与 `docs/LEDGER.md:4995`（T35，前一段的流式识别握手仍在途时下一段起说）。两个缺陷基线 `ee1295f` 即存在，由 R5-1a 语音单元的 Oracle 深审发现（`docs/plans/r5-1a-voice.md:20`）。

## 1. 修前实测（`3ecd3a8`）

**1.1 T36 的机制。** 打断在 `_trigger_barge_in`（`backend/src/packages/harness/voice/realtime_session.py:1683` 起）：有在途轮次时打断计数加一（`:1698-1700`），取消局部转写与流式识别（`:1706-1708`），其中 `_cancel_inflight_turn(drop_pending=False)` 保留待生成队列（文档串 `:1738-1740`；`:1761-1764` 的清队列分支不走），槽位放空（`:1752`）、空闲事件置位（`:1767`），相位回到聆听（`:1718`），最后一条日志到 `:1728` 为止——**整个函数没有一处调用 `_try_start_next_turn`**。开轮只有四个触发点：转写完成（`:1284`）、新话语入队（`:1296`）、重排等待到期（`:1372`）、轮次收尾（`:1677`）。`_handle_vad_event`（`:696`）的 VAD 丢弃分支（`:730-739`）只清语段身份、取消流式识别，不放行。客户端发 `end` 后走 `_handle_end`（`:1770`）→ `_drain_before_close`（`:1786` 起）：槽位空闲且队列为空才返回（`:1798-1799`），否则在已置位的空闲事件上等（`:1800-1808`）——不是在等，是在空转；看门狗（`:1831` 起，空闲超时在 `:1836`）到点后关会话，排空循环的关闭分支以 `drop_pending=True` 取消在途工作（`:1813-1815`），队列在 `:1762` 被清掉。

**1.2 T35 的机制。** `_start_stream_asr_if_available`（`realtime_session.py:947` 起）在 `:966-967` 早退——有连接或握手缓冲在途就返回，早退在前导帧播种（`:968-970`）之前；握手缓冲是单一字段 `_stream_asr_pending`（`:322`）。握手成功时 `_open_stream_asr` 取走缓冲（`:1004-1005`），语段已被切走则取消句柄返回（`:1006-1008`）——零帧。语段切断时 `_take_stream_asr` 返回空（调用点 `:773`），既不取消在途的握手也不计数——唯一计数的降级在 `_degrade_stream_asr`（`:1143-1162`，计数在 `:1154`）。握手在途期间 `_schedule_partial` 直接返回（`:885-886`），下一段没有任何中途字幕。

**1.3 修前探针**（`/tmp/opencode/r51b-probe/probe_pre.py`，从 `backend/` 以 `pixi run python` 跑；`--fixed` 即修后读法）：三个场景各起一个真实会话，经 `run()` 与上行消息驱动，零真实等待（`SteppedSleeper`，`backend/src/tests/realtime_fakes.py:510`）。十条检查全中（`RESULT PASS | reading the defects`）：

- **场景 A——手动打断**：两段转写先都挂起，先放第一句开轮、再放第二句入队（用例 `backend/src/tests/unit/test_realtime_session.py:1293` 的搭法），再发手动 `barge_in`。量到：打断后队列仍 1 条、`chat.calls == ['第一句']`（没有开轮）；发 `end` 后 300 轮事件循环里 `_turn_idle_event.wait` 被调 **49** 次（空转）；推进伪时钟越过空闲超时后 `closed(idle_timeout)`，第二句从未生成。
- **场景 B——打断的语音被丢弃**：`vad_min_speech_ms=500`、两帧短促语音（每帧 100 毫秒——`realtime_fakes.py:37`；VAD 的丢弃判据在 `backend/src/packages/harness/voice/realtime_vad.py:309`）。量到：`segments_discarded == 1`、打断触发，其余与 A 相同（49 次空转、`idle_timeout`、第二句未生成）。
- **场景 C——残留握手**：第一段握手挂起，切段时落到批量转写，轮次结束回到聆听，第二段起说。量到：起说时相位聆听、`open_asr_stream` 只被调 1 次、两段都走批量、第二段 0 条中途字幕、残留句柄零帧被取消、`stream_asr_fallbacks == 0`、`stream_asr_connections == 0`。

**1.4 既有契约与先例。** 打断的话语先于打断前已排队的旧话语被回答——用例 `test_realtime_session.py:1293`（纪元排序 + 即时开轮，断言 `chat.calls == ["第一句", "第三句", "第二句"]`）。`end` 排空按语段序号生成（`:1442`）——它经过的是忙槽位或在途转写，从不走空闲槽位那一支。流式一面的用例（`backend/src/tests/unit/test_realtime_session_streaming.py`）钉着握手缓冲回放各恰一次（`:395`）、前导帧受连接缓冲上限约束（`:456`）、握手失败回退（`:176`）——**没有一条握手重叠的用例**。装配体：`SessionHarness`（`test_realtime_session.py:66`）、`StreamSessionHarness`（`test_realtime_session_streaming.py:51`）；假件的旋钮——`asr_gates`、`asr_texts`、`asr_stream_open_gate`（`realtime_fakes.py:298`，每次握手共用同一个事件，`:336-337`）、`FakeAsrStreamHandle`（`:579`）。

**1.5 陈述这些行为的文档。** 模块文档串的开轮一句（`realtime_session.py:28-35`）、优雅关闭一句（`:64-66`）、失败清单（`:20-24`）、握手文档串（`:952-958`）；`docs/backend/realtime-voice.md` 的流式一列（`:11`）、回退一句（`:17`）、开轮一句（`:62`）、`end` 一行（`:135`）、回退表（`:234-235`）；指标说明（`backend/src/packages/harness/voice/realtime_models.py:738`）；R5-1a 任务书把残留握手记为另一个缺陷的那句（`docs/plans/r5-1a-voice.md:4`）；台账的边界了结（`docs/LEDGER.md:5044`）。

## 2. 设计（架构咨询定下；每条附理由）

**2.1 T36——放行点按来由分。** 手动打断：在 `_trigger_barge_in` 的最末（相位推进 `realtime_session.py:1718` 与日志 `:1719-1728` 之后）调一次 `_try_start_next_turn()`，带一道守卫——没有任何在途转写携带比队首更新的纪元（`_transcribing` 里的纪元都不大于队首的）。VAD 打断：`_trigger_barge_in` 里什么都不加；在 `SEGMENT_DISCARDED` 分支的末尾无条件调一次 `_try_start_next_turn()`（它自带槽位 / 关闭 / 空队列的守卫，`:1307-1312`）。理由：打断时立刻放行会破坏 §1.4 的契约——VAD 打断发生在新语音的转写存在之前（`:714`），第二句会抢在第三句前面；VAD 打断的语音只有三种结局，每种都有触发点：出了转写（`:1296`，新纪元排在前面）、转写失败或为空（`:1284`）、被丢弃（新增的那一次）。更新纪元的守卫堵一个洞：第一句在途、用户说第三句（VAD 打断、纪元已加一）、第三句已切且转写在途，此时再按手动打断——没有在途轮次但相位在思考，不设守卫就会先答第二句。相位不必是聆听：正常路径本来就从思考相位开轮（相位表 `docs/backend/realtime-voice.md:184-187`），要紧的是下行顺序——放行在 `state(listening)` 之后。纪元：话语在起说时定格（`realtime_session.py:717`），只有取消轮次的打断才加一（`:1698-1700`），排序键不变（`:1293`）。

**2.2 T36——排空循环不再等空闲槽位。** `_drain_before_close` 的 `realtime_session.py:1798-1799` 改成：槽位空闲时——队列为空就返回；否则先 `_try_start_next_turn()`；仍空闲（队首被重排等待压着，`:1323-1328`）就 `_wait_drain_progress(list(self._transcribe_tasks))` 再 `continue`。空闲等待（`:1800-1808`）只在槽位忙时才走到——那时事件已被 `_begin_turn` 清掉（`:1393`），只在轮次收尾（`:1675`）或取消（`:1767`）时重新置位。不加新原语、不清事件、不改 `_wait_drain_progress`。坦白的限度：§2.1 落地之后，排空循环见到的每个空闲槽位加非空队列都已先被放行，这道守卫是兜底。可观测的只有公共结局（`closed` 的原因、排队话语是否生成、`SteppedSleeper` 从未被触发）——探针里的等待次数（修前 49、修后 1——剩下那一次是忙槽位上的正当等待）作切片证据，不作断言。

**2.3 T35——两个握手可同时在途，缓冲按身份归属。** `_stream_asr_pending` 仍是一个普通列表，指最新一次握手的缓冲；新增一个字段记在途握手属于哪个语段。早退改成：有活连接就返回；在途握手属于当前语段也返回（同一段重复起说不重新播种、不丢自己的窗口帧）；**属于已切走的语段的在途握手被顶替**——新段播种自己的前导帧、起自己的握手。取缓冲与清缓冲（`realtime_session.py:1004-1005`）和预算拒绝分支（`:994`）都只在 `self._stream_asr_pending is buffer` 时动手——先完成的握手拿不走别人的缓冲；残留握手完成时句柄照旧被取消、零帧（`:1006-1008` 已有）。帧的账：前导帧按次播种（`:969`），之后的每一帧经 `_feed_stream_asr`（`:1027-1035`）只去最新一次握手的缓冲或连接；残留的那次完成时什么也拿不到。不选先取消残留握手再起新的、也不选切断即取消：`_spawn` 在 `:970` 丢弃了握手任务的引用、握手体没有取消路径——取消落在回放循环（`:1013`）或 `_cancel_handle`（`:1190-1191` 只接 `Exception`）会泄漏句柄，正是 `_finish_stream_segment` 需要取消安全版（`:1106-1108`）的原因。**前提已核**：`VoiceService.open_asr_stream`（`backend/src/packages/harness/voice/voice_service.py:339` 起）是预算闸（`:387-397`）加 `client.open`（`:399-403`），`Qwen3AsrStreamClient.open`（`backend/src/packages/harness/voice/asr_stream_client.py:253` 起）每次各开一条传输连接（`:280`）——代码里没有单客户端的流数上限；供应商侧是否拒绝第二条连接未知，记在 §2.8。既有用例不动：回放各恰一次（`test_realtime_session_streaming.py:395`）、只喂一次（`:426`）、前导帧上限（`:456`）、帧上限（`:493`）读的都是那个普通列表。

**2.4 T35——计数与日志。** 语段切断时自己的握手仍在途、落到批量（`realtime_session.py:773` 取到空且 `_stream_asr_pending is not None`）：计入既有的 `stream_asr_fallbacks`，并记一条 `logger.info`（每个语段一次）。不走 `_degrade_stream_asr`——那是会话级的降级（置不可用、取消活连接、一次告警），而这里通道是好的，只是语段跑在了握手前面。不新增计数器：一个没人据以行动的区分不值一个模型字段、一行文档串、关闭日志和指标文档的改动。不是 warning（留给真正的降级），不是每会话一次（它是逐语段的，反复出现正是供应商慢的信号）。

**2.5 用例（六条新用例，全异步、经 `run()`、零真实等待；咨询列的第七条是排空循环不配单独用例）。** T36，落在 `test_realtime_session.py`：
- N1 `test_manual_barge_in_generates_queued_utterance`——探针场景 A 的搭法；钉 `chat.calls == ["第一句", "第二句"]` **在发 `end` 之前**，再钉 `end` 后 `closed` 的原因是 `client_end`、`active_task_count == 0`。`end` 之前的那条断言防止排空守卫掩盖被删掉的放行。
- N2 `test_vad_barge_in_discarded_speech_generates_queued_utterance`——`vad_min_speech_ms=500`、两帧短促；钉 `segments_discarded == 1`、一条 `interrupted`、`end` 之前 `chat.calls == ["第一句", "第二句"]`。
- N3 `test_manual_barge_in_during_interrupting_speech_transcription_keeps_its_order`——VAD 打断、第三句的转写挂起、手动打断、放行转写：`chat.calls == ["第一句", "第三句", "第二句"]`（钉那道更新纪元的守卫）。
- 排空循环不配单独的用例：它无法单独变红（§4.2）；N1 与 N2 的 `end` 后半就是它的覆盖。

T35，落在 `test_realtime_session_streaming.py`：
- N4 `test_next_segment_gets_its_own_stream_while_an_earlier_handshake_is_in_flight`——第一段握手挂起、切段、第二段起说：`open_asr_stream` 两次、第二段有一条中途字幕；第一道闸放开后残留句柄被取消且 `fed == []`。
- N5 `test_earlier_handshake_completing_first_leaves_the_later_segment_buffer_intact`——两次握手都挂起、先放开第一道的闸；只钉帧：残留句柄 `fed == []`，第二段的句柄 `fed` 恰等于第二段的窗口帧各一次；不读 `_stream_asr_pending`。
- N6 `test_segment_cut_before_its_handshake_completes_counts_the_fallback`——`stream_asr_fallbacks == 1`、那个语段出现在批量调用里、下一段照样得到握手；不钉日志文字。

两条 T35 用例需要逐次握手的闸：`asr_stream_open_gate` 是每次握手共用的一个事件——给假件加 `asr_stream_open_gates`（按调用序的列表，用尽后退回共用的那个）。既有用例一条都不改期望。

**2.6 提交的顺序与形。** 两个代码提交、一个 PR，T36 在前，各带自己的用例与文档（断言基线随各自的用例并入）。提交一（T36）：`realtime_session.py`、`test_realtime_session.py`、模块文档串的开轮与优雅关闭两句、`docs/backend/realtime-voice.md:62`、`:135`、`:222-223`。提交二（T35）：`realtime_session.py`、`test_realtime_session_streaming.py`、`realtime_fakes.py`、模块文档串的失败清单与握手文档串、`docs/backend/realtime-voice.md:11`、`:17`、`:234-235`、指标说明、`docs/plans/r5-1a-voice.md:4` 那句收窄。台账的两行（T36 / T35）与边界了结不在这两个提交里——它们随切片记录在收尾时改（与此前各片一致）。分两个提交：各关各的债表行，回退 T35 不会重开 T36 的用例。咨询的全仓扫描没有跑成（它的 include 写错了）——实现者重跑，书里记每一处命中。

**2.7 咨询点出的风险。** 最可能的一处：手动打断之后紧接着说话——第二句现在在按键那一刻就开轮，下一次起说把它当作 VAD 打断取消，第二句像任何被打断的轮次一样消失（`realtime_session.py:1339` 弹出后不再入队）；这符合既有的规则：被打断的轮次不重生成，但用户看得见——写进打断一节的文档。VAD 打断之后的长静默：用户在新句子说完、转写出来之前听不到旧回复——那正是 `test_realtime_session.py:1293` 的既有契约，窗口有界；被丢弃则立刻放行。重排等待：新调用点进的是同一个 `_try_start_next_turn`，被压住的队首保留原期限、重排等待照样续上，没有新的时序。相位在思考时的路径：起说分支（`realtime_session.py:703`）先触发打断（`:714`），打断里的取消（`:1707`）清掉了连接与缓冲，`:718-724` 什么也找不到、`:726` 起新握手——所以今天 T35 只从聆听相位发生（切断 `realtime_session.py:773` 不动在途的握手）；修在 `:966-967` 的公共路径上，两条路径都盖住。

**2.8 记下、不折进本片的风险。** 供应商侧对同一客户端的第二条并发连接是否拒绝——代码里没有上限，文档里没有承诺；若被拒绝，新段的握手走失败路径（会话级降级一次），比今天的静默回退响、不会更坏。残留握手被取消时照旧落一行用量（`voice_service.py` 的计次包装：干净取消落一行）——今天的缺陷路径已经如此，两个在途时是两行。N1 的搭法里第二段起说时相位在思考、没有在途轮次——它会触发一次什么都不取消的 VAD 打断（既有行为，日志里有一条 `turn_id=None` 的打断告警），本片不动。

## 3. 白名单

**源码**：`backend/src/packages/harness/voice/realtime_session.py`（两次提交各改各的段）、`backend/src/packages/harness/voice/realtime_models.py`（指标说明一句）。

**测试**：`backend/src/tests/unit/test_realtime_session.py`（N1–N3）、`backend/src/tests/unit/test_realtime_session_streaming.py`（N4–N6）、`backend/src/tests/realtime_fakes.py`（逐次握手的闸）、`scripts/.assertion_baseline.json`（新用例的断言并入——随两个代码提交各变一次）。

**文档**：`docs/backend/realtime-voice.md`、`docs/plans/r5-1a-voice.md`（一句）、`docs/LEDGER.md`、本书。

## 4. 用例与矩阵

**4.1 用例。** §2.5 的六条新用例（N1–N3 在 `test_realtime_session.py:1471`、`:1511`、`:1562`；N4–N6 在 `test_realtime_session_streaming.py:578`、`:625`、`:681`）；既有用例一条不改期望。全部 `async def`、经 `run()` 驱动、等事件或消息谓词、不定时睡眠；N1–N3 不用 `fire()`。

**4.2 矩阵（实测值；`run2`，树 `4c0f965`，基线 78）。** 九行——预填的十行里第 5、6 行是同一处改动（排空守卫删掉即空闲等待恢复到空闲槽位），合并为一行；行定义 `.omo/handoff/r51b/rows_r51b.py`，锚点是交付代码的原文，九个锚点各命中一次；执行器每行跑两个测试文件：

| # | 变异 | 必红（实测） |
|---|---|---|
| 1 | T36 手动打断的放行删掉 | N1 |
| 2 | T36 来由守卫取反（VAD 放行、手动不放） | N1、N3、既有契约用例 K1（三红——比预填多 N3：取反后 VAD 打断在新语音的转写登记之前就放行了旧话语，顺序变成旧话语在前） |
| 3 | T36 更新纪元的守卫删掉 | N3 |
| 4 | T36 丢弃分支的放行删掉 | N2 |
| 5 | T36 排空循环的改动还原到原来的两行 | 不钉——零红：两处放行已盖住可达的空闲槽位加非空队列状态，这道守卫是兜底；空转消失的证据是探针的等待次数（修前 49、修后 1） |
| 6 | T35 早退恢复原样 | N4、N5、N6（三红——比预填多 N5、N6：三条都等第二段握手） |
| 7 | T35 归属检查删掉（先完成的握手拿走缓冲） | N5 |
| 8 | T35 残留取消删掉 | N4、N5 |
| 9 | T35 计数删掉 | N6 |

首跑（`run1`）九行里八行一致、第 2 行差——差在预填的必红列（少了 N3），不在用例；按实测补上之后第二跑九行全部一致，每一行都报告真实树未被碰。

## 5. 不在本片

握手任务的可取消化（取消安全的握手体——今天靠完成后零帧取消兜住）；被打断的轮次不重生成这一规则本身（§2.7 的风险只写进文档）；供应商侧并发连接的上限（未核）。

## 6. 状态

**状态。** Delivered on `4c0f965`（T36 在 `2df5eda`、T35 在 `4c0f965`），矩阵九行三跑（第二、三跑）全部一致；两轮评审——一轮 FAIL 的四条已改正，二轮 PASS（它的一条 P3 放行前改掉）。

**设计咨询的过程。** 首跑的末条消息撞了长度上限——132 KB、473 行全是推理、没有报告（导出 `/tmp/opencode/r51b-probe/design/` 的 `message-2`）；续接同一会话、要求不再读、按八项决定的固定形写 140 行以内，得到 `.omo/handoff/r51b/design.md`（`wc -l` 48，结论在首行，自报 10 次；重数 18 个工具部件、4 条带工具的消息、共 6 条——`/tmp/opencode/r51b-probe/recount-design.log`）。它留了一个未决条件（T35 两个握手在途的前提——供应商侧有没有单流上限），主 Agent 读了 `VoiceService.open_asr_stream` 与 `Qwen3AsrStreamClient.open` 后定了（§2.3）。

**两个阶段、两个提交（T36 在前）。**

- **T36——`2df5eda`**（4 文件 +190 / −11，含基线；不含基线 3 文件 +187 / −8）。实现者的报告 `.omo/handoff/r51b/impl1-report.md`（`wc -l` 104，结论在首行；导出 61 条消息，报告在末条 `message-60`；零被拒）：N1 / N2 在未改的树上红（排队话语在 `end` 之前从未开轮）、N3 在未改的树上绿（它钉的是修复之后才存在的守卫——红靠变异自检：守卫删掉即红）；五处变异自检与 §4.2 的实测一致（排空那处不单独红）；门禁全 0（定向 75 条、覆盖门 4694 条、基线 262 文件 13127 / 1029——`/tmp/opencode/r51b-probe/gatesC/`）。主 Agent 整读了 diff：丢弃分支末尾的放行（`backend/src/packages/harness/voice/realtime_session.py:749`）、手动打断的放行与两道守卫（`:1769-1774`）、排空循环的守卫（`:1844-1853`）与设计一致；`_transcribing` 是 `(纪元, 语段序号)` 的集合，守卫表达式对。
- **T35——`4c0f965`**（7 文件 +200 / −24，含基线；不含基线 6 文件 +197 / −21）。实现者的报告 `.omo/handoff/r51b/impl2-report.md`（`wc -l` 173，推理块的标记在第 2 行与第 67 行、报告从第 70 行起；导出 87 条消息，报告在 `message-79`；零被拒）：三条用例在未改的树上全红；四处变异自检（早退还原时三条都红——比预填多两条，实测即记录）；门禁全 0（定向 78 条、覆盖门 4697 条、基线 262 文件 13146 / 1029——`/tmp/opencode/r51b-probe/gatesD/`）。它报了两处经证据裁定的偏差：假件的门闩等待放在句柄登记之后（`asr_stream_handles[0]` / `[1]` 按调用序归属，探针与 N4 / N5 的钉点都依赖这个序——`backend/src/tests/realtime_fakes.py:301`、`:339`）；N5 在推后续帧与放开第二道闸之间加了一个排空等待，否则变异 7 测不到红。主 Agent 整读了 diff：早退改形（`realtime_session.py:988-994`）、归属检查两处（`:1036`、预算拒绝分支）、残留取消（`:1040`）、切断时的计数 + info（`:785-795`）与设计一致；N5 用不同的振幅区分两段的帧、只断言帧。

**探针。** 修前读法十条检查全中（§1.3）。修后读法里主 Agent 自己犯了一个错：把 `_turn_idle_event.wait` 换成立即返回 True 的函数来数调用次数——等于把事件伪装成已置位，修后的排空循环自然还在转；T36 的实现者如实报了那条红。改成包住真实等待（计数后真的去等）之后：修前树的导出上重读仍是 49 / 49（`gatesC/probe_defect_reread.log`），修后 1 / 1。修后读法八条全 ok（`gatesD/probe_fixed.log`）：场景 A / B——打断后排队归零、两句都生成、`end` 之后只等一次、没推时钟、`client_end`；场景 C——相位聆听、第二次握手、第二段走自己的流、残留句柄零帧取消。

**矩阵。** §4.2：九行，首跑八行一致、第 2 行差在预填的必红列（少了 N3），第二跑九行全部一致，每一行都报告真实树未被碰。

**文档随两个提交改准的句子**：会话模块文档串的开轮一句（`realtime_session.py:39`）、优雅关闭一句（`:71`）、失败清单的例外（`:23`）、握手文档串（`:976`）；`docs/backend/realtime-voice.md` 的流式一列（`:11`）、回退一句（`:17`）、开轮一句（`:62`）、`end` 一行（`:135`）、打断时序图的一行（`:224`）与用户可见的连带效果一句（`:229`）、回退表新行（`:237`）；指标说明（`backend/src/packages/harness/voice/realtime_models.py:738`）；R5-1a 任务书的那句收窄改为指向本片（`docs/plans/r5-1a-voice.md:4`）。

**已核。**（`/tmp/opencode/r51b-probe/`：`probe_pre.log`、`recount-design.log`、`refs_check.py`、`gatesB/`、`gatesC/`、`gatesD/`、`run1/`、`run2/`、`impl1/`、`impl2/`、`design/`、`inquiry/`；行定义与装配器在 `.omo/handoff/r51b/`。）

**评审一轮——FAIL（树 `e1f573a`；P2 ×2、P3 ×2、零 P1；自报 16 次调用；28 个工具部件、6 条带工具的消息、共 7 条（`/tmp/opencode/r51b-probe/recount-r1.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/r51b/oracle-round-1.md`（`wc -l` 88），与导出逐字节相同。它自己重跑了探针的修后读法与 78 条用例，整读了两个源码 diff（逐块对设计）、六条用例（逐条读钉点：N1 / N2 在 `end` 之前断言、N5 只断言帧、N6 不钉日志文字）、探针的计数器（确认包住真实等待、不改语义）、十三句改过的文档（全部判现在为真）、矩阵的两份日志、§6 逐数与两段状态、核对脚本。四条发现，每条对载体核实后处理：

1. **P2——记录里写「修后读法十一条全 ok」，载体里是八条**（A / B 各三、C 两条）；主 Agent 把修前读法的十条带到了修后读法上，而核对脚本里恰恰没有这条数字的对照——已加。*已改准*：八条。
2. **P2——§2.2 写探针的等待次数「49 → 0」，实测修后是 1**（书里另两处写的都是 1——同一个量两个修后值）。*已改准*：49 → 1，并点明剩下那一次是忙槽位上的正当等待。
3. **P3——§3 白名单漏了断言基线**（两个代码提交都改了它）。*已补全*。
4. **P3——两条取消路径只清了握手缓冲、没清新加的语段归属字段**（`_degrade_stream_asr` 与 `_cancel_stream_asr`；报告点名的位置原文是「backend/src/packages/harness/voice/realtime_session.py:1184, :1204」——那是树 `e1f573a` 上的行）——今天无害（唯一的读点以缓冲非空为前提），但是半清。*已改准*：两处都成对清（主 Agent 改的两行；修后每一处写缓冲的地方都同时写归属字段——`realtime_session.py:1184-1185` 与 `:1205-1206`）。

它顺带指出一处不算发现的出入：§2.6 原文把台账两行写在两个代码提交里，而两个提交都没碰台账——主 Agent 本来就在收尾时改台账，§2.6 已改准。修正入册（`6cc0833`：会话文件两行 + 本书；定向 78 条、覆盖门 4697 条、探针修后读法八条 ok——`/tmp/opencode/r51b-probe/gatesF/`）之后矩阵重跑（`run3`）：九行全部一致，红数分布与第二跑相同。它列为未核：七十二条既有用例的正文、两份实现者报告的前 72 行之外、「零被拒」、首跑末条「473 行全是推理」只核了没有 `DESIGN:` 行、§1 的修前行号只经核对脚本、`probe_pre.log` 与 `gatesB/`、lint / typecheck / 覆盖门、供应商侧的并发上限。

**评审二轮——PASS（树 `7146296`；P3 ×1、零 P1、零 P2；自报 12 次调用；22 个工具部件、5 条带工具的消息、共 6 条（`/tmp/opencode/r51b-probe/recount-r2.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/r51b/oracle-round-2.md`（`wc -l` 51），与导出逐字节相同。它核了四条修正（第 4 条：两行恰加在缓冲清理的旁边、五处写点各自成对）、§2.6（台账不在两个提交里——`git diff` 为空）、一轮记录逐数（除下面那条）、挪动的行号（`:1769-1774` 与 `:1844-1853` 精确）、两段状态句（「第二跑全部一致」为真——它没有声称是最近一跑；第三跑记在别处）、核对脚本与 78 条用例。一条 P3：一轮记录复述第 4 条时写的 `realtime_session.py:1205` 是 HEAD 上的行，而它复述的报告点的是树 `e1f573a` 上的第 1204 行——*已改准*（上面第 4 条：报告的定位按原文引用并注明那棵树，修正后的行号用 HEAD 上的引用）。它列为未核：核对脚本里新加的八条对照（只看了输出）、几份根门禁日志、`/tmp/opencode/r51b-matrix/`、树 `e1f573a` 上第 1205 行的原文、两个函数的 `def` 行、一轮已判实的一切、lint / typecheck / 覆盖门、供应商侧的并发上限。

**通过轮。** 第二次派出，评审树 `7146296`；它覆盖的代码在 `2df5eda`、`4c0f965` 与 `6cc0833`，此后的提交只动本书。两轮加起来，两处修复、六条用例、探针、十三句文档与矩阵从未被判过缺陷；五条发现全在记录的数字与行号、白名单与两行半清的取消路径上。
