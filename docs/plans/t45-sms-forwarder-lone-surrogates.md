# 债项 T45：SmsForwarder 载荷含孤立代理项时解析面抛异常——任务书

**状态。** Delivered on `c11df9b`：解析面一道私有扫描守住孤立代理项、三层用例、文档同步；矩阵七行第二跑与第三跑全部一致；三轮评审 PASS（零发现）；一轮与二轮的发现已改正。

**一片一句话。** 债项 T45（`docs/LEDGER.md:5083`；审计 T13 二审「不计入」的一条）：SmsForwarder 转发载荷的字符串字段含孤立代理项（手机端以 JSON 转义 `\ud800` 发来）时，解析面 `parse_sms_forwarder_payload` 抛异常——它承诺的「不可路由返回 None」不成立，端点写明的「恒 200」也不成立。修法：解析面在 `model_validate` 之后对载荷模型的每一个字符串字段扫一遍，含孤立代理项的载荷按不可路由事件确认丢弃（与其它非法载荷同一出口）。

## 1. 修前实测（`6cfbc00`）

**1.1 机制。** `parse_sms_forwarder_payload`（`backend/src/packages/harness/channels/sms_forwarder/sms_models.py:398` 起）的 `try` 只包着第一步 `model_validate`（`:432-438`，`ValidationError` → `None`）；之后的全在外面：无 `msgid` 的内容模式走去重键的 `.encode()`（`:468` 调 `:394`）——孤立代理项编码不了 UTF-8，`UnicodeEncodeError`；发送者带代理项时入站模型 `InboundMessageModel(...)`（`:477` 起）的 `chat_id` 过不了校验，`ValidationError`。两个写着「恒不抛」的包装都没包解析调用：`process_sms_forwarder_payload`（`:516` 起，解析在 `:540`，`except Exception` 只在 `:554-556` 包路由）、`SmsForwarderWebhookRunner.submit`（`backend/src/packages/harness/channels/sms_forwarder/sms_runner.py:115` 起，解析在 `:128`，`try` 只在 `:143` 包入队）。端点 `backend/src/app/api/channels_sms_forwarder.py:167` 起：装配了 runner 走 `submit`（`:198`），否则直调（`:207`）；它的模块文档串 `:9-13` 写明恒 200 确认语义——仅三类请求形态错误走 4xx。`docs/backend/channels.md:1450-1451`：「SmsForwarderWebhookRunner.submit（……同步、恒不抛）① parse_sms_forwarder_payload（不可路由事件不登记去重）」。

**1.2 修前探针**（`/tmp/opencode/t45-probe/probe_pre.py`，日志 `probe_pre.log`；从 `backend/` 以 `pixi run python` 跑；`--fixed` 即修后读法）。孤立代理项以 JSON 转义出现——手机端就是这样发的；httpx 客户端自己编码不了孤立代理项，探针发 `json.dumps(...).encode("ascii")` 的原始字节。四条解析层检查全中（三个形态抛、一个放行），八条端点检查全中（三次 500 × 两条路、一次 200 放行 × 两条路）：

| 形态 | 解析层 | 端点 · 直调 | 端点 · runner |
|---|---|---|---|
| 正文、无 msgid | `UnicodeEncodeError` | 500 | 500 |
| 正文、有 msgid | 量出来了（带着代理项往下游走） | 200、路由 1 条 | 200、入队 1 条 |
| 发送者、无 msgid | `UnicodeEncodeError` | 500 | 500 |
| 发送者、有 msgid | `ValidationError` | 500 | 500 |

台账债表行的描述（无 msgid 时编码错、有 msgid 时校验错）只覆盖发送者那一对；正文 + msgid 是第三种结果——不抛、放行。**端点今天返回 500**——手机端对非 200 会重投，每次重投再 500。

**1.3 同一个洞在别的通道**（一次性量测 `/tmp/opencode/t45-probe/other_channels.py`，日志 `other_channels.log`）。QQ `parse_webhook_event`（`backend/src/packages/harness/channels/qq/qq_webhook.py:311`）：文本含孤立代理项——不抛、量出来、带下游（调用方的 `except Exception` 兜住路由失败）。WhatsApp `parse_whatsapp_webhook_payload`（`backend/src/packages/harness/channels/whatsapp/whatsapp_models.py:751`）：正文含孤立代理项不抛、量出来；发送者含孤立代理项——`ValidationError` 逃出解析面。后者与本片同类，在本片债表行之外——记成新债（§5）。

**1.4 载荷模型与用例的既有搭法。** 载荷模型的字符串字段（`sms_models.py:132` 起）：`from_value` / `sender` / `contact` / `body` / `content` / `message` / `text` / `device` / `kind` / `sim` / `msgid`。用例：`backend/src/tests/unit/test_sms_forwarder_models.py`（直调路径的「不可路由不占去重」先例 `test_direct_path_unroutable_does_not_consume_dedup`，`:675`）、`backend/src/tests/unit/test_channels_sms_forwarder_api.py`（`_app` 在 `:103`——路由 + 异常处理器 + `app.state` 注入；真实 runner 的构造在 `:443` 起）、`backend/src/tests/unit/test_sms_forwarder_runner.py`。

## 2. 设计（架构咨询定下；每条附理由）

**2.1 拒绝放在解析面、只此一处。** 在 `parse_sms_forwarder_payload` 里紧接那段 `try/except`（`sms_models.py:438` 之后、`:439` 之前）调用一个私有助手：扫载荷模型的每一个声明的字符串字段，第一个编码不成 UTF-8 的字段名（或 `None`）；命中 → 记一条 WARNING、`return None`——与其它非法载荷同一出口：不登记去重、不路由、不入队。不加兜底的 `except Exception`：那会把解析面以后出的每个缺陷都改写成「不可路由」——一条真实短信被确认丢弃，而今天它是一个响亮的 500；修完之后 `sms_models.py:439` 到 `:488` 之间没有任何编码（strip / lower / 正则都是码点操作），兜底只会是遮掩。不清洗（静默改写消息）；不逐点设守卫（两处会漂移，且 `device` / `sim` / `msgid` 没人守）。

**2.2 谓词与范围。** 经 `SmsForwarderPayloadModel.model_fields` + `getattr` 遍历、只看 `str` 值——不维护名单（`sms_models.py:155-168` 的 `field_validator` 名单就是手工维护、会漂移的先例），不用 `model_dump()`（每条消息多造一个 dict；`extra="ignore"` 已让校验后的模型就是全部消费面）。谓词是 `value.encode("utf-8")` 抛 `UnicodeEncodeError`——对孤立代理项恰真（合法的 emoji 编得过去）。`device` / `sim` 只有观测用途，但任一声明的字段都算，是一条规则、不是一张名单——今天能路由而修后被拒的载荷有两类：代理项只落在解析不消费的位置上的——`device` / `sim`，未被选中的 `sender` / `contact` / 正文候选，以及字符串形态的 `timestamp`（助手按运行期类型扫，它不在 §1.4 的十一个字段里）；另有 §1.2 的正文 + msgid 形态——代理项落在被消费的正文上，今天 200 且路由 / 入队 1 条，修后被拒。都可接受（§2.7）。`kind` 的 `.strip().lower()` 对代理项无害，带代理项的 kind 本来就走「未知消息类型」退出——修后改走 WARNING 那条。助手是 `sms_models.py` 的私有函数、不进 `__all__`——WhatsApp 那片落地时再提升到 `channel_models.py`（今天不为假想的需求做抽象）。

**2.3 日志行。** WARNING，与既有「载荷非法（隔离确认）」同一家族，只记字段名（ASCII）、不记原值：既有的那行把原始字符串经 `{}` 送进日志，值里带代理项时日志行本身就不是 UTF-8——现实的后果是丢一条日志或乱码，不是异常（凭记忆：loguru 的 sink 出错会被接住报在 stderr 上）；字段名经 `{}` 在任何 sink 里都安全，不依赖 sink 的错误处理。

**2.4 用例。** 三层：
- 解析层（`test_sms_forwarder_models.py`，挨着 `:675`）：（i）四个形态（正文 / 发送者 × 有无 msgid，字面量 `"\ud800"`）参数化 → `parse_sms_forwarder_payload` 返回 `None`；（ii）按 `model_fields` 派生、逐个字符串字段参数化——最小合法载荷、只把那一个字段换成 `"a\ud800b"` → `None`（四个形态钉不住 `device` / `sim` / `msgid` / `contact` / `content` / `message` / `text`）；（iii）照 `:675` 的形、四个形态——被拒后路由器什么都没收到，同 `msgid` 的干净孪生照常收到 1 条。
- 端点层（`test_channels_sms_forwarder_api.py`，挨着 `test_invalid_field_isolated_ack`）：四形态 × 两条路（直调带假路由器；runner 带真实 runner、不启动）→ 200、`{"status": "ok"}`、没路由也没入队（`runner.pending_inbound == 0`）；随后干净孪生——直调路由 1 条、runner 入队 1 条。请求体用 `content=json.dumps(payload).encode("ascii")` 加 `content-type: application/json`（缺了会 400）。
- runner 层（`test_sms_forwarder_runner.py`）：一条参数化用例——端点丢弃了 `submit` 的返回值，`False` 只在这里看得见；随后孪生 → `True`、入队 1。
- 用例不钉：日志文本 / 级别 / 字段名、去重键的字符串、助手的名字、是哪条退出返回的 `None`、扫描与校验的先后、异常类型（断言值，不用 `pytest.raises`）、`message_id` 的格式、4xx 家族。

**2.5 矩阵的行（量过之后填实测值）。**

| # | 变异 | 必红（预填） |
|---|---|---|
| 1 | 扫描去掉 | 解析层四个形态都重新抛；端点 4 × 2 返回 500；runner 用例抛 |
| 2 | 扫描收窄到正文候选字段 | 发送者形态在（i）/（iii）/ 端点 / runner 里红；（ii）在每个非正文字段上红 |
| 3 | 扫描收窄到发送者字段 | 正文形态红；（ii）在其余字段上红 |
| 4 | 扫描收窄到路由会消费的字段 | （ii）在 `device`、`sim` 上红 |
| 5 | 提前返回换成清洗 | （i）四个形态都返回模型；端点的路由 / 入队计数不为 0 |
| 6 | 扫描挪到去重登记之后 | （iii）与两处孪生步在 msgid 形态上红；无 msgid 形态因抛而红 |
| 7 | 扫描挪到入站构造之后 | 发送者 + msgid 形态红（`ValidationError`） |
| 8 | 谓词的编码改成 `errors="ignore"` / `"replace"` | 同第 1 行 |

**2.6 文档里跟着改的句子。** `sms_models.py:408-410` 的不可路由清单加「载荷非法——含任一字符串字段带孤立代理项」；`channels_sms_forwarder.py:9-10` 的忽略类事件清单加「载荷非法——含孤立代理项」（`:29-30` 那句对象内字段的合法性由处理器容错解析承担、修后成真，不改）；`sms_runner.py:10` 与 `docs/backend/channels.md:1451` 的「不可路由事件不登记去重」点名带孤立代理项的载荷；`channels.md` 的校验链里 SmsForwarder 的忽略类清单与三个测试文件的用例清单。台账在收尾时改（§5）。

**2.7 风险。** 行为变化：今天能路由而修后 200 确认丢弃的载荷有两类——代理项只落在解析不消费的位置上的：`device` / `sim`，未被选中的 `sender` / `contact` / 正文候选，以及字符串形态的 `timestamp`；另有 §1.2 的正文 + msgid 形态——代理项落在被消费的正文上，今天 200 且路由 / 入队 1 条，修后被拒。带代理项的 `kind` 改走 WARNING 而不是 DEBUG——都可接受（前一类不参与路由；现实成因是模板编码坏了），要在 PR 里说明，因为债表行只点了发送者 / 正文。成本：每条消息十来次 `getattr` + 短字符串的 `encode`——微秒级，远小于 JSON 解析与校验，不设 bench 行。pydantic 会放行孤立代理项（实测；字段是普通 `str`、`extra="ignore"`）——这道扫描是唯一的守卫，用例必须用 `"\ud800"` 字面量或 ASCII 转义的字节。HTTP 层不改：`inbound_body.py` 只拒 JSON 语法错误，`\ud800` 转义是合法 JSON；在那里给 400 更糟——破坏「仅三类请求形态错误走 4xx」与「字段合法性由处理器容错解析承担」，手机端对任何非 200 都重投，且读取器服务三个通道、得对 `dict[str, object]` 做递归扫描。

## 3. 白名单

**源码**：`backend/src/packages/harness/channels/sms_forwarder/sms_models.py`（私有助手、解析函数里的一次调用、文档串）、`backend/src/packages/harness/channels/sms_forwarder/sms_runner.py`（只改模块文档串第 10 行）、`backend/src/app/api/channels_sms_forwarder.py`（只改模块文档串的忽略类清单）。两个「恒不抛」的包装、`inbound_body.py`、`channel_models.py` 一行不动。

**测试**：`backend/src/tests/unit/test_sms_forwarder_models.py`、`backend/src/tests/unit/test_channels_sms_forwarder_api.py`、`backend/src/tests/unit/test_sms_forwarder_runner.py`、`scripts/.assertion_baseline.json`。

**文档**：`docs/backend/channels.md`、`docs/LEDGER.md`（收尾时——债表行转已修、新增 WhatsApp 的新债行）、本书。

## 4. 用例与矩阵

**4.1 用例。** §2.4 的三层用例；既有用例一条不改期望。

**4.2 矩阵（实测值；树 `c11df9b`，基线 115——三个 SmsForwarder 测试文件）。** 七行，行定义 `.omo/handoff/t45/rows_t45.py`，锚点是交付代码的原文、各命中一次；执行器跑三个测试文件；参数化用例按实例比对（形态顺序：0 / 4 正文无 msgid、1 / 5 正文有 msgid、2 / 6 发送者无 msgid、3 / 7 发送者有 msgid）。§2.5 的八行里扫描挪到去重登记之后那一行没有建：去重登记不在解析函数里，要把它落到两处包装、改两个文件才能构造——而被拒不占去重这件事由（iii）、端点与 runner 三处用例的干净孪生步钉着；第 5 行按拒绝不生效（告警之后继续）建（与设计写的清洗同效）。第二跑与第三跑全部一致、逐行红数相同（`/tmp/opencode/t45-probe/run2/`、`run3/`）；第一跑四行与预填不符（§6）。

| # | 变异 | 必红（实测——红数） |
|---|---|---|
| 1 | 扫描调用去掉 | （i）四形态、（ii）除 `kind` 外的十个字段、（iii）四形态、端点 4 × 2、runner 四形态（30） |
| 2 | 扫描收窄到正文候选字段 | 发送者形态在（i）/（iii）/ 端点 / runner 里红；（ii）在 `from_value` / `sender` / `contact` / `device` / `sim` / `msgid` 上红（16） |
| 3 | 扫描收窄到发送者字段 | 正文形态在（i）/（iii）/ 端点 / runner 里红；（ii）在 `body` / `content` / `message` / `text` / `device` / `sim` / `msgid` 上红（17） |
| 4 | 扫描收窄到路由会消费的字段 | （ii）在 `device`、`sim` 上红（2——`kind` 仍绿：带代理项的 kind 本就走「未知消息类型」退出） |
| 5 | 拒绝不生效（告警之后继续） | 与第 1 行同一组（30） |
| 6 | 扫描挪到入站构造之后 | 正文无 msgid 与两个发送者形态在（i）/（iii）/ 端点 / runner 里红（它们在挪过去之前就抛了）；（ii）在 `body` / `content` / `from_value` / `msgid` 上红——没被正文解析选中的候选字段与没被选中的发送者候选到不了抛点、挪过去的检查仍然拒（19） |
| 7 | 谓词的编码改成 `errors="ignore"` | 与第 1 行同一组（30） |

## 5. 不在本片

**WhatsApp 的同类洞**（`whatsapp_models.py:751`——发送者含孤立代理项时 `ValidationError` 逃出；正文含孤立代理项不抛、带下游）：另开一片，照本片的形修、修完把谓词提升到 `channel_models.py`；台账收尾时记成新债行（P3；来源 = 本片的量测），排期由用户定。QQ 的放行（`qq_webhook.py:311`——不抛、带下游、下游的编码点没量）作为那条新债行里的邻接观察，不单开行。HTTP 层读取器不改（§2.7）。两个包装层的「恒不抛」不加兜底（§2.1）。

## 6. 状态

**状态。** Delivered on `c11df9b`，矩阵七行第二跑与第三跑全部一致；三轮评审 PASS（零发现）；一轮与二轮的发现已改正。

**钉点与设计。** 钉点由主 Agent 直接读取齐（片小、位置明确）：`.omo/handoff/t45/inquiry.md`（`wc -l` 40，`INQUIRY:` 在首行）。修前实测于 `6cfbc00`（`/tmp/opencode/t45-probe/probe_pre.log`）。设计一次写出：`.omo/handoff/t45/design.md`（`wc -l` 48，`DESIGN:` 在首行，自报 8 次；重数 18 个工具部件、5 条带工具的消息、共 6 条——`/tmp/opencode/t45-probe/recount-design.log`；`message-5` 以 `DESIGN:` 起（`message-4` 的推理段内另有一份草稿），取末条 `message-5`，与留存件逐字节相同）。它没读 `phone_numbers.py`、`inbound_timestamp.py`、`channel_models.py`（`chat_id` 规则的背后）与日志 sink 的配置——loguru 的 sink 出错会被接住这一条是凭记忆说的。

**实现（一个原子提交 `c11df9b`）。** 8 文件 +226 / −16，含基线；不含基线 7 文件 +219 / −9（`sms_models.py`、`sms_runner.py` 与端点模块的文档串、三个测试文件、`channels.md`）。实现者的报告 `.omo/handoff/t45/impl1-report.md`（`wc -l` 52，`REPORT:` 在首行；导出 79 条消息，报告在末条 `message-78`；零被拒）：先写用例、在未改的树上取修前红——解析层 18 failed / 40 passed（（ii）的 `kind` 参数修前即绿——带代理项的 kind 本就走未知类型退出，与设计一致）、端点 8 failed / 28 passed（两条路全 500）、runner 4 failed / 17 passed；然后改代码；修后三个文件 115 passed。六处变异自检（调用移除 30 红、收窄到正文 16、收窄到发送者 17、收窄到路由消费字段 3——它的那一版跳过了 `contact`、换成清洗 30、谓词 `errors="ignore"` 30）与主 Agent 的矩阵逐数吻合（第 4 行主 Agent 的变异含 `contact`，实测 2）。门禁全 0（lint 首次红 B007——迭代键未用——已改）；探针修后读法十二 ok（`/tmp/opencode/t45-probe/gatesC/probe_fixed.log`：四个解析形态都是 `None`、八个端点形态都是 200、没路由没入队）。主 Agent 整读了 diff：助手 `_first_lone_surrogate_field` 只看 `str`、谓词是 `encode("utf-8")`；调用点紧接 `try/except` 之后；告警只带字段名；两个包装的逻辑一行没动；（ii）的参数化从 `model_fields` 派生（`annotation is str`）；端点用例发 `json.dumps(...).encode("ascii")` 的原始字节。断言基线在主 Agent 读过 diff 之后并入——262 文件 13237 / 1038（修前 13219 / 1038）；覆盖门 4790 条；根门禁 0。

**矩阵。** §4.2：七行；第一跑（`/tmp/opencode/t45-probe/run1/`）四行与预填不符——端点参数化在 runner 路径上的自动编号是 4–7、主 Agent 写成了 0–3（第 1、5、7 行的必红列因此对不上）；第 6 行的必红集合主 Agent 没有预填、照实测填；第二跑与第三跑七行全部一致、逐行红数相同（基线 115）。

**已核。**（`/tmp/opencode/t45-probe/`：`probe_pre.py` 与 `probe_pre.log`、`other_channels.py` 与 `.log`、`recount-design.log`、`gatesB/`、`gatesC/`、`run1/`–`run3/`、`impl1/`、`design/`；行定义与装配器在 `.omo/handoff/t45/`。）

**评审一轮——FAIL（树 `b8daf8b`；P2 ×1、P3 ×2、零 P1；自报 12 次；24 个工具部件、6 条带工具的消息、共 7 条（`/tmp/opencode/t45-probe/recount-r1.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t45/oracle-round-1.md`（`wc -l` 80），与导出逐字节相同。它整读了生产 diff（判 `sms_models.py:465` 之后没有能抛的路径——strip / lower / isdigit / 正则都是码点操作，唯一一处 `.encode()` 的输入来自可编码的字段）、三层用例（（ii）的十一个字段对着载荷模型的十一个 `str` 字段；四处 `pytest.raises` 全是既有的；`kind` 实例钉的是未知类型退出、该存在）、矩阵七行逐数、§6 的每个数，自己跑了 typecheck 与三文件 115，并用三条探针狩猎——没找到越过扫描还能抛的载荷。三条发现，每条对载体核实后处理——都是改字，主 Agent 自己改的：

1. **P2——本书把行为变化的范围写窄了**：§2.2 与 §2.7 说只有 `device` / `sim` 带代理项的载荷今天能路由、修后被拒；它的探针证明没被选中的 `contact`（`from` 干净时胜出）与字符串形态的 `timestamp`（解析器读它只为定时间，`int` / `float` 失败即回落时钟）也一样——代理项只落在解析不消费的位置上的载荷都属这一类。*已改准*（两处）。
2. **P3——`channels.md` 新增的三条用例清单行比邻行的标准薄**（WhatsApp 的三行逐家族枚举）。*已补齐*：通知发送者家族、直调路径内容窗；端点的属主命中 / 自定义头与查询参数令牌 / 被拒不消耗去重 / 非对象与超深嵌套 / 公开入站体有界 / 体帽取自配置 / 直调内容窗 / 路由器未装配 / runner 立即确认；runner 的属主路由 / 通用容量落位 / 配置的内容窗口。
3. **P3——「`message-4` 与 `message-5` 都以 `DESIGN:` 起」在字面上不真**：`message-4` 以推理块起、草稿在推理段内。*已改准*。

它列为未核：修前红的计数与实现者的六处变异（取自报告与矩阵日志）；§1.3 的 QQ / WhatsApp 量测（`other_channels.log` 没读）；端点模块 diff 之外的正文（含 §2.6 说修后成真的 `channels_sms_forwarder.py:30-31`）；`str(exc)` 会不会把原始代理项带进 `sms_models.py:456` 的日志（§2.3 的断言——三条探针的额度用完了）；lint / 注释门 / docs-truth / doc-counts / 文案钉 / 覆盖门（只读了 `gatesC` 的尾巴）；实现者导出的「零被拒」；三个测试文件里既有用例的正文（只列了名字）；WhatsApp 与 QQ 的扫描命中没有重判——其中 `channels.md:1675` / `:1681` / `:1731` / `:1733` / `:1874` 的 WhatsApp 恒不抛 / 恒 200 在这棵树上因发送者含孤立代理项而不真（片外、§5）。

**评审二轮——FAIL（树 `4c71c26`；窄——只确认一轮的三条修正与其记录；P2 ×2、P3 ×1、零 P1；自报 7 次；15 个工具部件、4 条带工具的消息、共 6 条（`/tmp/opencode/t45-probe/recount-r2.log`）；末条 `git status --porcelain` 为空）。** 这个会话首跑没落笔：两条消息都是推理块、没有结论行（10 个工具部件、3 条）；主 Agent 按规矩续接同一会话、要它不再读、现在就写——报告才在第六条的第一行：`.omo/handoff/t45/oracle-round-2.md`（`wc -l` 59），与导出逐字节相同。它判一轮的三条修正成立（两条替换的原文、清单行里一轮点名的每个家族都在、设计导出那句对着三处 `DESIGN:`），核了一轮记录的每个数与两边各八项的未核清单。三条发现，每条对载体核实后处理——都是改字，主 Agent 自己改的：

1. **P2——一轮改出来的那句作为穷尽陈述仍不精确**：它说今天能路由而修后被拒的就是代理项只落在解析不消费的位置上的载荷——§1.2 表第二行「正文、有 msgid」今天 200 且路由 1 条、修后被拒（（i）钉着），代理项落在**被消费的**正文上，不在这句的类里；而这正是书自己说债表行没描述的第三种结果，PR 恰恰要说明它。*已改准*（§2.2 与 §2.7 改成两类并列——一轮评审给的示例措辞本身就是窄的）。
2. **P2——§6 的「解析器从不读它」在字面上不真**：解析函数把字符串形态的 `timestamp` 交给时间戳助手，助手的字符串分支试 `int` / `float`、失败才回落时钟。*已改准*。
3. **P3——`channels.md:2047` 的模型用例清单行漏了通知开关门**（`test_sms_forwarder_models.py:155`）——一轮没列、这是残留。*已补*。

它列为未核：`6cfbc00` 上的修前消费点（`from_value or sender or contact`、`_resolve_body`、时间戳助手的字符串分支）与 HEAD 上扫描的位置——它的 `git grep` 链在 `git diff --stat` 之后断了、又被要求不再读，`kind` 那句的真假靠一轮报告的第 24 行；句中清单里有没有被解析器消费的项（`device` / `sim`、没被选中的候选）——只凭一轮判实的事实判；`message-4` 的推理标记行；`channels.md:2048` 的「64 KiB」没有对着代码里的上限比；`channels_sms_forwarder.py:30-31` 在 HEAD 上没读、只经核对脚本；一轮列为未核的一切原样。

**评审三轮——PASS（树 `e570f35`；窄——只确认二轮的三条修正与其记录；P1 / P2 / P3 零发现；自报 6 次；14 个工具部件、4 条带工具的消息、共 5 条（`/tmp/opencode/t45-probe/recount-r3.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t45/oracle-round-3.md`（`wc -l` 46），与导出逐字节相同。它对着修前树逐出口判两类那句（`build_sms_forwarder_dedup_key` 的 msgid 分支不对正文编码——所以正文 + msgid 今天路由；其余出口要么不路由要么抛）、读了时间戳助手的字符串分支（`inbound_timestamp.py:109-145`：strip → `int` → `float` → 失败回落时钟）、核了清单行与二轮记录的每个数（未核清单六对六）。它列为未核：只有 `msgid` 带代理项的载荷修前是路由还是抛——可能的第三类；`_resolve_body` 与归一函数没重读；首跑的「10 个工具部件、3 条」没有载体（`recount-r2.log` 只有整会话的计数）；`_fallback` 的日志行会不会带原值；二轮列为未核的一切。

**评审之后主 Agent 自己量的一条。** 三轮列为未核的那个悬案在修前树上量了（`/tmp/opencode/t45-probe/msgid_prefix.py`，日志 `msgid_prefix.log`——借主检出的解释器、`PYTHONPATH` 指向 `6cfbc00` 的 worktree，模块路径打印为证）：只有 `msgid` 带代理项 → 入站模型拒收 `message_id`（`ValidationError`）——修前是 500、不是路由，不在「今天能路由」的类里；两类那句精确。同一次量测顺带复核了另外两个位置（字符串形态的 `timestamp`、没被选中的 `contact`）修前确实被量出来——与一轮评审的探针一致。

**通过轮。** 第三次派出，评审树 `e570f35`；三轮里一轮 / 二轮 FAIL、三轮 PASS，七条发现全在文档上——代码、三层用例、矩阵与狩猎三轮都判实。

**交付的行（树 `c11df9b`）。** `backend/src/packages/harness/channels/sms_forwarder/sms_models.py`：去重键的编码 `:381` 起；助手 `:398` 起——遍历 `:407`、只看 `str` `:409`、谓词 `:412`；解析函数 `:418` 起——文档串的不可路由清单 `:428`、扫描调用 `:459`、命中判定 `:460`；直调路径 `:542` 起（逻辑未动）。`backend/src/packages/harness/channels/sms_forwarder/sms_runner.py:10`（模块文档串；逻辑未动）；`backend/src/app/api/channels_sms_forwarder.py:9-11`（恒 200 契约的忽略类清单；逻辑未动）。用例：`backend/src/tests/unit/test_sms_forwarder_models.py` 的字段清单 `:712`、（i）`:728`、（ii）`:740`、（iii）`:761`（既有先例 `:676`）；`backend/src/tests/unit/test_channels_sms_forwarder_api.py` 的端点用例 `:286`；`backend/src/tests/unit/test_sms_forwarder_runner.py` 的 runner 用例 `:224`。`docs/backend/channels.md`：`:1451`、`:1569`、`:2047-2049`。
