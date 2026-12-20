# 审计 S6：清理——诊断截断常量归一、死代码按裁定注释——任务书

**状态。** 已写出，未实现。修前实测于 `63e24cb`（`/tmp/opencode/s6-probe/probe_pre.log`）；钉点由一次调研取齐（`/tmp/opencode/s6-probe/pins.md`），本书的每一处行号引用在入册前由核对脚本对树核过。

**一片一句话。** 裁决表把审计的收尾定为清理（`docs/plans/hardcoded-limits-verdicts.md:975`）：预算分页常量收敛单源、诊断截断常量可选去重、死代码裁定落地、文档——风险低、行为不变。修前实测：预算分页常量在 S4-c3 已经单源，本片只核实记录；诊断截断有九处具名常量与二十二处内联字面量、没有任何测试钉着数值；死代码按用户拍板③（`docs/plans/hardcoded-limits-verdicts.md:20`「先只注释掉并标明原因；等产品设计上确认确实不会做多实例后再完整删除」）注释掉并标明原因。

## 1. 修前实测（`63e24cb`）

**1.1 预算分页常量——已单源。** 唯一定义在 `usage/budget_limits.py`：注释 `:26`、`BUDGET_COUNT_PAGE_LIMIT: Final[int] = 200`（`:27`）、派生函数 `:30`、返回式 `:44`。全仓再无第二处定义（探针：定义该常量的模块只有它一个）；导入它的四个模块——`llm/gateway.py:114`（用 `:1312`）、`voice/voice_budget.py:34`（用 `:289`）、`search/search_service.py:68`（派生 `:213`、用 `:275`）、`app/api/search.py:41`（派生 `:244`）。裁决表 `docs/plans/hardcoded-limits-verdicts.md:418` 说的那一处副本（`search/search_service.py` 里自己的 `_COUNT_PAGE_LIMIT`）已不存在。测试：`test_config_settings.py:769`（断言 `:771` 起四值）；红探针 `backend/red_manifest.toml:416` 钉着派生函数。文档：`docs/backend/llm.md:707` 写着「上限 ÷ 每页 200」——没点名常量，是本片唯一要改的一句。

**1.2 诊断截断——九处具名、二十二处内联、零测试。** 九处 `_BODY_SNIPPET_LIMIT`：`voice/tts_client.py:57-58`（注释与常量，用 `:151`）、`voice/voiceprint_embedding.py:45`（用 `:160`）、`voice/asr_client.py:58`（用 `:156`）、`search/zhipu_client.py:80`（用 `:247`）、`search/bocha_client.py:76`（用 `:245`）、`llm/client.py:113-114`（`_BODY_SNIPPET_LIMIT = 500`，无 `Final`；用 `:730`、`:808`、`:970`——后者截的是行片段）、`channels/whatsapp/whatsapp_client.py:50`（用 `:204`）、`channels/telegram/tg_client.py:113`（用 `:755`）、`channels/qq/qq_client.py:74`（用 `:421`）。内联的异常文本切片：`str(exc)[:300]` 十处——`llm/client.py:484`、`:781`、`:861`、`:969`，`tools/registry.py:296`、`:306`，`multimodal/look_at.py:178`，`config/registry_admin.py:113`，`llm/intimate_router.py:108`，`app/api/look_at.py:224`；`str(exc)[:200]` 十二处——`channels/qq/qq_client.py:158`、`:339`，`channels/wechat_gui/wechat_gui_client.py:203`，`channels/whatsapp/whatsapp_client.py:168`，`channels/telegram/tg_client.py:662`，`tools/browser.py:241`，`tools/extension_registry.py:107`，`tools/sandbox.py:222`，`voice/asr_client.py:166`，`voice/voiceprint_embedding.py:171`，`voice/tts_client.py:128`，`voice/tts_stream_client.py:307`。**没有任何测试钉着这些数值**：唯一沾边的两条是 `test_voiceprint_embedding.py:107`（短体原样）与 `test_extension_tools.py:238`（只断言尾部标记不在）。同类但不并入：`tools/extension_tools.py:180-181`（字节再字符的两段截断）、`search/search_models.py:51`（结果摘要，不是错误体）、`channels/qq/qq_webhook.py:330` 一类日志消息切片（`channels/sms_forwarder/sms_models.py:436` 等——是日志，不是错误详情）。落点：`core/errors.py` 不截断也不持常量（只导入 `core.dtos`，`:27`；唯一的常量 `:211` 是状态码表）；仓库里按域共享常量模块的先例是 `llm/limits.py` 与 `usage/budget_limits.py`；九个模块今天都已从 `core` 导入（不成环）。

**1.3 死代码。** `core/background_tasks.py`：活的是 `BackgroundTaskManager`（`:67`）、`ShutdownOutcome`（`:241`）、单例 `:266`——消费者 `app/main.py:166`（`:403` 关停）、`persona/skills.py:65`；死的是一段连续区域——横幅 `core/background_tasks.py:270`、`TaskRecord`（`:274`）、`class TaskQueue:`（`:317` 到 `:547`）、模块级实例 `:551`，以及只被它用的类型别名 `:57`；随段失效的导入：`:44`、`:45`、`:46`、`:52`、`:53`；模块文档串 `:36` 说 `TaskQueue` 提供调度。`core/cache.py` 整个模块：用法示例 `:28`、`__all__`（`:49`）、`MemoryTTLCache`（`:87`）、单例 `:211` 与 `init_default_cache`（`:214`）、`AsyncTTLCache`（`:265`）、`async_ttl_cache`（`:324`）；`:208` 的注释说应用启动期装配它——**生产面零引用**（探针：生产代码没有一处导入这些名字）；`pools/manager.py:73-74` 的文档串与 `backend/pyproject.toml:7` 的清单注释都说缓存走它。测试脚印：`test_core_background_tasks.py` 导入 `:25` 起的死名字（`:30`）、混合用例 `:218`（`:221` 断言死单例）、四个死类 `:230`、`:244`、`:294`、`:403`、`:429`（十五条用例）；`test_core_cache.py` 整份（三个类 `:29`、`:137`、`:152`，二十六条）；`test_core_logging.py:344` 只是 logger 名字符串；`conftest.py:39` 导入活管理器、`:40` 导入缓存、夹具 `:77` 与 `:87`（`:93` 再导入）、`:131` 是活管理器的复位；`integration/test_core_wiring.py` 文档串 `:8`、`:10`、导入 `:26-27`、用 `:61`、`:63`、`:112`、第二条用例 `:115` 只用死队列（`:120`）。清单：`backend/red_manifest.toml:85-86` 在祖父条款里、`:205` 是只降不升的基线——注释不动它。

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

**新建**：`backend/src/packages/harness/core/diagnostic_limits.py`。**源码**：九个具名常量所在的模块（`voice/tts_client.py`、`voice/voiceprint_embedding.py`、`voice/asr_client.py`、`search/zhipu_client.py`、`search/bocha_client.py`、`llm/client.py`、`channels/whatsapp/whatsapp_client.py`、`channels/telegram/tg_client.py`、`channels/qq/qq_client.py`）；二十二处内联所在的模块（`tools/registry.py`、`multimodal/look_at.py`、`config/registry_admin.py`、`llm/intimate_router.py`、`app/api/look_at.py`、`channels/wechat_gui/wechat_gui_client.py`、`tools/browser.py`、`tools/extension_registry.py`、`tools/sandbox.py`、`voice/tts_stream_client.py`）；`core/background_tasks.py`、`core/cache.py`、`pools/manager.py`、`backend/pyproject.toml`。**清单**：`backend/red_manifest.toml`（只加两条探针，§2.4）。**测试**：`test_core_errors.py`（四个数值用例）、三十一处站点各自既有的测试文件、`test_core_background_tasks.py`、`test_core_cache.py`、`integration/test_core_wiring.py`、`conftest.py`。**文档**：`docs/backend/core.md`、`docs/backend/llm.md`、`docs/backend/README.md`（若提到缓存）。基线 `scripts/.assertion_baseline.json` 只经 `--update` 变。其余一律不碰。

**门禁**：后端 `pixi run lint`（含 `F`——无未用导入）、`typecheck`、`comment-gates`（标记文案不得带批次码）、`conftest-env`、`docs-truth`、`doc-counts`、`surface-check`、`coverage-gates`（注释掉的模块须仍在报告里）；根 `pixi run gates`（含同步测试棘轮、断言基线、哈希根门、红探针门）。

## 4. 用例与矩阵

**4.1 用例**（全部 `async def`；放进既有的测试文件，不新建测试文件）。

- **数值（D1–D4）**，`test_core_errors.py`：四个共享常量各等于 300 / 500 / 300 / 200——唯一允许把缺省字面量写进 `assert` 的用例。
- **站点（W，三十一条）**：每处改动的站点一条——给它一段超过上限的错误体 / 异常文本，断言进到 `details` / `parse_error` / `reason` / `body_snippet` 的那一段长度等于共享常量（从 `core.diagnostic_limits` 读，不写字面量）。落点按模块既有的测试文件：九个具名常量所在的客户端各一条（`test_voice_clients.py` 一类既有文件里；`llm/client.py` 三处各一条）；十处 `[:300]` 与十二处 `[:200]` 各一条（`test_tools_registry.py`、`test_look_at_service.py`、`test_registry_admin*.py`、`test_intimate_router*.py`、`test_look_at_api.py`、`test_qq_client.py`、`test_wechat_gui_client.py`、`test_whatsapp_*.py`、`test_tools_browser*.py`、`test_extension_registry.py`、`test_tools_sandbox*.py`、`test_voice_clients.py`、`test_voice_stream_clients.py`——实现者按邻居文件名落）。每条由实现者自己做变异自检（把该站点的共享名换成一个不同的字面量——用例必须红）。
- **死代码（N1–N2）**，放在保留下来的 `test_core_background_tasks.py` 末尾（一个类、两条用例）：N1 `packages.harness.core.background_tasks` 不再暴露 `TaskQueue` / `TaskRecord` / `task_queue` / `_QueueItem`，仍暴露 `BackgroundTaskManager` / `ShutdownOutcome` / `background_task_manager`；N2 `packages.harness.core.cache` 可导入、不再暴露六个公开名。

**4.2 纪律。** 标记文案不含批次码；注释掉的代码保持原样（只加 `# ` 前缀与标记）；测试里不写解释性注释；不新建测试文件；单元测试里不写 DDL。

**4.3 矩阵**（计划；量到的表在 §6）。四个共享常量各一行（值被改 → D 用例红）；三十一处站点各一行（共享名换成不同的字面量 → 该站点的 W 用例红）；共三十五行。

## 5. 不在本片

预算分页常量的代码（已单源——只改一句文档）；`tools/extension_tools.py` 的两段截断与 `search/search_models.py` 的结果摘要；日志消息切片；死代码的完整删除（待产品确认）。

## 6. 状态

**状态。** 已写出，未实现。修前实测于 `63e24cb`（`/tmp/opencode/s6-probe/probe_pre.log`）；钉点由一次调研取齐（`/tmp/opencode/s6-probe/pins.md`），本书引用的每一行在入册前由核对脚本对树核过。
