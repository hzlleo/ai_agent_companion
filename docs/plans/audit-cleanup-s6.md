# 审计 S6：清理——诊断截断常量归一、死代码按裁定注释——任务书

**状态。** Delivered on `d4e1912`；矩阵量于 `129bd3c`，四十二行全部一致；一轮评审 FAIL 的六条已改正（`0310b31` 与本书）；二轮评审 PASS，四条 P3 已改。修前实测于 `63e24cb`（`/tmp/opencode/s6-probe/probe_pre.log`）；钉点由一次调研取齐（`/tmp/opencode/s6-probe/pins.md`），本书的每一处行号引用在入册前由核对脚本对树核过。

**一片一句话。** 裁决表把审计的收尾定为清理（`docs/plans/hardcoded-limits-verdicts.md:975`）：预算分页常量收敛单源、诊断截断常量可选去重、死代码裁定落地、文档——风险低、行为不变。修前实测：预算分页常量在 S4-c3 已经单源，本片只核实记录；诊断截断有九处具名常量与二十二处内联字面量、没有任何测试钉着数值；死代码按用户拍板③（`docs/plans/hardcoded-limits-verdicts.md:20`「先只注释掉并标明原因；等产品设计上确认确实不会做多实例后再完整删除」）注释掉并标明原因。

## 1. 修前实测（`63e24cb`）

**1.1 预算分页常量——已单源。** 唯一定义在 `usage/budget_limits.py`：注释 `:26`、`BUDGET_COUNT_PAGE_LIMIT: Final[int] = 200`（`:27`）、派生函数 `:30`、返回式 `:44`。全仓再无第二处定义（探针：定义该常量的模块只有它一个）；导入它的四个模块——`llm/gateway.py:114`（用 `:1312`）、`voice/voice_budget.py:34`（用 `:289`）、`search/search_service.py:68`（派生 `:213`、用 `:275`）、`app/api/search.py:41`（派生 `:244`）。裁决表 `docs/plans/hardcoded-limits-verdicts.md:418` 说的那一处副本（`search/search_service.py` 里自己的 `_COUNT_PAGE_LIMIT`）已不存在。测试：`test_config_settings.py:769`（断言 `:771` 起四值）；红探针 `backend/red_manifest.toml:416` 钉着派生函数。文档：`docs/backend/llm.md:707` 写着「上限 ÷ 每页 200」——没点名常量，是本片唯一要改的一句。

**1.2 诊断截断——九处具名、二十二处内联、零测试。** 九处 `_BODY_SNIPPET_LIMIT`：`voice/tts_client.py:57-58`（注释与常量，用 `:151`）、`voice/voiceprint_embedding.py:45`（用 `:160`）、`voice/asr_client.py:58`（用 `:156`）、`search/zhipu_client.py:80`（用 `:247`）、`search/bocha_client.py:76`（用 `:245`）、`llm/client.py:113-114`（`_BODY_SNIPPET_LIMIT = 500`，无 `Final`；用 `:730`、`:808`、`:970`——后者截的是行片段）、`channels/whatsapp/whatsapp_client.py:50`（用 `:204`）、`channels/telegram/tg_client.py:113`（用 `:755`）、`channels/qq/qq_client.py:74`（用 `:421`）。内联的异常文本切片：`str(exc)[:300]` 十处——`llm/client.py:484`、`:781`、`:861`、`:969`，`tools/registry.py:296`、`:306`，`multimodal/look_at.py:178`，`config/registry_admin.py:113`，`llm/intimate_router.py:108`，`app/api/look_at.py:224`；`str(exc)[:200]` 十二处——`channels/qq/qq_client.py:158`、`:339`，`channels/wechat_gui/wechat_gui_client.py:203`，`channels/whatsapp/whatsapp_client.py:168`，`channels/telegram/tg_client.py:662`，`tools/browser.py:241`，`tools/extension_registry.py:107`，`tools/sandbox.py:222`，`voice/asr_client.py:166`，`voice/voiceprint_embedding.py:171`，`voice/tts_client.py:128`，`voice/tts_stream_client.py:307`。**没有任何测试钉着这些数值**：唯一沾边的两条是 `test_voiceprint_embedding.py:107`（短体原样）与 `test_extension_tools.py:238`（只断言尾部标记不在）。同类但不并入：`tools/extension_tools.py:180-181`（字节再字符的两段截断）、`search/search_models.py:51`（结果摘要，不是错误体）、`channels/qq/qq_webhook.py:330` 一类日志消息切片（`channels/sms_forwarder/sms_models.py:436` 等——是日志，不是错误详情）。落点：`core/errors.py` 不截断也不持常量（只导入 `core.dtos`，`:27`；唯一的常量 `:211` 是状态码表）；仓库里按域共享常量模块的先例是 `llm/limits.py` 与 `usage/budget_limits.py`；九个模块今天都已从 `core` 导入（不成环）。

**1.3 死代码。** `core/background_tasks.py`：活的是 `BackgroundTaskManager`（`:67`）、`ShutdownOutcome`（`:241`）、单例 `:266`——消费者 `app/main.py:166`（`:403` 关停）、`persona/skills.py:65`；死的是一段连续区域——横幅 `core/background_tasks.py:270`、`TaskRecord`（`:274`）、`class TaskQueue:`（`:317` 到 `:547`）、模块级实例 `:551`，以及只被它用的类型别名 `:57`；随段失效的导入：`:44`、`:45`、`:46`、`:52`、`:53`；模块文档串 `:36` 说 `TaskQueue` 提供调度。`core/cache.py` 整个模块：用法示例 `:28`、`__all__`（`:49`）、`MemoryTTLCache`（`:87`）、单例 `:211` 与 `init_default_cache`（`:214`）、`AsyncTTLCache`（`:265`）、`async_ttl_cache`（`:324`）；`:208` 的注释说应用启动期装配它——**生产面零引用**（探针：生产代码没有一处导入这些名字）；`pools/manager.py:73-74` 的文档串与 `backend/pyproject.toml:7` 的清单注释都说缓存走它。测试脚印：`test_core_background_tasks.py` 导入 `:25` 起的死名字（`:30`）、混合用例 `:218`（`:221` 断言死单例）、四个死类 `:230`、`:244`、`:294`、`:403`、`:429`（十五条用例）；`test_core_cache.py` 整份（三个类 `:29`、`:137`、`:152`，二十六条）；`test_core_logging.py:344` 只是 logger 名字符串；`conftest.py:39` 导入活管理器、`:40` 导入缓存、夹具 `:77` 与 `:87`（`:93` 再导入）、`:131` 是活管理器的复位；`integration/test_core_wiring.py` 文档串 `:8`、`:10`、导入 `:26-27`、用 `:61`、`:63`、`:112`、第二条用例 `:115` 只用死队列（`:120`）。清单：`backend/red_manifest.toml:85-86` 在祖父条款里、`:205` 是只降不升的基线——注释不动它。同型的说法还有一处（一轮评审抓到）：`core/enums.py:9` 说 `TaskStatus` 由后台任务与后续调度共用、`:42` 说它是 `TaskRecord.status` 的值域、`:58-59` 说停机 drain 与周期清扫共用这个真源——那个消费者正是被注释的队列；注释之后这两个名字在生产面没有一处引用（探针：`TaskStatus` / `ACTIVE_TASK_STATUSES` 的活引用只剩 `core/enums.py` 自己与它的测试）。

**1.4 文档。** `docs/backend/core.md:15`（模块表：后台任务管理器 + 内存任务队列）、`:19`（缓存）、`TaskQueue` 一节 `:261`（`:277` 字段）、`MemoryTTLCache` 一节 `:283`（`:293` 单例）、`async_ttl_cache` 一节 `:295`——注释之后这些都要说准代码已注释、待产品确认。

**1.5 门禁事实（决定怎么注释）。** 同步测试棘轮只数 `def test_`（`scripts/count_sync_tests.py:67`；只在回升时红，`:231`）——注释掉的用例不计。断言基线**下降即红**（`scripts/assertion_freeze.py:12`；扫描根 `:44`；`:218` 记下降；整份文件消失也红，`:239`）——注释死代码的用例后必须带评审的 `--update`。覆盖率门：阈值 80（`scripts/check_coverage_per_module.py:27`）；磁盘-报告完整性要求源目录每个 `.py` 都在报告里（`:33`、`:262`），而 `backend/.coveragerc-xdist:19` 的目录形态会把从未导入的文件按 0% 计入、`:25` 是配置行；无语句的模块按 100% 计（`check_coverage_per_module.py:452`）——**整份注释掉的模块留在盘上就能过**。注释门的硬规则 `scripts/check_chinese_comments.py:31` 禁注释与文档串里出现批次码（模式 `:114`：`R\d`、`G\d+`、`D\d+`、`P\d+`、`chunk \d`）——标记文案要避开这些记号。哈希根门 `scripts/check_hash_roots.py:2` 比的是已跟踪文件集合——本片新增一个文件。红探针门要求每个新源文件被至少一条探针以符号形式覆盖、未覆盖即红（`scripts/red_probe.py:603`）。覆盖率任务的接线 `backend/pixi.toml:159`；ruff 选了 `F`（`backend/pyproject.toml:72`）——失效的导入不能留。仓库里没有已注释、等产品决定这类既有标记——本片的标记是第一个。

## 2. 设计

**2.1 预算分页常量：只核实、只改一句文档。** 不动代码。`docs/backend/llm.md:707` 改为点名 `BUDGET_COUNT_PAGE_LIMIT`（缺省 200）。

**2.2 诊断截断：一个家。** 新模块 `backend/src/packages/harness/core/diagnostic_limits.py`（照 `llm/limits.py` 的先例：按域的共享常量模块，文档串说明每个量截什么、进哪里），四个常量：

| 常量 | 值 | 取代 |
|---|---|---|
| `ERROR_BODY_SNIPPET_LIMIT` | 300 | 八个模块的 `_BODY_SNIPPET_LIMIT` |
| `LLM_ERROR_SNIPPET_LIMIT` | 500 | `llm/client.py` 的 `_BODY_SNIPPET_LIMIT` |
| `ERROR_DETAIL_SNIPPET_LIMIT` | 300 | 十处内联 `str(exc)[:300]` |
| `ERROR_REASON_SNIPPET_LIMIT` | 200 | 十二处内联 `str(exc)[:200]` |

三十一处站点各改为导入共享名；九处旧定义删除。不并入：`tools/extension_tools.py` 的两段截断（字节再字符——不同的机制）、`search/search_models.py` 的结果摘要、`[:160]` 的三处 f 字符串原因、`sticker_service` 的标注错误列、四处日志消息切片——各自的理由写进模块文档串的一句话。共享与复制在行为上不可分辨（等值替换），矩阵能证的是数值与每个站点的截断。

**2.3 死代码：注释掉并标明原因。** `core/background_tasks.py`：`:270-551` 整段、类型别名 `:57`、五个失效导入（`:44-46`、`:52-53`）删除（不是注释——导入注释掉会成为死代码之外的噪声；ruff `F` 也不容未用导入）；模块文档串 `:36` 那句改为说明该段已注释、待产品确认。`core/cache.py`：模块体全部注释（保留模块文档串并改准），盘上留着——覆盖率门的完整性检查要它在（§1.5）。标记文案统一为：`# 已注释：生产零消费——按死代码裁定先只注释并标明原因，待产品确认不做多实例后完整删除（见台账硬约束 2.2）`，不含 §1.5 禁的记号。`pools/manager.py:73-74` 与 `backend/pyproject.toml:7` 的说法改准。测试：`test_core_background_tasks.py` 去掉死名字导入、十五条死用例与 `:218` 用例的 `:221` 半句注释（同一标记）、其余十二条保留；`test_core_cache.py` 整份注释（文件留着——基线按文件计数，整删要重建基线）；`conftest.py` 的 `:40` 导入删除、`:77` 与 `:87` 两个夹具注释（只有被注释的用例用它们）；`integration/test_core_wiring.py` 第一条用例改写为只走活的管理器（登记 / 提交 / 关停），第二条（只用死队列）与文档串里的两行注释。`test_core_logging.py:344` 不动（logger 名字符串，模块仍在）。

**2.4 基线与清单。** 断言基线带评审 `--update`（`test_core_background_tasks.py` 63 → 保留部分的数、`test_core_cache.py` 54 → 0）；同步测试基线不动（0）；两个死代码文件仍在祖父条款里、没有探针钉着它们的名字——那部分清单不动；**新模块按 §1.5 的红探针门登记两条探针**（`ERROR_BODY_SNIPPET_LIMIT` 与 `ERROR_REASON_SNIPPET_LIMIT` 各钉一条数值用例与一条站点用例；一次性模式实测都是断言红）；覆盖率门按 §1.5 可过。

**2.5 不采用。** 现在就完整删除——用户拍的是先注释。保留别名（`_BODY_SNIPPET_LIMIT = ERROR_BODY_SNIPPET_LIMIT`）——死名字。把这四个值做成配置——它们是裁决判保持的结构常量（诊断截断）。把日志消息切片一并归一——日志不是错误详情，用途不同。

## 3. 白名单与门禁

**新建**：`backend/src/packages/harness/core/diagnostic_limits.py`。**源码**：九个具名常量所在的模块（`voice/tts_client.py`、`voice/voiceprint_embedding.py`、`voice/asr_client.py`、`search/zhipu_client.py`、`search/bocha_client.py`、`llm/client.py`、`channels/whatsapp/whatsapp_client.py`、`channels/telegram/tg_client.py`、`channels/qq/qq_client.py`）；二十二处内联所在的模块（`tools/registry.py`、`multimodal/look_at.py`、`config/registry_admin.py`、`llm/intimate_router.py`、`app/api/look_at.py`、`channels/wechat_gui/wechat_gui_client.py`、`tools/browser.py`、`tools/extension_registry.py`、`tools/sandbox.py`、`voice/tts_stream_client.py`）；`core/background_tasks.py`、`core/cache.py`、`core/enums.py`（三句说法）、`pools/manager.py`、`backend/pyproject.toml`。**清单**：`backend/red_manifest.toml`（只加两条探针，§2.4）。**测试**：`test_core_errors.py`（四个数值用例）、三十一处站点各自既有的测试文件、`test_core_background_tasks.py`、`test_core_cache.py`、`integration/test_core_wiring.py`、`conftest.py`。**文档**：`docs/backend/core.md`、`docs/backend/llm.md`、`docs/backend/README.md`（若提到缓存）。基线 `scripts/.assertion_baseline.json` 只经 `--update` 变。其余一律不碰。

**门禁**：后端 `pixi run lint`（含 `F`——无未用导入）、`typecheck`、`comment-gates`（标记文案不得带批次码）、`conftest-env`、`docs-truth`、`doc-counts`、`surface-check`、`coverage-gates`（注释掉的模块须仍在报告里）；根 `pixi run gates`（含同步测试棘轮、断言基线、哈希根门、红探针门）。

## 4. 用例与矩阵

**4.1 用例**（全部 `async def`；放进既有的测试文件，不新建测试文件）。

- **数值（D1–D4）**，`test_core_errors.py`：四个共享常量各等于 300 / 500 / 300 / 200——唯一允许把缺省字面量写进 `assert` 的用例。
- **站点（W，按用途三十六条）**：每处改动的用途一条——给它一段超过上限的错误体 / 异常文本，断言进到 `details` / `parse_error` / `reason` / `body_snippet` 的那一段长度等于共享常量（从 `core.diagnostic_limits` 读，不写字面量）。落点按模块既有的测试文件（实现者按邻居文件名落）。每条由实现者自己做变异自检（把该站点的共享名换成一个不同的字面量——用例必须红）。
- **死代码（N1–N2）**，放在保留下来的 `test_core_background_tasks.py` 末尾（一个类、两条用例）：N1 `packages.harness.core.background_tasks` 不再暴露 `TaskQueue` / `TaskRecord` / `task_queue` / `_QueueItem`，仍暴露 `BackgroundTaskManager` / `ShutdownOutcome` / `background_task_manager`；N2 `packages.harness.core.cache` 可导入、不再暴露六个公开名。

**4.2 纪律。** 标记文案不含批次码；注释掉的代码保持原样（只加 `# ` 前缀与标记）；测试里不写解释性注释；不新建测试文件；单元测试里不写 DDL。

**4.3 矩阵**（量到的表——`.omo/handoff/s6/rows_s6.py`，四十二行；每行的变异与必须变红的用例；§6 记每一跑）。四处发不出超限文本的站点用更小的字面量（第 21、26、31、37 行）。

| # | 变异 | 必须变红 |
|---|---|---|
| 1 | `ERROR_BODY_SNIPPET_LIMIT` 300 → 299 | D1 |
| 2 | `LLM_ERROR_SNIPPET_LIMIT` 500 → 499 | D2 |
| 3 | `ERROR_DETAIL_SNIPPET_LIMIT` 300 → 299 | D3 |
| 4 | `ERROR_REASON_SNIPPET_LIMIT` 200 → 199 | D4 |
| 5 | `tts_client.py:152` 响应体切片换字面量 299 | W1 |
| 6 | `asr_client.py:157`（非 200 路径）换 299 | W1 |
| 7 | `asr_client.py:166`（契约破坏路径）换 299 | W33 |
| 8 | `voiceprint_embedding.py:161` 换 299 | W4 |
| 9 | `voiceprint_embedding.py:171` 换 299 | W34 |
| 10 | `zhipu_client.py:245` 换 299 | W7 |
| 11 | `bocha_client.py:243` 换 299 | W7 |
| 12 | `llm/client.py:731` 换 499 | W8 |
| 13 | `llm/client.py:809` 换 499 | W9 |
| 14 | `llm/client.py:971` 换 499 | W10 |
| 15 | `whatsapp_client.py:202`（令牌无效路径）换 299 | W32 |
| 16 | `whatsapp_client.py:212`（非 2xx 路径）换 299 | W25 |
| 17 | `tg_client.py:756` 换 299 | W30 |
| 18 | `qq_client.py:422` 换 299 | W27 |
| 19 | `llm/client.py:485` 换 299 | W13 |
| 20 | `llm/client.py:782` 换 299 | W11 |
| 21 | `llm/client.py:862` 换 5 | W14 |
| 22 | `llm/client.py:970` 换 299 | W12 |
| 23 | `tools/registry.py:297` 换 299 | W16 |
| 24 | `tools/registry.py:307` 换 299 | W17 |
| 25 | `multimodal/look_at.py:179` 换 299 | W18 |
| 26 | `registry_admin.py:114` 换 50 | W20 |
| 27 | `intimate_router.py:109` 换 299 | W15 |
| 28 | `app/api/look_at.py:225` 换 299 | W19 |
| 29 | `qq_client.py:159` 换 199 | W28 |
| 30 | `qq_client.py:340` 换 199 | W29 |
| 31 | `wechat_gui_client.py:204` 换 5 | W24 |
| 32 | `whatsapp_client.py:166` 换 199 | W26 |
| 33 | `tools/browser.py:242` 换 199 | W22 |
| 34 | `tools/extension_registry.py:108` 换 199 | W23 |
| 35 | `tools/sandbox.py:223` 换 199 | W21 |
| 36 | `asr_client.py:167` 换 199 | W3 |
| 37 | `voiceprint_embedding.py:172` 换 5 | W5 |
| 38 | `tts_client.py:129` 换 199 | W2 |
| 39 | `tts_stream_client.py:308` 换 199 | W6 |
| 40 | `tg_client.py:663` 换 199 | W31 |
| 41 | `background_tasks.py` 标记行后加一行活代码重新暴露 `TaskQueue` | N1 |
| 42 | `cache.py` 标记行后加一行活代码重新暴露 `MemoryTTLCache` | N2 |

W1 / W7 各钉同一个定义的两个用途（第 5–6、10–11 行）；W4 只钉第 8 行一处，它的另一处是 W34（第 9 行）。W32–W34 是矩阵补出来的三条（§6）。

## 5. 不在本片

预算分页常量的代码（已单源——只改一句文档）；`tools/extension_tools.py` 的两段截断与 `search/search_models.py` 的结果摘要；日志消息切片；死代码的完整删除（待产品确认）。

## 6. 状态

**状态。** Delivered on `d4e1912`，矩阵补了三条用例后量于 `129bd3c`——四十二行全部一致；一轮评审 FAIL 的六条已改正（三处说法 `0310b31`，本书其后的两个提交）；二轮评审 PASS，它的四条 P3 已改。修前实测于 `63e24cb`（`/tmp/opencode/s6-probe/probe_pre.log`）；钉点由一次调研取齐（`/tmp/opencode/s6-probe/pins.md`），书里引用的每一行在入册前由核对脚本对树核过。

**交付。** 实现者（category deep；报告 09:36 导出）留下四十九个改动文件与一个新文件未提交—— intake 时主 Agent 终端里的 `git diff --stat` 是 49 文件、1921 行增、1313 行删，**没有日志承载这个数**；有载体的是提交 `d4e1912` 的统计（不含基线 51 文件、1987 行增、1313 行删）。新文件 `core/diagnostic_limits.py` 当时未跟踪。它的报告照原样存自其会话的末条：`.omo/handoff/s6/impl-report.md`（`wc -l` 125；`[REASONING]` 在第 2 行、闭合在第 6 行，报告从第 7 行起；导出 320 条消息，第 314 条首版、报告在末条 `message-319`；**它有一条 heredoc 命令被安全网拒了**——被拒的是命令形式；它换成脚本文件做同一件合法的文件改动，脚本写在 `/tmp/opencode/` 之外、用后删除，没有一步因被拒而未测）。它申报了：三十一处站点各带的用例——按用途数三十三条（`llm/client.py` 的一处定义三个用途）；五个死专用导入与它们的证明（唯一使用者都在被注释的段里）与随行的修剪（`Any` / `Awaitable` / `Callable`、三个客户端的 `Final`）；断言的去向——`test_core_background_tasks.py` 的十五条死用例的断言注释（活断言 63 → 36）、`test_core_cache.py` 的 54 条断言注释（→ 0）、`test_core_wiring.py` 第一条用例的四条断言改写、第二条整条注释；D1–D4、N1–N2、W × 33；变异自检三十三次加一次数值变异，各红→绿——四处站点发不出超限文本，用更小的字面量才红；门禁除 `coverage-gates` 外全 0（它的哈希根自测在新文件被跟踪前是红的——覆盖率部分自身是绿的，4649 条）。**它发现书里的 §1.2 清单少列了一处**（`tg_client.py:662`——清单写了十一处、数却说十二处），按数目补齐——书已在 `c7ab5a4` 改准。主 Agent 的修后探针全绿（探针自己两处判断先改准：共享名里含着旧名的子串、`pools/manager.py` 的文档串现在点名模块是为了说它已注释）。

**门禁抓到的两件事。** 首批门禁（`/tmp/opencode/s6-probe/gatesC/rc.log`，十四个退出码、十二个 0）：后端九道全 0（定向 559 条——二十二个文件；全量 4651 条、24 组）；改写过的集成用例 1 条通过；断言基线带评审更新（12917 / 987 → 12941 / 1015）；todo 0；**两道红**——文案钉门 72 > 71：一条新用例断言了实现里的固定文案（`test_wechat_gui_client.py`）；根门禁的红探针门：新源文件没有探针覆盖——**书里原先写的 `清单不动` 是错的**（§1.5 那条硬规则书里漏了）。处理：第二次派工（category quick；报告 `.omo/handoff/s6/fix-report.md`，`wc -l` 26，`[REASONING]` 第 2–16 行、报告从第 17 行起；导出 18 条消息，报告在末条 `message-17`）把那条断言改成用例自己触发校验器拿文本再比对（`test_wechat_gui_client.py:191`），其变异自检红→绿；主 Agent 给新模块登记两条探针（`backend/red_manifest.toml:820`、`:828`；一次性模式实测都是断言红——failed 1、errors 0）并把书改准（§1.5、§2.4、§3）——`c7ab5a4`，1 文件 +4 / −4。之后 `gatesC/rc2.log` 七个退出码全 0（文案钉 71；根门禁 0：探针 70 条覆盖 57 个文件、哈希根 944 一致、基线 12941 / 1016）。交付提交 `d4e1912`：52 文件、+2051 / −1377（不含基线 51 文件、+1987 / −1313）。

**矩阵抓到的三处缺口与修补。** 首跑（`run1`，树 `c7ab5a4`，基线 503）四十二行里三十三行一致、九行差：七行被执行器的锚点守卫拒了（第 7、9、16、20、21、22、24 行）——我区分同文多行的标记是在行尾追加注释，旧锚点仍然命中；改成闭合括号前加一个空格（行为不变、旧锚点不再匹配）。另两行跑了但必须红的用例没红：第 19 行（W11、W12——`llm/client.py` 四处同文并在一行，必红列写宽了）与**第 15 行——真发现**：`whatsapp_client.py:202`（令牌无效路径）的响应体切片换掉后没有任何用例红——实现者给每个定义只钉了非 200 那一处；读代码确认 `asr_client.py:166` 与 `voiceprint_embedding.py:171`（两条契约破坏路径）同样没有用例经过。第三次派工（category quick；报告 `.omo/handoff/s6/fix2-report.md`，`wc -l` 41，`[REASONING]` 第 2–18 行、报告从第 19 行起；导出 25 条消息，报告在末条 `message-24`）补了三条用例——`test_whatsapp_adapter.py:246`、`test_voice_clients.py:317`、`test_voiceprint_embedding.py:140`，各自的变异自检红（299 对 300）→ 绿；提交 `129bd3c`，4 文件 +53 / −11（不含基线 3 文件 +42）。第二跑（`run2`，树 `129bd3c`，基线 506）：**四十二行全部一致，每行恰好一条红**——四个常量行（D1–D4）、三十六个用途行（九个定义的十四个用途与二十二处内联）、两个死代码面行（N1 / N2）。每一行都报告真实树未被碰。

**交付代码的落点**（`129bd3c`）：四个常量 `diagnostic_limits.py:36`、`:39`、`:42`、`:45`。三十六处用途：`tts_client.py:129`、`:152`；`asr_client.py:157`、`:166`、`:167`；`voiceprint_embedding.py:161`、`:171`、`:172`；`tts_stream_client.py:308`；`zhipu_client.py:245`；`bocha_client.py:243`；`llm/client.py:485`、`:731`、`:782`、`:809`、`:862`、`:970`、`:971`；`intimate_router.py:109`；`whatsapp_client.py:166`、`:202`、`:212`；`tg_client.py:663`、`:756`；`qq_client.py:159`、`:340`、`:422`；`wechat_gui_client.py:204`；`tools/registry.py:297`、`:307`；`multimodal/look_at.py:179`；`registry_admin.py:114`；`app/api/look_at.py:225`；`tools/browser.py:242`；`tools/extension_registry.py:108`；`tools/sandbox.py:223`。标记：`core/background_tasks.py:48`、`:264`（`TaskQueue` 的类行在 `:313`）、`core/cache.py:10`；测试侧 `test_core_background_tasks.py:224`、`test_core_cache.py:8`、`conftest.py:75`、`test_core_wiring.py:108`。改准的说法：`core/background_tasks.py:36`、`pools/manager.py:74`、`backend/pyproject.toml:7`、`docs/backend/llm.md:707`、`docs/backend/core.md:15`、`:19`、`:263`、`:281`、`:287`、`:301`。

**用例。** 四十五条：`test_core_errors.py:280`（D1）、`:284`（D2）、`:288`（D3）、`:292`（D4）；`test_core_background_tasks.py:443`（N1）、`:455`（N2）；W 三十六条分布在十九个测试文件（三十三条来自首次交付、三条来自第三次派工——后者落在已有 W 用例的文件里）。

**已核。**（`gatesC/rc.log` 十四个退出码十二个 0——两个 1 是上面两道红、已改；`gatesC/rc2.log` 七个全 0；`gatesE/rc.log` 七个全 0）lint；typecheck 240 文件；comment-gates 0 违例；conftest-env；docs-truth；doc-counts；surface-check；定向 559 条（二十二个文件）→ 74 → 61 条；集成 `test_core_wiring.py` 1 条；全量带覆盖率 4651 条、24 组（纯注释的 `cache.py` 在报告里、0 语句——`backend/coverage.json` 里它的条目是 0 语句、100%）；基线终值 260 文件 12948 / 1019（修前 12917 / 987——死用例的断言注释、新用例的断言加入）；todo 0；文案钉 71；根门禁 0。三个提交：`d4e1912` 52 文件 +2051 / −1377；`c7ab5a4` 1 文件 +4 / −4；`129bd3c` 4 文件 +53 / −11。`0310b31`：3 文件 +9 / −7。

**评审一轮——FAIL（树 `fe06c00`；P2 ×4、P3 ×2、零 P1；自报 16 次调用；44 个工具部件、14 条带工具的消息、共 15 条（`/tmp/opencode/s6-probe/recount-r1.log`）；结论不在末条的第一行——第 2 行到第 97 行是推理块，`VERDICT: FAIL` 在第 98 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/s6/oracle-round-1.md`（`wc -l` 180），与导出逐字节相同。它判实了：范围、共享模块与三十六处用途（全仓 `SNIPPET_LIMIT` 的使用点恰好三十六处）、死代码段与标记、五个死导入已走、改准的每一处说法、N1 / N2 与改写过的集成用例整读、测试差异的纪律扫描、两条探针与那条文案用例的修正、矩阵的行定义与两跑日志、三份报告的结构、每一个日志里的数、核对脚本与六个测试文件（135 条）。六条发现，每条对载体核实后处理：

1. **P2——首跑那句写八行被拒、第九行是真发现**：日志里被锚点守卫拒的是七行（第 7、9、16、20、21、22、24 行）；第九个不一致的行是第 19 行（跑了、红了一条、还差 W11 与 W12——四处同文并在一行），记录没写它；真发现是第 15 行。*已改准*（上面那一段）。评审提示里我给了评审者同样的错读（八行被拒、一处 W25）——它按日志纠正了。
2. **P2——W 用例在十九个测试文件，不是二十个**（第三次派工的三条落在已有 W 用例的文件里）。*已改准。*
3. **P2——`core/enums.py` 三句说法成了假话**：`:9`、`:42`、`:58-59` 说 `TaskStatus` 由后台任务与后续调度共用、是 `TaskRecord.status` 的值域、停机 drain 与周期清扫共用这个真源——消费者正是被注释的队列，注释后这两个名字在生产面没有一处引用。与 `background_tasks.py:36` 同型，书漏了这个文件。*已改准*：§1.3 补上实测、§3 补进白名单、三句改为说明消费方已按裁定注释、本值域随同一裁决去留（交付树上在 `core/enums.py:9`、`:43`、`:60`）——提交 `0310b31`（3 文件 +9 / −7；comment-gates、lint、typecheck、docs-truth、doc-counts、定向 66 条、根门禁全 0，`gatesG/rc.log` 七个全 0）。
4. **P2——§4.3 的注写 W4 也钉同一个定义的两个用途**：W4 只钉第 8 行一处，它的另一处是 W34。*已改准。*
5. **P3——新模块文档串的「不并入」清单点了四处日志切片，读起来像全集**：同类还有 `dreaming.py` 三处、`wecom_client.py` 两处。*已改准*：写成「…等」的一类（`core/diagnostic_limits.py:22`，同在 `0310b31`）。
6. **P3——`docs/backend/README.md:7` 列了 `cache` 却没说模块体已注释**。*已改准*（同在 `0310b31`）。

它指出书里一个没有载体的数：intake 的 `1921 / 1313`——*已改准*（上面写明没有日志承载它、有载体的是提交的统计）。它列为未核：三十六处用途里十处之外的二十六处、W 用例里六个文件之外的（只核了定义行、名字与矩阵的必红列）、`backend/coverage.json` 里 `cache.py` 的条目（主 Agent 此后查了：0 语句）、书里定向跑的二十二个文件这个数（`changed-tests.txt` 的二十二行之外没有再核）、替换 heredoc 的脚本写在哪、三份报告声称的变异自检、`gatesA / B / D / F`、探针日志与 `pins.md`、台账里本片的分支行。**代码行为未动**；`0310b31` 只改了三句说法、`core/diagnostic_limits.py:22-23` 的文档串与一行文档。

**评审二轮——PASS（树 `6293553`；P3 ×4、零 P1、零 P2；自报 11 次调用；21 个工具部件、5 条带工具的消息、共 6 条（`/tmp/opencode/s6-probe/recount-r2.log`）；结论不在末条的第一行——第 2 行到第 65 行是推理块，`VERDICT: PASS` 在第 66 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/s6/oracle-round-2.md`（`wc -l` 137），与导出逐字节相同。它逐条对着日志与树核实了六条修正、无载体那个数的改法、一轮记录逐数（含我对评审提示错读的承认与报告原话相符）、两段状态、核对脚本（交付态 75 个行号引用）与三个测试文件（66 条）。四条 P3，每条核实后处理：

1. `:59` 引的是跨两行的注释的后半句（「停机 drain」在第 58 行）——*已改准*：两处都写 `:58-59`。
2. 「三个名字」实为两个（`TaskStatus` 与 `ACTIVE_TASK_STATUSES`）——*已改准*。
3. 一轮记录末句「只改了三句说法与一行文档」漏了 `diagnostic_limits.py` 的文档串——*已改准*。
4. 一轮记录的未核清单少了两项（「二十二个文件」这个数、`pins.md`）——*已改准*。

它列为未核：intake 的 49 / 1921（书里已说无载体）；「定向 66 条」靠它自己的 pytest；「后者落在已有 W 用例的文件里」靠行定义的映射；`backend/coverage.json` 只读了 `cache.py` 的条目；`core/enums.py:46-50` 的五个取值释义（提到队列的 worker、`result`、`error`——读了、没有提出异议；主 Agent 此后读了：它们是值域各取值的词义，在改准的开头句之下仍然为真）；台账的分支行；一轮判实过的一切。

**通过轮。** 第二次派出，评审树 `6293553`；它覆盖的代码在 `d4e1912`、`129bd3c` 与 `0310b31`。通过轮之后树只因本书改动；此后只在拉取请求开出来之后因台账的切片记录再变。
