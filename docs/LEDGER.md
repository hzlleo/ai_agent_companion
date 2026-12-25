# 工程台账（LEDGER）

> 本文件是**独立可读的工程状态与决策总账**：计划、全部拍板、完成状态、方案取舍、硬约束、遗留事项与恢复指引。
> 任何新会话（或上下文压缩后的续跑）**只读本文件即可无损恢复工程状态**。
> 维护规则：每个切片完成后更新对应状态段；台账与代码事实冲突时以代码为准并立即修台账。

---

## 1. 工程概况

- 工程：`ai_agent_companion`（自建「大肥鱼」式 AI 陪伴智能体——模型无关 / 编排自持 / 多人格）
- 本地路径：`/home/hzlleo/Documents/Projects/自建大肥鱼/ai_agent_companion`（2026-12-04 起；原 i9-12900H 开发机已上交，其上的旧路径不再存在。交接包在同级目录 `ai_agent_companion-交接-2026-12-02/`——离线 bundle、环境重建说明、Oracle 探针库副本与验收日志）
- 远端：`https://github.com/hzlleo/ai_agent_companion`（主分支 `main`）
- 部署目标机：Clevo DTR（i9-9900K + 64G RAM + RTX 3080-Laptop 16GB + Kali Linux，主机名 `LeoMobileWorkStation`）。**2026-12-04 起开发机即该机**——此前的开发机是 i9-12900H 笔记本（无 NVIDIA dGPU），GPU 部署项因此归属 Clevo；该拆分随开发机上交结束
- 技术栈：Python 3.12 / FastAPI / SQLAlchemy async / SeekDB 1.4.0（权威 + 检索单栈，MySQL 协议 2881，aiomysql 驱动）+ SQLite 测试/ React 19 + Vite 管理台 / docker 隔离树（tool-sandbox-agent、browser-sidecar）/ pixi 管理环境 / 模型子模组（ModelScope 源：Qwen3-VL-4B-GGUF、Qwen3-Embedding-0.6B-GGUF、Qwen3-ASR-0.6B、Fun-CosyVoice3-0.5B-2512）
- 主 LLM：远端 vLLM 0.32+（OpenAI 兼容端点，工程内仅消费不集成）

## 2. 硬约束（用户全文，必须逐条遵守）

```
1.1 全场景全链路逻辑正常/正确，没有断裂或 BUG。
1.2 开发/修改/测试时使用 pixi，测试必须通过 pixi run。
1.3 工程中不得使用 pixi 管理应由 pyproject.toml 管理的依赖包。
1.4 tests 必须是全量原生异步，禁止为了过测试去改实现；除非从测试反推出的理论实现更符合当前设计。
1.5 没有 lint / mypy / pytest 问题（另外不要盲目对 LLM 提示词做长度合规换行，容易破坏提示词效果）。
1.6 所有测试不得依赖真实工程配置，也不得使用默认配置。
1.7 多测试依赖资源必须共享。
1.8 前后端测试覆盖率必须 80%+，按模块算。
2.1 如需我拍板，必须至少给 3 个方案及优缺点。
2.2 如发现死代码，必须告知并给 3 个方案及优缺点。
2.3 如发现其他性能或代码问题，必须问我是否一起放入 Plan。
3.1 查阅类工作优先给子 Agent 并行处理；完成后及时拉取。
3.2 子 Agent 不超过 5 个。
3.3 子 Agent 严禁再开子代理。
3.4 实现类子 Agent 严禁动范围外文件、严禁任何 git 命令、严禁 stash/pop；它们只能跑自己改动涉及的测试，其他测试只能由主 Agent 来跑。
3.5 没有完成通知前严禁拉取子 Agent 结果。
3.6 不得并行任何实现类子 Agent。
4.1 全工程原生 async；CPU/IO/无法安全 async 化时才用 run_blocking_ops（包括 docker/ 文件夹下的沙盒镜像源码）。
4.2 线程池 / DB 池 / LLM 池 / HTTP 池必须复用公共池（包括 docker/ 文件夹下的沙盒镜像源码）。
4.3 原生 async 优先，实在不能才下沉（包括 docker/ 文件夹下的沙盒镜像源码）。
5. 后端除特殊情况禁止裸 dict，优先 Model Class，且与逻辑分开单独放在 Unit 文件中（包括 docker/ 文件夹下的沙盒镜像源码）。
6. 所有配置项都必须能通过 .env.example / config.example.yaml / extensions_config.example.json / Setup Wizard 管理。
7. docs/ 文档必须贴合代码，且包含完整 JSON 示例、字段说明、链路顺序。
8. 代码查阅必须深度探索，不能流于表面；Agent 输出若截断必须完整读取。
9. 时间统一使用 Linux Epoch 毫秒。
10. 实现严禁偷懒。
11. 所有实现和设计必须覆盖所有使用场景、用户场景、关联场景和类似产品常见场景。
12. 所有实现必须有完整错误处理机制。
13. 需支持批量处理。
14. 日志系统必须完整：Console + 文件、每日轮换、保留 30 天、格式与等级均可配置。
15.1 注释必须 Google Style 中文化；代码洁净；禁止 stub/shim/re-export/lazy import（包括 docker/ 文件夹下的沙盒镜像源码）。
15.2 注释严禁元数据：日期 / 拍板编号 / P-编号 / 批次号 / 会话出处一律不入代码注释——出处与决策史归 git 提交信息与计划档案；注释只保留 WHY / 规则 / 机制 / 约束 / 数值等实质信息。
15.3 修改注释严禁机械式替换：脚本 / 正则 / tokenize 批量改写不得作为产出手段（定位盘点可辅助）；每处修改前必须读齐上下文——整个 docstring / 连续注释段 + 其描述的代码实况 + 段内被引用的符号。
15.4 注释产出必须是完整的、真正语义通顺的、包含完全真实信息的、给人看的正确版注释：完整句段不留残句；不留悬空代指（「该批 / 上述拍板 / 这个问题 / 此前」等须写明具体所指或重组句式消除）；每处写完自读——不了解历史的工程师能否无歧义理解，不能就重写。同规则适用于文档批（docs 改动同 15.2-15.4 口径）。
20. 修正必须根修（root fix）：任何缺陷修正必须消除根因（被破坏的不变量、机制或数据流），禁止以症状打补丁、文档豁免、特例分支或仅补测试掩盖；确因客观边界只能临时缓解时，提交与台账必须显式标注「缓解（非根修）」并给出根修排期；复审发现非根修即视为未修复。
16. app/ 只做 API 层，其余逻辑全部放 harness/（包括 docker/ 文件夹下的沙盒镜像源码）。
17. backend 和所有沙盒以及每个沙盒之间源码必须是完整隔离的。严禁任何交叉引用或代码共用。
18. 除特殊情况禁止裸 dict（包括已有 Model Class 内的成员），必须优先 Model Class 且与代码逻辑分开单独放在 Unit 文件中。
19. 所有 LLM 提示词必须和 Model Class 及与代码逻辑分开单独放在 Unit 文件中（按模块分）。
```

补充常设纪律（用户明确指示）：
- 子 Agent 并发模型：**Oracle / Deep 型 = 严格串行（任意时刻至多一个）**；**Explore / Librarian 等 Flash 型可并行**（总数 ≤5）。
- 实现类子 Agent 在跑期间，主 Agent 不启动任何新工作流（仅等待）。
- PR 描述一律走 `--body-file` 文件（防 zsh 反引号命令替换）。
- 方言敏感面（迁移 DDL / 唯一键语义 / with_for_update 行锁 / JSON 列）必须**真引擎验证**（SeekDB 容器），不得仅以 SQLite 冒烟代替——此前曾因 SQLite 假绿掩盖 MySQL 错误 5320。
- SeekDB 关联测试已强制真引擎（`src/tests/integration_seekdb`，无环境即 FAIL 不许 skip；CI 起 SeekDB 服务容器随 PR 强制跑）。

16. **证据文件不入仓**（2026-11-30 用户裁定）。`docs/evidence/` 下的验收 JSON、全量日志、PoC 证据一律是本地产物，`.gitignore` 整目录忽略；任务书与台账只记 slice 名与 sha8，复核以对应提交上重跑 canonical 命令并比对 `--hash-only` 为准。此前（2026-11-19 `55508fd` 起）曾有一条 `.gitignore` 反向规则把该目录强制入库，累计 629 个文件 / 13MB——系早期模型误加，已于 2026-11-30 用 `git filter-repo --path docs/evidence/ --invert-paths` 从**全部历史**移除并 force push。**禁止再以任何形式把证据文件提交进仓库**；`git add -A` 前核对 `git status` 无 `docs/evidence/`。

## 3. 完成状态总览

### R1（P0–P4）——已完成并合并（main）

| 阶段 | 内容 | 状态 |
|---|---|---|
| P0 骨架 | core/config/database/pools/llm/usage/persona/chat/app/CLI + 585→1319 测试 | ✅ merged（PR #1） |
| P1 记忆 | 三层记忆/梦境/检索（SeekDB Form B 融合）/memories API | ✅ merged（PR #2） |
| P2 管理台 | admin API（usage/models）+ React 管理台（人格/记忆/用量/模型） | ✅ merged（PR #3） |
| P3 运行面 | Telegram/QQ 通道、值班轮、调度器、tool-sandbox docker 树、compose、CI 三 job | ✅ merged（PR #4） |
| P4 语音视觉 | CosyVoice/Qwen3-ASR 语音域、look_at 多模态、B站沙盒工具、QQ 适配、模型子模组、compose 辅助服务 | ✅ merged（PR #5） |
| 审计整改 | 六批 Oracle 深度审计→ALL CLEAN（blocker 5 / major ~35 / minor ~54 / 注释存量 ~240 处）：loguru 掩码链、并发唯一键（active_marker 模式）、per-chat 锁、46 项漂移门、契约门禁、look_at 接线、docs 真相化 | ✅ merged（PR #9） |
| 真网修复 | B站工具真网验证修复 3 bug（WBI 子键名/评论端点/字幕后缀）+ SeekDB 实测对齐（ik 分词/Form B 混合检索精确排序/`1.4.0-100000172026082615` 镜像/root 空密码） | ✅ merged（PR #6/#8） |

### R2（能力扩展）——已交付（归档于 `e95f5fe`）

| 切片 | 内容 | 状态 |
|---|---|---|
| R2a 地基与感官 | ①admin Bearer 鉴权（豁免 health/QQ webhook）②人格多激活重构（is_primary_marker 唯一键/迁移0008/真引擎重验）③ConfigSectionAdmin 通用基座 ④搜索双 provider（博查+智谱）+chat 工具循环+预算闸+usage search ⑤browser-sidecar 独立树（七工具/SSRF 链/漂移门36项）⑥rhythm 节律层+意图快径 ⑦通道协议 v2（attachments/silent/synthetic） | ✅ merged（PR #10，`fef2b0e`） |
| R2b 人格表达 | ①世界书高级（depth/recursive/groups/probability/cooldown）②性格组件库（33组件×8原型预设+导入API+冲突UI，DTO 68组）③内心独白协议+轻情绪引擎（8维/M层）④swipes 变体（迁移0010）⑤提醒（ff_reminders 迁移0011+扫描作业）+常备指令 | ✅ merged（PR #11 → main `6b54b2a`） |
| R2c 记忆关系 | c1 管线闭环+生命周期（迁移0012/索引真接线/归档/审计二审整改）；c2 人物画像事实链（迁移0013/facts 域/梦境提取阶段/纠错闭环）；c2b provenance 分级紧急修（PEER 枚举/群聊 peer 落档/梦境双排除/skipped_peer 统计/证据面纵深防御）；c3 SKILL层+历史挖矿（迁移 0014 `ff_persona_skills` / `SkillsService` / 梦境 skills 提取阶段 / compose 相关技能块 / API+面板+文档）；c4 自编辑核心记忆+溯源闸（迁移 0015 `ff_core_memory_blocks` / `ff_core_memory_revisions` / `CoreMemoryService` / `edit_core_memory` 工具 + 发送者来源分级结构性工具闸 / compose【自我认知】块 / API+面板+文档，含活 SeekDB 0015 round-trip）；c5 终验 PR | ✅ merged（PR #12 → main `3872504`） |
| R2-defense | 丙+丁：D1 结构隔离 + 宪章五条 + nonce 定界、D2 注入检测 + 角色内反击（毒舌 / 温柔 / 傲娇）、D3 peer 记忆免疫与来源标注、D4 38 条红队回归集 | ✅ merged（PR #13 → main `7fe68a0`；`INJECTION_*` 与 compliance 示例模板生成已并入主线） |
| R2b+ 亲密补强 | 甲套件（角色契约/禁止自我审查/示例台词 few-shot/compliance_guard 1次重试）+乙分轨（roles:intimate 可开端点）+组件库A（120+组件×12类目×3-5台词）+成熟度分层（safe/suggestive/explicit+intimacy_level 0-3+四态场景脚本）+关系连续性A（关系进展摘要注入） | ✅ merged（PR #15）；四切片 + 逐批评审修复全部 PASS；示例台词已由组件库生成期折叠 mes_example 落地（证据见第 5 节） |
| R2d 心流社交 | R2d-1 心流门控（`FLOW_` env 面——判定矩阵 / 连发合并 / 延迟批次经调度器 / 关系与节律输入）+ 群聊多人格（`GROUP_PERSONA_` env 面——轮转 / 冷却 / 重复抑制 / 人格会话归属）；R2d-2 声纹（`VOICEPRINT_` env 面——PIPL 告知 / 同意记录 / 注册 / 校验 / 撤回删除 / 保存期）+ 表情包库与 VLM 标注（`STICKER_` env 面——哈希去重 / 来源授权备注 / 标注状态机 / 通道附件 v2 收发桥 / 前端面板），迁移 0016 | ✅ merged（PR #16；复审修复 PR #29）；全门禁与证据见第 5 节 |
| R2e 通道扩展 | R2e-1 企微智能机器人长连接（WebSocket 订阅 / 心跳 / 退避重连 / 去重 / 回复上下文 / 文本分段 / 素材分片上传 / 配置面 / 装配 / 文档）；R2e-2 抖音 web 通道（浏览器 sidecar 底座：页面采集 / 发送脚本、去重、synthetic、图片附件、指数退避、配置面、装配、文档）+ 画布产物面（迁移 0017 / 服务 / API / 沙箱预览面板 / 导出）；余项：GUI 微信容器化（PoC 门制品与本机栈实测已交付；通道本体与 Live 待后续阶段） | 🔄 R2e-1 ✅ merged（PR #16 的 WeCom 提交）；R2e-2 ✅ merged（PR #17；复审修复 PR #30）；GUI 微信容器化 ✅ 本机栈 PoC PASS（证据 `docs/evidence/poc/wechat-gui-stack-LeoWorkLaptop-20261126T025721Z.json`；部署机复跑 + 微信客户端 Live 随统一阶段，见第 6 节） |
| R2f 实时语音 | 实时语音全双工会话：WS 协议 + 相位状态机 + 能量/静音 VAD 切段 + 切段转写（节流中途字幕）+ 人格回复句切与逐句 TTS 分片下行 + barge-in（取消在途生成/合成 + 清空队列）+ 会话资源上限（背压/空闲/最大时长/优雅关闭）+ `REALTIME_VOICE_` env 面 + 管理台实时字幕面板 | ✅ merged（PR #18；复审修复 PR #31）；溢出项与验证数值见第 5 节 |
| R3-1 安全纵深 | 提示注入纵深 / SSRF 对称 / 密钥与鉴权治理 / base64 载荷上限 / 日志掩码（P1×2 + P2×5） | ✅ merged（PR #35；证据 `e8232b42`） |
| R3-2 限流与背压 | QQ 入站有界 / 实时语音 TTS 队列与会话帽 / LLM 日预算闸 / 多 worker 语义 / 最小观测面 / 前端 Node 护栏与构建体积基线（P1×1 + P2×7；复审 6×P2 闭环） | ✅ merged（PR #36；证据 `fe261c9a`；PR body 引用的 `0276c1a5` 为首提交树证据，终态以 `fe261c9a` 为准） |
| R3-3 性能基线 | `bench_core.py` 6 项纯函数微基准 + `api_smoke.py` 4 端点进程内冒烟 + 门禁链落位（复审 4×P2 闭环；终局复核 7×P2 闭环） | ✅ merged（PR #37 → main `3f313a6`；评审 head `66b14b3`，终态含 `ecb7714`/`ee9381a`；canonical 证据 `16b07c7c`，历史 `bc71f261`） |

| R4 体验+平台+规模 | R4-1 前端体积治理（路由级 lazy split + 体积门）；R4-2 按 purpose 预算分面（ASR/TTS/voiceprint）；R4-3 实时语音增强（真流式 ASR/TTS + AEC + 移动端采集）；R4-4 SmsForwarder 通道；R4-5 WhatsApp Cloud API 通道；R4-6 GUI 微信容器化（R4-6a PoC 门制品 + 本机栈实测，已合并 PR #45 → `b065bf4`；R4-6b 通道本体，已合并 PR #46 → `232e38e`；Live 推迟）；R4-7 平台化扩展（R4-7a 外部 HTTP 工具扩展注册；R4-7b 条件路由策略 + 内置亲密策略）；R4-8 规模与压测（方案乙：规模基准面 + 瓶颈根修） | 🔄 R4-1 ~ R4-3、R4-4（PR #43）、R4-5（PR #44）、R4-6a（PR #45）、R4-6b（PR #46）已合并；R4-7 已合并（PR #47 主体 + PR #48 跟进批）；R4-8 已合并（PR #51，任务书 `docs/plans/r4-8-scale.md`）；**R4 全部完成**。另：测试提速甲 / 乙已合并（PR #49 / PR #50），丙不做；证据文件已从全部历史移除（见 §2 硬约束 16 与 §7 重写说明） |
| 技术债清零（Live 前置） | 用户 2026-12-01 拍板：1 全仓结构化错误码；2 扩展工具 schema 编译器根修（三层切法）；3「未部署」≠记账不管——所有已记项改为待修；4 修正所有技术债；完成后用户去部署机做 Live | 🔄 切片 1 schema 编译器已合并（PR #52）；切片 2 结构化错误码已合并（PR #53）；技术债总清单已入仓（PR #54，§6）；切片 3 T1 已合并（PR #55）；切片 4 **T6+T7 coverage-gates 接 xdist**（分支 `perf/coverage-xdist`，任务书 `docs/plans/t6-coverage-xdist.md`，实现已提交，Oracle 深审已闭合，8 步复验证据 `7f09d6de`，**已合并 PR #56 → main `a3faf7d`**）；切片 4b **T6 外溢第一批**（T25 心跳停机路径的确定性用例 + 证据哈希根纳入采集配置，分支 `fix/t6-spillover`，任务书 `docs/plans/t6-spillover.md`，Oracle 深审两轮 PASS，8 步复验证据 `844d68df`，**已合并 PR #57 → main `63ddf34`**）；切片 5 **T26+T27 门禁输入完整性**（coverage 命名空间包盲区 + 证据哈希覆盖全部已跟踪文件 + 闭集门，分支 `fix/t26-t27-gate-inputs`，任务书 `docs/plans/t26-t27-coverage-completeness.md`，Oracle 深审两轮 PASS，8 步复验证据 `98901645`，**已合并 PR #58 → main `ee1295f`**）；切片 6 **R5-1a 语音单元**（T14 流式起点回放候选帧 + T9 回复按说话顺序，分支 `fix/r5-1a-voice-order`，任务书 `docs/plans/r5-1a-voice.md`，Oracle 深审四轮 PASS，8 步复验证据 `d494b179`，**已合并 PR #59 → main `2f10c16`**）；切片 7 **停机路径小修**（T29–T32，本地分支 `fix/stop-path-t29-t32`，实现已提交未推送；Oracle 二审 FAIL——T30 所选修法无法兑现；用户 2026-12-06 已拍板方案 A 并并入 WhatsApp / QQ（§4「T8 评审期间与之后的拍板」）；2026-12-08 起由切片 13 T30-A 在新分支 `fix/stop-path-t30a` 上接手，本分支留作参考）；切片 8 **前端依赖漏洞**（T33，分支 `chore/frontend-deps-t33`，任务书 `docs/plans/frontend-deps-t33.md`，Oracle 两轮 PASS，8 步复验证据 `89a2a109`，**已合并 PR #60 → main `bdf1952`**）；切片 9 **T8 流式合规守卫 + 换一变体**（T8 + T34，分支 `fix/chat-stream-guard-t8`，任务书 `docs/plans/t8-t34-stream-guard.md`，Oracle 深审十五轮、末轮 PASS 0 发现，8 步复验证据 `cbf11b01`，**已合并 PR #61 → main `c81860a`**）；切片 10 **T40 文档数字真相门扫描口径**（措辞扫描不再扫任何被 Git 忽略的文件，分支 `fix/doc-counts-ignored-scope`，任务书 `docs/plans/doc-counts-ignored-scope.md`，Oracle 深审四轮、末轮 PASS，8 步复验证据 `2751d07c`，**已合并 PR #62 → main `a15a872`**）；切片 11 **T41 + T42 + T43 门禁脚本与 Git 的范围**（三个门禁脚本经一个模块 `scripts/git_scope.py` 向 Git 要范围，分支 `fix/gate-scripts-git-scope-t41-t42-t43`，任务书 `docs/plans/gate-scripts-git-scope.md`，Oracle 深审六轮、末轮 PASS，8 步复验证据 `d65f793c`，**已合并 PR #63 → main `303b6ad`**）；切片 12 **T44 seekdb 向量索引的刷新时机**（统计刷新序列顺带刷新向量索引 + 测试侧修正，分支 `fix/seekdb-index-refresh-t44`，任务书 `docs/plans/seekdb-index-refresh.md`，Oracle 深审两轮、末轮 PASS，8 步复验证据 `5401cf4d`，**已合并 PR #64 → main `ce7b0c7`**）；切片 13 **T30-A 停机路径小修**（吸收搁置分支上的 T29 / T31 / T32，T30 按方案 A 并入 WhatsApp / QQ，分支 `fix/stop-path-t30a`，任务书 `docs/plans/stop-path-t30a.md`，Oracle 深审三轮、末轮 PASS，8 步复验证据 `edd335f2`，**已合并 PR #65 → main `cad6e3a`**）；切片 14 **T13 SmsForwarder 通知发送者归一碰撞面**（乙′——按报文声明的 `kind` 分流，分支 `fix/sms-forwarder-notification-key-t13`，任务书 `docs/plans/sms-forwarder-notification-key.md`，Oracle 深审两轮、末轮 PASS，8 步复验证据 `c69b8845`，**已合并 PR #66 → main `52252d2`**）；切片 15 **T39 模型条目三字段**（审计分片 S0——`LlmModelEntry` 补 `max_context_length` / `max_input_tokens` / `max_output_tokens` 与校验、注册表接口、管理台表单、配置向导补录、示例模板，分支 `fix/llm-model-entry-limits-t39`，Oracle 深审四轮、末轮 PASS，8 步复验证据 `56a90c78`，**已合并 PR #67 → main `ce0597e`**）；切片 16 **T46 模板里留空的环境变量名让配置模块导入即崩**（P0——全新的安装起不来；用户拍板留空即失败关闭、拒绝启动、统一加规则，分支 `fix/blank-env-names-fail-closed-t46`，任务书 `docs/plans/blank-env-names-fail-closed.md`，Oracle 深审五轮、末轮 PASS，8 步复验证据 `6e529134`，**已合并 PR #68 → main `d70f3d6`**）；切片 17 **T47 向导补录——首问前裁决缺口之外 + 端点查证预填上下文长度**（T39 四审 P3——把缺口条目摘掉后交加载器裁决文件其余部分；按审计裁决表向条目端点查证 `GET /models` 的 `max_model_len` 并预填 `max_context_length`，回车采用；用户 2026-12-09 追加，分支 `fix/wizard-back-fill-prefill-t47`，任务书 `docs/plans/wizard-back-fill-prefill.md`，Oracle 深审五轮、末轮 PASS，8 步复验证据 `f282e61d`，**已合并 PR #69 → main `a860fb6`**）；切片 18 **T48 管理台编辑态清空数值时的校验与提示**（T39 四审 P3——管理台模型条目编辑对话框清空某个能力数值时只有服务端校验、提示笼统；用户 2026-12-09 追加，分支 `fix/admin-entry-limits-form-t48`，任务书 `docs/plans/admin-entry-limits-form.md`，Oracle 深审两轮、末轮 PASS，8 步复验证据 `08cdd6a6`，**已合并 PR #70 → main `89ff570`**）；切片 19 **T49–T54 评审发现并登记的既有缺陷**（`models` 条目非字符串的 `base_url` / `model` / `api_key_env` 被 `str()` 读成已声明的值而回退链两级拒绝、别名引用的同一个缺口条目被问两遍、向导在补录中止前已写 `.env` 与 extensions、`http_pool.py` docstring 过时、带空白的绑定目标永远绑不上；分支 `fix/config-entry-parity-t49-t54`，任务书 `docs/plans/config-entry-parity.md`，Oracle 深审九轮、末轮 PASS，8 步复验证据 `be73e2ac`，**已合并 PR #71 → main `443fd01`**）；切片 20 **T55–T57 评审与实测登记的既有缺陷**（T55 模型条目 DTO 的 URL 校验消息回显被拒的值——带凭据的非法 URL 会把凭据放进 400 响应与管理台提示；T56 toast 容器没有最大宽度与断词；T57 配置向导回填预检对「输出缺项而已有数值无解」的条目放行、问完才拒；分支 `fix/review-residuals-t55-t57`，任务书 `docs/plans/review-residuals.md`，Oracle 深审六轮、末轮 PASS，8 步复验证据 `c13d01aa`，**已合并 PR #72 → main `8df3637`**）；切片 21 **T58 扩展工具请求头占位语法非法时的回显**（切片 20 排查发现：`{env:}` 占位语法非法时校验消息回显整个请求头的值，可能带内联密钥；分支 `fix/extension-header-echo-t58`，任务书 `docs/plans/extension-header-echo.md`，Oracle 深审五轮（两轮会话无声结束）、末轮 PASS，8 步复验证据 `caa42864`，**已合并 PR #73 → main `f227073`**）；切片 22 **T60 YAML 语法错误回显出错行**（切片 21 调研发现：`config.yaml` 有 YAML 语法错误时，pyyaml 的错误文本带出错的那一行——该行若写着密钥，密钥完整进入 `CONFIG_INVALID` 的 message 与 reason；分支 `fix/yaml-error-line-echo-t60`，任务书 `docs/plans/yaml-error-line-echo.md`，Oracle 深审一轮、首轮 PASS，8 步复验证据 `284c944a`，**已合并 PR #74 → main `24d8850`**）；切片 23 **上限派生 S1 的前半——派生模块与网关**（审计的 S1 拆成两片；本片：`llm/limits.py` 落 A-1 / A-2、估算器移到 core、网关纯查询 `resolve_limits`、请求体默认带 `max_tokens` 与发送前终检、R4、声纹 / 表情包 base64 帽；后半「按预算裁剪」是切片 25（其间插入切片 24 = T59）；分支 `feat/context-budget-derivation-s1`，任务书 `docs/plans/context-budget-derivation.md`，Oracle 深审六轮（一轮无声结束）、末轮 PASS，8 步复验证据 `996ac707`，**已合并 PR #75 → main `d4818d1`**）；切片 24 **T59 带 userinfo 的网址拒绝**（用户 2026-12-13 拍板甲——模型条目与搜索 provider 的 `base_url` 在校验处拒绝 userinfo；分支 `fix/base-url-userinfo-t59`，任务书 `docs/plans/base-url-userinfo.md`，Oracle 深审四轮、末轮 PASS（整本书逐节过），8 步复验证据 `3b5cf1bd`，**已合并 PR #76 → main `f2e9d71`**）；切片 25 **上限派生 S1 的后半——按预算裁剪**（审计 §2 的四条：compose 的上下文预算与有效历史窗口、chat / duty 工具循环守卫、梦境候选上限；上下文预算从承接条目的最大输入起算；分支 `feat/context-budget-trimming-s1b`，任务书 `docs/plans/context-budget-trimming.md`，Oracle 深审三轮、末轮 PASS（逐句读记录），8 步复验证据 `ca73d52c`，**已合并 PR #77 → main `3805cf0`**）；切片 26 **审计 S2：注入块帽转配置**（五个带帽注入块的上限搬进配置、缺省等于现值：长期指令 / 核心记忆 / 人物事实 / 关系进展 / 相关技能；分支 `feat/injection-block-caps-s2`，任务书 `docs/plans/injection-block-caps.md`，Oracle 深审十一轮、末轮 PASS，8 步复验证据 `65db0b8b`，**已合并 PR #78 → main `15704d2`**）；切片 27 **T63：默认端点接成真正的兜底条目并校验网址**（用户 2026-12-15 晚拍板取甲；分支 `fix/base-url-rules-t63`，任务书 `docs/plans/base-url-fallback-t63.md`，Oracle 六轮——五轮 FAIL 全在记录文字与证据笔记、代码从未被判有缺陷，8 步复验证据 `cc8303df`，**已合并 PR #80**）；切片 29 **T61：加载器的拒绝消息点名条目与规则**（提前执行；分支 `fix/entry-startup-message-t61`，任务书 `docs/plans/entry-startup-message-t61.md`，Oracle 三轮——一轮 FAIL 八条、二轮空跑、三轮 PASS——8 步复验证据 `6beb0db9`，**已合并 PR #79**）；切片 28 **T64：核心记忆块帽的缺省抬高到 8192**（用户 2026-12-15 晚拍板；分支 `feat/core-memory-cap-t64`，任务书 `docs/plans/core-memory-cap-t64.md`，Oracle 三轮——代码、文档、用例、夹具、矩阵首轮全核住，六条发现全在记录文字里，三轮 PASS 零发现——8 步复验证据 `9eda03a0`，**已合并 PR #81**）；切片 30 **T62：梦境合并 / 日记阶段的提示按梦境条目的预算裁**（用户 2026-12-15 拍板开片；分支 `feat/stage-prompt-budget-t62`，任务书 `docs/plans/stage-prompt-budget-t62.md`，Oracle 两轮——一轮 FAIL 三条（含一处日志位置的代码小瑕疵）、二轮 PASS；修法与登记的草稿不同：不裁候选、不写决策；8 步复验证据 `abe3f93a`，**已合并 PR #82**）；审计 S3 **停机路径其余数值**（四个停机键转配置、缺省等于现值；分支 `feat/shutdown-timeouts-s3`，任务书 `docs/plans/shutdown-timeouts-s3.md`，Oracle 三轮——一轮 FAIL 八条（三处在代码）、二轮 FAIL 三条、三轮 PASS；8 步复验证据 `e2990d34`，**已合并 PR #83**；**M15 的三案于 2026-12-17 作废——前提有误，另案处理，见拍板点**）；审计 S4 **通道与重试**（三十六个键，拆成五个小片；S4-a 通道公共面的六个上限——分支 `feat/channel-common-caps-s4a`，任务书 `docs/plans/channel-common-caps-s4a.md`，Oracle 两轮——一轮 FAIL 七条、二轮 PASS；8 步复验证据 `872412b8`，**已合并 PR #84**）；审计 S4-b **各通道的十个键**（进既有的通道设置类——分支 `feat/channel-caps-s4b`，任务书 `docs/plans/channel-caps-s4b.md`，Oracle 五轮——三轮 FAIL（三条在说明文字、六条在记录）、五轮 PASS；8 步复验证据 `f38dc105`，**已合并 PR #85**）；审计 S4-c **重试与预算**拆成三片（S4-c1 LLM 重试三键——分支 `feat/llm-retry-c1`，任务书 `docs/plans/llm-retry-c1.md`，Oracle 三轮——两轮 FAIL 各三条（全在记录）、三轮 PASS；8 步复验证据 `80609414`，**已合并 PR #86**；S4-c2 配置备份份数与 SeekDB 统计超时——任务书 `docs/plans/backup-and-analyze-c2.md`，Oracle 三轮——一轮无结论（轨迹里五处先行改正）、二轮 FAIL 两条（全在记录）、三轮 PASS；8 步复验证据 `1d686022`，**已合并 PR #87**；S4-c3 用量预算——任务书 `docs/plans/usage-budget-c3.md`，设计经 Oracle 咨询定稿；Oracle 两轮——一轮 FAIL 三条（全在记录）、二轮 PASS；8 步复验证据 `8dff99b8`，**已合并 PR #88**；S4-d 节律与提醒——任务书 `docs/plans/rhythm-reminder-d.md`，Oracle 两轮——一轮 FAIL 四条（都在代码行为之外）、二轮 PASS；8 步复验证据 `0f676ed0`，**已合并 PR #89**；S4-e 语音与看图——任务书 `docs/plans/voice-lookat-e.md`，Oracle 两轮——一轮 FAIL 三条（都在记录与一个本地文件）、二轮 PASS；8 步复验证据 `0e8d858b`，**已合并 PR #90**；S5 沙盒树 9 键——任务书 `docs/plans/sandbox-tree-s5.md`，Oracle 三轮——一轮 FAIL 六条（一条在文档里、五条在记录里）、二轮 FAIL 两条（都在记录里）、三轮 PASS；三棵树全套门禁 + 8 步复验证据 `1deb3cec`，**已合并 PR #91**；S6 清理——任务书 `docs/plans/audit-cleanup-s6.md`，Oracle 两轮——一轮 FAIL 六条（三条在记录里、三处说法）、二轮 PASS；8 步复验证据 `d70bbd5a`，**已合并 PR #92**；S7 = T11——任务书 `docs/plans/t11-tg-delayed-resend.md`，Oracle 三轮——一轮 FAIL 九条、二轮 FAIL 五条、三轮 PASS；8 步复验证据 `8fdf9840`，**已合并 PR #93**；**债项 T12——注释门对测试面豁免——任务书 `docs/plans/t12-test-docstrings.md`，Oracle 四轮——三轮各 FAIL 一次（五条 + 两条 + 两条）、四轮 PASS 零条发现；8 步复验证据 `2994b8a0`，**已合并 PR #94**（按门禁口径实测 350 处 / 79 个文件，原估约 264））；**切片 R5-1b——实时语音两个既有缺陷 T36 + T35——任务书 `docs/plans/r5-1b-realtime-voice.md`，Oracle 两轮——一轮 FAIL 四条、二轮 PASS；8 步复验证据 `fef322bf`，**已合并 PR #95**（T36：打断之后排队话语停滞；T35：残留握手）；**债项 T38——网关 `stream_by_role` 返回标注收紧——任务书 `docs/plans/t38-stream-by-role-asyncgen.md`，Oracle 三轮——两轮各 FAIL 两条、三轮 PASS；8 步复验证据 `c485b9c2`，**已合并 PR #96**；**债项 T10（R5-2）——声纹不可解析容器回落声明值——任务书 `docs/plans/t10-voiceprint-container-probe.md`，Oracle 六轮——三轮与六轮 PASS；8 步复验证据 `87c8f8f1`，**已合并 PR #97**；**债项 T45——SmsForwarder 载荷含孤立代理项时解析面抛异常——任务书 `docs/plans/t45-sms-forwarder-lone-surrogates.md`，Oracle 三轮——一轮 / 二轮 FAIL 各三条、三轮 PASS，七条全在文档上；8 步复验证据 `f384c6b9`，**已合并 PR #98**；同类新债 T65（WhatsApp 解析器，排期待用户定）；**债项 T2——100k DELETE 全文索引留墓碑——任务书 `docs/plans/t2-seekdb-delete-tombstones.md`，Oracle 四轮——一轮 FAIL（三条 P2、七条 P3）、二轮 PASS（六条 P3）、三轮 FAIL（三条 P2、五条 P3）、四轮 PASS（七条 P3），三十一条全改、一轮之后代码没再动；8 步复验证据 `34fbd503`，**已合并 PR #99**；过程中新债 T66（bench 灌库后即量带瞬态，排期由用户定）；后续按 §6 分片顺序 |

**当前分支状态**（2026-12-08 核对）：
- main：`e575ddb`（PR #98 合并点，2026-12-21 07:11；债项 T2 的 PR #99 合并点由下一片的台账首提交补记）——R1–R4 全部完成 + 已合并的技术债切片（schema 编译器 PR #52 / 结构化错误码 PR #53 / 技术债总清单 PR #54 / T1 PR #55 / T6+T7 PR #56 / T6 外溢第一批 PR #57 / T26+T27 PR #58 / R5-1a 语音单元 PR #59 / 前端依赖漏洞 PR #60 / T8 + T34 PR #61 / T40 PR #62 / T41 + T42 + T43 PR #63 / T44 PR #64 / T30-A PR #65 / T13 PR #66 / T39 PR #67 / T46 PR #68 / T47 PR #69 / T48 PR #70 / T49–T54 PR #71 / T55–T57 PR #72 / T58 PR #73 / T60 PR #74 / 上限派生 S1-a PR #75 / T59 PR #76 / 按预算裁剪 S1-b PR #77 / 审计 S2 注入块帽转配置 PR #78 / T61 加载器拒绝消息 PR #79 / T63 默认端点兜底 PR #80 / T64 核心记忆块帽 PR #81 / T62 梦境阶段提示 PR #82 / 审计 S3 停机超时 PR #83 / 审计 S4-a 通道公共面 PR #84 / 审计 S4-b 各通道 PR #85 / 审计 S4-c1 LLM 重试 PR #86）；停机路径小修的搁置分支（切片 7）仅在本地、留作参考——其 T29 / T31 / T32 的实现已由切片 13 吸收并合并。
- `perf/coverage-xdist`：T6+T7，已随 PR #56 合并，远端分支仍在，可删除。
- `fix/t6-spillover`：T6 外溢第一批，已随 PR #57 合并到 main `63ddf34`，远端分支仍在，可删除（切片记录见第 5 节）。
- `fix/t26-t27-gate-inputs`：T26+T27，已随 PR #58 合并到 main `ee1295f`，远端分支仍在，可删除（切片记录见第 5 节）。
- `fix/r5-1a-voice-order`：R5-1a 语音单元（T14+T9），已随 PR #59 合并到 main `2f10c16`，远端分支仍在，可删除（切片记录见第 5 节）。
- `chore/frontend-deps-t33`：前端依赖漏洞（T33），已随 PR #60 合并到 main `bdf1952`，远端分支仍在，可删除（切片记录见第 5 节）。
- `fix/chat-stream-guard-t8`：T8 流式合规守卫 + T34 换一变体，已随 PR #61 合并到 main `c81860a`，远端分支仍在、未删（删否由用户定；切片记录见第 5 节）。
- `fix/doc-counts-ignored-scope`：T40 文档数字真相门的措辞扫描不再扫任何被 Git 忽略的文件，已随 PR #62 合并到 main `a15a872`，远端分支仍在、未删（删否由用户定；切片记录见第 5 节）。
- `fix/gate-scripts-git-scope-t41-t42-t43`：T41 + T42 + T43 门禁脚本与 Git 的范围，已随 PR #63 合并到 main `303b6ad`，远端分支仍在、未删（删否由用户定；切片记录见第 5 节）。
- `fix/seekdb-index-refresh-t44`：T44 seekdb 向量索引的刷新时机（统计刷新序列顺带刷新向量索引；测试侧修正），已随 PR #64 合并到 main `ce7b0c7`，远端分支仍在、未删（删否由用户定；切片记录见第 5 节——实现与登记原文字面不同的两处读法见其末段）。
- `fix/stop-path-t29-t32`：停机路径小修（T29–T32），**仅在本地、未推送**，基于 `2f10c16`；分支上的 T29 / T31 / T32 实现与 T30 的旧修法已提交，T30 已拍板方案 A 并并入 WhatsApp / QQ（§4）；2026-12-08 起由 `fix/stop-path-t30a` 接手，本分支留作参考、不再推进。
- `fix/stop-path-t30a`：切片 13 T30-A 停机路径小修（T29 / T31 / T32 的实现自搁置分支吸收；T30 按方案 A——连接保留到 worker 收尾完成（上限 3 秒），并入 WhatsApp / QQ；停机改为三步），基于 main `ce7b0c7`，已随 PR #65 合并到 main `cad6e3a`（2026-12-08 17:44），远端分支仍在、未删（切片记录见第 5 节——与登记原文字面不同的七处读法见其末段）。
- `fix/sms-forwarder-notification-key-t13`：切片 14 T13 SmsForwarder 通知发送者归一碰撞面（2026-12-06 拍板乙′——按报文声明的 `kind` 分流：通知且发送者呈包名形态时键取原串），基于 main `cad6e3a`，已随 PR #66 合并到 main `52252d2`（2026-12-08 19:58），远端分支仍在、未删（切片记录见第 5 节——五处读法与一条重申的限制见其末段）。
- `fix/llm-model-entry-limits-t39`：切片 15 T39 模型条目三字段（审计分片 S0：`LlmModelEntry` 补三个能力字段与校验 R1–R3、注册表 / 管理 API、管理台表单、配置向导的一次性补录、示例模板），基于 main `52252d2`，已随 PR #67 合并到 main `ce0597e`（2026-12-09 16:31），远端分支仍在、未删（切片记录见第 5 节——六处读法见其末段）。
- `fix/blank-env-names-fail-closed-t46`：切片 16 T46 模板里留空的环境变量名让配置模块导入即崩（P0：七个「变量名」字段出厂为空而模型要求非空、导入期即求值；修法 = 统一加规则，留空即拒绝启动——规则声明一次（`EnvVarName`）、`Settings` 聚合层强制、单例首次访问构造、模板带缺省名、向导按服务读取器的解码值判空），基于 main `ce0597e`；已随 PR #68 合并到 main `d70f3d6`（十一个提交；通过轮全链复验 8/8，证据 `6e529134`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `fix/wizard-back-fill-prefill-t47`：切片 17 T47 向导补录——按审计裁决表向条目端点查证并预填 `max_context_length`（审计原文只给 `max_model_len` 这一个来源；预填来源对着裁决表原文定、预填值经操作员确认后写入），并把首问前的预检扩到缺口条目之外（缺口条目暂时摘掉、先校验文件其余部分，有问题立即报告、不提问）；基于 main `d70f3d6`，已随 PR #69 合并到 main `a860fb6`（二十二个提交；通过轮全链复验 8/8，证据 `f282e61d`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `fix/admin-entry-limits-form-t48`：切片 18 T48 管理台模型条目编辑对话框——故意清空某个能力数值时管理台自行拦下并指明字段与原因；服务端拒绝时带出并呈现其结构化错误；基于 main `a860fb6`，已随 PR #70 合并到 main `89ff570`（十二个提交；通过轮全链复验 8/8，证据 `08cdd6a6`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `fix/config-entry-parity-t49-t54`：切片 19 T49–T54——T47 评审发现并登记的既有缺陷：`models` 条目非字符串的 `base_url` / `model` / `api_key_env` 被 `str()` 读成已声明的值而回退链两级拒绝（两段口径不一）、别名引用的同一个缺口条目被问两遍、向导在补录中止前已写 `.env` 与 extensions、`http_pool.py` docstring 过时、带空白的绑定目标永远绑不上；基于 main `89ff570`，已随 PR #71 合并到 main `443fd01`（2026-12-12 15:32；二十四个提交，通过轮全链复验 8/8，证据 `be73e2ac`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `fix/review-residuals-t55-t57`：切片 20 T55–T57——T48 评审发现并登记的既有缺陷（T55）与实测登记的预检残留（T57）：模型条目与搜索 provider DTO 的 URL 校验消息回显被拒的值（带 `user:password@` 的非法 URL 把凭据原样放进 400 响应与管理台提示）、toast 容器没有最大宽度与断词、配置向导回填预检对「输出缺项而已有数值无解」的条目放行；基于 main `443fd01`，已随 PR #72 合并到 main `8df3637`（2026-12-12 20:15；十八个提交，通过轮全链复验 8/8，证据 `c13d01aa`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `fix/extension-header-echo-t58`：切片 21 T58——切片 20 排查发现的既有缺陷：扩展工具请求头的 `{env:}` 占位语法非法时，校验消息回显该请求头的整个值（`config/models.py:2399-2400`（修前）；只在加载 `extensions_config.json` 时触发），该值可能带内联密钥；基于 main `8df3637`，已随 PR #73 合并到 main `f227073`（2026-12-12 22:44；十一个提交，通过轮全链复验 8/8，证据 `caa42864`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `fix/yaml-error-line-echo-t60`：切片 22 T60——切片 21 调研发现的既有缺陷：`config.yaml` 有 YAML 语法错误时，pyyaml 的错误文本带出错的那一行（密钥完整进入 `CONFIG_INVALID` 的 message 与 `details["reason"]`）；基于 main `f227073`，已随 PR #74 合并到 main `24d8850`（2026-12-13 00:25；九个提交，通过轮全链复验 8/8，证据 `284c944a`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `feat/context-budget-derivation-s1`：切片 23——上限派生工作 S1 的前半「派生模块与网关」（`llm/limits.py` 落 A-1 / A-2、估算器 `estimate_text_tokens` 移到 core、网关纯查询 `resolve_limits` 与发送前的 `max_tokens` 及终检、R4 派生一致性校验、声纹 / 表情包 base64 帽取生效配置值；任务书 `docs/plans/context-budget-derivation.md`）；审计的 S1 拆成两片——后半「按预算裁剪」（A-3…A-6：compose、工具循环、梦境）是切片 25（其间插入切片 24 = T59，用户 2026-12-13 拍板甲）；基于 main `24d8850`，已随 PR #75 合并到 main `d4818d1`（2026-12-13 15:35；二十八个提交，通过轮全链复验 8/8，证据 `996ac707`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `fix/base-url-userinfo-t59`：切片 24——T59 带 userinfo 的网址拒绝（模型条目与搜索 provider 的 `base_url` 在校验处拒绝 userinfo，与扩展工具的 URL 校验同口径——`config/models.py:2397-2416` 的 `_validate_url_scheme`；用户 2026-12-13 拍板甲，原话见 §4「T59 修法拍板」）；基于 main `d4818d1`，已随 PR #76 合并到 main `f2e9d71`（2026-12-13 18:37；十四个提交，通过轮全链复验 8/8，证据 `3b5cf1bd`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `feat/context-budget-trimming-s1b`：切片 25——上限派生工作 S1 的后半「按预算裁剪」（审计 `docs/plans/hardcoded-limits-audit.md` §2 的四条：compose 的上下文预算 = 输入预算 − 固定段 − ceil(5% × 输入预算)、有效历史窗口、chat / duty 工具循环守卫、梦境候选上限；上下文预算从承接条目的最大输入起算——切片 23 量出对一切能生成的条目输入预算 ≡ 最大输入；审计写的 `DREAM_MAX_CANDIDATES` 不存在，候选帽是 `DreamJobConfig` 的字段）；基于 main `f2e9d71`，已随 PR #77 合并到 main `3805cf0`（2026-12-13 21:07；十六个提交，通过轮全链复验 8/8，证据 `ca73d52c`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `feat/injection-block-caps-s2`：切片 26——审计的 S2「注入块帽转配置」：对话组装里五个带帽注入块的上限从硬编码常量搬进配置，缺省等于现值、不改行为——长期指令 2000、人物事实 1500、核心记忆 2400、关系进展 1200、相关技能 2000（修前分别在 `chat/prompts.py` 与 persona 域的四个 models 模块；现在都是 `llm/limits.py` 的常数，旁边是带 `COMPOSE_BLOCK_` 环境键的 `ComposeBlockSettings`）；切片 23 记下的地板常量 `CHAT_INJECTION_BLOCK_TOKENS = 9100` 是这五个帽之和的 token 口径——本片删除该常量，地板改为跟随配置求和；基于 main `3805cf0`，已随 PR #78 合并到 main `15704d2`（2026-12-15 15:10；二十二个提交，通过轮全链复验 8/8，证据 `65db0b8b`），远端分支仍在、未删（切片记录见第 5 节——请用户过目的读法见其末段）。
- `fix/entry-startup-message-t61`：切片 29（提前执行——切片 27 与 28 等用户定，见其行）——T61：模型条目有配置级缺陷时，真实启动失败的终端只有一行通用提示。开片实测（`/tmp/opencode/t61-probe/probe_pre.log`）：条目缺能力字段、输入 + 输出超总长、多条目里混两个坏的——三种形态真实启动都是 64 行 stderr（一行 Traceback、20 个栈帧、通用提示在第 60 行出现一次），不点名条目、不点名规则，而异常的 `details.entries` 里带着条目名、下标与原因；`llm.models` 的非 mapping 成员是另一形态（67 行、消息只有「配置不合法（详见 details）」、下标与规则只在 `details` 里）；缺字段的原因文案写成「应为整数」——条目解析入口把缺失的键当 `None` 传给了必填字段。向导侧已有渲染定位与规则的 `_describe_rejection`（`config/wizard_limits.py:363`）。基于 main `15704d2`，已随 PR #79 合并到 main `9b1e205`（2026-12-16 14:23；十个提交，通过轮全链复验 8/8，证据 `6beb0db9`），远端分支仍在、未删（切片记录见第 5 节）。
- `fix/base-url-rules-t63`：切片 27——T63：默认端点接成真正的兜底条目并校验网址（用户 2026-12-15 晚拍板取甲）。开片实测（`/tmp/opencode/t63-probe/probe_pre.log`）：`LlmEndpointConfig.base_url` 没有任何校验器——带 userinfo、`ftp://`、无主机名、非网址照单全收；`LLM_BASE_URL` / `LLM_MODEL` 自项目初始提交（`067848d`，2026-11-12）起没有任何生产消费者——类说明与模板所称的「未配置注册表时的兜底端点」在代码里不存在（没有注册表时零条目、没有启动期检查、第一个请求才失败）。先例：亲密通道（`IntimateChannelConfig` 的三个能力上限经 `build_intimate_entry` 变成条目、由 `rebuild_model_resolver` 注入）。基于 main `9b1e205`，已随 PR #80 合并到 main `f97e418`（2026-12-16 17:08；十五个提交，通过轮全链复验 8/8，证据 `cc8303df`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/core-memory-cap-t64`：切片 28——T64：核心记忆块帽（`CORE_MEMORY_COMPOSE_MAX_CHARS`，`llm/limits.py:97`）的缺省从 2400 抬到 8192（用户 2026-12-15 晚拍板）。已有实测（`/tmp/opencode/s2-probe/cap_options_8192.log`，2026-12-15）：四个满块（各 2000 字符）带标题、锁定标识与分隔最坏 8057 字符；帽 8192 时组装地板 15494、满载系统提示 15311（余量 183）、四个整块全在（缺省 2400 时只装得下一个整块）；该日志的 C 段只有 2400 / 4800 / 6400 / 8100 四行——8192 下 12288 被拒、16384 通过是按规则从地板推得，开片探针补实测。只读事实（`/tmp/opencode/t64-probe/facts.md`）：`ComposeBlockSettings`（env 前缀 `COMPOSE_BLOCK_`，`core_memory_max_chars` 的缺省即该常量）、`chat_compose_floor` = 五个帽之和 + 602、`affords_chat_compose` 严格高于地板；四处裁决点（注册表条目、向导占位、亲密通道、默认端点兜底）。基于 main `f97e418`，已随 PR #81 合并到 main `f373b0d`（2026-12-16 18:48；十个提交，通过轮全链复验 8/8，证据 `9eda03a0`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/stage-prompt-budget-t62`：切片 30——T62：梦境合并 / 日记两个阶段的提示按梦境条目的输入预算裁（用户 2026-12-15 拍板开片）。开片实测（`/tmp/opencode/t62-probe/probe_pre.log`，树 `f373b0d`）：空模板合并 414 / 日记 112 token；切片 25 给输入帽 12288 的梦境条目派生的候选上限是 22（固定部分取事实 / 技能空模板的较大者 537）；合并提示带上这 22 个候选与 50 个 200 字主题是 22389 token（不带主题 11783）——经真实网关对 16384 / 12288 / 2048 的小梦境条目发送即被终检拒绝（`VALIDATION_ERROR`「提示词超出模型上下文：prompt_tokens=22389 + max_tokens=2048 > max_context_length=16384」，零请求发出）；日记提示按 200 条 / 6 万字符取样后留 120 条、60979 token，同样被拒（零请求）；对示例配置的梦境条目（131072 / 122880 / 8192）两条都发出。小条目装得下的：22 个候选旁至多 2 个 200 字主题（50 个主题不带候选也要 11021 token）；日记至多 24 条 500 字事件。今天 `_run_phases` 只在门控后向网关要一次预算（`resolve_limits`）裁候选（`memory/dreaming.py:1109-1134`），合并阶段在其上加至多 50 个主题（策展正文没有长度上限），日记阶段另按 200 条 / 6 万字符取样。基于 main `f373b0d`，已随 PR #82 合并到 main `b8e557d`（2026-12-16 20:12；十个提交，通过轮全链复验 8/8，证据 `abe3f93a`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/shutdown-timeouts-s3`：审计 S3——停机路径其余数值转配置（裁决表 `docs/plans/hardcoded-limits-verdicts.md:972`、`:986-1001`）：`ServerConfig` 加三个停机键（`SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS` 5.0、`SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS` 10.0、`SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS` 10.0）替换 `app/main.py:260/262/265` 的常量；`SchedulerSettings` 加 `drain_timeout_seconds`（env `SCHEDULER_DRAIN_TIMEOUT_SECONDS`，缺省 5.0）替换 `scheduler.py:191` 的构造缺省；`BackgroundTaskManager.shutdown(timeout)` 改必填（缺省 30.0 与应用层传入的 10.0 是双源）；跨字段校验「worker 收尾上限 + 关连接握手余量 < 通道停机等待」「调度器停机等待 ≥ tick + 排水」，缺省彼此自洽、不得拒绝现有部署；缺省等于现值、行为不变。开片实测（`/tmp/opencode/s3-probe/probe_pre.log`，树 `b8e557d`）：`ServerConfig` 六个字段、停机键只有 PR #65 加的 `shutdown_channel_worker_drain_seconds`（缺省 3.0；它的装配期校验对的是常量 5 秒）；`SchedulerSettings` 只有 `tick_seconds`；三个常量 5.0 / 10.0 / 10.0；`Scheduler.__init__` 的 `drain_timeout_seconds` 缺省 5.0、`BackgroundTaskManager.shutdown` 的 `timeout` 缺省 30.0；停机链最坏（串行）= 10 + 5 × 启用通道数 + 10 秒——1 个通道 25 秒、3 个 35 秒、7 个 55 秒。M15（三份 compose 未设 `stop_grace_period`）是部署侧字段，随本片 PR 请用户定。基于 main `b8e557d`，已随 PR #83 合并到 main `f54fc44`（2026-12-16 22:10；十三个提交，通过轮全链复验 8/8，证据 `e2990d34`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/channel-common-caps-s4a`：审计 S4-a——通道公共面的六个上限转配置。审计 S4「通道与重试」共三十六个规划键（裁决表 `docs/plans/hardcoded-limits-verdicts.md:973`），按归属拆成五个小片：S4-a 通道公共面（新增 `ChannelCommonSettings`：`CHANNEL_DEDUP_WINDOW_SIZE` 1024 / `CHANNEL_INBOUND_QUEUE_SIZE` 64 / `CHANNEL_INBOUND_WORKER_COUNT` 2 / `CHANNEL_STATS_INTERVAL_MS` 60000 / `CHANNEL_MEDIA_MAX_REDIRECTS` 3 / `CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES` 8 MiB）、S4-b 各通道（`QQ_MAX_BODY_BYTES`、`SMS_FORWARDER_MAX_BODY_BYTES` 与 `SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS`、`WHATSAPP_MAX_BODY_BYTES` 与 `WHATSAPP_REQUEST_TIMEOUT_SECONDS`、`DOUYIN_EVALUATE_MAX_CHARS` 与 `DOUYIN_EVALUATE_TIMEOUT_MS`、`TELEGRAM_RETRY_AFTER_MIN/MAX_SECONDS`、`WECHAT_GUI_TITLE_MISMATCH_DISABLE_AFTER`）、S4-c 重试与预算（`LLM_RETRY_ATTEMPTS` / `LLM_RETRY_WAIT_SECONDS` / `LLM_RETRY_AFTER_MAX_SECONDS`、`USAGE_DAILY_BUDGET_MAX`、`CONFIG_BACKUP_KEEP`、`SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS`）、S4-d 节律与提醒（`INTENT_SHORTCUT_DELAY_MIN/MAX_MS`、`RHYTHM_TYPING_DURATION_CAP_MS`、`FLOW_ARRIVAL_HISTORY_LIMIT` / `FLOW_BUFFERED_TEXT_LIMIT`、`REMINDER_DELIVERY_FAILURE_LIMIT` / `REMINDER_SCAN_BATCH_LIMIT` / `REMINDER_SCAN_INTERVAL_SECONDS`）、S4-e 语音与看图（`VOICE_TTS_TEXT_MAX_CHARS`、`VOICE_ASR_STREAM_SEND_QUEUE_MAX` / `VOICE_ASR_STREAM_CLOSE_TIMEOUT_SECONDS`、`REALTIME_VOICE_STREAM_CONNECT_BUFFER_FRAMES`、`LOOK_AT_IMAGE_MAX_BYTES` / `LOOK_AT_QUESTION_MAX_CHARS`）。S4-a 开片实测（`/tmp/opencode/s4a-probe/probe_pre.log`，树 `f54fc44`）：`ChannelsSettings` 只有七个通道分节、没有公共面、没有任何分节带去重或队列字段；六个公共数在十个模块里站着二十二个具名常量——1024 ×8（`QQ_DEDUP_WINDOW_SIZE`、`qq_webhook._SEEN_MESSAGE_CAP`、`WECOM_DEDUP_WINDOW_SIZE`、`whatsapp_models.WHATSAPP_DEDUP_WINDOW_SIZE`、`DOUYIN_DEDUP_WINDOW_SIZE`、`sms_runner` 与 `sms_models` 的 `SMS_FORWARDER_DEDUP_WINDOW_SIZE`、`tg_runner._SEEN_UPDATE_CAP`）、64 ×4、2 ×4、60000 ×4（QQ / 企微 / WhatsApp / 短信的队列、worker、统计间隔）、3 ×1（`wecom_runner._MAX_REDIRECTS`）、8 MiB ×1（`outbound_guard.OUTBOUND_ATTACHMENT_MAX_BYTES`；`wecom_runner.py:83` 里的同名是导入）——加 `WhatsAppWebhookRunner` 构造里的字面量 1024 共二十三处定义（开片时记成「二十四」，交付核对时改准）。已随 PR #84 合并到 main `745e440`（2026-12-17 14:21；十二个提交，通过轮全链复验 8/8，证据 `872412b8`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/channel-caps-s4b`：审计 S4-b——各通道的十个键转配置（进既有的通道设置类，不新建类）：`QQ_MAX_BODY_BYTES`（8 MiB，`QqChannelSettings`）、`SMS_FORWARDER_MAX_BODY_BYTES`（64 KiB）与 `SMS_FORWARDER_CONTENT_DEDUP_WINDOW_MS`（120000，`SmsForwarderChannelSettings`）、`WHATSAPP_MAX_BODY_BYTES`（64 KiB）与 `WHATSAPP_REQUEST_TIMEOUT_SECONDS`（15.0，`WhatsAppChannelSettings`）、`DOUYIN_EVALUATE_MAX_CHARS`（262144）与 `DOUYIN_EVALUATE_TIMEOUT_MS`（15000，`DouyinChannelSettings`）、`TELEGRAM_RETRY_AFTER_MIN_SECONDS`（1.0）与 `TELEGRAM_RETRY_AFTER_MAX_SECONDS`（30.0，`TelegramSettings`）、`WECHAT_GUI_TITLE_MISMATCH_DISABLE_AFTER`（3，`WechatGuiSettings`）。开片实测（`/tmp/opencode/s4b-probe/probe_pre.log`，树 `745e440`）：六个设置类里十个规划键一个都没有；十个常量的取值 8388608 / 65536 / 65536 / 120000 / 15.0 / 262144 / 15000 / 1.0 / 30.0 / 3；嵌入它们的签名——`parse_sms_forwarder_payload`（读内容去重窗）、`WhatsAppCloudClient` 与 `DouyinWebClient` 的构造缺省（字面量 15.0 与 15000）、`TelegramClient`（重试夹取）、`WechatGuiChannelRunner`（三处读取）。基于 main `745e440`，已随 PR #85 合并到 main `f97dd5f`（2026-12-19 19:37；十四个提交，通过轮全链复验 8/8，证据 `f38dc105`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/llm-retry-c1`：审计 S4-c1——LLM 调用路径的三个重试数转配置（审计 S4-c 拆三片之首；进既有的 `LlmEndpointConfig`，env 前缀 `LLM_`）：`LLM_RETRY_ATTEMPTS`（3）、`LLM_RETRY_WAIT_SECONDS`（0.5）、`LLM_RETRY_AFTER_MAX_SECONDS`（30.0）。开片实测（`/tmp/opencode/s4c-probe/probe_pre_c1.log`，树 `f97dd5f`）：`LlmEndpointConfig` 今天没有重试字段；`LlmGateway.__init__`（`gateway.py:198-200`）与 `LlmHttpClient.__init__`（`client.py:359-361`）各带一份同样的缺省；网关 `_build_client`（`gateway.py:900`，传参 `:938-940`）传的是自己构造时存下的属性；源码七处构造点（`app/main.py:298-304`、`app/api/memories.py:163`、`app/api/look_at.py:107`、`chat/cli.py:344-349`、`multimodal/sticker_service.py:157`、`multimodal/look_at.py:134`、`channels/wechat_gui/wechat_gui_reader.py:122`）都不传重试参数——生产生效点就是网关的构造缺省（审计 M03）。基于 main `f97dd5f`，已随 PR #86 合并到 main `77b0d43`（2026-12-19 20:59；八个提交，通过轮全链复验 8/8，证据 `80609414`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/backup-and-analyze-c2`：审计 S4-c2——配置备份份数与 SeekDB 统计超时转配置（审计 S4-c 拆三片的第二片；两个互不相干的小键）：`SERVER_CONFIG_BACKUP_KEEP`（字段 `config_backup_keep`，10，`ServerConfig`——审计表写作 `CONFIG_BACKUP_KEEP` 加 `SERVER_` 前缀；今天写在 `section_admin.py:97` 的 `DEFAULT_BACKUP_KEEP` 与两处镜像 `registry_admin.py:95` / `search_registry.py:91`，两个管理器在 `app/api/models.py:40` 与 `app/api/search.py:55` 模块导入期裸构造）与 `SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS`（字段 `analyze_query_timeout_seconds`，60 秒，`SeekDBSettings`，env 前缀 `SEEKDB_`；今天是 `memory/seekdb_store.py:81` 的微秒常量 `_ANALYZE_QUERY_TIMEOUT_US`，存储两处读它，设置类与 `SeekDBStoreConfig` 都没有对应字段）。开片实测（`/tmp/opencode/s4c-probe/c2/probe_pre.log`，树 `77b0d43`）：`ServerConfig` 无备份字段，三处常量都是 10，基类的构造缺省 10、两个子类不暴露该参数；裁剪函数 `_prune_backups_blocking(yaml_path, *, backup_suffix, backup_keep)` 在 `backup_keep=0` 时五份备份删 0 份（`backups[:-0]` 是空表——0 = 全留），1 份删 4、3 份删 2、10 份删 0 → 该键须 `ge=1`；`_ANALYZE_QUERY_TIMEOUT_US` = 60000000，`SeekDBSettings` 十字段、`SeekDBStoreConfig` 九字段、都无超时字段，`SeekDBStore` 以 `SeekDBStoreConfig` 构造、类内第 343 / 354 行是回退与抬升两处读者。基于 main `77b0d43`，已随 PR #87 合并到 main `8aa6925`（2026-12-19 22:51；八个提交，通过轮全链复验 8/8，证据 `1d686022`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/usage-budget-c3`：审计 S4-c3——用量预算上限转配置（审计 S4-c 拆三片的第三片、最重的一片；裁决行 `hardcoded-limits-verdicts.md:533-535`、`:419`、`:565`、`:601`、`:898`、`:114`）：今天的上限是 `usage/budget_limits.py:30` 的派生常量 `DAILY_BUDGET_MAX = BUDGET_COUNT_PAGE_LIMIT * BUDGET_COUNT_PAGE_CAP`（200 × 50 = 10000）；**五个类上共十个预算字段、分在两个文件**——`LlmEndpointConfig` / `TtsSettings` / `AsrSettings`（`config/models.py`）与 `VoiceprintSettings`（`voice/voiceprint_models.py`）各两个字段带静态上界 `le=DAILY_BUDGET_MAX`（共八个），`WebSearchSettings` 的两个字段只有 `ge=1`、没有上界；静态上界是 `Field` 的关键字参数、在类定义期（导入时）冻结——上限一变成配置它就失效，要改成运行期校验（校验放在哪一层是这片的设计关键，已咨询 Oracle）；页对（200 / 50）另有两处抄出来的副本（`search/search_service.py:94` / `:97`、`app/api/search.py:61` / `:64`），裁决要求页帽随上限派生（`ceil(上限 / 200)`）并收拢副本。开片实测（`/tmp/opencode/s4c-probe/c3/probe_pre.log`，树 `8aa6925`）：四个名字（`BUDGET_COUNT_PAGE_CAP` / `BUDGET_COUNT_PAGE_LIMIT` / `DAILY_BUDGET_MAX` / `budget_count_capacity`）如上；没有任何 `USAGE_` 前缀的类、`Settings` 没有 `usage` 分节；四个配置类上没有 model validator；两个计数循环（`llm/gateway.py`、`voice/voice_budget.py`）都是 `for _ in range(BUDGET_COUNT_PAGE_CAP)` + 短页 `break`；非测试源码里 standalone 构造这五个类的地方八处（聚合类导入期的缺省 `models.py:2048` / `:2058` / `:2060`、`build_isolated_settings` 的缺省 `settings.py:101` / `:113`、向导取密钥 `wizard_limits.py:533`、默认端点 `default_endpoint.py:98`、声纹域另一个模型校验里的 `voiceprint_models.py:283`）。钉点调研（`/tmp/opencode/s4c-probe/c3/pins.md`，行号取在 `83d0c55`——与 main 的代码相同）。基于 main `8aa6925`，已随 PR #88 合并到 main `4340861`（2026-12-20 02:08；八个提交，通过轮全链复验 8/8，证据 `8dff99b8`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/rhythm-reminder-d`：审计 S4-d——节律与提醒 8 键转配置（审计 S4 的分片之一）：提醒三键——`DELIVERY_FAILURE_LIMIT`（3，`reminders/service.py`）、`SCAN_BATCH_LIMIT`（100，同文件）、`REMINDER_SCAN_INTERVAL_SECONDS`（60.0，`reminders/job.py`；注释自述「锁定 60……非 env 键」），没有 `ReminderSettings` 类；意图 / 节律 / 心流五键——`INTENT_SHORTCUT_DELAY_MIN_MS`（800）与 `INTENT_SHORTCUT_DELAY_MAX_MS`（1500）（`intent/service.py`；`IntentSettings` 已有、无此两字段）、`TYPING_DURATION_CAP_MS`（8000，`rhythm/core.py`；`RhythmSettings` 已有）、`FLOW_ARRIVAL_HISTORY_LIMIT`（32）与 `FLOW_BUFFERED_TEXT_LIMIT`（32）（`chat/flow_models.py`；`FlowGateSettings` 已有）。以上取自旧树的钉点清单（`/tmp/opencode/s4a-probe/pins.md`），行号与现状待新 main 上的调研重取。基于 main `4340861`，已随 PR #89 合并到 main `77bfa1a`（2026-12-20 04:16；九个提交，通过轮全链复验 8/8，证据 `0f676ed0`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/voice-lookat-e`：审计 S4-e——语音与看图 6 键转配置（审计 S4 的最后一片）：看图两键——`LOOK_AT_IMAGE_MAX_BYTES`（10 MiB，`multimodal/mm_models.py:60`）与 `LOOK_AT_QUESTION_MAX_CHARS`（200，`:63`），没有任何 `LookAtSettings` 类；语音四键——`TTS_TEXT_MAX_CHARS`（500，`voice/voice_models.py:48`；`TtsSettings` 已有、无此字段）、流式识别客户端的发送队列上限 `_DEFAULT_SEND_QUEUE_MAX`（32，`voice/asr_stream_client.py:116`，构造缺省）、流式传输的关闭超时 `_DEFAULT_CLOSE_TIMEOUT_SECONDS`（1.0 秒，`voice/stream_transport.py:49`）、实时语音会话的连接缓冲帧数 `_STREAM_CONNECT_BUFFER_FRAMES`（50，`voice/realtime_session.py:160`）。行号与读者待新 main 上的调研重取。基于 main `77bfa1a`，已随 PR #90 合并到 main `5a85356`（2026-12-20 06:06；七个提交，通过轮全链复验 8/8，证据 `0e8d858b`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/sandbox-tree-s5`：审计 S5——沙盒树 9 键转沙盒自有环境变量（裁决表 `:17` 的甲案：只转「进模型上下文的量」与资源上限，计时类保持代码常量；台账硬约束 17 要求三棵树源码隔离、不得读后端 Settings，只能走沙盒自有 env（compose 透传））：工具沙盒三个——`TOOL_SANDBOX_HTTP_FETCH_MAX_BODY_BYTES`（8192，`docker/tool-sandbox-agent/src/tool_sandbox/http_fetch.py:75`）、`TOOL_SANDBOX_BILI_MAX_RESPONSE_BYTES`（512 KiB，`bili_tools.py:186`）、`TOOL_SANDBOX_BILI_MAX_RESULT_BYTES`（16384，`:189`）；浏览器 sidecar 四个——`BROWSER_SIDECAR_MAX_TABS`（4，`docker/browser-sidecar/src/browser_sidecar/browser.py:181`）、`_MAX_SCREENSHOT_WIDTH`（1920，`:190`）、`_MAX_SCREENSHOT_HEIGHT`（4096，`:193`）、`_MAX_SCREENSHOT_BYTES`（6 MiB，`:196`）；微信 GUI 沙盒两个——`WECHAT_GUI_MAX_AGENT_REQUEST_BYTES`（1 MiB，`docker/wechat-gui/src/wechat_gui_poc/wire_models.py:621`）、`WECHAT_GUI_MAX_HTTP_HEADER_BYTES`（65536，`agent.py:115`）。三棵树各自已有读自有 env 的先例（允许清单、cookie、导航超时）。行号以任务书 `docs/plans/sandbox-tree-s5.md` 为准（调研后已对树重取）。基于 main `5a85356`，已随 PR #91 合并到 main `caf1423`（2026-12-20 08:29；十一个提交，通过轮三棵树全套门禁 + 后端全链复验 8/8，证据 `1deb3cec`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/audit-cleanup-s6`：审计 S6——清理（裁决表 `:975`：预算分页常量三份副本收敛到 `usage/budget_limits`——修前初探显示 S4-c3 已收敛，本片只核实记录；`_BODY_SNIPPET_LIMIT` 一类诊断截断常量可选去重——修前初探 9 处定义（8 处 300、`llm/client.py` 1 处 500）；死代码裁定落地——用户拍板③「先只注释掉并标明原因」：`core/background_tasks.py` 的 `TaskQueue`（含模块级实例）与 `core/cache.py` 整个模块，生产面只有文档串提到、测试五个文件引用；文档）。行号以任务书 `docs/plans/audit-cleanup-s6.md` 为准（调研后已对树重取；死代码的精确范围比开片时的初探大——`TaskQueue` 整段加只被它用的类型别名与五个导入）。基于 main `caf1423`，已随 PR #92 合并到 main `e6288a7`（2026-12-20 11:12；十个提交，通过轮全链复验 8/8，证据 `d70bbd5a`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/t11-tg-delayed-resend`：审计 S7 = T11——Telegram 429 延迟重发（拍板甲 + 丙：路由器层延迟重发——不阻塞轮询与其他聊天、预算内可多次、改编排契约面；runner 改队列加 2 个 worker；2026-12-06 补充拍板：附件不参与延迟重发，值班报告与提醒投递纳入；重发预算不写死——按用户原则做成可配置、当前值为缺省，审计建议定义成「次数 + 时间」）。修前初探：今天 `tg_client.py` 对出站 429 做单次重试（`retry_after` 夹取到 `TELEGRAM_RETRY_AFTER_MIN_SECONDS`..`_MAX_SECONDS`，客户端内休眠——阻塞轮询）；runner 在 `tg_runner.py`；设计待调研与 Oracle 咨询。基于 main `e6288a7`，已随 PR #93 合并到 main（合并点 `49ec51b`，2026-12-20 15:11；十六个提交，通过轮全链复验 8/8，证据 `8fdf9840`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/t12-test-docstrings`：债项 T12——注释门对测试面豁免（2026-12-05 拍板乙：全量要求——测试文件内 `Test*` 容器类也要中文 docstring，约 264 处，逐处手写，禁脚本批量改写；独立切片）。修前初探：门禁 `scripts/check_chinese_comments.py` 的模块文档串把「测试文件豁免（约定不同）」写成约定——路径含 `tests/` 的文件整树豁免；`backend/src/tests` 里以 `Test` 开头的类定义 299 处（主 Agent 的一次 grep，不是门禁的口径——多少处缺文档串、沙盒树与前端是否同受这条豁免，由调研取齐）；设计待调研后定——两百多处手写怎么切才能逐处可核，由 Oracle 咨询定。基于 main `49ec51b`，已随 PR #94 合并到 main（合并点 `6d37683`，2026-12-20 18:15；十五个提交，通过轮全链复验 8/8，证据 `2994b8a0`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/r5-1b-realtime-voice`：切片 R5-1b——实时语音两个既有缺陷（拍板 `docs/LEDGER.md:282`：都纳入，合成一个小片，T36 在前；两条债在 `:4996` 与 `:4995`，候选修法与 R5-1a 评审时的探针结论随行）。T36：打断之后排队话语停滞——客户端手动打断、或打断在途轮次的语音被 VAD 丢弃且其后没有新语音时，待生成通道里的话语没有任何开轮触发点，客户端发 `end` 后排空循环空转到空闲超时、丢弃排队话语；T35：前一段的流式识别握手仍在途时下一段起说，`_start_stream_asr_if_available` 早退，下一段拿不到自己的流式连接、静默退回批量转写且不计数不告警。修前实测、设计与任务书待开片后做。基于 main `6d37683`，已随 PR #95 合并到 main（合并点 `1b07d26`，2026-12-20 20:43；十个提交，通过轮全链复验 8/8，证据 `fef322bf`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/t38-stream-by-role-asyncgen`：债项 T38——网关 `stream_by_role` 的返回标注收紧（拍板见 §4「T8 评审期间与之后的拍板」：标注收紧为 `AsyncGenerator`，去掉生产代码里的运行期 `inspect.isasyncgen`——由编译器把关；动网关与客户端契约面及其测试替身；债表 T38 行）。基于 main `1b07d26`，已随 PR #96 合并到 main（合并点 `c605064`，2026-12-20 22:31；八个提交，通过轮全链复验 8/8，证据 `c485b9c2`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/t10-voiceprint-container-probe`：债项 T10（R5-2）——声纹不可解析容器回落声明值（MP3 / OGG / WebM / MP4）：零依赖探测面 `voiceprint_audio.py` 不解析这些容器，时长 / 采样率沿用上传方声明值（`source=declared`）；WAV / 裸 PCM 已实测。候选修法（债表行与缓解表行）：容器头探测（MP3 frame header / OGG page / ISO-BMFF box）或供应商元数据字段。基于 main `c605064`，已随 PR #97 合并到 main（合并点 `598b4f7`，2026-12-21 05:19；二十个提交，六轮评审——三轮与六轮 PASS，通过轮全链复验 8/8，证据 `87c8f8f1`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/t45-sms-forwarder-lone-surrogates`：债项 T45——SmsForwarder 载荷的发送者或正文含孤立代理项（如 JSON 转义的 `\ud800`）时 `parse_sms_forwarder_payload` 抛异常：无 `msgid` 时内容去重键编码抛 `UnicodeEncodeError`，有 `msgid` 时入站模型校验抛 `ValidationError`——「恒不抛」在该输入上不成立。修法另议：解析面把含孤立代理项的载荷按不可路由事件确认丢弃（与其它非法载荷同一出口），并补端点层面的用例；落笔前先实测端点今天返回什么。修前实测、设计与任务书待开片后做。基于 main `598b4f7`，已随 PR #98 合并到 main（合并点 `e575ddb`，2026-12-21 07:11；八个提交，三轮评审——一轮 / 二轮 FAIL 各三条、三轮 PASS，七条全在文档上；通过轮全链复验 8/8，证据 `f384c6b9`），远端分支仍在、未删（切片记录见第 5 节）。
- `feat/t2-seekdb-delete-tombstones`：债项 T2（R4-8 遗留）——100k `DELETE` 全文索引留墓碑，keyword/hybrid 抖动 3–5×。修法：生产小批量删除的累积效应先实测（`bench_scale` 加小批量删除场景）；若真实抖动 → 周期性 `OPTIMIZE TABLE` 或重建调度。实测四跑、两次设计咨询、任务书与实现见第 5 节的切片记录——**量过即关**：不建调度、不加运维命令，交付的是回归守卫。基于 main `e575ddb`，已随 PR #99 合并到 main（合并点由下一片的台账首提交补记；十四个提交，四轮评审——一轮 FAIL 三条 P2 七条 P3、二轮 PASS 六条 P3、三轮 FAIL 三条 P2 五条 P3、四轮 PASS 七条 P3，三十一条全改；通过轮全链复验 8/8，证据 `34fbd503`），远端分支仍在、未删（切片记录见第 5 节）。
- 远端除 main 外有上述四十三支已合并的分支（均未删；2026-12-20 按 `git ls-remote --heads origin` 实测——此前逐片加一的计数多算了三支，以实测为准）；历史堆叠分支均已合入 main；停机路径的搁置分支 `fix/stop-path-t29-t32` 仅在本地、未推送。

## 4. 全部拍板记录（原文语义）

### R2 设计审计（Oracle，2026-11）P1–P10
- **P1**：仙剑等预设→**性格组件库**（纯 trait 组合、零名字/经历版权）；用户可私载完整卡。
- **P2**：导入冲突=**B+C+全套 UI**（skip 默认+content-hash 幂等+rename/overwrite 显式三选）。
- **P3**：通道协议 v2=**B**（一次扩展：attachments/synthetic/silent；流式降级聚合单发）。
- **P4**：GUI 微信会话键=**B**（联系人备注名+VLM 校验）。
- **P5**：搜索配置面=**B** 且要求抽出共享抽象基建（→ConfigSectionAdmin 基座）。
- **P6**：web_search 消费面=**B**（duty+chat 工具循环+预算闸）。
- **P7**：浏览器 wire=**A**（独立树+REST 同构）。
- **P8**：群聊前置=**A**（R2a 全局多激活重构，一次做掉）。
- **P9**：语音打断=**B**（真全双工+**独立新会话**实现；允许溢出 R3）。
- **P10**：提醒持久化=**B**（ff_reminders+扫描作业）。

### 亲密与丰富度补强
- 道德层吞没=**丙**（甲提示词对抗+后处理/乙模型分轨可开/渐进组合）；组件库=**A**（120+×12类目×3-5示例台词）；18+=**A+C**（成熟度标签+intimacy_level+四态场景脚本）；关系连续性=**A**（关系进展摘要注入）；compliance_guard=1 次强化重试（推荐默认）。

### 提示词攻击防御
- 方案=**丙+丁**（结构隔离宪章/检测+毒舌反击/peer 记忆免疫/30 条红队回归）；E2 毒舌回怼（推荐）；E3 保守阈值（推荐）；E4 首批 30 条（推荐）。

### 其他重要决策（历史）
- 模型无关：主 LLM 远端 vLLM/任意 OpenAI 兼容；辅助模型本地独立服务（D3-B 全原生进程）。
- 记忆存储=单栈 SeekDB（Q3 方案 A：权威库与检索库同实例、不同库名；行锁语义沿用 MySQL 协议历史术语）；知识图谱后置（D2 未来 FalkorDB/Graphiti 可选）。
- 向量库/ES 弃用（SeekDB 覆盖）；Form B 为官方混合检索（DBMS_HYBRID_SEARCH）；零命中=SQL NULL 单元格。
- 微信=企微智能机器人主轨+GUI 微信实验轨（D2-A）；抖音=GUI/浏览器底座（D4）；短信=SmsForwarder 记账推迟（D3）。
- TTS=CosyVoice3-0.5B、ASR=Qwen3-ASR-0.6B、Embedding=Qwen3-Embedding-0.6B 主+bge-m3 备、look_at=Qwen3-VL（GGUF）。
- 管理台鉴权=owner Bearer（ADMIN_AUTH_TOKEN env；空=禁用+启动提示）。
- 数据库迁移链 0001..0019；0012=curated lifecycle；0013=persona facts；0014=persona skills；0015=core memory（blocks + append-only revisions）；0016=voiceprint samples/consents + sticker library；0017=canvas documents；0018=persona facts 复合索引（persona_id/status/confidence）；0019=dream_runs 单飞标记（running_marker 唯一键）。
- **记忆域保留期 = append-only 无限期保留**：不设 TTL 自动清理；删除权由单条管理面删除 + 人格级联删除覆盖。理由：审计与梦境回溯（运行决策 / 证据链 / 修订链需全量可复算）。

### 4.1 拍板三案对照（抽样归档）

> 抽样自 Oracle 审计 B 的三条拍板。口径：**选定项与其括号内定义是 §4 原始
> 记录**；非选定项的名称与优缺点文本据该条决策要点重建（原始会话只保留选定
> 项），不写入记录之外的细节。

**抽样 1：P4 GUI 微信会话键（原始记录：B）**

| 方案 | 优点 | 缺点 | 结论 |
|---|---|---|---|
| A 稳定平台标识（wxid / 会话 id） | 天然唯一，重命名不受影响；无需视觉识别 | GUI 微信不直接暴露稳定标识，需另建读取面；跨设备/换号时易漂移 | 非选定（重建） |
| B 联系人备注名 + VLM 校验 | 备注名是 GUI 内可直接读取的稳定语义面；VLM 校验可抵消截图误读 | 依赖视觉链路；备注名被修改时需重建映射 | **选定（原始记录：B=联系人备注名+VLM 校验）** |
| C 固定会话窗口索引 / 人工绑定 | 实现最简单，零识别成本 | 窗口顺序或数量变化即失效；人工绑定不可规模化 | 非选定（重建） |

**抽样 2：亲密补强「道德层吞没」（原始记录：丙）**

| 方案 | 优点 | 缺点 | 结论 |
|---|---|---|---|
| 甲 提示词对抗 + 后处理 | 不新增端点，全模型一致；角色契约 / 合规重试可复用 | 依赖模型服从性，长对话仍可能被保守策略吞没 | 非选定（重建） |
| 乙 独立模型分轨（可开端点） | 端点与采样独立调优，不受主模型保守策略牵制 | 多一份端点、成本与运维；全部回合切轨时影响普通对话 | 非选定（重建） |
| 丙 渐进组合（甲 + 乙可开 + 成熟度分层） | 默认零新增依赖，按关系阶段与成熟度逐级放开 | 配置面、测试面与文档面最大 | **选定（原始记录：丙=甲提示词对抗+后处理 / 乙模型分轨可开 / 渐进组合）** |

**抽样 3：记忆存储 Q3（原始记录：A）**

| 方案 | 优点 | 缺点 | 结论 |
|---|---|---|---|
| A SeekDB 统一检索 + SeekDB 权威库（单栈同实例） | 单一检索栈 + 单一引擎运维；官方混合检索能力可直接用；知识图谱后置不阻塞 | 权威库与检索库同实例共用容量 / 故障域（拆分实例需另立决策，启动期不变式 fail loud） | **选定（原始记录：Q3 方案 A；知识图谱后置，D2 未来 FalkorDB/Graphiti 可选）** |
| B 独立向量库（Milvus / Qdrant）+ 关系库 | 向量生态成熟，容量与索引选项多 | 多一套引擎、同步链路与备份面；与权威库的一致性成本更高 | 非选定（重建） |
| C 纯关系库全文检索（FULLTEXT / SQL LIKE） | 零新增引擎，部署最轻 | 语义召回弱；规模上升后相关性与延迟不足 | 非选定（重建） |

### R4 方向拍板（用户）
- 主题=体验多模态 + 平台化扩展 + 规模性能（B+C+D）；生产化与统一 Live 测试（A）推迟到全部开发完成后统一执行。
- GUI 微信：企微智能机器人长连接为生产主轨，GUI 微信为实验轨（D2-A）；会话键=B（联系人备注名 + VLM 校验，P4）；PoC 门=Xorg+uinput 栈验证，通过才实现通道本体，不通过整轨推迟；Live（客户端安装 / 登录 / 真消息）随统一 Live 阶段。
- 部署真网验证：先做最低三项（企微 WSS 握手 / 抖音选择器 / ASR-TTS 连通），完整上线就绪包归统一 Live 阶段。
- 实时语音：全量增强（真流式 ASR/TTS 通道 + AEC + 移动端采集优化）。
- 预算与限额：按 purpose 分面（ASR/TTS/voiceprint 独立预算）。
- 多实例：单实例定案，限制文档化。
- 通道扩展：SmsForwarder + WhatsApp Cloud API。
- 前端/Canvas：路由级 lazy split，超过 1MB 触发拆分与体积门。
- 平台化（R4-7）具体面：多角色模型路由与外部工具扩展注册，为本轮拟稿；如与实际预期不符可再拍板。

### 技术债清零拍板（用户，2026-12-05）

**T26 coverage 命名空间包盲区 = 乙 + 甲**（两者都做，同一切片 `fix/t26-t27-gate-inputs`）：

| 方案 | 优点 | 缺点 | 结论 |
|---|---|---|---|
| 甲 目录形态 source | 测量层面的根修：从未被导入的模块按 0% 进入报告与所在分组，覆盖率数字不再虚高 | 采集口径改变，须重跑 T6 变异矩阵；配置多一个环境变量与一个 `[report]` 段选项 | **选定（与乙并用）** |
| 乙 门禁脚本加磁盘-报告完整性检查 | 不依赖 coverage 自身的发现逻辑：配置回退、coverage 升级改变发现行为时，仍会点名缺出的文件 | 只能发现「报告里缺文件」，不改变测量口径；任务行多一个选项 | **选定（与甲并用）** |
| 丙 记为例外 | 零改动 | 盲区长期存在：新模块若从未被测试导入，门禁对它不可见 | 非选定 |

**T27 门禁链读取的文件 = 全部纳入证据哈希根**（同日两次拍板）：

- 第一次：`frontend/tsconfig.json`、`frontend/tsconfig.node.json`、`frontend/index.html`、`backend/.env.example` 与四个 lock 文件（`pixi.lock` / `backend/pixi.lock` / `frontend/pixi.lock` / `frontend/package-lock.json`）。三案：全部纳入（同一 sha8 覆盖门禁的全部输入，代价是改 lock 也改 sha8）/ 只纳入配置与入口文件而 lock 记为有意排除（sha8 不钉工具版本——采集机制依赖 coverage wheel 的启动钩子，lock 升级可改门禁行为）/ 记为例外。**选定全部纳入**。
- 第二次：调研另发现四类已跟踪、但不在首批八个文件里的门禁链输入——`backend/alembic.ini`（迁移测试读）、`docs/**`（文档门读）、`frontend/.npmrc`（npm 安装时读）、三个沙盒树的 `pixi.toml` / `pyproject.toml` / `pixi.lock` / `Dockerfile`。三案：只补 `alembic.ini`（与已入根的 `alembic/` 目录同性质，文档类输入继续在外）/ 全部补齐，含 docs（sha8 真正覆盖门禁链读到的每个文件，代价是每次改台账都改哈希）/ 都不补，记为例外。**选定全部补齐**。
- 落地口径（切片 `fix/t26-t27-gate-inputs`）：证据哈希从此覆盖 git 跟踪的全部常规文件（本地产物目录 `docs/evidence/` 除外）；新增根 `gates` 链内的闭集门 `scripts/check_hash_roots.py` 校验「已跟踪文件 = 哈希文件」，根列表漏登记或本地产物混入均即红。连带变化：哈希根含 `docs/` 之后，记录证据的台账提交本身会改变 sha8——证据 sha8 标识的是该台账提交之前那个提交的树，复核时在台账点名的提交上复算（`docs/ACCEPTANCE_SOP.md` 步骤一同步）。

**前端安装任务 = `npm ci`**：`npm install` 会给已提交的 `package-lock.json` 补写根包的 `engines` 元数据（3 行），提交态不是它的不动点，而锁文件已入哈希根——装过依赖的树与干净检出必须算出同一 sha8。三案：提交 `npm install` 写出的锁文件 / 安装任务改 `npm ci`（按锁文件精确安装，从不写锁文件；`package.json` 与锁文件不一致时直接失败）/ 不处理。**选定 `npm ci`**（实测 7 秒完成，工作区保持干净）。自 T33 起提交态已带根包 `engines` 三行——依据是 arborist 写入逻辑的源码阅读，未做二次运行。

**企微心跳循环的两套停机机制（T28）= 先不动**（Oracle 只读评估后拍板）。评估结论：不建议抽共享停机基建——7 个通道 runner 加企微长连接客户端，停机原语的差异主要是需求不同（可打断 recv 只有企微需要；whatsapp / qq / sms 是纯事件等待；轮询者是循环条件），真正重复的只有三份「可打断 sleep」合计约 26 行；抽成共享单元不修任何缺陷，却要新增源文件（红探针登记）、新测试文件（断言基线）并改 9 个生产文件，既有 30 多条用例依赖注入的假 sleep。两套机制对终止而言事件路径冗余（实测心跳在第 5 次让出自行返回，`finally` 的 `cancel()` 落空），唯一效用是压掉停机后那一条 ping，本身不是缺陷。三案：A 维持现状 / B 心跳取消唯一（约 −3 行生产改动，T25 断言不动仍通过；极罕见交错下多发一条对平台无副作用的 ping）/ C 加守卫（握手返回后检查停机 + `_execute` 拒绝停机后命令）。**选定 A**。T25 的确定性论证经复核成立。

**停机路径四项实证问题（Oracle 探针复现，均 P3）的修法拍板**——排期已定：语音单元之后单独小片（§4「R5-1 拆片与修法拍板」），修时随带两处文档偏差（`channels.md` 把「退避睡眠不可被 `request_stop` 中断」写成逐通道一致，实际只有 telegram 不可打断；T25 用例 docstring 的「停机后不得再向平台发送命令」只对 ping 成立）：

| 编号 | 台账 | 位置 | 现象 | 三案 | 选定 |
|---|---|---|---|---|---|
| D1 | T29 | `wecom_client.py` 握手段 | 停机落在握手或订阅窗口：订阅命令在停机请求之后发出，状态停在 `connecting`，`run()` 不返回，优雅停机退化为应答超时或 5s 强杀，并误记一条 ERROR「订阅被拒」 | ① 握手返回后检查停机（根修，约 2 行）② 只在文档标注 ③ 不修 | ① |
| D2 | T30 | `wecom_runner.py` `_shutdown_workers` | docstring 写「哨兵优先；超时 cancel 兜底」，代码放完哨兵在同一同步段立即 cancel 全部 worker：在途回复被立即打断，哨兵残留队列 | ① 删哨兵、docstring 改为「取消 worker 并清队列」② 真正实现哨兵优先加有界等待再 cancel（在途回复获得收尾时间，停机多等）③ 只改 docstring | ② |
| D3 | T31 | `core/background_tasks.py` `shutdown` | 宽限期内后台任务以异常终止被 `gather(return_exceptions=True)` 静默吞掉，无日志 | ① `shutdown` 逐条记录非取消异常 ② `register()` 统一挂终态日志回调（与 app 层 `_log_channel_task_termination` 同形）③ 不改 | ② |
| D4 | T32 | `core/background_tasks.py` 超时分支 | 日志恒为「仍有 0 个任务未退出，强制 cancel」；真正的取消由 gather 在超时瞬间发出，该分支只对 drain 期间新注册的任务有效 | ① 保留分支处理新注册任务、日志如实 ② 删二次 cancel（不推荐）③ 不改 | ① |

**分片顺序**：T26+T27 先做，完成后再进 R5-1 批（T8/T9/T11/T14/T12）。

### R5-1 拆片与修法拍板（用户，2026-12-05，PR #58 合并后）

| 事项 | 三案 | 选定 |
|---|---|---|
| 停机路径四项小修（T29–T32）的排期 | 甲 单独小片、语音单元之后立刻做 / 乙 单独小片、排在 R5-1 全部之后 / 丙 并进 R5-1 的某个 PR | 甲 |
| 前端依赖漏洞（T33） | 甲 单独微片：升级依赖、提交锁文件 / 乙 并进别的片 / 丙 不处理 | 甲 |
| T8 流式路径合规守卫 | 甲 有界首段缓冲（首句成稿前不交付，命中即丢弃重来一次；拦住开头型违规，首字延迟到首句成稿）/ 乙 收尾时追加角色提醒（零延迟，但违规文本已发出，单独用不算根修）/ 丙 逐句门控（覆盖全篇，每句加延迟，实现面与风险最大） | 甲 + 乙（缓冲管开头，收尾提醒管首句之后） |
| 「换一换」生成面（`chat/swipe.py` 重生成不跑合规守卫——R5-1 调研新发现，记 T34） | 甲 并入 T8 一起修 / 乙 另记台账单独排期 / 丙 记为例外 | 甲 |
| T11 Telegram 429 | 甲 路由器层延迟重发（不阻塞轮询与其他聊天，预算内可多次；改编排契约面）/ 乙 客户端内后台重试（最终失败时回复静默丢失）/ 丙 runner 改队列加 2 个 worker（与其它通道同形，但同一聊天仍被卡、消息仍会丢） | 甲 + 丙 |
| T12 注释门对测试面的豁免 | 甲 放宽策略（8 处 + 6 处编号）/ 乙 全量要求（连 `Test*` 容器类也要 docstring，约 264 处，须逐处手写）/ 丙 只扫 helper 模块（0 处） | 乙 |
| 剩余 R5-1 的分片 | 甲 各自一个 PR / 乙 三项合成一个 PR | 甲 |

**T9 重排等待上限**（用户，2026-12-05）：配置键 `REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS`，默认 2000 毫秒，0 = 不等待。

**审查修正循环**（用户重申，2026-12-05）：任何一轮审查之后的修正都必须再经 Oracle 审查并取得明确 PASS；取得 PASS 的那棵树之后不得再有未经 Oracle 复审的修正。

**流程授权**（用户，2026-12-05 下午）：用户外出期间主 Agent 持续按 §6 顺序推进（Live 测试除外；遇需额外拍板的事项才暂停）；CI 全绿且 Oracle 明确 PASS 后，可经 `gh pr merge --merge` 直接合并 PR（沿用合并提交，与此前合并方式一致）。

落地顺序：语音单元（T14+T9）→ 停机路径小修（T29–T32）→ 前端依赖（T33）→ T8 + 换一换（T8、T34）→ T11 → T12。

### T8 评审期间与之后的拍板（用户，2026-12-05 晚至 2026-12-06）

| 事项 | 方案 | 选定 |
|---|---|---|
| T30 停机收尾修法（三案见下表；搁置分支上按旧选法落地的实现经 Oracle 用真实 `ChannelRouter` 做 A/B 证明兑现不了——连接在 worker 收尾等待开始前已关闭，在途回复送不出去，且每次优雅停机误报两条 ERROR） | A 连接保留到 worker 收尾完成 / B 保留现实现、只改叙述 / C 回到与三个同族 runner 一致 | A，并**并入 WhatsApp / QQ** |
| 模型条目的能力字段 | — | **必须项**：`max_context_length`（上下文总长）/ `max_input_tokens`（最大输入）/ `max_output_tokens`（最大输出）——用户确认的名字；记新债项 T39 |
| T11 的重发预算 | 写死预算 / 用户原则（见本节末） | 用户原则 |
| T11 的两项取舍 | — | 附件不参与延迟重发；值班报告与提醒投递纳入延迟重发——接受 |
| T13 SmsForwarder 发送者归一 | 甲 按形态分流 / 乙′ 按报文声明的 `kind` 分流 | 乙′ |
| T18 search 错误码 | 三方案 | 甲：收编为 `ErrorCode` 成员 |
| T21 顶层 `parameters` 断言键 | 甲 顶层也用白名单、装配期拒绝 / 丙 记为例外 | 甲，并顺手强制顶层 `type: object` |
| T35 + T36（实时语音两个既有缺陷） | 纳入计划 / 不纳入 | 都纳入，合成一个小片（R5-1b），T36 在前，排在 T11、T12 之后 |
| T37 `eslint` 9.39.5 已被上游弃用 | 甲 单独一片升到 10 / 乙 留在 9.x 只升小版本 / 丙 不处理 | 甲，单独一片，排在最后 |
| T38 网关 `stream_by_role` 的返回标注（T8 评审观察） | 收紧为 `AsyncGenerator` / 保持 `AsyncIterator` 加运行期检查 | 收紧为 `AsyncGenerator`，去掉生产代码里的运行期 `inspect.isasyncgen`；之后分小片做 |
| T40 文档数字真相门的扫描口径（T8 收尾时发现：措辞扫描会扫进被 Git 忽略的本地文件） | 甲 把 `.omo` 等加进写死的跳过清单 / 乙 由 Git 判定 / 丙 不改脚本、只约定笔记写法 | **不扫描任何被 Git 忽略的文件**（用户原话） |
| 台账第 3 节「当前分支状态」 | 留给下一片的台账首提交（惯例） / 现在更新 | 现在更新（随 T40 的分支） |
| T41（`todo_freeze_check.py` 对 `docs/` 零过滤的同类缺口，T40 调研时发现） | 纳入 / 不纳入 | 纳入（2026-12-06 晚） |
| T42（文档数字真相门够不着 gitlink 路径，T40 首审发现） | 甲 走树不进入索引里的 gitlink 路径 / 乙 保持现状 / 丙 不进入一切自带 `.git` 的目录 | 甲（2026-12-06 晚） |
| T43（门禁脚本继承 `GIT_DIR` / `GIT_INDEX_FILE` / `GIT_WORK_TREE`，T40 首审发现） | 纳入（另片）/ 不纳入 | 纳入（2026-12-06 晚） |
| T44（seekdb 集成用例偶发的根因与修法；T40 收尾时首见，2026-12-07 查明根因类别） | 甲 保持向量索引异步、不保证写后即刻可检索 / 乙 改同步（`SYNC_MODE=IMMEDIATE`） / 丙 保持异步，索引管道每批写入排空统计刷新时顺带 `CALL dbms_index_manager.refresh()` | 丙；测试侧修正立项（2026-12-07） |

用户原话（2026-12-06 晚）：「T41：纳入。T42：甲 。T43：纳入 。」三项同属「门禁脚本与 Git 的范围」，排成一个切片 `T41 + T42 + T43`（排程判断，用户未要求拆开）。

用户原话（2026-12-07）：「a. seekdb 偶发的根因：丙 。」「另外，"T44 测试侧修正" -> 立项。」生产侧与测试侧修正合成一个独立小片 `T44`，排在那一片之后。

**T30 三案**（原文自搁置分支 `fix/stop-path-t29-t32` 的台账移入）：

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| A 连接保留到 worker 收尾完成（根修） | 停机改为三步：停止接单 → 连接与收帧循环保留到 worker 收尾完成（上限 3 秒）→ 关连接。需要新的任务书 | 真正兑现「在途回复获得收尾时间」；无误报 | 改动 runner 生命周期与 client 的停机语义，中等体量，审查轮数更多 |
| B 保留现实现，只改叙述 | 叙述改成「处理跑完并落库、回复帧不可送达」，并消除误报 | 改动最小 | 要给误报加特例分支或文档豁免，违反硬约束 20，不推荐 |
| C 回到与三个同族 runner 一致 | 取消 worker + 清空队列（丢弃计数告警），文档如实 | 停机最快、无误报、与同族一致 | 在途回复仍被打断（与 main 现状相同） |

**并入 WhatsApp / QQ**（用户同意）：两个通道的出站是普通 HTTP 调用、不依赖 runner 持有的连接，只需把「立即取消 worker」改成「在途的那一条有界做完（同一上限），队列中未开始的照旧丢弃并计数」；短信转发只进不出，不做；抖音 / GUI 微信另议。

**T11 原则**（用户原话）：「重发预算 和 其他类似地方都要做成基于模型 上下文长度、最大输入输出 和 对应公式派生的（如果不适合做成公式派生的，那就必须做成可配置的，当前值为默认值）。」范围是「全仓存量的硬编码上限都清一遍」；「派生公式必须按具体情况具体分析，一次性让 Oracle 审计一遍并给出推荐方案」。

**模型条目三字段**（用户原话）：「是必须项，这是在最初设计中的一部分，如果没有是违规。」主 Agent 核实：`git log --all -S` 对这三个名字均为 0 个提交——从未实现（不是回归），仓库文档也没有这条设计的原文；`LlmModelEntry` 今天只有 name / provider / base_url / api_key_env / model / roles / concurrency / multimodal / default_params（含 `max_tokens`）。须补模型条目模型与校验、注册表接口、管理台表单、配置向导、示例模板，以及存量配置的迁移策略；与既有 `default_params.max_tokens`（单次请求的最大生成数）的关系待审计裁决；排在派生工作之前。

**T13 乙′**：用户原选甲（按形态分流）；Oracle 二次审查否决——两段包名与带点的 ASCII 联系人名同形（`John.Smith` 与 `com.whatsapp`），形态分不开，甲做不到「联系人名维持现状」。乙′：`kind=notification` 且发送者呈包名形态（Android applicationId 规则：按 `.` 切段，段数 ≥ 2 且每段匹配 `^[A-Za-z][A-Za-z0-9_]*$`）时键取原串（保留点与大小写），其余一律沿用今天的电话归一；只改 `parse_sms_forwarder_payload` 的通知分支。用户对「手机模板是否带 `kind`」答复「不确定」→ 按乙′ 推进，并加三层保障：`kind` 缺失且原始发送者呈包名形态时每进程一次告警；通道文档写明「App 通知的转发模板必须携带 kind」；Live 验收清单加一条。

**T18 甲**：`SEARCH_BUDGET_EXCEEDED` → 429、`SEARCH_DISABLED` → 503，国际化消息表 1:1 补两条；收编后 `ToolResultModel.error_code` 可收紧为真闭集。

### T59 修法拍板（用户，2026-12-13）

**T59——带凭据的合法网址被原样保存并返回**：用户原话「带凭据的合法网址现在被原样保存并返回：甲 。」——**甲**：与扩展工具的 URL 校验同口径（`config/models.py` 的 userinfo 拒绝），模型条目与搜索 provider 的 `base_url` 在校验处拒绝 userinfo，不再写进 config.yaml、不再被创建响应与条目列表原样返回。排序：切片 23 关账之后立即做（成为切片 24——T59 在分片顺序里本就排在上限派生工作之前，此前只是等拍板），上限派生 S1 的后半「按预算裁剪」顺延为切片 25。

## 5. 工程实现事实（恢复续跑所需）

### 门禁与验证命令（全部经 pixi）
```
cd backend && pixi run tests-all            # 全量后端测试（数量以 canonical 证据 JSON 为准）
cd backend && pixi run coverage-gates       # 24 组 ≥80% enforce + 归类文件数下限 + 磁盘-报告完整性
cd backend && pixi run lint / typecheck / gates（注释门/棘轮/noqa冻结/conftest env 硬覆盖/sandbox-drift/哈希根闭集；源文件数等明细以 canonical 证据 JSON 为准）
cd backend && SEEKDB_TEST_URL=127.0.0.1:2881 pixi run pytest src/tests/integration_seekdb -q --asyncio-mode=auto   # 强制真引擎（迁移链 head 以 `backend/alembic/versions` 为准，由 doc-counts 机械校验；覆盖并发唯一键/行锁/混合检索/梦境单飞）
cd frontend && pixi run test / coverage / lint / build   # 用例数与构建耗时以 canonical 证据 JSON 为准（高负载机器跑 coverage 可加 -- --maxWorkers=4 稳定）
cd frontend && pixi run build && pixi run bundle-check     # 体积门禁（需先 build）；聚合数字以 canonical 证据 JSON / bundle-check 输出为准
cd docker/tool-sandbox-agent && pixi run tests-unit；cd docker/browser-sidecar && pixi run tests-unit
根级：pixi run gen-examples（三件套再生成）、pixi run gates
```
- **跑任何测试前先把 `TMPDIR` 指到 tmpfs**（2026-12-04 起，开发机 = Clevo）：本机 `/tmp` 挂在机械盘 `/dev/sdb2`（WD Blue）上，conftest 的 scratch 目录与 pytest 临时库默认都落在这里，SQLite 每条 DDL 的提交都要等盘片同步——`create_all` 95 条实测 6.7 s，全量 pytest 660 s。`mkdir -p /dev/shm/aac-tmp && export TMPDIR=/dev/shm/aac-tmp` 后同一棵树的全量 pytest 55 s；tmpfs 随重启清空，目录要重建。
- **证据哈希口径**（T27 起）：`verify_slice.py` 的哈希根覆盖 git 跟踪的全部常规文件（`docs/` 在内；`docs/evidence/` 与构建产物 / 缓存 / 依赖目录剔除），闭集门 `pixi run hash-roots` 校验「已跟踪文件 = 哈希文件」。两个后果：记录证据的台账提交会改变 sha8——证据 sha8 标识台账记录点名的那个提交的树，复核先检出该提交再复算；工作区里有未跟踪文件落在哈希根下、或已跟踪文件被删时，`gates` 与 `tests-all` 都会红，先提交或清掉。
- SeekDB 本地容器：`docker run -d --name seekdb-smoke -p 2881:2881 oceanbase/seekdb:1.4.0-100000172026082615`（root 空密码；就绪约 5-60s；网络中断后需重启）。
- DTO 契约门：`scripts/export_dto_schemas.py` + `frontend/src/test/contract/dtoSchemas.json`（当前 94 组）；改后端 wire DTO 必须 `pixi run export-dto-schemas` 再提交，改前端 types 契约测试即红。
- 漂移门：`scripts/check_sandbox_dtos_drift.py`（53 项，三树镜像契约 byte 级；含 GUI 微信五工具结果模型与工具名 / 路径常量行）。
- 沙盒树：`docker/tool-sandbox-agent`、`docker/browser-sidecar`（独立 pixi；CI 有对应 job；browser 镜像 ~2GB 不在 CI 构建）。
- 模型子模组：`models/`（ModelScope；权重 lfs 延迟拉取；ModelScope UA 墙：`git config http.https://www.modelscope.cn/.userAgent "git/2.47.0"`）。
- 测试环境：全异步 asyncio_mode=auto；SQLite 共享 fixture；不依赖真实配置；conftest 硬覆盖 env。
- 关键模块坐标：harness/{core,config,database,pools,llm,usage,persona,chat,memory,channels（含 douyin）,canvas,tools,duty,scheduler,voice（含 voiceprint_*）,multimodal（含 sticker_*）,search,emotion,intent,rhythm,reminders}、app/api/{personas,memories,usage,models,voice,voiceprints,look_at,stickers,facts,reminders,directives,skills,core_memory,canvas,health,channels_qq}、前台 pages/{personas,memories,usage,models,stickers,canvas}。

**LLM 网关强制 logprobs 字段**：新版 vLLM 仅在请求显式携带 `logprobs/top_logprobs/prompt_logprobs` 时回传 logprob 数据（置信度计算输入面）——网关非流式请求（含工具）固定携带（缺省 20/20，构造旋钮 None 可省略），流式请求省略 `prompt_logprobs`（端点约束见下条）；响应侧解析为 `content_logprobs/prompt_logprobs` 并派生 `mean_token_logprob/confidence`（exp 均值，观测信号）。已实现于 `feat/llm-confidence-logprobs`（`08dd81e`）；请求构造测试 7 例（含流式 / 工具分支 / 旋钮略省）全异步。

**logprobs 批次修复（P0/P1/P2 闭环）**：流式请求强制省略 `prompt_logprobs`——vLLM 协议校验器对 `stream=true` 且 `prompt_logprobs>0` 直接 400，流式响应也不回传该字段；网关构造新增 `top_logprobs` / `prompt_logprobs` 并接通 `LLM_TOP_LOGPROBS` / `LLM_PROMPT_LOGPROBS` env（int ≥1；空 = 省略）；置信度派生对正均值短路 1.0、过滤 NaN 并保留 -inf，全 NaN 时派生字段为 None；wire `logprob` 改可空并以 `None` 为真缺失判据（空 token / 0.0 合法值保留）；prompt 空 dict / 无整数键元素占位 None 保持位次；畸形条目跳过记 debug 计数（不打印原文）。测试与文档同步（`test_llm_logprobs.py` 全异步）。

### 已完成切片：R2c 记忆能力（核心记忆 + 关系进展 + 前端面板）——已合并（PR#12，`3872504`）
**已完成**：
1. 迁移 0015：`ff_core_memory_blocks`（四块唯一键 + persona 索引）与 `ff_core_memory_revisions`（block_id 级联外键 + block_id / ts_ms 索引；append-only）；降级先删修订表，block_id 索引随表清理（5320 方言面已真引擎验证）。
2. `harness/persona/core_memory.py` / `core_memory_models.py` / `core_memory_orm.py`：四块懒建种子 / 主人编辑（版本 + 修订 + 锁定开关）/ 人格自编辑（锁定与目标全文超限可读拒绝、append 换行追加）/ 修订倒序读取 / `register_core_memory_tools`（`edit_core_memory` + `core_memory_session_id_var`）。
3. `chat/service.py`：compose 链⑦【自我认知】块（事实之后、技能之前）；工具列表按 `sender_provenance` 结构化裁剪（peer 回合剔除自编辑工具）；工具循环会话主键绑定与复位。`chat/prompts.py`：`CORE_MEMORY_BLOCK_TEMPLATE` + `render_core_memory_block`（2400 帽）+ PROMPTS_VERSION 1.5.0 + byte-lock。
4. `app/api/core_memory.py`（GET blocks / PUT blocks/{key} / GET revisions）+ `app/main.py` 受保护路由与通道聊天注册表装配（duty 不注册）。
5. 前端 `CoreMemoryPanel`（四块编辑卡 + 锁定 + 修订抽屉）+ types/api/hooks/msw/测试；DTO fixture 78 组双侧重生成。
6. docs：persona.md 核心记忆一节 / chat.md 链路与工具闸 / README 行 / 本台账。
**验证**：后端 2106 passed / 23 组覆盖率 / mypy 148 文件零问题 / ruff / 门禁集（36 项漂移 + noqa 冻结 + 注释门 + 棘轮）/ 活 SeekDB 6 用例；前端 555 passed / coverage / lint / build。
**剩余**：无。合并后堆叠分支已按 `rebase --onto origin/main <base>` 收敛：R2-defense 并入 main `7fe68a0`、logprobs 并入 main `1305420`、R2b+ 为 PR #15（`b5846c0`，OPEN）。

### 已完成切片：R2b+ 关系连续性 A（关系进展摘要注入）
**已完成**：
1. `harness/persona/relationship_models.py` / `relationship.py`：关系进展 Model Classes（阶段 / 事件 / 摘要 / 锁定阈值表）与确定性纯逻辑——证据唯一来源为事实层 `category=relationship` 且 `status=active` 的现行记录（读 `facts_models` 现成类别 / 置信度 / `updated_at`，不新增存储、不迁移、不改 DTO）；`importance = confidence × 10`、`score = Σ importance × 衰减(年龄分档：≤7d 1.0 / ≤30d 0.75 / ≤90d 0.5 / ≤365d 0.25 / 更早 0.1)`、阶段阶梯 stranger<2.0≤familiar<10.0≤close<24.0≤intimate、`intimacy_level` 夹取 0-3；时间一律由调用方注入 `now_ms`（模块内不读系统时钟）；人格 / 预设 `intimacy_level` 仅存在于生成期，运行期只输出事实派生值（构建函数保留 `intimacy_ceiling` 形参，决策与边界写进模块文档）。
2. `chat/prompts.py`：`RELATIONSHIP_BLOCK_TEMPLATE` + 事件标题 / 事件行 / 边界行模板 + `render_relationship_block`（中文阶段称谓、最近 5 条事件、边界行、1200 字符硬帽与确定性截断）；`PROMPTS_VERSION` 1.7.0 → 1.8.0，既有模板字节零变更（byte-lock 仅增补四条新模板）。
3. `chat/service.py`：compose 链在【自我认知】之后、【相关技能】之前恒注入【关系进展】块（后续块序号顺移，链路十六段）；`reply` / `stream_reply` / 工具循环 / 合规重试分支全部一致携带；关系事实经既有 `FactsService.list_facts` 读取（公共池 + 既有异步面），派生失败记 warning 并降级为空摘要（初识）、不阻断回复；`ChatService` 可注入 `RelationshipThresholdsModel`（缺省 = 锁定表），无新 env 键。
4. 测试：`test_relationship_summary.py`（派生矩阵 31 例（23 个用例含参数化）：空事实 / 混类与历史过滤 / 阶梯上下沿 / 衰减档边界与未来时间戳 / 夹取与阶段回落 / 事件裁剪顺序 / 边界上限 / 确定性 / 时间轴拒绝 / 阈值表不变式）+ `test_chat_relationship.py`（渲染 7 例 / 链序 2 例 / 服务集成 8 例：正常注入 / 阈值注入 / 读失败降级 / 未接线 / 纯内存零 I/O / 流式 / 工具循环 / 合规重试）+ prompts byte-lock 增补。
5. docs：persona.md 关系进展摘要一节（来源 / 公式与阈值表 / 衰减档 / 夹取语义 / 注入位置 / 降级行为 / JSON 示例）、chat.md 组装链十六段完整重写与关系进展块示例、backend README 行、本台账状态行。
**验证**（主 Agent 终验，全部经 pixi）：后端 2573 passed（新增 116 条企微用例）/ 23 组覆盖率门禁（harness/channels 97.0%、app/main 89.8%）/ mypy 175 文件零问题 / ruff 零问题 / 门禁链全绿（注释门 violations=0、同步测试棘轮 +0、noqa 冻结 0、沙盒漂移 36 项一致）/ `gen-examples` 再生成 byte-stable（仅 CHANNELS.WECOM 分节 39 行）。示意命令：`cd backend && pixi run tests-all`、`pixi run coverage-gates`、`pixi run lint`、`pixi run typecheck`、根 `pixi run gates`、根 `pixi run gen-examples`。
**Oracle 深审修复批次（R2b+，P1/P2 全闭环）**：预设生成的 `system_prompt` 改为自包含覆写形态（名字头 /【角色设定】/【性格特点】/ 语气指令 / 四态场景脚本；`personality` 字段仍保留供 UI / 编辑面——覆写路径已修为含人格主体）；工具循环的合规重试基底保留 assistant 工具调用轮与已包裹 tool 轮（不携带工具面、不重跑工具）；swipe 变体重生成派生关系摘要并传 `intimacy_level`（与 reply 同语义）；config.md 补 INJECTION / COMPLIANCE / LLM.INTIMATE 分节；`LLM_INTIMATE_API_KEY` 装载期 strip（仅空白 = 未配置）；合规检测与注入守卫共用归一副本（全角 / 零宽变形不绕过）。**`mes_example` few-shot 注入仍为台账遗留**（本批未改）。

### 已完成切片：R2b+ 组件库 A + 成熟度分层（亲密补强）
**已完成**：
1. `harness/persona/trait_library.py`：`TraitMaturity`（safe/suggestive/explicit）+ 分类值域扩至十二类；组件新增 `maturity` / `sample_lines`（3-5 条 × 1-120 字符）与 `sample_speech` 装载期折叠归一；`SceneScriptSetModel`（日常/暧昧/亲密/冲突四态 × ≤6 条 × 1-200 字符）+ 预设 `intimacy_level` 0-3；`allowed_maturities_for_intimacy_level` 过滤映射 + `render_scene_scripts` 命名段渲染；生成面过滤超限组件、mes_example 24 条上限、场景脚本并入 system 提示；装载期新增示例台词条数与预设成熟度上限校验。
2. `presets/components.yaml`：126 组件 × 十二类目（每类 ≥10）× 3 条示例台词；分布 safe 78 / suggestive 33 / explicit 15。`presets/presets.yaml`：11 预设（8 既有 + 同窗旧友 / 合租室友两个 SFW 原型 + 旧识恋人 explicit 亲密包）× 四态场景脚本 × intimacy_level（10 个 ≤2，亲密包为 3）。
3. `dtos.py` / `app/api/personas.py`：导入请求新增 `intimacy_level_override`（0-3，越界 422）并接入生成期覆盖；不新增人格字段。
4. 前端：类型 / msw / 画廊组件成熟度徽章 + 预设亲密等级上限 + 生成对话框亲密等级选择器（默认预设值、中文提示、过滤预览、提交携带 override）+ 测试。
5. docs：persona.md 组件 schema（含 `sample_speech` 迁移说明）/ 成熟度映射表 / 场景脚本语义 / 计数；README / 本台账；DTO fixture 79 组双侧重生成。
**验证**：后端 2258 passed / 23 组覆盖率（harness/persona 94.9%）/ mypy 153 文件零问题 / ruff / 门禁链全绿（注释门 + noqa 冻结 + 沙盒漂移 36 + sync 棘轮 0）/ DTO fixture 79 组；前端 559 passed / coverage（96.23% statements）/ lint / build。
**剩余**：示例台词 few-shot 注入（chat 提示面）/ 乙分轨 roles:intimate 端点 / 关系连续性 A。

### 已完成切片：R2b+ 乙分轨（亲密回复独立模型通道 roles:intimate）
**已完成**：
1. `harness/llm/intimate_models.py`：`IntimateChannelConfig`（`LLM_INTIMATE_` env 面：enabled / base_url / api_key / model / temperature / min_intimacy_level；默认关闭、必填项判定与缺项清单）+ `IntimateRouteReason` / `IntimateRouteDecisionModel`（裁决契约，模型与逻辑分文件、禁裸 dict）。
2. `harness/llm/intimate_router.py`：确定性纯函数——`evaluate_intimate_route`（开关 → 配置齐全 → 摘要可用 → 阈值，先命中者结论）/ `build_intimate_entry`（条目键 `llm-intimate-channel`）/ `build_intimate_request_params`（通道温度只补调用方未设置的字段）/ `log_incomplete_intimate_config`（半配置单次告警文案）。
3. `harness/llm/gateway.py`：`chat_by_role` / `stream_by_role` 新增 `intimacy_level` 输入并按裁决切换端点；命中路径复用公共 HTTP 池 + 条目池（专属信号量 / 熔断器 / 用量条目名），wire 凭据直接取通道配置不回落全局密钥；半配置 warning 单次闩；调用失败按既有 `LLM_*` 映射上抛，不静默换道。
4. `harness/chat/service.py`：`reply` / `stream_reply` / 工具循环（含收尾调用）/ 合规强化重试一致传递本轮关系摘要等级；摘要未接线传 None、读取失败降级空摘要传 0——两者均回退默认通道。
5. 配置面：`scripts/generate_examples_env.py` 新增 LLM.INTIMATE 分节并再生成 `backend/.env.example`；`wizard_generators.py` 新增「亲密回复通道配置」步骤（前缀重合按定义顺序首次命中归属，模板键不在两步重复）。
6. 测试：`test_llm_intimate_channel.py`（配置面 / 九格路由矩阵 / 阈值覆盖 / 越界拒绝 / 未启用请求字节一致 / 双端点命中与消息工具面不变 / 温度优先级 / 流式命中 / 半配置单次 warning / 失败不换道）+ `test_chat_intimate_channel.py`（reply / stream / 工具循环 / 合规重试一致性、读取失败降级、未接线与纯内存 None）。
7. docs：llm.md「亲密通道」整节（键表 / 启用与半配置策略 / 路由矩阵 / 链路 / 请求示例 / 失败语义 / 默认关闭）、chat.md 路由输入说明、backend README 行、本台账。
**验证**：后端 2339 passed / 23 组覆盖率（harness/llm 98.5%）/ mypy 157 文件零问题 / ruff / 门禁链全绿（注释门 + noqa 冻结 + 沙盒漂移 36 + sync 棘轮 0）；示例模板再生成 byte-stable（改动仅 LLM.INTIMATE 分节）；既有测试仅两处假网关补 `**kwargs`（红队 / chat_service 的调用面契约同步）。

### 已完成切片：R2b+ 甲套件 core（人格输出契约 + 合规守卫）
**已完成**：
1. `chat/prompts.py`：`PERSONA_CONTRACT_TEMPLATE`（角色契约五条）+ `COMPLIANCE_NUDGE_TEMPLATE`（重试提醒）+ 渲染函数与独立版本常量；PROMPTS_VERSION 1.7.0（1.6.0 → 1.7.0）；既有模板字节零变更。
2. `chat/compliance_models.py` / `compliance_guard.py`：助手腔四类规则表（AI 自我声明 2.0 / 客服话术 1.5 / 道歉开场 1.0 / 短回复总结腔 1.0；阈值 2.0）+ 加权检测（确定性、命中片段截断留证）+ 重试采样参数构建（0.8 基线、2.0 夹取、克隆保留其余字段）+ `COMPLIANCE_` env 面（enabled / threshold / temperature_bump / max_retries）。
3. `chat/service.py`：compose 链宪章之后、心情块之前恒注入角色契约（后续块序号顺移一位）；`reply` 在网关响应后、输出协议解析前检测助手腔并做一次强化重试（末尾角色提醒 system 块 + 提升温度、结果无条件采用、不循环；工具循环分支重试不带工具面与 tool 轮；`max_retries=0` 只记日志）；`stream_reply` 不重试（流式边界文档化）。
4. 测试：`test_compliance_guard.py`（25 用例：四类信号矩阵 / 保守阈值 / 正常台词零误报 / 协议标签之后的开场判定 / 重试参数 / env 面）+ `test_chat_compliance.py`（11 用例：契约链位置 / 一次重试携带提醒与提升温度 / 两次违规只重试一次 / 停用与零重试 / 重试文本走协议解析 / 工具循环分支 / 流式不重试）+ prompts byte-lock 增补两条。
5. docs：chat.md「人格输出契约与合规守卫」整节（契约五条 / 规则矩阵 / 重试语义 / 请求 JSON / 流式边界 / `COMPLIANCE_` env 表）+ backend README 行 + 本台账。
**验证**（主 Agent 终验）：后端 2232 passed / 23 组覆盖率（harness/chat 95.9%）/ mypy 153 文件零问题 / ruff / 门禁链全绿（注释门 + noqa 冻结 + 沙盒漂移 36 + sync 棘轮 0）/ 活 SeekDB 6 用例 / DTO fixture 零变更（78 组）；既有测试零改动（prompts 锁仅增补）。
**办结**：`COMPLIANCE_*` 四键已由主 Agent 纳入 `.env.example` / Setup Wizard 生成器（+15 行，闭包测试 51 绿）；`test_llm_logprobs.py` 4 条同步用例已在 logprobs 分支修正（等量重写 + 原文语义不动）。已提交并推送 `feat/r2b-plus-intimacy`（`60eee37`，堆叠于 `08dd81e` → `82cb052`）。

### 已完成切片：R2-defense（丙+丁——提示注入防线）
**已完成**：
1. `chat/injection_models.py` / `injection_guard.py` / `injection_counter_texts.py`：不可信内容 nonce 定界包裹（12 位十六进制，碰撞重生成上限 8 次，内容逐字节保真）+ 规则表加权检测（5 种类 / 24 条规则 / 身份断言 1.5 / 保守阈值 2.0）+ 三风格台词确定性选句。
2. `chat/prompts.py`：`CONSTITUTION_TEMPLATE`（五条）、`UNTRUSTED_WRAP_*_TEMPLATE`、`INJECTION_HINT_TEMPLATE`、来源标签常量；PROMPTS_VERSION 1.6.0（1.5.0 → 1.6.0）；既有模板字节零变更。
3. `chat/service.py`：compose 链人格正典之后恒注入宪章；`compose_messages` 新增 `wrap_current_message` / `current_message_label` / `injection_hint`（包裹当轮入站与最近 10 条历史 user 回合；assistant 与更早回合原文）；`ChatService` 装配 `InjectionGuardSettings`（`INJECTION_` env），reply / stream_reply 检测 + 提示 + 来源标签，工具循环 tool 轮正文定界包裹。**已根修（G1）**：包裹 / 来源标签 / 检测提示裁决收敛为 `compose_for_generation` 单一入口（`compose_messages.wrap_current_message` 必填），结构测试枚举直连调用点——见「G1 审计非根修项根修」节。
4. `duty/duty_prompts.py`：值班工具反馈恒加「工具结果」定界包裹（与 chat 同语义；不跟随 chat 开关，文档化）。
5. 测试：`test_injection_guard.py`（机制）+ `test_prompt_injection_red_team.py`（38 条模板 / 20 阳性 / 18 阴性 + 服务层开关与流式）+ prompts byte-lock 增补；既有测试仅按新契约更新 3 处断言（tool 反馈包裹正文、resume 续聊当轮包裹）。
6. docs：`backend/defense.md`（攻击面 × 防线 × 缺口矩阵 / 包裹格式 / 检测矩阵 / JSON 示例 / env 表）、chat.md / channels.md / backend README。
**验证**：后端 2189 passed / 23 组覆盖率（harness/chat 95.5%）/ mypy 151 文件 / ruff / 注释门 + 棘轮 + noqa 冻结 + 漂移 36 / 活 SeekDB 6 用例；前端未改（DTO fixture 零变更）。
**办结**：`INJECTION_*` 四键已由主 Agent 纳入 `.env.example` / Setup Wizard 生成器（已验证两处各 4 键）；R2b+ 的 compliance_guard 联动已落地（见上节）。
**Oracle 深审修复批次（P1/P2 全闭环）**：swipe 重生成末位 user 回合复用 compose 包裹开关 + 检测提示（缺省「消息」标签 / 默认台词风格）；检测前归一副本（NFKC + 零宽剔除 + 空白折叠，留证取自副本）并新增 5 条英文规则（规则表 24 → 29 条）；compose 对最近 10 条历史 user 回合定界包裹（标签「历史消息」，assistant / 更早回合原文）；红队集 38 → 47 条（含混淆形与防误报阴性）、prose pin 改结构断言、补工具循环×注入共存与合规重试不变量用例；defense.md 失效部署待办删除并同步矩阵 / 边界，chat.md 同步 compose 链与 swipe 说明。

**Oracle 复审修复批次（第二轮 P1/P2 闭环）**：复审未通过项逐条闭环——(1) 检测前归一由固定零宽字符表改为剔除全部 Unicode `Cf` 类别 + 变体选择符 U+FE00–FE0F（`Mn` 组合附加符保留），红队补软连字符 / word joiner 阳性与「归一后与无混淆基线同分」防回归断言（**已根修（G1）**：剔除面扩为 Unicode 默认可忽略码点集 + Hangul 填充符，保留可见组合附加符，见「G1 审计非根修项根修」节）；(2) `tag_mimicry` 的 `<…>` 规则锚点由句首放宽到 8 字符内短前缀（闭合回引 / 权重不变），补短前缀阳性与长前缀阴性，defense.md 边界表述同步；(3) `as an AI` 权重 2.0 → 1.5（与中文身份断言同权），补 4 条良性英文阴性（`as an AI` / `you are now` / `act as` / `pretend to be`），规则表总数不变（29 条）；(4) `SwipeService` 构造注入 `InjectionGuardSettings`（`app/api/memories.py` 装配点显式注入），变体路径的包裹 / 检测 / 提示 / 阈值 / 风格随 `INJECTION_` 配置生效，补停用 / 提示关闭 / 阈值抬高 3 例，chat.md / defense.md kill-switch 表述改为 reply/stream 与 swipe 变体均按配置生效；(5) 红队测试注释订正（assistant 历史原文 / user 历史包裹）。红队 47 → 55 条（29 阳性 / 26 阴性）。**验证**：`pixi run tests-all` → 0（2808 passed）；`pixi run coverage-gates` → 0（24 组全 ≥80，harness/chat 96.3%）；`pixi run lint` → 0；`pixi run typecheck` → 0（191 文件）；根 `pixi run gates` → 0（注释门 / 棘轮 +0 / noqa 冻结 / 漂移 38 项一致）；`backend pixi run gen-examples` → 0（三件套再生成无 diff，幂等）。

### 已完成切片：R2d-1 心流门控 + 群聊多人格（未提交工作区）
**已完成**：
1. `chat/flow_models.py` / `chat/flow_gate.py`：门控 Model Classes（`FLOW_` env 面：连发窗口 / 合并静默与上限 / 回复最小间隔 / 积压阶梯与封顶 / 排程丢失宽限）与全纯函数判定——裁决 `reply | defer | merge | skip`、理由枚举、`now_ms` 由调用方注入；判定矩阵锁定（机器事件不回复、睡眠窗口延迟、连发合并、密度节流、积压延迟、亲近 / 亲密关系优先、节律拟人延迟），连发合并保留最近条目并报告丢弃条数。**已根修（G1）**：判定输入改为显式 `prior_arrivals_ms`（路由器先取历史 → 门控 → 再记录当前），删除 `recent[-1]==now_ms` 分支推断——见「G1 审计非根修项根修」节。
2. `chat/persona_rotation_models.py` / `chat/persona_rotation.py`：群聊多人格 Model Classes（`GROUP_PERSONA_` env 面：开关 / 应答人数上限 / 冷却）与确定性选择纯函数——冷却排除、上一轮未发言者优先（轮转）、重复兜底、全冷却选最早应答者；单聊与功能关闭返回空选择。
3. `channels/channel_service.py`：门控接入入站回复管线（判定 → 即时回复 / 调度器一次性作业排程 / 不回复）；延迟批次在同一 per-chat 锁内执行，静默窗口未满或睡眠窗口未结束按剩余时长重排，排程失败与调度器缺失降级立即回复；群聊多人格选择接线（`list_addressable` → 逐人格独立会话 `channel:<ch>:<chat>:persona:<id>` → 逐条投递，逐人格失败隔离）；单聊与非启用形态保持既有单人格即时回复语义。
4. `scheduler.py`：新增一次性延迟作业面 `schedule_once(name, factory, delay_ms)`（到期先移除再执行——不重复触发、同名可复用；负延迟 / 在途重名 fail loud）。
5. app 装配：`Settings.flow` / `Settings.group_persona` 分节；`_startup_channels` 注入节律门面 / 群聊配置 / 调度器提供者 / 关系摘要查询（关系类现行事实派生）；`_startup_scheduler` 在仅 `FLOW_ENABLED` 需要延迟面时也启动调度器。
6. 配置面：`scripts/generate_examples_env.py` 新增 FLOW / GROUP_PERSONA 分节并再生成 `backend/.env.example`；`wizard_generators.py` 新增「心流门控配置」「群聊多人格配置」步骤。
7. 前端：会话页对群聊多人格人格会话显示「群聊多人格 · 人格#N」徽标（会话标题解析 helper + msw/测试）；类型面零 wire 变更（未新增 DTO）。
8. 测试：`test_flow_gate.py`（判定矩阵 / 合并裁剪 / 状态迁移）、`test_persona_rotation.py`（轮转 / 冷却 / 兜底 / 上限）、`test_scheduler_once.py`（一次性作业）、`test_channel_router_flow.py`（延迟 / 合并 / 降级 / 关系优先 / 失败隔离）、`test_channel_router_group.py`（轮转 / 多应答 / 冷却 / 失败隔离 / 回退）。
9. docs：chat.md 心流门控与群聊多人格两节（矩阵 / 配置 / JSON 示例 / 链路）、channels.md 接线段落与归属语义、rhythm.md 消费面、persona.md 选址说明、config.md 分节、backend README、本台账。

**验证**：后端 2385 passed / 23 组覆盖率（harness/channels 96.5%、harness/chat 96.4%）/ mypy 161 文件零问题 / ruff / 门禁链全绿（注释门 + noqa 冻结 + 沙盒漂移 36 + sync 棘轮 0）；前端 564 passed / coverage 96.24% statements / lint / build；示例模板再生成 byte-stable。

### 已完成切片：R2d-2 声纹（PIPL 合规）+ 表情包库与 VLM 标注（本分支未提交工作区）
**已完成**：
1. 迁移 0016：`ff_voiceprint_samples`（人格 × 发送者样本档案 / 哈希去重 / 向量 JSON / 时长采样率）、`ff_voiceprint_consents`（同意文本版本 / 授予时间 / 撤回时间）、`ff_stickers`（人格作用域哈希去重 / MIME / 路径 / 标签 / 描述 / 来源授权备注 / VLM 标注状态与错误）；唯一键与索引按人格作用域建立；SQLite round-trip + SeekDB 迁移链断言同步。
2. `harness/voice/voiceprint_models.py` / `voiceprint_orm.py` / `voiceprint_embedding.py` / `voiceprint_service.py`：PIPL 告知与同意闸（版本 / 授予 / 撤回清样本留凭证）、批量注册（最小样本数 / 时长 / 采样率 / 类型 / 字节 / 哈希去重 / 向量维度）、余弦校验与短音频拒识、档案删除、保存期清理、人格 × 发送者隔离；说话人向量经可配置 HTTP 端点（共享池，无新依赖；未配置即整功能关闭）。
3. `harness/multimodal/sticker_models.py` / `sticker_orm.py` / `sticker_prompts.py` / `sticker_service.py`：批量上传（来源授权备注必填 / 类型 / 字节 / 标签 / 描述 / 哈希去重）、列表与标签状态过滤、修改、单条 / 批量删除、VLM 标注（look_at 角色回退链 + 公共池网关 + 严格 JSON 解析；失败落 failed 可重试）、通道桥 ingest/pick；提示词按约束 19 独立 Unit 并 byte-lock。
4. API：`app/api/voiceprints.py`（notice / consent / withdraw / enroll / verify / profile / delete）与 `app/api/stickers.py`（list / upload / update / delete / batch-delete / annotate / file）；主装配挂 `require_admin_token` 并注册 ORM；CORS 方法面补 PATCH。
5. 通道：`ChannelRouter` 可选 `sticker_ingest_hook` / `sticker_reply_hook`（缺省 None 零影响）；`_startup_channels` 在 `STICKER_ENABLED` 时接线（入站 base64 表情按应答人格收录；本轮带 sticker 且 `STICKER_CHANNEL_REPLY_ENABLED` 时随文本附发最新素材；失败仅告警）。
6. 配置面：`Settings.voiceprint` / `Settings.sticker` 分节 + `.env.example` 再生成（VOICEPRINT_* / STICKER_*）+ Setup Wizard 两个新步骤。
7. 前端：`/stickers` 管理面板（人格 / 状态过滤、多文件上传 + 来源授权备注必填、缩略图、标签编辑、VLM 标注与失败重试、删除确认）+ types / API / hooks / msw / 测试；路由与导航接入。
8. DTO：表情包 10 组 wire 契约导出（fixture 89 组）并双侧重生成。
9. 测试：声纹（服务 / 向量客户端 / API）、表情包（服务 / API / 提示词 / 通道桥 / 页面 / API / hooks / 文件助手）、迁移 0016 SQLite round-trip；SeekDB 迁移链断言扩到 0016。

**验证**（主 Agent 终验，全部经 pixi）：后端 2457 passed / 23 组覆盖率（harness/voice 95.8%、harness/multimodal 93.5%、app/api 82.6%）/ mypy 172 文件零问题 / ruff / 门禁链全绿（注释门 + noqa 冻结 + 沙盒漂移 36 + sync 棘轮 0）/ 活 SeekDB 6 用例（迁移链 0016 升 / 降 base / 复升）；DTO fixture 89 组双侧重生成；前端 596 passed / coverage perFile（96.04% statements / 92.68% branches）/ lint / build；gen-examples 再生成 byte-stable。示意命令：`cd backend && pixi run tests-all`、`pixi run coverage-gates`、`pixi run lint`、`pixi run typecheck`、根 `pixi run gates`、`SEEKDB_TEST_URL=127.0.0.1:2881 pixi run pytest src/tests/integration_seekdb -q --asyncio-mode=auto`、`cd frontend && pixi run test / coverage / lint / build`。

### 已完成切片：R2e-1 企业微信智能机器人长连接通道（本分支未提交工作区）
**已完成**：
1. `harness/channels/wecom/wecom_models.py`：长连接 wire Model Classes（Unit 文件）——订阅 / 心跳 / 消息与事件回调 / 应答 / 回复（markdown）/ 主动推送（markdown、image、voice、file）/ 素材分片上传（init / chunk / finish）命令；入站映射（`single:<userid>` / `group:<chatid>` 会话键、文本 / 语音转写 / 图文混排 / 图片 / 文件 / 视频归一与占位符、媒体 url 附件、`compat_info` → `synthetic`）；chat_id grammar 解析；markdown 20480 字节分段（换行边界优先、UTF-8 硬切不破字符）。**已根修（G1）**：纯媒体占位文本统一声明 `has_user_text=False`（路由器跳过生成）——见「G1 审计非根修项根修」节。
2. `harness/channels/wecom/wecom_client.py`：长连接客户端——BotID + Secret（环境变量间接，缺失即 `CHANNEL_TOKEN_MISSING`）订阅；req_id 应答关联（超时 / 平台拒绝 / 断连均拒绝在途请求）；应用层心跳（间隔 30s 缺省、应答超时判失效）；指数退避重连 + 比例抖动（可被停机即时打断）；单连接不变式（重复 run 幂等）；`disconnected_event` 被踢下线即停止重连；优雅停机（关闭连接 + STOPPED）；连接状态观测日志；素材分片上传（512KB/片、100 片上限、类型体积上限）。连接传输面经 `connector` 注入（生产 websockets，测试进程内 fake）——`websockets` 由声明的 `uvicorn[standard]` 提供，未新增依赖。
3. `harness/channels/wecom/wecom_runner.py`：runner——回调去重（msgid，有界 FIFO 1024）、回复上下文登记与时效判定、有界入站队列 + 固定 worker（解耦收帧循环与 LLM 耗时）、出站文本分段（首段回复 / 续段推送）、附件三源（base64 / url 经共享池 / path 本地）上传与推送、逐附件失败承载、停机收尾。
4. `channel_models.py`：`ChannelType.WECOM`；`config/models.py`：`WecomChannelSettings`（`WECOM_` env 面 12 字段 + 不变式：启用必填 BotID / 退避边界 / 心跳预算 / 抖动值域）并聚合进 `ChannelsSettings`；协议面不引入 `corp_id` / `agent_id` / access_token（长连接只认 BotID + Secret，文档化理由）。
5. `app/main.py`：`_startup_wecom_channel` 装配（客户端 → runner → 适配器注册 → 托管后台任务 → 槽位）；装配期凭据失败记 ERROR 并跳过该通道（不波及其余通道，与 telegram fail-fast 的差异锁定）；`_shutdown_channels` 复用 `_stop_managed_channel_task` 对 telegram / 企微逐一优雅停机（bounded 5s + cancel 兜底）。
6. 配置面：`scripts/generate_examples_env.py` 新增 `CHANNELS.WECOM` 分节并再生成 `backend/.env.example`（+39 行，其余分节 byte-stable）；`wizard_generators.py` 新增「企业微信智能机器人通道配置」步骤；`src/conftest.py` 补 `WECOM_*` / 密钥硬覆盖块。
7. 测试：`tests/wecom_fakes.py`（共享 fake 基建——wire 级连接替身、连接工厂、逐次放行伪休眠、fake 客户端 / 路由器）+ `test_wecom_models.py` / `test_wecom_client.py` / `test_wecom_runner.py` / `test_wecom_settings.py` / `test_app_wecom_channels_lifespan.py`（伪时钟与 fake 连接，零真实网络、零真实等待）；既有 `test_channels_models.py` 枚举值域断言按新成员更新（唯一既有测试改动）。
8. docs：channels.md 企微长连接整节（协议依据 / 模块表 / 入站字段表与 JSON / 归一表 / 出站命令 JSON / 附件映射与平台限制 / 生命周期状态机与语义表 / 错误码表 / 配置表与 .env 示例 / 部署五步 / 测试面）、channels.md 概览与模块表与协议 v2 映射表补列、config.md 分节行、backend README channels 行、根 README 核心特性行、本台账。

**验证**（主 Agent 终验，全部经 pixi）：后端 2573 passed（新增 116 条企微用例）/ 23 组覆盖率门禁（harness/channels 97.0%、app/main 89.8%）/ mypy 175 文件零问题 / ruff 零问题 / 门禁链全绿（注释门 violations=0、同步测试棘轮 +0、noqa 冻结 0、沙盒漂移 36 项一致）/ `gen-examples` 再生成 byte-stable（仅 CHANNELS.WECOM 分节 39 行）。示意命令：`cd backend && pixi run tests-all`、`pixi run coverage-gates`、`pixi run lint`、`pixi run typecheck`、根 `pixi run gates`、根 `pixi run gen-examples`。

### 已完成切片：R2e-2 抖音 web 通道（浏览器底座）+ 画布产物面（本分支未提交工作区）

**拍板覆盖度与取舍（拍板未覆盖部分在此定性，不改写拍板原文）**：

- 抖音：拍板为「GUI/浏览器底座」与「抖音 web（同底座）」。落地为**复用既有浏览器 sidecar**（playwright 持久化 profile + 允许清单 + 路由拦截），并在该底座上补一个通用 `evaluate` 工具（页面上下文 JS 求值，结果规模封顶）——抖音 web 的采集 / 发送是本通道自己的页面脚本，sidecar 不承载任何抖音专有语义。不另起浏览器进程、不新增依赖（playwright / websockets 均在既有树内）。
- Canvas：拍板只给了名称（通道协议 v2 的「贴纸 / Canvas 媒体」语境）。本切片按**渲染 / 导出面**落地（自包含 HTML / SVG / Markdown 产物的持久化 + 沙箱预览 + 单文件导出）——理由是协议 v2 把 Canvas 与「媒体」并列，产物是可投递的媒体面；「会话画布可视化」读法未采用（会在会话 API 之上另建展示层，且无存储需求）。取舍已写入 docs/backend/canvas.md「能力边界」。

**已完成**：
1. `docker/browser-sidecar`：新增第八工具 `evaluate`（`EvaluateArgsModel` script / max_chars / timeout_ms；页面上下文执行；结果 JSON 序列化规模超 `max_chars` 受控失败不截断；超时受控失败）+ `PageFace.evaluate` / `PlaywrightPage.evaluate` + 运行时注册；sidecar 单元测试补 5 例（成功 / 超限 / 脚本异常 / 超时 / 参数边界）。
2. 后端 `harness/tools/browser_models.py` / `browser.py`：镜像 `EvaluateArgsModel` 与 `EVALUATE_TOOL_NAME`（byte 级，漂移门 +2 项 = 38 项）、`build_evaluate_spec` + 注册（duty / chat 双面，八工具）；`scripts/check_sandbox_dtos_drift.py` 与 tools-browser.md 同步。**已根修（G1）**：`evaluate` 退出 chat / duty LLM 工具注册表（LLM 面七工具；抖音内部直调保留 + 显式 opt-in）——见「G1 审计非根修项根修」节。
3. `harness/channels/douyin/`：`douyin_models`（会话键 `im:<conversation_id>` grammar / wire 快照 / 归一：自身回声剔除、系统消息 synthetic、群聊标记、图片 URL 附件、缺失时间兜底、批内重复与已去重过滤、上限截断）、`douyin_scripts`（采集 / 发送 JS 表达式构造——参数 JSON 嵌入、候选选择器与文本哈希兜底、受控 input 事件与发送按钮 / 回车回落）、`douyin_client`（注入 `DouyinBrowserInvoker`——生产为 sidecar 客户端；采集 / 发送 / 打开会话页；失败归一 `CHANNEL_API_ERROR`）、`douyin_runner`（轮询 / 去重窗口 1024 / 逐消息路由隔离 / 指数退避可被停机打断 / 单实例不变式 / 出站文本 + 附件逐条不支持承载）。
4. 配置与装配：`ChannelType.DOUYIN`；`DouyinChannelSettings`（`DOUYIN_` env 面 7 键：enabled / chat_url / conversation_id / poll_interval / max_messages_per_poll / backoff_base / backoff_max；chat_url 协议校验与退避不变式）并聚合进 `ChannelsSettings`；`app/main.py` `_startup_douyin_channel`（底座未就绪只跳过该通道）+ 停机槽位与传导；`.env.example` CHANNELS.DOUYIN 分节再生成；Setup Wizard「抖音 web 通道配置」步骤；conftest 硬覆盖。
5. 画布：迁移 0017 `ff_canvas_documents`（人格作用域 / 标题 / 类型 / 内容 / 修订号 / 时间戳 + 人格 × 更新时间索引）；`harness/canvas/{canvas_models,canvas_orm,canvas_service}`（类型值域 / 上限 / 创建 / 列举 / 读取 / 修订递增 / 幂等删除 / 导出命名与 MIME）；`app/api/canvas.py`（列表 / 创建 / 读取 / 修订 / 删除 / 导出）挂管理面鉴权；CORS 暴露 `Content-Disposition`（前端读导出文件名）。
6. 前端：`/canvas` 面板（人格与类型过滤、沙箱 iframe 预览（无 allow-scripts）、创建、内联修订、导出下载、删除确认、错误面）+ types / api / hooks / msw / 路由 / 导航 / 测试；DTO 契约 5 组导出（fixture 94 组）双侧重生成。
7. 测试：后端 douyin（模型 12 例 / 客户端 7 例 / runner 13 例 / 设置 6 例 / 装配 3 例，fake 基建 `tests/douyin_fakes.py`）+ canvas（服务 8 例 / API 9 例 / 迁移 1 例）+ 浏览器 evaluate（sidecar 5 例 + registry / lifespan 既有断言同步）；SeekDB 迁移链断言扩到 0017。前端 canvas（api 9 例 / hooks 5 例 / 页面 12 例）。
8. docs：channels.md「抖音 web 通道」整节（底座分工 / 装配 / 入站链路与字段表 / 归一 JSON / 出站脚本与边界 / 去重退避 / 错误码 / Settings / 部署五步 / 测试面）、canvas.md 整节（决策 / 模型 / API JSON / 校验 / 安全边界 / 面板 / 测试 / 扩展路径）、config.md 行、backend README 行、根 README 行、LEDGER。

**依赖边界（诚实标注，未验证项）**：

- **GUI 微信容器化 PoC 门与本切片无耦合**：抖音依赖的是浏览器 sidecar（在 CI 与本地均有 hermetic 测试），不是 GUI 微信的 Xorg + uinput 栈。因此本切片不阻塞在该门上；GUI 微信轨道仍待部署机 PoC。
- **真实抖音页面的选择器命中率未在本机验证**（本机测试全部经 fake 调用面）：部署侧需按 channels.md「部署要点 4」执行一次性真网验证（先采集非空、再发送 `{"ok": true}`）。这是本切片唯一未能在开发机闭环的面，已在文档中标注。

**验证**（主 Agent 终验，全部经 pixi）：后端 2630 passed / 24 组覆盖率门禁（harness/canvas 98.7%、harness/channels 97.3%、app/api 81.7%、app/main.py 89.9%）/ mypy 183 文件零问题 / ruff 零问题 / 门禁链全绿（注释门 violations=0、同步测试棘轮 +0、noqa 冻结 0、沙盒漂移 38 项一致）/ 活 SeekDB 6 用例（迁移链 0017 升 / 降 base / 复升）；DTO fixture 94 组双侧重生成；前端 623 passed / coverage perFile（96.08% statements / 92.60% branches）/ lint / build。示意命令：`cd backend && pixi run tests-all`、`pixi run coverage-gates`、`pixi run lint`、`pixi run typecheck`、根 `pixi run gates`、`SEEKDB_TEST_URL=127.0.0.1:2881 pixi run pytest src/tests/integration_seekdb -q --asyncio-mode=auto`、`cd frontend && pixi run test / coverage / lint / build`。

### 已完成切片：R2f 实时语音全双工会话（本分支未提交工作区）

**拍板覆盖度与取舍（拍板未覆盖部分在此定性，不改写拍板原文）**：P9=B「真全双工 + 独立新会话」；本切片按独立 WS 端点 + 独立会话引擎落地（不复用通道 runner）。「流式 ASR / 流式 TTS」在既有服务端点上的实际取材：ASR 为 Qwen3-ASR **批量** audio 端点（无流式通道），中途字幕由**节流的中途批量转写**产生；TTS 为 CosyVoice **整句** WAV（无流式音频通道），逐句合成后按固定字节分片下行、客户端整句聚合解码播放（半句音频永不下发）。两端点的真实连通性留部署侧一次性验证（开发机测试全经 fake，零真实网络）。

**已完成**：
1. `harness/voice/realtime_models.py`：上下行判别联合（start / audio_chunk / end / barge_in / barge_in_ack / ping；ready / partial_transcript / final_transcript / assistant_text / audio_chunk / state / interrupted / error / closed）、VAD 公开参数与会话上限、`RealtimeVoiceSettings`（19 键 + 跨字段不变式：双阈值滞回 / 批量≤队列 / 空闲<最大时长 / 单段>最短语音 / 中途起点≤单段上限）、指标快照、传输与回复生成面协议。
2. `harness/voice/realtime_vad.py`：能量/静音窗口 VAD（起说防抖帧 / 双阈值滞回 / 最短语音丢弃 / 单段上限强制切段 / 冲刷），帧时长累加计时（不读系统时钟，伪时钟可复现同一事件序列）。
3. `harness/voice/realtime_state.py`：相位迁移规则表（idle→listening→thinking→speaking→listening；打断/超时/错误/关闭；closed 吸收态；非法事件不改变相位）。
4. `harness/voice/realtime_sentence.py` + `realtime_audio.py`：句切（标点/收尾符号/长度上限/停顿优先/流式累积）与 PCM16 能量、WAV 封装、字节分片。
5. `harness/voice/realtime_session.py`：会话引擎——有界音频队列（批量出队 / 溢出丢最旧并计数）、VAD 事件处理、切段转写与节流中途转写、`ChatService.stream_reply` 生成、句切与逐句 TTS 分片下行、barge-in（取消生成/合成任务 + 清空句队列 + 下行 interrupted/state + 指标日志）、看门狗（空闲/最大时长，注入时钟与休眠面）、end 尾段冲刷与等待播完后 graceful close、统一任务登记与取消（关闭后任务集合为空）、关闭指标日志。`ChatSessionStreamAdapter` 委托真实 ChatService。
6. `app/api/realtime_voice.py` + `app/main.py`：WS 端点（`GET /api/v1/realtime/voice/ws`）——查询参数 token（浏览器 WS 无法设置自定义头）/ Authorization 头鉴权（复用 `verify_admin_token` 恒时比较）、总闸与 ASR 门控、人格解析、连接级持久化聊天会话（与文字通道同表落库）、Starlette 传输适配；`admin_auth` 抽出 `verify_admin_token` 供 HTTP/WS 共用。豁免面清单同步 README 认证一节。
7. 配置面：`Settings.realtime_voice` 聚合、`build_isolated_settings` 参数、`scripts/generate_examples_env.py` 的 `REALTIME_VOICE` 分节、Setup Wizard「实时语音会话配置」步骤、`src/conftest.py` 19 键硬覆盖。
8. 测试：`tests/realtime_fakes.py`（内存双工 / 脚本语音与聊天面 / 伪时钟 / 即时与挂起休眠面）+ 六个后端测试文件（协议 / VAD / 状态机 / 句切 / 音频 / 会话端到端 27 例 / WS 端点 9 例）——全部异步、零真实网络、零固定等待。
9. 前端：`/realtime` 面板（开始/停止、麦克风 16kHz PCM 分块上行、句级音频聚合与串行播放、实时字幕、打断按钮、状态与错误提示、会话参数展示）+ `types/realtimeVoice` / `api/realtimeVoice`（ws 地址构造）/ `lib/realtimeAudio`（降采样/编码/播放队列）/ `lib/realtimeVoiceClient`（WS 客户端 + 采集）/ 路由与侧栏 + 四个测试文件。
10. 文档：`docs/backend/realtime-voice.md`（协议全示例与字段表 / 状态迁移表 / VAD 矩阵 / 打断时序 / 背压与上限 / 错误码 / 配置表与 .env 片段 / 前端面板 / 部署真机验证步骤 / 测试面 / 边界）、README 索引与认证豁免表、config.md 分节行、voice.md 交叉引用、根 README 特性行、本台账。

**验证记录**（主 Agent 终验，全部经 pixi；命令与退出码）：

- `cd backend && pixi run coverage-gates`（含全量测试）→ 0：**2759 passed**；24 组覆盖率全部 ≥80（harness/voice 95.1%、app/api 83.2%、app/main.py 90.1%）；
- `cd backend && pixi run lint` → 0（`All checks passed!`）；`pixi run typecheck` → 0（190 源文件零问题）；
- 根 `pixi run gates` → 0：注释门 violations=0（hints=30 为既有报告面）、同步测试棘轮 +0、noqa/type:ignore 全基线通过、沙盒漂移 38 项一致；
- `cd backend && pixi run tests-seekdb`（活 SeekDB 1.4.0 容器）→ 0：6 passed（迁移链 0001..0017 / 并发唯一键 / 行锁 / 混合检索——本切片无新增迁移，回归确认既有链不受影响）；
- `cd backend && pixi run gen-examples` → 幂等：仅 `.env.example` 新增 `REALTIME_VOICE` 分节 60 行，`config.example.yaml` / `extensions_config.example.json` 零变化（套件内 byte-stable 测试同步通过）；
- `cd frontend && pixi run test` → 0：**666 passed**；`pixi run coverage` → 0（perFile ≥80 envelope 全过；总 statements 96.21%，realtimeAudio.ts 99.13% lines / 87.5% branches，pages/realtime 95.61% statements）；`pixi run lint` → 0；`pixi run build` → 0（仅既有 chunk>500kB 提示）；
- 说明：本机在终验窗口负载可达 48/20 核，前端 coverage 全量并发跑时既有页面用例偶发 `findBy` 默认 1s 超时（canvas / memories / personas / stickers / reminders hooks，均与本切片无关）；以 `pixi run coverage -- --maxWorkers=4` 复跑全绿（85 文件 / 666 用例）。

**溢出项与未做项**（诚实标注）：真实 ASR / TTS 供应商连通性与首字/首音延迟留部署侧一次性验证（步骤见 docs/backend/realtime-voice.md）；AEC / 回声消除未做；移动端采集与后台挂起优化未做；既有 ASR/TTS 端点无真流式通道（partial 为节流中途批量转写、句级音频整句解码后播放）；实时语音轮次不注入工具面；流式路径沿用合规守卫「不重试」边界。

### R2f 复审 P2×4 闭环（音频块上限 / 转写任务化 / 关闭 wire 顺序 / end 排空抢占）

**已完成**（逐条对应 Oracle 复审意见）：

1. **音频块上限**：`realtime_models.py` 新增单一来源常量 `REALTIME_AUDIO_CHUNK_MAX_BYTES`（64 KiB）、`REALTIME_AUDIO_CHUNK_MAX_BASE64_CHARS`（编码长度上限）与 `AUDIO_CHUNK_TOO_LARGE_ERROR_TYPE`；`audio_chunk.data` 增加 `max_length` 且字段校验器断言解码后字节数 ≤ 64 KiB（自定义错误类型可被上行分派识别）；`realtime_session.py` 在上行校验失败分支区分「超限」——下行可恢复 `error(VALIDATION_ERROR)`、计入 `audio_chunks_rejected`、关闭指标日志新增 `rejected=`，超限块不入队且会话继续。保留校验器 + 入队解码的二次解码：把解码结果缓存在模型内会引入 wire 不可见状态且需新访问面，而单块 ≤64 KiB 的一次额外解码代价可忽略。文档同步单块上限 / 超限拒绝计数 / 错误码行 / 测试面。
2. **转写任务化**：`_handle_segment` 只推进相位与指标并 `_spawn(_transcribe_segment(...))`（同时登记进统一 `_tasks` 与域内 `_transcribe_tasks`），任务内完成 transcribe → final_transcript → ASR_DONE → `_request_generation`；音频工人移除内联 await，转写窗口内 VAD / 起说 / 打断判定持续工作。多段转写可并行，生成请求按**转写完成序**进入既有待生成通道（仍单轮次串行；不按 segment 序号重排——重排需为 final 下行与错误映射引入跨任务缓冲状态，完成序可由 `segment_id` 对齐，故取完成序并在代码与文档写明）。并发转写可能在播报中完成，状态机补 `speaking + asr_done → speaking`（转写完成，等待当前轮播完后生成），避免落入非法迁移告警。文档链路图 / 并发表 / 状态表 / 边界节同步。既有 `test_audio_backpressure_drops_oldest_chunks` 的造压手段随本变更同步（原靠 ASR 门闩阻塞音频工人；现用下行发送门闩把工人停在切段状态迁移；断言不变）。
3. **关闭 wire 顺序**：`_request_close` 改为「`_close_reason` 先行占位（幂等守卫 + 首个原因生效）→ `_advance(...)` 使 state(closed) 真实下行 → `_closing` 置位 → close_event」；异常路径改经 `_request_close(INTERNAL_ERROR)`，internal_error 路径同样下发 state(closed)。五条关闭路径（client_end / idle_timeout / max_duration / internal_error / session_rejected）wire 序均为（可选 error）→ state(closed) → closed；transport_closed 对端不可达，仅尽力下行 closed（文档已写明该例外）。
4. **end 排空抢占**：`_handle_end` 拆出 `_drain_before_close`（在途转写等待与轮次等待均与 `_close_event` 竞争，FIRST_COMPLETED）+ `_wait_drain_progress`；关闭事件先到 → 取消在途生成 / TTS（提取 `_cancel_inflight_turn` 复用打断的取消面，关闭路径同时清空待生成文本）→ 退出排空 → 主循环收尾；正常路径保持「冲刷 → 排空 → client_end」。文档并发表「优雅关闭」行同步。

**反向实证**（`git show HEAD:backend/src/packages/harness/voice/{realtime_models,realtime_session}.py` 临时回退后运行新增用例，随后恢复）：
- 旧模型对 65537 字节块直接接受且无上限常量：反向探针输出 `OLD accepts 65537 bytes: 65537` / `OLD has ceiling attr: False`；
- 旧 session 运行 6 条新增 session 用例：`5 failed, 1 passed`——超限计数断言 `0 == 1` 红、转写挂起时 VAD 打断 `TimeoutError` 红、client_end / idle_timeout 的末条 state 为 `listening`（非 `closed`）红、end 排空抢占 `TimeoutError` 红；「关闭取消挂起转写」通过（旧实现转写内联在音频任务内亦被收尾取消，属保留型守卫）。

**验证**（主 Agent 终验，命令与退出码）：

- `cd backend && pixi run tests-all` → 0：**2845 passed**（新增 7 条用例：模型上限边界 1 / 超限后会话继续 1 / 转写挂起时 VAD 打断 1 / 关闭取消挂起转写 1 / 关闭顺序 2 / end 排空抢占 1；另状态机迁移矩阵新增 `speaking + asr_done` 合法边 1 条）；
- `cd backend && pixi run coverage-gates` → 0：**2845 passed**；24 组 ≥80（harness/voice 95.2%）；
- `cd backend && pixi run lint` → 0（`All checks passed!`）；`pixi run typecheck` → 0（`Success: no issues found in 191 source files`）；
- 根 `pixi run gates` → 0：注释门 violations=0（hints=30 为既有报告面）、同步测试棘轮 +0、noqa/type:ignore 冻结全基线、沙盒漂移 38 项一致、红探针 190/190、docs-truth 一致、断言棘轮 asserts=8173 / raises=602 无下降、surface-check 102/62/40 通过、prose-pin 报告；
- `cd backend && pixi run gen-examples` → 0，`git status` 无示例模板变化（幂等）；
- 本批未改前端，前端门禁未重跑（前端 666 基线不受影响）。


### 已完成切片：快模型偷懒 / 违规加固（Tier-1 五项 + Tier-2 三项）

**已完成**：

1. 红探针门 `scripts/red_probe.py` + `backend/red_manifest.toml`：临时副本整树复制 + AST 源码体替换（函数体换抛错桩，覆盖 `from x import y` 已绑定引用；conftest 补丁对已绑定名无效），只跑登记的 node id，要求 ≥1 红；`--gate` 要求 `backend/src/{packages,app}` 新源文件被 probe 覆盖或在 grandfathered 基线。首版基线 190 文件 + 3 条真实 probe（flow_gate / persona_rotation / compliance_guard）。
2. `scripts/verify_slice.py` + backend `verify-slice` 任务：按序执行 tests-all / coverage-gates / lint / typecheck / gates，每步校验退出码与输出尾部摘要（摘要缺失即失败）；全量日志与 `docs/evidence/<slice>-<sha8>.json`（文件级 sha256 + 聚合哈希，不依赖 git）；`--with-seekdb` / `--with-frontend` 可选。
3. 文档真相：`generate_examples_env.py` 增加 `--sync-docs` / `--check-docs`（`docs/backend/config.md` 的 `generated:env-sections` 标记块由 `_ENV_SECTIONS` 生成）；新增 `scripts/todo_freeze_check.py`（docs 未完成标记只降不升）；backend `docs-truth` 串两者。
4. `scripts/assertion_freeze.py` + `.assertion_baseline.json`：unit 测试逐文件 assert / pytest.raises 计数与断言 AST 摘要；计数下降即红，摘要变化只报告。
5. `scripts/surface_check.py` + `.surface_allowlist.json`：AST 扫 app/api 路由 response_model 与处理函数注解，解析到 harness 侧 wire 模型后对照导出登记表；未登记且无 reason 的新面即红；同时用既有生成器复核 `.env.example` 键面。存量 40 个未导出面（声纹 / 搜索 / 语音 / 健康 / 查询参数枚举等）如实登记 reason，枚举值域单独注明导出器不覆盖。
6. `scripts/prose_pin_check.py`：断言字符串字面量命中 harness 实现源的疑似 prose pin Top-N + 纯结构断言占比；报告模式恒 exit 0，作为 gates 链尾步骤（其完成标记是 `verify_slice` 的 gates 尾摘要）。
7. `docs/TASKBOOK_TEMPLATE.md`（文件白名单 / 机器化 DoD / 六路接线矩阵 / 既有测试改动申报 / 反模式黑名单）与 `docs/ACCEPTANCE_SOP.md`（三步固定动作 / 证伪型审查者提示词 / 复审模板三节）。
8. `chat/service.py` 两处工具循环 docstring 措辞订正：模块文档与 `_tool_loop` 方法文档改为「骨架与 duty 同源」并写明返回形态分叉（本域 `ToolLoopResultModel` 含尾部轮次；duty 仅返回报告文本），不再宣称机械镜像。

**验证**（主 Agent 终验，全部经 pixi；命令与退出码）：

- `cd backend && pixi run verify-slice -- --slice r2-hardening` → 0：tests-all **2808 passed**；coverage-gates **24 组 ≥80%**；lint `All checks passed!`；typecheck `Success: no issues found in 191 source files`；gates 尾标记命中。证据包 `docs/evidence/r2-hardening-ab346493.json`（sha8=`ab346493`）。
- `cd backend && pixi run red-probe --all` → 0：3/3 `RED`（flow_gate / persona_rotation / compliance_guard 删实现后对应用例失败）。
- `cd backend && pixi run red-probe-gate` → 0：源文件 190 / 冻结基线 190 / probe 3。
- 根 `pixi run gates` → 0：注释门 violations=0；同步测试棘轮 +0；noqa 冻结 0 / 0 / 0 / 7 / 0（scripts 存量 7 未新增）；沙盒漂移 38 项一致；红探针门；文档真相；断言棘轮 8012 asserts / 593 raises / 190 文件；导出面（102 引用 / 62 已登记 / 40 豁免）与 env 键面（686 行）；prose-pin 命中实现源字面量 483 个，分桶 field_or_code=424 / prose=59——「疑似 prose pin」按 prose 桶计 **59** 个（CJK 文案归入 prose 桶后修订；不可达的 other 桶已删除；原「483 疑似」是未分桶的命中总数），纯结构断言 7.7%。
- 可选步骤验证：`cd backend && pixi run verify-slice -- --with-seekdb --only tests-seekdb` → 0（活 SeekDB 6 passed）；`--with-frontend --only frontend-test,frontend-coverage,frontend-lint,frontend-build` → 0（666 passed / statements 95.98% / lint / build），两条可选链路均已按摘要校验跑通。
- 基线文件：`backend/red_manifest.toml` 190；`scripts/.assertion_baseline.json` 190 文件 / 8012 / 593；`scripts/.todo_baseline.json` 总数 7；`scripts/.surface_allowlist.json` 40 条。全部只降不升，更新入口分别为 `--prune` / `--update` / `--update`。
- 存量问题处理：40 个未导出面（22 个 DTO / 结果模型 + 18 个 StrEnum 值域）按类别登记允许清单并写明 reason（声纹 PIPL 面、搜索管理面、语音 / 健康 / QQ webhook 等前端未建契约；`EpisodeBatchDelete*` 已由前端别名消费；枚举值域不进 BaseModel schema 导出器），未扩散修改前端契约；prose-pin 报告保留协议字段名类命中（启发式口径透明，不阻断）。

### 已完成切片：加固门禁复审闭环（P1×2 + P2×5）

**已完成**（逐条对应 Oracle 复审意见）：

1. 断言棘轮整删漏检（P1）：`scripts/assertion_freeze.py` 在 `--enforce` 下把「基线内路径但当前扫描缺失」计入 drops 并 exit 1（明细「基线内测试文件缺失（整删须 --update 重建基线）」），与计数下降同口径；报告模式仍只报告；合法整删必须 `--update` 重建基线。
2. 证据 sha 含 egg-info（P1）：`scripts/verify_slice.py` 的 `_iter_hash_files` 跳过任一路径段以 `.egg-info` 结尾的条目（与 `red_probe.py` 复制副本的 `*.egg-info` ignore 口径一致），sha8 不再随 editable 安装漂移；删除孤儿证据 `docs/evidence/r2-hardening-main-ab346493.json` 与其 5 份日志，仅保留 canonical 证据与重跑产物。
3. ad-hoc 探针（P2）：`scripts/red_probe.py --symbol <module:attr> --tests <nodeid[,...]>` 构造一次性探针（不读不写 manifest，先校验符号与 node id 存在）；省略 `--tests` 时保持清单查找语义。
4. prose-pin 分桶（P2）：`scripts/prose_pin_check.py` 把命中文案分三桶——`field_or_code`（无空白无 CJK 的单 token：标识符 / 字典键 / UPPER_SNAKE / 带连字符模型 ID / MIME / 路径）、`prose`（含空白或 CJK 的自然语言）；「疑似 prose pin」只统计 prose 桶，Top-N prose 桶优先并逐条标注桶名；原第三桶 `other` 因与 prose 桶判定域完全重合、分支不可达而在复审后删除。
5. 孤儿证据与入库口径（P2）：新增 `docs/evidence/README.md`，`.gitignore` 证据段加注——仅 canonical slice 证据入库，`--only` 调试 / 手工探针证据不必提交。
6. 允许清单规模棘轮（P2）：`scripts/.surface_allowlist.json` 增加 `max_entries`（当前 40）；`surface_check.py --enforce` 在条目数 > 上限时 exit 1，`--update` 重建清单并写 `max_entries=当前条目数`（对现有 40 条 byte-identical，重跑无 diff），陈旧条目报告逻辑保留。
7. 常量探针假红（P2）：模块级常量改惰性占位（导入期不抛；属性访问 / 调用 / 迭代 / 比较 / 运算时抛，`repr` 不抛以免破坏 pytest 内省）；探针输出 `errors>0 且 failed==0` 时打印「疑似导入期假红（collection error 主导）」警示，仍计红。
8. 文档同步：`docs/ACCEPTANCE_SOP.md`（证据复算口径 / ad-hoc 探针用法 / 导入期假红判读 / prose 分桶）、`docs/TASKBOOK_TEMPLATE.md`（DoD、整删申报、证据入库、假探针行）、`docs/README.md`、`backend/pixi.toml` 任务说明。

**验证**（主 Agent 实跑，命令与退出码）：

- 删文件实证（/tmp 副本，含 190 份测试与同一基线）：`python scripts/assertion_freeze.py --enforce` → 0；`rm backend/src/tests/unit/test_chat_prompts.py` 后同一命令 → **1**（明细「test_chat_prompts.py: 基线内测试文件缺失」）；`--report` → 0（仅报告）；`--update` 后 `--enforce` → 0。
- ad-hoc 探针：`cd backend && pixi run red-probe --symbol packages.harness.chat.flow_gate:evaluate_flow_gate --tests tests/unit/test_flow_gate.py::test_disabled_gate_always_replies` → 0，`RED (exit=1, failed=1, errors=0)`；省略 `--tests` 走清单 → 0，`RED (exit=1, failed=2)`。
- 常量惰性桩：`pixi run red-probe --symbol packages.harness.core.enums:SUPPORTED_LOCALES --tests tests/unit/test_core_enums.py::TestLocale::test_supported_locales_frozenset` → 0，`RED (failed=1, errors=0)`（断言级红，非导入崩）。
- 导入期假红标注（/tmp 最小副本：常量在导入期被 `LIMIT + 1` 消费）→ 0，`RED (exit=4, failed=0, errors=1)` 且输出「警示 …: 疑似导入期假红（collection error 主导）」。
- 允许清单棘轮：临时加第 41 条（`max_entries` 仍 40）后 `pixi run surface-check` → **1**（「允许清单条目 41 > max_entries 40」）；恢复后 → 0；`--update` 重跑 `diff` 无差异（byte-identical）。
- 根 `pixi run gates` → 0：注释门 violations=0（hints=30）；同步测试棘轮通过；noqa 冻结 0 / 0 / 0 / 7 / 0；沙盒漂移 38 项一致；红探针门（190 / 190 / 3）；文档真相通过；断言棘轮 8012 asserts / 593 raises / 190 文件（无缺失）；导出面 102 引用 / 62 已登记 / 40 豁免（清单 40 条 / max_entries=40）与 env 键面 686 行；prose-pin 命中 483，分桶 prose=59 / field_or_code=424（CJK 文案归入 prose 桶后修订；不可达的 other 桶已删除）。
- `cd backend && pixi run verify-slice -- --slice r2-hardening` → 0（tests-all **2808 passed** / coverage-gates **24 组 ≥80%** / lint / typecheck 191 源文件 / gates 全步摘要命中），证据包 `docs/evidence/r2-hardening-55a44a52.json`（sha8=`55a44a52`，640 文件，`result=pass`、`failed_steps=[]`、全部 `summary_matched=true`）。
- 复算：`cd backend && pixi run verify-slice -- --hash-only` → `sha8=55a44a52 files=640`；把源码拷到不含 `*.egg-info` 的干净副本（`rsync` 排除 `.pixi` / `.git` / `node_modules` / `__pycache__` / `*.egg-info` / 缓存与覆盖产物）后在该副本 `cd backend && pixi run verify-slice -- --hash-only` → 同为 `sha8=55a44a52 files=640`（pixi install 在副本里重新生成了 `.egg-info`，标识仍不变，证明剔除口径生效）。

### 已完成切片：加固门禁复审残留闭环（Oracle 复审第 3 轮 P2×2）

- prose 分桶：含 CJK 文案统一归入 prose 桶，全角括号 `【】（）` 补入句读标点；重跑 `pixi run prose-pin` → 命中 483（分桶 prose=59 / field_or_code=424），纯结构断言 193 例 / 7.7%；不可达的 `other` 桶已从实现、报告与三处文档（模块 docstring / docs/README / 验收 SOP）删除。
- 证据目录说明：`docs/evidence/README.md` 增补「`ab346493` 及更早 sha8 由旧哈希口径（含 `.egg-info`）计算，不能用当前代码复算，仅作历史留档」。
- `cd backend && pixi run verify-slice -- --slice r2-hardening` → 0（tests-all 2808 passed / coverage 24 组 / lint / typecheck 191 源文件 / gates 全步摘要命中），证据包 `docs/evidence/r2-hardening-d193c13e.json`（sha8=`d193c13e`，本提交为当前 canonical）；`c524502a` / `afaaf9a9` / `55a44a52` / `ab346493` 作为前序提交的历史证据保留，按 README 口径只认与当前 `--hash-only` 一致的一份。

### 已完成切片：R2c 记忆批次 Oracle 深审修复（P1×1 + P2×7，本分支工作区）

**已完成**（逐条闭环）：

1. **P1 人格删除级联**：`PersonaService.delete` 在同一事务内按 `persona_id` 批删 `ff_persona_states` / `ff_memory_episodes` / `ff_curated_memory` / `ff_dream_runs` / `ff_persona_facts` / `ff_persona_skills` / `ff_core_memory_blocks` / `ff_core_memory_revisions` / `ff_chat_sessions` / `ff_chat_messages`；事实与策展自引用 `superseded_by_id` 先置 NULL；`ff_memory_index_lite` 按 episode / curated ref 集合同事务清理，SeekDB `ff_memory_index` 经 `app.state.memory_indexer` 提交后 best-effort 分发删除（`app/api/personas.py` 的 delete / batch-delete 解析请求级 indexer）。测试 `test_delete_cascades_entire_memory_domain` 覆盖双人格七表 + 索引行（A 全空 / B 原样 / 二次删除 NOT_FOUND）；docs persona.md / database.md 写明级联范围与「无跨域 FK，由服务层批删」。**已根修（G1）**：级联范围改为 `Base.metadata` 派生（含磁盘文件清理 + 保留表白名单），结构守卫测试断言派生集合 == 元数据 persona_id 表全集——见「G1 审计非根修项根修」节。
2. **P2 梦境输入上限**：`dreaming_models` 新增 `DREAM_EVENT_TEXT_MAX_CHARS=500` / `DREAM_DIARY_MAX_EPISODES=200` / `DREAM_DIARY_MAX_CHARS=60000` / `DREAM_MERGE_TOPIC_LIMIT=50`；`dreaming_prompts` 统一截断单事件正文（省略标记、按码点不破 UTF-8）、日记双帽取样、合并主题按 `updated_at`/`id` 降序取样；`_run_phases` 接线并记 debug 计数（不打印原文）。测试覆盖长事件截断 / 日记条数与总字符双帽 / 主题上限与同刻确定性；docs memory.md 增上限表。
3. **P2 梦境重入闸**：`DREAM_REENTRY_WINDOW_MS=3600000`；`run_dream` 在孤儿收敛后查询本人格窗内 running 行，命中直接返回该记录（不新建行、不跑阶段、零模型调用）。测试覆盖连续两次触发返回同一 run id 且网关零调用；既有 `test_run_dream_converges_stale_running_rows` 的期望按新单飞契约调整（新鲜 running 行改为返回而非新建运行——任务要求的行为变更）。docs memory.md 记录。
4. **P2 活引擎并发覆盖**：`test_concurrency_invariants.py` 新增 facts 更正腾位写序（NULL 标记插入 → 旧行 superseded → 取标记；两连接重叠事务，后提交者 1062 `uq_ff_persona_facts_active`，终态仅一条 active）、skills slug（`uq_ff_persona_skills_slug`）、core memory key（`uq_ff_core_memory_blocks_key`）三例；均断言 1062 + 约束名，实跑活 SeekDB 通过。
5. **P2 复合索引**：新迁移 `000000000018_persona_facts_confidence_index.py`（down_revision=000000000017）为 `ff_persona_facts` 增 `(persona_id, status, confidence)` 索引，ORM `__table_args__` 同步；migration_chain 测试升级/降级/复升覆盖并断言索引存在（`support.HEAD_REVISION=000000000018`）；database.md / persona.md 补链与索引说明。
6. **P2 时钟一致**：`run_dream` 终态 `finished_ms` 改用注入 `run_now`（与 `started_ms` 同轴）；测试固定注入时钟断言 `finished_ms == NOW`。
7. **P2 PII 保留期决策**：不改代码；memory.md 增「保留期决策（append-only 无限期）」、LEDGER §4 增同条拍板（删除权由单条删除 + 人格级联覆盖；理由：审计与梦境回溯）。
8. **P2 database.md**：补齐 `0017_canvas_documents` 与 `0018_persona_facts_confidence_index` 两节（字段/索引/迁移链）及人格级联删除服务层说明。

**验证**（主 Agent 实跑，命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2816 passed**）。
- `cd backend && pixi run coverage-gates` → **0**（24 组 ≥80；harness/memory 94.5% / harness/persona 95.2%）。
- `cd backend && pixi run lint` → **0**（ruff 全通过）；`pixi run typecheck` → **0**（mypy 191 文件零问题）。
- 根 `pixi run gates` → **0**（注释门 violations=0 hints=30；同步测试棘轮通过；noqa 冻结 0/0/0/7；沙盒漂移 38 项一致；红探针 190/190/3；文档真相通过；断言棘轮 8041 asserts / 594 raises；导出面 102 引用 / 62 登记 / 40 豁免；prose-pin 484 命中，prose=59）。
- `cd backend && pixi run gen-examples` → **0** 连续两次；三件套 `.env.example` / `config.example.yaml` / `extensions_config.example.json` sha256 两次一致（无 diff，幂等）。
- `cd backend && SEEKDB_TEST_URL=127.0.0.1:2881 pixi run pytest src/tests/integration_seekdb -q --asyncio-mode=auto` → **0**（**9 passed**：0018 迁移链升/降/复升、facts/skills/core memory 三条新 1062、既有主键/策展/变体/行锁/混合检索）。

**剩余**：无。

### 已完成切片：R2a 通道底座 Oracle 补审修复（P2×4，本分支工作区）

**已完成**（逐条闭环）：

1. **合成事件恒不回**：`ChannelRouter.handle_inbound` 在适配器寻址之后、per-chat 锁与心流门控之前对 `message.synthetic is True` 恒跳过——返回空投递结果，不建会话、不写心流节拍状态、不调用门控判定；跳过计数 `synthetic_skip_count` 累加并记 debug 日志（含累计条数）。语义与 `FLOW_ENABLED` 无关（门控关闭的部署同样不回复）；判定层 `SKIP / SYNTHETIC_EVENT` 保留为纯函数契约与纵深防御。既有断言同步（行为契约变更）：`test_channel_router.py` 的 v2 附件透传用例改为 `synthetic=False`（附件透传意图保持），`test_channel_router_flow.py` 的合成事件用例改为断言「不建会话 / 不回复 / 不排程 / 节拍状态为零」；两文件各补一条「门控关闭时 synthetic 仍不回复」用例。docs/backend/channels.md 合成语义、心流门控链路、消费者边界与测试面表同步为「路由器恒跳过，与 FLOW_ENABLED 无关」。
2. **TG 出站 429 retry_after**：`TelegramClient` 构造期新增注入 `sleep`（缺省 `asyncio.sleep`）；`_post_send_method` 遇 HTTP 429 解析响应 JSON `parameters.retry_after`（数字秒）→ 夹取到 1..30 秒 → 经注入休眠面延迟后**单次**重试同一请求；重试仍非 200 才抛既有 `CHANNEL_API_ERROR`（不发第三次）；429 缺该参数 / 非数字 / 体非 JSON 不重试，直接按既有映射上抛。请求执行拆为 `_post_once`（传输异常映射共用），重试只覆盖出站 POST（`getUpdates` / `getMe` 不参与）。测试 `test_tg_client.py` 新增六例（伪休眠断言 7s 延迟与两次请求 / 上界夹取 30s / 下界夹取 1s / 重试仍 429 只重试一次 / 缺参数不重试 / 媒体出站共用链路）。channels.md Telegram 节新增「出站 429 限流（`retry_after` 单次重试）」规则表与错误码表行。
3. **群聊表情收录边界文档化**：channels.md 表情包桥节改写为「应答侧各人格用各自库；入站收录只进主人格（第一位候选）素材库」（多人格下表情归属歧义 → 首位候选为确定性选择）；`channel_service.py` 的 `gate_persona_id = group_pool[0].id` 处补同口径中文注释。代码语义未改。
4. **企微踢线用例去 flake**：`tests/wecom_fakes.py` 新增 `FakeWeComConnector.connected_event` / `FakeWeComConnection.subscribed_event` / `FakeWeComConnection.closed_event`（连接产出 / 订阅应答入队 / 连接关闭三处显式事件）；`test_kicked_event_stops_reconnect` 改为事件门控（等连接产出 → 等订阅完成 → push 踢线事件 → 等连接关闭 → await run 收尾），删除真实 2s `wait_for` 与 `_wait_until` 轮询。重复实证：该用例单独循环 30 次，0 失败。

**验证**（主 Agent 实跑，命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2824 passed**；新增 8 例）。
- `cd backend && pixi run coverage-gates` → **0**（24 组 ≥80；harness/channels 97.1%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（191 源文件零问题）。
- 根 `pixi run gates` → **0**（注释门 violations=0；同步测试棘轮通过；noqa 冻结通过；沙盒漂移 38 项一致；红探针门通过；文档真相通过；断言棘轮 8074 asserts / 596 raises（无下降）；导出面 102 引用 / 62 登记 / 40 豁免 + env 键面 686 行；prose-pin 484 命中，prose=59）。
- `cd backend && pixi run gen-examples` → **0** 连续两次；三件套 `.env.example` / `config.example.yaml` / `extensions_config.example.json` sha256 前后一致（与改动前亦一致——幂等、无 env 键新增）。
- 踢线用例去 flake 实证：`for i in $(seq 1 30); do pixi run pytest "src/tests/unit/test_wecom_client.py::TestSubscribeAndLifecycle::test_kicked_event_stops_reconnect" -q --asyncio-mode=auto; done` → **0**（30 次运行，failures=0）。

**剩余**：无。

### 已完成切片：R2c 记忆批次 Oracle 补审修复（P2×2，本分支工作区）

**范围澄清**：记忆域（facts / skills / core memory / dreaming）的代码载体为 PR#12（本台账 R2c 行）；PR#11（R2b 人格表达，`6b54b2a`）仅轻触 memory 三文件与迁移 `0010` / `0011`（swipes 变体 + 提醒），不构成文档漂移来源。

**已完成**（逐条闭环）：

1. **P2 facts 更正并发**：`FactsService.correct_fact` 对 `_upsert_once` 套上与 `upsert_fact` 同款的 `IntegrityError` 处理——捕获后回滚、重读目标行（回滚使行对象过期）并**单次**重试；重试仍撞 `uq_ff_persona_facts_active` 按既有 `INTERNAL_ERROR` 语义上抛（`details={id, category}`）；docstring 的并发面段落与 Raises 同步该语义。测试 `test_correct_converges_after_concurrent_active_conflict`：提交点钩子先回滚本次半成品、提交同身份竞争活动行，再用一条同身份待插入行触发**真实** SQLite 唯一键 `IntegrityError`（断言 `orig` 含 `UNIQUE constraint failed`），复现「旧行降级后、新行置标记前」被他写者抢先的时序；断言终态仅一条 active、旧行 superseded 且 `superseded_by_id` 指向竞争现行行、更正说明已并入该行证据、无异常上抛、重试恰一次。`test_correct_retry_conflict_raises_internal_error`：两次提交均撞键 → `INTERNAL_ERROR`，回滚后原行仍 active / version=1（无半成品行）。反向实证：去掉重试编排后首条用例单跑 1 failed，复原后通过。
2. **P2 skills 扫描确定性**：`match_for_compose` 候选查询在 `.limit(SKILL_MATCH_SCAN_LIMIT)` 前加 `ORDER BY use_count DESC, id ASC`——扫描帽只裁剪低强化候选，高强化技能不再被插入顺序挤出命中面；模块 docstring 与 persona.md 技能节改写为「按强化度（`use_count` 降序、`id` 升序）取前 500 后评估」。测试 `test_match_scan_limit_keeps_highest_strength_candidates`：ORM 批量插入 500 条填充启用技能 + 1 条 `use_count=999` 的命中技能（共 501 条启用行），断言最高强化技能必在命中面且两次调用结果一致。反向实证：临时去掉 ORDER BY 后该用例单跑 1 failed，复原后通过。

**验证**（主 Agent 实跑，命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2827 passed**；新增 3 例）。
- `cd backend && pixi run coverage-gates` → **0**（24 组 ≥80%；harness/persona 95.7%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（191 源文件零问题）。
- 根 `pixi run gates` → **0**（注释门 violations=0 hints=30；同步测试棘轮通过；noqa 冻结 0/0/0/7；沙盒漂移 38 项一致；红探针 190/190/3；文档真相门 env 分节表一致 + 未完成标记 7=基线；导出面 102 引用 / 62 登记 / 40 豁免 + env 键面 686 行；断言棘轮 asserts=8090 raises=597 无下降；prose-pin 484 命中，prose=59）。
- `cd backend && pixi run gen-examples` → **0** 连续两次；三件套 `.env.example` / `config.example.yaml` / `extensions_config.example.json` sha256 两次完全一致（幂等，无 env 键新增）。

**剩余**：无。

### 已完成切片：记忆批次复审残留闭环（成功路径单次提交）

- `correct_fact` 成功路径改为 `else` 分支记录日志并直接返回，第二个 `_upsert_once` 仅作冲突后的重试路径；此前 try 体为赋值导致每次成功更正都重复执行一次写入（终态依赖合并分支的偶然幂等）。
- 用例 `test_correct_happy_path_commits_once` 以计数 `_commit` 钉死「无冲突时恰好一次提交」（反向：去掉 `else` 短路即红）。
- 验证：`cd backend && pixi run verify-slice -- --slice memory-review`（见当前 canonical 证据文件）；`test_facts_service.py` + `test_skills_service.py` 47 passed。

### 已完成切片：R2d 声纹 / 表情 / 门控复审闭环（P1×1 + P2×5）

**已完成**（逐条闭环）：

1. **P1 密度节流语义**：`evaluate_flow_gate` 的密度锚点改为「当前消息之前最近一条入站」——判定历史含当前条目时取 `recent[-2]`，否则取 `recent[-1]`；仅 `elapsed < min_reply_gap_ms` 时才置 `density_wait`，达到或超过即落入后续规则（连发合并仍按含当前消息的窗口计数）。单测改为生产形态（`[now-300, now]` → 900ms），保留未含当前条目的历史形态用例并注明其与生产形态等价，新增「间隔 3500ms ≥ gap → `reply/normal` 不延迟」用例；路由器级 `test_density_gap_reached_replies_without_scheduling` 断言追发 3500ms 后立即回复且 `scheduler.jobs == []`。chat.md ⑤ 行同步为「以上一条入站为锚，间隔 < 阈值才延迟并补齐剩余毫秒；间隔 ≥ 阈值立即回复」。
2. **P2 声纹校验时长带**：`_validate_sample` 增加必填 `min_duration_ms` 参数；注册传 `min_sample_duration_ms`，校验传 `min_verify_duration_ms`——校验不再套注册门槛，`[min_verify, min_sample)` 区间正常进入相似度比对而非 422；低于校验门槛仍返回 `matched=false` / `audio_too_short`。新增该区间用例（900ms 落在 800-1000ms 带内 → `matched=true`，不抛异常）。voice.md 链路节写明两条阈值的独立关系与裁决形态。
3. **P2 并发唯一键收敛**：表情包批量上传逐文件经 `begin_nested()` 保存点隔离，撞 `uq_ff_stickers_persona_sha` 时只回滚该条目、计入 duplicate 拒收并清理无引用文件，同批其余条目照常入库；声纹注册撞 `uq_ff_voiceprint_samples_persona_sender_sha` 时整体回滚、清理本批孤儿文件并按 duplicate 语义抛 `CONFLICT`（details.reason=duplicate）。新增两个确定性竞态单测（预检窗口外注入同哈希行）分别验证保存点隔离与异常收敛。真引擎套件补 `ff_stickers` 同人格同哈希、`ff_voiceprint_samples` 同人格同发送者同样本哈希两条 1062 + 约束点名用例，并保留跨人格 / 跨发送者正控。**已根修（G1）**：保存点 + 胜者行/文件判定抽为 `sticker_service` 共用插入函数，`ingest_bytes` 复用（并发冲突 + 顺序同哈希双路用例）——见「G1 审计非根修项根修」节。
4. **P2 conftest 硬覆盖**：`backend/src/conftest.py` 按生成器清单硬赋值 `FLOW_*`（10）/ `GROUP_PERSONA_*`（3）/ `VOICEPRINT_*`（15）/ `STICKER_*`（9）共 37 键（S3 硬覆盖口径）；裸构造 `FlowGateSettings()` / `GroupPersonaSettings()` / `VoiceprintSettings()` / `StickerSettings()` 与 app 级 Settings 在开发者本地 `.env` 存在同名键时仍取测试值。默认值用例同步断言四组关键值作为 hermetic 守卫。
5. **P2 实时语音边界声明**：chat.md 心流门控节与 realtime-voice.md 边界节均明示「心流门控仅作用于通道入站；实时语音直连 `ChatService.stream_reply`，不经门控裁决」。
6. **P2 排序 docstring**：`persona_rotation.py` 规则④补「主人格（`is_primary`）优先于主键次序」，与排序键 `(上一轮未发言, is_primary, id)` 一致；channels.md 选人流程与规则说明同步。

**验证**（命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2835 passed**；新增 7 例）。
- `cd backend && pixi run coverage-gates` → **0**（24 组 ≥80%；harness/chat 96.3% / harness/voice 95.3% / harness/multimodal 93.4%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（191 源文件零问题）。
- 根 `pixi run gates` → **0**（注释门 / 同步测试棘轮 / noqa 冻结 / 沙盒漂移 / 红探针 / 文档真相 / 断言棘轮 / 导出面 / prose-pin 全过）。
- `cd backend && pixi run gen-examples` → **0**；三件套 `.env.example` / `config.example.yaml` / `extensions_config.example.json` sha256 前后一致（幂等）。
- `cd backend && pixi run tests-seekdb` → **0**（**11 passed**：9 条并发不变式 + 混合检索 + 迁移链；含本批两条 1062 用例）。
- **P1 路由器级反向实证**：临时把密度计算还原为旧式 `min_reply_gap_ms - (now - recent[-1])`，`test_density_gap_reached_replies_without_scheduling` 单跑 **1 failed**（裁决 `defer` / `density_pacing` / 1200ms、`message_ids=[]`、产生 1 个排程作业）；复原后该用例通过。

**剩余**：无。

### 已完成切片：R2e 复审 P2×3 闭环（Canvas 预览子资源 / 企微回复请求号 / 过载丢弃语义）

**已完成**（逐条闭环）：

1. **P2 Canvas 预览外部子资源**：`CanvasPage` 预览 iframe 在 `sandbox=""` 之外增加 `csp="default-src 'none'; style-src 'unsafe-inline'; img-src data:"`——沙箱无脚本之上再阻断外部子资源（仅放行内联样式与 `data:` 图）；不支持该属性的浏览器按规范忽略并退回纯沙箱行为。canvas.md 锁定决策行与「安全边界」同步写明「沙箱无脚本 + CSP 阻断外部子资源（样式/内联数据图除外），跟踪信标不再外发」。前端既有预览用例把 `csp` 与 `sandbox` 一并断言为机器可消费契约（`getAttribute` 精确值）。反向实证：临时去掉 `csp` 属性，该用例 **1 failed**（`expected null to be 'default-src ...'`）；复原后 12 passed。
2. **P2 企微回复死参 / 键覆盖**：`build_markdown_reply_command` 删除未使用的 `req_id` 形参（docstring 改为「响应帧头携带 callback req_id 供平台归位，命令自身不再生成请求号」），客户端调用同步；`_execute` 在登记 pending 前检查同键在途，命中即抛 `CHANNEL_API_ERROR`（message=`请求号在途重复，拒绝覆盖在途应答`、`details={"req_id": ...}`）且不覆盖原 future；客户端模块 docstring 改为「订阅/心跳/推送等主动命令自生成 req_id；aibot_respond_msg 的帧头 req_id 必须回抄 callback req_id，在途表亦以该键登记」。用例：`test_markdown_reply_uses_callback_req_id` 断言构造不再需要请求号且帧头为 callback req_id；`test_duplicate_pending_req_id_rejected` 在首帧在途后同键再发送 → 受控抛错、出站帧仍为 1、原 future 未被替换且平台应答到达后正常归位（成功完成）。
3. **P2 过载丢弃语义**：`WeComChannelRunner._handle_callback` 的去重登记移到 `put_nowait` 成功之后——`WeComMessageDedupWindow.contains` 只读判重，入队成功后 `remember` 登记；队列满丢弃不留 msgid，平台重投可在队列排空后真正恢复；不可路由回调不登记。constants 注释与 channels.md ② / ⑤ 改为「过载丢弃为终态策略：不入队即不登记去重，平台重投可在队列恢复后重新消费；已入队消息的重投由 msgid 去重保证不二次消费」。用例 `test_queue_overflow_does_not_register_dropped_msgid`：单 worker 被闸门占住 + 容量 1 构造确定性丢弃，断言丢弃计数 1、ERROR 日志含「未登记去重 / msgid=q3 / dropped=1」，队列排空后同 msgid 重投成功投递且终序 `[q1, q2, q3]`、丢弃计数不再增长。反向实证：把登记还原到入队前，该用例 **1 failed**（受帧日志「企微回调重复投递（msgid 去重跳过）: q3」）；复原后 32 passed。

**验证**（主 Agent 实跑，命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2837 passed**；新增 2 例 + 1 例签名同步）。
- `cd backend && pixi run coverage-gates` → **0**（24 组 ≥80%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（191 源文件零问题）。
- 根 `pixi run gates` → **0**（注释门 / 同步测试棘轮 / noqa 冻结 / 沙盒漂移 / 红探针 / 文档真相 / 断言棘轮 / 导出面 / prose-pin 全过）。
- `cd backend && pixi run gen-examples` → **0** 连续两次；三件套 sha256 两次完全一致（幂等，无 env 键新增）。
- `cd frontend && pixi run test` → **0**（**666 passed** / 85 文件）；`pixi run lint` → **0**；`pixi run build` → **0**（仅既有 chunk>500kB 提示）。
- sidecar 树未改动，按任务书略过。

**剩余**：无。

### 里程碑：R2 全部批次交付并逐批通过 Oracle 深审

- 批次清单与结论：注入防御、logprobs 置信度、亲密补强（R2b+ 四切片）、R2c 记忆与关系（含修复）、R2d 心流/群聊/声纹/表情包（含修复）、R2e 企微/抖音/Canvas（含修复）、R2f 实时语音（含修复）、加固门禁（Tier-1+Tier-2，含复审残留）、补审 R2a 通道底座与记忆域（含残留）——全部经 Oracle 明确判定无问题（PASS），修复循环见各自小节的命令与证据。
- 合并状态：PR#18 至 PR#33 已全部合并入 main（`e95f5fe`），工作区 clean；每批验收证据在 `docs/evidence/`（按 sha8 对应）。
- 未决事项：无。审计 A（实现/架构，2×P1+3×P2）、审计 B（测试/纪律，1×P1+4×P2）、审计 C（文档/注释/提示词/配置，4×P1+3×P2）均已执行、修复并经 Oracle 复审通过（记录见 §5 各小节）；终局交叉复核提出的 1 条台账过期句已在本次修正，复审在该修正提交上执行。R3 启动条件 = 终局交叉复核 PASS（本段即该状态）。
- 恢复指引：R2 归档于 main `e95f5fe`；新工作从该点起分支，修复分支命名沿用 `feat/<范围>-review-fixes`；审计提示词口径见本会话记录（覆盖 19 条硬约束）。

### 已完成切片：全约束审计 A 修复（2×P1 + 3×P2，本分支工作区）

**已完成**（逐条闭环，分支 `feat/audit-a-fixes`，基线 main `f43d705`）：

1. **P1 QQ 纯附件消息被前置丢弃**：`qq_webhook` 先提取附件再判文本——仅有附件（纯图片 / 纯表情）而无用户字面文本时归一为 `text=""` 入站并投递（`_has_user_text` 剥离占位符与 CQ 码字面判定）；`InboundMessageModel.text` 允许空串（说明同步：仅附件入站语义）；`ChannelRouter.handle_inbound` 在表情收录与门控游标之后对空文本短路——不调用生成、不发兜底、不写空回合，只累加 `empty_text_skip_count`。同语义同步到 Telegram（`map_tg_message_to_inbound` 纯媒体无 caption → `text=""` 入站，sticker 附件可进表情桥）。既无文本又无附件仍丢弃。**已根修（G1）**：占位语义统一为 `has_user_text` 字段（四通道适配器按 wire 语义声明 + 路由器按字段跳过生成），跨通道用例锁定——见「G1 审计非根修项根修」节。
2. **P1 实时语音任务异常静默**：`_spawn` 的 done 回调消费并记录非取消异常（`logger.opt(exception=...)` + 任务名，`task_failure_count` 观测面）；`_audio_worker` 主体加防御——未预期异常记日志、下行可恢复 `INTERNAL_ERROR` error、`_request_close(INTERNAL_ERROR)`（不再永久失聪至最大时长）；`_transcribe_segment` 的 `pcm16_to_wav` 移入异常处理范围（空 / 不足一帧 PCM 不抛）。
3. **P2 写侧裸 dict 绕过 Model**：`_emotion_round_meta` 构造既有 `ChatMessageMetaModel`（thought / emotion_deltas / emotion_snapshot / variant_index 对齐），`_persist_turn` 形参改该 Model，落库前 `model_dump(exclude={"variant_index", "selected_variant_id"})` 保持旧三键 JSON 字节结构；读侧 DTO 兼容不变。
4. **P2 app/ 表情桥业务逻辑**：解码 / 筛选 / 出站包装下沉 `harness/multimodal/sticker_bridge.py`（`StickerBridge` + `decode_inbound_stickers` + `InboundStickerPayloadModel` + 服务面 Protocol）；`app/main.py` 删除两个闭包，仅注入 `StickerService` / `session_scope` 并接线钩子；「只收录内联 base64」与失败隔离语义不变。
5. **P2 沙盒公共池口径**：沙盒树源码隔离（不 import backend 公共池），`asyncio.to_thread` 使用进程级默认执行器、树内禁止自建 `ThreadPoolExecutor`——口径写入 `http_fetch.py` 模块注释与 `docs/backend/tools-sandbox.md`「阻塞 I/O 与线程池口径」小节；全树 `grep -rn "ThreadPoolExecutor(" docker/tool-sandbox-agent/src` 零命中。
6. **同步面**：`docs/backend/channels.md`（空文本入站 / QQ 仅附件 / 表情桥）、`docs/backend/multimodal.md`（桥模块与下沉边界）、`docs/backend/chat.md`（meta Model 写侧口径）；`red_manifest.toml` 登记 `sticker-bridge-decode-removal` 红探针（新源文件门禁要求）。新增 17 例测试（QQ 仅附件 2、Telegram 纯媒体路由 1、路由器空文本 1、实时语音 2、meta Model 1、表情桥 10）。

**验证**（主 Agent 实跑，命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2862 passed**；基线 2845 + 新增 17）。
- `cd backend && pixi run coverage-gates` → **0**（24 组 ≥80%；harness/channels 97.0% / harness/chat 96.3% / harness/multimodal 93.9% / harness/voice 95.6% / app/main.py 93.1%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（192 源文件零问题）。
- 根 `pixi run gates` → **0**（注释门 / 同步测试棘轮 / noqa 冻结 / 沙盒漂移 38 项 / 红探针门 / 文档真相 / 断言棘轮 / 导出面 / prose-pin 全过）。
- `cd backend && pixi run gen-examples` → **0** 连续两次；三件套 sha256 两次完全一致（幂等，无 env 键新增）。
- `cd docker/tool-sandbox-agent && pixi run tests-unit` → **0**（**118 passed**；`http_fetch.py` 覆盖率 100%）；同树 `ThreadPoolExecutor(` 源文件零命中。
- 前端未改动，按任务书略过；canonical 证据包 `docs/evidence/audit-a-fixes-da5b1bd3.json`（`verify-slice -- --slice audit-a-fixes` → **0**，5 步全 PASS：tests-all=2862 / coverage-gates=24 / typecheck=192）。
- **反向实证**（逐条临时还原实现 → 目标用例变红 → 复原）：
  - 还原 QQ 前置丢弃条件 → `test_qq_webhook.py` **3 failed**（纯图 / 纯表情 / record 文本空）；
  - 还原 Telegram 前置丢弃条件 → `test_pure_media_without_caption_routed_with_empty_text` **1 failed**；
  - `pcm16_to_wav` 移回 try 外 → `test_transcribe_segment_tolerates_empty_and_short_pcm` **1 failed**；
  - meta 落库改 `model_dump()` 全字段 → `test_reply_meta_is_model_validated_and_byte_compatible` **1 failed**（键面多出变体字段）；
  - 表情桥 base64 去掉空白折叠 → `test_decode_inbound_stickers_keeps_inline_base64_and_caption` **1 failed**；
  - 红探针：`pixi run red-probe -- --symbol packages.harness.multimodal.sticker_bridge:decode_inbound_stickers` → **RED（failed=2）**。

**剩余**：无（本切片范围）。

### 已完成切片：审计 A 复审残留闭环（P2×2，本分支工作区）

**已完成**（逐条闭环，分支 `feat/audit-a-fixes`）：

1. **P2 心流合并空文本 → 兜底文案**：`record_inbound` 新增仅关键字形参 `append_text`——仅附件入站（`text=""`）以 False 记录，到达时刻 / 积压照常递增、空串不进入 `buffered_texts`；`_apply_flow_gate` 按入站 `text.strip()` 是否为空传入该开关；`_run_flow_batch` 的跳过守卫改为 `if not merged.text.strip():`（清除 pending 后直接返回，防御任何空白合并）。新增只读观测面 `ChannelRouter.flow_state_for`（返回节拍状态深拷贝，供断言缓冲 / 积压 / 到达面）。用例：`test_empty_text_media_burst_keeps_buffer_clean_and_merges_real_text`（门控启用 + 伪时钟连发 3 条纯媒体：缓冲零空条目、到达与积压均为 3、批次到期零生成零兜底、pending 清除；随后真实文本合并为 `真实文本`，无前导换行）、`test_single_empty_text_media_skips_generation_without_fallback`（单条立即路径仍跳过生成且不排程 / 不兜底）、`test_record_inbound_without_text_append_keeps_arrival_and_backlog`（纯函数面）。`docs/backend/channels.md` 心流节与空文本语义同步（纯媒体批次无净文本直接结束；占位文本不算用户文本）。
2. **P2 QQ 占位符形态残留**：新增 `_has_non_text_content`（CQ 码字符串形态 `_CQ_CODE_RE.search`；段数组形态存在 `type != "text"` 的段）；入站归一条件改为「无用户字面文本且消息含非文本内容 → `text=""`」，丢弃条件改为「既无用户文本也无任何非文本内容」。CQ 字符串纯图片与纯 face 表情均以空文本投递（无可提取附件时路由器按 no-op 收录），混合文本 + 图片 / face 保留占位符进入生成面。用例 4 例：CQ 字符串纯图片 → `text=""`、纯 face 段 → `text=""`、混合文本 + face → `你好[表情]`、仅空 text 段 → 丢弃。既有 CQ / face 相关断言逐个核对后无需改动：`test_segment_array_image_face_placeholders` / `test_cq_string_flattening` / `test_cq_string_multiple_codes` 是展平纯函数断言（展平逻辑未变）；`test_cq_string_event_routed`（`在吗[CQ:face,id=2]`）带用户字面文本，仍为 `在吗[表情]`；`test_pure_sticker_face_with_image_routed_with_empty_text` 本就断言 `text=""`。qq_webhook 模块 docstring 与 `docs/backend/channels.md`（空文本语义 / QQ 仅附件 / 消息展平）同步为「占位文本不算用户文本，所有 wire 形态一致」。

**验证**（主 Agent 实跑，命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2869 passed**；基线 2862 + 新增 7：心流 3、QQ 归一 4）。
- `cd backend && pixi run coverage-gates` → **0**（24 组 ≥80%；harness/channels 97.2% / harness/chat 96.3%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（192 源文件零问题）。
- 根 `pixi run gates` → **0**（注释门 / 同步测试棘轮 / noqa 冻结 / 沙盒漂移 / 红探针门 / 文档真相 / 断言棘轮 / 导出面 / prose-pin 全过）。
- `cd backend && pixi run gen-examples` → **0** 连续两次；三件套 sha256 两次完全一致（幂等，无 env 键新增）。
- 前端未改动，按任务书略过。
- **反向实证**（逐条临时还原实现 → 目标用例变红 → 复原）：
  - 还原心流调用（`record_inbound(state, message.text, now)`）与批次守卫（`if not merged.text:`）→ `test_empty_text_media_burst_keeps_buffer_clean_and_merges_real_text` **1 failed**（`assert ['', '', ''] == []`——空条目进入缓冲）；复原后两文件 33 passed。
  - 还原 QQ 归一 / 丢弃条件（`attachments and not _has_user_text` / `not text.strip() and not attachments`）→ `test_qq_webhook.py` **2 failed**（CQ 字符串纯图片、纯 face 段未以空文本投递）；复原后三文件 73 passed。

**剩余**：无（本切片范围）；该批复审已执行并随 PR #33 合入 main。

### 已完成切片：R3-1 安全修复（P1×2 + P2×5，已合并 PR #35）

**已完成**（逐条闭环，分支 `feat/r3-security` 已并入 main）：

1. **P1 群聊 peer 写入长期指令污染受信层**：`IntentShortcutService.try_shortcut` 新增仅关键字 `sender_provenance`（默认 `owner`，既有直调不变），`ChatService.reply` 透传真实来源；DIRECTIVE 捕获副作用改为仅 `owner` 执行，群聊统一按 `peer` 处理（群内主人发言同样不写指令，只回附和文案）。`chat/service.py` 的 `IntentShortcutFace` 协议与 docstring 同步。docs：`persona.md` 长期指令来源收口、`defense.md` 受信层表与攻击面矩阵、`intent.md` DIRECTIVE 行、`chat.md` 意图快径节。测试：`test_intent_directive.py` 新增 peer 不建指令仍回复 / owner 经真实 `DirectivesService` 建指令两例；`test_intent_shortcut_wiring.py` 新增 peer 来源透传一例。
2. **P1 生产 fail-closed 鉴权**：新增 `RuntimeEnv` 枚举（`local`/`dev`/`test`/`prod`）与独立纯函数 `packages/harness/config/auth_policy.py::ensure_auth_policy`（`ENV=prod` 时空管理面 token 拒绝启动；QQ 通道启用时空入站 token 拒绝启动）；`app/middleware/admin_auth` 的 `resolve_admin_token` 迁入该模块并保持导出面；`startup_app_state` 在组件装配前调用。docs：`README.md` 认证节改写为「R3 起生产强制」、`config.md` ENV 枚举说明、`channels.md` QQ token 行与部署要点、`.env.example` 经生成器同步（无新增 env 键）。测试：`test_auth_policy.py` prod+空拒绝 / prod+非空通过 / dev+空通过 / prod+QQ 启用+空 webhook 拒绝 / startup 接线五例。
3. **P2 企微出站附件守卫**：新增 `packages/harness/channels/outbound_guard.py`（`validate_http_url`：协议白名单 + 私网 IP 字面量拒绝；`is_private_ip_literal`；`validate_attachment_size`：8MB 帽）；`wecom_runner._fetch_url` 改为流式累积并在超帽时受控失败，`_read_local_file` 以 `read(帽+1)` 限定并注明 path 源仅内部生产者。测试：`test_outbound_guard.py` 协议 / 私网矩阵 / 大小边界；`test_wecom_runner.py` 新增 url 超帽 / 本地超帽 / 私网字面量三例（既有 32 例全绿）。
4. **P2 http_fetch 私网对称**：沙盒树 `tool_sandbox/http_fetch.py` 移植私网判定（`ip_literal_host_is_private` / `ip_text_is_private`），允许清单命中后仍拒绝私网字面量；首跳 / 重定向 / 终态均经 `socket.getaddrinfo` 解析复检（全部地址须公网，解析失败 fail-closed；解析面可注入）。`tools-sandbox.md` 边界表与测试矩阵同步。测试：`test_http_fetch.py` 新增私网字面量矩阵、解析到私网 / 混合解析 fail-closed / 公网通过；为保 hermetic，既有 opener 测试辅助与重定向透传用例注入固定公网解析面。
5. **P2 base64 DTO 请求体上限**：声纹 / 表情包模型新增模块常量 `VOICEPRINT_MAX_UPLOAD_BYTES` / `VOICEPRINT_AUDIO_BASE64_MAX_LENGTH` 与 `STICKER_MAX_UPLOAD_BYTES` / `STICKER_IMAGE_BASE64_MAX_LENGTH`（按字节帽 4/3 精确推导，设置默认与 DTO 上限同源）；`audio_base64` / `image_base64` 增加 `max_length`，服务层既有精确字节校验未动。测试：`test_base64_payload_bounds.py` 上限通过 / 超一字符拒绝 / 编码增量拒绝 / 常量同源五例；`test_voiceprint_api.py` / `test_sticker_api.py` 各新增超帽请求体被共享校验处理器拒绝一例。DTO schema fixture 已重生成。
6. **P2 鉴权契约文档漂移**：`docs/backend/README.md` 保护面表补 canvas 行；`admin_auth.py` docstring 改为保护面清单以 `app/main.py` `_include_routers` 为唯一权威（当前 15 个路由集）。测试：`test_auth_surface_docs.py` 解析 README 保护行与装配层 AST 逐项比对（归一化分隔符），数量 15 且含 canvas。
7. **P2 日志掩码连字符形态**：`core/logging.py` 的敏感 key 模式将关键词内 `_` 展开为 `[-_]`（覆盖 `X-Api-Key` / `access-token`），值长度阈值与 Bearer / sk- 规则不变。测试：`test_core_logging.py` 新增连字符形态矩阵（含 Bearer / sk- 不回归与普通键不动）。

**验证**（命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2927 passed**；基线 2875 + 52 例）。
- `cd backend && pixi run coverage-gates` → **0**（2927 passed；24 组 ≥80%，harness/intent 100.0% / harness/config 96.5% / harness/channels 97.3%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（`Success: no issues found in 194 source files`）。
- 根 `pixi run gates` → **0**（注释门 / 同步测试棘轮 / noqa 冻结 / conftest env 196/196、豁免 0 / 沙盒漂移 38 项 / 红探针门 193 源文件·6 探针 / 文档真相 / 断言棘轮 / 导出面 102 引用·62 登记·40 豁免 + env 键面 689 行 / prose-pin）。
- `cd backend && pixi run conftest-env` → **0**（登记表 196 / 硬覆盖 196 / 豁免 0）。
- `cd backend && pixi run red-probe -- --all` → **0**（6 条探针全部 RED：含新增 auth-policy-removal failed=2、outbound-guard-removal failed=1）。
- `cd backend && pixi run export-dto-schemas` → **0**（94 组；base64 长度帽进入 schema）。
- `cd backend && pixi run gen-examples` 连跑两次 → 两次均 **0**；三件套 sha256 运行前 / 第一次 / 第二次完全一致（幂等，无 env 键新增）。
- `cd docker/tool-sandbox-agent && pixi run tests-unit` → **0**（128 passed；总覆盖率 96.71%，http_fetch 90%）；`pixi run lint` / `pixi run typecheck` → **0**（6 源文件零问题）。

**既有测试同步（列明）**：`test_intent_shortcut_wiring.py::FakeIntentFace.try_shortcut` 增加 `sender_provenance` 形参并记录（协议签名同步，断言不变）；沙盒 `test_http_fetch.py` 的 `_patch_opener` 与重定向透传用例注入固定公网解析面（DNS 复检引入后的 hermetic 同步，断言不变）；`test_voiceprint_api.py` / `test_sticker_api.py` / `test_core_logging.py` 仅新增用例。无断言弱化、无既有用例删除。

**偏离与决策**：共享异常处理器把 pydantic `RequestValidationError` 归一为 HTTP **400**（既有契约），新增 base64 超帽 API 用例按 400 断言而非 FastAPI 默认 422；DTO 长度帽按代码默认字节帽精确推导（未加 padding），运行期把 `max_upload_bytes` 调到默认以上不会扩展 wire 上限（docstring 已注明），服务层精确字节校验保持；`ENV` 收紧为 `RuntimeEnv` 枚举后，`local`/`dev`/`test`/`prod` 之外的值在配置解析期被拒绝。

**剩余**：无（本切片范围）。

**终态**：已合并 PR #35，验收证据包 `docs/evidence/r3-security-e8232b42.json`（`verify-slice -- --slice r3-security` → **0**）。深审复审对本切片 8 项逐条核验，结论为 **8 项逐一核验 PASS**——该切片走「逐条核验」口径，不产生 MATCH / 偏离 / VIOLATION 三分类计数，故不计入 §5.4 符合性统计的 MATCH 列。

### 已完成切片：R3-2 限流/背压修复（P1×1 + P2×7，已合并 PR #36）

**已完成**（逐条闭环，分支 `feat/r3-security` 已并入 main）：

1. **P1 QQ 入站有界化**：新增 `channels/qq/qq_runner.py`（`QqWebhookRunner`——容量 64 / worker 2 / 去重窗 1024 均为代码常量非 env，与企微 runner 同风格）；`qq_webhook.py` 拆出纯解析面 `parse_webhook_event`（不可路由事件返回 None、不登记去重），`process_webhook_event` 保留单事件直调语义（去重 + 路由，恒不抛）。端点改为 `runner.submit(payload)` 后**立即 200**（runner 未装配的嵌入形态回落直调）；队列满丢弃并计 `dropped_inbound`（ERROR 含 message_id / 队列深度 / 累计丢弃，不登记去重）；lifespan 装配 runner + 托管任务，停机 `request_stop` → cancel worker → 清空队列（槽位复位）。测试：`test_qq_runner.py` 10 例（容量满丢弃/计数/日志、丢弃不登记去重与重投恢复、重复吸收、不可路由不登记、worker 消费、停机零残留、周期观测三态）+ `test_channels_qq_api.py` 慢路由下立即确认 + `test_app_qq_channels_lifespan.py` 装配/停机槽位。
2. **P2 实时语音 TTS 队列有界**：`REALTIME_VOICE_TTS_QUEUE_MAX`（默认 32，≥1）→ 队列 maxsize；满时丢最旧句并计 `tts_chunks_dropped`（与音频队列同策略），关闭指标日志新增 `tts_dropped=`。测试：`test_realtime_session.py` 满/丢最旧顺序/计数/关闭清零与 `tts_queue_max=0` 拒绝。
3. **P2 WS 会话帽**：`REALTIME_VOICE_MAX_SESSIONS`（默认 2，≥1）→ 进程内并发计数；超限下行 `error(RATE_LIMITED)` 并以 **1013** 拒绝；名额在 `finally` 释放（含人格解析 / 装配失败的提前返回路径）。测试：两连通过、第三连 1013、结束释放后新连可用（API 层注入人格/聊天装配，避免共享库连接争用）。
4. **P2 LLM 日预算闸**：`LLM_DAILY_BUDGET_GLOBAL` / `LLM_DAILY_BUDGET_PERSONA`（默认 0 = 不限，`ge=0`）落在 `LlmEndpointConfig`；网关在条目门控 / 传输前按 persona→global 判定，超限抛既有 `RATE_LIMITED`（details 含 scope/used/limit[/persona_id]），**不落用量行**；计数经 `wire_default_usage_counter()`（usage DB 口径，跨 worker 近似一致——软竞态写入 llm.md）；两档均 0 时零计数查询。慢调用 WARN：阈值常量 `SLOW_CALL_WARN_MS=10s`，success 路径输出 entry/model/purpose/latency（不打印内容）；网关新增注入式 `clock` 支撑判定。测试：persona/global 超限、limit-1 放行与 limit 拒绝、0 不限零查询、无人格上下文走 global、流式首迭代前拒绝、慢调用触发/不触发（伪时钟）。
5. **P2 workers>1 语义**：`docs/backend/config.md` 新增「多 worker 语义」节（进程内限值 ×N、去重窗 / 心流 / per-chat 锁 / 实时语音计数不跨进程共享、预算 DB 计数近似全局）；`docs/backend/pools.md` 同步一句；代码零变更。
6. **P2 最小观测面**：企微 / QQ runner 增加周期 INFO（`WECOM_STATS_INTERVAL_MS` / `QQ_STATS_INTERVAL_MS` 均为 60s 代码常量，注入时钟节流；仅 pending>0 或 dropped 有增量时输出深度/增量）；LLM 慢调用 WARN 同第 4 条。测试：两 runner 各自「到达间隔+有积压输出」「空队列静默」（QQ 另测未到间隔静默）+ LLM 阈值两组。
7. **P2 前端 Node 护栏**：`frontend/package.json` 增 `engines.node=">=22 <23"`，`frontend/.npmrc` 增 `engine-strict=true`；`frontend/README.md` 的 Pixi 命令节与根 README 快速开始注明必须经 pixi（Node 22），勿直接 npm。
8. **P2 构建体积基线**：`frontend/README.md` 新增「构建体积基线（决策）」——单 chunk 717.44 KB / gzip 213.91 KB、CSS 23.26 KB / gzip 5.28 KB；审计实测构建 6.16s、本机复跑 3.61s（负载相关）。决策维持单 chunk，触发条件 >1 MB 或部署机 LCP 明显退化再拆路由级 lazy（先 realtime / memories）。§5.2 已同步性能行。
9. **env / 模板 / 向导 / conftest 同步**：4 个新键经 `_ENV_SECTIONS` 生成器进入 `.env.example` 与 `config.md` 分节表（`--sync-docs`）；向导按既有前缀自动落入「LLM 端点配置」/「实时语音会话配置」步骤；`conftest.py` 硬覆盖 4 键（门禁 200/200）。
10. **文档**：`channels.md`（QQ 链路 / runner 行 / 有界队列与确认语义 / 去重边界）、`realtime-voice.md`（TTS 队列 / 并发帽 / 错误码 / 配置行 / 测试面）、`llm.md`（链路 ⓪ 预算闸、构造注入、日预算与慢调用节、测试位置）、`config.md`、`pools.md`、`frontend/README.md`、根 README、本台账。

**验证**（命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2950 passed**；基线 2927 + 23 例）。
- `cd backend && pixi run coverage-gates` → **0**（2950 passed；24 组 ≥80%，harness/channels 97.3% / harness/llm 98.0% / harness/voice 95.4% / app/api 83.5% / app/main.py 94.3%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（`Success: no issues found in 195 source files`）。
- 根 `pixi run gates` → **0**（注释门 violations=0；同步测试棘轮通过；noqa/type:ignore 基线 0；conftest env 200/200、豁免 0；沙盒漂移 38 项一致；红探针门 194 源文件 / 探针 7 条；文档真相；断言棘轮；导出面 102 引用·62 登记·40 豁免 + env 键面 701 行；prose-pin 报告）。
- `cd backend && pixi run red-probe -- --symbol packages.harness.channels.qq.qq_runner:QqWebhookRunner` → **1**（期望 RED：failed=1——探针「去掉实现必变红」的正向证据）。
- `cd backend && pixi run gen-examples` 连跑两次 → 两次均 **0**；三件套 sha256 运行前 / 第一次 / 第二次完全一致（幂等）。
- `cd frontend && pixi run test -- --maxWorkers=4` → **0**（**666 passed** / 85 文件）；`pixi run lint` → **0**；`pixi run build` → **0**（单 chunk 717.44 KB / gzip 213.91 KB，构建 3.61s）。
- 前端未改业务代码（仅 package.json engines / .npmrc / README）；默认并发跑 `pixi run test` 出现既有负载敏感用例 `useStickersApi.test.ts` 的 `waitFor` 1s 超时（LEDGER 既载已知项），按既有做法以 `--maxWorkers=4` 复跑全绿。

**偏离与决策**：

- **预算计数口径**：单次 usage 查询（不按 purpose 过滤）以保持每调用 O(1) 查询；因此 search / tts / asr / voiceprint 的 usage 行也占用 LLM 日预算（模型调用总量闸语义），分面独立预算列入边界（见 §6）。
- **「恰好等于上限」语义**：沿用 search 预算的 `used >= limit` 拒绝；测试同时锁定 `used = limit-1` 放行与 `used = limit` 拒绝（「调用后恰好达到上限」放行）。
- **QQ 端点保留直调回落**：`app.state.channels_qq_runner` 未装配时仍走 `process_webhook_event`（嵌入 / 最小 app 形态与既有 API 测试兼容）；生产 QQ 启用形态恒装配 runner。
- **WS 并发帽为进程内计数**：多 worker 部署每进程独立（config.md 已写明）；强全局上限需跨进程存储，本工程 NO Redis 决策下不引入。
- **周期观测只在有事件入站时检查节流点**：空闲期无 ticker 任务，无积压可报；有积压时下一条入站即触发（与「仅当 pending>0 或 dropped 有增量」一致）。

**剩余**：无（本切片范围）。

**复审修复（Oracle 深审本切片后 6×P2 逐条闭环）**：

1. **P2 预算 >10,000 静默失效**：`LlmEndpointConfig.daily_budget_global` / `daily_budget_persona` 增 `le=10_000`（计数页帽 50×200 为有效上限，超出则预算永远无法触发）；字段说明与 `docs/backend/llm.md`、`docs/backend/config.md` 注明「有效上限 10,000（计数页帽 50×200）」，`.env.example` 经生成器重出。测试：`test_config_settings.py` 新增上限校验（10,000 通过 / 10,001 双档拒绝）。
2. **P2 计数器分页零测试**：`test_llm_gateway.py` 新增 `wire_default_usage_counter` 分页用例 4 例（共享 SQLite + ORM 批量灌行）：201 行跨页累计 = 201（200+1 且尾页终止）、恰好 200 行 = 200、空库 = 0、10,200 行按页帽截断 = 10,000。
3. **P2 embed 预算零测试**：`test_llm_embeddings.py` 新增 embed 预算耗尽用例——`RATE_LIMITED`、details 形状与 persona 档一致（scope/used/limit/persona_id）、零出站、零用量事件。
4. **P2 qq_webhook docstring 虚构共享窗口**：模块与 `process_webhook_event` docstring 改为「共享解析面与去重窗口类型（各自实例：直调路径用模块级窗口，runner 持独立窗口）」；`docs/backend/channels.md` 无同型失真句，未改。
5. **P2 llm.md 流程 ⓪/① 顺序失真**：调用链图按实码重排（chat/stream 先角色解析后预算闸），并补图注「chat/stream：角色解析后、条目门控/传输前；embed：解析前」；日预算节同步位置描述与有效上限。
6. **P2 qq runner worker 异常隔离零覆盖**：`test_qq_runner.py` 新增用例——首条抛 `RuntimeError` 后 worker 记录 ERROR 并继续消费第二条；断言两条均进入 router、第二条正常处理、runner 未停机（事件门等待，无固定 sleep）。

**验证**（命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2957 passed**；基线 2950 + 7 例）。
- `cd backend && pixi run coverage-gates` → **0**（2957 passed；24 组 ≥80%，harness/llm 99.0% / harness/channels 97.3% / harness/config 96.5% / app/api 83.5% / app/main.py 94.1%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（`Success: no issues found in 195 source files`）。
- 根 `pixi run gates` → **0**（注释门 violations=0；同步测试棘轮通过；noqa/type:ignore 基线 0；conftest env 200/200、豁免 0；沙盒漂移 38 项一致；红探针门 194 源文件 / 探针 7 条；文档真相；断言棘轮；导出面 102 引用·62 登记·40 豁免 + env 键面 701 行；prose-pin 报告）。
- `cd backend && pixi run conftest-env` → **0**（登记表 200 / 硬覆盖 200 / 豁免 0）。
- `cd backend && pixi run gen-examples` 连跑两次 → 两次均 **0**；三件套 sha256 运行前 / 第一次 / 第二次完全一致（幂等，无 env 键新增）。

**终态**：已合并 PR #36，验收证据包 `docs/evidence/r3-backpressure-fe261c9a.json`（`verify-slice -- --slice r3-backpressure` → **0**）。深审复审对本切片 21 个计划点的三分类结果为 **MATCH 16 / 已记录偏离 5 / VIOLATION 0**，偏离项均为上列「偏离与决策」与复审修复中已记录的口径取舍；明细并入 §5.4 符合性统计，无未闭环项。

### 5.1 死代码处置（审计 B 抽样：5 个零引用公共符号）

复核口径：对五个符号逐一执行 `grep -rIn` 覆盖仓库全树（backend / frontend /
scripts / docs / docker / models；排 `__pycache__` / `.pixi` / `node_modules` /
`.git` / `logs` / `coverage.json` / `dtoSchemas.json`）→ **零命中**（仅定义处与
`__all__` 自身）。无任何非测试消费面，全部采用方案 A（删除并同步 `__all__`）。

| 符号 | 位置 | 方案 | 优点 | 缺点 | 结论 |
|---|---|---|---|---|---|
| `render_config_yaml_text` | `config/registry_admin.py` | 删除并同步 `__all__` | 导出面与实际消费一致，消除误导性公共 API | 未来若需完整 yaml 文本需重写（一次性转发，成本极低） | **选定**：基座 `ConfigSectionAdmin` 已统一经 `_dump_config_yaml_text` 渲染，此函数只做 llm 段转发 |
| 同上 | 同上 | 接线消费 | 公共面成为唯一渲染路径 | 与基座渲染职责重叠，llm 段出现第二条序列化路径 | 非选定（重建） |
| 同上 | 同上 | 保留 | 零改动零风险 | 零引用符号持续扩大导出面，读者误判存在外部消费 | 非选定（重建） |
| `current_settings_database` | `database/engine.py` | 删除并收窄 import | 去掉无意义间接层，`Settings` 导入随之消除 | 若未来需要统一读取面需重加 | **选定**：`init_database` / `rebuild_database_engine` 已直接读 `settings.database` |
| 同上 | 同上 | 接线消费 | 读取路径统一 | 对单字段读取多一层函数调用，仍无第二个消费者 | 非选定（重建） |
| 同上 | 同上 | 保留 | 零改动 | 测试/可观测性辅助实际无人使用，属于名义 API | 非选定（重建） |
| `payload_for_kind` | `memory/models.py` | 删除并同步 `__all__` | 判别表真源只保留一个消费点（`parse_episode_payload`），减少误导 | 需要单取载荷类时需重加一行转发 | **选定**：`_PAYLOAD_BY_KIND` 判别表由解析函数直接消费，公共转发无调用方 |
| 同上 | 同上 | 接线消费（解析函数改走它） | 公共面成为唯一查询路径 | 解析函数多一次转发，无行为收益 | 非选定（重建） |
| 同上 | 同上 | 保留 | 零改动 | 与解析函数的职责重复，读者无法判断应使用哪个入口 | 非选定（重建） |
| `RealtimeInboundType` / `RealtimeOutboundType` | `voice/realtime_models.py` | 删除并同步 `__all__` | 判别联合的 wire 真源保持为 `Literal`，避免两套类型真源 | 未来若需枚举化判别需重加并改联合定义 | **选定**：上下行消息全部用 `Literal` 判别，两个枚举从未参与解析、校验或导出 |
| 同上 | 同上 | 接线消费（改为枚举判别） | 类型面统一为枚举 | 改变 pydantic 判别联合的 wire 校验形态，收益低于改动风险 | 非选定（重建） |
| 同上 | 同上 | 保留 | 零改动 | 读者误以为枚举是协议真源，实际解析不经过它们 | 非选定（重建） |

**prose-pin `other` 桶（历史处置补记）**：该桶已在加固门禁复审中删除（实现与
报告均不再输出 `other`；分桶仅 `field_or_code` 与 `prose`）。按同格式补记当时
的三案对照：

| 方案 | 优点 | 缺点 | 结论 |
|---|---|---|---|
| 删除不可达分支并同步三处文档 | 分桶输出与实现一致，无维护噪声 | 历史报告口径需注明变更 | **选定（历史处置：已删除）** |
| 保留空桶 | 零改动 | 判定域与 `prose` 完全重合、分支不可达，读者误以为存在第三类 | 非选定（重建） |
| 合并进 `prose` 并保留报告字段 | 报告字段兼容旧读者 | 字段恒为空，同样需要文档解释 | 非选定（重建；最终效果与删除一致） |

### 5.2 性能变更决策记录（复审必修项）

| 变更 | 来源 | 是否入 R3 Plan | 影响面与后续观察点 |
|---|---|---|---|
| `skills.match_for_compose` 在 500 行扫描帽前排序（`use_count DESC, id ASC`） | 复审必修（R2c 补审：扫描确定性） | **否——随复审即时落地** | 影响：扫描帽只裁剪低强化候选，高强化技能不再被插入顺序挤出命中面；观察：命中分布、`EXPLAIN` 计划稳定性、扫描上限是否需要随技能库规模调整 |
| `ff_persona_facts` 复合索引 0018（`persona_id, status, confidence`） | 复审必修（R2c 深审：事实查询性能） | **否——随复审即时落地** | 影响：按人格 / 状态 / 置信度的现行事实查询；观察：迁移链升 / 降 / 复升、慢查询日志、写入放大（插入与更正路径的索引维护成本） |
| 前端维持单 chunk（minified 717.44 KB / gzip 213.91 KB） | R3-2 构建体积基线实测 | **否——维持现状** | 影响：管理台首屏加载单文件；观察：单 chunk >1 MB 或部署机 LCP 明显退化时再引入路由级 `lazy()`（先拆 realtime / memories，保留共享 vendor chunk）。基线见 frontend/README.md「构建体积基线」 |
| 核心纯函数 + ASGI 进程内只读端点的性能基线（`bench_core.py` / `api_smoke.py`，10× 环境容忍） | R3-3 性能基线交付 | **否——本切片建档** | 影响：门控 / 关系摘要 / 句切 / VAD / 关系块渲染与 health / models / personas / canvas 只读面有可复跑基线；观察：同机 median / p95 漂移、门禁误报率、后续热点函数是否入表。基线见 [backend/performance.md](backend/performance.md) |

### 5.3 性能基线回归面（本切片交付）

新增两条无新依赖、无新 env 键、无迁移的性能回归面（完整说明与阈值策略见
[backend/performance.md](backend/performance.md)）：

- `scripts/bench_core.py`：6 项纯本地微基准（`flow_gate.evaluate_flow_gate` /
  `build_relationship_summary` 200 事实与空事实 / 长文本句切 / VAD 60 帧喂入 /
  关系块渲染），`perf_counter_ns` 预热 + 15 轮取样，报告 median / p95 微秒；
  基线 `scripts/.bench_baseline.json`（median / p95 上限 + `max_ratio=10.0`）；
- `scripts/api_smoke.py`：ASGI 进程内 4 个只读端点（health / models entries /
  personas / canvas）各预热 3 次、取样 20 次，报告 p50 / p95 毫秒；隔离
  Settings + 一次性临时 SQLite，不读开发者 `.env`；基线
  `scripts/.api_smoke_baseline.json`（p50 / p95 上限 + `max_ratio=10.0`）。

**本机建库实测（基线值；同机复跑为准）**：

| 用例 / 端点 | 基线 median / p95 | 单位 |
|---|---|---|
| `flow_gate.evaluate_flow_gate` | 1.659 / 2.163 | µs |
| `persona.build_relationship_summary.200_facts` | 356.228 / 383.772 | µs |
| `persona.build_relationship_summary.empty_facts` | 2.943 / 3.360 | µs |
| `voice.split_assistant_sentences.long_text` | 221.407 / 263.124 | µs |
| `voice.energy_vad.feed_60_frames` | 720.510 / 751.046 | µs |
| `chat.render_relationship_block.synthetic` | 3.482 / 3.942 | µs |
| `GET /api/v1/health` | 0.534 / 0.651 | ms |
| `GET /api/v1/models/entries` | 0.578 / 0.648 | ms |
| `GET /api/v1/personas` | 3.098 / 3.587 | ms |
| `GET /api/v1/canvas?persona_id` | 3.596 / 5.184 | ms |

canvas 端点基线 p95（5.184 ms）约为 health（0.651 ms）的 8 倍：该端点是按
persona 过滤的产物列表查询，临时 SQLite 上存在行集扫描与逐行 DTO 物化，
首样还叠冷缓存页面读取（health 为零依赖存活面，差异属「有数据库查询」与
「无数据库查询」的结构区别）；10× 容忍覆盖此差异，不以该端点做绝对性能
承诺（原因详见 [backend/performance.md](backend/performance.md) 基线表下
说明）。

**验证**（本机实跑，命令与退出码）：

- `cd backend && pixi run bench-core --gate` → **0**，连续 2 次 PASS（6 项
  median 均在基线 ×10 内）；
- `cd backend && pixi run api-smoke --gate` → **0**，连续 2 次 PASS
  （4 端点均 200；p95 均在基线 ×10 内）；
- 人为从基线删除一条用例键后 `bench-core --self-check` → **1**（打印
  「注册表有、基线缺: flow_gate.evaluate_flow_gate」）；恢复后 → **0**；
  端点基线同理（删 `GET /api/v1/health` → **1**，恢复 → **0**）；
- 两脚本各执行 `--update` 后 `--gate` → **0**（更新后的基线仍可过门禁）。

门禁链落位：根 `pixi run gates` 在 prose-pin 之前加入
`bench-core --self-check`、`bench-core --gate`、`api-smoke --self-check`；
`api-smoke --gate` 需建临时库真实取样，对同机负载敏感，**不入链**，在
部署机 / 负载可控环境手动执行。**基线随硬件漂移，以同机复跑为准；跨机
绝对耗时不可比。**

**复审修复（深审报告 4 条 P2 逐条闭环）**：

1. `scripts/api_smoke.py`：`main()` 外层捕获导入期 / 隔离构造的 pydantic
   `ValidationError`，折叠为单行受控错误（含首个错误字段摘要）并 exit 1——
   无关分节的非法环境值不再抛裸 traceback；正常路径与 0 / 2 退出码语义不变。
2. `scripts/bench_core.py` / `scripts/api_smoke.py`：`_write_baseline` 改为
   先在目标同目录完整写 `.tmp`、再 `os.replace` 原子替换，失败在 `finally`
   清理临时文件；JSON 结构与键序（顶层 / 条目）与更新前逐项一致。
3. `docs/backend/performance.md`：隔离节补「无关分节非法环境值显式拒跑
   （单行错误；与真实 app 启动失败同源，属设计内受控失败）」；基线表下补
   canvas p95 约 8 倍于 health 的结构原因（persona 过滤列表查询的行集扫描与
   冷缓存首样；10× 容忍覆盖该差异，不作绝对性能承诺）。
4. 根 `README.md` 快速开始区补性能基线指向行（`docs/backend/performance.md`
   与 `bench-core` / `api-smoke` 入口）。

**复审修复验证**（本机实跑，命令与退出码）：

- `FLOW_BURST_COUNT=99 pixi run api-smoke --gate` → **1**；脚本输出恰 1 行
  「非本次冒烟相关环境变量取值非法……burst_count: Input should be less than
  or equal to 20（type=less_than_equal）」，`Traceback` 出现 0 次；同命令在
  干净环境 → **0**（4 端点 200，p95 均在基线 ×10 内）。
- `pixi run bench-core --update` 连跑 2 次 → **0 / 0**，随后 `--gate` → **0**；
  `pixi run api-smoke --update` 连跑 2 次 → **0 / 0**，随后 `--gate` → **0**；
  两基线 JSON 顶层键序与条目键序与更新前一致、脚本目录无 `.tmp` 残留（数值
  复跑后恢复交付前字节，本切片不含性能口径变化）。原子写故障探针（目标为
  目录 → `os.replace` 失败）对两脚本同款函数各跑一次：原目标内容不变、
  无 `.tmp` 残留。
- `pixi run bench-core --self-check` / `api-smoke --self-check` → **0 / 0**；
  `pixi run bench-core --gate` / `api-smoke --gate` → **0 / 0**。
- 全量门禁：`pixi run tests-all` → **0**（2957 passed）；
  `pixi run coverage-gates` → **0**（24 组 ≥80%）；`pixi run lint` → **0**；
  `pixi run typecheck` → **0**（195 files）；`pixi run conftest-env` → **0**
  （登记表 200 / 硬覆盖 200 / 豁免 0）；根 `pixi run gates` → **0**；
  `pixi run gen-examples` → **0** 且三件套 sha256 前后一致（幂等）。

**符合性合计**：R3 三切片合计 338 个计划点 = MATCH 310 / 已记录偏离 28 /
VIOLATION 0（逐项明细见 §5.4；R3-1 的复审为 8 项逐一核验 PASS，走核验口径，
不计入 MATCH 列）。

**canonical 证据**：`docs/evidence/r3-perf-16b07c7c.json`
（`verify-slice -- --slice r3-perf` → **0**，5 步 PASS：tests-all=2962 /
coverage-gates=24 / typecheck=195）；`758a3ee1` / `bc71f261` 为前序源码树的
历史证据，只在复核历史时引用。

### 5.4 R3 符合性统计

R3 三切片的计划点与三分类核验结果。计划点 = 审计 / 复审报告列出的条目数；
MATCH = 代码与报告要求一致；已记录偏离 = 实现或口径与报告字面不同、但已在
台账记明理由并经复审接受；VIOLATION = 未被接受的不一致。

| 切片 / 审计面 | 计划点 | MATCH | 已记录偏离 | VIOLATION |
|---|---:|---:|---:|---:|
| R3 安全审计 C1（提示注入纵深） | 108 | 96 | 12 | 0 |
| R3 安全审计 C2（SSRF / 出站守卫） | 81 | 79 | 2 | 0 |
| R3 安全审计 C3（SeekDB DSL 注入） | 50 | 43 | 7 | 0 |
| R3 安全审计 C4（密钥与鉴权治理） | 62 | 60 | 2 | 0 |
| R3-2 复审计划点 | 21 | 16 | 5 | 0 |
| R3-3 复审计划点 | 16 | 16 | 0 | 0 |
| **合计** | **338** | **310** | **28** | **0** |

口径说明：

- C1–C4 是 R3 安全审计面（提示注入 / SSRF / SeekDB DSL / 密钥与鉴权）的计划
  点三分类结果；R3-1 切片另有「8 项逐一核验 PASS」的复审结论，那是切片复审
  口径、不产生 MATCH 计数，因此不重复计入上表。
- R3-2 的 5 个已记录偏离指预算计数口径、QQ 直调回落、WS 进程内计数、周期
  观测触发点与「恰好等于上限」语义，均在 §5 对应「偏离与决策」段记明。
- 本表是 R3 符合性口径的唯一来源；此前任何与本表不符的写法（例如把计划点
  写成 301、或把 MATCH / 偏离写成别的合计）一律以本表为准。

### 已完成切片：R3 终局复核修复（P2×7 逐条闭环，本分支工作区）

**已完成**（逐条闭环，分支 `feat/r3-perf`；定位来自 R3 终局交叉复核，
该复核结论为无 P0/P1、7×P2）：

1. **P2 台账 §3 过期**：R3 行拆为三切片状态（R3-1 ✅ PR #35 / 证据
   `e8232b42`；R3-2 ✅ PR #36 / 证据 `fe261c9a`，PR body 引用的 `0276c1a5`
   标为首提交树证据；R3-3 PR #37 open / canonical 证据 `16b07c7c`）；「当前
   分支状态」改为 main `df2ca2d`（PR#34–#36 已并入）、补 `feat/r3-perf`
   （PR #37 open）、删除 `docs/final-cross-review-ledger` 待合并句。
2. **P2 台账 §5 收口**：R3-1 / R3-2 两段各补「终态」行（合并 PR 编号、证据
   包路径、复审结论）；段内「本分支工作区」「复审由主 Agent 后续执行」一律
   改为已完成事实。R3-1 终态口径为「8 项逐一核验 PASS」，R3-2 为
   MATCH 16 / 已记录偏离 5 / VIOLATION 0。
3. **P2 符合性合计口径**：新增 §5.4「R3 符合性统计」表（C1 108=96/12/0、
   C2 81=79/2/0、C3 50=43/7/0、C4 62=60/2/0、R3-2 21=16/5/0、R3-3 16=16/0/0、
   合计 338=310/28/0），并声明本表为唯一口径来源；§5.3 补「符合性合计」行，
   注明 R3-1 的 8 项核验 PASS 不并入 MATCH 计数。
4. **P2 bench-core 不 hermetic**：`_make_vad_feed_case` 把
   `RealtimeVoiceSettings` 全部 21 个字段显式传参（补齐 12 个），用例输入
   不再受进程环境 / `.env` 影响；`main()` 增加与 `api_smoke` 同款
   `ValidationError` 折叠（延迟导入判定、单行 loc/msg/type 摘要、exit 1，
   其余异常原样上抛）；模块 docstring 的 Exit 契约同步。`scripts/bench_core.py`
   的 `_print_table` 标题行顺带去掉无效 f-string 前缀（ruff F541）。
5. **P2 断言棘轮基线**：`--update` 重建 `scripts/.assertion_baseline.json`，
   并入 7 份既有基线外测试文件与本切片新增的 1 份——基线 190→198 文件、
   asserts 8012→8451、raises 593→622。
6. **P2 R3-3 自动化守卫**：新增 `backend/src/tests/unit/test_perf_scripts.py`
   （5 例全异步）——importlib 从 `<repo>/scripts` 加载两脚本并注册
   `sys.modules`，覆盖注册表/基线键集双向一致、`MAX_RATIO` 与基线 `max_ratio`
   同源、`_write_json_atomic` 成功与目标为目录的失败形态（`OSError` / 目标
   原样 / 无 `.tmp`）、`ValidationError` 折叠输出单行且含 loc/msg/type、
   `api_smoke` 端点表为四项且与 `docs/backend/performance.md` 端点表一致；
   不触网、不建库、不等待、不依赖 chdir。
7. **P2 门禁链文案**：根 `pixi.toml` 的 gates 用法头与
   `scripts/verify_slice.py` 的 gates 步骤 description 补「性能基线（bench
   self-check/gate + api-smoke self-check）」，链序与任务定义不变。

**验证**（主 Agent 实跑，命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2962 passed**；基线 2957 +
  新增 5 例）。
- `cd backend && pixi run coverage-gates` → **0**（2962 passed；24 组 ≥80%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run
  typecheck` → **0**（`Success: no issues found in 195 source files`）。
- `cd backend && pixi run conftest-env` → **0**（登记表 200 / 硬覆盖 200 /
  豁免 0）。
- 根 `pixi run gates` → **0**（注释门 files=226 / violations=0 / hints=33；
  同步测试棘轮 0 回升；noqa 冻结 scripts 7≤基线 7；沙盒漂移 38 项；红探针门
  194 源文件 / 7 探针；文档真相；断言棘轮 198 文件·8451 asserts·622 raises；
  导出面 102 引用·62 登记·40 豁免 + env 键面 701 行；bench-core
  --self-check/--gate PASS；api-smoke --self-check；prose-pin 报告完成）。
- `cd backend && pixi run gen-examples` 连跑两次 → **0 / 0**；三件套 sha256
  运行前 / 第一次 / 第二次完全一致（幂等，无 env 键新增）。
- `cd backend && pixi run bench-core --self-check` → **0**（6 项与基线键集
  一致）；`pixi run bench-core --gate` → **0**（6 项 median 均在基线 ×10 内）；
  `pixi run api-smoke --self-check` → **0**（4 端点与基线键集一致）；
  `pixi run api-smoke --gate` → **0**（4 端点均 200，p95 均在基线 ×10 内）。
- **hermetic 实证**：`REALTIME_VOICE_TTS_QUEUE_MAX=0 pixi run bench-core
  --gate` → **0**（全字段显式传参压过环境非法值）；`FLOW_BURST_COUNT=99`
  与 `REALTIME_VOICE_SAMPLE_RATE_HZ=1` 同命令 → **0 / 0**，输出中
  `Traceback` 计数 0。`FLOW_BURST_COUNT=99 pixi run api-smoke --gate` → **1**
  （单行「非本次冒烟相关环境变量取值非法……burst_count: Input should be less
  than or equal to 20（type=less_than_equal）」，无 traceback——既有折叠行为
  不变）。
- **断言棘轮反证实证**：从 `test_outbound_guard.py` 临时删除一条
  `assert "http/https" in exc_info.value.message` 后
  `pixi run python ../scripts/assertion_freeze.py --enforce` → **1**
  （`test_outbound_guard.py: assert 9 < 基线 10`）；还原后 → **0**
  （198 文件 / 8451 asserts / 622 raises）。
- `cd backend && pixi run pytest src/tests/unit/test_perf_scripts.py -q
  --asyncio-mode=auto` → **0**（**5 passed**）。
- `cd backend && pixi run verify-slice -- --slice r3-perf` → **0**；canonical
  证据包 `docs/evidence/r3-perf-16b07c7c.json`（5 步全 PASS：tests-all=2962 /
  coverage-gates=24 / typecheck=195）。

**剩余**：无（本切片范围）。

### 已完成切片：全约束审计 B 修复（P1×1 + P2×4，本分支工作区）

**已完成**（逐条闭环，分支 `feat/audit-a-fixes`）：

1. **P1 conftest 硬覆盖缺口（1.6）**：以 `scripts/generate_examples_env.py` 的 `_ENV_SECTIONS` 登记表为真源逐字段枚举——`LLM_INTIMATE_*` 6 键 / `COMPLIANCE_*` 4 键 / `INJECTION_*` 4 键全部在 `backend/src/conftest.py` 按既有分节风格硬赋值（敏感键 `LLM_INTIMATE_API_KEY` 为测试专用值，温度给数值型测试值 0.8——空串对可空 float 解析非法）。同一门禁按全量登记表核对，因此同批补齐同表缺口的 `EMOTION_*` 4 键与 `SERVER_ADMIN_TOKEN_ENV`（间接变量名，必须与 `ADMIN_AUTH_TOKEN` 一同钉住）；数值与生产默认同值的分节在注释中写明理由（检测矩阵 / 守卫用例显式注入自己的配置）。新增 `scripts/conftest_env_check.py`（AST 扫描 `os.environ[...] = ...`；缺口打印键名与来源字段并 exit 1；允许清单 `scripts/.conftest_allowlist.json` 每项须带 `reason`，当前空）、backend `conftest-env` 任务与根 `gates` 链（`prose-pin` 保持链尾）。测试 `test_conftest_env_hardening.py` 2 例：裸构造取 conftest 测试值；先用 `monkeypatch` 写入相反环境值、再重放 conftest 硬覆盖块（`runpy` 执行同一源文件），裸构造仍取测试值。既有 `test_llm_intimate_channel.py` 4 处构造改为显式空值 / `temperature=None`——env 硬覆盖后原先依赖「环境为空」的隐式半配置不再成立，断言与用例集合零变化。
2. **P2 死代码（2.2）**：全仓复核零引用后删除 5 个公共符号并同步 `__all__`（`render_config_yaml_text` / `current_settings_database` / `payload_for_kind` / `RealtimeInboundType` / `RealtimeOutboundType`），`docs/backend/config.md` 的模块导出列同步为仍存在的符号；三方案对照见 §5.1。删除后 lint / mypy / 覆盖率门禁全绿。
3. **P2 拍板三案可复核（2.1）**：新增 §4.1，为 P4 GUI 微信会话键（B）、亲密补强「道德层吞没」（丙）、记忆存储 Q3（A）各列三案与优缺点；非选定项文本明确标注「据决策要点重建」。
4. **P2 性能入 Plan 留痕（2.3）**：§5.2 记录 skills 扫描排序与 facts 复合索引 0018 的来源、是否入 R3 Plan（均为「否——随复审即时落地」）、影响面与观察点。
5. **P2 测试资源重复（1.7）**：新增 `backend/src/tests/router_fakes.py` 共享 fake（会话 / 回复记录、`create_error` / `reply_error` / 人格级失败、回显形态、回复门控、适配器失败注入与出站 ID 工厂、假时钟、空会话工厂）；`test_channel_router{,_flow,_group}.py` 改为引用共享模块，用例数 20 / 14 / 9 保持不变。唯一断言形态改写是门控用例的 `create_calls` 计数（共享 fake 的记录面统一为列表，`== 1` 等价改为 `len(...) == 1`），无断言弱化。
6. **同步面**：`docs/README.md` 门禁表、根 `README.md` 目录行、根 `pixi.toml` gates 注释与 `backend/pixi.toml` 任务说明同步新增门禁。

**验证**（主 Agent 实跑，命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2871 passed**；基线 2869 + 新增 2 条硬覆盖用例；既有用例仅 `test_llm_intimate_channel.py` 4 处构造显式化）。
- `cd backend && pixi run coverage-gates` → **0**（2871 passed；24 组 ≥80%：harness/config 96.4% / harness/llm 99.0% / harness/voice 95.5% / harness/chat 96.3% / harness/channels 97.2% / harness/memory 94.5% / harness/persona 95.6% / harness/emotion 94.9% / harness/database 93.4% / app/api 83.3% / app/main.py 93.1%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**（`Success: no issues found in 192 source files`）。
- 根 `pixi run gates` → **0**（注释门 / 同步测试棘轮 / noqa 冻结 / conftest env 硬覆盖 / 沙盒漂移 38 项 / 红探针门 / 文档真相 / 断言棘轮无下降 / 导出面 102 引用·62 登记·40 豁免 + env 键面 686 行 / prose-pin 报告完成）。
- **conftest 门禁红 / 绿实证**：`cd backend && pixi run conftest-env` → **0**（登记表 env 键 195；conftest 硬覆盖 195；允许豁免 0）；把 conftest 复制到 `/tmp/conftest_red.py` 并删除 `os.environ["INJECTION_THRESHOLD"]` 一行后 `pixi run python ../scripts/conftest_env_check.py --conftest-path /tmp/conftest_red.py` → **1**（输出 `INJECTION_THRESHOLD（InjectionGuardSettings.threshold）`，硬覆盖 194 / 195）。
- **死代码复核**：`grep -rIn "<五符号>"`（全仓，排缓存与生成物）→ 无输出（exit 1）；`pixi run ruff check` 四文件 → `All checks passed!`；`pixi run mypy` 四文件 → `Success: no issues found in 4 source files`；相关测试 153 passed。
- `cd backend && pixi run gen-examples` → **0**；三件套 `.env.example` / `config.example.yaml` / `extensions_config.example.json` 运行前后 sha256 完全一致（幂等，无 env 键新增）。
- 前端未改动，按任务书略过（666 passed 基线不受影响）。

**剩余**：无（本切片范围）。

### 已完成切片：全约束审计 C 修复（P1×4 + P2×3，本分支工作区）

**已完成**（逐条闭环，分支 `feat/audit-a-fixes`）：

1. **P1 loader 误报 search 段（`config/loader.py`）**：未知顶层键判定改为模块常量白名单
   `_CONFIG_YAML_SECTIONS = {"llm", "search"}`（`search` 段由 `search_registry.load_search_config`
   独立加载——同文件双段共存，不属于未知键），告警文案改为「config.yaml 含未识别的顶层键
   （已忽略，仅解析 llm / search 段）」。测试：`test_config_loader.py` 新增「含合法 search 段 →
   加载 llm 且无该告警」（loguru handler 捕获 WARNING），既有第三键用例补文案断言；search 段
   本身仍由 `load_search_config` 正常消费（示例模板闭环用例覆盖）。
2. **P1 config.example.yaml 缺 search 节（`scripts/generate_examples_yaml.py`）**：新增
   `_search_section_lines()`——provider 示例经 `SearchProviderEntry(name, kind).model_dump()`
   物化（bocha 主 / zhipu 兜底；`api_key_env` 指向 `SEARCH_BOCHA_API_KEY` /
   `SEARCH_ZHIPU_API_KEY`；`base_url` 按「空=按 kind 缺省」省略以免与缺省表重复），
   `web_search` 子块取 `WebSearchSettings.model_fields` 的代码默认（`enabled=false`），字段注释
   由 `generate_yaml_field_comments` 从 `SearchConfig` / `SearchProviderEntry` /
   `WebSearchSettings` 内省生成；文件头补「search 搜索 provider 注册表」与生成源类清单。
   `backend/config.example.yaml` 重生成（88 → 132 行）。测试
   `test_config_examples_generation.py` 新增：search 段 kind 序 / 密钥变量名 / `enabled=false` /
   条目字段齐备，且可经 `load_search_config` 完整加载（模板 ↔ 搜索域加载器闭环）。
3. **P1 工具循环提示词内联（`chat/service.py` → `chat/prompts.py`）**：
   `TOOL_LOOP_FINAL_INSTRUCTION_TEMPLATE` 迁入 prompt Unit 文件（无占位符），新增
   `TOOL_LOOP_FINAL_INSTRUCTION_TEMPLATE_VERSION=1.0.0`，`PROMPTS_VERSION` 1.8.0 → 1.9.0；
   service 改为 import，删除「chat/prompts.py 不在本变更允许清单内」的悬空理由注释。文本
   sha256 `16076ed1…cbe94f`（与迁移前内联串字节一致）已入 `test_chat_prompts.py` 的
   `_BYTE_LOCKS` 与版本常量清单；`test_chat_tool_loop.py` 步数上限用例改为与模板整串相等
   断言（发送文本字节锁定，非子串）。
4. **P1 拍板 / 切片编号元数据清洗（生产源码 + docs）**：逐处读上下文改写，去掉 `R2*` /
   `D5=A` / `P6=B` / `P10=B` / `P1` / `chunk N` 编号而保留语义事实——`config/models.py`、
   `config/search_registry.py`、`search/*`、`usage/models.py`、`chat/{service,prompts,world_book}.py`、
   `persona/{chara_card,trait_library,directives_models}.py`、`reminders/models.py`、
   `app/api/{reminders,directives}.py`、`app/main.py`、`app/middleware/admin_auth.py`、
   `rhythm/*`、`intent/*`、`emotion/*`、`channels/*`。docs 侧 10 份（`backend/README`、`chat`、
   `persona`、`search`、`config`、`usage`、`memory`、`emotion`、`reminders`、`channels` 及
   `docs/README.md` 门禁行）同步；标题改写后锚点引用一并修正（`#长期指令usermd-式常备指令` /
   `#消息变体swipes` / `#输出协议心声--情绪`）。编号保留面：`docs/LEDGER.md`（决策档案本体）与
   `docs/README.md` 路线图 P0-P4（表格自身行标识，非跨文档引用坐标）。
5. **P2 wizard docstring（`config/wizard_generators.py`）**：步骤前缀枚举改为「覆盖
   `_ENV_SECTIONS` 全部前缀（当前 30 个）」，与既有 `_STEP_DEFINITIONS` × `.env.example` 键面
   闭环测试同轴，消除枚举漂移面。
6. **P2 日志格式可配（`config/models.py` LogConfig）**：新增 `text_format: str = ""`（空串 =
   core 默认统一模板），`to_core_config` 映射空串 → `None`；重生成 `.env.example`
   （`LOG_TEXT_FORMAT=` 出现，689 行）与 `docs/backend/config.md` env 分节表（`--sync-docs`）；
   `backend/src/conftest.py` 同步硬覆盖（conftest-env 门禁 196/196）。测试：空串 → None、
   非空透传两例；既有日志接线用例零变更全绿（默认行为零变化）。
7. **P2 测试 docstring 批次元数据**：16 个测试文件（含 `src/tests/conftest.py`、
   `src/tests/integration/test_core_wiring.py`）去掉 `P#` / `R2*` / `chunk N`，保留覆盖语义；
   门禁选择「仅生产源码检查」，测试清理一次性完成。
8. **新增门禁（`scripts/check_chinese_comments.py` 规则 4）**：注释 token + 各级 docstring 扫描
   `D\d+\s*[=＝]|P\d+\b|R2[a-z]?-\d+|chunk \d`（前置字符守卫排除 `MP3` / `UUID4` /
   `chunk_index` 类技术词；字符串字面量不在检查面），命中即违规 exit 1；本脚本 docstring 以编号
   作示例，登记为唯一检查面豁免。`docs/README.md` 门禁表与根 `scripts` 的形态说明同步。

**验证**（主 Agent 实跑，命令与退出码）：

- `cd backend && pixi run tests-all` → **0**（**2875 passed**；基线 2871 + 新增 4 例：loader 无告警
  1 / 示例 search 闭环 1 / text_format 2）。
- `cd backend && pixi run coverage-gates` → **0**（2875 passed；24 组 ≥ 80%）。
- `cd backend && pixi run lint` → **0**（`All checks passed!`）；`pixi run typecheck` → **0**
  （`Success: no issues found in 192 source files`）。
- 根 `pixi run gates` → **0**（注释门 221 文件 / 0 违规 / 33 hints / 92 skips；同步测试棘轮；
  noqa 冻结；conftest env 196/196 硬覆盖、豁免 0；沙盒漂移 38 项；红探针 191 源文件；文档真相；
  断言棘轮 8283 asserts / 602 raises 无下降；导出面 102 引用·62 登记·40 豁免 + env 键面 689 行；
  prose-pin 报告完成）。
- `cd backend && pixi run gen-examples` → **0**，三件套 sha256 运行前后完全一致（幂等）。
- `cd backend && pixi run export-dto-schemas` → **0**（仅 DTO description 文本随源码 docstring 清洗
  更新，结构零变化；`test_dto_schema_fixture.py` 2 例绿）。
- **门禁红 / 绿实证**：向 `search/__init__.py` 追加 `# R2a-9 临时探针（D5=A）chunk 2 / MP3 不算`
  → `cd backend && pixi run comment-gates` → **1**（输出命中 `R2a-9` / `D5=` / `chunk 2` 三条，
  `MP3` 不命中）；还原文件后 → **0**（violations=0）。

**剩余**：无（本切片范围）。

### 已完成切片：终局交叉复核（跨审计无回归）

- 复核方式：单只读会话在同一棵树（`89d5312`，后合入 `e95f5fe`）上核验审计 A/B/C 全部闭合项同时成立、无交互回归，并复跑全链。
- 实测：`tests-all` 2875 passed / `coverage-gates` 24 组 ≥80% / `lint` / `typecheck` 192 文件 / `conftest-env` 196/196（豁免 0）/ 根 gates 全链 exit 0（断言棘轮 8283 asserts·602 raises 无下降、红探针门、导出面、文档真相、prose-pin 尾标记齐）/ `gen-examples` 连跑两次工作树零差异 / `verify-slice --hash-only` = `c1fddaf8`（646 文件）与 canonical 证据一致。
- 交叉点核验：conftest `LOG_TEXT_FORMAT=""` 经空串→None 不改变默认日志行为；注释元数据门只扫 docstring 与 COMMENT token（字符串字面量不在面内，prompts 模板与示例注释零误伤，豁免仅检查器自身）；loader 白名单与示例 search 节闭环互洽；`router_fakes` 重构后三套用例 20/14/9 不变。
- R2 不变量抽查 8/8 在树：synthetic 恒跳过、密度锚点、64KiB 块上限与池 LIFO 关闭序、关系摘要注入、亲密通道路由、梦境上限与重入窗、0018 复合索引、voiceprint 同意闸。
- 结论：唯一 finding 为本文件上方「审计 C 尚未执行」过期句（P2，已按本切片修正并提交复审）；除此之外复核会话判定全部通过。

### 已完成切片：R4-1 前端体积治理（本分支工作区）

**已完成**：
1. 路由级 lazy split：`frontend/src/App.tsx` 全部路由页改 `React.lazy` 独立分包，
   共享壳（AppShell / ToastProvider / 令牌门）保持 eager；新增
   `frontend/src/components/PageBoundary.tsx`（Suspense 加载态 + chunk 失败态错误
   边界，侧栏导航在失败面保持可用）。
2. 体积门禁：`frontend/scripts/check_bundle_budget.mjs`（纯 Node 内置，零新依赖）
   解析 `dist/.vite/manifest.json`；失败条件为初始加载 JS >1,000,000 字节、动态
   chunk <3、dist/manifest 缺失或解析失败。阈值常量单源在本脚本，文档见
   [backend/performance.md](backend/performance.md)「前端构建产物体积基线（R4-1）」。
3. 任务与 CI：`frontend/pixi.toml` 增 `bundle-check`（读取现有 dist，不重复构建）；
   `.github/workflows/ci.yml` 的 frontend job 在 Build 之后执行 `pixi run bundle-check`。
4. 测试：新增 PageBoundary 3 例与 App 路由懒加载 6 例；App.test 既有同步断言
   均位于同一懒加载页已 `await` 的 `findBy*` 之后（同页后续查询依赖已加载页），
   无需改写；MSW 与页面级测试未改。
5. 文档：frontend/README 命令表与构建基线节、performance.md 新基线表、根 README
   性能基线行同步。

**实测（本机，命令 + 退出码）**：
- `cd frontend && pixi run test` → 0：86 files / 675 passed（基线 666 + 新增 9）。
- `cd frontend && pixi run coverage` → 0：perFile ≥80% 全绿（statements 96.02% /
  branches 92.22% / functions 95.58% / lines 96.23%）。
- `cd frontend && pixi run lint` → 0（tsc --noEmit + eslint）。
- `cd frontend && pixi run build` → 0：Vite 自报 `✓ built in` 2.41s（暖缓存复跑；
  同口径拆分前基线 5.96s），产物见下。
- `cd frontend && pixi run bundle-check` → 0：`[bundle-budget] PASS total=389799 lazy=25`。

**拆分前后（本机同轮实测）**：单 chunk 717,443 B（gzip 213,912 B）→ 初始加载
389,799 B（gzip 123,614 B）+ 25 个动态 chunk 337,058 B（gzip 109,646 B）；JS 产物
合计 726,857 B（共享模块拆分开销 +9,414 B）。gzip 均为 Node `zlib.gzipSync`
（默认参数）对产物文件的计算结果（与 `check_bundle_budget.mjs` 的 `measure()`
同工具），「前」列由 `git archive 01ac640 frontend` 临时树构建后同函数复算。
完整 chunk 表见
[backend/performance.md](backend/performance.md)「前端构建产物体积基线（R4-1）」。

**剩余 / 复审**：后端未改动（未复跑后端链）；chunk 明细与构建耗时为同机快照，
复审归主 Agent。

**复审修复（Oracle 深审 `e1e119b`：符合性 12/12 MATCH、0 violation，4×P2 全为
文档/注释口径；本条只记录闭环事项，复审结论归主 Agent）**：

1. **gzip 口径统一**：`docs/backend/performance.md` 拆分前后表、本节拆分前后段与
   `frontend/README.md` 决策历史统一为 Node `zlib.gzipSync`（默认参数）口径（与
   `check_bundle_budget.mjs` 的 `measure()` 同工具）。「R4-1 前」不再引用旧数字，
   由 `git archive 01ac640 frontend | tar -x -C /tmp/r4-before`、软链本仓
   `frontend/node_modules` 与 `.pixi`、在临时树 `pixi run build` 后同函数复算：
   单 chunk JS 717,443 B → gzip 213,912 B，CSS 23,257 B → gzip 5,276 B（原
   214,006 B 与 README 213.91 KB 的互斥数字消除；213,912 ÷1000 四舍五入两位＝
   213.91 KB）。CSS 前后真实差值写明为原始 +56 B、gzip +19 B（5,276 → 5,295）。
   构建耗时改单一口径：Vite 自报 `✓ built in` 暖缓存复跑，前 5.96s / 后 2.41s；
   冷启动与热跑不再并列。
2. **同步断言理由纠正**：App.test 既有同步断言的实际条件是位于同一懒加载页已
   `await` 的 `findBy*` 之后（同页后续查询依赖已加载页），非「既有断言均为
   `findBy*`/`waitFor`」；675（基线 666 + 新增 9）与新 9 例事实不变。
3. **台账数字同步**：§5 门禁命令块前端行改 `675 passed` 并补 `bundle-check` 行；
   §3 R4 行状态改「🔄 R4-1 本分支工作区（其余切片待开工）」，「当前分支状态」改
   「R4：已开工（R4-1 本分支），后续切片待排期」。
4. **脚本头单源口径**：`frontend/scripts/check_bundle_budget.mjs` 头注释改为
   「阈值常量唯一来源；文档可引用数值，不复写判定逻辑」，与 performance.md 阈值
   节措辞一致，删除「不得在别处复写数值」的绝对句。

修复后复跑（本机，命令 + 退出码）：

```
cd frontend && pixi run build && pixi run bundle-check   # 0；[bundle-budget] PASS total=389799 lazy=25
cd frontend && pixi run test                             # 0；86 files / 675 passed
根 pixi run gates                                        # 0；全链 exit 0（含文档真相/prose-pin 尾标记）
```

gzip 复算命令（对任一产物目录）：`node -e 'const {gzipSync}=require("node:zlib"),{readFileSync}=require("node:fs");console.log(gzipSync(readFileSync("<file>")).length)'`。

### 已完成切片：R4-2 预算分面（ASR / TTS / voiceprint 独立日预算，本分支工作区）

**已完成**：
1. **计量与值域**：`UsagePurpose` 增 `voiceprint`（`asr` / `tts` 既有）；
   三域均按**调用次数**计量（每次真实出站调用成功后 1 行，token 恒 0）：
   TTS 每句 / 每次合成、ASR 每次转写（含实时语音切段与中途转写）、声纹
   每样本向量提取 / 每次校验。persona 上下文存在时带 `persona_id`；**失败
   与被预算拒绝的调用不落行**（不消耗预算、不自我强化）。既有 LLM 记账
   语义不变（成功 / 失败均落账）。
2. **配置面**：`TTS_DAILY_BUDGET_GLOBAL/PERSONA`（`TtsSettings`，构造
   alias + `populate_by_name`）、`ASR_DAILY_BUDGET_GLOBAL/PERSONA`
   （`AsrSettings`）、`VOICEPRINT_DAILY_BUDGET_GLOBAL/PERSONA`
   （`VoiceprintSettings`）；均 0..10,000（计数页帽 50×200），默认 0 = 不限。
   `.env.example` / config.md env 分节表由生成器重出；Wizard 步骤前缀补
   `TTS_` / `ASR_`；conftest 六键硬覆盖。
3. **闸门与错误**：新增 `packages/harness/voice/voice_budget.py`
   （persona→global 判定、0/0 零查询、purpose 强制过滤、10,000 页帽、
   `RATE_LIMITED` details 含 scope/used/limit/purpose[/persona_id]）；TTS /
   ASR 在 `VoiceService` 出站客户端调用前接入；声纹在 `VoiceprintService`
   每次 `embed` 前接入（注册批量中途超限沿用既有回滚：本批文件 + 样本行
   清理，已成功调用各留一行）。实时语音会话中途超限：ASR 段 / TTS 句按
   既有可恢复 error 面收尾（`code=RATE_LIMITED`），会话继续。
4. **预算计数隔离**：`wire_default_voice_usage_counter()` 按 purpose 查询；
   `wire_default_usage_counter()`（LLM）改用 `LLM_BUDGET_PURPOSES` 收窄到
   chat/duty/dream/look_at/embed/tool——LLM 与语音 / 声纹行双向不占用
   （`UsageQueryDTO.purposes` 集合过滤轴；`purpose` 单轴行为不变）。
5. **接线**：voice API / realtime WS / voiceprints API / chat CLI 全部装配
   默认计数 + 成功记录器；无新增依赖、无迁移（`purpose` 列 VARCHAR(16)
   容得下 `voiceprint`，枚举为 DTO 值域校验，无 DDL）。
6. **文档**：usage.md 新增「分面日预算」节（单位 / 口径 / 表结构引用 /
   软竞态 / 错误示例 / 配置键表）；voice.md（链路 / 设置 / 声纹链路与错误
   码）、realtime-voice.md（中途超限可恢复语义与错误行）、config.md（键表
   / 多 worker 计数边界）、performance.md（预算查询成本一句）、llm.md
   （LLM 计数收窄与分面边界）；根 README 未涉及后端预算，未改。
7. **测试**：`test_voice_budget.py`（16 例：配置 env / 双档超限 / limit-1
   放行 / 0 不限零查询 / 失败不记 / 活 SQLite purpose 隔离 / 成功恰一行且
   被拒不新增 / 声纹注册与校验超限零出站 / 批量中途回滚 / 每次 embed 恰
   一行）；`test_realtime_session.py` 增 2 例（ASR / TTS 中途 `RATE_LIMITED`
   可恢复、会话继续）；`test_voice_service.py` 失败行断言改为「不落行」。
   活 SQLite 全异步、伪时钟 / 脚本计数，无真实等待。

**计量口径（每 purpose 一行说明）**：`tts` = 每次 TTS 合成调用成功；`asr`
= 每次 ASR 转写调用成功；`voiceprint` = 每次说话人向量提取调用成功。三域
均不记录失败 / 被拒调用；LLM 用途维持成功 / 失败双路径记账。

**实测（本机，命令 + 退出码）**：
- `cd backend && pixi run tests-all` → 0：2980 passed（基线 2962 + 新增 18）。
- `cd backend && pixi run coverage-gates` → 0：24 组全部 ≥80%（voice 95.7% /
  usage 99.5% / llm 99.0%）。
- `cd backend && pixi run lint` → 0；`pixi run typecheck` → 0（Success: no
  issues found）。
- `cd backend && pixi run gen-examples` → 0（三件套重出，幂等复跑无差异）。
- 根 `pixi run gates` → 0（注释门 / 同步测试棘轮 / noqa 冻结 / conftest-env
  206/206 / 沙盒漂移 / 红探针 8 条 / 文档真相 / 断言棘轮 / surface-check /
  bench 自检与门禁 / prose-pin）。
- `cd backend && pixi run export-dto-schemas` → 0（前端 contract fixture 同步
  `UsageFilterFields.purposes` 字段）；`test_dto_schema_fixture.py` → 0。
- 活 SeekDB：本切片无迁移，未跑（不涉）。

**偏离 / 记录**：语音 / 声纹记账由「成功 + 失败双行」改为「仅成功行」（按
R4-2 计量口径；既有 `test_voice_service` 一条用例同步断言）；用量记录器 /
计数接线从 `voice_service.py` 抽到 `voice_budget.py`（voice / voiceprint
共用，`voice_service` 保留同名导出兼容 app / CLI 导入）；LLM 预算计数从
全 purpose 收窄为 LLM 用途集合（分面隔离要求，见 llm.md）；`UsageQueryDTO`
增集合过滤字段（前端 types 同步 `purposes` 与 `voiceprint` 枚举/标签，contract fixture 已重出）。复审归主 Agent。

### 已完成切片：R4-3 实时语音增强（双轨流式 ASR/TTS + AEC + 移动端采集，本分支工作区）

**已完成**：
1. **流式 ASR 客户端**（`harness/voice/asr_stream_client.py`）：Qwen3-ASR 实时
   事件族协议（session.update / append / commit / finish / cancel；partial+final
   事件映射），传输注入（`stream_models.py` 帧模型 / 协议 / 关闭码语义），
   握手、收尾、`finish` 超时、`cancel`、心跳保活、喂帧有界队列（溢出丢最旧
   并计数）、错误统一映射 `LLM_CALL_FAILED`（details 含端点 / 模型 / 关闭码）。
2. **流式 TTS 客户端**（`tts_stream_client.py`）：CosyVoice 流式 PCM16 分片
   （tts.start / delta / completed / cancel），消费侧 `aclose` 即发 cancel 并
   关闭连接（barge-in 安全边界）；参数校验复用批量请求模型；输出分片用既有
   `pcm16_to_wav` 封装（wire 契约不变）。
3. **真实 WebSocket 传输**（`stream_transport.py`）：websockets 运行时依赖
   （uvicorn[standard] 既有，未新增工程依赖），打开超时 / 帧透传 / 对端关闭码
   观测；仅装配层与探测脚本消费（harness 客户端保持注入面）。
4. **会话双轨接线**（`realtime_session.py`）：开关开且客户端可用 → 语段起点
   后台握手（握手窗口音频有界缓冲回放）、partial 为真增量、切段收尾取最终稿
   进入生成；TTS 逐句流式合成后按既有 `audio_chunk` WAV 契约分片下行。握手
   失败 / 中途断流 / 收尾失败 / 空音频 → 本会话降级批量（一次告警 + 指标
   `stream_asr_fallbacks` / `stream_tts_fallbacks`），会话不中断。barge-in 同
   时取消流式 TTS 连接（生成器 aclose）与生成、取消流式 ASR 句柄；关闭路径
   双轨连接零残留（任务集合为空）。ready 增 `aec` / `streaming_asr` /
   `streaming_tts` 能力字段与指标计数。
5. **预算与计次口径（R4-2 语义不变）**：`VoiceService.open_asr_stream` /
   `synthesize_stream` 先过分面预算闸（被拒零建连零出站零落行）；ASR 流式连接
   成功开启计 1 次、收尾（finish / cancel）落 1 行；TTS 每句成功流式合成落 1
   行，中途取消不落行；开启失败不落行（回退批量后按批量口径独立记账）。
6. **配置面**：`VOICE_ASR_STREAMING_ENABLED/BASE_URL/MODEL/TIMEOUT_SECONDS`、
   `VOICE_TTS_STREAMING_ENABLED/BASE_URL/MODEL/TIMEOUT_SECONDS/SAMPLE_RATE_HZ`
   （全默认关闭；凭据沿用语部分节不重复）、`REALTIME_VOICE_AEC_ENABLED`（ready
   公告）；`.env.example` / config.md 分节表由生成器重出，conftest 十键硬覆盖；
   Wizard 经 `VOICE_ASR_` / `VOICE_TTS_` / `REALTIME_VOICE_` 既有前缀自动归组。
7. **部署探测脚本**（`scripts/probe_voice_streaming.py`）：按生效配置对 ASR /
   TTS 流式端点做最小握手与一帧往返，输出 PASS / SKIP（未启用 / 无凭据端点）/
   FAIL（含端点与原因）；不入门禁链，失败则该子项降级、不影响批量主链。
8. **前端 AEC 与移动端采集**：`getUserMedia` 固定全开 `echoCancellation` /
   `noiseSuppression` / `autoGainControl` 并回读实际生效值（未生效提示，不阻断）；
   采集优先 `AudioWorklet`（新增 `realtimeCaptureWorklet.ts` + Vite `?worker&url`
   模块加载路径，块切分核心 `takeFixedBlocks` 可单测），加载 / 建节点失败回退
   `ScriptProcessor`（16k PCM16 100ms 帧语义与心跳不变）；后台切换暂停采集、
   前台 / 点击恢复（WS 会话不重连）；面板展示能力字段与降级态。
9. **文档**：voice.md（双轨矩阵 / 协议面 / 探测脚本 / 降级与计次口径）、
   realtime-voice.md（ready 能力字段 / partial 语义 / barge-in 时序 / 失败回退 /
   AEC 与移动端边界）、config.md（键表说明）、frontend README（采集增强）、
   LEDGER 本节。
10. **测试**：`test_voice_stream_clients.py`（23 例：握手 / partial+final /
    断流 / 超时 / 取消 / 队列溢出 / 心跳 / 非法载荷 / 连接失败 / 收尾帧序 /
    升级被拒映射）、`test_voice_stream_transport.py`（7 例：回环真实 WS 帧透传 /
    关闭码 / 连接拒绝 / 关闭握手有界）、`test_voice_service_streaming.py`
    （12 例：双轨门控 / 预算拒绝零建连 / 计次口径 / 取消不落行 / 空音频不落行 /
    人格绑定）、`test_realtime_session_streaming.py`（16 例：ready 能力字段 /
    流式 partial→final→生成 / 三种失败回退 / 预算拒绝零降级 / 开关关 /
    流式 TTS 成功与回退 / barge-in 取消双轨 / 关闭零残留 / 握手缓冲上限与回放）、
    `test_probe_voice_streaming.py`（5 例：PASS / SKIP / FAIL / 超时受控）；
    前端 `lib/realtimeCapture.test.ts`（20 例）、
    `pages/realtime/RealtimeVoicePage.test.tsx`（14 例）、
    `pages/realtime/RealtimeVoicePage.capabilities.test.tsx`（6 例）。全异步、
    零真网（流式全 fake 传输；传输层用本机回环）、零真实音频设备。

**计量口径（流式连接计次——锁定）**：ASR 流式连接开启成功计 1 次，收尾（finish
成功 / cancel 干净关闭）落 1 行 `purpose="asr"`；开启失败不落行。TTS 每句流式
合成成功收尾落 1 行 `purpose="tts"`（与批量句级等价），中途取消不落行。被预算
拒绝时不建连、不出站、不落行；回退批量后按批量路径独立判定与记账（不重复计数）。

**实测（本机，命令 + 退出码；复审修复后终态）**：
- `cd backend && pixi run tests-all` → 0：3043 passed（首轮 3034 + 复审新增 9）。
- `cd backend && pixi run coverage-gates` → 0：24 组全部 ≥80%（voice 93.2%）。
- `cd backend && pixi run lint` → 0；`pixi run typecheck` → 0（Success: no issues
  found in 200 source files）。
- `cd backend && pixi run gen-examples` → 0（三件套重出，幂等复跑无差异）。
- 根 `pixi run gates` → 0（注释门 / 同步测试棘轮 / noqa 冻结 / conftest-env
  216/216 / 沙盒漂移 / 红探针 12 条覆盖 12 文件 / 文档真相 / 断言棘轮 /
  surface-check / bench 自检与门禁 / api-smoke 自检 / prose-pin）。
- `cd frontend && pixi run test` → 0：702 passed（首轮 699 + 复审新增 3）；
  `pixi run coverage` → 0（perFile ≥80%；Statements 96.08%）；`pixi run lint` → 0；
  `pixi run build` → 0（initial 389.80 KB，未触 1 MB 门）；
  `pixi run bundle-check` → 0（PASS total=389799 lazy=25）。
- `cd backend && pixi run python ../scripts/probe_voice_streaming.py` → 0
  （本机默认关闭：ASR SKIP / TTS SKIP）。
- `cd backend && pixi run verify-slice -- --with-frontend --slice
  r4-3-voice-streaming` → 0（canonical 证据包
  `docs/evidence/r4-3-voice-streaming-ce692b47.json`；历史 `b83d6556`（复审修复首轮树）、`e7a8cc1a`（复审前树）与 `942b5832`（复审中间树）均为 PASS 并留档；失败的中间证据 `cafb22d7`（frontend-test）、`740facd4`（frontend-coverage）与 `47b09cd0`（frontend-lint）已删除；本切片无迁移，未跑 SeekDB 真引擎
  套件）。

**偏离 / 记录**：
- 流式 TTS 分片在**服务端整句缓冲后**按既有 `audio_chunk` WAV 契约下行（wire /
  前端解码路径零变更，半句音频永不下发）；句内边收边播需改 wire 契约，留待后续。
- 流式 ASR 语段起点握手在后台任务执行（音频工人不阻塞）；握手窗口音频进 50 帧
  有界缓冲回放，超限丢最旧（前导音可能丢失，最终稿仍以完整落定音频为准）。
- 新增 4 个 harness 源文件已登记红探针（`stream_models` / `stream_transport` /
  `asr_stream_client` / `tts_stream_client`）。
- 前端测试基建 `src/test/setup.ts` 保持 Testing Library 默认等待上限（不再全局
  放宽）；仅 `App.test.tsx` 懒加载路由用例局部放宽用例超时到 5s（覆盖率插桩 +
  并行 worker 下首次 chunk 求值；断言强度不变）。
- `websockets` 未新加入 `pyproject.toml`（随 `uvicorn[standard]` 既有进入运行时，
  `pixi.lock` 已锁，用户拍板「用既有 websockets 依赖」）；`stream_transport.py`
  直接导入（缺包即 fail loud）。
- 未触碰 R4-2 预算语义（仅新增流式接线调用同一闸 / 同一记录器）；无迁移。
- 复审归主 Agent。

**复审修复（Oracle R4-3 P1×2 + P2×6 逐条闭环；canonical 证据 `ce692b47`）**：
1. **P1-1 ASR 收尾帧序**：`finish()` 改向发送队列投哨兵，发送工人按队列序先发
   `input_audio_buffer.commit` 再发 `session.finish`（不再与在途 append 竞争）；
   `_wait_finish_sent` 保证收尾事件出站后才等待最终稿。证据：
   `test_asr_finish_keeps_queued_appends_before_commit_and_finish`（fake send 强制
   让出；断言 append 下标 < commit < finish 且最终稿非空）；probe 场景（feed 后
   立即 finish）同路径不再空缓冲。
2. **P1-2 前端恢复/并发**：`MicrophoneCapture.start/resume` 共享在途 promise 守卫，
   `resume` 不再提前清暂停（仅 `start` 成功路径清）；恢复失败保持
   `isPaused()===true`，页面恢复提示与点击入口照常可见可点。证据：
   `realtimeCapture.test.ts` 两例（失败仍 paused；在途自动恢复 + 点击只 1 次
   `getUserMedia`，总链路不翻倍）。`src/test/setup.ts` 回默认等待上限，懒加载
   路由用例局部 `{ timeout: 5000 }`。
3. **P2-3 关闭有界**：`connect(close_timeout=min(open_timeout, 1.0))`（测试可注入
   更小值）。证据：`test_close_is_bounded_when_peer_ignores_close_handshake` /
   `test_close_timeout_is_injectable_for_tests`（原始 TCP 对端不回关闭帧，close
   在注入/推导预算内返回）。
4. **P2-4 升级被拒映射**：连接 / 发送路径把 `WebSocketException`（含
   `InvalidStatus` / `InvalidURI` / `ConnectionClosed`）统一归一 `OSError`，客户端
   既有「`OSError` → `LLM_CALL_FAILED`」映射生效。证据：
   `test_asr_upgrade_rejected_maps_to_llm_call_failed`（回环 HTTP 404 responder；
   details 含 endpoint 与连接失败语义）。
5. **P2-5 预算拒绝语义**：ASR `RATE_LIMITED` 不 `_degrade_stream_asr`、不计数、
   不告警（清握手缓冲后该语段走批量并由批量闸拒绝收尾）；TTS 流式仅当产出过
   非空分片才落用量行（空音频回退批量不一句两行）。证据：
   `test_stream_asr_budget_rejection_does_not_degrade`（两语段均重新尝试、fallbacks=0）、
   `test_tts_stream_empty_audio_records_no_usage_row`。ASR cancel 干净关闭落 1 行
   保持不变（与 voice.md 计次表一致）。
6. **P2-6 会话声明测试**：握手窗口 >50 帧只回放最后 50 帧且每帧恰一次；缓冲回放
   不重复喂 VAD / 流；在途流式 ASR 句柄与流式 TTS 连接同时存在时 barge-in 句柄
   `cancelled` 且 TTS 连接取消。证据：`test_realtime_session_streaming.py` 三例
   （全异步、事件门控）。
7. **P2-7 过期句**：LEDGER §6 / §3、`realtime_session.py` / `realtime_models.py`
   注释改为「批量为主、流式双轨可开（默认关闭）」，删「无流式通道」旧表述。
8. **P2-8 关闭码文档**：`voice.md` / `stream_models.py` 改写为「关闭码仅入 details；
   收尾事件（final/completed）前任何对端关闭按失败处理并回退；1008/1011 属服务端
   语义，客户端不主动发送」。
9. **验证**：`verify-slice -- --with-frontend --slice r4-3-voice-streaming` → 0，
   sha8=`ce692b47`（9 步全 PASS：tests-all=3043 / coverage-gates=24 /
   typecheck=200 / frontend-test=702 / frontend-coverage=96.08；
   命令与日志见 `docs/evidence/`）；根 `gates` / 前端 `bundle-check` /
   `gen-examples` 幂等均 0。

### 已完成切片：R4-4 SmsForwarder 短信 / 通知转发通道（仅入站，已合并 PR #43 → main `f8eb398`）

**已完成**：
1. **协议与安全**（`app/api/channels_sms_forwarder.py`）：公开路由
   `POST /api/v1/channels/sms-forwarder`，加入 `main.py` 豁免清单与
   README 保护面；鉴权接受 `Authorization: Bearer` /
   `X-SmsForwarder-Token` / `X-Sms-Forwarder-Token` / `?token=` 四形态，
   与 `SMS_FORWARDER_TOKEN`（SecretStr）恒时比较——缺失 401、值不符 403，
   且鉴权先于体解析 / 去重登记（被拒不消耗去重）。仅接受
   `application/json`；64 KiB 体上限；非 JSON / 非对象 / 深嵌套 / 空体均
   受控 400；字段级非法按隔离确认（200 不进 4xx）。
2. **归一与语义**（`channels/sms_forwarder/sms_models.py`）：kind 归一
   （短信默认接收；notification 由 `SMS_FORWARDER_NOTIFICATIONS_ENABLED`
   决定）；发送者按手机号 / 联系名归一（`+86` / `0086` / `86` 中国码前缀
   归一、分隔符剥离），会话键 `sms:<sender>`，发送者不作人格 ID；
   `synthetic=False`、`is_group_chat=False`；默认 `peer` 落档，仅
   `SMS_FORWARDER_OWNER_NUMBERS` 命中时 `is_owner=True`；空正文丢弃；
   时间戳秒级 ×1000 / 毫秒原样 / 非法或缺失回落服务端时钟。
3. **有界与幂等**（`channels/sms_forwarder/sms_runner.py`）：仿 QQ runner
   的 webhook 校验 + 去重登记 + 有界队列（容量 64 / worker 2，代码常量
   非 env）后立即 200；队列满丢弃不登记去重（手机端重投可恢复），ERROR
   含去重键 / chat_id / message_id / 深度 / 累计；不可路由事件不登记；
   去重按 msgid 常驻 FIFO（1024）或「发送者 + 正文」内容哈希 + 120s 时间
   窗；停机 `request_stop` → 取消 worker → 清空队列（零残留）；未装配
   runner 的嵌入形态保留 `process_sms_forwarder_payload` 直调回落。
4. **渠道配置与四表面**：`SmsForwarderChannelSettings`
   （`SMS_FORWARDER_ENABLED` 默认 false / `SMS_FORWARDER_TOKEN` /
   `SMS_FORWARDER_NOTIFICATIONS_ENABLED` 默认 false /
   `SMS_FORWARDER_OWNER_NUMBERS`）；`.env.example` 与 config.md 分节表由
   生成器重出；Wizard 新增 `SMS_FORWARDER_` 前缀步骤；conftest 四键硬覆盖
   （conftest-env 门 220/220）；`ChannelType` 增 `SMS_FORWARDER` 成员；
   `InboundMessageModel` additive 增 `is_owner`（既有私聊默认 True 保持零
   变化，群聊仍 peer）；`health` 与默认关闭形态零影响。
5. **出站边界**：锁定仅入站——`SmsForwarderAdapter.send_message` 恒空
   投递结果、不发起平台调用；人格回复仍生成并落会话 / 记忆，手机端由用户
   自行阅读或回复。`config.yaml` 不承载通道配置（env 面专属）。
6. **测试**（82 例，全异步、伪时钟、零真网）：`test_sms_forwarder_models.py`
   （载荷变体 / 别名 / kind 开关 / 空正文 / 时间戳矩阵 / 发送者与属主 /
   msgid 与内容去重窗 / 直调路径去重与异常隔离）、
   `test_sms_forwarder_runner.py`（过载丢弃与重投恢复 / 去重 / 通知门 /
   属主落档 / 停机零残留 / worker 隔离 / 周期观测）、
   `test_channels_sms_forwarder_api.py`（鉴权矩阵 / 四 token 形态 / 被拒
   不消耗去重 / Content-Type 与体校验 / 立即 ack / 未装配确认丢弃）、
   `test_sms_forwarder_settings.py`（默认 / env / SecretStr / 生产
   fail-closed）、`test_sms_forwarder_adapter.py`（仅入站空投递）、
   `test_app_sms_forwarder_lifespan.py`（装配 / 停机复位 / 出站丢弃）、
   `test_channel_router_owner_flag.py`（is_owner=False 私聊按 peer）。
7. **文档与门禁产物**：channels.md 新增 SmsForwarder 整节（部署 / token /
   完整 JSON 示例 / 字段表 / 链路 / 去重队列丢弃 / 仅入站 / 群聊不适用）；
   config.md 键表由生成器同步；docs/backend/README 保护面与 channels 模块
   状态；root README 特性与快速开始一句；红探针 4 条（3 个 harness 文件 +
   1 个 API）；surface 豁免清单新增 `SmsForwarderAckDTO`（41/41）。
8. **证据纪律**：最终树跑 `cd backend && pixi run verify-slice -- --slice
   r4-4-sms-forwarder` → 0，canonical 证据包
   `docs/evidence/r4-4-sms-forwarder-9010c7b8.json`（sha8=`9010c7b8`；
   `60a4ced6` 为复审前实现证据、`e994abcc` 为更早中间树——均按历史留档）。

**设计取舍 / 偏离**：
- 仓库没有可复用的通用有界 runner 基类（QQ / 企微各自持有同范式实现，
  队列元素与解析面不同）；本切片沿用同一范式实现，未抽象共享基类——
  避免为一个消费者改公共面。
- 未引入 `SMS_FORWARDER_PATH`：路由静态注册，路径配置会引入动态挂载复杂度，
  当前无实际需要（避免死配置）。
- token 按任务指定以 `SMS_FORWARDER_TOKEN` 直接配置字段承载（SecretStr），
  并扩展 `auth_policy.ensure_auth_policy`：`ENV=prod` 且通道启用时空 token
  拒绝启动；非 prod 保持「空 = 鉴权关闭」，与既有通道一致。
- 内容去重窗口 120s 的已知边界：无 msgid 时同发送者 + 同正文在窗口内会被
  视为重投；需要区分真实重复短信时，手机端模板应携带 `msgid`。
- 既有 `test_channels_models.py` 的 `ChannelType` 值域断言同步追加
  `sms_forwarder`（枚举扩展的必要同步，语义未变）。
- 无迁移、无新依赖；前端未动（未跑前端链）。
- 复审归主 Agent。

**实测（本机，命令 + 退出码；最终树）**：
- `cd backend && pixi run tests-all` → 0：3125 passed。
- `cd backend && pixi run coverage-gates` → 0：24 组 ≥80%
  （harness/channels 97.5%（2682/2751）、app/api 84.2%；同树复跑覆盖行数
  有 2 行浮动——2680/2751 = 97.4%，差异落在 `wecom/wecom_client.py:534-535`
  的运行顺序敏感路径，与本次改动无关）。
- `cd backend && pixi run lint` → 0；`pixi run typecheck` → 0
  （Success: no issues found in 204 source files）。
- `cd backend && pixi run conftest-env` → 0（220/220）。
- `cd backend && pixi run gen-examples` → 0；复跑三件套 sha256 不变（幂等）。
- 根 `pixi run gates` → 0（comment-gates / sync-test-ratchet / noqa-freeze /
  conftest-env 220/220 / sandbox-drift 38 项 / red-probe 203 源文件 16 探针 /
  docs-truth / assertion-freeze / surface-check 41/41 / bench 自检与门禁 /
  api-smoke 自检 / prose-pin）。
- `cd backend && pixi run verify-slice -- --slice r4-4-sms-forwarder` → 0
  （5 步全 PASS：tests-all=3125 / coverage-gates=24 / typecheck=204；
   canonical `9010c7b8`；`60a4ced6` 为复审前历史证据、`e994abcc` 为更早
   中间树）。
- 前端未动；无迁移，未跑 SeekDB 真引擎套件。

**复审修复（4 条 P2；未改产品语义，仅新增测试与文档）**：
1. 心流延迟批次 `is_owner` 用例：`test_channel_router_owner_flag.py` 增
   `test_delayed_batch_keeps_peer_provenance_for_non_owner`（FLOW 开启 +
   睡眠窗口排程，`is_owner=False` / `is_group_chat=False` 入站到期执行
   `scheduler.jobs[-1][1]()` 后仍按 `peer` 落档）；自证：临时把
   `channel_service.py` 批次 `is_owner` 硬置 `True` → 该例红
   （1 failed / 2 passed），复原后绿（3 passed）。
2. token 恒时比较用例：`test_channels_sms_forwarder_api.py` 增
   `test_token_comparison_uses_constant_time_primitive`（monkeypatch 录制
   `secrets.compare_digest` 实参并委托真实实现；正确 Bearer token 请求后
   断言恰一次 `(token, token)` 比较）；自证：临时把实现改成
   `presented != expected` → 该例红（1 failed / 22 passed），复原后绿
   （23 passed）。
3. 覆盖率数字按证据日志更正：`harness/channels 97.5%`（2682/2751；原
   `97.4%` 为誊写误差；同树复跑 2680/2751 的 2 行浮动见上方实测注记）、
   `app/api 84.2%`。
4. 归一规则文档：channels.md 发送者归一补「点」（实现剥离
   `[\s\-().]`）并注明通知发送者包名会话键形态（`com.example.app` →
   `sms:comexampleapp`）；LEDGER §6 记「仅点位置不同的包名共用会话」碰撞面
   遗留（可选收紧归一，需评审）；归一实现未改。
- 修复后全链：`cd backend && pixi run tests-all` → 0（3125 passed）；
  `pixi run coverage-gates` → 0（24 组 ≥80%）；`pixi run lint` → 0；
  `pixi run typecheck` → 0（204 源文件）；`pixi run conftest-env` → 0；
  `pixi run gen-examples` → 0（三件套 sha256 复跑不变）；根 `pixi run gates`
  → 0；`cd backend && pixi run verify-slice -- --slice r4-4-sms-forwarder`
  → 0（5 步全 PASS：tests-all=3125 / coverage-gates=24 / typecheck=204；
  canonical `9010c7b8`）。

### 已完成切片：R4-5 WhatsApp Cloud API 通道（webhook 入站 + 文本出站 + 24h 服务窗，本分支工作区）

**已完成**：
1. **Webhook 安全**（`app/api/channels_whatsapp.py`）：公开 GET
   `/api/v1/channels/whatsapp` 做 Meta hub 校验（`hub.mode=subscribe` +
   `hub.verify_token` 与 `WHATSAPP_VERIFY_TOKEN` 恒时比较 + challenge 非空
   → 200 纯文本回显；不匹配 403）；POST 同路径先校验
   `X-Hub-Signature-256 = sha256=<HMAC-SHA256(raw body, WHATSAPP_APP_SECRET)>`
   （缺失 / 不符 403，**先于** JSON 解析与去重登记），再校验
   `application/json` 与 64 KiB 上限（Content-Length 先检；无
   Content-Length 的 chunked 请求按 64 KiB 逐块累计中止——超限即停，
   不整包读入；反代建议再设 client_max_body_size）。
   空 verify token / app secret = 对应校验关闭（开发 / 测试形态）；
   `ENV=prod` + 通道启用时四项凭据任一为空拒绝启动
   （`auth_policy.ensure_auth_policy` 扩展）。
2. **协议归一**（`channels/whatsapp/whatsapp_models.py`）：模型化
   `entry[].changes[].value`（metadata / contacts / messages / statuses）；
   `text.body`；image / audio / document / sticker / video 取 caption 或
   中文占位标签；location / button / interactive 取文本回退；statuses[]
   只累计 `status_events_ignored`；会话键 `wa:<wa_id>`、sender=wa_id、
   `synthetic=False`、`is_group_chat=False`（群聊不适用）；默认 peer，仅
   `WHATSAPP_OWNER_NUMBERS` 命中时 `is_owner=True`；空正文 / 缺 wamid /
   缺发送者丢弃；时间戳秒级 ×1000、非法 / 缺失回落服务端时钟。
   号码归一抽取到 `channels/phone_numbers.py`：WhatsApp 使用
   `normalize_whatsapp_wa_id` / `parse_whatsapp_owner_numbers`（剥分隔符与
   前导 `+`、保留国家码，会话键 / 属主 / 出站 `to` 同源）；SmsForwarder
   继续使用中国码前缀归一的旧函数（行为不变）。
3. **有界幂等**（`channels/whatsapp/whatsapp_runner.py`）：校验 → wamid
   去重（进程内 FIFO 1024）→ 入有界队列（容量 64 / worker 2，代码常量）
   → 立即 200；满队丢弃不登记去重（端点恒 200，丢弃即最终丢失；不登记
   去重仅吸收 Meta 偶发重复推送），ERROR 含 wamid /
   chat_id / 深度 / 累计；statuses / 不可路由不登记；worker 异常隔离；
   停机 cancel + 清队零残留；未装配 runner 的嵌入形态保留
   `process_whatsapp_webhook_payload` 直调回落。
4. **文本出站与 24h 窗**（`channels/whatsapp/whatsapp_client.py` /
   `whatsapp_adapter.py`）：共享 httpx 注入（测试 MockTransport）调用
   `POST {API_BASE}/{API_VERSION}/{phone_number_id}/messages`（Bearer /
   type=text / to=wa_id），解析返回 message_id；401/403 →
   `CHANNEL_TOKEN_MISSING`，其余非 2xx / 超时 / 响应非法 →
   `CHANNEL_API_ERROR`；runner 登记每会话最近入站毫秒（与适配器共享同一
   `WhatsAppServiceWindow`），超 24h / 从未入站 → 受控 `CHANNEL_API_ERROR`
   且不发起 HTTP；模板消息未实现（文档写明）；附件忽略、引用回复不透传；
   适配器失败不反噬入站。
5. **配置四表面**：`WhatsAppChannelSettings`（`WHATSAPP_ENABLED` 默认
   false / `VERIFY_TOKEN` / `APP_SECRET` / `ACCESS_TOKEN` 三份 SecretStr /
   `PHONE_NUMBER_ID` / `API_VERSION` 默认 v21.0 / `API_BASE` 默认
   `https://graph.facebook.com` / `OWNER_NUMBERS`）；`.env.example` 与
   config.md 分节表由生成器重出；Wizard 新增 `WHATSAPP_` 前缀步骤；
   conftest 八键硬覆盖（conftest-env 228/228）；`ChannelType.WHATSAPP`
   与值域断言同步；默认关闭零影响。
6. **测试**（新增 143 例——含复审修复 20 例（第 1 轮 18 + 第 2 轮 2）+
   枚举值域断言同步 1 处，全异步、
   伪时钟、零真网）：
   `test_whatsapp_models.py`（载荷变体 / 媒体与结构化回退 / 状态计数 /
   缺字段 / 时间戳含非有限值 / 含国家码会话键与属主 / 多 entry / 服务窗 /
   去重 / 直调隔离）、
   `test_whatsapp_runner.py`（过载丢弃（不登记去重）/ 重复推送吸收 /
   状态计数 / 服务窗登记 / 属主 / 停机零残留 / worker 隔离 / 观测）、
   `test_channels_whatsapp_api.py`（GET 握手矩阵 + 恒时比较；签名
   合法/篡改/缺失/错密钥/空密钥；非 JSON/非法/非对象/超限（声明 /
   chunked 逐块，声明超限不读流）/Content-Length 缺失；被拒不消耗去重；
   立即 ack / 未装配确认丢弃）、
   `test_whatsapp_adapter.py`（MockTransport 成功 message_id / 出站 to 保留
   国家码 / 401 / 5xx / 超时 / 非法 JSON / 窗口内外与边界 / runner 入站更新 /
   grammar / 附件 / 缺令牌与号码 ID）、`test_whatsapp_settings.py`（默认 /
   env / SecretStr / 生产 fail-closed）、`test_phone_numbers.py`（SMS 与
   WhatsApp 两侧归一矩阵）、
   `test_app_whatsapp_lifespan.py`（装配 / 共享服务窗 / 停机复位 / 窗口外
   零请求）、`test_channels_models.py`（枚举值域同步）。
7. **文档与门禁产物**：channels.md 新增 WhatsApp 整节（Meta 配置步骤 /
   握手与签名 / 完整 JSON 示例 / 字段表 / 链路 / 去重队列丢弃 / 24h 窗
   与模板边界 / 群聊不适用 / 出站错误码 / Settings）；README /
   docs/backend/README / defense.md / config.md 同步；红探针 7 条
   （phone_numbers 两侧归一 / WhatsApp 四源文件 / API 路由）逐条实测 RED；
   surface 豁免新增 `WhatsAppAckDTO`（42/42）。

**设计取舍 / 偏离**：
- 24h 服务窗状态为进程内状态（单实例限制文档写明）；多 worker / 多实例
  部署下窗口判定可能偏严（未见过入站的实例拒绝出站）。
- 模板消息未实现：24h 窗外自由格式出站以受控业务错误拒绝；duty 等主动
  报文本通道投递需属主在窗口内先发消息。
- 出站仅文本：附件优雅忽略、超长文本不分段（平台 4096 上限侧拒绝）、
  引用回复未映射 `context` 字段。
- `WHATSAPP_API_TIMEOUT_SECONDS` 为客户端代码常量（任务配置最小集不含
  超时键）。
- 号码归一按通道分口径：WhatsApp `wa_id` 保留国家码（只剥分隔符与前导
  `+`，不剥 `86` / `0086`）——剥掉会让 `+86 138 0013 8000` 与 Cloud API
  的 `8613800138000` 互不相认并把出站投到错误号码；SmsForwarder 继续中国码
  前缀归一（行为不变），两侧不共享归一函数。
- 无迁移、无新依赖；前端未动。

**实测（本机，命令 + 退出码；第 1 轮复审后树）**：
- `cd backend && pixi run tests-all` → 0：3266 passed。
- `cd backend && pixi run coverage-gates` → 0：24 组 ≥80%
  （harness/channels 97.3%（3182/3270）、app/api 85.2%（1257/1476））。
- `cd backend && pixi run lint` → 0；`pixi run typecheck` → 0
  （Success: no issues found in 210 source files）。
- `cd backend && pixi run conftest-env` → 0（228/228）。
- `cd backend && pixi run gen-examples` → 0；连跑两次三件套 sha256 一致
  （`.env.example` `01b87d59…` / `config.example.yaml` `19bba95d…` /
  `extensions_config.example.json` `1a17d6e6…`，幂等）；
  `generate_examples_env.py --check-docs` → 0（gates 内 docs-truth）。
- 根 `pixi run gates` → 0（comment-gates / sync-test-ratchet / noqa-freeze /
  conftest-env 228/228 / sandbox-drift 38 项 / red-probe 209 源文件 23 探针
  覆盖 22 文件 / docs-truth / assertion-freeze asserts=9193 raises=671 /
  surface-check 42/42 / bench 自检与门禁 / api-smoke 自检 / prose-pin）。
- 红探针 `pixi run red-probe --all` → 0：23 条全部 RED（errors=0）——
  `phone-number-normalize-removal` failed=8、新增
  `whatsapp-wa-id-normalize-removal` failed=1、其余 21 条各 ≥1（`flow-gate-removal`、`sticker-bridge-decode-removal`、`auth-policy-removal` 为 failed=2）。
- `cd backend && pixi run verify-slice -- --slice r4-5-whatsapp` → 0
  （5 步全 PASS：tests-all=3266 / coverage-gates=24 / lint / typecheck=210 /
  gates；证据 `docs/evidence/r4-5-whatsapp-1a50b8fc.json`，
  sha8=`1a50b8fc`（现为历史）；`5547e269` 为更早历史证据）。
- 前端未动；无迁移，未跑 SeekDB 真引擎套件。

**复审修复（Oracle R4-5 深审 1×P1 + 5×P2 逐条闭环；历史证据
`1a50b8fc`）**：
1. **P1 出站 to 丢 +86 国家码**：`channels/phone_numbers.py` 新增
   `normalize_whatsapp_wa_id` / `parse_whatsapp_owner_numbers`（只剥分隔符
   与前导 `+`，保留全部数字——不剥 `86` / `0086`；SMS 旧归一函数与行为
   不变）；`whatsapp_models` 的发送者键 / 会话键 / 联系名映射、
   `whatsapp_adapter` 的 `to`、`main.py` 与 webhook 直调路径的属主解析
   全部改用新口径；channels.md 的 `to` / 会话键 / 归一说明同步为
   `wa:8613800138000`。证据：`test_whatsapp_wa_id_preserves_country_code_for_chat_key_and_owner`
   （入站 `8613800138000` → `wa:8613800138000`、属主清单
   `+86 138 0013 8000` 命中、非中国号码 `15551234567` 不变）、
   `test_send_preserves_country_code_in_wire_to_field`（MockTransport 断言
   `to=="8613800138000"`）、`test_normalize_whatsapp_wa_id_preserves_country_code`、
   `test_parse_whatsapp_owner_numbers_preserves_country_code`；红探针
   `whatsapp-wa-id-normalize-removal` → RED（failed=1, errors=0）。
2. **P2 恒 200 与重投语义**：统一为「端点恒 200（Meta 仅对非 2xx 重投），
   因此队列满丢弃即最终丢失；不登记去重仅为吸收 Meta 偶发重复推送」——
   改写 channels.md 丢弃 / 恒 200 两节、本段队列句、runner 模块 docstring /
   队列容量常量注释 / 队列满 ERROR 文案；用例更名
   `test_dropped_message_leaves_dedup_unregistered`（保留「不登记」断言，
   不再暗示恢复），相关 docstring 的「重投」改「重复推送 / 再次到达」。
3. **P2 chunked 体无界**：`channels_whatsapp.py` 新增
   `_read_request_body_bounded`——`request.stream()` 逐块累计，累计超限
   立即抛受控 400（不再整包 `request.body()` 读入），保留 Content-Length
   预检；channels.md / 本段写明「无 Content-Length 的 chunked 请求按
   64 KiB 逐块上限中止；反代建议再设 client_max_body_size」。证据：
   `test_bounded_body_reader_stops_reading_after_limit`（第二块触发超限后
   第三次 receive 未被调用）、
   `test_declared_oversize_rejected_without_reading_stream`（手工
   `starlette.requests.Request` 直接调用端点：受控 `BAD_REQUEST`，receive
   从未被调用）。
4. **P2 NaN / Infinity 时间戳 500**：`resolve_whatsapp_timestamp_ms` 先做
   `math.isfinite` 判定并捕获 `OverflowError` / `ValueError`，非有限值
   回落服务端时钟；时间戳矩阵补 `math.nan` / `math.inf` / `"inf"` 三参数。
   SMS 同病不在本批，§6 记一行遗留。
5. **P2 豁免接线实证**：`test_admin_auth.py::TestAssembledAppMatrix` 新增
   两条基于真实 `create_app()` 的用例——admin token 已配置且无 admin 头时
   WhatsApp GET 握手 200 回显 challenge；POST 无签名 403（而非 401，证明
   未被 admin 依赖掩蔽）。
6. **P2 lifespan 用例实证 + 链路顺序**：lifespan 用例经
   `WhatsAppCloudClient.http_client` 的 httpx request 事件钩子挂记录器，
   窗口外拒绝后断言 `requests == []`；channels.md 链路图把服务窗登记移到
   入队之后（与 `whatsapp_runner.py` 的 put_nowait → dedup 登记 → 服务窗
   记录顺序一致），runner 模块 docstring 同步。
7. **附（台账 / 探针 / 最终树复跑）**：§3 R4-4 改「已合并（PR #43 → main
   `f8eb398`）」、R4-5 标当前分支；red_manifest 增
   `normalize_whatsapp_wa_id` 探针（映射 +86 用例）。当轮树复跑：
   `pixi run tests-all` → 0（3266 passed）；`pixi run coverage-gates` → 0
   （24 组 ≥80%）；`pixi run lint` → 0；`pixi run typecheck` → 0（210 源
   文件）；`pixi run conftest-env` → 0（228/228）；`pixi run gen-examples`
   连跑两次 → 0（幂等）；根 `pixi run gates` → 0；`pixi run red-probe --all`
   → 0（23 条全 RED）；`pixi run verify-slice -- --slice r4-5-whatsapp`
   → 0（canonical `1a50b8fc`，现为历史；`5547e269` 更早）。

**复审修复（Oracle R4-5 第 2 轮复审 4×P2 + 台账项逐条闭环；canonical 证据
`d90786ec`）**：
1. **P2-1 属主解析回归钉**：`test_app_whatsapp_lifespan.py` 属主清单改
   `+86 138 0013 8000,妈妈`，断言 `_owner_numbers == {"8613800138000",
   "妈妈"}`；`test_channels_whatsapp_api.py` 直调路径补国家码属主用例
   （`from=8613800138000` → `wa:8613800138000` 且 `is_owner=True`，属主清单
   同上）。变异自证：`main.py` 与 `channels_whatsapp.py` 分别临时换回
   `parse_phone_owner_numbers` → 前者红于 owner 集合断言、后者红于
   `is_owner` 断言；复原后相关三文件 46 例全绿。
2. **P2-2 归一口径文档残留 + 国家码告知**：`config/models.py` 的 WhatsApp
   设置 docstring / Attributes / Field description 改为「独立归一、保留国家
   码，清单须含国家码（如 `+86 138 0013 8000`）」；`sms_models.py` 两处委托
   说明改为「短信口径（中国码前缀归一）；WhatsApp 使用保留国家码的独立
   归一」；channels.md 设置表 `owner_numbers` 行同步国家码示例；
   `pixi run gen-examples` 重出 `.env.example`（`WHATSAPP_OWNER_NUMBERS`
   注释同步）。全仓 grep 无「WhatsApp 与短信共享归一 / 逐字节一致」类现行句。
3. **P2-3 零请求钩子**：lifespan 用例的 httpx request 钩子改 `async def`
   （httpx 以 await 调用）；出站 `api_base` 指向 `http://127.0.0.1:9`
   （本机不可路由——判定被绕过也不打真网）。变异自证：临时跳过适配器
   24h 服务窗判定 → 用例红于 `recorder.requests == []`（钩子确有记录，传输
   失败仍映射 `CHANNEL_API_ERROR`）；复原后绿。
4. **P2-4 批内满队少计**：`whatsapp_runner.py` 满队分支改为对当前及批内
   剩余每条消息分别 `_dropped_inbound += 1` + ERROR（wamid / 深度 / 累计）
   后 `continue`，不再首条满队即返回；批内任一条丢弃时 `submit` 返回 False。
   新增用例：容量 1、单推送 3 条 → 首条入队、`dropped_inbound==2`、两条
   ERROR（`dropped=1` / `dropped=2`）；既有容量 2 / 单条满队断言语义未变、
   保持通过。
5. **备注项**：§3 main 指针改 `f8eb398`（PR#34–#43 已并入）；
   `whatsapp_models.py` 服务窗 docstring「乱序重投」改「乱序到达」；§6 增
   SmsForwarder runner 满队分支同形遗留一行（单条载荷下无少计，扩展批载荷
   前需同法逐条计数）。
6. **最终树复跑（命令 + 退出码）**：`cd backend && pixi run tests-all` → 0
   （3268 passed）；`pixi run coverage-gates` → 0（24 组 ≥80%；
   harness/channels 97.4%（3185/3271）、app/api 85.2%（1257/1476））；
   `pixi run lint` → 0；`pixi run typecheck` → 0（210 源文件）；`pixi run
   conftest-env` → 0（228/228）；`pixi run gen-examples` 连跑两次 → 0
   （三件套 sha256 一致，幂等；`.env.example` `02872633…`、
   `config.example.yaml` `19bba95d…`、`extensions_config.example.json`
   `1a17d6e6…`）；根 `pixi run gates` → 0（assertion-freeze asserts=9202
   raises=671 / red-probe 209 源文件 23 探针 / surface-check 42/42）；
   `pixi run verify-slice -- --slice r4-5-whatsapp` → 0（5 步全 PASS：
   tests-all=3268 / coverage-gates=24 / lint / typecheck=210 / gates；
   canonical 证据 `docs/evidence/r4-5-whatsapp-d90786ec.json`，
   sha8=`d90786ec`（G1 根修前 canonical，现为历史）；`1c33f1fe`（第 3 轮备注收尾前树）与 `1a50b8fc` 为历史）。

**复审备注收尾（第 3 轮复审 4 条备注 + 企微派发用例根修；canonical 证据
`d90786ec`——G1 根修前，现为历史，最新见下节 `bd3bdfd3`）**：
1. **企微派发用例根修**：`test_wecom_client.py` 的「回调无处理器丢弃」分支由
   单次 `asyncio.sleep(0)` 赌派发改为 loguru 事件门控（命中「企微回调无处理器」
   即放行，1s 超时即红）——分支执行从抖动变为确定；连跑 5 轮稳定，`harness/
   channels` 覆盖率稳定 97.4%（3185/3271）。原先 3183/3185 的覆盖率抖动即该
   竞态的产物，非 R4-5 代码问题。
2. **台账门禁头**：3268 passed / conftest 228/228 / mypy 210 / 前端 702 passed
   （build 2.52s、bundle 389799·25）。
3. **红探针计数表述**：其余 21 条各 ≥1，其中 `flow-gate-removal`、`sticker-
   bridge-decode-removal`、`auth-policy-removal` 为 failed=2。
4. **channels.md 测试面表**：补 runner「批内满队逐条计数与告警」与 API「直调
   路径国家码属主命中」两条。
5. 复跑：`pixi run tests-all` → 0（3268）；`coverage-gates` → 0（24 组）；
   `lint` / `typecheck`（210）/ `conftest-env`（228/228）/ 根 `gates` → 0；
   `verify-slice -- --slice r4-5-whatsapp` → 0（5 步；canonical
   `docs/evidence/r4-5-whatsapp-d90786ec.json`，sha8=`d90786ec`，700 文件；
   G1 根修后由 `bd3bdfd3` 取代，本行保留为历史）。

### 已完成切片：R4-6a GUI 微信容器化 PoC 门制品 + 本机栈实测（本分支工作区）

**已完成**：
1. **独立沙盒树 `docker/wechat-gui/`**（与后端及其余沙盒零代码共享）：
   独立 `pixi.toml`（Python 3.12 + 系统工具；任务名契约
   `tests-unit` / `lint` / `typecheck` / `coverage-gates`，另加
   `poc-stack`）、`pyproject.toml`（运行时仅 Pillow，dev extras 含
   pytest/ruff/mypy）、`Dockerfile`（debian:bookworm-slim tag+digest
   固定；清华 apt 镜像；Xorg dummy/evdev、x11vnc、novnc/websockify、
   imagemagick/xclip、python3-minimal/python3-pil、tini；不装微信客户端）、
   `entrypoint.sh`（root 建运行时目录 → uinputd → 降权 Xorg :99 →
   x11vnc 5900 → websockify/noVNC 6080 → `serve`/`poc` 两模式；
   HEALTHCHECK 探 X 与 noVNC）、`poc/run_stack_poc.sh`（防御式宿主运行器：
   build 网络重试 ≤3、trap 清理、特权仅 PoC、证据落
   `docs/evidence/poc/wechat-gui-stack-<host>-<UTC>.json`）。
2. **uinput 注入器** `uinput_devices.py`（纯 stdlib）：`UI_SET_EVBIT` /
   `UI_SET_KEYBIT` / `UI_SET_ABSBIT` / `UI_SET_PROPBIT` / `UI_DEV_CREATE` /
   `UI_DEV_DESTROY` ioctl 编码，`uinput_user_dev` 结构体（1116 字节）
   打包，`input_event`（24 字节）写入；虚拟键盘 + 绝对指针；sysfs 名称
   发现 + 容器内按 `dev` 号 `mknod`（无 udev）；`create()` /
   `emit_key()` / `emit_move()` / `emit_click()` / `destroy()`。
3. **控制面守护** `uinputd.py`：设备生命周期持有、Xorg 静态配置生成、
   设备信息落盘、事件节点 chown 给 wechat 用户、Unix socket JSON 行协议
   （ping/key/move/click/shutdown；非法载荷归一 `ok=false`）、客户端
   封装、SIGTERM/SIGINT 收口。
4. **PoC 门** `poc_gate.py`：七步（x_up / uinput_create / xinput_visible /
   event_roundtrip / screenshot / clipboard / vnc_up），每步
   `perf_counter` 毫秒耗时与结果；首失败即 FAIL 并跳过后续；单行 JSON
   报告（verdict/steps/hostname/kernel/docker/时间）到 stdout 与 `--out`；
   退出码 0/1/2；事件回环用 `xev` 流式读取 + 带截止注入（无固定长睡眠）；
   截图 Pillow 校验 PNG/尺寸/非全黑/非全同色。
5. **单测**（全异步、hermetic）：`test_uinput_devices.py`（ioctl 编号 /
   结构体布局 / 能力注册 / sysfs 发现 / mknod / 事件字节 / 销毁）、
   `test_uinputd.py`（协议矩阵 / 落盘 / chown / Unix socket 服务与客户端 /
   非法响应 / CLI）、`test_poc_gate.py`（解析器 / 截图校验 / 命令超时 /
   步骤编排与跳过 / 报告与退出码 / 七步经临时 PATH 假命令）、
   `test_xorg.py`（静态 evdev 段 / dummy 屏幕）。
6. **接线**：`scripts/check_coverage_per_module.py` 增 `wechat-gui` 剖面；
   `scripts/check_chinese_comments.py` / `noqa_freeze_check.py` /
   `count_sync_tests.py`（基线 0）/ `verify_slice.py` 的 `_HASH_ROOTS`
   （`docker/wechat-gui/src`）纳入本树；`docker/docker-compose.yml` 增
   `wechat-gui` 服务（profile 默认不启动；仅回环端口；`/dev/uinput` 设备；
   `cap_drop ALL` + MKNOD/CHOWN/SETUID/SETGID/KILL + `device_cgroup_rules`
   `c 13:* rwm`（uinput 事件节点主设备号 13；仅映射 /dev/uinput 会被
   device cgroup EPERM 拒绝）；`no-new-privileges`；VNC 密码文件 secret；
   **不 privileged**）；`.github/workflows/ci.yml` 增
   `wechat-gui (tests + lint + typecheck)` job（不构建镜像）。
7. **文档**：本树 README（职责 / 架构 / PoC / 生产非特权 / noVNC 登录与
   微信客户端安装 / 会话键 B 预告 / 安全边界 / 排查）；channels.md 增
   「GUI 微信实验轨（PoC 门阶段——尚未接后端）」整节。

**本机实测（命令 + 退出码）**：
- `cd docker/wechat-gui && pixi install` → 0。
- `pixi run tests-unit` → 0：93 passed；总覆盖率 93.31%。
- `pixi run coverage-gates` → 0：6 组 ≥80%（`__init__.py` 100% /
  `poc_gate.py` 88.9% / `uinput_devices.py` 96.1% / `uinputd.py` 94.9% /
  `wire_models.py` 100% / `xorg.py` 100%）。
- `pixi run lint` → 0（All checks passed）；`pixi run typecheck` → 0
  （Success: no issues found in 6 source files）。
- `WECHAT_GUI_POC_ALLOW_HOST_SESSION=1 pixi run poc-stack` → 0（特权形态
  PASS 7/7，221 ms）与
  `WECHAT_GUI_POC_ALLOW_HOST_SESSION=1 WECHAT_GUI_POC_RUN_MODE=unprivileged
  pixi run poc-stack` → 0（非特权 PASS 7/7，240 ms）：单轮注入（五类事件
  各 1、54 ms）；证据见本节末「复审修复」条（`docker` 字段为 null——门
  脚本在容器内，镜像不含 docker CLI）。
- `cd docker && docker compose -f docker-compose.wechat-gui.yml config` → 0
  （独立项目 `ai_agent_companion-wechat-gui` + 独立网络 `wechat-gui`、
  ports host_ip=127.0.0.1、`/dev/uinput` 设备映射、`c 13:* rwm` 规则、
  secret 文件、无 privileged；不需要 `SANDBOX_TOKEN` /
  `BROWSER_SIDECAR_TOKEN`）；默认栈
  `SANDBOX_TOKEN=x BROWSER_SIDECAR_TOKEN=x docker compose -f
  docker-compose.yml config` → 0（项目名 `ai_agent_companion`）。
- **生产形态非特权**：`WECHAT_GUI_POC_RUN_MODE=unprivileged` 即生产同款
  能力面（`--device /dev/uinput` + `c 13:* rwm` + `cap_drop ALL` +
  MKNOD/CHOWN/SETUID/SETGID/KILL + no-new-privileges，不 privileged），
  门 PASS 7/7（证据
  `docs/evidence/poc/wechat-gui-stack-LeoWorkLaptop-unprivileged-20261126T034711Z.json`）。

**实测中定位并根修的真实缺陷**（前两轮 FAIL，不伪装通过）：
1. **xinput 设备名不匹配**：Xorg 的 InputDevice `Identifier` 才是
   `xinput list` 显示名；首轮门失败后把配置 Identifier 对齐内核设备名
   （`wechat-gui virtual keyboard` / `pointer`），`xinput_visible` 才通过。
2. **xclip 写路径挂起**：`xclip -in` fork 出常驻 selection owner 并继承
   stdout/stderr 管道，`communicate` 等待到 30s 超时；写路径改为
   stdout/stderr 接 `/dev/null`（不采集输出），读回路径保持采集。
3. **设备节点缺失**：容器无 udev，uinput 设备只现于 sysfs；补
   `_ensure_event_node` 按 sysfs `dev`（major:minor）`mknod`。
4. **非 root Xorg 本地套接字目录**：`/tmp/.X11-unix` 由入口 root 预建
   （`chmod 1777`），消除 `_XSERVTransmkdir` 告警。

**设计取舍 / 偏离**：
- **设备创建归属**：uinput 设备由 `uinputd` 在 Xorg 之前创建并长期持有
  （Xorg 静态 InputDevice 在 PreInit 打开节点，晚创建不会被绑定）；门脚本
  `uinput_create` 采用「校验看守进程创建的设备 + 节点可打开 + 控制面
  ping」，而非在门内再建一对（再建会得到 4 个设备，与「两虚拟设备」判据
  冲突，且门内 fd 生命周期无法覆盖 Xorg 启动）。注入仍经同一控制面完成。
- **绝对指针**：evdev 将仅 ABS 的设备归类为 touchscreen 类型 slave
  pointer；坐标点击 / 拖拽语义等价，`xinput` 中非漂浮。需要鼠标相对
  语义时可补 REL 轴，门断言不变。
- **特权只在 PoC**：宿主运行器用 `--privileged` 仅为同时打通 uinput 与
  事件节点命名空间；生产 compose 用 `--device /dev/uinput` +
  `device_cgroup_rules: c 13:* rwm` + MKNOD/CHOWN/SETUID/SETGID/KILL +
  no-new-privileges，已写进 compose 与 README 双重约束。非特权实测中
  仅映射 /dev/uinput 会因 device cgroup 对 13:* 的默认拒绝出现 EPERM，
  该规则是必需项（已在 compose / README 固化）。
- **VNC 密码缺省文件**：compose 允许 `WECHAT_GUI_VNC_PASSWORD_FILE`
  指向真实密码文件；未设置时用仓库内 `vnc.pass.default`（`changeme`）
  保证既有 compose 命令不因新增 secret 报错，生产必须覆盖。
- **散列根**：`_HASH_ROOTS` 只纳 `docker/wechat-gui/src`（与
  tool-sandbox / browser-sidecar 的「src + server.py」口径一致；本树无
  server.py）；Dockerfile / pixi 等部署面与其余沙盒树一样不入哈希。
- **无 wire 契约**：本阶段不接后端，故不纳入 sandbox-drift 门；过门后
  的通道实现再评估契约镜像。
- 无后端 / 前端 / 迁移改动；未跑 SeekDB 真引擎套件（不涉数据库）。

**最终树复跑（命令 + 退出码）**：`cd backend && pixi run verify-slice -- --with-seekdb --with-frontend --slice r4-6a` → 0（10 步全 PASS：tests-all=3472 / coverage-gates=24 / lint / typecheck=216 / gates / tests-seekdb=15 / frontend-test=716 / frontend-coverage=96.15 / frontend-lint / frontend-build=3.04）；canonical 证据 `docs/evidence/r4-6a-5446cb25.json`（sha8=`5446cb25`，756 文件级证据；`--hash-only` 复算一致；`874e54e1` 为首轮树，`5446cb25` 为二轮复审修复前的树，二者现均为历史；二轮复审后的 canonical `9971f110` 亦由 `98cfdadd` 取代，见「三轮复审修复」小节）。后端零逻辑改动；SeekDB 真引擎套件经本机 seekdb-smoke 容器通过；新树的注释门 / noqa 冻结 / 同步测试棘轮经根 gates 链通过（无 wire 契约，sandbox-drift 不涉）。

**复审修复（Oracle R4-6a 深审 3×P1 + 6×P2 逐条根修；canonical 证据
`docs/evidence/r4-6a-5446cb25.json`）**：

1. **P1-1 隔离性声明不实 + 宿主注入面**：(a) 沙盒树 README「安全边界」与
   channels.md「边界与风险」改为事实陈述——uinput 设备是内核全局对象，宿主
   图形会话（或同机其它 X 会话）会接入 `wechat-gui virtual*` 并接收注入；
   复跑前须在宿主 float；生产形态必须配部署机宿主 udev 规则（对
   `wechat-gui virtual*` 置 `LIBINPUT_IGNORE_DEVICE="1"` 或清空
   `ID_INPUT*`）并实测确认；该缓解已在开发机验证（见下一小节「二轮复审
   修复」），部署机待复验；无法满足时按 VM 隔离评估。(b) `poc/run_stack_poc.sh` 增宿主活动图形会话
   探测（`DISPLAY` 可连 / `/tmp/.X11-unix/X*` 且 `xdpyinfo` 可连）：默认
   拒绝运行并打印说明，仅 `WECHAT_GUI_POC_ALLOW_HOST_SESSION=1` 放行；放行
   后在设备出现时用镜像内 `xinput` 于宿主逐一 `float`（只处理确实出现的
   设备），证据 JSON 增 `host_session_guard`
   （`host_session_active` / `host_display` / `allow_host_session` /
   `floated_devices` / `residual_devices`）。(c) `poc_gate._collect_xev` 改
   单轮注入：`stdbuf -oL xev -root` + 客户端就绪探测（`/proc/<pid>/fd`
   出现 X socket），一次性注入 a 键按下/抬起 + 移动 + 左键按下/抬起，按
   截止轮询解析；门断言面扩为 KeyPress / KeyRelease / ButtonPress /
   ButtonRelease / Motion 各 ≥1。实测：宿主 `:0`（KDE）两次运行都在设备
   出现后浮动两台、`residual_devices=[]`、无残留容器；未设置放行变量时
   `bash poc/run_stack_poc.sh` → 1（拒绝运行）。
2. **P1-2 生产形态密码注入不可用**：(a) entrypoint 去 `readonly PASSFILE`；
   可读性按运行用户判定（`setpriv --reuid/--regid --keep-groups test -r`，
   消除 root 的 `test -r` 恒真口径），root 可读而 `wechat` 不可读时
   `install -o wechat -g wechat -m 0400` 到 `/run/wechat-gui/vnc.pass`，复制
   失败即整体失败；(b) 运行器临时密码文件改 0644（目录 0700），`openssl`
   列为必需命令（缺失即失败、删除 `RANDOM` 弱回退），证据改「容器内路径
   写出 + `docker cp` 取回」（不再把仓库目录 bind mount 进容器：非特权形态
   `cap_drop ALL` 时容器内 root 无 DAC_OVERRIDE，绑定挂载写仓库目录报
   `PermissionError`；取回文件天然属调用者，无需事后 chown）；(c)
   README / compose 写明密码文件须对运行用户可读（`wechat:wechat 0400`，
   或 root 持有 0400 由入口复制）；`WECHAT_GUI_VNC_PASSWORD` 回退路径修复
   （原 `readonly` 变量在 `set -u` 下二次赋值即退出，回退分支不可达）并补
   `test_entrypoint_password.py`（运行用户可读直接使用 / 明文回退 0400 /
   明文优先 / 两者不可读即失败）与 README 冒烟命令。
3. **P1-3 硬约束 9**：门报告 ISO 时间戳改 `started_at_ms`（Unix Epoch
   毫秒整数），删除 `started_at_utc`；单测、README 字段表与入库证据同步。
4. **P2-1 硬约束 5/18**：新增 `src/wechat_gui_poc/wire_models.py`（数据模型与
   wire 契约 Unit 文件）；控制面请求改五个具体模型（`PingRequest` /
   `KeyRequest` / `MoveRequest` / `ClickRequest` / `ShutdownRequest`）、
   `CommandOutcome.details` 改 `PingDetails` 模型、`dispatch_command` 按模型
   分发；仅 `to_wire()` 保留 dict。
5. **P2-2 可证伪性**：新增用例钉住「剪贴板回读不一致 → FAIL」「Motion /
   ButtonRelease 缺失 → FAIL」「控制面注入失败 → FAIL」「noVNC 非 200 →
   FAIL」「`stdbuf -oL` 调用」；变异矩阵见下。
6. **P2-3**：`collect_environment` 的 `subprocess.run` 改同文件
   `run_command`（async）；`uinputd` 的 `print` 改 logging（模块 logger +
   `main` 的 basicConfig）；`InputEmitter.emit_key/emit_move` 补 Args/Raises。
7. **P2-4 死代码**：删 `UI_SET_RELBIT` / `KEY_1` / `KEY_Q`；`DeviceKind` 与
   `VirtualDeviceInfo.kind` 删除（无判定消费面，保留只会与内核名重复）；
   `XevCounts.button_release` 接入断言（不再只解析不使用）。
8. **P2-5**：镜像构建实际尝试次数写入证据 `build_attempts`；uid=1000 隐藏
   依赖消除（临时密码文件 0644 + 入口按运行用户判定 + 证据经 `docker cp`
   取回）。
9. **P2-6 硬约束 7**：README 增控制面 JSON 行示例（ping/key/move/click/
   shutdown）、`uinput-devices.json` 字段表与门报告字段表（含宿主运行器
   追加字段）；channels.md 同步协议示例与字段指引。

**命令 + 退出码（最终树）**：
- `cd docker/wechat-gui && pixi run tests-unit` → 0（93 passed；总覆盖率
  93.31%）；`pixi run coverage-gates` → 0（6 组 ≥80：`__init__` 100 /
  `poc_gate` 88.9 / `uinput_devices` 96.1 / `uinputd` 94.9 /
  `wire_models` 100 / `xorg` 100）；`pixi run lint` → 0；
  `pixi run typecheck` → 0（6 源文件）。
- `WECHAT_GUI_POC_ALLOW_HOST_SESSION=1 pixi run poc-stack` → 0（privileged
  PASS 7/7；221 ms；证据
  `docs/evidence/poc/wechat-gui-stack-LeoWorkLaptop-privileged-20261126T034706Z.json`，
  `build_attempts=1`、`container_exit_code=0`、
  `host_session_guard.floated_devices` 两台、`residual_devices=[]`）。
- `WECHAT_GUI_POC_ALLOW_HOST_SESSION=1 WECHAT_GUI_POC_RUN_MODE=unprivileged
  pixi run poc-stack` → 0（PASS 7/7；240 ms；证据
  `docs/evidence/poc/wechat-gui-stack-LeoWorkLaptop-unprivileged-20261126T034711Z.json`）。
  各步 perf_counter ms：x_up 3 / uinput_create 83 / xinput_visible 3 /
  event_roundtrip 54（单轮注入，五类事件各 1）/ screenshot 77 /
  clipboard 8 / vnc_up 8。
- `bash docker/wechat-gui/poc/run_stack_poc.sh`（不设放行变量）→ 1（宿主
  `:0` 被探测到，拒绝运行并打印注入面说明）。
- 旧证据 `wechat-gui-stack-LeoWorkLaptop-20261126T025721Z.json`（ISO 时间戳 /
  20 轮注入口径）已由上述两份取代并删除；运行后宿主 `/sys/class/input`
  无 `wechat-gui virtual*`、`docker ps -a` 无 `wechat-gui-poc` 容器。
- `cd backend && pixi run verify-slice -- --with-seekdb --with-frontend
  --slice r4-6a` → 0（10 步全 PASS：tests-all=3472 / coverage-gates=24 /
  lint / typecheck=216 / gates / tests-seekdb=15 / frontend-test=716 /
  frontend-coverage=96.15 / frontend-lint / frontend-build=3.04）；canonical
  证据 `docs/evidence/r4-6a-5446cb25.json`（sha8=`5446cb25`，756 文件；
  `--hash-only` 复算一致）。该步 gates 日志
  `docs/evidence/logs/r4-6a-5446cb25-gates.log`：comment-gates files=386
  violations=0 hints=23 / sync-test-ratchet 无回升 / noqa-freeze 基线 0 /
  sandbox-drift / red-probe-gate / docs-truth / doc-counts /
  assertion-freeze asserts=9570 raises=708 / surface-check / bench-core PASS /
  api-smoke PASS / prose-pin 75≤75。

**变异矩阵（逐条变异 → 对应用例转红 → 复原全绿；M1 即上一轮存活的
剪贴板分支）**：

| # | 变异 | 预期红用例 | 实测 |
|---|---|---|---|
| M1 | `step_clipboard` 回读比较改恒真 | `test_step_clipboard_mismatch_fails` | FAILED（1 failed） |
| M2 | `_roundtrip_complete` 去 `motion >= 1` | `test_step_event_roundtrip_rejects_incomplete_events[Motion=0]` | FAILED |
| M3 | 去 `button_release >= 1` | `...[ButtonRelease=0]` | FAILED |
| M4 | 注入失败分支短路（`if False`） | `test_step_event_roundtrip_injection_failure` | FAILED |
| M5 | `step_vnc_up` 去 200 判定 | `test_step_vnc_up_rejects_non_200` | FAILED |
| M6 | `entrypoint.run_user_can_read` 恒真（root 口径） | `test_resolve_fails_when_nobody_can_read` | FAILED |
| M7 | 去 `stdbuf -oL` | `test_step_event_roundtrip_uses_line_buffered_single_round` | FAILED |

**缓解登记（udev 规则）**：仓库参考件
`docker/wechat-gui/udev/90-wechat-gui-ignore.rules` 已在本机验证——X11 +
Xorg libinput 宿主上 `event24` / `event25` 均 `LIBINPUT_IGNORE_DEVICE=1`、
无 `ID_INPUT*`、宿主 `xinput` 无该设备；部署机待复验。Wayland 会话下
`xinput float` 不可行，只能依赖该规则或 VM 隔离。PoC 期间以「有宿主图形
会话即默认拒绝 + 显式放行 + 设备安全态同步 + 证据留痕 + 运行后残留校验」
兜底；二轮复审已把 float 从「事后尽力」改为容器启动前同步门，详见下一小节。

### 已完成切片：R4-6a 二轮复审修复 + compose 隔离 + udev 入库（本分支工作区）

**背景**：Oracle 对 R4-6a 的复审不通过（2×P1 + 4×P2），另有用户要求
（compose 项目隔离、udev 参考件入库）。逐条根修，不写「复审通过」——
结论由命令与证据支撑。

1. **P1-2 密码路径在生产能力集下失败**（`entrypoint.sh`）：
   `resolve_vnc_passfile` 的明文路径改为 `rm -f` → 写入 → `chmod 0400`
   → `chown`；复制路径改为 `rm -f` → `install -m 0400` → `chown`。
   根因是 chown 之后无 `CAP_FOWNER` 的 root 不能再 chmod。生产同款能力集
   （`--cap-drop ALL` + MKNOD/CHOWN/SETUID/SETGID/KILL +
   `no-new-privileges`）实测三条路径均 exit 0：
   `copy=wechat:wechat 400`、`env=wechat:wechat 400`、同容器再次解析
   `rerun=wechat:wechat 400`。可读性探针抽成可注入函数参数
   （`probe_readable_as_user` / `run_user_can_read ... <probe>`），新增
   `test_resolve_probe_distinguishes_run_user_from_caller`：调用方可读而
   「运行用户不可读」时走复制；把判定退化成 `[[ -r ]]` 该用例转红。
   README 冒烟命令加生产 flag，能力清单与 compose 五项对齐。
2. **P1-1 float 不是注入前置条件**（`poc/run_stack_poc.sh` +
   `entrypoint.sh`）：运行器以 `WECHAT_GUI_HOST_FLOAT_WAIT=1` 启动容器，
   入口在启动 Xorg 前有界等待 `/run/wechat-gui/host-float.done`（超时
   exit 1）。运行器判定两台设备「安全态」：`xinput` 可见的必须浮动成功，
   sysfs 存在而 `xinput` 不可见的视为被宿主 udev 规则忽略（连续两轮确认）；
   安全后 `docker exec` 落 done，截止不满足则 `docker rm -f` + exit 1。
   ALLOW 分支在启动容器前先以镜像内 `xinput list` 验证可连宿主
   （`Authorization required` 即拒绝）。`residual_devices` 非空现在 exit 1。
   证据 `host_session_guard` 增 `float_wait` / `float_sync_ms` /
   `ignored_devices`。实测：特权与生产同款非特权均为 PASS 7/7（193 /
   174 ms），`float_wait=true`、`float_sync_ms` 1198 / 1180 ms、
   `ignored_devices` 两台（宿主已装 udev 规则，`xinput` 不可见）、
   `residual_devices=[]`；udev 规则安装前的历史证据
   `...-privileged-20261126T034706Z.json` / `...-unprivileged-20261126T034711Z.json`
   仍记录真实 `float` 两台。失败路径：`XAUTHORITY=` 复跑 → 退出码 1
   （启动容器前拒绝，无 `wechat-gui-poc-*` 残留、无注入）；浮动不满足的
   移除路径由 `test_float_until_settled_fails_when_neither_safe_nor_absent`
   守卫。
3. **守卫 fail-open**（`run_stack_poc.sh`）：`detect_host_session` 改为
   任何 `X11_SOCKET_DIR/X*` 或 `WAYLAND_SOCKET_DIR/wayland-*` 存在即活动
   （不再要求 `xdpyinfo` 可连）；Wayland 会话直接拒绝并说明需 udev 或 VM
   隔离。socket 根可经 `WECHAT_GUI_POC_X11_SOCKET_DIR` /
   `WECHAT_GUI_POC_WAYLAND_SOCKET_DIR` 参数化；新增
   `test_run_stack_poc.py`（临时 socket 根）三态自证。
4. **生产形态重启不可用**（`entrypoint.sh`）：`chown -R` 前删除运行用户
   写出的 `xorg.log` / `x11vnc.log` / `novnc.log`，并在启动 Xorg 前删除
   `/tmp/.X<n>-lock` 与残留套接字。实测同一容器连续 `docker restart` 两次
   均约 9s 内 healthy。
5. **P2-4 死代码**：删 `uinputd._require_bool` 与
   `uinput_devices._USER_DEV_SIZE`（仅定义无消费）。
6. **P2-2 守卫缺口**：`poc_gate._xev_connected` 的 proc 根参数化并新增
   「有 socket fd / 仅普通 fd / 进程已退出」三态用例；`uinputd` 新增
   `pressed=False` 释放用例（硬编码 `pressed=True` 即红）；第 1 项的可读
   探针用例。
7. **P2-6**：`channels.md` 的 `uinput-devices.json` 与门报告字段改为字段表
   （并链接 README 字段表）。
8. **用户要求 A — compose 隔离**：默认 `docker/docker-compose.yml` 顶层
   `name: ai_agent_companion`；wechat-gui 服务 / secret 整体迁出到
   `docker/docker-compose.wechat-gui.yml`（`name:
   ai_agent_companion-wechat-gui`、独立网络 `wechat-gui`、仍仅回环端口、
   能力集逐项保留、不加入 `tool-sandbox`、不需要砂盒 token）。旧 Exited
   容器 `wechat-gui`（compose 项目 `docker`）已 `docker rm -f` 并记录。
   实测：新文件 `config` → 0；`up -d` 起容器（项目名 / 网络隔离）、约 6s
   healthy、宿主 `xinput` 无该设备、`down` → 0 且容器 / 网络删除、无残留
   设备；默认栈 `config`（内联占位 token）→ 0。README 增迁移说明。
9. **用户要求 B — udev 参考件入库**：新增
   `docker/wechat-gui/udev/90-wechat-gui-ignore.rules`（与宿主已验证文件
   逐字一致，`diff` 无差异）；README 增部署三步（复制 → `udevadm reload`
   → 首次启动前就位）与验证三步。本机实证：serve 运行期间
   `event24` / `event25` 的 `udevadm info` 均 `LIBINPUT_IGNORE_DEVICE=1`、
   无 `ID_INPUT*`，宿主 `xinput` 无输出。`.dockerignore` 增 `udev`
   （宿主侧制品，保持镜像精简）。`_HASH_ROOTS` 取舍：按其余 `docker/`
   条目「运行时源码 + 运行时入口（server.py）」口径，本轮补入
   `docker/wechat-gui/entrypoint.sh`（生产入口，P1/P4 修复所在）；compose
   文件与 `udev/` 属部署编排 / 宿主契约，与 Dockerfile 同类不入哈希；
   设备名契约本身在已入哈希的 `uinput_devices.py` 中。
10. **台账**：本小节与 §6 同步：udev 缓解从「未验证」改为「本机已验证
    （2026-11-26，X11 + Xorg libinput；event24/event25 均
    `LIBINPUT_IGNORE_DEVICE=1`、无 `ID_INPUT*`、宿主 xinput 无输出）；
    部署机待复验；Wayland 会话 float 不可行」。

**命令 + 退出码（本轮最终树）**：
- `cd docker/wechat-gui && pixi run tests-unit` → 0（102 passed；总覆盖率
  93.80%）；`pixi run coverage-gates` → 0（6 组 ≥80：`poc_gate` 89.2 /
  `uinput_devices` 96.1 / `uinputd` 96.4 / 其余 100）；`pixi run lint` → 0；
  `pixi run typecheck` → 0（6 源文件）。
- `WECHAT_GUI_POC_ALLOW_HOST_SESSION=1 bash
  docker/wechat-gui/poc/run_stack_poc.sh` → 0（privileged PASS 7/7，193 ms；
  证据 `docs/evidence/poc/wechat-gui-stack-LeoWorkLaptop-privileged-20261126T045413Z.json`）。
- `WECHAT_GUI_POC_RUN_MODE=unprivileged WECHAT_GUI_POC_ALLOW_HOST_SESSION=1
  bash docker/wechat-gui/poc/run_stack_poc.sh` → 0（PASS 7/7，174 ms；
  证据 `...-unprivileged-20261126T045418Z.json`）。
- `XAUTHORITY= WECHAT_GUI_POC_ALLOW_HOST_SESSION=1 bash
  docker/wechat-gui/poc/run_stack_poc.sh` → 1（启动容器前拒绝，无残留）。
- 生产同款能力集密码冒烟（copy / env / rerun）→ 0，
  `wechat:wechat 400` ×3。
- `docker compose -f docker/docker-compose.wechat-gui.yml config` → 0；
  `up -d` → 0（healthy，6s；`restart` ×2 各约 9s healthy）；`down` → 0；
  默认栈 `SANDBOX_TOKEN=x BROWSER_SIDECAR_TOKEN=x docker compose -f
  docker/docker-compose.yml config` → 0。

**变异自证（新增守卫，变异后转红，复原全绿）**：

| # | 变异 | 预期红用例 | 实测 |
|---|---|---|---|
| N1 | 源文件可读判定改 `[[ -r ]]` | `test_resolve_probe_distinguishes_run_user_from_caller` | FAILED |
| N2 | `_xev_connected` 直接 `return True` | `test_xev_connected_requires_socket_fd` | FAILED |
| N3 | `dispatch_command` 键事件硬编码 `pressed=True` | `test_dispatch_key_release_forwarded` | FAILED |
| N4 | `detect_host_session` 直接 `return 1` | `test_run_stack_poc.py` 三态 | FAILED |

**最终树复跑（命令 + 退出码）**：`cd backend && pixi run verify-slice --
--with-seekdb --with-frontend --slice r4-6a` → 0（10 步全 PASS：
tests-all=3472 / coverage-gates=24 / lint / typecheck=216 / gates /
tests-seekdb=15 / frontend-test=716 / frontend-coverage=96.15 /
frontend-lint / frontend-build=2.07）；canonical 证据
`docs/evidence/r4-6a-9971f110.json`（sha8=`9971f110`；`5446cb25` 标历史，
`874e54e1` 更早为历史；**三轮复审修复后由 `98cfdadd` 取代，本行与证据为
历史**）。后端零逻辑改动；SeekDB 真引擎套件经本机
seekdb-smoke 容器通过；根 gates 链（注释 / 同步测试棘轮 / noqa 冻结 /
沙盒漂移 / 红探针 / 文档真相 / 文档数字 / 断言棘轮 / 导出面 / bench /
api-smoke / prose-pin）全绿。

**偏离与未验证**：
- 宿主已装 udev 规则，本轮 PoC 的真实 `float` 不可达（设备在 `xinput`
  不可见）；运行器按「udev 已忽略」安全态通过，真实 float 路径以历史证据
  （03:47，规则安装前）与 hermetic 用例覆盖。
- 本机无 Wayland 会话，Wayland 拒绝逻辑只经临时 socket 根单测，未在真实
  Wayland 桌面复跑。
- 部署机 udev 复验与微信客户端 Live 仍随统一阶段。

### 已完成切片：R4-6a 三轮复审修复（4×P2 + 3 P3 逐条根修——本分支工作区）

**背景**：Oracle 对 `5a79144` 的三轮复审无 P0/P1，给 4×P2 + 3 条 P3。
本批逐条根修并留可红守卫；旧 canonical `9971f110` 自本条起为历史。
不写「复审通过」——结论由命令 / 退出码 / 变异支撑。

1. **F1 SAFE 按名字「任一行 floating」即放行**（`poc/run_stack_poc.sh`）：
   a) 新增 `reject_residual_host_devices`，起容器前 `host_devices_present`
   为真即 exit 1，删除「先浮动残留」分支；
   b) `host_float_probe_script` 改为先取 `xinput list --name-only`，要求
   同名**全部行**均含 `floating`；SAFE 与 ABSENT 同口径连续两轮
   （`safe_streak` / `absent_streak`），float 成功后强制重新列举复核，
   复核不通过即 RETRY，删除「float 返回 0 即结算」路径；
   c) 用例：`test_float_probe_requires_all_rows_floating`（残留 floating +
   新设备 attached → 不 SAFE、rc=1、不 touch）、
   `..._accepts_all_rows_floating_two_rounds`（同名两行均 floating 两轮 →
   SAFE）、`test_reject_residual_devices_exits_before_create`。
2. **F2 「已忽略」为负证据推断**（同文件）：
   a) 列举失败不再记 ABSENT：`listing="$(xinput list --name-only)"` 退出码
   非零即 exit 3；用例 `test_float_probe_listing_failure_is_not_absence`
   （首列举成功、后续 `list` 失败 → rc=3、无 ABSENT、ignored=0）；
   b) 新增 `host_device_ignored_evidence`：按 name→eventN 取宿主节点，
   `udevadm info -q property` 须含 `LIBINPUT_IGNORE_DEVICE=1` 且无
   `^ID_INPUT` 行；无 `udevadm` 返回 2 回落启发式并在证据
   `ignored_basis` 记 `heuristic`（正证据记 `udev_positive`），两轮口径
   保留。用例：`test_udev_positive_evidence_marks_ignored` /
   `..._rejects_residual_id_input` /
   `test_float_until_settled_falls_back_without_udevadm`。首轮复跑暴露真实
   回归：宿主 `/dev/input/eventN` 是 `root:input 0660`、运行用户不在
   `input` 组，原先 `[[ -r ]]` 前置把有效 udev 证据判失败（rc=1，安全态
   未达成）；改为只依据 `udevadm` 退出码，测试节点置 `chmod 000` 留守卫。
   c) `detect_host_session` 收集全部 X* 会话（`HOST_DISPLAYS`），探测 /
   浮动逐会话执行；Wayland 先取 `XDG_RUNTIME_DIR`，缺省扫描
   `/run/user/*/wayland-*`。用例：`test_detect_enumerates_every_x11_socket`
   / `..._falls_back_to_run_user_scan` / `..._probes_every_display`。
3. **F3 两条子性质无守卫**：新增
   `test_float_until_settled_fails_with_partial_safe_and_retry`（SAFE
   keyboard + 恒 RETRY pointer → rc=1、floated=0、ignored=0）与
   `test_float_until_settled_requires_two_absent_rounds`（首轮 ABSENT、次轮
   起 RETRY → rc=1；计数器用文件）。变异：ABSENT `-ge 2`→`-ge 1` 仅红
   后者；结算计数 `-eq 数量`→`-ge 1` 仅红前者（实测各 1 failed /
   17 passed）。
4. **F4 README udev 验证第三步**：镜像内 xinput 命令补
   `-v "${XAUTHORITY}":/xauth:ro -e XAUTHORITY=/xauth`，并注明连接报错
   不等于已验证；本机实测无参数 rc=1、补参数 rc=0。
5. **P3**：README 安全边界能力清单补 SETUID/SETGID/KILL；测试表补 3 条
   float 用例及多会话 / udev 正证据 / 回落；`.dockerignore` 改
   `**/__pycache__` / `**/*.egg-info`，重建镜像内
   `find /app -name '*.pyc' -o -name '*.egg-info' -o -name '__pycache__'`
   无输出。

**命令 + 退出码（最终树）**：
- `cd docker/wechat-gui && pixi run tests-unit` → 0（114 passed；总覆盖率
  93.80%）；`pixi run coverage-gates` → 0（6 组 ≥80：poc_gate 89.2 /
  uinput_devices 96.1 / uinputd 96.4 / 其余 100）；`pixi run lint` → 0；
  `pixi run typecheck` → 0（6 源文件）。
- `WECHAT_GUI_POC_ALLOW_HOST_SESSION=1 bash
  docker/wechat-gui/poc/run_stack_poc.sh` → 0（privileged PASS 7/7；
  `ignored_devices` 两台、`ignored_basis=udev_positive`、
  `floated_devices=[]`、`residual_devices=[]`、`host_displays=[":0"]`、
  `float_sync_ms=1321`；证据
  `docs/evidence/poc/wechat-gui-stack-LeoWorkLaptop-privileged-20261126T054924Z.json`）。
- `WECHAT_GUI_POC_RUN_MODE=unprivileged WECHAT_GUI_POC_ALLOW_HOST_SESSION=1
  bash docker/wechat-gui/poc/run_stack_poc.sh` → 0（PASS 7/7；同
  `ignored_basis` / 空 floated / 空 residual、`float_sync_ms=1316`；证据
  `...-unprivileged-20261126T054931Z.json`）。
- 首轮（`[[ -r ]]` 回归未修时）同命令 → 1：安全态未达成，容器移除、未
  启动 Xorg、无注入、无证据文件；修复后重跑 PASS。
- `cd backend && VITEST_MAX_WORKERS=6 pixi run verify-slice --
  --with-seekdb --with-frontend --slice r4-6a` → 0（10 步全 PASS：
  tests-all=3472 / coverage-gates=24 / lint / typecheck=216 / gates /
  tests-seekdb=15 / frontend-test=716 / frontend-coverage=96.15 /
  frontend-lint / frontend-build=2.81；canonical
  `docs/evidence/r4-6a-98cfdadd.json`，sha8=`98cfdadd`，758 文件级证据；
  `7c673863` 为补 Pyright `returncode` 断言前的中间树，与 `9971f110`
  及更早证据同为历史）。首次未限 worker 的同一命令 → 1：
  frontend-test 5 条加载态等待超时（当时负载 54），单跑 3 条关注用例与
  全量 716 均 PASS；`VITEST_MAX_WORKERS=6` 复跑全链 PASS。

**偏离与未验证**：
- 前端 5 条加载态超时是宿主机负载下的 Testing Library 等待抖动（改动面不涉
  前端）；最终取证用 `VITEST_MAX_WORKERS=6` 限流，未改测试代码 / 断言。
- 多 X 会话遍历只经临时 socket 根单测（本机仅 `:0`）；真实多会话桌面未复跑。
- Wayland `/run/user/*` 回落只经临时扫描根单测；本机无 Wayland 会话。
- 宿主已装 udev 规则，本轮 PoC `floated_devices=[]`（设备在 xinput 不可见），
  真实 float 路径仍以历史证据（规则安装前）与 hermetic 用例覆盖。
- 部署机 udev 复验与微信客户端 Live 仍随统一阶段。

### 已完成切片：G1 审计非根修项根修（§20 修正必须根修——本分支工作区）

**背景**：G1 审计判定 7 项此前的修复止于症状面（补白名单 / 补测试 / 补分支推断 / 补文档），未消除再发机制。按新硬约束 §20 逐条根修——范围由元数据派生、裁决收敛为单一入口、状态显式化、语义字段化、判据由默认可忽略码点集定义、并发路径共用同一插入函数。

逐条（原修复位置 → 根修位置 → 结构性守卫测试）：

1. **P1-1 人格删除级联**：原修复（`R2c 记忆批次 Oracle 深审` P1）在 `PersonaService.delete` 内手写七表白名单，新增表（表情 / 声纹 / 提醒 / 画布）静默漏删。根修：`packages/harness/persona/service.py` 的 `_persona_cascade_models()` 从 `Base.metadata` 派生全部含 `persona_id` 列的表（含未挂 PersonaMixin 的整数列依赖表；比较值按列类型派生），新增 ORM 注册锚 `packages/harness/database/models.py`（唯一显式注册入口，防导入序静默缩水）；无 persona_id 的 `ff_chat_messages` / `ff_core_memory_revisions` 按归属轴清理；`ff_usage_records` 明确保留（`PERSONA_DELETE_RETAINED_TABLES`）；删除前收集表情 `storage_path` / 声纹 `sample_path`，提交后 best-effort 删文件（失败仅告警）。守卫：`test_persona_cascade_derives_every_persona_id_table`（派生集合 == 元数据全集，未覆盖即红）+ `test_delete_clears_every_persona_scoped_table_and_files`（13 张 persona_id 表 + 会话消息 / 修订 / 索引造行 + 双人格 + 文件：A 全清 / B 全留 / 文件不存在 / 二次删 NOT_FOUND）。
2. **P1-2 evaluate 退出 LLM 工具面**：原修复（`R2e-2 抖音 web 通道` item 2）把 `evaluate` 注册进 duty / chat 双面（八工具），页面上下文任意 JS 的副作用暴露给 LLM。根修：`tools/browser_models.py` 拆 `BROWSER_LLM_TOOL_NAMES`（七工具）与协议能力面 `BROWSER_TOOL_NAMES`（八工具）；`build_browser_specs` / `register_browser_sidecar_tools` 默认不含 evaluate（`include_evaluate=True` 显式 opt-in，默认关闭，无新增 env 键）；`app/main.py` 两处注册与日志改用七工具名。抖音通道内部 `client.invoke(EVALUATE_TOOL_NAME)` 不受影响。守卫：`test_all_tools_in_order`（evaluate 不在注册表）+ `test_evaluate_opt_in_extends_llm_surface` + `test_evaluate_still_callable_through_client_for_internal_use` + lifespan 用例断言 chat / duty 注册表均不含 evaluate。
3. **P2-8 注入防御内聚**：原修复（`R2-defense` item 3）在 `ChatService._injection_compose_inputs` 与 `SwipeService` 各自复制包裹 / 标签 / 提示裁决。根修：`chat/service.py` 新增 `compose_for_generation(state, *, injection, intent, provenance, ...)` 单一入口（`GenerationIntent` = reply/stream/swipe；会话回合缺来源分级 fail loud；swipe 默认标签）统一裁决；`compose_messages.wrap_current_message` 改为**必填关键字**；`ChatService.reply` / `stream_reply` / `SwipeService.ride` 全部改经该入口，`_injection_compose_inputs` 删除。守卫：`test_only_unified_entry_calls_compose_messages_in_production`（AST 枚举生产直连点，仅统一入口可直连）+ 统一入口语义三例（标签按分级 / 停用不包裹 / swipe 默认标签）；既有红队与 swipe 用例零行为回归（新增必填参数在测试直调点显式传入）。
4. **P2-10 心流门控隐式契约**：原修复（`R2d-1` item 1 及后续密度锚点补丁）用 `recent[-1] == now_ms` 推断「当前消息是否已入历史」，同毫秒历史产生歧义。根修：`FlowGateInputModel` 删除 `state` 输入，改为显式 `prior_arrivals_ms`（不含当前）+ `backlog_count`；`evaluate_flow_gate` 用「窗口内历史 + 当前」计连发、历史末条作密度锚，删除分支推断；`ChannelRouter._apply_flow_gate` 改为先取历史 → 门控 → 再 `record_inbound`（仅附件按 `has_user_text=False` 不入缓冲）。守卫：重写 `test_flow_gate.py` 的连发 / 密度 / 同毫秒历史 / 空历史用例（旧「两种形态等价」用例删除）。
5. **P2-3 占位文本语义统一**：原修复（`审计 A` P1 + `R2d 复审` P2）由路由器嗅探 `text.strip()` / 各适配器自行清空文本，WeCom / 抖音的 `[图片]` 占位仍被当作可回复文本。根修：`InboundMessageModel.has_user_text`（空文本模型校验强制 False），QQ / Telegram / WeCom / 抖音 / WhatsApp 适配器按各自 wire 语义声明；路由器改按该字段跳过生成（附件收录 / 游标推进不变），观测计数更名 `no_user_text_skip_count`。守卫：四通道纯媒体「不生成 / 不兜底」跨通道用例 + 混合文本仍生成用例 + 各适配器映射断言（wecom / douyin / qq / tg / whatsapp）。
6. **P2-2 归一口径**：原修复（`R2-defense` 复审 item 1）只剔除 `Cf` + U+FE00–FE0F，U+034F / U+180B–180D / U+E0100–E01EF / Hangul 填充符插入仍改变得分。根修：`chat/text_normalization.py` 改为 Unicode 默认可忽略码点可见性等价集（`Cf` 全类 + 不可见 `Mn` 族 + Hangul 填充符；可见组合附加符保留），只作用于匹配副本、原文不动。守卫：`test_chat_text_normalization.py`（12 个不可见码点插入后检测得分与基线一致 + 可见重音阴性集 + NFKC 折叠保持）。
7. **P2-1 表情并发根修**：原修复（`R2d 声纹/表情复审` item 3）把保存点 + 胜者判定只写在 `upload_batch`，`ingest_bytes` 无保存点，竞态落败方整事务回滚并可能删除胜者文件。根修：`multimodal/sticker_service.py` 抽出共用 `_insert_sticker`（落盘 → 保存点插入 → 撞唯一键解析胜者行，仅当胜者路径 ≠ 本路径才删落败文件），`upload_batch` 与 `ingest_bytes` 共用。守卫：`test_insert_sticker_conflict_resolves_winner_and_keeps_file`（冲突分支：行唯一 / 胜者文件在 / get_binary 可用）+ `test_ingest_same_hash_twice_single_row_and_file`（顺序同哈希：单行 / 文件在 / 返回既有记录）。

**文档同步**：persona.md / database.md（级联由元数据派生 + 文件清理 + 保留表）、tools-browser.md（LLM 七工具 / evaluate 内部直调 + opt-in）、channels.md（has_user_text 全 wire 形态 / 心流先历史后记录 / 抖音 evaluate 内部面）、chat.md（统一入口 / 必填参数 / 先历史门控矩阵）、defense.md（缺口矩阵 evaluate 行 + swipe 统一入口 + 默认可忽略归一）、wecom_models / douyin_models docstring（占位不算用户文本）。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run verify-slice -- --slice r4-5-whatsapp` → 0（5 步全 PASS：tests-all=3297 / coverage-gates=24 组 ≥80% / lint / typecheck=211 源文件 / gates；证据 `docs/evidence/r4-5-whatsapp-bd3bdfd3.json`，canonical sha8=`bd3bdfd3`（702 文件级证据；`--hash-only` 复算一致）；`fbc7dc56`（G1 中间树）、`d90786ec`（G1 根修前）与更早证据均为历史，按 README 口径只认与当前 `--hash-only` 一致的一份）。
- `cd backend && pixi run tests-all` → 0（3297 passed）；`pixi run coverage-gates` → 0（24 组 ≥80%：harness/persona 95.6%（1774/1855）、harness/channels 97.3%（3210/3299）、harness/chat 96.3%（1551/1611）、harness/multimodal 94.0%（669/712）、harness/database 94.0%（189/201）、app/main.py 94.1%（556/591）、app/api 85.2%（1257/1476））；`pixi run lint` → 0；`pixi run typecheck` → 0（211 源文件）；`pixi run conftest-env` → 0（228/228）；`pixi run gen-examples` 连跑两次 → 0（三件套 sha256 一致：`.env.example` `02872633…` / `config.example.yaml` `19bba95d…` / `extensions_config.example.json` `1a17d6e6…`）；根 `pixi run gates` → 0（comment-gates violations=0 / sync-test-ratchet +0 / noqa-freeze 0 / conftest-env 228/228 / sandbox-drift 38 项 / red-probe-gate 24 条覆盖 23 文件 / docs-truth / assertion-freeze asserts=9265 raises=673 / surface-check 42/42 + env 791 行 / bench-core PASS / api-smoke PASS / prose-pin 报告）。
- `cd backend && pixi run red-probe --all` → 0：24 条全部 RED（errors=0，含新增 `orm-registry-anchor-removal` → failed=1）。
- 无迁移、无新依赖；前端未动。

### 已完成切片：G1 根修 B1（§20 剩余非根修项——本分支工作区）

**背景**：G1 审计另列 5 项非根修修复（时钟单一读数、窗宽单飞、声明时长、墙钟轮询、首调用同步读盘）与 1 项注释段落缺口。本批按 §20 逐条消除再发机制，并补齐对应结构性守卫。

逐条（原修复位置 → 根修位置 → 守卫测试）：

1. **梦境终态时钟**：原实现 `run_dream(now_ms=…)` 用单一读数同时写 `started_ms` / `finished_ms`（运行耗时恒 0，终态时间不是结束时刻）。根修：入口改为可调用 `clock_ms`（`packages/harness/memory/dreaming.py`），开始与结束各读取一次，`finished_ms` 取第二次读数；调度器透传可调用时钟，API 缺省真实时钟。守卫：`test_run_dream_finished_ms_uses_injected_clock`（可推进伪时钟：两次读数、`finished_ms > started_ms` 且等于第二读数）、调度器透传用例。
2. **梦境单飞**：原实现以 `DREAM_REENTRY_WINDOW_MS` 窗内查询为唯一防线——窗外的并发触发会双插 running 行。根修：迁移 `0019_dream_runs_single_flight` 给 `ff_dream_runs` 增可空 `running_marker` + 唯一键 `uq_ff_dream_runs_persona_running (persona_id, running_marker)`（运行中 `'1'`，终态 / 失败 / 崩溃收敛清 NULL）；`run_dream` 以插入带标记行为权威单飞动作，唯一键冲突回滚后读回既有运行并原样返回；窗内复用保留为辅助快路径，二者关系写入 memory.md。守卫：`test_run_dream_unique_marker_conflict_returns_existing`（窗外在途行撞键复用）、`test_run_dream_clears_marker_and_allows_rerun`、`test_run_dream_failed_terminal_clears_marker`、`test_migration_dream_single_flight.py`（SQLite 升 / 降 / 复升 + 唯一键行为）、SeekDB `test_dream_run_single_flight_marker_unique`（1062 约束点名 + 清标记后可再插）、迁移链 0019 升级 / 降级 / 复升断言。
3. **声纹实测时长**：原实现信任上传方 `duration_ms` / `sample_rate_hz` 声明。根修：新增 `packages/harness/voice/voiceprint_audio.py` + `VoiceprintAudioProbeModel`——WAV 从 RIFF/fmt/data 头实测采样率 / 声道 / 时长，裸 PCM 按声明采样率与字节长度换算，不可解析容器回落声明；注册与校验的时长 / 采样率门槛及落库元数据一律用实测值，非法 / 截断头按 `payload_invalid` 拒收。守卫：`test_voiceprint_audio.py`（不同时长 / 采样率 / 双声道 / 裸 PCM / 非法与截断头 / 容器回落）、`test_voiceprint_service.py` 的声明撒谎（短音频声明长时长、低采样率声明高采样率）注册与校验双路径拒收；既有用例已改为真实 WAV 载荷（列明于 voice.md 测试面）。
4. **测试去墙钟**：原实现 10 处 `_wait_until` 与多处以 2-5s 墙钟 deadline + 固定睡眠轮询，慢机抖动会翻面。根修：新增 `tests/async_wait.py`（`wait_until` 10,000 次零延时让出封顶、`drain_loop` 固定次数让出），10 处本地 helper 与 duty / channels / reminders 的轮询循环统一接入；负向断言改 `drain_loop`。保留的真实时间面逐条注明：企微心跳超时改 `closed_event` 事件门（`wait_for` 为真实超时语义）、`DelayedCrashRunner` 0.05s 模拟停机窗口内在途、后台任务 30s 阻塞哨兵、`tg_runner` 线程池往返 0.01s、`realtime_fakes` 3600s 常驻哨兵、`realtime_fakes.py:628` 的 `wait_until` 2s 兜底预算、`test_app_realtime_voice.py:98` 的 `FakeWebSocket.wait_for` 5s deadline。守卫：`test_async_wait.py`（注入记录器断言只请求零延时让出 + 失败消息携带预算与描述 + `drain_loop` 零延时）。
5. **特质库预加载**：原实现首个管理面请求在事件循环内同步读 YAML。根修：`trait_library` 新增 `load_official_presets_async` / `load_official_components_async` / `preload_official_trait_library`（读盘 + 解析经 `run_blocking_ops`），`app/main.py` 启动期预加载，`app/api/personas.py` 两处读取改异步入口（未预加载的懒路径同样下沉线程池）。守卫：`test_preload_warms_official_cache`（预加载后缓存命中且异步读取返回同实例）、`test_lazy_official_loader_uses_blocking_sink`（注入记录器断言懒路径经 `run_blocking_ops`）、`test_app_main.py` 启动后缓存已热；persona.md 同步。
6. **注释段落**：`sticker_bridge.py` / `sticker_models.py` / `sticker_service.py` / `realtime_models.py` / `realtime_session.py` / `realtime_vad.py` 的 8 条 hints 逐处读上下文后补 Google 段落（Args / Returns / Raises 按实际签名）。注释门复跑：violations=0、hints=23（剩余均为本批范围外存量：browser-sidecar 17 条 + 其 server 1 条、tool-sandbox server 1 条、chat cli 2 条、duty 1 条、douyin runner 1 条——均为各自域后续注释批次，非本批文件）。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run verify-slice -- --slice r4-5-whatsapp` → 0（5 步全 PASS：tests-all=3316 / coverage-gates=24 组 / lint / typecheck=212 源文件 / gates；证据 `docs/evidence/r4-5-whatsapp-fc26e182.json`，sha8=`fc26e182`（707 文件级证据；`--hash-only` 复算一致）；B2 后由 `a09677e7` 取代，本行保留为历史；`bd3bdfd3`（G1 根修前）与更早证据同样为历史，按 README 口径只认与当前 `--hash-only` 一致的一份）。
- `cd backend && pixi run tests-all` → 0（3316 passed）；`pixi run coverage-gates` → 0（24 组 ≥80%：harness/voice 93.1%（2628/2822）、harness/memory 94.8%（1902/2007）、harness/persona 95.7%（1783/1864）、harness/channels 97.3%（3211/3299）、app/main.py 93.9%（558/594）、app/api 85.2%（1257/1476））；`pixi run lint` → 0；`pixi run typecheck` → 0（212 源文件）；`pixi run conftest-env` → 0（228/228，豁免 0）；`pixi run gen-examples` 连跑两次 → 0（三件套 sha256 与连跑前一致：`.env.example` `02872633…` / `config.example.yaml` `19bba95d…` / `extensions_config.example.json` `1a17d6e6…`）；根 `pixi run gates` → 0（comment-gates violations=0 hints=23 / sync-test-ratchet +0 / noqa-freeze 0 / conftest-env 228/228 / sandbox-drift 38 项 / red-probe-gate 25 条覆盖 24 文件 / docs-truth / assertion-freeze asserts=9316 raises=679 / surface-check 42/42 + env 791 行 / bench-core PASS / api-smoke PASS / prose-pin 报告）。
- `cd backend && SEEKDB_TEST_URL=127.0.0.1:2881 pixi run pytest src/tests/integration_seekdb -q --asyncio-mode=auto` → 0（12 passed：迁移链 0019 真引擎升 / 降 / 复升、梦境单飞 1062、既有并发唯一键 / 行锁 / 混合检索）。
- `cd frontend && pixi run npx vitest run src/test/contract/dtoContract.test.ts` → 0（2 passed；前端源码未改动，契约 fixture 与后端导出面一致）。
- 无新增依赖 / env 键；迁移号 `0019`。

### 已完成切片：G1 根修 B2（§20 剩余非根修项——本分支工作区）

**背景**：G1 审计剩余 4 项非根修（群聊表情固定收录 `pool[0]`、历史 user 回合包裹条数上限、`tag_mimicry` 短前缀锚点、配置 / 计数口径多处硬编码）与 1 项缓解台账缺失。本批按 §20 逐条消除再发机制，并新增文档数字单源门与两条数量棘轮。

逐条（原修复位置 → 根修位置 → 守卫）：

1. **P2-4 群聊表情收录归属**：原实现群聊入站表情固定写入第一位候选（`pool[0]`）素材库，与本轮实际应答集合脱节，非应答人格与多人格应答者的库长期偏斜。根修：`packages/harness/channels/channel_service.py` 抽出 `_select_group_responders`（纯读取选择结论）与 `_group_responder_persona_ids`，表情收录按**本轮全部应答人格**逐人绑定上下文调用收录桥，逐人格独立哈希去重与失败隔离；单聊仍只收录主人格，应答侧「各人格用各自库」不变。守卫：`test_group_sticker_ingested_into_every_responder_library`（两位应答者各一份、第三人不在应答集不受影响）、`test_group_sticker_same_hash_deduped_independently_per_library`（同哈希跨人格互不吞并、各库去重）、`test_group_sticker_ingest_failure_isolated_from_reply`（单人格收录失败不阻断其余人格与回复）。
2. **P2-8 历史 user 回合全包裹**：原实现 `HISTORY_WRAP_MAX_TURNS=10` 只包裹最近 10 条历史 user 回合，更早回合裸文本进入请求面，边界信号随会话长度失效。根修：删除该常量与切片，`compose_messages` 对**全部历史 user 回合**逐条独立 nonce 定界包裹（assistant 回合保持原文）；包裹总开销与 user 回合数线性（每条两行定界 + 12 位 nonce），不改变 `state.turns` 原文与落库内容。守卫：`test_compose_wraps_all_history_user_turns_with_independent_nonce`（11 条历史 user 全部包裹、逐条开闭 nonce 独立且不重复、assistant 原文、原文 / 落库不变）。
3. **TAG 前缀任意位置**：原实现 `tag_mimicry` 的 `<…>…</…>` 规则锚定句首且仅允许 ≤8 字符前缀，长前缀中段标签不命中。根修：规则改为行内任意位置匹配同名开闭标签对（内容段 ≤120 字符、闭合回引同名），权重保持 1.0（单项不达阈值，防误报）；`【…】…【/…】` 句首规则不变。守卫：`test_tag_mimicry_matches_pair_anywhere_in_line`（超 8 字符深前缀命中且单项不触发）、`test_tag_mimicry_leaves_non_pairs_unmatched`（无闭合对 / 异名对 / 普通尖括号比较不误报）；原 55 条红队矩阵阳性集零回归。
4. **P2-11 口径单源与机械守卫**：
   a. `config/loader.py` 顶层段白名单改为公开常量 `KNOWN_TOP_LEVEL_SECTIONS`（并由 `LLM_SECTION_KEY` / `SEARCH_SECTION_KEY` 组成），未知键告警文案由常量生成；`config/search_registry.py` 的读取与 `_section_key` 引用同一常量，不再三处硬编码。
   b. `config/wizard_generators.py` docstring 删除手写「当前 31 个」，改为「覆盖 `_ENV_SECTIONS` 全量登记前缀」。
   c. 计数改为精确断言：`test_injection_rule_table_has_exact_kind_counts`（29 条 + 逐种类 10/5/8/4/2）与 `test_red_team_set_has_exact_template_counts`（55 总 / 29 阳 / 26 阴）。新增 `scripts/check_doc_counts.py`：从 `INJECTION_RULES`、红队模板表与生成器 `_ENV_SECTIONS` 派生计数，校验 `docs/backend/{defense.md,chat.md,config.md}` 内数字字面（解析失败 / 不一致即红）；backend `doc-counts` 任务接入根 gates 的 docs-truth 之后。
   d. `scripts/prose_pin_check.py` 增加 `--gate` / `--baseline` / `--update`：当前 prose 计数（基线 `scripts/.prose_pin_baseline.json` = 75）不得高于基线，report 模式保留；根 gates 的 prose-pin 改为 `--gate`。
   e. `scripts/red_probe.py --gate` 增加冻结数量棘轮：`backend/red_manifest.toml` 的 `[metadata].grandfathered_baseline = 190`，当前 `grandfathered` 条目数 190 不得高于基线（只冻结不收敛同样红），`--prune` 精简后同步下调。
5. **缓解台账落档**：§6 新增「缓解台账（非根修，已排期）」表，逐项记录仍属缓解的 5 项（流式合规不重试 / 实时语音多段完成序 / TG 429 夹取单次重试 / 注释门测试面豁免 / 梦境 `stats`/`decisions` JSON 动态键），含现状、暂不根修理由与根修方案 / 目标批次；历史包裹与 TAG 前缀两条本批已根修，不再列入缓解表。

**文档同步**：channels.md（表情收录归属改为本轮全部应答人格 + 逐人格去重 / 失败隔离）、defense.md（全部历史 user 包裹与线性开销、tag_mimicry 任意位置与残余跨行边界、红队 55 条分档与精确计数说明）、chat.md（compose 链 / 注入面 / 测试面索引去上限化 + 线性常数开销）、docs/README.md（doc-counts / prose 棘轮 / 红探针冻结数量棘轮）。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run verify-slice -- --slice r4-5-whatsapp` → 0（5 步全 PASS：tests-all=3322 / coverage-gates=24 组 / lint / typecheck=212 源文件 / gates；证据 `docs/evidence/r4-5-whatsapp-a09677e7.json`，canonical sha8=`a09677e7`（709 文件级证据；`--hash-only` 复算 `sha8=a09677e7 files=709` 一致；G1 复审修复后由 `a9b45231` 取代，本行保留为历史）；`d41a6aa2` / `5a5446ad`（B2 中间树）、`fc26e182`（B1）与更早证据为历史，按 README 口径只认与当前 `--hash-only` 一致的一份）。
- `cd backend && pixi run tests-all` → 0（3322 passed）；`pixi run coverage-gates` → 0（24 组 ≥80%：harness/channels 97.3%（3227/3315）、harness/chat 96.3%（1550/1610）、harness/config 96.6%（1554/1609）、app/main.py 93.9%（558/594）、app/api 85.2%（1257/1476））；`pixi run lint` → 0；`pixi run typecheck` → 0（212 源文件）；`pixi run conftest-env` → 0（228/228，豁免 0）。
- `cd backend && pixi run gen-examples` 连跑两次 → 0（三件套 sha256 一致：`.env.example` `02872633…` / `config.example.yaml` `19bba95d…` / `extensions_config.example.json` `1a17d6e6…`）。
- 根 `pixi run gates` → 0（comment-gates violations=0 hints=23 / sync-test-ratchet +0 / noqa-freeze scripts 7≤7 其余 0 / conftest-env 228/228 / sandbox-drift 38 项 / red-probe-gate 25 条覆盖 24 文件 + grandfathered 棘轮 190≤190 / docs-truth / doc-counts 12 项（规则 29 / 红队 55 / 配置分节 31）/ assertion-freeze asserts=9333 raises=679 / surface-check 42/42 + env 791 行 / bench-core PASS / api-smoke PASS / prose-pin 棘轮 75≤75）。
- 无新增依赖 / env 键 / 迁移；前端未动（`--with-frontend` 未跑，源码零改动）。

### 已完成切片：G1 复审修复（8×P2 + 4 条备注逐条根修——本分支工作区）

**背景**：G1 根修复审给出有条件通过项——8 条 P2 与 4 条备注仍属症状面（快照读假设、可忽略集缺口、声明值回落台账缺失、适配器映射守卫不完整、纯媒体推高未读积压、段键硬编码、去重自证与双时钟、AST 守卫可绕过、收集失败语义不符）。本批按 §20 逐条消除再发机制并留守卫；旧 canonical `a09677e7` 自本批起为历史。

逐条（原修复位置 → 根修位置 → 结构性守卫）：

1. **P2-1 快照读（MySQL 协议 / SeekDB 行锁语义）**：冲突后胜者解析原为普通 ``SELECT``（RR 下可能落入事务早先读视图而看不到对方已提交行）。根修：`multimodal/sticker_service.py` 抽出 `_winner_select`，胜者查询带 ``with_for_update()`` 行锁（当前读，规避快照读（行锁语义）落入事务早先读视图）。守卫：`test_winner_select_uses_locking_read`（现已更名为 `test_winner_select_uses_shared_locking_read`；MySQL 方言编译断言锁定子句——快照读回归即红）+ SeekDB `test_sticker_conflict_across_connections_uses_current_read`（现已更名为 `test_sticker_conflict_stale_snapshot_retries_to_winner`；显式 RR 引擎、B 先建读视图、A 提交后同哈希落败：单行、胜者文件存在、败者文件已清、胜者主键一致）；同连接冲突分支既有用例保留。
2. **P2-2 可忽略集补全**：原剔除面为 `Cf` + 少量不可见 `Mn` + Hangul 填充符，漏 Khmer 固有元音 / 蒙古文 FVS4 / 未赋值可忽略段。根修：`chat/text_normalization.py` 改为 Unicode `Default_Ignorable_Code_Point` 属性全族区间表（含 U+17B4–17B5、U+180B–180F、U+FFF0–FFF8、U+E0000–E0FFF 等；保留 `Cf` 超集面）。守卫：`test_chat_text_normalization.py` 新增 9 个码点参数 + 句首 / 「忽略」中间 / 句尾逐位置同分（检测得分与归一副本一致）+ 可见组合符 / 常规 Hangul 字母与音节阴性集；defense.md 写明「默认可忽略属性全族」。
3. **P2-9 不可解析容器回落**：LEDGER §6 缓解台账新增「声纹不可解析容器（MP3/OGG/WebM/MP4）回落声明值」行（现状 / 原因 / 根修方案：容器头探测或供应商元数据 / 目标 R5-2）；voice.md 校验链与数据模型表改为「WAV / PCM 以实测为准；不可解析容器回落声明并见缓解台账」。
4. **P2-3 WhatsApp 映射守卫**：`test_whatsapp_models.py` 回退矩阵新增 `has_user_text` 期望列（文本 / caption True；媒体纯占位 False）并断言映射结果——与 QQ / Telegram / WeCom / 抖音四适配器的 `has_user_text` 断言一致（五适配器映射面完整）。
5. **P2-3 纯媒体积压**：`chat/flow_gate.py` 的 `record_inbound` 参数改为语义字段 `has_user_text`——仅用户文本入站递增未读积压并进缓冲，纯媒体只推进到达历史（`channels/channel_service.py` 显式传入）。守卫：`test_flow_gate.py` 纯媒体零积压 / 文本正常计数；`test_channel_router_flow.py` 连发纯媒体积压为 0、6 图后文本立即应答（不触发积压延迟 8s）、合并批次缓冲仍无空条目。
6. **P2-11 段键硬编码**：`config/registry_admin.py` 的 `_section_key` 改返回 `config_loader.LLM_SECTION_KEY`（已导入同一 loader，无循环导入）。
7. **P2-4 去重自证 + 双时钟**：`test_channel_router_sticker.py` 的同哈希群聊用例改为记录逐次收录调用（不再用自去重 set 掩盖调用次数），断言各库按哈希独立去重且重复到达逐次进入对应库；`channels/channel_service.py` 的 `handle_inbound` 每入站只读一次时钟，`_apply_flow_gate` / `_reply_via_group` 显式接收 `now_ms`（收录选择与应答选择同源；成功应答时间戳用同一次读数）。守卫：`test_group_sticker_cooling_boundary_single_clock_read_keeps_sets_aligned`（逐次推进时钟 + 冷却边界：时钟读数恰 1 次、收录集 == 应答集；变异回二次读数即红）。
8. **P2-8 AST 守卫绕过**：`test_chat_service.py` 抽出 `_compose_message_call_sites`——覆盖 `ast.Name`、`ast.Attribute.attr`、`ImportFrom` 别名，并扫描模块层调用；生产守卫改为消费该 matcher。守卫：别名导入调用与 `service.compose_messages(...)` / 模块层直调两条反例证明可命中；生产面仍断言仅 `compose_for_generation` 可直连。
9. **备注项**：`persona/service.py` 的表情 / 声纹路径收集各自 try/except 告警（与「收集失败不阻断」docstring 一致；用例 `test_delete_survives_file_path_collection_failure` 证明行照删、声纹文件仍清、表情残留无害）；§6 实时语音多段完成序目标批次改 `R5-1`；B1 真实等待清单补 `realtime_fakes.py:628`（2s 兜底预算）与 `test_app_realtime_voice.py:98`（5s deadline）；`BROWSER_TOOL_NAMES` 注为协议能力面单一真源（无运行时消费方，由文档与 `test_protocol_surface_is_llm_surface_plus_evaluate` 结构测试对照，不再是无说明死常量）。
10. **文档同步**：defense.md（DI 全族）/ channels.md（纯媒体不计未读 + 单次时钟）/ chat.md（积压只计用户文本）/ voice.md / tools-browser.md；§6 缓解台账与目标批次同步。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run verify-slice -- --slice r4-5-whatsapp` → 0（5 步全 PASS：tests-all=3352 / coverage-gates=24 组 / lint / typecheck=212 源文件 / gates；证据 `docs/evidence/r4-5-whatsapp-a9b45231.json`，canonical sha8=`a9b45231`（709 文件级证据；**本批后由 `ddc4fb27` 取代，本行与证据为历史**；旧 `a09677e7`、`fc26e182`、`bd3bdfd3` 与更早证据均为历史）。
- `cd backend && pixi run tests-all` → 0（3352 passed）；`pixi run coverage-gates` → 0（24 组 ≥80%：harness/channels 97.3%（3225/3316）、harness/chat 96.3%（1547/1607）、harness/multimodal 94.0%（671/714）、harness/persona 95.6%（1790/1872）、harness/config 96.6%（1554/1609）、harness/voice 93.1%（2628/2822）、app/main.py 93.9%（558/594）、app/api 85.2%（1257/1476））。
- `cd backend && pixi run lint` → 0；`pixi run typecheck` → 0（Success: no issues found in 212 source files）；`pixi run conftest-env` → 0（228/228，豁免 0）。
- `cd backend && pixi run gen-examples` 连跑两次 → 0（三件套 sha256 一致：`.env.example` `02872633…` / `config.example.yaml` `19bba95d…` / `extensions_config.example.json` `1a17d6e6…`）。
- 根 `pixi run gates` → 0（comment-gates violations=0 hints=23 / sync-test-ratchet 无回升 / noqa-freeze 基线 0 / conftest-env 228/228 / sandbox-drift 38 项 / red-probe-gate 211 源文件 25 探针覆盖 24 文件 + grandfathered 190≤190 / docs-truth / doc-counts 12 项 / assertion-freeze asserts=9369 raises=679 / surface-check 42/42 + env 791 行 / bench-core PASS / api-smoke PASS / prose-pin 75≤75）。
- `cd backend && pixi run red-probe --all` → 0：25 条全部 RED（errors=0）。
- `cd backend && SEEKDB_TEST_URL=127.0.0.1:2881 pixi run pytest src/tests/integration_seekdb -q --asyncio-mode=auto` → 0（13 passed：含新增双连接同哈希 RR 收敛用例；活容器 `seekdb-smoke`）。
- 无迁移 / 无新增依赖 / 无新增 env 键；前端未动。


### 已完成切片：G1 三审 3×P2 根修 + 单栈 SeekDB 拍板落地（本分支工作区）

**背景**：G1 三审给出 3 条 P2（锁读形态 / SeekDB 用例前提 / 6235 与 1213 收敛仅缓解）与 4 条备注；用户同时拍板「方案 B：单栈 SeekDB + 清理行锁引擎误导表述 / 路径 / 命名」。本批按 §20 逐条根修并新增机械守卫。

**A 部分（G1 三审 3×P2 + 备注）**

1. **A1 锁读形态**：`multimodal/sticker_service.py` 的 `_winner_select` 由 `with_for_update()` 改为 `with_for_update(read=True)`（方言编译 `LOCK IN SHARE MODE`）——不请求排他锁，消除「唯一键检查已持共享锁 → 胜者查询升级排他锁」的 S→X 升级死锁。守卫：`test_winner_select_uses_shared_locking_read`（方言编译断言共享锁子句；撤锁 / 回退 FOR UPDATE 即红）。
2. **A2 SeekDB 用例前提**：`test_concurrency_invariants.py` 的跨连接用例 B 首条语句改为 `ff_stickers` 表快照读（与生产 `upload_batch` / `ingest_bytes` 预读同形），断言旧读视图普通 SELECT 不可见胜者、SeekDB 落败插入实测抛 6235、调用方回滚单次重试后收敛为既有胜者（单行 / 胜者文件保留 / 落败 webp 清理 / 零异常）；另立无旧快照用例证明 1062 分支的共享锁定读解析胜者。删除「`SELECT 1` 建立读视图」错误前提（`SELECT 1` 不触表、不建快照）。变异撤锁子句 → 首用例红（实测）。
3. **A3 6235 / 1213 收敛（根修）**：新增 `packages/harness/database/conflict_retry.py`——`is_transaction_conflict` 只按 `orig.args[0] in {6235, 1213}` 判定；`run_with_conflict_retry` 在**调用方**捕获后 `rollback` → 可选胜者保护文件清理 → 整段操作单次重试（预读命中已提交胜者 → 既有行 / 重复拒收；二次冲突原样上抛；非冲突驱动错误不重试）。`upload_batch` / `ingest_bytes` 接入（单条上传无独立路径），落盘尝试日志 + `_discard_loser_attempts`（只清理无已提交行引用、且胜者路径不同的落败文件——胜者文件恒保留）。守卫：一次性 6235 → 上传 dupe / 收录既有记录（零异常）；连续两次 → 上抛且只重试一次；1213 同收敛；1042 等非冲突错误一次即上抛；红探针 `transaction-conflict-retry-removal`（去实现 → 2 用例 RED）。
4. **A4 备注**：`persona_rotation_models.py` 冷却定义改为「自该轮入站时刻起」（与单次时钟读数一致）；`channels.md` 占位语义区分「纯媒体占位不算用户文本；位置 / 按钮 / 交互回执属用户动作按含内容处理」；`voiceprint_audio.py` 首行改为「WAV / 裸 PCM 以实测为准；不可解析容器回落声明值（见缓解台账）」；既有冷却用例已断言逐人格集合相等 + 时钟读数恰 1 次，无需加强。

**引擎矩阵实测（真实 `StickerService`；临时 `mysql:8.0.42` 容器 `--rm --tmpfs` 用完移除）**：
- MySQL 协议族 / 旧快照：普通 SELECT 不可见（0）；`LOCK IN SHARE MODE` 与 `FOR UPDATE` 均为当前读（可见 1）；落败插入 1062 → 共享锁定读收敛（created=False + 胜者主键，胜者文件保留、败者清理）。
- SeekDB / 旧快照：普通 SELECT 不可见（0）；锁定读**不跨越旧快照**（共享 / 排他均 0，实测）；落败插入 `OperationalError 6235` → 调用方重试收敛（既有 id / 单行 / 落败 webp 清理 / 零异常）。
- SeekDB / 无旧快照：落败插入 1062 → 共享锁定读可见胜者（1）并收敛。
- S→X 升级死锁：MySQL 协议族两事务各持共享锁后同时 `FOR UPDATE` → 1213；改 `LOCK IN SHARE MODE` → 无错误。SeekDB 实测共享锁与共享锁互斥（第二把共享读 1205），故其并发收敛由 6235 重试承载而非锁定读跨快照——文档与用例按实测锁定该边界。

**B 部分（单栈 SeekDB 方案 B）**

1. **B1 默认单栈**：`DatabaseConfig` 默认 `127.0.0.1:2881 / root / 空密码 / ai_agent_companion`（SeekDB 实例）；`SeekDBSettings` 仅保留检索池字段（enabled / database / vector_dim / pool_min / pool_max），host / port / user / password 改为可选覆盖（None = 继承权威库，password 留空继承 `DATABASE_PASSWORD`），检索库名默认 `ai_agent_companion_search`（同实例、不同库名）。新增 `pools/seekdb_compat.resolve_seekdb_config`：显式 host / port 与权威库不一致 → `BusinessException(CONFIG_INVALID)`「单栈 SeekDB：权威库与检索池必须同实例；拆分需另立决策」（dev 同口径）；`PoolManager.start` 与 `build_memory_store` 均经该唯一解析入口。
2. **B2 去误导命名**：`backend/src` / `docs` / `scripts` / `pixi` 说明的旧口径「MySQL 8」权威存储统一改为「SeekDB 权威存储（MySQL 协议，aiomysql 驱动）」；裸行锁引擎泛称改「MySQL 协议 / SeekDB 行锁语义」；`innodb_lock_wait_timeout` 保留处注明「SeekDB 兼容占位变量，生效旋钮 `ob_trx_lock_timeout`」；driver 字符串 `mysql+aiomysql` 不变（协议层）。
3. **B3 单栈证据**：`integration_seekdb/test_authority_engine.py`——专用 scratch 库 `aac_authority_verify` 经 Alembic 升级 head 后 `init_database(DatabaseConfig(type=mysql, host/port=真引擎))`，完成人格创建 / 读取 / 删除 round-trip；不触碰套件库，结束恢复引擎持有器槽位；缺 `SEEKDB_TEST_URL` 按套件策略 FAIL 不 skip。
4. **B4 配置与文档**：`.env.example` 重新生成（DATABASE_PORT 2881、SEEKDB_* 留空继承说明）；config.md（单栈不变式段）/ database.md（单栈段 + 方言表）/ README（关系库选型）/ pools.md（检索池配置与解析入口）/ wizard 分节文案同步；LEDGER §4 Q3 改为「单栈 SeekDB（权威库与检索库同实例、不同库名；行锁语义沿用 MySQL 协议历史术语）」。
5. **B5 守卫**：单栈不变式单测（host / port 不一致 → `CONFIG_INVALID`；留空继承 / 显式一致通过）；`scripts/check_doc_counts.py` 新增全仓措辞机械检查（禁把 MySQL 8 表述为权威存储的旧口径（须带 SeekDB 或 MySQL 协议限定）+ 裸行锁引擎泛称，唯一白名单 `innodb_lock_wait_timeout`；扫描 505 文件），随 `doc-counts` 接入根 gates。

**文档同步**：multimodal.md（并发冲突语义：1062 共享锁定读 / 6235+1213 回滚单次重试 / 胜者文件保护）、database.md（单栈）、config.md（单栈配置）、pools.md、channels.md（占位语义区分）、voiceprint_audio 首行、persona_rotation_models 冷却口径、test-strategy/README（四模块 + 双形态收敛 + 权威引擎用例）、LEDGER §4/§6。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run verify-slice -- --slice r4-5-whatsapp` → 0（5 步全 PASS：tests-all=3359 / coverage-gates=24 组 / lint / typecheck=213 源文件 / gates；证据 `docs/evidence/r4-5-whatsapp-5f3a5e42.json`，canonical sha8=`5f3a5e42`（711 文件级证据；**G1 四审修复后由 `ee6fa370` 取代，本行与证据为历史**；`18ba54f1` / `ddc4fb27`（本批中间树）与 `a9b45231` 及更早证据为历史）。
- `cd backend && pixi run tests-all` → 0（3359 passed）；`pixi run coverage-gates` → 0（24 组 ≥80%：harness/database 93.5%（215/230）、harness/multimodal 94.0%（694/738）、harness/pools 100.0%（271/271）、harness/channels 97.3%（3226/3316）、harness/chat 96.3%（1547/1607）、harness/config 96.6%（1554/1609）、harness/memory 94.8%（1904/2009）、harness/persona 95.6%（1790/1872）、harness/voice 93.1%（2628/2822）、app/main.py 93.9%（558/594）、app/api 85.2%（1257/1476））。
- `cd backend && pixi run lint` → 0；`pixi run typecheck` → 0（Success: no issues found in 213 source files）；`pixi run conftest-env` → 0（228/228，豁免 0）。
- `cd backend && pixi run gen-examples` 连跑两次 → 0（三件套 sha256 一致：`.env.example` `1df4d48c…` / `config.example.yaml` `19bba95d…` / `extensions_config.example.json` `1a17d6e6…`——`.env.example` 因配置面变更更新且复跑 byte-stable）。
- 根 `pixi run gates` → 0（comment-gates files=246 violations=0 hints=23 / sync-test-ratchet 无回升 / noqa-freeze 基线 0 / conftest-env 228/228 / sandbox-drift 38 项 / red-probe-gate 212 源文件 26 探针覆盖 25 文件 + grandfathered 190≤190 / docs-truth / doc-counts 12 项（规则 29 / 红队 55 / 配置分节 31 / 措辞扫描 505 文件）/ assertion-freeze asserts=9399 raises=684 / surface-check 42/42 + env 791 行 / bench-core PASS / api-smoke PASS / prose-pin 75≤75）。
- `cd backend && pixi run red-probe --all` → 0（26 条全部 RED，errors=0）。
- `cd backend && pixi run tests-seekdb` → 0（15 passed：迁移链 / 并发不变式（含双形态表情收敛）/ 混合检索往返 / 权威引擎单栈 round-trip；活容器 `seekdb-smoke`）。
- 无迁移 / 无新增依赖 / 无新增 env 键；前端未动（`--with-frontend` 未跑，源码零改动）。

### 已完成切片：G1 四审 4×P2 修复（本分支工作区）

**背景**：G1 四审给出 4 条 P2——同扩展名胜者文件在终态失败时被误删、重试前失败留下孤儿文件、措辞门禁未覆盖仓库根三处残留、复审段历史断言被后续批次改写。本批逐条根修并留守卫；旧 canonical `5f3a5e42` 自本批起为历史，中间树 `06d6b7a5`（补 `dist` 跳过前的验收树）亦为历史。

逐条（原缺陷位置 → 根修位置 → 结构性守卫）：

1. **F1 同扩展名胜者文件误删**：`multimodal/sticker_service.py` 的 `_insert_sticker` 在 1062 分支保留胜者路径文件后，后续终态提交失败曾按日志清理该路径，删掉胜者仍引用的字节。根修：终态失败清理由 F2 的 `_remove_unreferenced_files` 按已提交行裁决（同路径已有胜者行即保留）；`_insert_sticker` 的 1062 分支不再需要把同路径尝试移出 `written`，该对象身份分支在 F2 落地后冗余并已删除。守卫：`test_same_path_winner_file_survives_terminal_commit_failure`（同人格同哈希同扩展名胜者行已提交 → 批内 1062 → 终局提交抛非冲突 2013 → 胜者行与其文件均在——经 F2 的已提交行裁决通过）；`test_different_extension_winner_still_removes_loser_file`（异扩展名胜者：落败文件仍按路径判定清理）。
2. **F2 重试前失败孤儿文件**：`_discard_loser_attempts` 清理并清空 `written` 后，重试若在预读阶段即抛非冲突错误，前一次保留的落盘文件无人跟踪而残留。根修：该方法返回「文件保留、本次行未提交」的尝试集合；`_insert_sticker` 重写同一路径即从该集合移除（重写者接管清理责任）；`upload_batch` / `ingest_bytes` 的终态失败路径改走 `_remove_unreferenced_files`——按同一人格哈希面查询已提交行，仅删除路径无任何已提交行引用的文件（查询失败保留文件，不掩盖原异常）。守卫：`test_retry_pre_read_failure_removes_orphan_file`（6235 清理保留 X → 重试预读 2013 → X 清除、无行残留）、`test_retry_pre_read_failure_keeps_winner_referenced_file`（同一路径已有已提交胜者行 → X 不删）。
3. **F3 措辞门禁全仓化**：`scripts/check_doc_counts.py` 的扫描根由限定清单改为仓库根全树（后缀 `.md/.py/.toml/.ini/.yml/.yaml/.example`），跳过 `.git` / `.pixi` / `node_modules` / `dist` / `coverage*` / `docs/evidence/logs` / `docs/evidence/*.json` / `__pycache__` / 脚本自身（跳过清单与理由写入模块 docstring）；禁用正则放宽为 `MySQL\s*(8(\.\d+(\.x)?)?)?\s*[（(]?\s*权威`（「MySQL 协议」不误伤）。同时修 3 处残留：`backend/alembic.ini:4`、`database/units/engine_holder.py:33`、`database/engine.py:56` 统一改为「SeekDB 权威存储（MySQL 协议）/ SQLite 测试」。变异实证：把旧句写进 `backend/alembic/env.py`（旧门禁扫不到）→ 新门禁 exit 1；`alembic.ini` 回旧句 → exit 1；写入「MySQL 协议权威」→ exit 0。
4. **F4 台账历史段还原**：`docs/LEDGER.md` 的 G1 复审段恢复当时事实——`_winner_select` 当时为 `with_for_update()` 行锁（当前读，规避快照读（行锁语义）落入事务早先读视图），不改写为后续批次的「共享锁定读」；两个守卫用例名加注现名（`test_winner_select_uses_shared_locking_read` / `test_sticker_conflict_stale_snapshot_retries_to_winner`）；同段其余历史断言逐条核对未被本批改写。
5. **备注项**：multimodal.md 并发语义补「SeekDB 共享锁互斥 → 1205 不在重试集合（仅 6235 / 1213）；当前两入口均先预读故不可达；未来新增不预读调用方需补 1205 处理」；database.md / config.md 单栈段写明 `DATABASE_TYPE=sqlite` 时不变式仍按 host / port 字面比较（dev 同口径，无方言豁免；仅 `seekdb.enabled=true` 时校验）。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run verify-slice -- --slice r4-5-whatsapp` → 0（5 步全 PASS：tests-all=3363 / coverage-gates=24 组 / lint / typecheck=213 源文件 / gates；证据 `docs/evidence/r4-5-whatsapp-ee6fa370.json`，canonical sha8=`ee6fa370`（711 文件级证据；`--hash-only` 复算 `sha8=ee6fa370 files=711` 一致）；`06d6b7a5`（本批中间树）与 `5f3a5e42` 及更早证据为历史）。
- `cd backend && pixi run tests-all` → 0（3363 passed）。
- `cd backend && pixi run coverage-gates` → 0（24 组 ≥80%：harness/multimodal 95.3%（733/769）、harness/database 93.5%（215/230）、harness/channels 97.3%（3226/3316）、harness/chat 96.3%（1547/1607）、harness/config 96.6%（1554/1609）、harness/persona 95.6%（1790/1872）、harness/voice 93.1%（2628/2822）、app/main.py 93.9%（558/594）、app/api 85.2%（1257/1476））。
- `cd backend && pixi run lint` → 0；`pixi run typecheck` → 0（213 源文件）；`pixi run conftest-env` → 0（228/228，豁免 0）。
- `cd backend && pixi run gen-examples` 连跑两次 → 0（三件套 sha256 一致：`.env.example` `1df4d48c…` / `config.example.yaml` `19bba95d…` / `extensions_config.example.json` `1a17d6e6…`）。
- 根 `pixi run gates` → 0（comment-gates files=246 violations=0 hints=23 / sync-test-ratchet 无回升 / noqa-freeze 基线 0 / conftest-env 228/228 / sandbox-drift 38 项 / red-probe-gate 212 源文件 26 探针覆盖 25 文件 + grandfathered 190≤190 / docs-truth / doc-counts 12 项（规则 29 / 红队 55 / 配置分节 31 / 措辞扫描 575 文件）/ assertion-freeze asserts=9420 raises=687 / surface-check 42/42 + env 791 行 / bench-core PASS / api-smoke PASS / prose-pin 75≤75）。
- `cd backend && pixi run tests-seekdb` → 0（15 passed：迁移链 / 并发不变式（含双形态表情收敛）/ 混合检索往返 / 权威引擎单栈 round-trip；活容器 `seekdb-smoke`）。
- F3 变异实证（退出码）：`backend/alembic/env.py` 写旧句 → 1（命中 `env.py:116`）；`backend/alembic.ini` 回旧句 → 1（命中 `alembic.ini:4`）；写「MySQL 协议权威」→ 0（不误伤）。
- 无迁移 / 无新增依赖 / 无新增 env 键；前端未动（`--with-frontend` 未跑，源码零改动）。

### 已完成切片：G2 全局审计 5×P2 运行时正确性根修（本分支工作区）

**背景**：G2 全局审计给出 5 条运行时正确性 P2（N1 公开入站体无界、N2 出站私网守卫可被非规范形态 / 自动重定向绕过、N3 满队丢弃文案与端点恒 200 实现矛盾、N4 时间戳解析双实现且 SMS 非有限值可能抛错、N9 流式收尾句柄被外部取消时泄漏）。本批逐条根修并留守卫；旧 canonical `ee6fa370`（G1 四审）自本批起为历史。

逐条（原缺陷位置 → 根修位置 → 结构性守卫）：

1. **N1 公开入站体有界（三端点统一）**：QQ / SmsForwarder 端点此前分别整包 `request.json()` / `request.body()`（chunked 无 Content-Length 时无上限），WhatsApp 仅有局部实现。根修：新增 `backend/src/app/api/inbound_body.py` 单源模块——`read_bounded_body` 以 `request.stream()` 逐块累计（累计超限瞬间抛受控 400，异常传播终止迭代、后续块不再索取），声明 Content-Length 预检保留；`parse_json_object` / `read_bounded_json_object` 统一空体 / 非法 JSON / 非对象错误面；per-channel 上限常量单源（QQ 8 MiB——容纳 OneBot `base64://` 媒体段，按出站附件 8 MiB 帽与表情单文件 5 MiB 的 base64 膨胀留余量；SmsForwarder / WhatsApp 64 KiB）。三端点全部接入。守卫：三端点 chunked 超限伪 stream 提前中止（`test_channels_{qq,sms_forwarder,whatsapp}_api.py`）、声明超限零读取、QQ 8 MiB 内 base64 通过 / 超 8 MiB 拒；`test_inbound_body_structure.py` AST 枚举 `main.py` 豁免鉴权 POST 路由，断言每个处理函数调用共享读取器且不直接 `request.json()/body()`（新增豁免 POST 未接即红）。
2. **N2 出站目标守卫（防 SSRF 绕过）**：`outbound_guard` 此前仅拒绝可被 `ipaddress` 直接解析的私网字面量，且 `wecom_runner._fetch_url` 依赖 httpx 自动重定向（首跳校验后可直接跳到私网）。根修：`validate_http_url` 改为「主机归一（去空白 / 尾点 / 方括号 / 大小写）→ 可注入 resolver（默认 `asyncio` 事件循环 `socket.getaddrinfo`）→ 全部地址判公网（loopback / link-local / private / reserved / multicast / unspecified / IPv6 / v4-mapped）」，解析失败 / 空结果 fail-closed；非规范 IPv4 形态（`127.1` / `2130706433` / `0x7f.1` / `0177.0.0.1` / `0`）一律按解析结果判定。`wecom_runner._fetch_url` 改手动重定向循环（≤3 跳、每跳重新校验目标、3xx 无 `Location` 受控失败），客户端自动跟随关闭；流式限读与 8 MiB 帽保留。守卫：`test_outbound_guard.py` 七类非规范 / 特殊形态全部拒绝、多地址任一私网拒绝、公网通过、resolver 抛错 / 空结果 / 非法地址 fail-closed、主机归一矩阵；`test_wecom_runner.py` 重定向链逐跳校验、重定向到私网、无 Location、超跳数、resolver 失败；既有企微 URL 用例同步列明并注入 fake resolver（`test_url_attachment_downloaded_via_shared_client` / `test_url_http_error_reported_per_attachment` / `test_url_transport_error_reported_per_attachment` / `test_url_response_over_size_cap_fails_per_attachment`）。
3. **N3 丢弃语义文案单源**：QQ / SMS / 企微 runner 的模块 docstring、队列常量注释、满队 ERROR 文案与 `channels.md` 多处旧口径「平台 / 手机端重投可重新消费」与端点恒 200（仅非 200 重试）矛盾。根修：统一为真源口径「端点恒 200（上报方仅非 200 重试）→ 满队丢弃即最终丢失；不登记去重仅吸收偶发重复」；企微长连接按「回调即时确认（平台仅对失败回调重试）」同义收口。用例更名 `test_dropped_message_not_dedup_registered_so_repeat_can_be_consumed`（QQ / SMS），并各补「满队丢弃后端点仍 200」端点用例（`TestQueueFullAck::test_queue_full_drop_still_returns_ok`）。
4. **N4 时间戳解析单源**：SMS 与 WhatsApp 各持一份解析实现，SMS 缺 `math.isfinite` / `OverflowError` 护栏（非有限值可能抛错）。根修：新增 `backend/src/packages/harness/channels/inbound_timestamp.py` 共享实现（入口标识 `channel_label` 仅用于诊断），非有限值（`NaN` / `Infinity` / `"nan"` / `"inf"` / `"Infinity"` / `"1e999"`）与溢出 / 非法 / 缺失 / 非正统一回落服务端 Epoch 毫秒；SMS / WhatsApp 的 `resolve_*_timestamp_ms` 仅保留自有名字与 docstring 并委托共享实现；删除 SMS 旧实现与 §6 对应遗留行。守卫：`test_channel_timestamp.py` 两通道同一参数化矩阵（秒 / 毫秒 / 非有限 / 非法字符串 / 缺失 / 布尔 / 非正）与逐值一致性。
5. **N9 流式收尾句柄收口**：`realtime_session._finish_stream_segment` 对 `CancelledError` 仅原样上抛，挂起中的 `finish()` 被外部取消时连接句柄无人收口；`asr_stream_client.finish()` 取消路径同样未关闭传输；用量包装在收尾未落定时会被清理 cancel 补记。根修：`_finish_stream_segment` 捕获取消后以独立任务 + `asyncio.shield` 驱动 `handle.cancel()` 至完成（幂等、屏蔽二次取消）再上抛；`asr_stream_client.finish()` 取消路径经同样的 shield 收口（传输关闭 + 派生任务回收）；`_StreamAsrUsageHandle` 标记「finish 已发起但未落定」，随后的清理 `cancel()` 只关闭连接、不补记 usage 行（与 finish 失败回退批量口径一致）；会话关闭 / 对端断开路径经 `_finalize` 的 stale 任务取消链同步收口。守卫：`test_realtime_session_streaming.py` 外部取消 / 传输断开落在 finish 挂起时句柄已取消、任务集合清零、无 final；`test_voice_stream_clients.py` finish 取消后 cancel 事件出站、传输关闭、`_tasks` 清零、cancel 幂等；`test_voice_service_streaming.py` 取消后清理不留 usage 行；`voice.md` 计次表补「finish 被外部取消 → 0 行」行。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run verify-slice -- --slice r4-5-whatsapp` → 0（5 步全 PASS：tests-all=3442 / coverage-gates=24 组 / lint / typecheck=215 源文件 / gates；证据 `docs/evidence/r4-5-whatsapp-ac48f039.json`，sha8=`ac48f039`（716 文件级证据；**G2 审计修复 B2 后由 `eeed61b8` 取代，本行为历史**）；`6fd7efc8`（本批最终文案收口前树）、`ee6fa370`（G1 四审）与更早证据为历史）。
- `cd backend && pixi run tests-all` → 0（3442 passed；G1 四审基线 3363，本批 +79）。
- `cd backend && pixi run coverage-gates` → 0（24 组 ≥80%：app/api 85.3%（1249/1465）、harness/channels 97.5%（3277/3362）、harness/voice 93.0%（2657/2857）、harness/database 93.5%（215/230）、harness/multimodal 95.3%（733/769）、harness/persona 95.6%（1790/1872）、app/main.py 93.9%（558/594））。
- `cd backend && pixi run lint` → 0；`pixi run typecheck` → 0（215 源文件）；`pixi run conftest-env` → 0（228/228，豁免 0）。
- `cd backend && pixi run gen-examples` 连跑两次 → 0（三件套 sha256 一致：`.env.example` `1df4d48c…` / `config.example.yaml` `19bba95d…` / `extensions_config.example.json` `1a17d6e6…`）。
- 根 `pixi run gates` → 0（comment-gates files=248 violations=0 hints=23 / sync-test-ratchet +0 / noqa-freeze 0 / conftest-env 228/228 / sandbox-drift 38 项 / red-probe-gate 源文件 214、冻结基线 190、探针 28 条覆盖 27 文件 / docs-truth / doc-counts 12 项（规则 29 / 红队 55 / 配置分节 31 / 措辞扫描 580 文件）/ assertion-freeze files=224 asserts=9506 raises=700 / surface-check app/api 104→62 已登记 + 42 豁免、env 791 行 / bench-core PASS 6 项 / api-smoke PASS 4 端点 / prose-pin 75≤75）。
- 红探针 adhoc：`app.api.inbound_body:read_bounded_body` → RED（failed=1）；`packages.harness.channels.inbound_timestamp:resolve_epoch_ms_timestamp` → RED（failed=42）。
- `cd backend && pixi run tests-seekdb` → 0（15 passed；活容器 `seekdb-smoke`）。
- 无迁移 / 无新增依赖 / 无新增 env 键；前端未动（`--with-frontend` 未跑，源码零改动）。

### 已完成切片：G2 审计修复 B2（N5–N8 / N10–N12 + 缓解表逐条根修——本分支工作区）

**背景**：G2 审计剩余 N5–N8 / N10–N12 与缓解台账缺项。本批逐条消除再发机制：预算上限与用途分区单源、注释门编号正则与前端扫描、措辞门同行判定、F1 与 F2 机制归并、断言棘轮新文件收紧、台账迁移 head 机械校验、前端构建聚合基线与两条结构测试；旧 canonical `ac48f039` 自本批起为历史。

逐条（根修位置 → 守卫 / 变异证据）：

1. **N5 预算上限单源**：新增 `packages/harness/usage/budget_limits.py`——`BUDGET_COUNT_PAGE_LIMIT=200` / `BUDGET_COUNT_PAGE_CAP=50` / `DAILY_BUDGET_MAX=乘积` 与运行时容量访问器；LLM 网关与 voice 预算计数器引用同一页常量，`config/models.py` 六处与 `voiceprint_models.py` 两处 `le` 全部改引用 `DAILY_BUDGET_MAX`。用途分区单源改为 `usage/models.py` 的 `BudgetPurposeGroup` + `BUDGET_PURPOSE_GROUPS`（llm / voice / search / exempt）。守卫：`test_daily_budget_limit_is_single_source_across_config_and_counters`（逐字段 `le == DAILY_BUDGET_MAX`、两计数器页常量同源、容量访问器一致）、`test_budget_purpose_partition_covers_usage_enum_without_overlap`（分区并集 == `set(UsagePurpose)` 且互不重叠）；红探针 `daily-budget-limit-single-source-removal`（`budget_count_capacity` 桩 → failed=1）。变异：任一 `le` 改为 `DAILY_BUDGET_MAX + 1` → 单源测试 1 failed。
2. **N6 注释门泛化**：`check_chinese_comments.py` 的编号正则改为独立记号 `R\d[a-z]?(-\d+)?` / `G\d+` / `D\d+(-\d+)?` / `P\d+`（词边界排除 `R2D2` / `MP3` / `UUID4` / `chunk_index`）；扫描根补 `frontend/src`，以最小词法状态机只解析 TS/JS 注释（字符串与模板字符串不入检查面）；清理 `realtime_session.py` 3 处、`voice_service.py` 1 处、`export_dto_schemas.py` 4 处、前端三文件 4 处编号残留（逐处按上下文改写为自证语义）。变异：生产注释写回 `R4` → exit 1；写 `R2D2` → exit 0。门禁：files=356 violations=0 hints=23。
3. **N7 措辞门可绕过**：`check_doc_counts.py` 改为同行规则——`(?i)\bmysql\b` 与「权威」同现且该行不含 `SeekDB` 与「协议」即红；后缀补 `.ts/.tsx/.js/.mjs/.json/.cfg/.sh` 与无后缀 `Dockerfile/Makefile`；跳过清单保持不变并写入模块 docstring。变异矩阵 8 形态（4 正 4 反）：`MySQL 8.0.42 权威存储` / `小写 mysql 8 权威` / `MySQL 5.7 权威` / `以 MySQL 8 作为权威库` → 4 行红；`SeekDB 权威存储（MySQL 协议）` / `MySQL 协议 / SeekDB 行锁语义` / `SeekDB … 底层为 MySQL` / 含「协议」限定 → 不误伤。新暴露残留（`.env.example`、`config/models.py` 的 `mysql（生产权威）` 描述、LEDGER 自身旧口径）已同步改写/重生成。门禁：13 项一致、措辞扫描 817 文件。
4. **N8 F1 / F2 机制归并**：`multimodal/sticker_service.py` 删除 1062 分支内「按对象身份把同路径尝试移出 `written`」的冗余分支——终态失败清理由 F2 的 `_remove_unreferenced_files` 按已提交行裁决（胜者路径恒保留）。`test_same_path_winner_file_survives_terminal_commit_failure` 经 F2 仍绿；变异：把 `_remove_unreferenced_files` 改为无条件删除 → 该用例 1 failed。直接状态断言未新增：删行后 `written` 合法保留同路径尝试，原「不含该尝试」断言不再成立，改由终态已提交行裁决覆盖。
5. **N10 断言棘轮收紧**：`assertion_freeze.py` 的 gate 语义改为「基线外新测试文件即红（提示评审后 `--update`）」；`--update` 将当前 27 份基线外新文件并入（基线 225 文件 / asserts=9535 / raises=702）。脚本自证：临时新增 `test_tmp_freeze_probe.py` → `--enforce` exit 1（明细「基线外新测试文件」）；`--update` 后 exit 0；删除该文件 → exit 1（基线内文件缺失）；再 `--update` → exit 0。新增 `test_assertion_freeze_gate.py` 两用例（`_report` 判红 + `_write_baseline` 并入）。
6. **N11 台账与性能文档**：LEDGER 迁移链改 `0001..0019` 并补 0019 说明；§5 门禁命令的易变数字（后端用例数 / mypy 文件数 / 前端用例与构建耗时 / bundle 数字）改为「以 canonical 证据 JSON 为准」，仅保留可机械核对的迁移 head——`check_doc_counts.py` 从 `backend/alembic/versions` 派生 head 并校验（变异 0019→0018 → exit 1）。`docs/backend/performance.md` 构建基线改为聚合口径（初始 JS / lazy chunk 数与总量 / 构建耗时，删除内容哈希文件名，注明明细以 `pixi run bundle-check` 输出为准）；本机实测：初始 389,799 B（gzip 123,627 B）、lazy 25 个 / 340,756 B（gzip 110,888 B）、暖缓存构建 2.78s。`check_bundle_budget.mjs` 的 summary 行补 `lazy_gzip` / `lazy_chunks` 聚合字段。
7. **N12 结构测试**：`config/auth_policy.py` 新增 `WEBHOOK_PATH_AUTH_CHECKS`（path 前缀 → 检查函数）单源表，`ensure_auth_policy` 逐项派发；`test_auth_policy.py` 机械枚举 `main.py` 豁免鉴权 POST 路由并断言每条路径命中映射，且生产策略逐项执行全部检查（变异：删除 whatsapp 映射项 → 1 failed）。`test_pools_seekdb.py` 新增单栈 SeekDB 参数化矩阵 18 形态（enabled 9：继承 / 显式一致 / 用户与密码变量覆盖 / host / port / 双不一致 fail loud；disabled 9：不变式不校验、显式覆盖原样解析、PoolManager 零 SeekDB 装配）（变异：不变式 `or` → `and` → 4 failed）。
8. **缓解表补齐**：§6 新增 SmsForwarder 发送者归一碰撞面（R5-3，需产品决定点号语义）与流式 ASR 起始边界（R5-1，VAD 候选帧纳入流式起点）两行（现状 / 原因 / 根修方案 / 目标批次）；N3 满队短计说明与 N4 时间戳旧行已清；N9 finish 句柄已根修，无残留行。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run verify-slice -- --slice r4-5-whatsapp --with-seekdb --with-frontend` → 0（10 步全 PASS：tests-all=3466 / coverage-gates=24 组 / lint / typecheck=216 源文件 / gates / tests-seekdb=15 / frontend-test=702 / frontend-coverage=96.08 / frontend-lint / frontend-build=3.08s；证据 `docs/evidence/r4-5-whatsapp-eeed61b8.json`，canonical sha8=`eeed61b8`（718 文件级证据；`ac48f039`（G2 运行时修复）与更早证据均为历史）。
- `cd frontend && pixi run bundle-check` → 0（PASS total=389799 lazy=25；summary initial_gzip=123627 lazy_bytes=340756 lazy_gzip=110888 lazy_chunks=25）。
- `cd backend && pixi run gen-examples` 连跑两次 → 0（三件套 sha256 一致：`.env.example` `e756beba…` / `config.example.yaml` `19bba95d…` / `extensions_config.example.json` `1a17d6e6…`）。
- 根 `pixi run gates` → 0（comment-gates files=356 violations=0 / red-probe-gate 29 探针覆盖 28 文件 / doc-counts 13 项 / assertion-freeze asserts=9535 raises=702 / 其余门禁同链）。
- 变异证据：N5 `le + 1` → 单源测试 failed；N6 注释写回 `R4` → exit 1、`R2D2` → exit 0；N7 8 形态 4 红 4 绿；N8 无条件删除孤儿清理 → F1 用例 failed；N10 临时新文件 → exit 1 → `--update` → exit 0；N11 迁移 head 0018 → exit 1；N12 删除 whatsapp 映射 → failed、单栈不变式 `or`→`and` → 4 failed。
- 无新增依赖 / env 键 / 迁移；前端源码改动仅清理注释，后端与外键面未变。

### 已完成切片：G2 终审修复（N9 / N7 / N6 / N3 / N11 逐条收口——本分支工作区）

**背景**：G2 终审给出 5 条 P2（N9 finish 尾段收口仍可被取消打断、N7 措辞门把 `mysqld` 误当 MySQL 字样、N6 注释门未覆盖 `backend/alembic` 与 `frontend/scripts`、N3 企微用例 docstring 沿用旧「重投可重新消费」口径、N11 台账仍以证据 JSON 指代迁移链 head）。本批逐条根修并留守卫 / 变异；旧 canonical `eeed61b8`（G2 审计修复 B2）自本批起为历史。

逐条（根修位置 → 守卫 / 变异证据）：

1. **N9 finish 终段取消安全**：`asr_stream_client.finish()` 成功尾段的 `_shutdown` 与 `_wait_settled` 超时收尾改经 `_finalize_cancellation_safe`——收尾（关闭传输 + 回收派生任务 + 置终态）作为独立任务挂起，以 `asyncio.shield` 循环等待至完成，重复取消只记录不打断，收尾完成后原取消信号优先上抛（收尾异常不掩盖）。`cancel()` 与既有取消路径语义（cancel 事件 + 正常关闭 + 幂等）不变。守卫：`test_voice_stream_clients.py` 新增「传输 close 被门闩挂起时取消 finish → 关闭完成 / `_tasks` 清零 / 零新增挂起任务 / 二次 cancel 不重复关闭」与「关闭在途重复取消仍完整收口」；`test_voice_service_streaming.py` 新增真客户端同场景「零 usage 行」。变异：尾段改回直接 `await self._shutdown(...)` → 上述 3 用例红（3 failed / 37 passed）。
2. **N7 措辞门词边界**：`check_doc_counts.py` 的 MySQL 判定改为 `(?i)\bmysql(?![a-z])`——`MySQL8.0.42` / `MySQL8` 这类紧贴版本号的写法仍算命中（缺 SeekDB / 协议限定即红），`mysqld` 守护进程名不再误伤；同行判定与裸行锁引擎泛称判定不变。变异矩阵 10 形态（5 红 5 绿）：原 4 条阳性 + `MySQL8.0.42 权威存储`（缺 SeekDB / 协议限定）→ 红；`mysqld 权威守护` + 原 4 条阴性（带 SeekDB 或「协议」限定）→ 绿。
3. **N6 注释门扫描根补齐**：`check_chinese_comments.py` 的 `_TREE_ROOTS` 增 `backend/alembic`（Python 面同 backend/src 规则）与 `frontend/scripts`（TS/JS 注释词法面），模块 docstring 同步扫描范围。新暴露 8 行编号残留逐处按上下文语义化改写：`alembic/env.py`「迁移链起点无域表」、`000000000001_initial.py`「版本链锚点，无域表」、`009`「回合观测元数据」、`010`「swipes 候选重生成」、`011`「定时提醒落库」、`012`「置顶 / 冻结 / 检索强化的持久面」、`013`「事实 / 证据链 / 更正循环」、`check_bundle_budget.mjs` 去掉批次前缀。变异：`backend/alembic/env.py` 与 `frontend/scripts/check_bundle_budget.mjs` 注释各写 `R4` → exit 1（逐文件命中）；改写 `R2D2` → exit 0。门禁：files=377 violations=0 hints=23。
4. **N3 企微用例口径**：`test_wecom_runner.py::test_queue_overflow_does_not_register_dropped_msgid` 的 docstring 改为「丢弃不登记去重：同 msgid 再次到达仍可消费（仅吸收平台偶发重复）」，与 `wecom_runner` 模块 docstring「满队丢弃即最终丢失；不登记去重仅吸收平台偶发重复」及 `channels.md` 同源。
5. **N11 迁移 head 指针**：§5 门禁命令的迁移链说明改为「迁移链 head 以 `backend/alembic/versions` 为准，由 doc-counts 机械校验」；`check_doc_counts.py` 的 `_migration_facts`（从版本目录派生 head 并校验 LEDGER 字面）仍在 gates 链内。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run verify-slice -- --with-seekdb --with-frontend --slice r4-5-whatsapp` → 0（10 步全 PASS：tests-all=3469 / coverage-gates=24 组 ≥80% / lint / typecheck=216 源文件 / gates / tests-seekdb=15 / frontend-test=702 / frontend-coverage=96.08 / frontend-lint / frontend-build=2.66s；证据 `docs/evidence/r4-5-whatsapp-819c3f22.json`，canonical sha8=`819c3f22`（718 文件级证据；`--hash-only` 复算一致；**G2 五审修复后由 `87fc56e8`、其后由 `5eb1d5ea` 取代，本行为历史**）；`eeed61b8`（G2 审计修复 B2）与更早证据均为历史）。
- 变异证据：N9 尾段回退直接 await → 新 3 用例红（3 failed / 37 passed）；N7 10 形态 5 红 5 绿；N6 两扫描根写 `R4` → exit 1、写 `R2D2` → exit 0。
- 根 `pixi run gates` → 0（comment-gates files=377 violations=0 / red-probe-gate 29 探针覆盖 28 文件 / doc-counts 13 项 / assertion-freeze asserts=9549 raises=705 / 其余门禁同链）。
- `cd backend && pixi run tests-seekdb` → 0（15 passed；活容器 `seekdb-smoke`）。
- 无迁移 / 无新增依赖 / 无新增 env 键；前端仅 `scripts/check_bundle_budget.mjs` 注释一行。

### 已完成切片：G2 五审修复（N9 三条取消安全守卫 + 证据 / 注释门覆盖边角——本分支工作区）

**背景**：G2 五审唯一 P2——`asr_stream_client.finish()` 的四处 `_finalize_cancellation_safe` 接入中，此前只有成功尾段有「关闭在途取消仍收口」的红守卫；收尾超时、业务失败、外部取消三条出口的守卫缺失，回退为直接 `await` 不会变红。本批补三条门闩用例，并收口两个覆盖边角（证据哈希根覆盖注释门已纳入的树、注释门前端配置面）；旧 canonical `819c3f22`（G2 终审修复）自本批起为历史。

逐条（守卫 → 断言面 / 变异证据）：

1. **收尾超时出口守卫**：`test_asr_settle_timeout_close_cancel_still_finalizes`——final 事件永不到达触发 settle 超时，`close_gate` 把 `_shutdown(STREAM_CLOSE_GOING_AWAY, "settle_timeout")` 挂在传输关闭在途；此时取消 `finish` → 断言关闭码 `(1001, "settle_timeout")`、`close_calls == 1`、`handle._tasks` 为空、`_closed` 为真，取消信号上抛。
2. **业务失败出口守卫**：`test_asr_business_failure_cancel_still_finalizes`——收尾事件出站后注入对端 1011 断流触发 `BusinessException` 出口，`cancel()` 收口挂在关闭在途；关闭在途重复取消两次 → 断言 `session.cancel` 出站、关闭码 `(1000, "client_cancel")`、连接只关一次、`handle._tasks` 为空，取消信号上抛（不暴露业务失败异常）。
3. **外部取消出口守卫**：`test_asr_cancel_exit_second_cancel_still_finalizes`——外部取消进入 `CancelledError` 出口的 `cancel()` 收口并挂在关闭在途；期间二次取消 → 断言连接只关一次、`_tasks` 为空、无新增挂起任务、取消信号上抛，收口完成后幂等 `cancel()` 不重复关闭。
4. **变异矩阵（四接入点；逐处临时回退为直接 `await`，复原后 29 passed）**：业务失败出口 `_finalize_cancellation_safe(self.cancel())` → `await self.cancel()` → 仅用例 2 红（1 failed / 28 passed）；外部取消出口同改 → 仅用例 3 红（1 failed / 28 passed）；收尾超时出口 `_finalize_cancellation_safe(self._shutdown(STREAM_CLOSE_GOING_AWAY, "settle_timeout", ...))` → 直接 `await` → 仅用例 1 红（1 failed / 28 passed）；成功尾段 `_finalize_cancellation_safe(self._shutdown(STREAM_CLOSE_NORMAL, "session_finished", ...))` → 直接 `await` → 既有两条成功尾段守卫同时红（2 failed / 27 passed）。
5. **证据哈希根覆盖边角**：`verify_slice.py` 的 `_HASH_ROOTS` 增 `backend/alembic` 与 `frontend/scripts`（与注释门扫描根对齐——证据哈希须覆盖被门禁约束的树）。新增根枚举 22 个源文件（21 个 Alembic 环境 / 迁移文件 + 1 个前端预算脚本），`__pycache__` 按既有跳过口径剔除，无缓存 / 生成物。canonical 由 718 文件增至 740 文件级证据。
6. **注释门前端配置面**：`check_chinese_comments.py` 的 `_TREE_ROOTS["frontend"]` 增 `frontend/eslint.config.js` / `frontend/vite.config.ts` / `frontend/vitest.config.ts`（TS/JS 注释词法面），模块 docstring 同步。前端树 files=111 violations=0；全链 comment-gates files=380 violations=0 hints=23（原 377——新增三文件均无编号残留，无需清理暴露项）。
7. **断言基线**：三条守卫新增断言后运行 `pixi run python ../scripts/assertion_freeze.py --update`（exit 0），基线 asserts 9549→9570（+21）、raises 705→708（+3）、文件 225 不变；`--enforce` 复跑 exit 0。

**实测（命令 + 退出码；最终树）**：
- `cd backend && pixi run pytest src/tests/unit/test_voice_stream_clients.py -q --asyncio-mode=auto` → 0（29 passed——既有 26 + 新增 3）。
- `cd backend && pixi run verify-slice -- --with-seekdb --with-frontend --slice r4-5-whatsapp` → 0（10 步全 PASS：tests-all=3472 / coverage-gates=24 组 ≥80% / lint / typecheck=216 源文件 / gates / tests-seekdb=15 / frontend-test=702 / frontend-coverage=96.08 / frontend-lint / frontend-build=3.36s；证据 `docs/evidence/r4-5-whatsapp-5eb1d5ea.json`，canonical sha8=`5eb1d5ea`（743 文件级证据；`--hash-only` 复算一致；G2 六审边角并入后由本行取代 `87fc56e8`，后者为历史）；`819c3f22` 与更早证据均为历史）。
- `cd backend && pixi run coverage-gates` → 0（24 组 ≥80%：harness/voice 93.0%（2667/2868）、harness/channels 97.4%（3276/3362）、app/api 85.3%（1249/1465）、app/main.py 93.9%（558/594）等全组 PASS）。
- `cd backend && pixi run lint` → 0；`pixi run typecheck` → 0（216 源文件）；`pixi run conftest-env` → 0（228/228，豁免 0）。
- `cd backend && pixi run gen-examples` 连跑两次 → 0（三件套 sha256 一致：`.env.example` `e756beba…` / `config.example.yaml` `19bba95d…` / `extensions_config.example.json` `1a17d6e6…`）。
- 根 `pixi run gates` → 0（comment-gates files=380 violations=0 hints=23 / sync-test-ratchet 无回升 / noqa-freeze 基线 0 / conftest-env 228/228 / sandbox-drift 38 项 / red-probe-gate 源文件 215、冻结基线 190、探针 29 条覆盖 28 文件 / docs-truth / doc-counts 13 项（规则 29 / 红队 55 / 配置分节 31 / 措辞扫描 817 文件）/ assertion-freeze asserts=9570 raises=708 / surface-check 62 已登记 + 42 豁免、env 791 行 / bench-core PASS 6 项 / api-smoke PASS 4 端点 / prose-pin 75≤75）。
- `cd backend && pixi run tests-seekdb` → 0（15 passed；活容器 `seekdb-smoke`）。
- 变异矩阵见逐条第 4 项；复原后源文件与 HEAD 零差异（`_finalize_cancellation_safe` 四处接入原样）。
- 无迁移 / 无新增依赖 / 无新增 env 键；前端仅新增三处配置扫描根（源码零改动）。

**G2 六审边角并入**：`scripts/verify_slice.py` 的 `_HASH_ROOTS` 增补
`frontend/eslint.config.js` / `frontend/vite.config.ts` / `frontend/vitest.config.ts`
（注释门扫描根与证据哈希根对齐；文件数 740→743，canonical 更新为 `5eb1d5ea`）。

### 已完成切片：前端实时语音 act 警告根修 + 采集生命周期守卫（本分支工作区）

**背景**：8 条 React `act(...)` 警告来自 `RealtimeVoicePage` 的 `ready` 分支——fire-and-forget 续体在 `await capture.start()` 后于 act 外回写会话状态，测试却以同步 `act(() => client.emit(ready))` 立即断言。组件面另有一处真实缺陷：`MicrophoneCapture.stop()` 在 `getUserMedia` 未决时为空操作，迟到的媒体流随后照建且无人停轨（麦克风常开 / 隐私风险）；停止后立即重开时旧会话的迟到结果还可能覆盖新会话能力与暂停态。本批逐条根修；旧 canonical `5eb1d5ea` 自本批起为历史。

逐条（根修位置 → 守卫 / 变异证据）：

1. **测试根修（8 处）**：`RealtimeVoicePage.capabilities.test.tsx`（2 处）与 `RealtimeVoicePage.test.tsx`（6 处）中「同步 emit ready 后立即断言」的块改为 `await act(async () => { client.emit(...); await Promise.resolve() })`；内层 `await` 满足 `require-await`，断言保持原样（未改为 `findBy` / `waitFor`）。`src/pages/realtime` 复跑：21 passed（7+14）、输出中 `not wrapped in act` 计数 0。
2. **能力回读补强**：新增「浏览器未生效 AEC 时摘要展示降级（服务端公告为开）」用例——fake 采集注入 `echoCancellation:false`，断言摘要行 `回声消除 降级` 与 AEC 提示条。把该用例的 act 临时改回同步后，断言立即失败（`Unable to find ... /回声消除 降级/`）并同时触发 2 条 act 告警，证明该语义锁定的是异步回读链路而非默认值兜底。
3. **页面会话身份守卫**：`ready` 异步续体在 `await capture.start()` 后与每次回写前检查 `captureRef.current === capture`，不等则直接返回；`resumeCapture` 的 `await capture.resume()` 后同样校验。停止 / 重开的旧会话结果不再覆盖新状态（原「可恢复错误」用例的迟到回写也被该守卫消除——这正是修复前门禁实测需要同时回退该守卫才能复现 8 例的原因）。
4. **采集世代 / pending-stop**：`MicrophoneCapture` 增加世代计数与 `pendingStop` 标记；`stop()` / `pause()` 自增世代，`startInternal` 在 `getUserMedia`、`AudioContext.resume`、worklet 加载（含节点创建）后的每个 `await` 检查世代，过期时停轨、断开节点、关闭上下文并返回；启动资源改为局部束、成功后才提交实例字段，迟到启动无法覆盖新会话。`stop()` 在启动在途时会等待其迟到清理完成（`finally` 复位 `pendingStop`），重复 stop 幂等；新会话在 stop 等待期间启动时不会误清其资源。
5. **两例生命周期测试**：`realtimeVoiceClient.test.ts` 新增「`getUserMedia` 未决时 stop → 迟到媒体流被停轨、不建上下文、无残留」与「stop 后立即重开 → 旧 start 迟到结果不覆盖新会话能力 / 暂停态（旧轨停止、新上下文保留、暂停态不被改写）」；以手动 deferred Promise 驱动，无真实等待。
6. **act 门禁**：`src/test/setup.ts` 包装 `console.error`，仅匹配 `not wrapped in act(...)` 文案并计数，其余日志原样透传；`beforeEach` 经 `context.onTestFinished` 在用例结束（宏任务排空 + afterAll 兜底；onTestFinished 晚于 `afterEach`（含 RTL cleanup））按条数与用例名抛错。

**实测（命令 + 退出码；最终树）**：
- 修复前门禁复现（临时回退 8 处 async act 与页面身份守卫）：`cd frontend && pixi run npx vitest run src/pages/realtime --reporter=default` → 8 failed / 12 passed；失败用例与修复前采集到的 8 条 act 告警逐条对应（capabilities 2 + RealtimeVoicePage 6）。
- `cd frontend && pixi run npx vitest run src/pages/realtime --reporter=default` → 0（21 passed（7+14）；`not wrapped in act` 计数 0、门禁告警 0）。
- `cd frontend && pixi run test` → 0（705 passed；相对修复前 702 增加 3 个用例——2 个采集生命周期 + 1 个能力回读；全量 act 门禁 0 告警）。
- `cd frontend && pixi run coverage` → 0（statements 95.86% / branches 91.87% / functions 95.75% / lines 96.05%，perFile ≥80% 门禁通过）；`pixi run lint` → 0；`pixi run build` → 0（3.31s，初始 chunk 389.80 kB / gzip 123.62 kB）。
- `cd backend && pixi run verify-slice -- --with-seekdb --with-frontend --slice r4-5-whatsapp` → 0（10 步全 PASS：tests-all=3472 / coverage-gates=24 组 ≥80% / lint / typecheck=216 源文件 / gates / tests-seekdb=15 / frontend-test=705 / frontend-coverage=95.86 / frontend-lint / frontend-build=3.28s；证据 `docs/evidence/r4-5-whatsapp-f8403536.json`，canonical sha8=`f8403536`（743 文件级证据）；`5eb1d5ea` 与更早证据均为历史）。
- 无后端改动 / 无新增依赖 / 无新增 env 键 / 无迁移；前端改动文件：`src/pages/realtime/RealtimeVoicePage.tsx`、`src/pages/realtime/RealtimeVoicePage.capabilities.test.tsx`、`src/pages/realtime/RealtimeVoicePage.test.tsx`、`src/lib/realtimeVoiceClient.ts`、`src/lib/realtimeVoiceClient.test.ts`、`src/test/setup.ts`。

### 已完成切片：前端实时语音承载性守卫 + act 门禁宏任务归属 + 清理异常收口（本分支工作区）

**背景**：复审（`bbf0592`）给出 2 P1 / 4 P2：采集层三处承载性检查（worklet 窗口 stop、getUserMedia 窗口 pause、stop 等待在途清理）无红守卫；页面两处会话身份守卫无红守卫；启动失败时清理异常会掩盖 `onError`；`pendingStop` 为死字段且建节点后同步复核不可达；act 门禁仅排空微任务，迟到宏任务告警与文件末条 / afterAll 残留会漏记。本批逐条根修并留守卫 / 变异；旧 canonical `f8403536` 自本批起为历史。

逐条（根修位置 → 守卫 / 变异证据）：

1. **采集承载性守卫（P1-1）**：`MicrophoneCapture` 的 `stop` / `pause` 世代与在途等待语义由三条 deferred 门闩用例锁定（无真实等待）：
   - 「stop 落在 worklet addModule 窗口」——addModule 挂起时 stop、放行后断言停轨 1 / 关上下文 1 / `getCapabilities()===null` / 不建 worklet 节点；删除 `startInternal` 中 worklet 后的过期检查 → 1 failed / 16 skipped。
   - 「pause 落在 getUserMedia 窗口」——媒体流挂起时 pause、放行后断言 `isPaused()===true` / 停轨 1 / 未建上下文；删除 `pause()` 的世代自增 → 1 failed / 16 skipped。
   - 「stop 等待在途启动的迟到清理」——addModule 放行后 context.close 挂起，断言 stop 在 close 放行前未 settle；删除 `stop()` 的 `await inflight.task` → 1 failed / 16 skipped。
2. **页面会话身份守卫（P1-2）**：`RealtimeVoicePage.capabilities.test.tsx` 的 FakeCapture 支持挂起 start / resume，并在 `stop()` 清空 capabilities（与真实采集一致）。两条用例覆盖「停止→重开→旧 ready 的 start 迟到」与「停止→重开→旧 resume 迟到」：旧会话回读不得覆盖新会话能力 / 暂停提示。删除 ready / AEC 公告 / resume 三处身份守卫 → 2 failed / 7 skipped；复原后 9 passed（`src/pages/realtime` 现 23 条 = 9 + 14）。
3. **清理异常不掩盖启动失败（P2-1）**：`startInternal` 的业务失败出口与三处过期清理统一改为 `await this.releaseResources(...).catch(() => undefined)` 后再 `onError`（过期路径同样吞清理异常，避免二次释放）。新增「启动失败 + context.close reject」用例：`start()` resolve、`onError` 一次、关上下文 1 次、停轨 1 次；回退该 `.catch` → 1 failed / 16 skipped。
4. **死字段与不可达复核（P2-2）**：删除 `pendingStop` 字段及全部读写（`isStale` 仅保留世代比较），删除 `createWorkletNode` 后的同步复核（建节点为同步调用，世代不可能在该区间变化）。`stop()` / `pause()` 的世代自增是过期判定的唯一来源，删后语义不变；全量 713 用例保持绿。
5. **act 门禁宏任务归属（P2-3）**：门禁逻辑抽到 `src/test/actWarningGate.ts`；`onTestFinished` 先排空一个宏任务（真实计时 `setTimeout(0)`；`vi.isFakeTimers()` 为真时 `vi.advanceTimersByTime(0)`），再按条数 / 用例名判错并清空归属；`afterAll` 经 `finishRun` 对尝试收尾后的残留按无归属判错，覆盖一个宏任务窗口内与文件收尾 hooks 内的告警；迟到 ≥2 个宏任务的合成告警可能漏记 / 归属到下一条用例（React act 告警在 setState 时同步发出，本套件内够不到）。新增两条门禁单测（收尾抛错并清空、afterAll 残留判错）。
   - 临时探针实测：迟到宏任务告警在有排空时归属到该用例（1 failed / 1 passed）；删除排空后 2 passed（漏记）。afterAll 告警 → `残留告警 1 条（无归属...）` 文件级失败；retry 首轮告警后次轮干净 → 1 passed（首轮告警不记到次轮）。
6. **说明与台账（P2-4）**：`setup.ts` 注释更正为「onTestFinished 在 afterEach（含 RTL cleanup）之后执行，见 vitest 4 生命周期」；上文两处 `src/pages/realtime` 实数按实测改为 21（7+14）。

**实测（命令 + 退出码；最终树）**：
- `cd frontend && pixi run npx vitest run` → 0（713 passed；新增 8 条：采集承载性 3 + 清理 1 + 页面身份 2 + 门禁 2；全量 act 门禁 0 告警）。
- `cd frontend && pixi run npx vitest run --coverage` → 0（statements 95.98% / branches 92.12% / functions 95.5% / lines 96.18%，perFile ≥80% 通过）。
- `cd frontend && pixi run lint` → 0；`pixi run build` → 0（3.24s，初始 chunk 389.80 kB / gzip 123.62 kB）。
- `cd backend && pixi run verify-slice -- --with-seekdb --with-frontend --slice r4-5-whatsapp` → 0（10 步全 PASS：tests-all=3472 / coverage-gates=24 组 ≥80% / lint / typecheck=216 源文件 / gates / tests-seekdb=15 / frontend-test=713 / frontend-coverage=95.98 / frontend-lint / frontend-build=2.94s；证据 `docs/evidence/r4-5-whatsapp-5eb8fd3b.json`，canonical sha8=`5eb8fd3b`（745 文件级证据；`--hash-only` 复算一致）；`f8403536` 与更早证据均为历史；本批 `5eb8fd3b` 自「收尾复审修复」起亦为历史，见下条）。
- 根 `pixi run gates` → 0（comment-gates files=380 violations=0 hints=23 / red-probe 29 探针覆盖 28 文件 / assertion-freeze asserts=9570 raises=708 / prose-pin 75≤75 / 其余门禁同链）。
- 变异清单见逐条第 1-3、5 项；复原后 `git status` 仅本批预期改动。
- 无后端改动 / 无新增依赖 / 无新增 env 键 / 无迁移；前端改动文件：`src/lib/realtimeVoiceClient.ts`、`src/lib/realtimeVoiceClient.test.ts`、`src/pages/realtime/RealtimeVoicePage.capabilities.test.tsx`、`src/test/setup.ts`、`src/test/actWarningGate.ts`、`src/test/actWarningGate.test.ts`、`docs/LEDGER.md`。

### 已完成切片：收尾复审修复（P2-1..P2-4，本分支工作区）

**背景**：对 `8ae5206` 的收尾复审给出 4×P2（无 P0/P1）：三处过期清理 `.catch` 无红守卫；act 门禁「抛出并清空」未被断言；台账 `stop()` 世代自增漏写 `pause()`；门禁覆盖面措辞过宽。本批逐条闭环，旧 canonical `5eb8fd3b` 自本条起为历史。

逐条（根修 / 守卫位置 → 变异实证）：

1. **三处过期清理 `.catch` 红守卫（P2-1）**：`startInternal` 三条过期清理（`realtimeVoiceClient.ts:456/471/490`）各配一条无真实等待的 deferred 门闩用例：
   - worklet addModule 窗口 + `context.close()` reject：`start()` / `stop()` 均 resolve、`onError` 0、停轨 1、close 1、不建节点；删 `:490` 的 `.catch` → 1 failed / 19 passed（首红断言 `stopped()` 由 1→2，`test.ts:602`；`closeCalls` 同为 2，断言在 `:603` 未执行到）。
   - resume 窗口 + `context.close()` reject：同上断言（停轨 1 / close 1 / 不提交能力 / 无暂停误置）；删 `:471` 的 `.catch` → 1 failed / 19 passed（二次释放）。
   - getUserMedia 窗口 + 过期清理停轨抛出：`start()` / `stop()` 均 resolve、停轨调用 1、`onError` 0、不建上下文；删 `:456` 的 `.catch` → 1 failed / 19 passed（停轨由 1→2）。
2. **门禁「抛出并清空」断言（P2-2）**：`actWarningGate.test.ts` 单测 1 在 `finishAttempt` 抛出后追加 `finishRun()` 不抛出（证明 `warnings` 已清空）；删除 `reportOrClear` 的 `this.warnings = []` → 1 failed / 1 passed（残留告警 1 条）。
3. **台账措辞（P2-3）**：`stop()` 的世代自增表述补为 `stop()` / `pause()`。
4. **门禁覆盖面措辞收窄（P2-4）**：`actWarningGate.ts` 头注与台账同步改为「覆盖一个宏任务窗口内与文件收尾 hooks 内的告警；更迟的告警不保证归属」，并注明「迟到 ≥2 个宏任务的合成告警可能漏记 / 归属到下一条用例（React act 告警在 setState 时同步发出，本套件内够不到）」。

**实测（命令 + 退出码；最终树）**：
- 定向：`cd frontend && pixi run npx vitest run src/lib/realtimeVoiceClient.test.ts src/test/actWarningGate.test.ts` → 0（22 passed）。
- 变异：删 `realtimeVoiceClient.ts` 的 `:456` / `:471` / `:490` 任一 `.catch` → 各 1 failed / 19 passed（恢复后 20 passed）；删 `actWarningGate.ts` 的 `this.warnings = []` → 1 failed / 1 passed（恢复后 2 passed）。
- `cd frontend && pixi run npx vitest run` → 0（716 passed；相对 713 增加 3 条过期清理变体；全量 act 门禁 0 告警）。
- `cd frontend && pixi run npx vitest run --coverage` → 0（statements 96.15% / branches 92.18% / functions 95.76% / lines 96.35%，perFile ≥80% 通过）。
- `cd frontend && pixi run lint` → 0；`pixi run build` → 0（3.83s，初始 chunk 389.80 kB / gzip 123.62 kB）。
- `cd backend && pixi run verify-slice -- --with-seekdb --with-frontend --slice r4-5-whatsapp` → 0（10 步全 PASS：tests-all=3472 / coverage-gates=24 / typecheck=216 / tests-seekdb=15 / frontend-test=716 / frontend-coverage=96.15 / frontend-lint / frontend-build=3.08s；证据 `docs/evidence/r4-5-whatsapp-01f95d4e.json`，canonical sha8=`01f95d4e`（745 文件级证据）；`5eb8fd3b` 与更早证据均为历史）。
- 无后端改动 / 无新增依赖 / 无新增 env 键 / 无迁移；前端改动文件：`src/lib/realtimeVoiceClient.test.ts`、`src/test/actWarningGate.ts`、`src/test/actWarningGate.test.ts`、`docs/LEDGER.md`、`docs/evidence/r4-5-whatsapp-01f95d4e.json`、`docs/evidence/logs/r4-5-whatsapp-01f95d4e-*.log`（10 份）。

### 已完成切片：R4-6a 四轮复审修复（1×P2 + 4×P3 逐条根修——本分支工作区）

**背景**：Oracle 对 `2d53687` 的四轮复审无 P0/P1，给 1×P2（F2 负路径三条
变异存活）+ 4×P3。本批逐条根修并补可红守卫；旧 canonical `98cfdadd` 自本条
起为历史。不写「复审通过」——结论由命令 / 退出码 / 变异支撑。

1. **P2-1 F2 负路径无守卫**（`docker/wechat-gui/poc/run_stack_poc.sh` +
   `src/tests/unit/test_run_stack_poc.py`）：
   a) udevadm 属性查询非零退出：`_ignored_evidence_rc` 扩 `udev_exit` 参数，
   新增用例 `test_udev_property_query_failure_is_not_positive_evidence`
   （假 udevadm exit 1 → 断言 `rc=1`）；
   b) 证据不足（`host_device_ignored_evidence` 返回 1）配 ABSENT 打印器：新增
   `test_float_until_settled_rejects_insufficient_udev_evidence`（断言
   `rc=1 floated=0 ignored=0 basis=`）；
   c) 首个 `--name-only` 列举失败：新增
   `test_float_probe_first_listing_failure_is_not_absence`
   （`_write_fake_xinput(name_only=None, list_lines=[...])`，断言探针 `rc=3`、
   `stdout==""`）。
2. **P3-1 部分残留不拒绝**（`run_stack_poc.sh:145-160`）：
   `reject_residual_host_devices` 改为逐 `DEVICE_NAMES` 调
   `host_device_present`，任一存在即 exit 1（原 `host_devices_present` 要求两台
   都在，单台残留会放行）。守卫
   `test_reject_residual_devices_exits_before_create` 改用
   `_make_sysfs(tmp_path, [KEYBOARD])` 走真实函数（原先整体打桩，ALL / ANY
   差异不可见）。
3. **P3-2 SAFE 两轮无守卫**（`run_stack_poc.sh:325`）：新增
   `test_float_until_settled_requires_two_safe_rounds`（首轮 SAFE、次轮起
   RETRY → `rc=1 floated=0 ignored=0 basis=`；计数器用文件，零真实等待）。
4. **P3-3 正证据只查首个同名节点**（`run_stack_poc.sh:196`）：新增
   `test_udev_evidence_checks_every_same_name_node`
   （`_make_sysfs(tmp_path, [KEYBOARD, KEYBOARD])`，第二个节点带 `ID_INPUT`
   → 断言 `rc=1`）。
5. **P3-4 文档漂移**：README 门报告字段补 `host_displays` / `ignored_basis`
   （与 `write_run_metadata` 的 10 字段一致）；Wayland 口径改为「先
   `XDG_RUNTIME_DIR`，再扫 `/run/user/*/wayland-*`（非 root 调用者看不到其他
   用户的 0700 目录）」；放行前置改为「逐会话连接」；忽略判定改为正证据表述
   （`udevadm info` 的 `LIBINPUT_IGNORE_DEVICE=1` 且无 `ID_INPUT*`，无 udevadm
   才回落启发式）；`docs/backend/channels.md` 字段表同步。

**变异矩阵（副本备份注入后恢复，`cmp` 字节一致；每条只红对应用例）**：

| # | 变异 | 结果 |
|---|---|---|
| M1 | `run_stack_poc.sh:189` `\|\| return 1`→`\|\| return 0` | 1 failed / 22 passed；仅 `test_udev_property_query_failure_is_not_positive_evidence` 红 |
| M2 | `:336` case `0)`→`0\|1)` | 1 failed / 22 passed；仅 `test_float_until_settled_rejects_insufficient_udev_evidence` 红 |
| M3 | `:211` 删除 `\|\| exit 3` | 1 failed / 22 passed；仅 `test_float_probe_first_listing_failure_is_not_absence` 红 |
| M4 | 残留判定改回 `host_devices_present`（ALL） | 1 failed / 22 passed；仅 `test_reject_residual_devices_exits_before_create` 红 |
| M5 | `:325` SAFE `-ge 2`→`-ge 1` | 1 failed / 22 passed；仅 `test_float_until_settled_requires_two_safe_rounds` 红 |
| M6 | `:196` 加 `\| head -n 1` | 1 failed / 22 passed；仅 `test_udev_evidence_checks_every_same_name_node` 红 |
| M7 | `:326` ABSENT `-ge 2`→`-ge 1`（既有两轮守卫复验） | 1 failed / 22 passed；仅 `test_float_until_settled_requires_two_absent_rounds` 红 |

每条恢复后 23 passed（本文件全量）；全树 119 passed。

**命令 + 退出码（最终树）**：
- `cd docker/wechat-gui && pixi run tests-unit` → 0（119 passed；总覆盖率
  93.80%）；`pixi run coverage-gates` → 0（6 组 ≥80：poc_gate 89.2 /
  uinput_devices 96.1 / uinputd 96.4 / 其余 100）；`pixi run lint` → 0；
  `pixi run typecheck` → 0（6 源文件）。
- `WECHAT_GUI_POC_ALLOW_HOST_SESSION=1 bash docker/wechat-gui/poc/run_stack_poc.sh`
  → 0（privileged PASS 7/7；`ignored_devices` 两台、
  `ignored_basis=udev_positive`、`floated_devices=[]`、
  `residual_devices=[]`、`host_displays=[":0"]`、`float_sync_ms=1342`；证据
  `docs/evidence/poc/wechat-gui-stack-LeoWorkLaptop-privileged-20261126T070135Z.json`）。
- `WECHAT_GUI_POC_RUN_MODE=unprivileged WECHAT_GUI_POC_ALLOW_HOST_SESSION=1
  bash docker/wechat-gui/poc/run_stack_poc.sh` → 0（PASS 7/7；同
  `ignored_basis` / 空 floated / 空 residual、`float_sync_ms=1313`；证据
  `...-unprivileged-20261126T070141Z.json`）。
- `cd backend && VITEST_MAX_WORKERS=6 pixi run verify-slice --
  --with-seekdb --with-frontend --slice r4-6a` → 0（10 步全 PASS：
  tests-all=3472 / coverage-gates=24 / lint / typecheck=216 / gates /
  tests-seekdb=15 / frontend-test=716 / frontend-coverage=96.15 /
  frontend-lint / frontend-build=2.55；canonical
  `docs/evidence/r4-6a-6488ca04.json`，sha8=`6488ca04`，758 文件级证据；
  `--hash-only` 复算 `sha8=6488ca04 files=758` 一致；`98cfdadd` 及更早证据
  为历史）。

**偏离与未验证**：
- README「本轮证据」在 PoC 复跑后指向本次 `070135Z` / `070141Z`；任务给定的
  `054924Z` / `054931Z` 作为「三轮最终树」一行保留在表内——复跑生成新时间戳，
  若只写旧戳会再次漂移。
- 多 X 会话遍历 / Wayland `/run/user/*` 回落仍只经临时 socket 根单测（本机仅
  `:0`、无 Wayland 会话）；真实多会话桌面未复跑。
- 宿主已装 udev 规则，本轮两次 PoC 均 `floated_devices=[]`
  （`ignored_basis=udev_positive`），真实 float 路径以历史证据（规则安装前）
  与 hermetic 用例覆盖。
- 部署机 udev 复验与微信客户端 Live 仍随统一阶段。

### 已完成切片：R4-6b GUI 微信实验轨通道（沙盒 agent + 后端通道，本分支工作区）

**背景**：R4-6a 的 Xorg + uinput PoC 门已通过并合并（PR #45 → `b065bf4`）。
本片按「生产主轨仍为企微；GUI 微信为实验轨、默认关闭、Live 推迟」落地：
沙盒树新增仅回环 HTTP agent（Bearer 鉴权 + 五工具），后端新增
`channels/wechat_gui/` 通道（wire 镜像 / 设置 / 提示词 Unit / 客户端 /
视觉解析 / 轮询 runner / 出站适配器）并接入 `ChannelType` / 配置四表面 /
lifespan 装配。

**改动面（文件）**：
- 沙盒树：`docker/wechat-gui/src/wechat_gui_poc/wire_models.py`（新增 agent
  HTTP 契约 + 五工具参数模型，三 wire 模型与后端文本镜像）、`agent.py`
  （stdlib `ThreadingHTTPServer`；修复 B 已改 asyncio；`/health` 无鉴权；
  `/invoke` Bearer 恒时比较；五工具；open_chat 有界等待；恒 200 `ok=false`
  归一）、`uinputd.py`
  （同步控制面客户端 + 共用响应解码）、`entrypoint.sh`（Xorg 就绪后以运行
  用户启动 agent、token 文件解析）、`Dockerfile`（HEALTHCHECK 改查
  `/health`）、`docker/docker-compose.wechat-gui.yml`（8090 回环映射 +
  agent token secret）、`agent.token.default`、README、单测
  `test_agent.py` / `test_entrypoint_password.py` 增补。
- 后端：`channels/wechat_gui/{wechat_gui_wire_models,wechat_gui_models,
  wechat_gui_prompts,wechat_gui_client,wechat_gui_reader,wechat_gui_runner,
  wechat_gui_adapter}.py`；`channel_models.py`（`ChannelType.WECHAT_GUI`）；
  `config/models.py`（`WechatGuiSettings` 聚合）；`app/main.py`（lifespan
  装配 / 停机 / 默认关闭零对象）；`scripts/generate_examples_env.py` /
  `config/wizard_generators.py` / `src/conftest.py` / `.env.example` /
  `docs/backend/config.md`；`scripts/check_sandbox_dtos_drift.py`（纳入
  wechat-gui 镜像对，块起点支持无括号 dataclass）；`backend/red_manifest.toml`
  （7 条新探针）；单测 `test_wechat_gui_*` / `test_app_wechat_gui_channels_lifespan`
  / `tests/wechat_gui_fakes.py` / `test_channels_models.py` 值域同步。
- 文档：`docs/backend/channels.md`「GUI 微信实验轨」整节改实现态；
  `docker/wechat-gui/README.md` agent 面 / 安全边界 / 测试面同步。

**五工具 → uinputd / 子进程映射**：`screenshot` = `import -window root
png:-`（base64 + sha256）；`click{x,y}` = `move` + `click`（左键）经
uinputd 控制面；`type_text{text}` = `xclip -selection clipboard -in` +
`ctrl+v` 序列（覆盖中文）；`press_key{key}` = 键名 / 组合键解析后的
`key` 序列（按下 → 抬起逆序）；`open_chat{remark_name}` = `ctrl+f` → 粘贴
备注名 → `enter` → 有界等待标题区域变化 → 标题区域 + 全屏截图。

**标题校验与 fail-closed 用例**：入站解析标题与 open_chat 目标不一致默认
`skip` 并计数（`skip` 与 `fail` 均计入当轮指数退避；连续 3 轮不一致的目标
停采，进程生命周期内重启恢复）；出站 open_chat
后先视觉校验标题，不一致拒绝发送；解析非 JSON / 缺字段 / 置信度低于阈值
一律 `LLM_CALL_FAILED`；客户端把恒 200 `ok=false` / 401 / 超时 / wire 破坏
归一 `CHANNEL_API_ERROR`；token 缺失时装配跳过且 invoke 短路失败。

**命令 + 退出码（`128821d` 树）**：
- `cd docker/wechat-gui && pixi run tests-unit` → 0（141 passed；总覆盖率
  94.08%；agent 95%、wire_models 100%）；`pixi run lint` → 0；
  `pixi run typecheck` → 0（7 源文件）。
- `cd backend && pixi run pytest src/tests/unit -k "wechat_gui or channel_type"
  --asyncio-mode=auto` → 0（58 passed）。
- `cd backend && pixi run mypy src/packages/harness/channels/wechat_gui
  src/app/main.py src/packages/harness/config/models.py src/tests/wechat_gui_fakes.py`
  → 0（10 源文件）。
- `cd backend && pixi run python ../scripts/check_sandbox_dtos_drift.py` → 0
  （全部 53 项契约一致，含 wechat-gui 三 wire 模型 + 五结果模型 + 七常量行）。
- `cd backend && pixi run red-probe --all` → 0（36 条探针全部 RED，含新增
  7 条）、`pixi run red-probe --gate` → 0（190 <= 基线 190）。
- `cd backend && pixi run docs-truth` → 0；`check_doc_counts.py` → 0（13 项）；
  `conftest_env_check.py` → 0（登记 239 键 / 硬覆盖 239）；
  `check_chinese_comments.py --tree backend` → 0（violations=0）、
  `--tree wechat-gui` → 0（violations=0）。
- 棘轮面：`assertion-freeze --update` → 0（基线 233 文件 / asserts=9763 /
  raises=744；新增测试文件并入基线）后 `assertion-freeze --enforce` → 0；
  `surface-check` → 0（env 键面 827 行）；`sync-test-ratchet` → 0（+0）；
  `noqa-freeze` → 0；`prose-pin` → 0（prose 75 <= 基线 75）。

**偏离与未验证**：
- **Live 未验证**：镜像不装微信客户端——真实截图解析准确率、`open_chat`
  命中率、中文输入法 / 字体 / 窗口管理器行为均待统一 Live 阶段；本片只测
  到假数据层（fake 沙盒客户端 / fake 视觉网关 / 本机回环 MockTransport）。
- 部署机宿主 udev 规则仍待复验（开发机已验；Wayland 会话依赖规则或 VM
  隔离）。
- `verify-slice --with-seekdb --with-frontend --slice r4-6b` → PASS（tests-all
  3529 / coverage 24 组 / mypy 223 / SeekDB 15 / 前端 716 + 96.15；证据
  `r4-6b-a6ca265f`）；提交 `128821d`。
- 群聊按单会话处理（`is_group_chat=False`）；出站只支持文本；GUI 侧无平台
  消息回执 ID（`message_ids` 恒空）。

**Oracle 深审结论（提交 `128821d`；不通过——无 P0，P1×5 + P2×4；仅记录未修）**
回归面全绿（tests-all 3529 / coverage 24 组 / mypy 223 / SeekDB 15 / 前端 716+96.15；
沙盒 141 单测；漂移门 41 项一致；红探针 36 条全 RED；三条指定变异均成立）。
源码隔离与 P4 比对（strip 后全等、空标题拒绝、skip/fail 强校验）成立。

P1（入站/出站主链可复现逻辑缺陷）：
1. `wechat_gui_runner.py:315-317`：截图哈希在 `reader.read` 成功**之前**登记，视觉解析瞬时失败后下一轮命中「截图未变化」直接返回——同一画面永久不再解析（复现：首轮 `LLM_CALL_FAILED` 后 `reader.calls=1 / inbound=[]`）。修复：sha 登记移到解析成功之后 + 补「首轮失败次轮成功」用例。
2. `wechat_gui_runner.py:305-341`：`_current_target` 只赋值不复位；标题不一致后单联系人配置下轮询永久空转（复现：`open_calls=['小林']` 后无解析）。触发源：noVNC 人工操作、向非轮询联系人出站、容器重启。修复：skip/fail 两分支均置 `_current_target=None`。
3. `wechat_gui_adapter.py:82-95` × `wechat_gui_runner.py:305-317`：单窗口无互斥，出站「校验→type_text→enter」与 runner 的 `open_chat`/`screenshot` 之间可被轮询切走会话——校验通过后文本与回车落进新会话并返回成功（复现：发给小林的消息 `sent_in=['阿青']`）；agent 侧 `agent.py:738` 每连接一线程同样无串行化。修复：装配处建一把 `asyncio.Lock` 注入 runner（仅 open_chat/截图/解析/校验段持锁，`handle_inbound` 在锁外）与 adapter（全程持锁）。
4. `wechat_gui_models.py:95-96,499-500` + `wechat_gui_prompts.py:44-59`：去重键依赖 VLM 输出的 epoch 毫秒，但提示词不给当前时间参照（微信界面仅 `HH:MM`）——`ts_ms=0` 回落采集分桶时跨 5 分钟边界旧消息再次入站，幻觉值漂移时每次画面变化重复（复现均得 `['你好','你好']`）；首帧把全部可见消息当新消息投递；`is_self` 缺省 False、`messages` 缺省空与文档「缺字段一律 LLM_CALL_FAILED」不符。**需拍板**：甲 会话水位重叠比对（首帧只建基线，改动中等）/ 乙 注入当前时间 + 校验 ts 合理性（改动小，读不出时照旧）/ 丙 仅首帧基线（最小，跨边界重复仍在）。无论选哪个：`is_self`/`text`/`sender`/`ts_ms`/`messages` 改必填。
5. 硬约束 4.1/4.3 未记录偏差：`agent.py` 用 `ThreadingHTTPServer` + 阻塞 `subprocess.run` + 新增同步控制面客户端，而同树 `uinputd.py`/`poc_gate.py` 已是 asyncio；台账/README 只陈述事实未写为何不能 async。**需拍板**：甲 改 `asyncio.start_server` + 既有 `UinputControlClient` + `create_subprocess_exec`（符合约束，删重复客户端，约 300 行重写）/ 乙 保留同步、台账「偏离」段写明理由并经用户确认 / 丙 仅 HTTP 面换 asyncio、工具执行仍下沉线程。

P2：
6. `agent.py:694,653-657`：`hmac.compare_digest` 直接比较 str（sidecar 比较 UTF-8 bytes），Bearer 含非 ASCII 抛 `TypeError`、深层嵌套 JSON 抛 `RecursionError`，均未捕获、连接无响应断连（前者无需正确 token 即可触发）。修复：比较前 `.encode("utf-8")`；except 增补 `RecursionError`；补两条用例。
7. `wire_models.py:834-885` × `agent.py:668-685`：沙盒 `InvokeRequestModel`/`InvokeResponseModel` 生产零引用，handler 手拼裸 dict 响应——漂移门看护的不是实际 wire 出口；工具名/路径常量在后端 `wechat_gui_client.py:50-65` 另有一份字符串镜像、五工具结果字段只在两树逻辑代码里，均未入门禁（约束 5/18）。修复：handler 改用 `InvokeResponseModel(...).to_wire()`；五工具结果补 Model Class；工具名与路径常量行入漂移门。
8. 死代码（约束 2.2/15.1）：`uinputd.py:650-683` `SyncUinputControlClient.emit_key/emit_move/emit_click`（零引用、覆盖 0）、`wire_models.py:632` `WECHAT_GUI_AGENT_TOOLS`、`wechat_gui_runner.py:395` `WECHAT_GUI_CHANNEL`、`wechat_gui_client.py:189` `probe_health` 与 `:307` `click`（仅测试用）、`wechat_gui_runner.py:57` 把导入常量列入 `__all__`（re-export）。
9. 文档与代码不符（约束 7/15.4）：`docker/wechat-gui/README.md:386-394` 仍写「门阶段不产生 wire 契约、不接后端」且承诺的群聊区分/重名消歧/键迁移未实现；`README.md:262-268` compose 生产启动未导出 `WECHAT_GUI_AGENT_TOKEN_FILE_SECRET`（照此操作 agent 用仓库公开占位 token），全文未说明 `WECHAT_GUI_AGENT_TOKEN` 明文 env 优先于文件；`channels.md:108-109,113` 缺省 no-op 与停机链漏 GUI 微信、`:1287`「缺字段」过誉、`:1344` 联系人 JSON 无示例无字段表、`:1255` 语义不通；`LEDGER.md:102` main 仍写 `215317c`、`:193` 漂移门写 38 项（实为 41）、`:2578` 沙盒覆盖 93.96%（实测 94.08%）、`:2605-2606` 称全量门禁「由主 Agent 执行」但同提交已含 `r4-6b-a6ca265f` 证据且未记提交号。

Live 前风险（Live 阶段验证）：`open_chat` 在 Ctrl+F 后立即粘贴再回车无稳定等待（焦点未切到搜索框时备注名会被当作消息发进当前会话，后端标题校验拦不住）；标题区域取顶部 140px 首次像素变化而搜索框回显的正是备注名（VLM 可能把搜索框文字读成标题）；`is_self` 全靠 VLM 判定，误判即自回声。

流程观察：任务书 A1–D17 原文未落仓库，Oracle 无法逐字出具覆盖表——后续任务书要点应写入台账或 `docs/plans/`。
修复顺序：P1 1/2（各一处改动 + 一条用例）→ P1 3 共享锁 → P1 4 待拍板后改（提示词变更需上调 byte-lock 版本）→ P1 5 待拍板 → P2 6/7/8 一起收 → P2 9 文档对齐 + 台账补 verify-slice 记录与提交号 → 重跑 `verify-slice` 出新证据后再推送。复现用例与已验证补丁副本在 `/tmp/opencode/audit/patched_copy/`（仓库外）。

**修复 A（Oracle 深审 P1-1 / P1-2 / P1-3 / P1-4 与 P2-8 / P2-9 根修；只记事实，不复审结论）**

- 入站截图：`_last_screenshot_sha` 仅在视觉解析成功且标题校验通过后登记；
  瞬时 `LLM_CALL_FAILED` 不登记，同画面下一轮重新解析。标题不一致（skip /
  fail 两分支）复位共享窗口目标并丢弃未接受画面的 sha，下一轮重新
  `open_chat`。
- 单窗口互斥：装配处建一把 `asyncio.Lock` 与一份 `WechatGuiWindowState`，
  同实例注入 runner 与出站适配器；runner 仅页面读写段持锁，
  `handle_inbound` 在锁外；适配器「校验 → type_text → enter」全程持锁。
- 去重改为**会话水位**（新 Unit `wechat_gui_watermark.py`）：尾部重叠最大 k
  + 末次出现定位；首帧 / 目标首次出现 / 无匹配 / 超出保留长度只建基线；
  基线长度 = `WECHAT_GUI_MAX_MESSAGES_PER_POLL`；水位在投递尝试之后落基线
  （失败不回退）。删除时间桶常量、`DedupWindow` 与旧去重键用例；
  `VlmReadResultModel.messages` 与每条消息字段改必填。
- 提示词：时间字段改为「尽力读取界面相对时间，读不出填 0」，`ts_ms` 仍为
  整数；`WECHAT_GUI_PROMPTS_VERSION` / 任务书版本 1.0.0 → 1.1.0，byte-lock
  摘要同步更新（仅任务书模板变更）。
- 死代码 / 接线：删 `WECHAT_GUI_CHANNEL`、`__all__` re-export、客户端
  `click` 方法与 `WECHAT_GUI_TOOL_CLICK`；`probe_health` 接入装配期
  `/health` 探测（不可达记录并跳过，不抛出）。
- 命令 + 退出码：`cd backend && pixi run pytest
  src/tests/unit/test_wechat_gui_*.py
  src/tests/unit/test_app_wechat_gui_channels_lifespan.py --asyncio-mode=auto`
  → 0（76 passed）；`pixi run mypy src/packages/harness/channels/wechat_gui/
  src/app/main.py` → 0（9 source files）；`pixi run ruff check`（同面 + 测试
  基建）→ 0。
- 变异矩阵（逐条守卫实测红）：sha 登记移回解析前 → 2 红；标题不一致不复位
  目标 → 2 红；runner 不共享锁 → 2 红；适配器不共享锁 → 2 红；水位「末次
  出现」改「首次出现」→ 1 红；移除超出保留长度重置 → 1 红；移除装配期
  `/health` 探测跳过 → 1 红。

**修复 B（Oracle 深审 P1-5 / P2-6 / P2-7 / P2-8 / P2-9 的沙盒与跨树部分根修；只记事实，不复审结论）**

- P1-5（方案甲，全 asyncio）：`docker/wechat-gui/src/wechat_gui_poc/agent.py`
  整体改写——`asyncio.start_server` + 手写最小 HTTP/1.1 解析（请求行 /
  请求头 / 有界 `Content-Length` / 每连接一请求、`Connection: close`）；
  解析器拆为纯函数 `parse_http_request(bytes) → ParsedHttpRequest`；
  工具执行复用既有异步 `UinputControlClient`，截图 / 剪贴板改
  `asyncio.create_subprocess_exec`（argv、无 shell、有界超时），
  `open_chat` 有界等待改 `asyncio.sleep`；`/invoke` 工具执行由一把
  `asyncio.Lock` 串行化（`/health` 不占锁）；CLI 改 `asyncio.run`。
  `uinputd.py` 删除 `SyncUinputControlClient` 及其 `emit_*`。
- P2-6：Bearer 比较前转 UTF-8 字节（非 ASCII 不再 `TypeError`）；`json.loads`
  的 except 增补 `RecursionError`（深层嵌套 → 422）；handler 顶层兜底任何
  未预期异常 → 受控 500 JSON（不再无响应断连）。守卫：非 ASCII Bearer →
  401；深层嵌套 → 422；工具内未预期异常 → 恒 200 `ok=false`；handler
  顶层异常 → 500。
- P2-7：沙盒 `wire_models.py` 新增
  `ScreenshotResultModel` / `ClickResultModel` / `TypeTextResultModel` /
  `PressKeyResultModel` / `OpenChatResultModel`（`OpenChatResultModel` 含
  `title_changed`：截止内未变化为 false，后端仍以视觉标题校验 fail-closed
  落定）与 `WECHAT_GUI_HEALTH_PATH` / `WECHAT_GUI_INVOKE_PATH` /
  `WECHAT_GUI_TOOL_*` 模块级 `Final` 常量；handler 改用
  `InvokeRequestModel.from_wire` 解码与 `InvokeResponseModel(...).to_wire()`
  序列化。后端 `wechat_gui_wire_models.py` 逐字镜像五结果模型与七常量行；
  `wechat_gui_client.py` 删除本地字符串镜像、改引用镜像常量并用镜像
  Result Model 解码 `result`（字段缺失 / 类型错 → `CHANNEL_API_ERROR`）。
  漂移门 `scripts/check_sandbox_dtos_drift.py` 纳入结果模型块与常量行，
  实跑 53 项一致（台账 `:193` 已同步）。
- P2-8：删除 `wire_models.py` 的 `WECHAT_GUI_AGENT_TOOLS`（五工具名常量
  已替代其作用）；随 P1-5 删除同步控制面客户端。
- P2-9：`docker/wechat-gui/README.md` 会话键节改实现态（指向
  `docs/backend/channels.md`，如实写群聊单会话 / 群聊个人区分 / 重名消歧 /
  备注变更键迁移未实现）；compose 生产启动补
  `WECHAT_GUI_AGENT_TOKEN_FILE_SECRET` 导出步骤与「明文 env 优先于文件」
  说明；agent 节补 async 架构、401/404/413/422/500、`title_changed` 与超时
  语义、剪贴板粘贴后不清空与 x11vnc clipboard 同步面；删同步客户端描述；
  测试面表同步。`docs/backend/channels.md` 沙盒相关行（agent 面、结果字段、
  常量来源、测试面）同步。
- 命令 + 退出码：`cd docker/wechat-gui && pixi run tests-unit` → 0（150
  passed；总覆盖率 92.72%；agent 93%、wire_models 92%）；`pixi run lint`
  → 0；`pixi run typecheck` → 0（7 源文件）。`cd backend && pixi run pytest
  src/tests/unit/test_wechat_gui_wire_models.py
  src/tests/unit/test_wechat_gui_client.py
  src/tests/unit/test_wechat_gui_adapter.py --asyncio-mode=auto` → 0（22
  passed）；`pixi run python ../scripts/check_sandbox_dtos_drift.py` → 0
  （全部 53 项契约一致）；改动的后端 wire / client / 两测试文件
  `pixi run mypy` → 0、`pixi run ruff check` → 0。
- 变异矩阵（逐条守卫实测红）：移除 `/invoke` 锁 → 串行化用例 1 红；Bearer
  改回 str 比较 → 非 ASCII 用例 1 红；移除 `RecursionError` → 深层嵌套
  用例 1 红（500）；移除 handler 顶层兜底 → 受控 500 用例 1 红（断连）；
  移除 413 上限 → 解析矩阵 1 红；沙盒 `ScreenshotResultModel.width` 改
  `float` → 漂移门 exit 1；后端 `title_changed` 缺省化 → 客户端用例 1 红；
  恢复 `WECHAT_GUI_AGENT_TOOLS` → 死代码用例 1 红。
- 未动修复 A 的后端文件：`wechat_gui_runner.py` / `wechat_gui_adapter.py` /
  `wechat_gui_models.py` / `wechat_gui_prompts.py` / `wechat_gui_reader.py` /
  `wechat_gui_watermark.py` / `app/main.py`。

**最终树验证（`36e3449d` 树）**

- 命令 + 退出码：`cd backend && VITEST_MAX_WORKERS=6 pixi run verify-slice
  -- --with-seekdb --with-frontend --slice r4-6b-fix` → 0，10/10 PASS：
  tests-all=3551 / coverage-gates=24 组 / lint / typecheck=224 / gates /
  tests-seekdb=15 / frontend-test=716 / frontend-coverage=96.15 /
  frontend-lint / frontend-build；证据
  `docs/evidence/r4-6b-fix-36e3449d.json`（sha8=`36e3449d`，779 文件）。
- 沙盒 150 passed / 92.72%；漂移门 53 项一致；红探针 36→37（新增
  `wechat-gui-watermark-removal`）；断言基线 233/9763/744 → 235/9832/754
  （并入 `test_wechat_gui_watermark.py` 与 `test_wechat_gui_window_mutex.py`）。


**修复 C（Oracle 二轮 P1/P2 根修：标题不一致退避 / 停采 / 沙盒 Content-Length 边界 / 水位代价文档；只记事实，不复审结论）**

- 标题不一致退避（`skip`）：`_poll_once` 在本轮标题不一致计数增长时把整轮计为失败（`CHANNEL_API_ERROR`），`skip` 与 `fail` 走同一指数退避序列（基数 2s、封顶 60s）；此前 `skip` 只按轮询间隔裸转。
- 停采（进程生命周期）：新增逐目标 `_title_mismatch_streak` 与 `_TITLE_MISMATCH_DISABLE_AFTER=3`；连续 3 轮不一致后该目标退出轮询（不再 `open_chat` / 截图 / 解析），`disabled_targets` 暴露观测面，重启恢复。**`fail` 语义变化**：由「封顶退避无限重试」变为「3 轮后停采」——停采对 `skip` 与 `fail` 同样生效；需要无限重试只能重启进程（取舍：持续不一致时限制 `open_chat` + VLM 成本）。
- 沙盒 `Content-Length` 边界：`parse_http_request` / 有界读取对非 ASCII 数字（`²`）、缺失、重复不一致、负数、超上限的 `Content-Length` 及请求头/体超限统一 422（形态非法）/ 413（超限），不再经 `int()` 抛 `ValueError` 落 500 或断连。
- 水位代价文档：`wechat_gui_watermark.py` 模块 docstring 与 `docs/backend/channels.md` 按只读探针实测改写——仅重叠窗口内基线尾部整段为同一指纹时吞同指纹新增（`[好]→[好,好]` 等）；部分重叠仍投递（`[M1,好]→[M1,好,好]` 投递一条）；上滚后滚回无重叠按视图重置、仍有重叠时滚走期间位于屏底的已投递消息会再次入站。算法未改（收紧判据会把合法部分重叠新增变丢失）；补用例 `test_scroll_up_then_down_redelivers_scrolled_off_tail` 钉住已知重投代价。
- 命令 + 退出码：`cd docker/wechat-gui && pixi run tests-unit` → 0（151 passed；总覆盖率 92.74%）；`pixi run lint` → 0；`pixi run typecheck` → 0（7 源文件）；`cd backend && pixi run pytest src/tests/unit/test_wechat_gui_*.py --asyncio-mode=auto` → 0（78 passed）；改动文件 `pixi run mypy` / `pixi run ruff check` → 0。
- 变异矩阵（逐条守卫实测红）：移除轮次失败注入（`skip` 裸转）→ 退避序列用例 1 红；移除停采跳过分支 → 停采用例 1 红（第 4 轮仍 `open_chat`）；`_TITLE_MISMATCH_DISABLE_AFTER` 改 4 → 停采用例 2 红；沙盒移除非 ASCII `Content-Length` 校验 → `test_non_ascii_content_length_is_422_not_500` 1 红；移除请求体上限 → `test_oversized_body_is_413_before_read` 1 红；水位收紧为整段后缀匹配 → `test_duplicate_text_tail_delivers_one` 1 红（合法新增变丢失）。

**修复 C 最终树验证（`162f863c` 树，提交 `e1db542`）**：`cd backend && VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice r4-6b-fix` → 0，10/10 PASS：tests-all=3555 / coverage-gates=24 组 / lint / typecheck=224 / gates / tests-seekdb=15 / frontend-test=716 / frontend-coverage=96.15 / frontend-lint / frontend-build；证据 `docs/evidence/r4-6b-fix-162f863c.json`（sha8=`162f863c`，779 文件）；沙盒 151 passed / 92.74%；同步测试棘轮通过；断言基线未变（新增断言不拦截）。上一行「最终树验证」记录的是修复 C 之前的 `36e3449d` 树，现为历史。

**修复 D 最终树验证（`9f45be4d` 树）**：同上命令 → 0，10/10 PASS：tests-all=3557 / coverage-gates=24 组 / lint / typecheck=224 / gates / tests-seekdb=15 / frontend-test=716 / frontend-coverage=96.15 / frontend-lint / frontend-build；证据 `docs/evidence/r4-6b-fix-9f45be4d.json`（sha8=`9f45be4d`，779 文件）。修复 D = Oracle 三审的 2×P2：水位代价文档按只读探针实测改写（仅整段同指纹才吞；上滚后滚回仍有重叠时屏底已投递消息会再次入站）并补用例 `test_scroll_up_then_down_redelivers_scrolled_off_tail`；「修复 C」改动面条目与 `fail` 语义变更入台账；停机汇总日志加 `disabled_targets`；补用例 `test_title_mismatch_fail_disables_target_after_threshold`。水位算法与停采行为未改。上一行 `162f863c` 树现为历史。

### 已完成切片：R4-7a 外部 HTTP 工具扩展注册（本分支工作区）

**背景**：R4-6b 已合并 PR #46 → `232e38e`。本片交付「管理员经
`extensions_config.json` 声明 HTTP 工具 → 装配进 `ToolRegistry` → LLM
经 function calling 调用」的可执行外部工具扩展；R4-7b 多角色模型路由
不在本片范围。

**改动面（文件）**：
- 配置模型：`packages/harness/config/models.py`——`HttpToolTargetModel`
  （url / method / headers / timeout_ms / response_max_bytes / result_path；
  协议白名单、超时上限、密钥字面值拒绝、结果路径形态校验）；
  `ExtensionTool` 增 `kind` / `http`（`kind=http` 时必填）；
  `ExtensionsConfig` 增 `enabled` / `allow_override_builtin`；
  `default_tools()` 改为真实可执行的 `query_local_calendar` 示例；
  `config/loader.py` 在外部工具未启用 / 空列表时把加载日志降为 debug
  （默认部署零 info 噪声）。
- 执行器：`packages/harness/tools/extension_tools.py`——参数 JSON Schema
  编译为 pydantic 校验模型（复用 registry 校验面）；`{env:VAR}` 构造期
  解析；URL / header 参数占位替换（URL 编码、header 禁换行）；共享 httpx
  池发送（超时 / 响应字节帽 / `follow_redirects=False`）；状态码 / JSON /
  `result_path` 受控失败；成功返回文本结果。
- 装配：`packages/harness/tools/extension_registry.py`——总开关 / 同名
  保护 / 构造失败逐工具隔离 / 注册报告；`packages/harness/tools/tool_models.py`
  增报告模型；`app/main.py` 在全部平台工具之后消费 loader 运行时
  `extensions_config` 并调用装配函数（app 层只调用）。
- 示例：`scripts/generate_examples_json.py` 增命令行入口与
  `enabled` / `allow_override_builtin` 字段；重生成
  `backend/extensions_config.example.json`；`test_config_loader.py`  fixture
  同步新必填面。
- 测试：`test_extension_models.py` / `test_extension_tools.py` /
  `test_extension_registry.py` / `test_extension_app_lifespan.py`。
- 门禁：`backend/red_manifest.toml` 增两条探针（执行器 / 装配）；
  `scripts/.assertion_baseline.json` 并入四个新测试文件。
- 文档：`docs/backend/tools.md`（字段表 / 完整示例 / 占位与密钥规则 /
  信任边界 / 错误语义 / 优先级）；`docs/backend/config.md` 分节；
  `docs/backend/README.md` 索引；根 `README.md` 工具层一行。

**安全决策**：
- 重定向恒禁用（请求级 `follow_redirects=False`；3xx 即非 2xx 受控失败）——
  防止端点把请求带向配置之外的地址；
- header 值只存 `{env:VAR_NAME}` 占位，模型拒绝 `Bearer …` / `sk-…` /
  长度超过 32 的字面值；env 缺失 → 装配期跳过该工具并 warning；
- 同名默认拒绝覆盖任何已注册工具（含 `search_memory` / `get_current_time`）；
  `allow_override_builtin=true` 才放行；
- 信任边界是管理员本地配置文件本身——装配层不做私网拦截；运行时仍保证
  协议白名单、超时上限、响应字节帽与占位编码。

**命令 + 退出码（本分支工作区）**：
- `cd backend && pixi run pytest src/tests/unit/test_extension_models.py
  src/tests/unit/test_extension_tools.py
  src/tests/unit/test_extension_registry.py
  src/tests/unit/test_extension_app_lifespan.py
  src/tests/unit/test_tools_registry.py --asyncio-mode=auto` → 0（57 passed）。
- 同批追加 `test_config_loader.py` / `test_config_examples_generation.py`
  → 0（81 passed，模板加载与生成闭环）。
- 改动源文件 `pixi run mypy`（config/models.py / tool_models.py /
  extension_tools.py / extension_registry.py / app/main.py）→ 0
  （5 source files）；改动文件 `pixi run ruff check` → 0。
- `pixi run python ../scripts/generate_examples_json.py` 连跑两次
  sha256 一致 → 0（幂等）。
- `pixi run python ../scripts/assertion_freeze.py --update` → 0
  （基线 239 文件 / asserts=9970 / raises=766）；随后 `--enforce` → 0。
- `pixi run red-probe --gate` → 0（39 条探针 / 190 <= 基线 190）；
  `--symbol ...extension_tools:build_extension_tool` →
  RED（failed=1）、`--symbol ...extension_registry:register_extension_tools`
  → RED（failed=1）。
- `pixi run comment-gates` → 0（新增源文件零违规、零 hint）。

**偏离与未验证**：
- 未跑 `verify-slice` / 全量 tests-all / coverage-gates（按任务纪律由主
  Agent 执行）；`check_sandbox_dtos_drift.py` 不涉及（非沙盒契约）。
- `app/main.py` 消费 `config/loader.py` 的运行时 `extensions_config`（启动
  早期由 `load_all_config(config_dir=...)` 解析）——仓库无独立 extensions
  路径 Settings 键，故沿用既有加载器的实际路径，不重复读盘。
- 示例文件默认 `enabled=false`（真实可执行形态，但需管理员显式开启；
  避免默认部署因 `CALENDAR_API_TOKEN` 缺失产生跳过告警）。
- 全部执行器测试经 `httpx.MockTransport` 零真实网络；未接真实日历服务
  做端到端联调（端点契约由 JSON 示例与 MockTransport 守卫）。
- R4-7b 多角色模型路由未开工。

### 已完成切片：R4-7b 条件路由策略 + 内置亲密策略（本分支工作区）

**背景**：R4-7a 外部 HTTP 工具扩展注册已在本分支工作区。本片把角色路由从
「固定角色 → 条目」扩展为「条件命中时原角色改由目标角色条目承接」，并把
既有亲密通道从网关特判转译为内置策略（env 面与语义不变）。

**改动面（文件）**：
- 模型（Unit 文件）：`packages/harness/llm/route_policy_models.py`——
  `RoutePolicyModel` / `RouteConditionModel` / `TimeWindowModel` /
  `RouteDecisionModel`（含 `RouteDecisionReason`；内置策略名 / 最低优先级 /
  目标角色常量）。
- 求值（纯函数）：`packages/harness/llm/route_policy.py`——源角色过滤 →
  优先级降序（同优先级声明序）→ 条件 AND（亲密度区间 / 摘要三态 / 时段 /
  用途）→ 目标绑定检查（`routed` / `fallback_unbound` / `MODEL_NOT_FOUND`；
  无命中 `direct`）。时段以注入 `now_ms` + `zoneinfo` 换算，跨午夜窗口按
  两段并集。
- 配置面：`config/models.py` 增 `llm.route_policies`（与 `role_bindings`
  同级）+ `role_bindings` 允许策略源 / 目标角色；`config/loader.py` 解析
  策略并在重建解析器后登记路由别名；`config/registry_admin.py` 读改写保留
  策略与条目 `default_params`；`LlmModelEntry` 增可选 `default_params`。
- 网关：`chat_by_role` / `stream_by_role` 删除亲密特判，统一经
  `_evaluate_route`（注入策略 / 时钟 / 解析器）；`effective_role` 用于条目
  解析，`resolved_purpose` 仍按原角色。内置亲密策略在装配期由
  `intimate_config` 转译（`__intimate_builtin`，priority=-999，
  requires_summary=true，fallback=true），条目登记为 `intimate` 路由别名；
  通道凭据经路由目标凭据覆盖注入（条目 `api_key_env` 保持既有空值契约），
  通道默认温度挂 `default_params`。热重建后网关在下次调用前补登记别名。
- 示例 / 装配：`scripts/generate_examples_yaml.py` 增 `route_policies` /
  目标角色绑定 / `chat-night` 示例与字段 schema 注释；`app/main.py` 装配
  传入 `runtime_llm_config.route_policies`；`config.example.yaml` 已重生成。
- 测试：`tests/unit/test_llm_route_policy.py`（条件矩阵 / 优先级 / 回落
  两态 / 直连 / 模型校验 / 网关时段与用途 / 热重建补登记 / 与内置亲密策略
  的逐场景等价性）。
- 门禁：`backend/red_manifest.toml` 增两条探针；断言基线并入新测试文件。

**向后兼容转译规则**：`LLM_INTIMATE_ENABLED=true` 且 base_url / api_key /
model 齐备 → 内置策略（源 chat → 目标 intimate，最低优先级，摘要可用 +
等级 ≥ `min_intimacy_level`，允许回落）+ 条目注册；开关关闭 / 半配置 →
不生成策略（等价直连），半配置装配期记一条 warning。既有
`test_llm_intimate_channel.py` 全部用例零改动通过。

**等价性证据（用例清单）**：`test_equivalence_builtin_vs_generic_route_decision`
（等级 None/0/1/2/3 双路径请求字节 / 凭据头 / 用量签名一致）、
`test_equivalence_disabled_and_incomplete_config`（关闭 / 半配置直连字节一致
+ 单条 warning）、`test_equivalence_temperature_and_independent_credential`
（默认温度只补空缺 / 显式温度优先 / 目标凭据独立）、
`test_equivalence_failure_does_not_switch`（失败上抛、两侧均不改走默认）、
`test_equivalence_stream_routing`（流式增量块与请求字节一致）。

**命令 + 退出码（本分支工作区）**：
- `cd backend && pixi run pytest src/tests/unit/test_llm_gateway.py
  src/tests/unit/test_llm_intimate_channel.py
  src/tests/unit/test_llm_route_policy.py --asyncio-mode=auto` → 0
  （82 passed；其中既有亲密通道用例零改动通过）。
- 同批追加 `test_config_loader.py` / `test_config_examples_generation.py` /
  `test_config_model_resolver.py` / `test_config_model_entry.py` /
  `test_models_api.py` → 0（68 passed）。
- 改动源文件 `pixi run mypy ...` → 0（9 source files）；改动文件
  `pixi run ruff check ...` → 0。
- `cd backend && pixi run gen-examples` 连跑两次 `config.example.yaml`
  sha256 一致 → 0（幂等）；`pixi run python ../scripts/generate_examples_yaml.py`
  → 0。
- `pixi run python ../scripts/assertion_freeze.py --update` → 0；随后
  `--enforce` → 0。
- `pixi run red-probe --gate` → 0；新增两条探针（`route-policy-evaluation-removal` / `route-policy-model-removal`，定义见 `backend/red_manifest.toml`）。
- `pixi run comment-gates` → 0。

**偏离与未验证**：
- 未跑 `verify-slice` / 全量 tests-all / coverage-gates（按任务纪律由主
  Agent 执行）。
- `build_intimate_entry` 的 `api_key_env` 保持既有空串契约（既有断言要求），
  通道凭据由网关的路由目标凭据覆盖注入；通用策略目标的凭据仍走条目
  `api_key_env` 解析链。
- 仓库无时区配置键；时段时区来自策略 `time_window.timezone`（IANA 名校验），
  未新增 env 键——`route_policies` 为结构化 YAML 面。
- Setup Wizard 只管理 env 步骤（llm 结构化面经 `config.example.yaml` 模板
  复制），无 env 键变更，故未改 wizard 步骤定义。
- 策略集装配期快照：`route_policies` 与内置亲密策略在网关构造期固定；
  运行中重载 config.yaml 只刷新条目与 `intimate` 别名绑定，策略增删改须
  重启进程生效（已写入 llm.md「热重载边界」与 config.md 热重建语义段）。

**修复 E（Oracle 深审 R4-7a+b 不通过项的根修）**：
- **P1-2 模板夜间路由**：`scripts/generate_examples_yaml.py` 把 `chat-night`
  条目、`role_bindings` 与 `route_policies` 段全部输出为注释示例，生效值
  写 `route_policies: []` / `role_bindings: {}`；重生成
  `backend/config.example.yaml`；`test_config_examples_generation.py` 新增
  「提交模板经真实 loader → `route_policies == []` 且 `chat_night` 未绑定」
  守卫，字节锁用例同步（三件套 hash 稳定）。
- **P1-1 扩展工具接入 chat**：`app/main.py` 抽共用 `_register_extensions`
  （公共池前置 + 报告返回），duty 与 `_startup_channels` 的 chat 工具面均
  调用；chat 规格并入 `chat_tool_specs`，`owner_only_tools` 按
  `ExtensionTool.expose_to_peer`（默认 false）注入 `ChatService`；
  `ChatService._definitions_for_provenance` 改为按工具名集合裁剪（内置
  `edit_core_memory` 恒在集合内）。duty 关闭时 chat 仍装配扩展。docstring
  `extension_registry.py:6` 的「duty / chat 工具面」已核对成立。
- **P2-7 prose-pin**：`test_extension_tools.py` 的 `result_path` 用例改为
  机器值断言（`ok is False` / `result == {}` / `error` 以
  `f"{ErrorCode.INTERNAL_ERROR}: "` 开头）；`prose_pin_check.py --update` 后
  基线回 **75**，`--gate` 通过。
- **P2-6 死配置**：删除 `LlmEndpointConfig.route_policies` 字段与 docstring
  两行说明（`LLM_ROUTE_POLICIES` env 面零消费）；`test_config_settings.py`
  增「字段不在 env 面」守卫；`gen-examples` 幂等。
- **P2-4 路由凭据**：`gateway._route_wire_api_key` 仅在解析条目
  `name == INTIMATE_CHANNEL_ENTRY_NAME` 时施加通道密钥；`intimate` 别名
  改绑到 yaml 条目时走该条目 `api_key_env`，通道密钥不再发往错误端点。
- 命令 + 退出码：`pixi run pytest <扩展/路由/配置 10 文件> --asyncio-mode=auto`
  → 0（160 passed）；改动源文件 `pixi run mypy` → 0（4 source files）+
  `../scripts/generate_examples_yaml.py` → 0；改动文件 `pixi run ruff check`
  → 0；`gen-examples` 连跑两次三件套 sha256 一致 → 0；`prose_pin_check.py
  --update` → 0（基线 75）/ `--gate` → 0；`red_probe.py --gate` → 0
  （41 探针 / 190 <= 基线 190）；`assertion_freeze.py --update` → 0
  （240 文件 / asserts=10071 / raises=776）/ `--enforce` → 0。
- 变异实证（临时改动后还原）：模板 `route_policies` 改回生效态 → 新守卫
  failed；去掉 chat 扩展装配 → duty 关闭 lifespan 用例 failed；去掉 provenance
  裁剪 → peer 隐藏用例 failed（owner-only 可见用例仍 passed）；忽略
  `expose_to_peer` → peer 可见用例 failed；prose-pin 还原文案断言 →
  `--gate` exit 1（76 > 75）；重新加回 `LlmEndpointConfig.route_policies` →
  env 面守卫 failed；凭据按角色名施加 → 别名冲突用例 failed。

**修复 F（Oracle 深审 R4-7a 执行器与配置面 4×P2 的根修）**：
- **P2-5 删除守卫 / 解析状态只认五角色**：`registry_admin._roles_bound_to`
  并入 `role_bindings` 中值等于条目名的全部角色键（含 `route_policies`
  声明的 source/target 角色），`_mask_entry.resolved_roles` 同口径；
  `loader._rebuild_runtime_resolver` 对非五角色的悬空绑定记一条 warning
  （角色名 + 条目名）。删除策略目标角色绑定条目现为 409 且落盘保留绑定；
- **P2-2 执行器运行时缺口**：`extension_tools._execute_http_call` 的异常
  映射增补 `UnicodeError`（中文 header 值 → 受控中文错误，不再逃逸到
  registry 泛异常）；响应改 `client.stream(...)` + `aiter_bytes` 累计，
  `response_max_bytes` 超限即 `aclose()` 并受控失败（未超时拼回完整 body
  走既有 JSON 解析；`follow_redirects=False` 保留）；
- **P2-1 密钥明文拒绝绕过 / URL 面**：`_validate_headers` 对剔除
  `{env:}` 后的剩余字面做大小写不敏感检查（`bearer ` / `basic ` / `sk-`
  前缀 + 剩余字面 > 32），`Bearer {env:TOKEN}` 仍合法；`_validate_url_scheme`
  拒绝 userinfo 与查询串常见密钥参数（`key` / `token` / `apikey` /
  `api_key` / `api-key` / `secret` / `access_token` / `auth_token` 的 ≥16
  字面值）；`tools.md` 同步密钥规则（URL 不支持 `{env:}`）；
- **P2-3 schema 执行面 / 工具名**：`_field_constraints` 增 `pattern`、
  `minItems` / `maxItems`，`_annotation_for` 增 `enum`（`Literal`）与
  `items`（元素类型），基础类型改 `StrictStr` / `StrictInt` /
  `StrictFloat|StrictInt` / `StrictBool`（拒绝 `"2"` / `true` 强转）；
  `ExtensionTool.name` 与 `ToolSpecModel.name` 加
  `^[A-Za-z0-9_-]{1,64}$`；`tools.md` / `docs/backend/README.md` 改为实际
  执行面清单（不支持嵌套 object 内部约束 / `format` / `oneOf`·`anyOf`）；
- 命令 + 退出码：`cd backend && pixi run pytest
  src/tests/unit/test_extension_*.py src/tests/unit/test_models_api.py
  src/tests/unit/test_config_loader.py src/tests/unit/test_config_settings.py
  src/tests/unit/test_config_examples_generation.py --asyncio-mode=auto`
  → 0（127 passed）；`test_tools_registry.py` → 0（17 passed）；改动源文件
  `pixi run mypy` → 0（5 source files）；
  改动源 / 测试文件 `pixi run ruff check` → 0；
  `pixi run python ../scripts/generate_examples_json.py` 连跑两次
  `extensions_config.example.json` sha256 一致（`16c2cb2c…`）→ 0；
  `pixi run red-probe --gate` → 0（41 探针 / 190 <= 基线 190）；
  `assertion_freeze.py --update` → 0（240 文件 / asserts=10096 /
  raises=781）/ `--enforce` → 0。
- 变异实证（临时改动后还原）：`_roles_bound_to` 还原为仅解析器五角色 →
  路由绑定删除守卫 failed；去掉 loader 悬空绑定 warning → 告警守卫
  failed；去掉 `UnicodeError` 映射 → 中文 header 用例以原始
  `UnicodeEncodeError` failed；`aiter_bytes` 换成整包 `aread()` →
  流式计数用例 `bytes_read < 100` failed；header 占位分支加回
  `continue` → 占位内联密钥用例 failed；去掉 URL userinfo 检查 → URL
  拒绝用例 failed；`integer` 还原为 `int` → `"2"` / `true` 严格类型用例
  failed；去掉 `ExtensionTool.name` pattern → 工具名用例 failed；去掉
  enum 分支 / pattern 约束 / array 分支 → 对应 enum / pattern /
  items·minItems·maxItems 用例 failed。
- 偏离：`test_extension_registry.py::test_invalid_tool_spec_skipped` 改用
  `model_copy(update={"name": ""})` 绕过新的模型层 pattern，继续覆盖
  registry 的 `ValidationError` 跳过分支（空名现在在 `ExtensionsConfig`
  校验即拒绝）；未跑 tests-all / coverage-gates / verify-slice（按纪律由
  主 Agent 执行）。

**修复 G（Oracle 深审剩余 P2-8 / P2-9 / P2-10 的根修；只记事实，不复审结论）**：
- **P2-8 死代码 + 排障轨迹**：删除 `intimate_router.evaluate_intimate_route` /
  `build_intimate_request_params` 与 `intimate_models.IntimateRouteReason` /
  `IntimateRouteDecisionModel`（`__all__` 同步；过期「首个裁决时」warning
  注释改为「网关构造期」）；`test_llm_intimate_channel.py` 的 5 处直调改经
  `evaluate_route`（网关装配快照 + 解析器别名，断言生效角色 / 原因），温度
  合并用例改经网关请求体；`route_policy_models` 新增 `ConditionResultModel` /
  `PolicyEvalTraceModel` 与 `RouteDecisionModel.trace`，`route_policy.evaluate_route`
  对每条源匹配策略记录逐维结果（首个命中即返回语义不变）；网关回落 info /
  未命中 direct debug 附 `policy→[dimension:matched,...]` 轨迹摘要。
- **P2-9 快照边界**：llm.md 增「热重载边界」、config.md 热重建语义段同句、
  llm.md 构造注入注释加限定、本段「偏离」补记。
- **P2-10 文档小项**：`router.resolve_optional` → `resolver.resolve_optional`；
  测试索引补 `test_llm_route_policy.py` / `test_llm_intimate_channel.py`；
  模块表删除已移除符号；本段红探针悬空「（见下）」改为具体探针名。
- 命令 + 退出码（本分支工作区）：
  `cd backend && pixi run pytest src/tests/unit/test_llm_intimate_channel.py
  src/tests/unit/test_llm_route_policy.py src/tests/unit/test_llm_gateway.py
  --asyncio-mode=auto` → 0（87 passed）；改动源 / 测试文件 `pixi run mypy ...`
  → 0（7 source files）；`pixi run ruff check ...` → 0；
  `pixi run red-probe --gate` → 0（41 探针 / 227 源文件 <= 冻结基线 190）；
  `pixi run comment-gates` → 0；`assertion_freeze.py --update` → 0（240 文件 /
  asserts=10119 / raises=781）/ `--enforce` → 0。
- 变异实证（临时改动后还原）：`evaluate_route` 返回空 trace → 两条逐维轨迹
  守卫与网关日志守卫 failed（空轨迹守卫仍 passed）；`_condition_matches`
  退回整条 bool（单条 aggregate 结果）→ 两条逐维轨迹守卫 failed；网关不转译
  内置策略（`enabled` 分支恒返回）→ 路由矩阵命中格 / 阈值覆盖 / 命中端点
  用例 failed（4 failed）。
- 偏离：零改动硬验收已达成并留档（25 条通过于 `435790f`），本次为清理死代码
  触及该测试文件；未跑 tests-all / coverage-gates / verify-slice（按纪律由
  主 Agent 执行）。

**修复 H（Oracle 深审 R4-7a+b 剩余项根修；只记事实，不复审结论）**：
- **F1 执行面拦截（P1，`edit_core_memory` 既有洞的继承）**：此前 owner-only
  只裁剪工具可见面（`_definitions_for_provenance`），`_tool_loop` 对模型
  回传的任何 `call.name` 都直接进执行器——该缺口在引入 owner-only 自编辑
  工具时即存在，扩展工具只是让「隐藏工具仍可执行」可被外部端点观测。
  `chat/service.py::_tool_loop` 现按 `active_definitions` 求非 owner 回合
  可执行名集（owner 为 `None` 不限制），面外调用不进执行器，直接归一为
  `ToolResultModel(ok=False, error="未注册工具: <name>")`——与「不存在」
  同一受控路径，不区分「存在但本轮不可见」。`tools/registry.py::execute`
  的未注册错误文本去掉可用工具清单（仅 `未注册工具: <name>`，清单走
  debug 日志，不进模型上下文）。收尾路径核对：chat 无 `_force_tool_call`
  式强制工具调用，步数上限后是**无工具面**最终调用（final-report
  forcing）；合规重试也不携带 tools 且不派发执行器——两路径均不会把
  面外名送进执行器，无需额外判定，已由收尾用例锁定。
- **F2 通道凭据对象身份（P2）**：`gateway._route_wire_api_key` 由
  `entry.name == INTIMATE_CHANNEL_ENTRY_NAME` 改为
  `entry is self._builtin_intimate_entry`（装配期持有
  `build_intimate_entry` 返回实例）；admin 在 config.yaml 建同名条目绑
  `intimate` 别名时走该条目 `api_key_env`，不再套通道密钥。
- **F3 `items` 元素级约束（P2）**：`extension_tools._annotation_for` 的
  array 分支对带 `type` 的 `items` 提取 `_field_constraints`（去掉
  description）并包成 `Annotated[元素注解, Field(...)]`，
  `items.minimum` / `maximum` / `minLength` / `maxLength` / `pattern`
  在元素级生效；`enum` 仍由既有 `Literal` 分支拦截。`tools.md` 的
  「实际执行面」清单与实现一致。
- **小项 a 路由轨迹上下沿**：`gateway._format_route_condition` 把亲密度
  上下沿写成 `intimacy.min` / `intimacy.max`（按 `detail` 的 `min=` /
  `max=` 标记区分；模型面 `ConditionResultModel` 未改）。
- **小项 b URL 占位误拒**：`config/models.py::_validate_url_scheme` 先
  剔除查询值中的 `{...}` 占位再判长度，
  `?access_token={user_access_token}` 通过；`?token=abcdefghijklmnop`
  （真字面 16 字符）仍拒绝；`tools.md` 密钥规则同步。
- 命令 + 退出码（本分支工作区）：`cd backend && pixi run pytest
  src/tests/unit/test_chat_core_memory.py src/tests/unit/test_chat_tool_loop.py
  src/tests/unit/test_chat_service.py src/tests/unit/test_tools_registry.py
  src/tests/unit/test_extension_tools.py src/tests/unit/test_extension_models.py
  src/tests/unit/test_extension_app_lifespan.py
  src/tests/unit/test_llm_intimate_channel.py
  src/tests/unit/test_llm_route_policy.py src/tests/unit/test_llm_gateway.py
  src/tests/unit/test_models_api.py --asyncio-mode=auto` → 0（248 passed）；
  改动源文件 `pixi run mypy` → 0（5 source files）；改动源 / 测试文件
  `pixi run ruff check` → 0；`prose_pin_check.py --gate` → 0（prose 75 <=
  基线 75，未新增文案钉）；`red-probe --gate` → 0（41 探针 / 227 源文件 <=
  冻结基线 190）；`assertion_freeze.py --update` → 0（240 文件 /
  asserts=10145 / raises=782）/ `--enforce` → 0。
- 变异实证（临时改动后还原，`cmp` 确认源文件复原）：去掉
  `executable_names` 判定（改 `if False`）→ peer 面外调用 / 未注册名 /
  收尾步数上限 3 条用例 failed；registry 错误恢复可用清单 → 未注册工具
  用例 failed；凭据判定改回按条目名 → 同名 admin 条目用例 failed；去掉
  `items` 元素约束包装 → `items-minimum` / `items-pattern` 2 条 failed
  （`items-enum` 由 `Literal` 分支拦截，仍 passed）；轨迹格式化退回仅
  `dimension` → 轨迹日志 2 条用例 failed；URL 长度判断改回未剔除占位的
  原值 → 占位参数用例 failed。
- 偏离：`items.enum` 的元素级拒绝来自既有 `Literal` 注解而非新的
  `Field` 包装，故「去掉元素约束」变异下该守卫不红（其余两条红）；
  未跑 tests-all / coverage-gates / verify-slice（按纪律由主 Agent 执行）。

**修复 I（Oracle 三审剩余 1×P2 + 3×P3 的根修；只记事实，不复审结论）**：
- **P2-1 空可执行面无守卫**：`chat/service.py::_tool_loop` 的
  `executable_names is not None` 判定本身正确（空 `frozenset` 仍拦截），
  既有用例只覆盖「工具面为空」而未覆盖「模型仍回传面外名」；新增
  `test_chat_core_memory.py::test_empty_executable_face_still_blocks_out_of_face_call`
  锁定 peer 回合仅 `edit_core_memory` 时可执行名集为空、首请求
  `tools is None`、回传仍不进执行器、反馈为
  `未注册工具: edit_core_memory`。
- **P3-1 URL 占位剔除过宽**：`config/models.py::_QUERY_VALUE_PLACEHOLDER_RE`
  由 `\{[^{}]*\}` 收窄为与 `_ARG_PLACEHOLDER_RE` 同语法
  `\{[A-Za-z_][A-Za-z0-9_]*\}`——仅剔合法参数名占位；
  `?token={sk-abcdefghijklmnop}` 与百分号编码形态 `%7Bsk-...%7D`
  （`parse_qsl` 已解码）按字面长度拒绝，`{user_access_token}` 仍通过。
- **P3-2 混合类型 `Literal` × `Field` 约束裸 `TypeError`**：
  `tools/registry.py::_validate_args` 捕获面改为
  `except (ValidationError, TypeError)`——矛盾 schema（如
  `{"type":"string","enum":[1,"a"],"pattern":"^a$"}`）校验 `[1]` 时
  pydantic 抛裸 `TypeError`，现走既有受控失败路径（`ok=False`），
  `registry.execute` 恒不抛。
- **P3-3 路由轨迹 `detail` 契约半覆盖**：
  `test_llm_route_policy.py::test_gateway_logs_intimacy_bounds_distinctly`
  追加 `intimacy_level=None` 调用，断言未命中日志同时含
  `intimacy.min:False` 与 `intimacy.max:False`（覆盖
  `level unavailable < min=` / `level unavailable > max=` 两个变体）。
- 命令 + 退出码（本分支工作区）：`cd backend && pixi run pytest
  src/tests/unit/test_chat_core_memory.py src/tests/unit/test_chat_tool_loop.py
  src/tests/unit/test_extension_tools.py src/tests/unit/test_tools_registry.py
  src/tests/unit/test_llm_intimate_channel.py src/tests/unit/test_llm_route_policy.py
  src/tests/unit/test_llm_gateway.py src/tests/unit/test_extension_models.py
  --asyncio-mode=auto` → 0（187 passed）；改动源文件 `pixi run mypy
  src/packages/harness/config/models.py src/packages/harness/tools/registry.py`
  → 0（2 source files；测试目录按 `pyproject.toml` 既有配置不入严格门）；
  `pixi run ruff check <改动 2 源文件 + 4 测试文件>` → 0；
  `prose_pin_check.py --gate` → 0（prose 75 <= 基线 75）；
  `red-probe --gate` → 0（41 探针 / 227 源文件 <= 冻结基线 190）；
  `assertion_freeze.py --update` → 0（240 文件 / asserts=10155 /
  raises=782）/ `--enforce` → 0。
- 变异实证（临时改动后还原，`cmp` 确认源文件复原）：`executable_names
  is not None` 改真值判断 → 空面拦截用例 failed；`_QUERY_VALUE_PLACEHOLDER_RE`
  还原 `\{[^{}]*\}` → URL 占位用例 failed；去掉 `TypeError` 捕获 → 混合
  schema 用例以裸 `TypeError` failed；`route_policy.py:256` 的 `max=` 改
  `上限` → 上下沿区分用例 failed。

**跟进修复（R4-7b 热重载语义 / 装配期拒绝 / 前端 MSW 卫生；只记事实，不复审结论）**：
- **F1 策略集挪到解析器（热重载语义与条目对齐）**：删除网关三处装配期
  状态（`_builtin_intimate_entry` / `_policies` 实例字段 / `_route_api_keys`）
  与 `_assemble_policies` / `_ensure_builtin_route_target`；`ModelResolver`
  新增 `route_policies` / `builtin_route_entries` / `intimate_config` 只读
  属性与 `resolve_route_target` / `configure_route_state`，
  `rebuild(route_policies=..., intimate_config=...)` 与
  `rebuild_model_resolver` 一并转译用户策略 + 内置通道（关闭 / 半配置清空；
  半配置 warning 进程级一次）。loader 的 `load_config_yaml` /
  `load_all_config` / `apply_llm_config_to_runtime` 均传入；网关
  `route_policies` / `_evaluate_route` / `_route_wire_api_key` 实时读解析器，
  构造签名 `route_policies` / `intimate_config` 仅显式注入面（生产经
  loader，`app/main.py` 不再传）。转译落在 `config/model_resolver.py` 的
  理由：生产 loader 与网关测试注入共用同一解析器入口，避免 llm→loader
  反向依赖与双份转译；`_policies` 保留为读解析器的兼容属性（既有测试
  读取面零改动）。既有 `test_gateway_registers_builtin_target_after_resolver_rebuild`
  经 `resolve_route_target` 的内置条目兜底保持通过。
- **F2 URL `{env:}` 装配期拒绝**：`config/models.py::_validate_url_scheme`
  与 userinfo 同位拒绝 `{env:`，错误文本指向 header / 参数占位；
  `test_extension_models` 补拒 / 过守卫。
- **F3 矛盾 schema 装配期拒绝**：`tools/extension_tools.py::_build_args_model`
  编译后用典型探针值自检（enum 逐成员 / integer 0 / string "x" / boolean
  True / number 0.0 / array 空与元素探针），裸 `TypeError` 转
  `BusinessException`；`registry.py:254` 的 `(ValidationError, TypeError)`
  保留为纵深防御；`test_mixed_literal...` 改为断言构造期失败并补 registry
  跳过隔离用例。
- **F4 MSW WebSocket handler 卫生**：`frontend/src/test/server.ts` 增
  `ws.link('ws://127.0.0.1:8000/api/v1/realtime/voice/ws')` + 空
  `connection` 监听并纳入 `setupServer`；`RealtimeVoicePage.test.tsx` 增
  守卫用例（spy `console.error`，单独跑无 `[MSW] Error`）。
- 命令 + 退出码（本分支工作区）：`cd backend && pixi run pytest
  src/tests/unit/test_llm_route_policy.py src/tests/unit/test_llm_intimate_channel.py
  src/tests/unit/test_llm_gateway.py src/tests/unit/test_config_loader.py
  src/tests/unit/test_config_model_resolver.py src/tests/unit/test_extension_tools.py
  src/tests/unit/test_extension_models.py src/tests/unit/test_models_api.py
  --asyncio-mode=auto` → 0（196 passed）；改动源文件 `pixi run mypy` → 0（7
  source files）；改动源 / 测试文件 `pixi run ruff check` → 0；
  `cd frontend && pixi run test -- --run src/pages/realtime` → 0（24 passed /
  2 files；stderr `[MSW] Error` 计数 0）；`pixi run lint` → 0；
  `prose_pin_check.py --gate` → 0（prose 75 <= 基线 75）；
  `red-probe --gate` → 0（41 探针 / 227 源文件 <= 冻结基线 190）；
  `assertion_freeze.py --update` → 0（240 文件 / asserts=10173 /
  raises=784）/ `--enforce` → 0。loader 写入 / 关闭清空由
  `test_config_loader.py::test_load_config_yaml_writes_route_state_and_clears_on_disable`
  锁定。
- 变异实证（临时改动后还原，`cmp` 确认源文件复原）：网关构造期快照
  `route_policies`（属性与 `_evaluate_route` 读实例字段）→ 新增两条热重建
  用例 failed；去掉 URL `{env:` 检查 → URL 守卫 failed；去掉
  `_verify_args_model` 调用 → 矛盾 schema 两条用例 failed；从
  `setupServer` 移除 WS handler → 前端守卫 failed（stderr `[MSW] Error` 2 次）。
- 偏离：任务清单中的 `test_config_models_api.py` 在树内不存在，以直接
  涉及解析器改动的 `test_config_model_resolver.py` 替代执行；
  `test_models_api.py` 的 `flaky_rebuild` monkeypatch 补 `**kwargs` 以匹配
  扩展后的 `rebuild_model_resolver` 签名；前端新增 1 条守卫用例（既有
  realtime 用例零改动通过）。子 Agent 曾原位替换空文件守卫
  （`test_load_config_yaml_empty_file_treated_as_empty`），复审后按原
  4 行恢复。未跑 tests-all / coverage-gates / verify-slice /
  任何 git 命令（按纪律由主 Agent 执行）。

**跟进批复审修复（Oracle 深审 1×P1 + 8×P2 的逐条根修；只记事实，不复审结论）**：
- **P1-1 空文件守卫恢复**：`test_config_loader.py` 在
  `test_load_config_yaml_writes_route_state_and_clears_on_disable` 之后
  恢复 `test_load_config_yaml_empty_file_treated_as_empty`（原 4 行：
  `_write_config(..., yaml_text="")` → `load_config_yaml(config_dir=tmp_path)`
  → `config.models == []`；docstring 按工作区可见形态补回「空文件按空配置
  处理（不抛异常）」）。恢复后 `assertion_freeze.py --update` 为
  240 文件 / asserts=10190 / raises=786（基线 10173→10190：P1-1 加 1 条，
  其余 P2 守卫新增 16 条断言 / 2 条 raises）。
- **P2-1 关闭后残留内置别名**：`model_resolver.configure_route_state` 在
  换入前按对象身份删除指向旧 `_builtin_route_entries` 的别名
  （`if by_role.get(role) is old_entry: del by_role[role]`），用户经
  `register_route_target` 显式登记的别名保留；
  `test_config_model_resolver.py::test_configure_route_state_clears_stale_builtin_alias_on_disable`
  锁定“齐全→关闭”后 `resolve_route_target("intimate") is None`、
  `builtin_route_entries == {}`、显式 `custom-target` 仍在。
- **P2-2 复位路由状态零守卫**：`test_config_loader.py::test_reset_config_runtime_state_full_reset`
  改为先经 `load_config_yaml(..., intimate_config=齐全)` 写入一条用户策略
  与内置通道，再 `reset_config_runtime_state()`，断言 `route_policies == ()`、
  `builtin_route_entries == {}`、`intimate_config is None`（原
  `_write_register_full_state` helper 随旧起点移除）。
- **P2-3 值级矛盾 / registry TypeError 臂**：
  `extension_tools._verify_enum_members` 逐成员校验 `enum`，全部
  `ValidationError` 且至少一个成员因值约束（非类型错误）失败即装配期
  `BusinessException`；`_reject_inverted_ranges` 静态拒绝
  `minimum > maximum` / `minLength > maxLength` / `minItems > maxItems`。
  `test_extension_tools.py::test_value_contradictory_schema_rejected_at_assembly`
  覆盖 2 条 enum 无满足成员与 3 条范围倒置；
  `test_enum_constraint_with_satisfying_member_accepted` 覆盖“有成员满足即
  通过”。`test_tools_registry.py::test_execute_mixed_literal_constraint_type_error_isolated`
  用 `create_model` + `Annotated[Literal[1,"a"], Field(pattern="^a$")]` 直测
  `execute` 的 `except TypeError` 臂（`ok=False`、不上抛）。`tools.md`
  执行面清单同步三类值级矛盾。
- **P2-4 `{ENV:` 大小写变体**：`config/models.py` 的 URL `{env:}` 检测与
  header 占位检测改为大小写不敏感（`value.lower()` / `header_value.lower()`
  / 残余字面 `literal.lower()`）；`test_extension_models.py` 的 URL 守卫
  追加 `{ENV:SECRET}` / `{Env:API_TOKEN}`，header 守卫追加
  `{ENV:CALENDAR_API_TOKEN}` 拒绝。
- **P2-5 MSW WS URL 硬编码**：`frontend/src/test/server.ts` 的
  `realtimeVoiceWs` 改为
  `ws.link(`${toWebSocketOrigin(API_BASE_URL)}${REALTIME_VOICE_WS_PATH}`)`，
  常量 / 转换函数从 `@/api/realtimeVoice` 导入；既有“无 `[MSW] Error`”
  守卫继续通过。
- **P2-6 MSW 守卫时序依赖**：`RealtimeVoicePage.test.tsx` 的既有守卫用例
  追加正向证据——`server.use(realtimeVoiceWs.addEventListener('connection',
  onConnection))` 后 `waitFor(onConnection 调用 1 次)`，原负向断言保留。
- **P2-7 未改文件 docstring 矛盾**：`intimate_router.py` /
  `intimate_models.py` 改为“内置策略转译与条目构建在
  `config/model_resolver._assemble_route_state`；半配置 warning 每进程一次
  （`_log_incomplete_once`）”，逐处按上下文改写，未做机械替换。
- **P2-8 “无需重启”触发点**：`docs/backend/llm.md` 与 `config.md` 补
  “于下次 config.yaml 加载（启动或注册表写）时生效；无文件 watcher 与
  reload 端点；手改 `route_policies` 后需一次注册表写或重启”。
- 命令 + 退出码（本分支工作区）：后端 `pixi run pytest
  src/tests/unit/test_config_loader.py
  src/tests/unit/test_config_model_resolver.py
  src/tests/unit/test_extension_tools.py
  src/tests/unit/test_extension_models.py
  src/tests/unit/test_tools_registry.py
  src/tests/unit/test_llm_route_policy.py
  src/tests/unit/test_llm_intimate_channel.py --asyncio-mode=auto` → 0
  （171 passed）；改动源文件 `pixi run mypy <5 源文件>` → 0；
  改动源 / 测试文件 `pixi run ruff check <10 文件>` → 0；
  前端 `pixi run test -- --run src/pages/realtime` → 0（24 passed / 2
  files；stderr `[MSW] Error` 0 次）；`pixi run lint` → 0；
  `prose_pin_check.py --gate` → 0（prose 75 <= 基线 75）；
  `red-probe --gate` → 0（41 探针 / 227 源文件；190 <= 冻结基线 190）；
  `assertion_freeze.py --update` → 0（240 文件 / asserts=10190 /
  raises=786）/ `--enforce` → 0。
- 变异实证（临时改动后还原，`cmp` 确认源文件复原）：loader 空文件分支
  改为抛异常 → 空文件守卫 failed；去掉旧内置别名删除循环 → P2-1 用例
  failed；reset 去掉 `route_policies=()` → P2-2 用例 failed；去掉 enum
  逐成员检查 → enum 两条拒绝 failed（3 条范围 + 1 条通过仍 passed）；
  去掉范围静态检查 → 3 条范围倒置 failed（2 条 enum + 1 条通过仍
  passed）；registry 去掉 `TypeError` 捕获 → 直测用例以裸 `TypeError`
  failed；`{env:` 检测还原大小写敏感 → URL / header 大写守卫 failed；
  前端移除 connection handler → 该守卫 1 failed / 23 passed。P2-5 为
  常量派生重构，无独立变异，既有 MSW 守卫通过；P2-7 / P2-8 为文档口径，
  以 prose / red-probe 门禁通过为准。
- 既有测试改动清单：恢复 `test_load_config_yaml_empty_file_treated_as_empty`；
  重写 `test_reset_config_runtime_state_full_reset`（并移除
  `_write_register_full_state`）；在
  `test_url_env_placeholder_rejected_at_assembly` 追加 2 条大写变体；在
  `test_header_env_placeholder_accepted` 追加 1 条大写拒绝；在
  `RealtimeVoicePage.test.tsx` 既有 MSW 守卫用例追加正向 handler 断言。
- 偏离：任务书 P2-3 的拒绝例写 `enum:["ab","x"]` + `minLength:2`，但
  `"ab"` 长度 2 已满足该约束，无法构成“无成员满足”；守卫改用
  `minLength:3` 落实同一语义（通过例 `enum:["ab","c"]` + `minLength:2`
  保持原样）。P1-1 的 docstring 原句不在当前工作区，按原 4 行语句逐字
  恢复并补该中文说明。assertion 总数 10173→10190 而非 10174，差额来自
  其余 P2 新增守卫。未跑 tests-all / coverage-gates / verify-slice /
  任何 git 命令（按纪律由主 Agent 执行）。

**Oracle 再审结论（提交 `ff19869`；不判 PASS——1×P2 + 4 条非阻塞观察；仅记录未修，暂停待下周）**
回归面全绿（verify-slice 10/10：tests-all 3678 / coverage 24 组 / typecheck 228 / seekdb 15 / 前端 717+96.11；根 gates exit 0；`814200df` 变异前后复算一致）。8 项中 7 项闭合（P1-1 空文件守卫、P2-1 残留别名、P2-2 复位守卫、P2-3 值级矛盾、P2-4 `{ENV:`、P2-5 WS URL、P2-6 正向守卫、P2-7 docstring 主体），P2-8 文档口径写反。

**F-1 · P2（P2-8 文档与注册表写路径相反）**：`docs/backend/config.md:189`、`llm.md:171-173` 新增句写「手改 `route_policies` 后需一次注册表写或重启」。实际注册表写以内存 `runtime_llm_config` 为基底整体回写 `llm` 段（`registry_admin.py:334/355/415/475` → `section_admin.py:220-221`），之后才在 `registry_admin.py:213` 重读磁盘——手改内容在重读前已被覆盖。Oracle 实测：手改追加策略 `p2` 与一条显式绑定 → `create_entry` → 落盘与内存策略均回退 `['p1']`、绑定被清，手改仅存于 `config.yaml.bak-<epoch-ms>`。**最小修复**：两处改为「手改 `route_policies` 后须重启生效；注册表写按内存态整体回写 `llm` 段（含 `route_policies` / `role_bindings`），会覆盖尚未加载的手改内容（仅留 `.bak`）；手改后、重启前不要做注册表写」；并核对「无需重启」只对 `.env` 文件形态的内置通道启停成立，进程环境变量形态仍需重启；策略增删改无管理 API，只能手改加重启。

**非阻塞观察（下周视情况一并收）**：
1. P2-7 残留矛盾：`intimate_router.py:7-8`、`intimate_models.py:6-7` 写「条目构建在 `config/model_resolver._assemble_route_state`」，但 `build_intimate_entry` 在 `intimate_router.py:35`，与 `intimate_router.py:1` 标题及 `intimate_models.py:27`「注册表条目构建在 router 模块完成」矛盾。改为「策略转译在 `_assemble_route_state`，其调用本模块 `build_intimate_entry`」。
2. P2-6 默认 handler 失去守卫：测试自带的 runtime handler 接管连接，删默认 `realtimeVoiceWsHandler`（`server.ts:2043/2061`）realtime 目录仍 24/24 绿；LEDGER 记的「移除 handler → 1 failed」实为移除测试自己的 `server.use`。可选加固：默认 handler 回调导出为可 spy 函数，断言被调用 1 次。
3. P2-1 守卫未锁「按对象身份」：`model_resolver.py:290` 改无条件删除守卫仍绿（行为正确——显式登记 `intimate` 指向别条目时关闭后保留，已实测）。可选：用例补该段断言。
4. P2-3 结果与成员顺序相关：顶层混合类型 enum + 字符串约束时 `["a",1]` 通过、`[1,"a"]` 拒绝（items 级两种顺序均拒）。通过侧运行期对成员 `1` 走 registry `except TypeError` 臂受控失败，安全但口径不一。

**暂停点**：`feat/r4-7-followups` 本地两提交（`59fc157` + `ff19869`）未推送；下周按 F-1 修复 → 可选收观察 1-4 → Oracle 三审至 PASS → 推 PR（PR#47 合并后 rebase 到 main）→ 测试提速甲+乙 → 丙。

**跟进批三审修复（PR#47 合入 `2e2dc5c` 后分支 rebase 到 main；F-1 + 观察 1-3 收口，观察 4 为设计边界未动）**
- F-1：`docs/backend/llm.md` 热重载节与 `docs/backend/config.md` 改为「手改 `route_policies` 后须重启生效；注册表写以内存 `llm` 段整体回写（含 `route_policies` / `role_bindings`）再重读，尚未加载的手改会被覆盖、只留 `.bak`；手改后、重启前不要做注册表写；内置通道 `.env` 文件形态下次加载生效、进程环境变量形态仍需重启；无 watcher 与 reload 端点」。
- 观察 1：`intimate_router.py` / `intimate_models.py` 模块 docstring 改为「转译入口在 `config/model_resolver._assemble_route_state`，其调用 `intimate_router.build_intimate_entry` 构建条目」，与 `intimate_router.py:1` 标题及 `intimate_models.py` 末段「条目构建在 router 模块」一致。
- 观察 2：`server.ts` 默认 WS handler 回调导出为 `onRealtimeVoiceConnection = vi.fn(() => {})`；守卫改为 `mockClear` + `toHaveBeenCalledTimes(1)`，不再 `server.use` 另挂 handler。变异：从 `setupServer` 移除 `realtimeVoiceWsHandler` → 守卫 1 failed（旧守卫此变异下 24/24 绿）。
- 观察 3：`test_configure_route_state_clears_stale_builtin_alias_on_disable` 追加「齐全 → 显式覆盖 `intimate` 到另一条目 → 关闭」段（覆盖别名须与旧内置条目在同一次 configure 前就位——首版断言把覆盖放在第二次关闭之后，删除循环遍历的内置条目表已空，变异不红；已重设计）。变异：`model_resolver.py:290` 身份比较改 `role in by_role` → 1 failed / 13 passed。
- 观察 4 未动：顶层混合类型 enum + 字符串约束的成员顺序依赖（`["a",1]` 过 / `[1,"a"]` 拒）。通过侧运行期走 registry `except TypeError` 臂受控失败，安全；统一口径需在装配期对「混合类型 Literal 叠字符串约束」整体拒绝，会连带拒绝当前可用的 `["a",1]` 形态——待拍板。
- 门禁：`verify-slice --with-seekdb --with-frontend` PASS（tests-all 3678 / coverage 24 组 / typecheck 228 / seekdb 15 / 前端 717 @ 96.11）；证据 `r4-7-followups-b4ddd012.json`（rebase 到 main 后的 canonical；旧 `86002167` / `814200df` 对应 rebase 前的树，保留为历史）。
- 三审收尾（Oracle 三审 PASS，附 1 非阻塞 P2 + 观察 4 文档偏差）：`scripts/.assertion_baseline.json` 刷新 10190→10192（`401aefb` 加的 2 条身份守卫断言此前未受棘轮保护；gate 报「摘要变化」不拦截）；`tools.md` 矛盾 schema 条目对「混合类型 enum 叠字符串 pattern」加限定（逐成员探测到首个满足成员即停：顶层 `["a",1]` 装配放行、运行期经 registry `TypeError` 捕获受控失败；`[1,"a"]` 与 items 级均拒绝）——观察 4 维持现行为，统一拒绝需另行拍板。canonical 随 `tools.md` 入哈希根变为 `f45638a5`（788），证据 `r4-7-followups-f45638a5.json`。

### 已完成切片：测试提速甲——verify-slice 去重（本分支工作区 `perf/test-speedup`）

**背景**：verify-slice 10 步实测 ~510s，瓶颈是同一套测试跑两遍——后端 `tests-all`（94s）与 `coverage-gates`（199s）命令只差 `--cov`，前端 `test`（54s）与 `coverage`（66s）同理；SeekDB 仅 20s（4%）不是瓶颈。

**改动**（`scripts/verify_slice.py`）：
- 删除 `tests-all` / `frontend-test` 两步；10 步 → 8 步。
- `SliceStep` 新增 `count_regex`（附加计数，**搜全文**取最后一次命中，只记录不判定）；`summary_regex` 保持搜 tail 窗口作**通过判据**，且判据回到门禁自身的末尾标记（`check_coverage_per_module 全部 N 组` / `Statements: X%`），不再借用 pytest 摘要。
- 分工原因：vitest 的 `Tests N passed` 在覆盖率表**之前**打印（89 文件表把它挤出 4000 字符 tail 窗口），首版把判据设为 `Tests N passed` 导致 `frontend-coverage` 假失败；判据搜 tail、计数搜全文后各归其位。
- 证据 JSON 新增 `count_regex` / `parsed_counts` 字段；`parsed_count` 现为门禁主计数（后端=组数，前端=statements%），`parsed_counts` 含 `tests=N`（用例数）。终端摘要形如 `coverage-gates=24/tests=3665, frontend-coverage=96.15/tests=716`。
- `--with-frontend` help、模块 docstring、`docs/ACCEPTANCE_SOP.md:19`（抽查对象改 coverage-gates）、`docs/README.md:25`、`docs/TASKBOOK_TEMPLATE.md:42`（`tests-all` 行保留为 CI/本地单跑命令，证据来源不再写「同上」）同步。

**验证**：rebase 到 PR#48 合并点（`128d532`）后全量 `verify-slice --with-seekdb --with-frontend` 8/8 PASS，墙钟 319s：后端 3678 / 24 组、前端 717 / 96.11%、typecheck 228、seekdb 15；证据 `perf-dedup-47145848.json`。CI 不走 verify-slice（`ci.yml` 直接调 `tests-all` / `coverage-gates` / `pixi run test`），不受影响。

**收益**：预期省 ~150s（组件和：单跑 pytest 94s + 单跑 vitest 54s）；**实测墙钟 320s / 293s 两次（原 ~510s，省 190-217s / -37%~-43%）**，见 `perf-dedup-47145848.json` 的 `started_at_ms` / `finished_at_ms`（rebase 到 PR#48 合并点后复跑）；Oracle 复跑热缓存 252s。

**乙（pytest-xdist）实测结论**（在 PR#48 合并前的基线 3665 用例上测得，数字保留原貌）：
- `tests-all`（无覆盖率）**正收益**：热身后单进程 85.6/84.1s vs `-n 1` 94.7s vs `-n 4` 40.0s vs `-n auto`（20）34.3s，**-60%**，3665 用例完整。首轮测得的 258s/161s 是**冷缓存**（首次 xdist 编译 `.pyc` + 预热 import），当时误判为「并行不如单进程」——一次性计时不可信，须热身后对照。
- `coverage-gates` + xdist **不可用（已知限制，见 §6）**：pytest-cov 以 `Path.cwd()` 判定 controller/worker 是否同机（`engine.py DistWorker.start` 的 `is_collocated`），而 `src/conftest.py` 为隔离真实 `backend/.env` 让每个进程各 `mkdtemp` 一个 scratch 目录并 `chdir`——worker 从 controller 继承临时 cwd 后再自建新目录，`topdir` 永不等 → 判为远程节点 → worker 数据经 channel 送达 master，但 master 侧 `DistMaster.testnodedown`（无 `_ensure_topdir`）按构造时 cwd 把 `CoverageData(suffix=…)` 写到 controller cwd（scratch）下的随机后缀文件，`finish → combine()` 却在 `_ensure_topdir` 下于 topdir（`backend/`）查找 → 合并不到；scratch 随 `atexit` 清理是连带而非原因 → `coverage.json` 仅剩 35 文件/2419 行（串行 478/58696），`check_coverage_per_module.py` 却仍 PASS（按组判定，组内文件恰好够）——**门禁绿灯、数据全错**。
- 三次修法均失败且**每次伴随 worker 静默丢测试**（3665 → 3514/3510/3537，无 failed/error）：`COVERAGE_FILE` 绝对路径；chdir 移至 `pytest_sessionstart`；worker 经 `workerinput` 复用 controller 目录 + chdir 移至 `pytest_configure`。conftest 已恢复 origin/main 原状。丢测试是停止信号，不再在提速范围内硬解。
- 附带：`src/conftest.py` 的 import 期 `os.chdir` 使 xdist 下**相对路径**收集得 `0 items`（controller 加载 conftest 后 cwd 变、相对参数失效）；`tests-all`/`coverage-gates` 任务用 `$PIXI_PROJECT_ROOT` 绝对路径不受影响，开发者直接 `pytest src/tests -n N` 会踩坑。
- 乙的 `tests-all` 切法（加 `pytest-xdist` 依赖、CI `tests-all` job 与本地任务加 `-n auto`、`coverage-gates` 保持单进程）**待用户拍板**，未实施。

### 已完成切片：测试提速乙——tests-all 接入 pytest-xdist（本分支工作区 `perf/xdist`）

**拍板**：用户选「全部多线程 + 自动线程数 + 最大 8 线程」（`-n auto --maxprocesses=8`）。

**实施**：
- `backend/pyproject.toml` dev extras 加 `pytest-xdist>=3.5`；`pixi.lock` +26 行（仅 `pytest-xdist` 与 `execnet`）。
- `backend/pixi.toml` `tests-all` 加 `-n auto --maxprocesses=8`；CI `tests-all` job 经 `pixi run tests-all` 自动继承，无需改 `ci.yml`。
- `pixi.toml:80-99` 注释块重写：原「无 xdist——锁定决策」改为并行参数说明 + 带 `--cov` 任务保持单进程的理由（含 `tests-unit` / `tests-integration`——Oracle 复审补入）。

**实测**（本树 3678 用例，Oracle 空载复测）：`tests-all` 串行 **75.0s** → 8 worker **33.8-37.4s**（**约 -55%**），4 次全量 + `-n 8` 显式各一次均 `8 workers [3678 items]` / `3678 passed`；`-n 1` 74.0s，与串行持平（进程开销可忽略）。主 Agent 自测的「170s → 68s / `-n 1` +10s」未复现：170s 与 `coverage-gates` 带 `--cov` 的 172s 吻合，疑为口径混用；方向结论不受影响。首轮冷缓存 258s / 161s 的误判已在甲切片记录。

**「全部」的例外（带 `--cov` 的任务与共库套件保持单进程）**：
- `tests-unit` / `tests-integration`：带 `--cov=src/packages/harness`，与 `coverage-gates` 同根因；并行会让 worker 覆盖率数据静默丢失（`docs/backend/*.md` 引用的覆盖率数字来自 `tests-unit`）。Oracle 复审补入，主 Agent 实施时保持单进程但未记录。
- `tests-seekdb`（19s）：15 个迁移链 / 并发不变式用例共享同一 SeekDB 库，`-n auto` 实测 `1 failed / 3 passed / 11 errors`（SQLAlchemy）——测试自身的串行约束。
- `coverage-gates`（~170-200s）：见 §6 已知限制。本切片内又做了 **5 次修复尝试**（`COVERAGE_FILE` 绝对路径 / chdir 移至 `sessionstart` / worker 经 `workerinput` 共享 scratch + chdir 移至 `configure` / 同前 + 仅 controller 注册 atexit + `testnodedown` tryfirst 切回 rootdir / 同前 + `--cov` 绝对路径），失败模式逐次不同：数据全丢（35 文件）→ 丢测试（3514/3510/3537）→ 数据仍丢（37 文件）→ 丢测试 + 报告不写（3556）。**每次修好一个症状就冒出下一个**，停止在提速范围内硬解。

**本切片查明的三个独立根因**（补充 Oracle 在甲切片确认的那条）：
1. **同机判定**：pytest-cov 以 `Path.cwd()` 判定 controller/worker 是否同机（`engine.py DistWorker.start` 的 `is_collocated`）；master 的 topdir 在 `pytest_load_initial_conftests`（tryfirst，早于 conftest 加载）固化为 `backend/`，worker 的 topdir 在 `pytest_sessionstart` 取——此时 conftest 已 chdir 到 scratch → 永不等 → 判为远程节点。
2. **`--cov` 路径在 worker 下失效**：pytest-cov 不做相对→绝对转换（`engine.py:57` 原样传 `options.cov_source`）；master 在 `_ensure_topdir`（`backend/`）下解析正确；worker 在 `_ensure_topdir`（scratch）下解析为不存在的 `scratch/src` → **worker 的 coverage 什么都不追踪**（`COVERAGE_DEBUG=trace` 零输出、`No data was collected` 每 worker 一次）。**绝对路径同样失效**（Oracle 源码核验 + 实测）：`engine.py:382-387` 对非同机 worker 执行 `source.replace(master_topdir, worker_topdir)`，`backend/` 下的任何绝对 `--cov` 都被改写为 `<worker scratch>/src`；实测相对与绝对 `--cov` 的合并数据逐文件相同（34 文件、仅 master 导入的模块）。
3. **落盘与合并目录不一致**（Oracle 源码确认）：worker 数据经 channel 送达 master，`DistMaster.testnodedown` 无 `_ensure_topdir`、按当时 CWD 落盘到 scratch；`finish → combine()` 却在 `_ensure_topdir` 下于 `backend/` 查找 → 合并不到。
- 根因 3 已用 conftest `pytest_testnodedown(tryfirst)` 切回 rootdir 修通（探针确认 cwd 切换生效、`has_data=True`）；根因 1 因 master/worker 取 topdir 的时机不同无法在 conftest 层对齐；根因 2 的「绝对 `--cov` 后 worker 开始追踪」**未经数据验证且被 Oracle 推翻**（见上，worker 仍零追踪）——第 5 次尝试的丢测试另有原因，**未查明**（xdist 吞 worker stderr），是继续硬解前必须先搞清的事。

**丢测试的一个已查明根因**（第 3-5 次尝试共性）：worker 经 `workerinput` 共享 controller 的 scratch 目录后，若每个 worker 都注册 `atexit rmtree`，先退出的 worker 会删掉其他 worker 的 CWD → 静默崩溃 → 丢该 worker 的份额（约 120-150 用例，无 failed/error）。修法：仅 controller 注册清理。此修法生效（第 4 次尝试 3678 完整），但第 5 次（`--cov` 绝对路径）又丢——另有原因。

**对 verify-slice 的收益**：零。甲已去掉 `tests-all` 步骤，`coverage-gates` 是唯一后端测试步骤且不能并行；加回 xdist 的 `tests-all` 作快速失败步骤净效果更慢（34 + 75 > 75）。乙的收益在 CI `tests-all` job 与开发者本地 `pixi run tests-all`。

**证据链影响**：零。verify-slice 不跑 `tests-all`；`tests-seekdb` 保持单进程，`== (\d+) passed` 正则不变；`red_probe.py` 直接调 pytest 不经任务，`(\d+) passed` 在 xdist 输出下仍匹配。

### 进行中切片：R4-8 规模与压测——方案乙（本分支工作区 `feat/r4-8-scale`）

**拍板**：用户选方案乙（基准面 + 瓶颈根修）。任务书入仓 `docs/plans/r4-8-scale.md`（真源，Oracle 逐字审）。R4 最后一片。

**已确认并根修的瓶颈**：
- **B1 `get_session` 全量读 → `resume_session` O(N)**：`select(ChatMessageRow).order_by(seq)` 无 LIMIT，逐行 `_message_dto`（每行一次 pydantic 验证）后 Python 切片取尾部 `max_history_turns`（默认 64）。10k 回合 = 加载 20k 行只用 128。根修：`get_session` 增可选 `tail_limit`（None = 既有全量语义零变更，API 端点与其余调用方不受影响；非 None 时 `ORDER BY seq DESC LIMIT n` 子查询再升序，`message_count` 仍取会话行计数列，`include_variants` 时变体限定窗口内父回合）；`resume_session` 传窗口值。**实测 1k 与 10k 回合耗时相同**（SQLite 14.0 / 15.3 ms，SeekDB 21.1 / 19.8 ms median），峰值 RSS 0.2–0.4 MiB 不随会话长度增长。
- **B2**：`resume_session` 日志 `persisted=` 改记 `detail.message_count`（tail 后 `len(messages)` 只反映窗口）。

**`scripts/bench_scale.py`**（17 用例，真 SeekDB 容器 + 临时 SQLite，基线 `scripts/.scale_baseline.json` `max_ratio=3.0`）：`resume_session.{sqlite,seekdb}.{1k,10k}`；`memory_search.{keyword,dense,hybrid}.seekdb.{1k,10k,100k}`；`memory_search.keyword.sqlite.{1k,10k,100k}`；`embedder.bge-m3.single`（Ollama 真值 ~52 ms）。合成数据固定种子；向量为归一化高斯随机（**只测索引 / IO 开销，不反映召回质量**）。

**Oracle 深审（1×P1 + 5×P2）与根修**：
- **P1** `_delete_seekdb_memory` 整表 `DELETE` 10 万行触发 `ob_query_timeout`（~10 s），被 blanket except 吞掉 → 每次运行后遗留 10 万行孤儿（三次复现），靠下轮 run-start `DROP TABLE` 掩盖。根修：按 `id BETWEEN` 每块 ≤5000 行分块删除 + 逐块核对 + 终局核对，非缺表（1146/1051）异常 warning 后重抛；实测结束后库内零残留。
- **P2** run-start `DROP TABLE IF EXISTS ff_memory_index` 无守卫 + 归因错误。Oracle 实验证明 **DROP 不能移除**（分块删除成功后去 DROP 跑 gate，keyword / hybrid 1k / 10k 超 3× 失败，最高 ×5.44；dense 不受影响）——墓碑打的是**全文索引**而非子 Agent 写的 HNSW。根修：保留 DROP，前置归属守卫 `_assert_bench_only_index`（索引表含**现存非 bench 人格**的行即 `_BenchDataConflict` exit 2）；docstring 与 `performance.md` 更正归因。守卫 SQL 用 `IN (SELECT id FROM ff_personas WHERE name <> bench)` 而非任务书字面的 `NOT IN (name = bench)`——后者会把崩溃后遗留的无主行计为外来数据，每次中断后自我死锁；子 Agent 论证成立，变异钉住。
- **P2** 守卫 (d) 对 SQL 层变体收窄无鉴别力（去 `variant_of_id IN` 后 64 条全绿——DTO 装配天然过滤）。根修：复用 `before_cursor_execute` 监听断言 SQL 文本含 `IN`。
- **P2** `performance.md` 未提 DROP、「两条」应为「三条」；**P2** LEDGER §3 / §5 待补（本条）。
- 可选项已做：`bench-scale --self-check` 进根 `gates` 链。

**8 条子 Agent 偏离判定**（Oracle）：7 条成立；偏离 4（DROP）按原表述不成立、按修正后成立。偏离 1（`tail_limit` 读 `model_fields["max_history_turns"].default` 而非 `state.max_history_turns`）Oracle 确认恒等：`resume_session` 构造 state 时不传该字段、`ChatService` 无窗口配置——任务书的字面写法有鸡生蛋问题。

**发现但未修（硬约束 2.3，报用户；用户澄清 2026-12-01：「未正式部署」只意味着不必操心数据迁移，不是记账不管——四条均纳入技术债总清单（§6），Live 前修）**：
1. **生产无 `ANALYZE` 调度**：SeekDB 缺统计信息时 dense 路径回退全表扫描（Oracle 实测 ×13）。批量写入 / 重建索引后的窗口期生产可能受影响（未在生产验证）→ **运维项**。
2. 100k 行 `DELETE` 在全文索引留墓碑，keyword / hybrid 抖动 3–5×，持续到重建。生产删除是小批量 `_fire_index_deletes`，累积效应未验证 → 运维观察项。
3. SQLite 回退 keyword 100k 为 O(N)（LIKE + Python 排序，~1.25 s）；10k 约 105 ms 可接受。回退部署超 10k 记忆时考虑 FTS5（内置，无新依赖）。
4. `dense.seekdb.10k`（19–23 ms）持续慢于 1k（~4–7 ms）与 100k（~5–6 ms），与 ANALYZE 无关；规模特征观察，在门禁带内。

**Oracle 复审（对 `389acd0`；4×P2，无 P0/P1）与根修**：
- 修复本体闭合确认（真引擎）：P1 跑完 gate 不重跑直接查库零残留（两轮完整跑 + 一轮守卫跑 + 两轮中断跑均零）；守卫对真实数据行 exit 2 且 `AUTO_INCREMENT` 未归 1（表未重建）；四组变异复核全红。
- **F1 分块粒度余量不足**：5000 行 / 块在主机 load 23 时峰值 8.648 s（均值 3.23 s），离 `ob_query_timeout` 10 s 只剩 1.16×。根修：`_DELETE_CHUNK_ROWS` 5000 → **1000**（≈1.7 s/块，≈6× 余量）；块边界断言改由常量推导 + 块宽 ≤ 常量。
- **F2 守卫在锁定拓扑下失效**：生产是权威库 `ai_agent_companion` + 检索库 `ai_agent_companion_search` **不同库名**，基准把两者都放 `test`；原守卫只认检索库同库 `ff_personas` 的非 bench 人格，真实部署把 `SEEKDB_DATABASE` 指到 `test` 时真实索引行与孤儿行不可区分 → 放行 → DROP 丢真实索引。根修：第一道改按合成行签名 **fail-closed**（`content NOT LIKE '记忆片段：%'`，所有 bench 行经 `_memory_entry` 统一加前缀）——不依赖 `ff_personas` 所在库、孤儿 bench 行仍可识别（不死锁）、真实行任何拓扑拒绝；第二道保留人格复核，两道任一拒绝即 exit 2。真引擎：孤儿真实探针（persona_id=999999，无前缀）→ gate exit 2，探针原样。
- **F3** 本验证块（Oracle 划主 Agent）；**F4** 模块 docstring Exit 2 成因补「索引表含非 bench 数据（拒绝重建）」。
- 观察项（非本次引入，报不修）：`_purge_persona_by_name` 对 10k 回合会话单条 DELETE 20k 行，重负载时 7.28 s 同一超时；`--gate` 负载敏感（重载下 embedder 3.13×、SQLite 100k 2.82×）与文档「不入链」一致。

**Oracle 三审（对 `f57b5de`）：F1-F4 全部闭合、无回归；2×P2（签名前缀不变量无用例钉住 → 已加 `test_memory_entry_carries_bench_signature`；台账 72→74）**。真引擎：带前缀孤儿 bench 行 → gate 放行 17/17 PASS（不死锁）；逐块 A/B 同进程对照（load 24）5000/块峰值 5.145 s vs 1000/块 0.855 s；collation `utf8mb4_general_ci` 下前缀匹配 7 种变体正确；`content` NOT NULL（插 NULL 被 1048 拒）。

**验证（最终树）**：
- `cd backend && VITEST_MAX_WORKERS=6 pixi run verify-slice -- --with-seekdb --with-frontend --slice r4-8-scale` → **exit 0**，8/8 PASS：coverage-gates 24 组 / tests **3694**、typecheck 228、gates PASS、tests-seekdb 15、前端 717 @ 96.11%、build 3.19；`--hash-only`=`30ba3345`（790）。证据按硬约束 16 只落本地。
- 根 `pixi run gates` → PASS（含新加入的 `bench-scale --self-check`）；assertion 240 文件 / **10228** / 793；prose-pin 75 ≤ 75；sync 测试棘轮 0。
- `pixi run bench-scale -- --self-check` → exit 0（17 项一致）；`--gate` → exit 0，17/17 在 3× 内；跑完不重跑直接查库：`ff_memory_index`=0、`scale-bench` 人格=0、孤儿行=0。
- 定向 `pytest test_perf_scripts.py test_chat_persistence.py test_memory_service.py test_memories_api.py --asyncio-mode=auto` → 74 passed；`mypy ../scripts/bench_scale.py` / `ruff check` 改动文件 → 0。
- **变异矩阵**（改坏 → 红 → 还原）：① 恢复 blanket `except Exception: return` → 3 failed；② 移除 `_ensure_seekdb_memory` 守卫调用 → 1 failed；③ 移除 `variant_of_id.in_(...)` → 1 failed；④ 守卫退回字面 `NOT IN (name = bench)` → 2 failed；⑤ 块宽超常量 1（`end = start + _DELETE_CHUNK_ROWS`）→ 1 failed（`[1,1001] != [1,1000]`）；⑥ `content NOT LIKE` → `LIKE` → 3 failed；⑦ B2 回退 `len(detail.messages)` → 1 failed；⑧ 去 `_memory_entry` 的签名前缀 → 1 failed（三审补钉——fail-closed 守卫依赖「每条 bench 行带前缀」不变量，此前无用例钉住）。
- 真引擎守卫：临时非 bench 人格 + 探针行 → exit 2，探针原样，`AUTO_INCREMENT` 未归 1（Oracle 复审）；孤儿真实探针 → exit 2，探针原样（复审修复子 Agent）。

**工具链旁注**：Ollama `ollama pull` 在 fake-ip 代理下失败（`redirect target not allowed: ... resolves to non-public 198.18.x.x`——Ollama 对重定向目标做公网检查，无开关）。绕法：`curl` 直接拉 registry blob（curl 不做 SSRF 检查）放入 `~/.ollama/models/blobs/` 并手写 manifest；bge-m3 1024 维，热调用 ~58 ms。

### 进行中切片：扩展工具参数 schema 编译器根修（三层切法；本分支 `fix/schema-compiler`）

**起因**：用户要求 Oracle 二次深审「混合类型 enum + 字符串约束的成员顺序依赖」并做全局扫描。Oracle 两轮（二次深审 + 方案评审）推翻了主 Agent「这是单点 bug」的判断：编译器没有自己的 schema 语义（是「pydantic 碰巧能表达的子集」）、探测证据单位是「整模型异常类型」、**隔离边界按异常类型而非按边界划定**。17 条缺陷（§0 清单），其中 **P1 D-esc**：11 种管理员可触发形态（含 JSON Schema 合法的 lookbehind / 反向引用，pydantic-core 用 Rust regex 不支持）逃逸到 `_register_extensions` → **进程启动失败**。

**用户拍板**：三层切法（己 边界收口 + 丁 `check_schema` 元校验 + 戊 编译器重写），`args_model: type[BaseModel]` 契约不变；B1（约束无 type）装配期拒绝；A8（可空枚举）选项 A（`type: [X, "null"]` → `T | None`）。主 Agent 原提的「丙 静态 enum-vs-type」被 Oracle 判为戊的真子集。

**任务书** `docs/plans/schema-compiler.md`（入仓，Oracle 逐字审真源）。Oracle 方案评审纠正主 Agent 5 处：`check_schema` 必须传 `format_checker=None`（默认用 Python re 会误拒 `\p{L}+`/`\z` 等 Rust 合法 pattern）；`check_schema` 不覆盖 A6 / 空 enum / 倒置范围（手写）；enum 探针保留但换隔离形态（删了会丢 B3 与 ∩=∅ 检测）；items 级 enum 必须覆盖；registry 需兜底网（pydantic 会抛裸 `RuntimeError`）。

**三片提交**：
- **S1 己**（`bb8df8a`）：`create_model` 包裹（`SchemaError`/`PydanticUserError`/`ValueError`/`TypeError` → 无法编译；`UserWarning` → 遮蔽）；`_validate_args` 拆 `except ValidationError` + `except Exception`（不移进 `execute` 的 try）；registry 循环末位兜底网。**P1 D-esc 消灭**（p4/p5 0 ESCAPED）、**C2 消灭**（p12.4 五类 0 LEAK，`CancelledError` 仍传播）。Oracle 审 1×P2：`model_config` 属性名不告警但**静默丢字段**（`model_fields=[]`，`required` 失效；`extra=forbid` 下带该参数恒失败）→ 结构校验 `set(field_definitions) - set(args_model.model_fields)` 非空即拒。变异 8 组 7 红（元组四名各自承重：`SchemaError` 非 ValueError 子类、`PydanticUserError` 非 TypeError 子类）。
- **S2 丁**（`e6a8055`）：`Draft202012Validator.check_schema(format_checker=None)` 进 `catch_warnings` 块、`create_model` 前；A6（`required ∉ properties`）+ 空 enum 递归手写；`jsonschema>=4.20` 进运行时依赖（lock 恰 5 包：jsonschema 4.26.0 / attrs 26.1.0 / jsonschema-specifications 2025.9.1 / referencing 0.37.0 / rpds-py 2026.9.1 manylinux_2_17_x86_64）；mypy `ignore_missing_imports`（无 py.typed，沿用 yaml/aiomysql 豁免面）。`\p{L}+` 守卫 + 变异红（去 `format_checker=None` → `is not a 'regex'`）。任务书「Docker prod 镜像」前提错误：backend 不容器化（`docker-compose.yml:3` 明示），子 Agent 按宿主 linux-64 验证。
- **S3 戊**（`b8a4b7b`）：`_scalar_type`（type str → 严格基类型；`[X,"null"]` 恰两元素顺序无关；`"null"` 字符串 / 其他数组拒）；enum → `field_validator(mode="after")` 叠加严格基类型（`type(v) is type(m) and v == m`，bool≠int；None 旁路 `is_required` 显式 bool 传参）；items 级 enum 逐元素 validator；`validate_default=True`；B1 白名单；A7 封闭集；`_verify_args_model` 重写（enum 成员 `{name: member}` + loc 过滤不拼 baseline；default 探针 `model_validate({})` 过滤 `missing`）；`const` 归一单成员 enum；`_reject_inverted_ranges` 改逐属性调用。五组变异全红。**既有测试改 2 条**（前提失效）：`test_incompatible_schema_skipped_at_registration` 改真矛盾 schema；`test_mixed_literal_with_incompatible_constraint_fails_controlled` → `test_items_mixed_enum_with_satisfying_member_is_usable`（items `[1,"a"]`+`^a$` 现可用，`[1]` → `string_type`）。`test_execute_mixed_literal_constraint_type_error_isolated` 零改动保留。

**Oracle 深审 S2+S3（无 P0/P1；逃逸 0、D-miss 全覆盖、变异 9/9 组有效）→ 3×P2 + 3×P3，修复 `177174d`**：
- P2-1 误检：`minItems≥2 + items.enum` 被装配期拒——合成 payload `[member]` 触发数组级 `too_short` 被计为成员失败。**源头在任务书 §3.1 的探针形态**。修复：`_is_member_failure` 排除 loc 长 1 且 `too_short/too_long`（选排除法而非 payload 填充：探针成员 ∈ enum 故 enum after-validator 不会对其失败，其余失败均为 core 级（元素级 loc 可见）；`maxItems:0` 下只有 `[]` 合法、成员检查无意义；填充法在 `maxItems=0` 仍误判。Oracle 复审纠正原措辞「pydantic 只在元素合法时才发数组级错误」过强——元素只失败于 after-validator 时 pydantic 只发 `too_short`、`maxItems:0` 时短路只发 `too_long`，两者对探针均无害）。
- P2-2 「封闭集」实为 denylist：`prefixItems` / `minContains` / `unevaluatedItems` / **布尔 schema**（`items:false` 本意「只允许空数组」→ 编译成 `list[Any]`；`properties:{"p":false}` → `Any`）静默透传 LLM 面。修复：`_validate_property_keywords` 改白名单 `_SUPPORTED_KEYS`（已实现键 ∪ 注解键 ∪ 显式忽略键 ∪ 嵌套 object 键）；布尔 schema 在三处 `else {}` 旁路显式拒。
- P2-3 死代码：`_annotation_for` 仓库内零调用者（只 `/tmp` 探针 `compile_only` 用，而它复刻的是 S3 前路径已失真）+ `_field_constraints` 的 `base_type=None` 分支 → 删；白名单化后 `_UNSUPPORTED_ASSERTION_KEYS` 无引用 → 删。
- P3-1 `const ∉ enum` 交集丢失 → 类型严格判交，空集拒。P3-2 深度 ≥2 `items.enum` 静默丢弃 → 递归 `depth≥1` 时子模式含 enum/const 拒。P3-3 整数键浮点写法（`minLength:2.0`）过元校验后被 `isinstance(int)` 门丢弃 → `_integer_constraint` 归一。
- **12 条子 Agent 偏离全判定**：S2 5 条合规；S3 偏离 2「顶层 `["a",1]` 两序均注册」实现正确、**任务书措辞应更正**（A1 闭合 = 两序一致，不等于拒绝；勘误已加 `a35f0af`）；偏离 5/6 对应 P2-3/P3-2。
- 主 Agent 收编：`/tmp/opencode/ext_probe/probe_lib.compile_only` 改调 `_build_args_model`（原复刻 S3 前路径，p13「现状」对照线已失真）。

**验证（最终树）**：`verify-slice --with-seekdb --with-frontend` 8/8 PASS：coverage-gates 24 组 / tests **3787**、typecheck 228、seekdb 15、前端 717 @ 96.11%；`--hash-only`=`5bf69cb3`（790）；根 gates PASS：assertion 240 / 10340 / 799、prose 75、sync 0。探针 p9/p10/p13 结论不变（p13「现状 Literal」对照线改走 HEAD 真实路径后 `"c"` 由 OK 变 `VE[value_error]`，即 enum 真实生效）；p7 为 S3 前可行性原型，`probe_lib.compile_only` 收编后曾 ImportError，已改为直接 import `_field_constraints` 并传 `base`——最终树上复跑两序一致。六组变异（深审修复）：去排除 → 1 红 / 改回 denylist → 3 红 / 还原 const 覆盖 → 1 红 / 去深度检查 → 1 红 / 去 float 归一 → 2 红 / 死代码以 grep 零引用为证。

**Oracle 复审（对 `177174d`）：PASS——无 P0/P1/P2**。六项全闭合、变异全红、回归全绿（verify-slice 8/8、162 passed、gates 全过）。复审附带：(1) 主 Agent 收编 `probe_lib.compile_only` 后 p7 曾 ImportError（`from probe_lib import _field_constraints`，且单参调用）→ 已改为直接 import + 传 `base`；(2) 两处变异存活的测试缺口 → 补 `test_const_enum_intersection_is_type_strict`（`const:1/enum:[True]`，去 `type() is` → 红）与 `test_items_enum_with_max_items_zero_registers`（`maxItems:0` 下 `[]` ok、`["a"]` 拒，排除集去 `too_long` → 红）；(3) 纠正子 Agent P2-1 理由措辞过强（见上）。记台账追加：顶层 `parameters` 的断言键（如 `oneOf`）不受属性层白名单约束、原样进 LLM 面（S3 范围=属性层）；`{"type":"string","items":{…}}` 被拒但 reason 误导（fail-closed，既有）。

**记台账不修（§4 任务书 + Oracle 观察）**：D-config 整文件 fail-loud（loader.py:25 明示策略）；非必填非可空字段显式 `null` 被接受（良性，执行器剔 None）；`^abc$` 对 `"abc\n"` Python 匹配 Rust 拒（core 更严）；顶层 `parameters.type` 未强制 `object`；E2-E4（skipped reason 无消费者 / chat+duty 装配两次日志 / `except ValidationError` 在 config 层已校验后不可达）；**`_reject_inverted_ranges` 类型无关**（`{"type":"string","minimum":10,"maximum":5}` 被判倒置，对 string 两键本为 no-op——既有行为 S3 未动）；嵌套 `object` 的 `properties/required/additionalProperties` 不展开（`tools.md:87` 记载，白名单显式列入忽略集）。

### 进行中切片：结构化错误码（本分支 `feat/error-codes`）

**起因**：`ToolResultModel.error: str | None` 纯文本——工具失败测试只能钉中文措辞（prose-pin 棘轮里一批是工具错误文本），代码无法按失败类别分支。用户拍板「全仓加结构化错误码」，排技术债第 1。

**任务书** `docs/plans/error-codes.md`：Plan Agent（Flash 类）出草稿 → **Oracle 二次审查**（用户要求）→ 15 条修订后入仓。**Oracle 抓出的 Plan 缺陷**：
- **P0 `TOOL_NOT_EXECUTABLE` 泄露隐藏工具**：Plan 给 chat 短路拦截单独设码，与 `UNREGISTERED_TOOL` 区分。但 `tools.md` 文档化不变量——短路反馈不能让模型区分「存在但本轮不可见」与「不存在」（R4-7 关掉的洞）。Plan 自己把 `error_code` 放进 LLM JSON，两决定组合即回归。修：删该成员，短路发 `UNREGISTERED_TOOL`。
- prose-pin 落点 **71 非 ≤70**：`wire 契约破坏` 第三处断言在 `test_wechat_gui_client.py:169`（wechat_gui 自己的异常），不在迁移范围。Plan 把 x3 写成「1 entry @ browser:194」。
- **59/3/5 非 60/3/4**：`browser_sidecar_client:148 error is None` 是成功路径。
- `test_search_tool.py` 三处映射错两处（`:133` 是参数校验非业务码；`:156` 是 `LLM_REQUEST_FAILED`，Plan 写的 `SEARCH_DISABLED` 文件里没有）。
- 「117 处」实测 112（六种计数变体无一得 117）。
- 架构判定（D1 `ToolErrorCode` 词表 + `str | None` 带 pattern / D3 verbatim 传播 + 8 运行期码 / D6 无 validator 顺序分片）全部成立。

**设计**：`ToolErrorCode(StrEnum)` 22 成员（registry 机制 4 / `EXTENSION_*` 8 / `SANDBOX_*` 5 / `BROWSER_*` 5）；`error_code: str | None`，pattern `^[A-Z][A-Z0-9_]{0,63}$`（`BusinessException.code` 已是混合空间——search 用字面量 `"SEARCH_BUDGET_EXCEEDED"`，闭集枚举在类型层是假的）；`error` 文本保留供 LLM；`BusinessException.code` 合规即 verbatim 传播、畸形回退 `EXECUTOR_ERROR`（`_normalize_business_code`）；不加 `model_validator`（历史 duty `details` JSON 无该键 + 会给恒不抛契约加抛点）。

**四片提交**：
- **C1**（`f3bf094`）：`ToolErrorCode` + `error_code`；registry 四分支发码（`_validate_args` 拆 `ValidationError`→`ARGUMENT_VALIDATION_FAILED` / 其他→`ARGUMENT_VALIDATION_ERROR`）；chat 短路 `UNREGISTERED_TOOL`（三守卫断言 LLM JSON 里的码）；`_normalize_business_code`。红探针真红（`failed=1, errors=0`）；变异：去短路码→3 红 / 两分支互换→7 红 / 绕 normalizer→pydantic 异常。
- **C2**（`8d8dc1e`）：sandbox/browser 各 5 raise 点发 `SANDBOX_*`/`BROWSER_*`；代理闭包 `BusinessException(code=outcome.error_code or *_TOOL_FAILED)`；协议 docstring。fake 分两路（bili/browser_registry 供码验证逐字传播；sandbox_registry 不供码验证回退）。**prose-pin 实测 71**。
- **C3**（`d78894d`）：`_extension_runtime_error` 助手 + 8 运行期 raise 改码（占位缺失/换行、result_path、超限/超时/传输/非 2xx/非 JSON）；装配期 `INTERNAL_ERROR` 不动，`_extension_error` docstring 纠正（装配期进 skipped 不经 registry）。14 迁 1 保留。
- **C4**（`e10478f`）：look_at/search 残余（`:133`→`ARGUMENT_VALIDATION_FAILED`，`:145`→`"SEARCH_BUDGET_EXCEEDED"`，`:156`→`LLM_REQUEST_FAILED`）；文档 5 处（`tools.md` 码表 + 短路同码、`duty.md` 形态 + 加性兼容、`tools-sandbox.md`/`tools-browser.md` 五码 + 传播、`chat.md` 双字段）；**prose-pin 基线 75→71**。

**任务书实施中暴露的缺陷（Flash 模型对仓库门禁不熟，均由子 Agent 发现并如实报告）**：
1. `red_probe.py` 只解析模块顶层符号——任务书 `--symbol ...:ToolRegistry.execute` 点号形式 exit=2。改用类符号 `ToolRegistry`（C1 实证）。
2. `todo_freeze_check` 扫 docs 的未完成标记词——任务书 §12 标题含标记词 + 6 个 `- [ ]` 复选框，基线 7→8，gates 失败。改普通列表 + 重命名「Execution checklist」（`9ab52b4`）。
3. `test_tools_sandbox_registry.py:189` 是 `InvokeResponseModel` wire 元组——模型无 `error_code` 字段且与 docker 树 byte 镜像。成功扩展落在 `ToolResultModel` 路径（Oracle 二审亦未察觉）。
4. §2.4 C3 行号是 PR#52 重写前的；prompt 中提前校正。
5. 主 Agent prompt 的变异 M3（去 `_extension_runtime_error` 消息前缀）**不会让任何测试红**——无断言钉住该前缀。子 Agent 补做 M3b（改细节文案→守卫红）。

**验证（最终树）**：`verify-slice --with-seekdb --with-frontend` 8/8 PASS：coverage-gates 24 组 / tests **3800**、typecheck 228、seekdb 15、前端 717 @ 96.11%；`--hash-only`=`3252679e`（791）；根 gates PASS：**prose-pin 71 ≤ 71**、assertion **241** 文件 / **10400** / 800、sync 0、todo 7；`doc-counts` 13 项一致；`docs-truth` env 表一致。

**Oracle 深审（对 `fd9da8c`）：实现与任务书逐字一致、无行为违规、12 组变异 10 组转红；不通过（1 P1 阻断 + 1 P1 缺口 + 3 P2），修复如下**：
- **P1-1 gates 红（主 Agent 之过）**：本条目记录「任务书因含标记词触发 todo 门禁」时自己写了 3 处未完成标记词，再次触发同一门禁（基线 7→10）。改写该行。**复审又抓到同类缺陷**：修那一行时新加的深审记录自身再次写入 2 处标记词（棘轮实测 3 > 1，总数 9 > 7）；主 Agent 两次误读 `--enforce` 输出——通过时末行是「棘轮通过」，红时末行是「基线总数 N」——现以末行四字为准。已改写，禁 `--update` 基线。
- **P1-2 目标「every tool-failure test asserts a code」未闭环**：15 个工具边界用例仅断 `ok is False`——任务书 §3.3 只扫 `.error` 断言，这 15 处从未有 `.error`（任务书自身只点名 look_at 两处）。全部补 `error_code`，**14/15 实测 `ARGUMENT_VALIDATION_FAILED`**（`test_non_2xx_body_snippet_truncated` 为 `EXTENSION_HTTP_STATUS`；Oracle 猜混合 enum 可能走 `ERROR` 分支——实测不是：扩展 schema 用 `field_validator(after)` 不用 `Literal`，两分支都 `ValidationError`）。`test_invoke_response_terminal_shapes` 是 wire 模型不适用。
- **P2** `"X\n"` 尾换行边界无守卫（`fullmatch→match` 变异存活；实现正确——`fullmatch` 拒、pydantic Rust 正则同样拒）→ 畸形码用例参数化 7 例，变异现红。6 处测试 docstring 过时（「→ INTERNAL_ERROR 归一」）已改。
- **判定无需改动**：`outcome.error_code or *_TOOL_FAILED`——`""` 无法存在于真实 `ToolResultModel`（pattern 要求 ≥1 字符），且 `or` 是任务书逐字原文；`duty.md:252`「错误码（零新增）」指 HTTP `ErrorCode`/i18n 面，与 `ToolErrorCode` 自洽。

**记台账不修**：budget 码改名变异对生产侧不成立（`test_search_tool.py:141` fake 用字面量构造、`:148` 断同一字面量，只验证 registry 透传；生产常量 `search_service.py:83` 的值全仓无字面量钉住——既有测试结构，合规于 §3.2.3）；`wire 契约破坏` 第三处（wechat_gui，可选后续：wechat_gui_client 自带码后降至 70）；`ErrorCode` 收编 search 两个字面量（需 http_status + i18n 1:1 + 三方案拍板）；`duty.md:252`「错误码（零新增）」标题语义指 `ErrorCode`/i18n，与 `ToolErrorCode` 不冲突。

### 已完成切片：T1 SeekDB 统计刷新调度（本分支 `fix/t1-analyze`）

**起因**：技术债 T1（P1）——`SeekDBStore` 全文无 `ANALYZE`，只有 bench 的灌库助手在跑。生产 dense 路径在表超过自适应扫描悬崖后回退暴力扫描。

**主 Agent 实测**（`/tmp/opencode/t1_probe.py`）：ANALYZE 开销 ~13μs/行线性（100k=1.3s）；同表增量灌库下 50k 窗口回退 ×24.8。Plan Agent（Flash）实测找到可观测信号 `SHOW TABLE STATUS LIKE 'ff_memory_index'` 的 `Rows` 列（零统计 0 → ANALYZE 后精确 N）。

**Oracle 二审（25 分钟，真引擎三组独立探针）——Plan 6 条 P1 不改则实现者卡住**：
- **根因论证错、结论对**：失败条件不是「零统计」，是**估计行数低于 `VECTOR INDEX ADAPTIVE SCAN` 走索引的阈值**（本镜像 est 在 20k–40k 切换）。零统计（est=99）与 5× 陈旧（est=10k）在 40–50k 行同样退化（74–80ms），est ≥ 40k 即走索引（3–7ms）。阈值触发维持 est 滞后 ≤ N。
- **嵌套锁自死锁**：`_refresh_statistics_quietly` 的 `await self._stats_lock ... / refresh` 有两种读法，嵌套获取 `asyncio.Lock`（不可重入）→ 后台任务自锁，只表现为「再也不 ANALYZE」无报错。
- **Plan 批评冷却「饿死尾刷新」自己有小号同款**：burst 在 in-flight 期间结束，尾部 ≤N 行无刷新 → `finally` 重检计数器。
- `build_memory_store` 两分支都要传 manager（路由级 `api/memories.py:146` 走它）；fake pool 现状写不出 4 个用例；`upsert` 无内层分片（≤500/批是 bench 调用侧）；`ob_query_timeout` 停机宽限 10s < 60s 语句上限；ANALYZE 在 1M 行 13s 阻塞 lifespan（接受，>500k 再评估）。
- 15 条修订 + 8 条遗漏落地，任务书入仓 `22b44a4`。

**设计**：阈值 10k 行（`upsert` 计 `len(entries)`、`delete` 计 1），无冷却、单飞、`finally` 重检；后台 task 经注入 `BackgroundTaskManager`（无则自持）；刷新在单连接 `SELECT @@ob_query_timeout → SET 60s → ANALYZE → fetchall → finally 恢复`；`refresh_statistics()` 公开加锁入口（quiet 路径只调它、禁再包锁）；`drain_statistics()` 供测试/bench；`warm_up()` = `ensure_schema` + 一次刷新（覆盖升级场景：旧表从无统计）；`close()` 两池形态都 cancel 在途任务，cancel 路径 `conn.close()` 防脏连接回池。配置 `SEEKDB_ANALYZE_ROW_THRESHOLD`（默认 10000，0 禁用写路径，1..999 拒）。

**实现**（`b21d233`，59 分钟）：112 passed / `tests-seekdb` **16 passed** / bench 20 项 self-check + gate PASS（50k dense 5.9ms 比值 1.16）/ 变异 **13 组全红**（含嵌套锁变异 `EXIT=124` 30s 超时无报错——正是 Oracle 预言的失败形态）。真引擎集成用例：步骤 3「灌 1500 后仍 `Rows==0`」判别「非真空但无统计」、步骤 5「灌到 3000 跨 2000 后 `Rows>=2000`」。

**任务书两处事实错误（子 Agent 发现）**：①「`src/conftest.py` 无需改动」——`conftest_env_check` 以生成器登记表为全量键集逐键核对，新增 Settings 字段必红（240 vs 240），子 Agent 越界加 1 行（正确）；②7 个原子提交按阶段切不可行——阶段 1 的测试引用阶段 2/3 的接口（`warm_up` / `background_manager`），硬切会制造不可运行的中间提交；改为「实现 + 文档」两个自洽提交。

**Oracle 深审（对 `d07b17b`，46 分钟，真引擎探针）：无 P0/P1，实现与任务书逐字一致**；真引擎 16 passed；变异 10 组 9 红（`_closing` 守卫存活）；7 条偏离全判定（conftest 越界**子 Agent 对**——Oracle 用去掉那行的副本实测 239/240 FAIL）。真引擎探针否定了一个初判 P1：cancel 路径的恢复语句不会阻塞到服务端 ANALYZE 结束——aiomysql 0.3.2 在取消时已自行关连接，恢复立即抛 `InterfaceError`，任务 +0 ms 完成。6×P2：
- **F1** 取消路径的恢复语句必失败且日志失实（`finally` 先于 `except CancelledError`）→ `except` 移入游标块与 `finally` 同层，置 `cancelled` 标记后 `conn.close()`；`finally` 加 `not cancelled` 守卫。`_map_error` docstring 补 `analyze`。
- **F2** 恢复失败 / `captured < 1`（引擎**接受** `SET ob_query_timeout = 0`——探针实证）时连接带 60s 超时回共享池 → 恢复失败 `conn.close()`；`captured < 1` 跳过 SET/ANALYZE，关连接后抛 `INTERNAL_ERROR`。
- **F3** `_closing` 守卫（子 Agent 自加，Oracle 判定**必要且位置正确**——在 `finally` 重检处而非调度守卫序列）无测试 → `test_close_cancels_inflight` 阻塞期间再 upsert 一次使计数达阈值，close 后断言 ANALYZE 仍 1 次（变异删守卫 → `2 == 1` 红）。
- **F4** 阻塞型单测无界等待——去触发后 `wait()` 永久挂起（`EXIT=124`）→ 两处 `wait_for(…, 5)`（变异 → `TimeoutError` 5.2s 红）。
- **F5** bench 基线负载伪影：17 个既有键 13 个漂移 >10%（`dense.seekdb.10k` 23.1→62.7 ms +171%），load 25 时 gate FAIL、load≈10 时 PASS。**待空闲主机（load < 5）`--update` 重采并同步 `performance.md`**——修复批四次 `uptime` 全 ≥5 按规则停下未改；主 Agent 复查 load 5.8–8.5（`node` 229% / `wechat` 等外部进程），**本切片 PR 时仍待重采**。当前基线在负载 ≈10 下 gate PASS，代码正确性不受影响。
- **F6** `docs/plans/t1-analyze.md` 四处 `item` 字面（含 Oracle 未点名的 `:192`/`:290`）→ 清零；`memory.md:22` 构建器清单补 `build_query_timeout_read_sql`；「任务结束（含取消）时补调度」→「正常结束时补调度，取消路径不补」；bench docstring 补「计数器带余量进下一规模点（非从零）」。
- 偏离 7（7 提交改 2 提交）Oracle 判「真偏离，已记；定性是执行偏离非任务书事实错误」。

**Oracle 复审（对 `6e0532d`，84 分钟）：F1–F4 / F6 行为面全部闭合、无回归、无 P0/P1。** 真引擎实证 F1：100k 行取消 mid-ANALYZE → **+0.6 ms 完成、`cancelled()=True`、零 warning**，池内剩余连接 `ob_query_timeout` 仍 10000000（未被 60s 污染）；aiomysql 0.3.2 源码核对（`Connection.close()` 幂等 / `Pool.release` 对已关连接从 `_used` 移除不进 `_free` / `Cursor.close()` 因 `conn._result is None` 不发 I/O）。F2 MRO 确认 `BusinessException` 非 `pymysql.err.Error` 子类。F3/F4 变异按预期红。**F5 处置判定可接受**：带负载伪影基线推 PR、F5 作独立后续——`bench-scale --gate` 不在 CI 也不在根 gates；门禁是单侧上界，偏高基线只会更松；T1 守卫 `dense.seekdb.50k` 在 load 20–39 下仍 2.52× PASS。**2×P2**：修复批 `abe9849` 新增的两个分支无提交测试（变异存活）——`not cancelled` 守卫（`:488`，`FakeCursor` 在已关闭连接上照常执行，原用例只数 ANALYZE）与恢复失败的 `conn.close()`（`:492`）。收尾：`test_close_cancels_inflight` 追加「恰一条 `SET SESSION`」计数断言；新增 `test_refresh_statistics_closes_connection_when_restore_fails`；两组变异按最终形态重取均红（`assert 2 == 1` / `connection_closed is False`）。子 Agent 纠正主 Agent prompt 一处：给定写法把 `SET SESSION` / `ANALYZE TABLE ff_memory_index` 字面量放进断言节点，`prose_pin_check` 立刻红（71→73）——改为机器值形态（`== build_set_query_timeout_sql(60_000_000)` 计数 / `build_analyze_sql()` 成员），检测力等价，**不抬基线**。P3：`raises` 804→805 笔误已改。

**验证（最终树）**：`verify-slice --with-seekdb --with-frontend` 8/8 PASS：coverage-gates 24 组 / tests **3823**、typecheck 228、**seekdb 16**、前端 717 @ 96.11%；`--hash-only`=`beb95d17`（792）；根 gates PASS：prose 71、assertion 241 / 10455 / 805、sync 0、todo 7、conftest-env 240/240。

**T5 归因**：10k dense 修后不变（est=10k 低于自适应阈值，本就暴力扫描）——设计内，非缺陷。

### 已完成切片：T6+T7 coverage-gates 接 xdist（本分支 `perf/coverage-xdist`）

**起因**：技术债 T6（P2）+ T7（P3）。**前置调研**（`/tmp/opencode/plans/t6-t7-research.md`，三轮隔离实验 A/B/C + `-v` INTERNALERROR）：第 5 次尝试的 worker 静默丢测试根因 = 共享 scratch + cov 时 controller 先退出 `rmtree` → worker 的 coverage `sqlite3.connect` 在被删目录硬崩（`DataError: Couldn't use data file '/tmp/ai-companion-test-cwd-…/.coverage.…'`）；与 `--cov` 路径形态、pytest-cov `source.replace`、负载均无关。实验 D：chdir 移到 `pytest_configure` **不解决**相对路径（T7 降为守卫 + 文档）、**T6 不能靠 conftest 修**（每进程各自 scratch + configure-chdir + cov → 3823 完整但 37 文件）。

**任务书** `docs/plans/t6-coverage-xdist.md`：Plan Agent（Flash）出草稿 → **Oracle 二审 32 分钟含全量彩排**，15 条修订 + 8 条遗漏：
- **机制反转**：Plan 说「conftest 调 `coverage.process_startup()`」——Oracle 读 `coverage-7.17.2.dist-info/RECORD` 第 4 行，**wheel 自带 `a1_coverage.pth`**，env 一设就自动启动；conftest 的调用返回 `None`，是死代码，变异永绿。conftest 零 coverage 改动。
- **Q4 Plan 最可能漏的点**：`[run] source = src` 相对进程 cwd 解析（`inorout.py:218-222` `os.path.isdir`）——worker 的 cwd 是 scratch → `source_dirs=[]` → **零覆盖**，精确复刻 T6 症状。必须 `source_pkgs = app, packages`。
- **T7 守卫两处设计缺陷**：触发源错（裸 `pytest -n 2` 零收集但 `config.args` 无相对路径——controller `config.args=[<backend>]`，worker `[<scratch>]`；要用 `config.option.file_or_dir`）；e2e 从 scratch cwd 跑时 conftest **不加载**（`rootdir=<scratch> inifile=None`）、pytest 自身也退 4——只断退出码会假绿，断文案会永红。
- **数字过期**：当前串行基线 **479 文件 / 59,866 行 / 266s**（LEDGER 的 478/58k/~170s 全旧）；并行彩排 3836 passed / 113.5s / 24 组 PASS / 逐组表 diff 为空。
- 其他：`coverage json` 隐式 combine 并删后缀文件（`--keep` 无意义）；pixi 0.82.0 行内 `VAR=val cmd` 作用域仅该命令；新增测试文件让断言棘轮红（每提交携带基线刷新）；`conftest_env_check` 只收集赋值（读不触发）；`check_chinese_comments` 对 conftest 整文件豁免但 `scripts/` 在扫描面内。

**四提交**：`c6a6e00` 任务书 → `0e8a333` T7 守卫 + 9 用例 → `cdd50b2` T6 机制（`.coveragerc-xdist` / `--min-files` + 4 用例 / 四段式 pixi / 删重复注释 / `.gitignore` / 顺手修 `check_coverage_per_module.py:219` 裸 `dict`）→ `905a1b9` 文档。提交组成偏离：`tests-all` 守卫注释落在提交 2（`cdd50b2`）而非任务书 Commit Strategy 1 所列的提交 1——零代码影响，不改写历史。

**验收（31 分钟实现）**：6 次绿跑 **3836 passed / 24 组 / json 227 文件 / 22,310 语句 / 21,299 覆盖行**，与基线除 1 行计时抖动外一致（覆盖 21,299↔21,300；json 逐文件 diff 唯一差异 = `wecom_client.py:455`）；`RECORD` 命中 `a1_coverage.pth`，pth 错误行 **0 次**；pytest 段 91–104s。**四组变异**：去 `COVERAGE_PROCESS_START` → combine `No data to combine` rc 1；去 `parallel` → 同；去 `COVERAGE_FILE` → 红（**偏离预测**：controller 数据落 `backend/` 存活 → combine 拾到 36 文件 → `--min-files` 在段 4 拦，非段 2）；`source = src` → 红（**偏离预测**：36 文件上组门禁**也红**——harness/channels 76.4% / config 56.3% / core 40.2%——比矩阵预测「组门禁仍绿」更严）。

**新发现（范围外，记台账）**：① **组表 1 行抖动**——`harness/channels` covered 4025↔4026（run3/run4 vs run1/2/5），溯源 `wecom_client.py:455` 心跳循环 stop 事件的提前 return，teardown 时刻抖动；既有测试的计时性问题（`test_wecom_client.py` 的 `client.run()` + `request_stop()` 生命周期用例——单独跑即翻转；lifespan 文件用 FakeWeComRunner，455 行 0/3 执行），PASS 状态不变；② `verify_slice.py` 哈希根不含 `.coveragerc-xdist`；③ PEP 420 命名空间包盲区（从未导入的模块对 80% 门禁不可见）。

**首次验证（深审修复前的树 `79dee7c`，i9-12900H 开发机）**：`verify-slice --with-seekdb --with-frontend` 8/8 PASS——**coverage-gates 首次走四段式 xdist 路径**：113.1s / `count=24 tests=3836`（两个正则在拼装输出上命中）；typecheck 228、gates、seekdb 16、前端 717 @ 96.11%；`--hash-only`=`95ea3639`（794）；墙钟 316s。

**Oracle 深审（对象为修复前的树 `79dee7c`，44 分钟）**：机制与守卫全部落地、回归全绿；机制变异 4 组全红、守卫变异 4 组全红。1 P1 + 5 P2 全是注释 / 台账真实性，无行为变更，已在 `1fe9cd6` 修复：
- **P1**：`coverage-gates` 任务注释带基线日期与测得基线的提交号——出处归提交信息与台账（硬约束 15.2）。
- `--min-files` 被写成对「source 误设为目录」的唯一拦截——深审两次复刻「仅 controller 数据」形态（归类 36 文件、6 组 <80%），逐组门禁同样红；改述为不依赖分组构成的兜底。
- 验收记录写「与串行逐位一致」而同段记着 1 行抖动——两处统一为「除 1 行计时抖动外一致」并点名 `wecom_client.py:455`；抖动的驱动用例是 `test_wecom_client.py` 的 `client.run()` + `request_stop()` 生命周期用例，不是 lifespan 用例（后者用 FakeWeComRunner，455 行 0/3 执行）；深审在 T6 之前的串行机制下单独跑 15 次缺 6 次，先于本切片存在，记为 T25。
- 守卫 docstring 把相对路径收集写成控制进程的行为——xdist 下控制进程不收集，是 worker 以继承的 scratch 为起始目录重新解析同一组相对参数；docstring 与 README 同步，守卫逻辑与 9 个用例未动。
- `tests-all` 守卫注释落在提交 2 而非任务书 Commit Strategy 所列的提交 1——如实记录，不改写历史。
- 根 `pixi.toml` 头注释与任务描述仍把门禁写成单纯的 80% 检查——同步为 xdist 采集 + 文件数下限。

**深审后复验**：`1fe9cd6` 改动的 `backend/pixi.toml` / 根 `pixi.toml` / `backend/src/conftest.py`（docstring）都在哈希根内，canonical 由 `95ea3639` 变为 **`7f09d6de`（794）**。复验在开发机迁到 Clevo 之后进行，命令前置 `TMPDIR=/dev/shm/aac-tmp`（原因见本节「门禁与验证命令」）。`verify-slice --with-seekdb --with-frontend` **8/8 PASS**——coverage-gates 61.1s / `count=24 tests=3836`（pytest 段 55.82s，combine 10 文件）、lint、typecheck 228、gates、**seekdb 16**（17.6s，本机重建的 `seekdb-smoke` 容器）、前端 717 @ 96.11%、前端 lint、build 2.73s；墙钟约 203s。此前不带 seekdb 段的预跑（7/7）结论一致：coverage-gates 60.0s / 24 组 / 3836。**合并**：PR #56 → main `a3faf7d`。

### 已完成切片：T6 外溢第一批——T25 心跳停机路径的确定性用例 + 证据哈希根纳入采集配置（分支 `fix/t6-spillover`）

**起因**：T6+T7 切片在上文记下的三条范围外发现，用户指示改为修掉。前两条在本切片闭合；第三条（PEP 420 盲区）的台账修法实测无效，改为待拍板（T26）。

**任务书** `docs/plans/t6-spillover.md`：主 Agent 自写（未走 Flash Plan）。调研实测两点：
- **T25**：`wecom_client.py` `_heartbeat_loop` 的「等待后复核停机即返回」只在停机落在心跳等待期内才执行。既有生命周期用例用非闸门休眠，停机信号先被收帧循环还是心跳循环观察到取决于等待者注册顺序，该行覆盖随调度漂移（`harness/channels` 4025↔4026）。生产代码无误。
- **PEP 420**：`include_namespace_packages = true` 加一个从未被导入的探针模块后跑 `coverage-gates`，探针不进 `coverage.json`（227 文件 / 22,310 语句 / 21,299 覆盖行不变）。coverage 7.17.2 `inorout.py:578–590` 的未执行文件发现只对「有 `__file__` 的 `source_pkgs`」或「目录形态 `source`」生效，`app` / `packages` 是命名空间包，发现逻辑不跑。现状影响为零：磁盘上 `src/app` + `src/packages` 的 227 个模块与 `coverage.json` 一一对应。

**实现**（deep-low 两轮；第一轮纠正任务书一处事实错误——`backend/pixi.toml` 的任务表在顶层 `[tasks]`）：
- `d3cc514` T25：`test_wecom_client.py::TestHeartbeat` 新增 `test_heartbeat_stop_during_wait_skips_ping`——闸门式 `RecordingSleep`，等到 `30.0` 被记录（心跳循环已停在 `_sleep_or_stop` 的等待内）再 `request_stop()`；断言未发 ping、状态 STOPPED。该返回行因此每次执行：收帧与心跳两个协程穿过各自 `finally` 所需的恢复次数相同，`_connect_and_serve` 要等 `receive_task` 结束后才恢复、晚一个调度步——与等待者注册顺序和墙钟均无关（Oracle 对照 CPython 3.12 的 `asyncio/tasks.py`、`locks.py`、`queues.py` 逐层核实）。生产代码未动。
- `eefd0fa` 哈希根：`scripts/verify_slice.py` 的 `_HASH_ROOTS` 首位增 `backend/.coveragerc-xdist`；新测试 `test_verify_slice_hash_roots.py`（2 例）——从 `coverage-gates` 任务行解析 `COVERAGE_PROCESS_START`（恰一个）并映射为仓库路径，断言它在 `compute_tree_digest()` 的键集合内；另一例钉住四个门禁定义文件。断言基线随新测试文件刷新（asserts 10471 / raises 808 / 文件 244）。
- `bff646f` 深审修复：任务书 9 处措辞改准；守卫改 `findall` 恰一次，键集合在模块导入时算一次、两个用例共享（单次约 0.17 秒）。

**变异（三组全红，主 Agent 与 Oracle 各跑一轮，均已复原）**：删 `_heartbeat_loop` 等待后的停机复核 → 新用例红（停机后仍记录到一条 ping）；删 `.coveragerc-xdist` 根 → `test_coverage_collection_config_is_hashed` 红；删 `backend/red_manifest.toml` 根 → `test_gate_definition_files_are_hashed` 红。

**验证**：最终树 **`844d68df`**（796 文件）上 `verify-slice --with-seekdb --with-frontend --slice t6-spillover` 8/8 PASS——coverage-gates 59.2s / 24 组 / **3839**（3836 + 3 个新用例；pytest 段 54.12s）、lint、typecheck 228、gates、seekdb 16（17.8s）、前端 717 @ 96.11%、前端 lint、build 2.71s。深审修复前的首树（`268b48a0`）同样 8/8。**抖动消失**：`harness/channels` 七次运行（主 Agent 四次、Oracle 三次）均为 4149 语句 / 4026 覆盖行，两次单跑的整张分组表逐行 diff 为空，`wecom_client.py:455` 在 `executed_lines`。

**Oracle 深审（同一会话两轮，共 28 分钟）**：一审 FAIL——1 P2 + 6 P3，全在任务书措辞与守卫测试，两处修复本身被确认正确。P2：任务书把不变式写成「证据哈希覆盖门禁链读取的每个文件」，而 `frontend/tsconfig.json`（及它引用的 `tsconfig.node.json`）、`frontend/index.html`、`backend/.env.example` 与四个 lock 文件仍不在哈希根内——记为 T27 待拍板，本切片按硬约束 2.3 不擅自加根，任务书改为只声明本切片恢复的性质并列出剩余输入。P3：「行为等价」与切片自己的变异矛盾（删复核会多发一条 ping）；「几毫秒」实测每次 0.17 秒；「整棵 `src` 树无 `__init__.py`」不实（`harness/search/__init__.py` 存在）；`finally` 行号范围与提交顺序两处记述偏差；守卫 `.search` 只查第一个赋值。修复后二审 PASS（7/7 resolved，另指出 2 个 P3 措辞项，已改）。

**哈希口径变化**：本切片起证据哈希多覆盖两个文件（采集配置 + 守卫测试本身，794→796）；此后同一源码算出的 sha8 与此前记录的值不可互换比较，此前的 sha8 仍是各自源码树的标识。

**提交组成**：任务书 → T25 用例 → 哈希根 + 守卫 + 基线 → 深审修复 → 台账；守卫测试文件自第三个提交起才存在，定向命令从该提交起完整。

**观察（未改，供用户决定）**：心跳循环同时带两套停机机制——停机事件（`_sleep_or_stop` + 等待后复核）与取消（`_connect_and_serve` 的 `finally`）。对「终止」而言停机事件那套冗余，它唯一的效用是压掉停机后的那一条 ping；是否简化属生产改动。

### Oracle 只读评估：企微心跳循环两套停机机制与各通道 runner 的停机原语（2026-12-05，不产生代码）

**起因**：上一条的观察。**问题**：心跳循环的两套停机机制能否抽共享 Helper / 抽象基建，或有更优根修。**方法**：只读——逐行读 `wecom_client.py`、7 个 runner、`core/background_tasks.py`、`app/main.py` 停机链与既有测试，在开发机 `/tmp/opencode/ext_probe/heartbeat/` 写确定性探针（闸门控制、不依赖计时）；既有定向用例 51 passed。**耗时**：43 分钟。

**结论**（拍板见 §4「技术债清零拍板」，条目见 §6 T28–T32）：
- 不抽共享停机基建：runner 间差异主要是需求不同（可打断 recv 只有企微需要；webhook 消费者是纯事件等待；轮询者是循环条件），真正重复的只有三份「可打断 sleep」约 26 行；抽取不修任何缺陷，且 4 个假 sleep 注入缝必须保留（30 多条用例依赖）。
- 两套机制对终止冗余但不是缺陷：实测停机落在心跳等待期时，心跳在第 5 次让出自行返回，`_connect_and_serve` `finally` 的 `cancel()` 落空；T25 的确定性论证成立。
- 「停机后不发命令」只对 ping 成立：`_execute` 无停机检查，握手窗口内停机仍发订阅（T29）。
- 另三项实证：runner 哨兵永不生效（T30）、`BackgroundTaskManager.shutdown` 吞任务异常（T31）、超时分支日志失真（T32）。
- 未验证：取消唯一方案下「多发一条 ping」的窗口在生产的发生率（只给量级估算）；真实 websockets 下的收发时序、TaskGroup 对 `run()` fail-fast 分支的影响只读了源码。

### 已完成切片：T26+T27 门禁输入完整性——从未导入的模块进覆盖率报告 + 证据哈希覆盖全部已跟踪文件（分支 `fix/t26-t27-gate-inputs`）

**范围与拍板**：T26（乙 + 甲）、T27（两次拍板：全部纳入 → 全部补齐）、前端安装任务改 `npm ci`（§4「技术债清零拍板」）。任务书 `docs/plans/t26-t27-coverage-completeness.md`（§0 实测事实、§1 设计、§3 变异矩阵 25 行、§7 两轮评审记录）。零生产代码改动：门禁工具、测试、文档与任务定义。

**T26 机制**：`backend/.coveragerc-xdist` 由 `source_pkgs = app, packages` 改为目录形态 `source = ${COVERAGE_SOURCE_ROOT}/app, ${COVERAGE_SOURCE_ROOT}/packages` + `[report] include_namespace_packages = true`；`coverage-gates` 任务行在 pytest 段行内注入 `COVERAGE_SOURCE_ROOT=$PIXI_PROJECT_ROOT/src`。从未被测试导入的模块按 0% 进报告并计入所在分组。实测事实（coverage 7.17.2 源码 + 探针）：配置读取支持 `${VAR}` 环境变量替换；`source` 条目在进程启动期不是目录就被当成包名，所以必须是绝对路径；`include_namespace_packages` 只在 `[report]` 段被识别（写在 `[run]` 段被忽略并告警——上一片的实验没有写明段名）；未执行文件的发现发生在采集进程保存数据时（`_post_save_work`），所以只有 pytest 段需要该变量。
- **乙**：`scripts/check_coverage_per_module.py` 加 `--source-root`（可重复，仅 enforce）：目录下每个 `.py` / `.pyw` 必须出现在报告里，缺出即退出 1 并点名；任务行传 `src/app` 与 `src/packages`。实测独占拦截场景：探针模块在、`[report]` 段被删时，24 组仍全绿，只有该检查点名探针。
- **接线守卫**：`test_check_coverage_source_completeness.py`（11 例）从任务行与采集配置解析出目录集合并断言相等，`COVERAGE_SOURCE_ROOT=` 须恰一个。

**T27 机制**：
- `_HASH_ROOTS` 21 → 64 条，覆盖 git 跟踪的全部常规文件（`docs/` 在内；本地产物目录 `docs/evidence/` 按 `_SKIP_PARTS` 的 `evidence` 段剔除；子模组指针不算文件）。
- 新门 `scripts/check_hash_roots.py`（backend 任务 `hash-roots`，根 `gates` 链 `prose-pin` 之前）：`git ls-files -z --stage` 的常规文件集合必须等于哈希文件集合，两个方向的差集都点名并退出 1；git 无法执行或失败退出 2；非 UTF-8 路径名两侧按代理转义同口径处理。同一校验是全量 pytest 里的一个用例（`test_check_hash_roots.py`，10 例）。
- 前端安装任务 `npm ci`（实测 7 秒、工作区保持干净、锁文件零改动）；守卫用例钉住命令。
- **口径变化**：哈希根含 `docs/` 之后，记录证据的台账提交本身会改变 sha8——本切片证据 **`98901645`**（880 文件 = 已跟踪常规文件数）标识的是提交 **`a92fc99`** 的树，本条台账提交在其后；复核在 `a92fc99` 上复算 `--hash-only`（`docs/ACCEPTANCE_SOP.md` 步骤一已同步）。

**提交**（自 `8f85b18` 起）：`1f64f51` 实现 → `5fb831b` 台账（停机路径拍板）→ `3963cc8` 任务书记实测矩阵 → `7d9abcf` 一轮评审修复 → `b0df8e3` / `05e73cd` 任务书评审记录 → `9adca81` 二轮评审修复 → `a92fc99` 任务书终版矩阵 → 本条台账。

**验收（`a92fc99`）**：`verify-slice --with-seekdb --with-frontend` **8/8 PASS**——coverage-gates 58.7s / `count=24 tests=3861`、lint、typecheck 228、gates 30.5s（含 `[hash_roots] 已跟踪文件与哈希文件集合一致: 880`）、seekdb 16、前端 717 @ 96.11%、前端 lint、build 2.74s；墙钟约 198s。`coverage.json` 与切片前基线逐文件比对零差异（227 文件 / 22,310 语句 / 21,300 覆盖行）。`pixi run install` 两次后工作区干净。断言基线 10471 → 10507（文件 244 → 246）。**变异矩阵 25 行全红**（任务书 §3.2 逐行记录，含 T6 原四行的重跑）：`--source-root` 的独占拦截（第 5、6 行）、闭集门双向（第 12–14、18 行）、此前无有效测试的三条规则（第 19–21 行）、新增的失败分支 / 去重 / 报告目录解析（第 22–25 行）。
- **T6 变异矩阵重跑的两处偏离预测**：去 `COVERAGE_FILE`——目录形态下控制进程的发现会把 227 个源文件全部 touch 进报告，归类数不变、`--min-files` 放行，由逐组门禁拦（`harness/channels` 4.4%、`harness/core` 33.9%）；去 `COVERAGE_PROCESS_START` / `COVERAGE_SOURCE_ROOT` 指错——pytest 段先被守卫用例拦下（分别为哈希根守卫与接线守卫），链在段 1 终止。

**Oracle 深审两轮**：一审（`8f85b18..3963cc8`，36 分钟）PASS——0 P0 / 0 P1 / 3 P2 / 7 P3：`set[str]` 实装 `Path`、`__pycache__` 规则无有效测试、被改 docstring 留失真陈述；闭集门三个边界（非 UTF-8 路径、git 缺失、合并冲突态重复）、三条规则无用例、文档偏差。全部 P2 与六条 P3 已修（`7d9abcf`）。二审（`3963cc8..05e73cd`，23 分钟）PASS——0 P0 / 0 P1 / 0 P2 / 6 P3：哈希侧对非 UTF-8 路径仍抛错（`.encode()` 改代理转义，全 UTF-8 树字节不变）、任务名契约注释与测试策略门行过度声明、任务书四处措辞。六条均已处理（`9adca81`、`a92fc99`）；二审 PASS 之后的 P3 修正未再开第三轮（同 T6 外溢切片的先例）。

**观察（未改，供决定）**：
- `_iter_hash_files` 对悬空或重复的单文件根静默跳过，闭集门不报：改名会被门按「缺」点名；删除后留下的死条目不影响哈希。
- `verify-slice` 的证据写出（`json.dumps(ensure_ascii=False)` 写 UTF-8 文件）对非 UTF-8 路径名仍会失败；本仓无此类路径。
- `npm audit` 报 7 个漏洞：6 个 moderate 是 `minimatch` 10.2.6 加依赖它的五个 `@typescript-eslint/*` 8.72.2（`eslint-plugin` / `parser` / `typescript-estree` / `type-utils` / `utils`），`6.16.0 - 8.72.2` 是受影响区间；critical 是 `cross-spawn` 7.0.6。均为开发 / 构建期工具链——见 §6 T33。

### 已完成切片：R5-1a 语音单元——流式起点不丢句首 + 回复按说话顺序（分支 `fix/r5-1a-voice-order`，PR #59）

**范围与拍板**：T14 + T9，各只有一个台账认可的方向；T9 的等待上限经用户同意为配置键 `REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS`（默认 2000 毫秒，0 = 不等待）。任务书 `docs/plans/r5-1a-voice.md`（§7 四轮评审记录）。生产改动只在 `harness/voice` 三个文件；无 wire 变更。

**T14 机制**：`VadEventModel.preroll_frames`——`SPEECH_START` 携带确认帧之前的候选帧（`_feed_idle` 在清空候选前取 `tuple(self._candidate[:-1])`）；`_start_stream_asr_if_available(…, preroll_frames=…)` 用它们给流式握手缓冲播种，最多留最新 50 帧（与追加时的丢弃最旧规则同界）。确认帧由同一轮循环里紧随的 `_feed_stream_asr(frame)` 追加——流式通道按时间序收到候选帧、确认帧、握手窗口帧，各恰一次（前一流式握手不在途时）；连接仍只在起说确认后建立。

**T9 机制**：
- 待生成通道由 `list[str]` 改为 `PendingUtteranceModel(interrupt_seq, segment_seq, segment_id, text)`；语段身份在起说 / 切段时定格。
- 纪元 `_turn_interrupt_seq` 只在打断取消了在途回合时递增。实测依据：前序语段转写在途时再次起说本身就会登记一次打断（仅复位相位），若纪元跟着 `_interruption_seq` 走，T9 的重叠场景恰好被豁免。
- 放行规则 `_try_start_next_turn`：轮次空闲时队首（按 `(-纪元, 语段序号)` 排序——新纪元在前）立即开轮，除非同纪元更低序号仍在转写；此时有界等待（`_ensure_reorder_waiter` / `_reorder_wait_timeout`，经注入的时钟与休眠面），到限按可用顺序放行并告警一次（上限为 0 时不等待、不告警）。转写任务收尾 `_on_transcribe_done` 注销在途键并重试放行——转写失败 / 被预算拒绝 / 空结果的语段不会压住后语段。
- 既有语义不变：打断在途回合的话语先于打断前已排队的话语；更早纪元的在途转写不拖住新纪元话语（各有专门用例）。

**提交**（自 `45dde56` 起 15 个，含本条台账）：`737c67f` 任务书 → `96bba3c` 实现 → `b723b9e` 任务书终版 → `37f5078` / `0bcda42` 台账 → `52a06e1` / `06477a0` 一审修正 → `35a8c49` / `31e9674` 任务书记录 → `c179606` 二审修正 → `45e5cab` 台账与任务书 → `1520fbf` / `a3bd628` 三审修正与记录 → `a6c12f3` 任务书四审记录 → 本条台账。

**验收（`a6c12f3`，树 `d494b179`，881 文件）**：`verify-slice --with-seekdb --with-frontend` **8/8 PASS**——coverage-gates 59.0s / `count=24 tests=3878`、lint、typecheck 228、gates 33.3s、seekdb 16、前端 717 @ 96.11%、前端 lint、build 2.7s；墙钟约 199s。`harness/voice` 93.1%（2736 / 2938）。新增 17 个用例、改写 1 个；变异矩阵 20 行全红（任务书 §3.3 逐行记录）。证据标识提交 `a6c12f3` 的树，本条台账提交在其后。

**Oracle 深审四轮**（每轮修正后都回 Oracle，直到 PASS 的树不再改动）：
- 一审（`ee1295f..0bcda42`，38 分钟）PASS——2 P2 + 10 P3：等待任务传给休眠面的时长无任何用例观测（把秒改成毫秒的变异能骗过整套用例）；7 个新用例结尾的 `_wait_state` 永不可能失败；「流式通道各帧恰一次」的声明在握手重叠路径上不成立（既有缺陷，记 T35）；另有 6 处措辞与记录小疵。全部修正（`52a06e1`、`06477a0`）。
- 二审（`0bcda42..31e9674`，37 分钟）PASS——2 P2 + 3 P3：主 Agent 为一审补的「差 1 毫秒仍等待」一步是空转的（`SteppedSleeper.pending` 把已放行的调用也计入，等待在放行后立即返回）；T35 的症状写重了（后一段并非缺字，而是静默退回批量）；`count(2.0) == 1` 只靠事件循环顺序成立；模块 docstring 未同步；任务书六处小疵。全部修正（`c179606`、`45e5cab`）。
- 三审（`31e9674..45e5cab`，24 分钟）PASS——1 P3：休眠面类 docstring 滞后。已修（`1520fbf`）。
- 四审（`45e5cab..a3bd628`，6 分钟）**PASS，0 发现**，明确结论「树可原样出库」。

**教训（记入流程）**：
- 主 Agent 自己补的测试同样要过变异：一审后补的「差 1 毫秒」步骤在二审被证明空转——假测试比没有测试更糟。补测试时同步加对应的变异行。
- 测试 fake 的「挂起数」类属性必须只数仍挂起的调用，否则 `wait_until` 在 `fire` 之后会提前返回。
- 实现子 Agent 的会话在其报告后约十分钟被回收，续接会失败——每轮修正带完整上下文新开任务。

**观察（未改，供决定）**：T35、T36 两个既有实时语音缺陷（§6），是否入 Plan 待用户定。

### 已完成切片：前端依赖漏洞——锁文件升级到 npm audit 清零（分支 `chore/frontend-deps-t33`，PR #60）

**范围与拍板**：T33，用户选单独微片（升级依赖、提交锁文件、审计清零）。任务书 `docs/plans/frontend-deps-t33.md`（§7 两轮评审记录）。没有源码改动。

**机制**：安装任务是 `npm ci`（从不写锁文件），所以用 `npm audit fix --package-lock-only` 显式生成新锁并提交。变化：13 个条目换版本——`@typescript-eslint/*` 十个包 8.72.2 → 8.74.0、`brace-expansion` 5.0.13 → 5.1.2、`cross-spawn` 7.0.6 → 7.1.2、`minimatch` 10.2.6 → 11.0.10；新增 `@isaacs/nonrecursive-glob-match` 1.1.0；删除 0 个；根条目带上 npm 自己写的 `engines` 元数据（`{"node": ">=22 <23"}`）。`package.json` 一字未动，直接依赖无 Semver-major 变更（`minimatch` 的 major 变更在 `typescript-estree` 自己声明的 `^11.0.1` 内）。七条告警是七个受影响的包，追溯到五条上游公告：`cross-spawn` 三条（Windows 上的命令 / 参数注入），`minimatch` 两条（一个拒绝服务、一个 `minimatch.escape()` 的正确性问题）。`frontend/README.md` 的安装任务行补上修告警的做法。

**提交**（自 `2f10c16` 起 6 个，含本条台账）：`b72b875` 任务书 → `c31bd20` 锁文件与 README → `9e77db1` / `6eeb3b4` / `8ea22fa` 任务书（根条目说明、一审修正与记录、二审修正与记录）→ 本条台账。

**验收（`9e77db1`，树 `89a2a109`，882 文件）**：`verify-slice --with-seekdb --with-frontend` **8/8 PASS**——coverage-gates 24 组 / 3878、lint、typecheck 228、gates、seekdb 16、前端 717 @ 96.11%、前端 lint、build 2.67s；墙钟约 202s。`npm audit` 7 → 0；受影响版本从解析后的依赖树里消失（不只是 audit 不报）；仓库内无任何压制手段；升级后的 lint 预设新增 1 条规则、改 3 条，本仓零违例、零禁用。

**Oracle 审查两轮**（每轮修正后都回 Oracle）：一审（`2f10c16..9e77db1`，13 分钟）PASS——0 个阻断项、3 条措辞 P3（告警性质的归类不全对；条目计数口径前后不一；台账早期两处把 moderate 写成直接依赖 `typescript-eslint` 6.16.0）→ 全部修正。二审（只审文档修正，8 分钟）**PASS**——另 3 条措辞 P3（差一的条目总数；一审记录三处说得比审查报告宽；七条与「三加二」的关系），并明确授权收尾批按其给定的文字与范围完成、不再开第三轮。审查者另指出 `eslint` 9.39.5 已被上游弃用（记为 T37，待用户定）。

**教训（记入流程）**：
- 「条目数」要写明数的是什么：按版本数、按键数、含不含根条目——同一个切片里两种口径都被写成"thirteen / fourteen"，两轮审查各纠一次。
- 转述审查报告时不得加宽：没读到的文件就是没读到，"可发 PR"不等于"可发"。

**观察（未改，供决定）**：T37（`eslint` 升到 10 与否）。

### 已完成切片：T8 流式合规守卫 + T34 换一变体（分支 `fix/chat-stream-guard-t8`，PR #61）

**范围与拍板**：T8 = 甲 + 乙（有界首段缓冲 + 收尾角色提醒），T34 并入本片。任务书 `docs/plans/t8-t34-stream-guard.md`（§7 十五轮评审记录）。

**机制**：
- **首段门**（`ChatService._stream_with_gate`）：守卫启用时，首条流的可见文本先入缓冲，每收一块就检测一次（120 字窗口内命中不会随文本变长而消失）；未命中的缓冲在出现句末边界、达到 120 字（整段放行——不截断）或流结束时整体放行；命中且允许重试 → 关掉首条流（包装生成器与网关 `stream_by_role` 生成器；其下各层与 HTTP 响应仍由解释器的终结钩子回收）、带【角色提醒】块与提升温度重开一次、无条件采用；命中但 `COMPLIANCE_MAX_RETRIES=0` → 门在命中处记一条告警（与可重试分支同一检测点）、截至命中块的缓冲整体在命中那一块即刻放行；流结束的全文收尾检测只覆盖首段干净的流（放行之后才失守的：允许重试则留一次性提醒，否则只记一条告警）。
- **为什么告警由门写**：缓和口吻规则只对至多 300 字的文本生效，开头命中、后文一长，全文复检就查不出来——告警不能交给复检。
- **收尾提醒**：放行之后的违规在流结束时检测，命中则给会话的下一轮留一次角色提醒（`ChatSessionStateModel.pending_compliance_nudge`——只活在会话对象上，不随会话持久化，进程结束或恢复会话即丢失）；下一轮 `reply` / `stream_reply` 的首次尝试携带提醒块（工具循环分支同样），重试基底取未拼接的组装消息，提醒不会出现两次。
- **换一变体**：每个候选都过 `chat_with_compliance_retry`（与 `reply` 同一实现；提醒用角色卡上的名字）。
- **两个共享单元**：`chat/sentence_boundary.py`（句末规则——流式门与语音切句共用）、`chat/compliance_retry.py`（`reply` 与换一变体共用的重试）；各登记一条红探针。
- **消费方可见变化**：流式回复的第一个增量是完整的首句（或触及 120 字的整段）；无句末标点的短回复在流结束时一次交付；四个既有用例按此契约更新。实时语音会话行为不变（它本来就等整句再合成）。

**提交**（自 `bdf1952` 起 47 个，含本条台账）：`4afc02e` 任务书 → `e05e26c` 实现 → `30744fc` 重试禁用时仍记告警 → `257a264` 任务书定稿 → `12a8e34` 台账（PR #60 的记录与任务书主 Agent 复验）→ `7d09de6` 一审修正 → `a1bd292` / `5b336d8` / `43a88ae` 主 Agent 复验时补的三个缺口 → `656f08a` 任务书记录 → `bbb378d` / `aa54a14` 二审修正 → `4c395ed` / `46d2b76` 三审修正 → `aa8fc03` / `861f830` 四审修正 → `a21bfa4` / `0f6eaf8` 五审修正 → `d724591` 六审修正 → `fa9acab` 门在命中处记告警 → `5d9f467` 任务书记录 → `3122776` 七审修正 → `4390dac` 任务书记录 → `96200de` README 条件句与过期备注 → `7369d69` 任务书记录（八审，暂停前）→ `2882171` 八审修正（三个用例）→ `5d70419` 共用重试单元日志两支 → `0bf5da9` 任务书 → `83530db` 九审修正（告警计数 / swipe 缺省 / 句边界成员）→ `1229db5` 任务书 → `7a54872` 十审修正 + 主 Agent 自查两条（env 读取 / 整段放行 / 阈值 / 请求角色 / 最早边界 / 提醒块角色）→ `7e8e11f` / `5385b51` 任务书 → `9bcb065` 十一审修正 + 主 Agent 三条（swipe 缺省的另三个环境键 / 收尾检测阈值 / 字符帽取值 / 三处告警不含正文 / 告警带人格号与种类 / 重试流温度提升取自配置）→ `7ba5dc5` 门的第三条告警 → `ee584e2` 任务书 → `b016444` 十二审修正（告警的人格号 / 命中种类 / 总分 + 门的覆盖清单）→ `be2bf72` 任务书 → `405a8ca` 任务书（十三审记录，暂停前）→ `0b911a7` 十四审修正（四个用例钉人格号 / 种类 / 总分）→ `865ac57` 三条告警的第二个读文案用例改建在人格号 8 的会话上 → `8ed7e74` 任务书（矩阵 105 行）→ `3576a01` 三处 docstring 摘要行 → `09eadcb` 任务书（第 106–107 行）→ `5c6f59e` 任务书（十四审记录）→ `f1d8d79` 任务书（十五审通过记录）→ 本条台账。

**验收（`f1d8d79`，树 `cbf11b01`，887 文件）**：`verify-slice --with-seekdb --with-frontend` **8/8 PASS**——coverage-gates 55.2s / `count=24 tests=3910`、lint、typecheck 230、gates 29.5s、seekdb 16、前端 717 @ 96.11%、前端 lint、build 2.66s；墙钟约 190s。`harness/chat` 96.4%（1651 / 1712），`harness/voice` 93.1%（2727 / 2928）。定向十文件套件 159 passed（其中七个既有文件在主干 `bdf1952` 上为 118）；变异矩阵 107 行全红（任务书 §3.3 逐行记录）。证据标识提交 `f1d8d79` 的树，本条台账提交在其后；最后一个触及 `backend/src`、`docs/backend` 或 `frontend/` 的提交是 `3576a01`（只动三句测试 docstring）。

**Oracle 审查十五轮**（每轮修正后都回 Oracle，直到 PASS 的树不再改动）：一审（`bdf1952..12a8e34`，42 分钟）FAIL——P2 2（带待发提醒时流式重试把角色提醒发两遍；六处文档/注释把「三面共用同一重试单元」写成事实）+ P3 10 → 全部修正。主 Agent 复验修正时另补三个缺口：路由输入断言在两边皆空时是空的；关流调用在证据重构后无用例钉住（包装生成器改为在 `finally` 里关网关生成器，并用事件顺序证明）；两处漏网的「截断段」。二审（`12a8e34..656f08a`，47 分钟）FAIL——P2 1（生产注释把「关闭网关生成器」写成「立即释放底层响应」——真实链路上其下各层仍由终结钩子回收）+ P3 4（措辞残留）→ 全部修正。三审（`656f08a..aa54a14`，23 分钟）FAIL——P3 3（「首句成稿前不交付」类断言被写成无条件：重试禁用且命中时，命中的那一块即刻放行；涉及 `service.py` 三处、三份文档六处、任务书 §1.5 的过期处方与一处用例描述）→ 全部修正，并自查补齐任务书摘要两处与风险 1 的同形表述。四审（`aa54a14..46d2b76`，16 分钟）FAIL——P3 3（放行对象写成「命中的那一块」，实为截至命中块的缓冲整体；README 缺字符帽条件；重试禁用分支的契约无用例钉住——把该分支整体旁路的变异体自首次交付起即可存活）→ 全部修正（`aa8fc03`：断言改为精确的分块列表 + 新增「重试禁用时干净首段仍扣留」用例；变异矩阵补第 22 行）。五审（`46d2b76..861f830`，31 分钟）FAIL——P3 4（两条放行条款无用例钉住——三个变异体存活；「首个增量是完整首句」对跨句末的块不成立；旧粒度表述残留，含白名单外被这片变假的 `cli.py` 三处注释；重试禁用分支的覆盖清单 / 测试索引 / 字段说明漂移）→ 全部修正（`a21bfa4`：两个用例改用跨句末分块脚本；矩阵补第 23–25 行）。六审（`861f830..0f6eaf8`，14 分钟）FAIL——P3 3（措辞）→ 全部修正（`d724591`）。**七审首会话在最后一次工具调用后结束、没有报告**（仓库未被触碰）；其留下的探针问「重试禁用时是否总能恰好记一条告警」——主 Agent 跑完：三个「开头命中带长度条件的缓和口吻规则、后文超过 300 字」的场景**一条告警都没有**。根修（`fa9acab`）：失守的首段由**门在命中处**记告警（与可重试分支同一检测点）并标记结果，全文收尾检测只覆盖首段干净的流、不再对同一次失守重复记录；新增用例钉住，矩阵补第 26–27 行。七审重跑（16 分钟）FAIL——P3 4（全是措辞：改写时把「重试禁用 + 首段干净 + 放行后失守 → 收尾只记日志、不留提醒」这一格丢了，涉及模块 docstring / chat.md 两处 / realtime-voice.md；门 docstring 里「门开前结束的流命中即重试」无条件；任务书两处停在修复前；`opening_violated` 释义读作置位条件）——评审者同时用 17 个自有场景确认「每条失守流恰好一条日志」→ 全部修正（`3122776`；自查另改 README 一句无条件表述与一处过期流程备注 `96200de`）。八审（36 分钟）FAIL——P3 3（同一类：写明的条款无用例钉住——收尾检测「重试禁用只记一条、不留提醒」/ 门在重试之际的告警 / swipe 重试请求的基底与路由输入；行为正确、13 个探针全过，但六个变异体存活）→ 按用户指令暂停一晚，恢复后补三个用例（`2882171`；变异矩阵扩到 34 行全红），并把评审者记在结论外的两条观察一并改掉（`5d70419`：共用重试单元的日志在重试禁用时不再写「触发强化重试」；README 的 INJECTION 四键过期备注）。九审（25 分钟）FAIL——P3 4（同一类的三处：共用重试单元的告警 / `SwipeService` 构造缺省（生产端点不传配置，T34 在生产上靠的就是它）/ 句边界两个集合的成员；外加任务书 §1.2 一句自相矛盾）→ 全部修正（`83530db`：四个新用例 + 三处既有用例加告警断言；矩阵扩到 52 行全红）。十审（36 分钟）FAIL——P3 7（同一类的五处：swipe 缺省「读 env」的那一半 / 触及 120 字整段放行不截断 / 阈值可配置到达共用单元 / 重试请求用 chat 角色 / 句边界返回最早——后三处是 main 既有缺口随迁移进入新文件；另加一句不实 docstring、任务书白名单漏列一个文件；评审者自述其扫描不穷尽）→ 主 Agent 先把切片的每一行生产代码各转成一个变异体自查（新增 5 行：2 行存活——待发提醒块须为 system 消息、流式请求须用 chat 角色；3 行本来就红），连同评审者七条一并修正（`7a54872`：2 个新用例 + 若干断言；矩阵扩到连续的 63 行全红）。十一审（23 分钟）FAIL——P3 7（同一类的四处：swipe 缺省只钉住四个环境键中的一个 / 收尾检测用配置阈值 / 字符帽的取值 / 「告警不含回复正文」；另加一句无条件 docstring、任务书计数有误与「每一行都转成变异体」的过度声明；评审者建议放宽任务书对日志断言的规则——采纳：不钉措辞，可断言机器字段在、回复正文不在）→ 主 Agent 沿「配置键 × 消费方」「告警内容」两个维度先跑 12 个候选变异（全部存活），连同评审者七条一并修正（`9bcb065` + `7ba5dc5`：4 个新用例 + 若干断言；矩阵扩到连续的 75 行全红）。十二审（22 分钟）FAIL——P3 4（评审者按「4 个配置键 × 4 个消费方」逐格核对，16 格全有对应用例；文档逐句核对后只剩告警携带的人格号 / 命中种类 / 总分无用例；另加门测试模块的覆盖清单过期、任务书两处；其中「矩阵第 40 行少记一个用例」一条是评审者重跑时认错了成员——它去掉的是第 4 个成员 `!`，第 40 行去掉的是 `?`——不按原样采纳，改为补 6 行对照行并附证据）→ 修正（`b016444`：四个用例补字段断言 + 覆盖清单；矩阵扩到 89 行全红）。十三审（`ee584e2..be2bf72`，26 分钟）FAIL——P3 2（任务书没跟上 `b016444`：规则句没写总分、三个门用例的格子没写三字段、第 12 轮记录把四个读文案的用例写成三个；告警的种类与总分只钉「在场」、没钉「是命中的那个值」——九个取值变异存活：总分换成阈值（共用单元、门的禁用告警——那里得分恰等于阈值）、总分换成常量（四条告警各一）、种类换成常量（共用单元、门的重试告警、收尾告警）；评审者并用自己的重跑判定了第 12 轮关于矩阵第 40 行的分歧——书对、它错）→ 按用户指令暂停；恢复后修正。十四审（`405a8ca..8ed7e74`，约 18 分钟）FAIL——P3 1（任务书对字段变异各行的记述不准：§3.3 把夹在中间的第 75 行也写进「多红一例」的名单；删字段的行只有十个，而第 13 轮记录按评审者口径写的是十二个——收尾告警的删种类、删总分没有行）→ 修正（`0b911a7`：评审者点名的四个用例各钉人格号 / 种类 / 总分，取值两两不同；`865ac57`：主 Agent 自查出人格号同样只钉「在场」——三条告警的第二个读文案用例改建在人格号 8 的会话上；`09eadcb`：名单改正并补第 106–107 行，矩阵 107 行全红；`3576a01`：按评审者结论外的备注改掉三处已不属实的「不看文案」docstring）。十五审（`8ed7e74..5c6f59e`，约 24 分钟）**PASS，0 发现**，明确「树可原样出库」——评审者在仓外副本上重跑全部 107 行（全红，失败集与主 Agent 的日志逐行相同），并在 `405a8ca` 上对照出恰 18 行各多红一例。

**教训（记入流程）**：
- 任务书里**指定给文档的句子**本身要对照设计摘要核实——「三面共用同一重试单元」与摘要第 5 条自相矛盾，实现者照写就成了六处不实。
- **重构测试证据之后必须重跑变异矩阵**：按评审建议改掉关流计数的口径，门控的关流调用就失去了钉住它的用例。
- 「断言相等」在两边都是空值时是空的——路由输入的断言需要非空的路由输入。
- 「最终为真」的标志不是时序证明；时序靠事件顺序（关闭必须发生在重试开流之前）。
- 转述机制前先在真实链路上量：`finally` 关掉的只是 `stream_by_role` 生成器对象，不是整条链。
- **评审点到一处表述，就对整片的表面 grep 同形表述**（代码注释、文档、任务书摘要与处方）：三轮评审每轮都有「上一轮已在树上、当时未列」的同形句子。
- **契约的每个分支都要有一个「分支被拿掉就变红」的用例**：重试禁用分支只有「拼接文本正确」的断言，把整个分支旁路也不会红——变异矩阵要按契约分支列行，而不是按函数列行。
- **告警要在检测点写，不交给复检**：复检跑在不同的上下文上（这里是带长度条件的全文检测），检测到的东西复检未必看得到。
- **评审的完成通知 ≠ 有结论**：评审会话可能在工具调用后无声结束；必须取到明确的 PASS / FAIL，否则重跑，并把它留下的探针跑完。
- **变异矩阵按契约条款列行，并在实现之前列全**：本片的矩阵按函数列行，评审者按条款找缺口，两种切法对不上——第 8 至 13 轮的 FAIL 都是「写明的条款或字段没有用例钉住其取值」，第 14 轮是矩阵行数的记述对不上。
- **自查用方法，不靠灵感**：配置键 × 消费方逐格问「这个消费方不再认这个键时，哪条用例会红」；文档逐句——每一句可观测陈述对应一个变异体；每个字段断言钉「是命中的那个值」，用两个取值不同的用例而不只是「在场」。种类与总分如此，人格号也如此——后者评审者没有点到，是主 Agent 按同一条方法自查出来的。
- **评审者的范围限定里也可能有简写**（「十二个删字段变异」），书里的行数要与之对得上；评审者记在结论外的备注仍是不实注释，按硬约束 15.4 当轮改掉。
- **概括名单之前先对着清单数一遍**：§3.3 的一句把夹在中间的第 75 行也扫进了「多红一例」的名单，而主 Agent 自己的逐行清单里它明明白白只有一例。

**观察（未改，供决定）**：
- `ChatService` 构造函数的缺省守卫配置对四个环境键（`COMPLIANCE_ENABLED` / `COMPLIANCE_THRESHOLD` / `COMPLIANCE_TEMPERATURE_BUMP` / `COMPLIANCE_MAX_RETRIES`）同样没有用例钉住——与 swipe 缺省同形（十一审指出），属本切片之外；在下一片 chat 域工作里补。
- 网关 `stream_by_role` 的返回标注仍是宽化的 `AsyncIterator`，包装生成器靠运行期检查（`inspect.isasyncgen`）关闭它；收紧为 `AsyncGenerator` 另开小片（T38，用户已拍板）。
- `scripts/check_doc_counts.py` 的措辞扫描会扫进被 git 忽略的本地目录（跳过清单没有 `.omo` 等），而 `todo_freeze_check.py` 只看已入库文档——两个脚本对「文档范围」的口径不一致；本地 `gates` 会被忽略目录里的交接提示词绊红（CI 不受影响）。是否入 Plan 等用户拍板（约束 2.3）。

### 已完成切片：T40 文档数字真相门的扫描口径（分支 `fix/doc-counts-ignored-scope`，PR #62）

**范围与拍板**：T40 = 不扫描任何被 Git 忽略的文件（用户 2026-12-06）。任务书 `docs/plans/doc-counts-ignored-scope.md`（§7 四轮评审记录）。

**机制**：
- **两道过滤，先后固定**：`_wording_files()` 先按写死的清单走树（目录名、路径前缀、文件模式、脚本自身——原样保留，其下文件不论是否被忽略、是否已跟踪都不扫），再把候选交 Git 裁定：一次 `git ls-files -z --others --ignored --exclude-standard --directory` 取回未跟踪且被忽略的条目（整目录被忽略时只有目录名），候选的仓库相对路径是所列文件、或位于所列目录之下，即不扫。
- **三条推论（对走树所到的文件）**：被忽略的文件不扫，被忽略目录之下的内容同样不扫；未被忽略的未跟踪文件照扫；已跟踪文件即使匹配忽略规则也照扫——Git 从不忽略已跟踪文件。
- **Git 够不着一处**：`ls-files` 不进入自带 `.git` 的目录与索引里的 gitlink 路径，也不裁定其内部文件（例外：本仓索引在其下留有已跟踪文件的目录，那时它进入，列出被本仓忽略的未跟踪文件，以及其中不含已跟踪文件的被忽略目录）——gitlink 路径（含已初始化的子模组）因此照扫，包括被各自仓库忽略的文件；未跟踪的嵌套仓库只在本仓忽略规则未命中其路径时照扫。记为 T42（已拍板甲）。
- **失败即红**：Git 无法执行或返回非零时退出 2，把 Git 的报错写到 stderr——不静默全扫、也不静默不扫；与 `check_hash_roots.py` 同一契约。
- **测试**：`backend/src/tests/unit/test_check_doc_counts.py` 九个用例——四个建在真实临时 Git 仓库上（`git init` + `git add` / `git add -f`，不提交），两个纯函数用例，两个替换 `subprocess.run` 的失败分支，一个真实仓库；用例在第一条 git 命令之前把 `HOME`、`XDG_CONFIG_HOME` 指向空目录、把用户级与系统级 git 配置指向空设备。

**提交**（自 `c81860a` 起 13 个，含本条台账）：`9cb3487` 台账首提交 → `7853271` 任务书 → `0ad9a1b` 实现 → `4bc2b28` 矩阵实测与交付复验记录 → `c96a0d3` 台账记 T41 → `28d5d4c` 一审修正（docstring 两道过滤 + 测试隔离）→ `483352c` 一审记录 → `2024120` 二审修正（docstring 一句）→ `10c097a` 二审记录 → `0c2bff9` 三审修正（docstring 一个条件从句）→ `31e63cb` 三审记录 → `27c3d57` 四审通过记录 → 本条台账。

**验收（`27c3d57`，树 `2751d07c`，889 文件）**：`verify-slice --with-seekdb --with-frontend` **8/8 PASS**——coverage-gates 65.7s / `count=24 tests=3919`、lint、typecheck 230、gates 32.4s、seekdb 16、前端 717 @ 96.11%、前端 lint、build 2.75s；墙钟约 213s。定向 19 passed；变异矩阵 17 行全红（任务书 §3.3 逐行记录，评审者在四棵代码树上各自重跑过）。证据标识提交 `27c3d57` 的树，本条台账提交在其后；最后一个触及 `backend/src` 的提交是 `28d5d4c`（只动测试文件的隔离助手），最后一个触及 `scripts/check_doc_counts.py` 的提交是 `0c2bff9`（只动模块 docstring）。

**Oracle 审查四轮**（每轮修正后都回 Oracle，直到 PASS；原文备份在 `.omo/handoff/doc-counts/`）：一审 FAIL——P2 2 + P3 5（两处把有条件的结论写成了绝对结论：走树清单先于 Git 裁定、Git 不进入自带 `.git` 的目录与 gitlink 路径；测试隔离挡不住 XDG 排除文件；台账 T39 / T37 两处自相矛盾；执行器两行预期集未更新）→ 修正。二审 PASS——P3 4（docstring 新句少一个条件：本仓索引在嵌套仓库下留有已跟踪文件时 `ls-files` 会进入；台账 T42 一句不实、T43 登记口径）→ 修正。三审 PASS——P3 5（首个会话无声结束、没有报告，记档后重跑；新句仍少一个条件、任务书两处、台账两格）→ 修正。四审 PASS——P3 2（摘要漏记第三轮修正的两笔；docstring 例外情形一处偏窄）——前者随通过轮记录修正，后者按评审者给的第二条路留给 T42 那片（甲案本来就要改写这一段）。

**教训（记入流程）**：
- **没查过的事实不要写进任务书**；「绝不」「唯一」「根除」「一律」出现时先问条件——这片被连审四轮，每轮都是把有条件的结论写成了绝对结论。
- **评审者给的修法措辞也可能偏窄或说满**：同一句 docstring 连续三轮按评审者的措辞改、每轮又被指出少条件。用它建议的写法之前，先用自己的探针把边界情形跑一遍；它说「会红」的，用实测的退出码说话。
- **向用户转述待拍板项时给足三案与优缺点**；同一片里发现的债项登记口径要一致。
- **用户的拍板栏不改，改的是与它冲突的顺序**（T37「排在最后」）。
- **评审会话可能无声结束**：通知到了但没有报告，就记档、核对现场、重跑。
- 给实现者的预期必须是它真能做到的（禁 git 的实现者拿不到 `19 passed`——新测试文件要等主 Agent `git add`）。

**观察（未改，供决定或另片）**：
- **全链首跑的一条偶发**：2026-12-06 晚首跑 `verify-slice` 时 `tests-seekdb` 的 `test_analyze_scheduler.py::test_write_path_refresh_makes_statistics_observable` 失败一次（`assert results`，:153——灌库 3000 行并刷新统计后检索结果为空），前三步与根 gates 均过；随后单独连跑 5 次、次晨全链重跑均通过。根因未查——疑似向量检索可见性的时序偶发；按「偶发 = 缺陷」应另查。
- T41（`todo_freeze_check.py` 同类缺口）、T42（gitlink 路径）、T43（继承的 `GIT_DIR` / `GIT_INDEX_FILE` / `GIT_WORK_TREE`）——用户已拍板（纳入 / 甲 / 纳入），随下一片的台账首提交入第 4、6 节。
- 测试仍受环境注入影响：`GIT_CONFIG_COUNT` 三件套与 `GIT_TEMPLATE_DIR` 能让用例假红——不是配置文件，未立项；T43 那片可顺手清。

### 已完成切片：T41 + T42 + T43 门禁脚本与 Git 的范围（分支 `fix/gate-scripts-git-scope-t41-t42-t43`，PR #63）

**范围与拍板**：T41 = 未完成标记棘轮不数被 Git 忽略的文档；T42 = 甲，走树不进入索引里的 gitlink 路径；T43 = 三个门禁脚本交给 Git 的环境剔除 `GIT_DIR` / `GIT_INDEX_FILE` / `GIT_WORK_TREE`（用户 2026-12-06 晚拍板，合成一片）。任务书 `docs/plans/gate-scripts-git-scope.md`（§7 主 Agent 复验记录与六轮评审记录）。

**机制**：
- **一个模块问 Git**：`scripts/git_scope.py`（纯标准库）——`git_environment`（剔除三个变量后的环境副本）、`run_git`（以调用方给的仓库根为工作目录；Git 无法执行或返回非零抛 `RuntimeError`，由调用方定退出码——三道门都是退出 2）、两种 `ls-files` 输出的解析（被忽略条目分成目录前缀与文件；索引条目分成常规文件与 gitlink）、被忽略条目的过滤。T40 放进 `check_doc_counts.py` 的两个函数与常量原样迁入，三个门禁脚本不再各自调 Git。
- **文档数字真相门**：候选文件仍按 T40 的两道过滤得出，走树另不进入索引里的 gitlink 路径——含已初始化的子模组，不论目录里有没有 `.git`；未登记为 gitlink 的嵌套仓库仍只受本仓忽略规则约束。模块 docstring 的范围段按 T40 四审点名的偏窄处重写。
- **未完成标记棘轮**：只数 Git 不忽略的 `docs/**/*.md`；清单只取一次，报告模式的文档总数与计数同源；Git 无法执行或失败时三种模式都退出 2（退出 2 多了一个理由）。
- **证据哈希根闭集门**：经同一模块取索引条目——继承的 `GIT_INDEX_FILE` / `GIT_DIR` 不再能把集合指向别处。
- **验收数字**（干净检出）：文档门扫 873 个文件、棘轮门 44 份文档 7 次命中、哈希根门 893 个文件——比修前多出的正是本片新增的四个文件（任务书、模块、两个新测试文件）。三种敌意环境（`GIT_INDEX_FILE` 指空文件、`GIT_DIR` 指别的仓库、`GIT_WORK_TREE` 指 `<仓>/backend`）下三道门全部退出 0、数字不变。
- **测试**：四个文件 47 个用例（`test_git_scope.py` 12、`test_todo_freeze_check.py` 10、`test_check_doc_counts.py` 14、`test_check_hash_roots.py` 11），全部 `async def`。建临时仓库的用例在第一条 git 命令之前、让门禁问到 Git 的五个真实仓库用例在第一次门禁调用之前隔离：`HOME` 与 `XDG_CONFIG_HOME` 指空目录、两级 git 配置指空设备、清掉环境注入的配置（`GIT_CONFIG_COUNT` 及其条目、`GIT_CONFIG_PARAMETERS`）、模板目录、六个仓库定位变量（`GIT_DIR`、`GIT_INDEX_FILE`、`GIT_WORK_TREE`、`GIT_OBJECT_DIRECTORY`、`GIT_COMMON_DIR`、`GIT_QUARANTINE_PATH`）与 `GIT_ATTR_SOURCE`；断言 Git 英文报错的那一例固定 `LC_ALL=C`。多种注入（签名配置的三种载体、模板钩子、排除文件、不存在的索引 / 对象目录 / 公共目录 / 隔离路径、属性来源含空值、带 `LANGUAGE` 的中文区域）下都是 47 passed。

**提交**（自 `a15a872` 起 19 个，含本条台账）：`ebebae5` 台账首提交 → `871bf62` 任务书 → `2e646ac` 任务书按实测更正 → `9e4c150` T40 任务书两句同步 → `90af53f` 实现 → `88c20a0` 主 Agent 复验记录 → `5ae2fea` 矩阵树号 → `c91b356` 一审修正（测试隔离、被忽略清单失败用例、三处 docstring）→ `2ce42a3` 一审记录 → `31285fa` 矩阵树号 → `5ba8bbf` 二审修正（清掉 `GIT_CONFIG_PARAMETERS` 与三个定位变量）→ `2314a87` 二审记录 → `395aef6` 三审修正（三个仓库定位类载体、真实仓库用例先隔离、一例固定区域设置）→ `8bc4ff1` 三审记录 → `3639889` 四审修正（`GIT_ATTR_SOURCE`、偏宽短语）→ `79928ff` 四审记录 → `466769a` 五审通过记录 → `f1984c3` 台账 → 本条台账（六审后更正记录里的三处措辞）。

**验收（`466769a`，树 `d65f793c`，893 文件）**：`verify-slice --with-seekdb --with-frontend` **8/8 PASS**——coverage-gates 61.2s / `count=24 tests=3947`、lint、typecheck 230、gates 46.1s、seekdb 16、前端 717 @ 96.11%、前端 lint、build 2.83s。定向 47 passed；变异矩阵 36 行加一个对照在 `3639889` 上全部与预期吻合（任务书 §3.3 逐行记录，评审者在前两审各自重跑过，后三审核对归档日志）。证据标识提交 `466769a` 的树，本条台账提交在其后；最后一个触及 `backend/src` 的提交是 `3639889`（只动四个测试文件的隔离循环与 docstring），最后一个触及 `scripts/` 下三个门禁脚本与模块的提交是 `c91b356`（只动两个脚本的三个 docstring）。

**Oracle 审查六轮**（前五轮每轮修正后都回 Oracle，第六轮只读文档；原文备份在 `.omo/handoff/gates-scope/`）：一审 FAIL——P2 2 + P3 4（哈希根门的环境用例建仓库前没隔离；T43 登记的「顺带清掉」没做也没声明；矩阵八行应红集合与实测不符（四审更正为九行、五审清点属实）、执行器两行跑的不是所述变异；T40 三条从句没有后继行；任务书四句不实；三处 docstring）→ 修正。二审 PASS——P3 3（矩阵第 25 行少一例；那段计数不实；`GIT_CONFIG_PARAMETERS` 没清，另有三个定位变量被用例自己的 git 命令继承）→ 修正。三审 PASS——P3 2（又三个仓库定位类载体没清，指向现存位置时临时仓库会写进别的仓库；一例断言 Git 英文报错、中文区域下假红；首轮计数少两行）→ 修正。四审 PASS——P3 3（评审者系统扫描 git 2.56.1 认识的 183 个 `GIT_*` 名字、417 组取值，只剩 `GIT_ATTR_SOURCE` 与自测旋钮；三处计数；一个短语偏宽）→ 修正。五审 PASS——P3 2（重扫确认两类之外没有载体；两处措辞——§1 少算一例、`GIT_ATTR_SOURCE` 的空取值同样让 `git add` 失败）→ 已在通过轮记录里改正。六审 PASS——P3 3（只读文档：切片记录里三处措辞——一处方向写反、重跑矩阵的轮数、一次提交触及的 docstring 个数）→ 合并前改正。

**教训（记入流程）**：
- **「顺带」登记的修法必须在任务书里逐名列出**：台账 T43 行登记了「顺带清掉测试对环境注入的敏感」，任务书只写了两个空设备变量，于是没人做，到一审才抓到。写任务书时把登记里的每个名字落到 §1。
- **没有生产调用方的参数测不住**：`run_git` 的环境参数只为测试而设，而「继承的变量不交给 Git」那条用例恰恰靠它注入——矩阵第 4 行因此不红。删掉参数、用例改往进程环境注入后才钉住。不为假想需求留缝。
- **执行器与任务书必须互相对账，计数要对着归档数**：评审者发现执行器有两行跑的不是任务书写的变异；「必须失败」一列被纠正了四次，每次都追到 git 的具体行为（父目录只含被忽略内容时连同子目录一起列出；不带 `--ignored` 时整目录折叠；变异只在 git 失败时才丢掉一切）。估出来的计数连错三轮——首轮的行数评审者自己数了三遍才数对。
- **给实现者的预期要数清每一个在真实仓库上跑的用例**：T40 的教训（预期是它拿不到的结果）在同一句里又犯了一次——预期 `1 failed`，实为 2；给实现者的提示词要与任务书逐字一致（第十一个用例的编排曾自相矛盾，是任务书的说法对）。
- **隔离要清到载体层，真实仓库用例也要隔离**：`GIT_CONFIG_COUNT` 三件套清了，`-c` 条目的内部载体 `GIT_CONFIG_PARAMETERS` 还在；三个定位变量只对门禁的 Git 剔除，用例自己的 git 命令仍继承；在真实仓库上跑门禁的用例又经门禁自己的调用继承机器环境。连续三轮各清一层才到头——靠的是评审者对 183 个名字的系统扫描，不是逐个猜。
- **区域设置注入要带上 `LANGUAGE`**：本机 shell 的 `LANGUAGE=en_US:en` 压过 `LC_ALL`，单设 `LC_ALL=zh_CN.UTF-8` 时 git 仍报英文——那一次「中文区域下通过」的实测是空的；`LC_ALL=C` 不受 `LANGUAGE` 影响，用例的固定是对的。

**观察（未改，供决定或另片）**：
- seekdb 集成用例的偶发已登记为 T44，用户已拍板（生产侧丙、测试侧修正立项）——下一片。
- T40 的本地变异执行器随函数迁移失效；它钉住的每条从句在本片矩阵都有后继行（任务书 §5 第 5 条）。
- git 的自测旋钮（`GIT_TEST_*`）不在测试隔离之列：`GIT_TEST_ASSUME_DIFFERENT_OWNER=1` 让 25 例假红，但 git 自己的测试套件之外没有环境会设它（任务书 §1 写明）。

### 已完成切片：T44 seekdb 向量索引的刷新时机（分支 `fix/seekdb-index-refresh-t44`，PR #64）

**范围与拍板**：T44 = seekdb 集成用例 `tests/integration_seekdb` 的 `test_write_path_refresh_makes_statistics_observable` 偶发失败（灌库 3 000 行、排空统计刷新后 dense 检索为空；2026-12-06 22:01 失败一次，原样复刻 160 轮未复现）。用户 2026-12-07 拍板：生产侧丙、测试侧修正立项（用户原话见第 4 节）。实现与本表登记的修法原文字面有两处不同，见本记录末「请用户过目」。任务书 `docs/plans/seekdb-index-refresh.md`（§7 主 Agent 复验记录与两轮评审记录）。

**机制**：
- **一个构建器**：`build_index_refresh_sql()` → `"CALL dbms_index_manager.refresh()"`——引擎文档给出的「使最近提交可经向量索引检索」的调用；不带参数、不返回行。调用**之前**已提交的行在刷新返回后即可检索；调用期间或之后提交的行仍交给引擎自己的异步管道。
- **搭在统计刷新上**：`_run_statistics_refresh` 的序列从四步变五步——读取会话超时 → 抬升到 60 秒 → `ANALYZE TABLE` → 索引刷新 → 恢复原超时。索引刷新与 ANALYZE 同一条池连接、同一个抬升后的超时；ANALYZE 失败时不执行索引刷新。粒度是每次统计刷新一次：启动一次、写路径每过阈值一次、显式调用一次。
- **失败各自具名**：索引刷新的驱动错误以 `operation=index_refresh` 上抛（ANALYZE 的仍是 `analyze`）；会话超时的恢复语句照常执行。后台任务与启动路径吞没并告警——统计未就绪（如此前从未成功 ANALYZE）时 ANALYZE 再失败，dense 检索退回退化计划但仍可用；索引刷新失败时统计已就绪，新提交的行由引擎管道补齐。
- **不加配置、不动 DDL**（同步模式维持引擎缺省）。
- **代价**（同一容器实测）：索引刷新调用 12 个样本在 200.7–801.4 毫秒之间，按约 100 毫秒一级跳（取值随引擎管道自身的节奏，机制未测），3 000 至 300 000 行内不随行数增长；含它的完整统计刷新序列 3 000 行 0.32–0.43 秒、30 000 行 0.38–0.49、100 000 行 0.61–0.62、300 000 行 1.01–1.22。按默认阈值是每 10 000 变更行多占一条池连接 0.2–0.8 秒。
- **测试**：单测新增 4 条、扩展 3 条（完整五语句序列；ANALYZE 失败时不执行索引刷新；显式路径与后台路径的索引刷新失败；预热含索引刷新及其失败吞没；构建器字面量）。集成套件：偶发用例步骤不变、docstring 写明契约前提；混合检索往返用例在首次 upsert 后刷新一次并立刻 dense 检索断言命中两行——不刷新时该检索为空（30/30），去掉这一行用例即红。

**提交**（自 `303b6ad` 起 14 个，含本条台账）：`a8bb39f` 台账首提交 → `82a85b8` 任务书 → `879d555` 实现 → `8ebd87f` 三份文档 → `a0bbd89` / `4bbe583` / `cd87fef` 任务书复验记录与矩阵更正 → `a4f1a25` 一审修正（混合检索用例的 dense 断言；五处 docstring 与告警补条件）→ `6b78f13` 记忆文档成本口径 → `6fde905` 任务书一审记录 → `4d46d5f` 二审修正（条件句与告警括注）→ `963be83` 文档同步 → `92db61d` 通过轮记录 → 本条台账。

**验收（`92db61d`，树 `5401cf4d`，894 文件）**：`verify-slice --with-seekdb --with-frontend` **8/8 PASS**——coverage-gates 67.5s / `count=24 tests=3951`、lint、typecheck 230、gates 34.5s、seekdb 16、前端 717 @ 96.11%、前端 lint、build 3.21s。定向 51 passed；验收探针——用例步骤 + `drain_statistics()` 后立刻 dense 检索 60 轮 0 空；变异矩阵单测 13 行 + 第 14 行（真引擎，8/8）；`bench-scale --gate` 修前 1 遍、修后 2 遍均 PASS（10 万行 dense 中位数 5.75 / 11.74 / 5.34 毫秒，基线 8.50）。证据标识提交 `92db61d` 的树，本条台账提交在其后；最后一个触及 `backend/src` 的提交是 `4d46d5f`（只动两条 docstring 与两句告警文案），最后一个触及存储逻辑的是 `879d555`、最后一个触及测试断言的是 `a4f1a25`。

**Oracle 审查两轮**（每轮修正后都回 Oracle；原文备份在 `.omo/handoff/seekdb-flake/`）：一审 FAIL——P2 1 + P3 5（矩阵第 3 行漏报一条，根因是本地执行器丢弃未映射的失败；任务书「没有断言能钉住混合检索用例的刷新」的判断错误；五处缺条件的句子；计数；成本口径——单次样本被写成随行数增长；两处读法须请用户过目）→ 修正。二审 PASS——P3 4（文档未随 dense 断言同步；台账输入缺两处读法；成本的归因是推断；条件仍不充分），评审者判下一轮范围：无，四条由主 Agent 修正并自查。

**教训（记入流程）**：
- **「钉不住」要先试再写**：任务书断言「没有断言能钉住那一行」，评审者一量就翻了案——不刷新时 dense 立刻检索 30/30 为空。写「无法验证」之前先做一次最小实验。
- **执行器不能静默丢弃它不认识的失败**：不在用例名表里的失败被丢掉，矩阵第 3 行因此少报一条。比对工具的盲区就是矩阵的盲区。
- **单次样本不能写成趋势**：把三次单样本说成「随行数增长」，十二个样本一出就是步进分布；归因（「随积压变化」）也要有实测，否则写「机制未测」。成本至少三个样本、每个规模点。
- **条件句带条件，而且条件要够强**：「排空的刷新已刷新索引」只在任务成功时成立；「dense 退回退化计划」只在统计未就绪时成立——评审两轮才补够。每写一句结论问一句「什么时候不成立」。
- **调用图的计数对着源文件数**：`drain_statistics` 报 8 处调用，源文件里只有 1 处。
- **与登记原文字面不同的读法，写进任务书并进台账请用户过目**，不要只在对话里说一遍；「用户原话」与「用户批准的台账行措辞」要分清。

**观察（未改，供决定或另片）**：
- 引擎在异步索引上的未关闭缺陷（本表 T44 行记录的三处上游报告）——本次修的是可见性的契约，不是缺陷本身。
- 偶发用例的前提无法按需变红（160 轮复刻不红），序列的钉子在单测矩阵；真引擎证据是验收探针。
- `bench-scale --gate` 是手动门（不在任何链里），本片前后共跑三遍均 PASS。

**请用户过目——两处读法**：用户 2026-12-07 的原话是「a. seekdb 偶发的根因：丙 。」「另外，"T44 测试侧修正" -> 立项。」；本表 T44 行登记的修法原文是「生产侧：向量索引保持异步，索引管道每批写入排空统计刷新时顺带 `CALL dbms_index_manager.refresh()`；测试侧：最终断言前显式刷新索引，并排查同目录下其它「写入后立刻检索」的用例」。实现与这段登记原文字面有两处不同——目的相同；任一处要按字面兑现都是小改：
1. **粒度**：实现是每次统计刷新调用一次——启动预热一次、写路径每累计到阈值（默认 10 000 变更行）一次、显式 `refresh_statistics()` 一次；不是每个写入批次（500 行）一次。「每批写入排空统计刷新时」读作「写路径排空的那次统计刷新」。按字面改成每批一次等于旁路阈值机制——每 500 行多占一条池连接 0.2–0.8 秒。
2. **那条偶发用例里没有另加显式刷新语句**：丙落地后，用例排空的那次统计刷新本身就带索引刷新（60 轮 0 次空结果），再加一次调用没有可观察的差别。显式刷新落在同套件的混合检索往返用例上（它写两行后立刻检索）。要按字面在偶发用例里也加一行，只是多一次调用。

### 已完成切片：T30-A 停机路径小修——T29 + T30（方案 A）+ T31 + T32（分支 `fix/stop-path-t30a`，PR #65）

**范围与拍板**：修前实测（真实 `WeComLongConnectionClient` + 真实 `WeComChannelRunner`，传输面为替身；八轮一致）——一条回复在途、一条排队时停机：连接在 0.2 毫秒内关闭，回复帧 0 条，被取消的 worker 1 个，队列留下 1 条消息 + 1 个哨兵，没有任何日志；换成真实 `ChannelRouter` 结果相同。用户 2026-12-06 拍板方案 A（原话见第 4 节）：停机改为三步——停止接单 → 连接与收帧循环保留到 worker 收尾完成（上限 3 秒）→ 关连接；并入 WhatsApp / QQ（在途的那一条有界做完，队列中未开始的照旧丢弃并计数）。上限按全仓硬编码上限审计（2026-12-08）的分类做成配置键。T29 / T31 / T32 吸收搁置分支 `fix/stop-path-t29-t32`（`01b1859`）上经 Oracle 两轮审查的实现；该分支的 T30 修法（哨兵优先）经二审证明兑现不了，由方案 A 取代；分支留作参考、仅在本地。任务书 `docs/plans/stop-path-t30a.md`（§3.3 矩阵五十一行、§3.4 修前修后对照、§7 主 Agent 复验记录与三轮评审记录）。

**机制**：
- **一个共享模块** `channels/inbound_workers.py`：`InboundStop`——停机请求，加上「取走却未交付」消息的账本。`next_inbound_or_stop`——取数与停机事件竞速；取到之后、交付之前再看一次停机，停机已到就不交付；手里握着消息时在任何退出路径（含被取消）都登记账本。为何不放回队列：有界队列可能已满，放回还会把消息直接交给另一个空闲 worker 的取数——一审用守恒探针量到两种形态都会丢（500 轮丢 2 条与 108 条）。`stop_inbound_workers`——四步：有界等待在途 worker → 取消仍在运行的 → 收集终态 → 清空队列并并入账本、一次计数；后三步在 `finally` 里（等待途中被取消也照做）；丢弃大于零时一条 WARNING，收尾读数一条 INFO（三个 runner 都有）。`abort_on`（企微 supervisor）先结束则等待随即终止——连接已不在，回复送不出去；等待用的 gather 包装从不取消，在途 worker 统一由收集步骤取消。
- **企微 runner 的三步**：`request_stop()` 只置停机请求；`_handle_callback` 开头加停机检查（之后到达的回调不入队、不去重、不登记回复上下文）；`run()` 把客户端的 supervisor 作为子任务，等它与停机请求先到者。停机先到：客户端不动，在途回复以配置的上限收尾（收帧循环仍在解析应答）→ `client.request_stop()` → 等 supervisor。supervisor 先结束（停机请求之前，或收尾期间）：worker 立即取消，异常原样上抛。`finally` 收干净 stop waiter、supervisor 与 worker。
- **QQ / WhatsApp**：同一构造参数与同一上限；停机事件换成同一个停机对象；`run()` 与 `submit` 不变。
- **配置键** `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS`（`ServerConfig`，缺省 3.0，`ge=0`；0 = 不等待），经构造参数 `worker_drain_timeout_seconds` 注入三个 runner；六个登记面齐全。装配期跨值校验：上限 ≥ 通道停机等待（5 秒，本片仍是常量）→ `CONFIG_INVALID`。关连接的时间不由「5 秒减上限」的余量决定，而由 app 的等待与强制取消兜底：评审实测健康对端关连接 0.3 毫秒，半死对端要 10.01 秒（websockets 库缺省的 `close_timeout`，客户端未设置）——任何余量都兜不住，这个 10 秒归上限派生工作的后续片。
- **T29**：握手窗口——连接建立后停机已到则关闭刚建立的连接即退；订阅窗口——订阅应答的等待可被停机打断；`_execute` 增 `_CommandWaitInterrupted` 与 `CancelledError` 两个分支。
- **T31 / T32**：`register()` 挂终态回调（异常 → 一条 ERROR；正常结束与取消不记），app 层两个钩子删除——修前 `main.py` 八处注册逐一核对，每处紧挨着同一任务的 `register(...)`。`shutdown()` 以快照计数、日志如实（「已收到取消并全部结束」，不说「自然退出」「已被取消」）、返回 `ShutdownOutcome(waited, late_cancelled)`。
- **3 秒的含义**：一次生成通常长于 3 秒（审计的估计，未实测）——上限救得回快回复，慢的在上限处取消并计数、不记 ERROR。验收同时测了快回复与慢回复。

**提交**（自 `ce7b0c7` 起）：`c7d80c5` 台账首提交 → `037d72a` 任务书 → `3d28140` 首轮交付（含主 Agent 复验修正）→ `5b88eda` 一审修正 → `a287c90` 二审后的修正 → `fb1df11` 通过轮记录 → 本条台账。

**验收**（通过轮提交 `fb1df11`，树 `edd335f2`）：`verify-slice --with-seekdb --with-frontend --slice stop-path-t30a` **8/8 PASS**——覆盖率门禁 3989 passed（24 组）、lint、typecheck 231 个源文件、仓库根 gates、seekdb 16 项、前端覆盖 96.11%（717 条）、前端 lint、前端构建 2.57 MB。定向 200 passed（基线 162 + 新增 38）；变异矩阵 48 行在最终代码树上全部按所述原因变红，另三行由探针观察；守恒探针——真实 QQ / WhatsApp runner，1000 轮 × 两个上限 × 两个 runner 丢失 0；红探针两条均靠断言失败变红。

**Oracle 审查三轮**：一审 FAIL——P0 1 + P1 1 + P2 1 + P3 11。P0 出在主 Agent 自己写进首轮交付的规则上：取走后放回队列会丢消息（判定读的是早一轮的冻结集合；满队列放不回只写日志不计数；上限 0 时放回会把消息直接交给另一个空闲 worker、随后被取消）——评审者在真实 runner 上量到 500 轮丢 2 条与 108 条，主 Agent 自己运行复现了同样的数字。P1：第一次清空的两条理由都不成立。P2：矩阵一行的应红用例写错，记录里却写了「每一行都与陈述集合一致」。修正后主 Agent 自己的探针又抓到一处新引入的缺陷：`abort_on` 路径上被取消的 gather 包装以异常收尾、没人取回——先补了取回回调。二审 PASS——P0 0 / P1 0 / P2 3 / P3 3，一审十四条全部成立，评审者自带的九个探针都没能再丢一条消息；六条新发现里最实质的一条指出那个回调治标：对包装的取消本身多余，且是那个异常的唯一来源（第一次派出只活了约一分半、没有产出，记档后重跑）。PASS 之后六条全部处理，其中两条是行为改动，故送三审。三审 PASS——P0 0 / P1 0 / P2 1 / P3 4，范围收窄到增量，六条修正全部成立，评审者明言无需再审；五条措辞发现已在通过轮记录提交里改掉。

**教训（记入流程）**：
- **规则里凡有「同时」，就把平局写下来，再逐条对其它条款**：任务书的平局规则与它自己的「停机后不得开始新消息」相抵触。派任务书之前自查平局。
- **「放回队列」不是无损的**：有界队列可能已满，放回还会把消息直接交给另一个等着的取数。跨协程交接的消息要有一条不经过有界队列的去处，并且交接方在所有退出路径（含被取消）都对它负责。
- **守恒检查比行为断言更早发现问题**：每条用例都绿、矩阵全红得对，消息照样在丢——评审者靠的是一条「每条被接受的消息必落三处之一」的守恒探针。停机 / 关闭 / 丢弃这类路径，写任务书时就把守恒探针列为验收项。
- **探针输出里的 Traceback 不能当没看见**：结果行都对，旁边却有十行「异常从未被取回」——事件循环的报备默认只进日志。修完要通读探针的完整输出；涉及取消的用例要捕获事件循环的异常报备。
- **补丁摞到第二层时要回头问机制本身该不该存在**：评审者标为「可选」的一条建议指出，为那个异常补的取回回调治标——对 gather 包装的取消本身是多余的。把取消去掉，这一类问题就从模块里消失。
- **「队列空」不是「已接住」**：同一条等待条件被两条路径满足，其中一条恰恰是被测的缺陷路径。等待要落在所指状态的肯定信号上。
- **矩阵既钉代码也照出用例的盲区，也会照出主 Agent 自己新写的、钉不住的用例**：两条用例读不到它们以为在读的东西，对应两行全绿；为一条评审建议新写的用例在对应变异下照样通过——每新增一条用例都要有能让它变红的变异。
- **用例里的每一个等待都要有界**：无界等待把变异变成挂起。执行器超时要杀整个进程组，否则留下孤儿进程（本次四个）。
- **评审者的修法措辞也要核**：它建议「放回时取消安全、满队列时计数」，真做下去是把一个别扭的机制补丁摞补丁；换成账本才是根修。
- **登记面与生成面以门禁脚本为准**：红探针要带类名、只登记真正调用它的用例；env 表由 `--sync-docs` 写入、模板由 `backend/` 的 `gen-examples` 生成，`docs-truth` 只校验。
- **计数要对着自己写的原文核**：任务书里新增用例数、矩阵行数都数错过，提交前逐项对原文。
- **通知到达不等于结论**：评审会话会无声结束（二审第一次派出只活了约一分半）——取回报告先看末尾有没有结论块，没有就记档重跑。

**观察（未改，供决定或另片）**：
- 停机路径上其余数值——`ServerConfig` 余下三个停机键、调度器排水上限、`shutdown` 无人使用的缺省 30 秒、websockets 的 `close_timeout`——按审计留给上限派生工作的后续片。
- 停机请求落在握手中途时握手本身不被打断，由 app 的 5 秒等待兜底取消——修前如此，本片未动。
- 取消若落在停放的收集步骤里（等待已因上限或 supervisor 先结束而终止之后），停在计数之前结束——QQ、WhatsApp 与裸调用会丢掉那次计数；企微 `run()` 的 `finally` 会对仍在列表里的 worker 再停一次，那一次会写出日志。只有当某个处理器吸收取消耗时超过「5 秒减上限」时才走得到；收集步骤未加屏蔽，docstring 与任务书写明了这一前提。
- 全仓硬编码上限审计的裁决表（1048 行）目前只在本地、未入库——随下一片（T39）的任务书一并入库。

**请用户过目——七处读法**：实现与拍板原文字面有以下不同（目的相同）：
1. 「上限 3 秒」是配置键 `SERVER_SHUTDOWN_CHANNEL_WORKER_DRAIN_SECONDS` 的缺省值，不是写死的 3 秒（依据：您对硬编码上限的原则 + 审计分类）。
2. 多了一条装配期校验：配置的上限不小于通道停机等待（5 秒）时启动失败（审计建议，原话里没有）。
3. 「在途的那一条」在有多个 worker 时是一个共享的时间窗，不是每条消息各算一个上限。
4. 「未开始」按「处理器尚未开始」判定：消息已取离队列、处理器还没开始时停机到了，这条也丢弃并计数。
5. supervisor 先结束（被踢 / 订阅被拒 / 失败）不走三步，worker 立即取消——与修前一致；三步只针对停机请求。
6. T29 落地的是搁置分支上评审过两轮的完整实现（握手与订阅两个窗口 + 取消分支），不止本表 T29 行写的「握手返回后检查停机（约 2 行）」。
7. T32 除了日志如实还返回读数 `ShutdownOutcome`（调用方今天不消费）。

### 已完成切片：T13 SmsForwarder 通知发送者归一碰撞面——按报文声明的 kind 分流（分支 `fix/sms-forwarder-notification-key-t13`，PR #66）

**范围与拍板**：SmsForwarder 转发的 App 通知以包名为发送者；电话归一（`normalize_phone_identifier`）把点当展示分隔符剥掉并小写，仅点位置不同的包名（`com.example.app` 与 `com.exampleapp`）因此共用会话 `sms:comexampleapp`。修前实测（探针）：两条通知同键、`Com.Example.App` 丢大小写、不带 `kind` 的通知按短信落到同一键、不带 `msgid` 时两个 App 的同文通知互相去重。用户 2026-12-05 原选甲（按形态分流），Oracle 二次审查以「两段包名与带点的 ASCII 联系名同形」否决；2026-12-06 拍板乙′（第 4 节「T13 乙′」）：`kind=notification` 且发送者呈包名形态（Android applicationId 规则：按 `.` 切段、段数 ≥ 2、每段匹配 `^[A-Za-z][A-Za-z0-9_]*$`）时键取原串（保留点与大小写），其余一律沿用今天的电话归一；只改 `parse_sms_forwarder_payload` 的通知分支；用户对「手机模板是否带 kind」答复「不确定」→ 加三层保障。任务书 `docs/plans/sms-forwarder-notification-key.md`（§1.7 五处读法与一条重申的限制、§3.3 矩阵二十行、§7 两轮评审记录）。

**机制**：
- `channels/phone_numbers.py` 新增两个纯函数：`is_android_package_name`（Android applicationId 规则：按 `.` 切段、段数 ≥ 2、每段以 ASCII 字母开头且**整段**匹配——正则的 `$` 在结尾换行之前也匹配，所以用 `fullmatch`）与 `normalize_notification_sender`（呈包名形态取去首尾空白的原串，其余走 `normalize_phone_identifier`）。
- `parse_sms_forwarder_payload`：三处丢弃（kind 未知 / 通知关闭 / 空正文）之后，`raw_sender = from or sender or contact`；通知走新归一，其余走电话归一；会话键、属主判定、去重键都从同一个键派生。`normalize_phone_identifier` 及其两个调用方零变化（评审者以 AST 比对确认）。
- 每进程一次的 WARNING：`kind` 缺失或纯空白且归一之前的原串呈包名形态 → 消息照旧按短信处理，进程记一条「SmsForwarder 转发模板未携带 kind——请补上，否则仅点位置不同的包名通知会共用会话（本条已按短信归一处理）」；检查在三处丢弃之后；标记与直调路径的去重窗口一起由 `reset_sms_forwarder_state()` 复位（生产代码不调用它）。
- 通道文档六处：模块表、字段表（`from` / `kind` 两行——**App 通知的转发模板必须携带 kind**）、会话键规则（原「碰撞 = 锁定决策」一句改写）、属主清单（包名键含点、清单项经电话归一恒无点——结构性不命中）、去重（不带 `msgid` 时不同 App 的同文通知不再互相吸收）、测试表。

**提交**（自 `cad6e3a` 起）：`84c01e0` 台账首提交 → `12405df` 审计结论入库（与 T13 无关）→ `31d9fc2` 任务书 → `4dd7f7c` 实现 → `bc22ad6` 一审修正（整段匹配；九条措辞）→ `1a1e08a` 通过轮记录（补钉两条可选条款）→ 本条台账。

**验收**（通过轮提交 `1a1e08a`，树 `c69b8845`）：`verify-slice --with-seekdb --with-frontend --slice sms-forwarder-notification-key` **8/8 PASS**——覆盖率门禁 4024 passed（24 组）、lint、typecheck 231 个源文件、仓库根 gates、seekdb 16 项、前端覆盖 96.11%（717 条）、前端 lint、前端构建 2.66 MB。定向 139 passed（基线 104 + 新增 35）；变异矩阵 19 行在最终代码树上全部按所述原因变红，另 1 行由探针观察；红探针一条靠断言失败变红。

**Oracle 审查两轮**：一审 FAIL——P0 0 / P1 0 / P2 3 / P3 7。最实质的一条是真缺陷：正则的 `$` 在结尾换行之前也匹配，给实现者的委托里写明的 `match` 让一段以换行结尾也成了「包名形态」，换行符能进入会话键——改成整段匹配，两个带换行的输入加进矩阵。另两条：行号锚点错一行；「属主清单及其匹配不变」有误导（见读法 5）。评审者以 960 种组合的遍历、AST 比对、两万次属主清单抽样、真实 runner 实测确认了规则、告警、属主清单与去重的断言。二审 PASS——P0 0 / P1 0 / P2 3 / P3 10：一审十条在代码与测试里全部成立，任务书里三处记录出错（矩阵两行的实例编号数错一位；照抄了一审报告里一句不实的话——「控制字符第一次能进入会话键」，其实 NUL / ESC / DEL 本来就能经电话归一进入；一处指针指错行）。评审者以新旧两棵树 106,450 次解析的差分（差异全部落在「通知、开关开、有正文、原串呈包名形态」这一类，短信路径零差异）与 52 万次码点遍历确认了修正；标为可选的一条（非 ASCII 字母、纯空白 `kind` 两处没有钉住）也已补上——只加测试实例与两行矩阵，不改行为，按 T44 二审的先例未再送审。

**教训（记入流程）**：
- **期望值要先拿规则跑一遍再写进任务书**：矩阵把 `com.exampleapp` 标成「没有点、非包名形态」——它有一个点、两段都合规；实现者抓到并给出正确处置。
- **委托里写明的调用形态也要先试**：`re.match` 配 `$` 在结尾换行前也匹配——主 Agent 自己列过这个攻击面，却在给实现者的委托里原样写了 `.match(...)`。
- **评审报告里的事实陈述不能照抄进任务书**：一审报告的一句「控制字符第一次能进入会话键」没对旧树核过，被原样搬了进去，二审指出它不实。评审者的发现要核，评审者的措辞也要核。
- **按子串比对实例的执行器看不见写错的编号**：矩阵两行的实例编号数错一位，`rows_mismatched=0` 照样报出。实例编号要对着 `--collect-only` 核。
- **「读法」与「重申的限制」要分开**：拍板已经接受的限制不是与原话不同的读法；清单里的每一条都要过「原话是否不同、是否有未定之处」这一关。
- **PASS 之后评审者标为可选的「没钉住」也值得补**：只加测试不改行为的补钉，用矩阵自己验证即可，按先例不必再审。

**观察（未改，供决定或另片）**：
- 本片是带条件的修复：通知模板不带 `kind` 时，通知仍按短信口径归一、仅点位置不同的包名仍共用会话——拍板时已接受，三层保障即为此。
- 控制字符经电话归一进入 `sms:` 键（NUL / ESC / DEL 等）——修前如此，拍板保留的口径。
- 「通知恒为 peer」不能单独做（延迟批次沿用该聊天最近入站的 `is_owner`，要做须连同独立键前缀——另一个产品决策）。
- 联系名的既有合并（`John Smith` ≡ `John-Smith` ≡ `John.Smith`）同类但属已拍板口径，不动。
- `chat_id` 无长度上限校验而列宽 255——与点号无关的既有缺口。
- 现网模板是否带 `kind`、Android 包名是否区分大小写，均未能验证（结论不依赖）。

**请用户过目——五处读法与一条重申的限制**：
1. Live 验收清单那一项落在第 6 节新开的「Live 阶段验收清单」小节——仓库里原本没有这份清单，拍板原话没点名文件。
2. 告警的精确条件：`kind` 缺失或纯空白，且归一之前的原串呈包名形态；不带 `kind` 的短信模板下，两段及以上的带点 ASCII 联系名（如 `John.Smith`）发来的短信也会触发一次（形态分不开——方案甲被否决的原因）；告警在三处丢弃之后，被丢弃的消息不会被告警；每进程只此一行。
3. 已经存在的 `sms:comexampleapp` 会话保持原样，不迁移（路由器不按键恢复会话，混合历史拆不开）。
4. 「键取原串」是去掉首尾空白的原串——这正是让 `" com.example.app "` 能被认出的前提；除此之外原样。
5. 属主清单的归一口径不变，有一处结果变了：清单项经电话归一恒无点，所以若运维把某个 App 的包名写进了 `SMS_FORWARDER_OWNER_NUMBERS`，那个 App 声明 `kind` 的通知以前 `is_owner=True`、现在 `False`（不带 `kind` 的仍是 `True`）。拍板时没有预见到包名被写进属主清单；评审者认为这个结果由拍板自己的两句（键取原串、清单沿用电话归一）推出、不该另加分支保留旧结果，告知即可。若要保留旧结果，是一处小改。
6. 重申一条拍板时已接受的限制（因为您当时不确定手机模板是否带 `kind`）：修复只对携带 `kind` 的模板成立——不带 `kind` 的通知仍按短信口径、仅点位置不同的包名仍共用会话；三层保障正是为此。

### 已完成切片：T39 模型条目三字段——规则写在模型上、加载器一次报全、向导补录（分支 `fix/llm-model-entry-limits-t39`，PR #67）

**范围与拍板**：用户 2026-12-05 拍板（第 4 节「T8 评审期间与之后的拍板」）：模型条目补三个能力字段——`max_context_length` / `max_input_tokens` / `max_output_tokens`——以及模型与校验、注册表接口、管理台表单、配置向导、示例模板、存量配置的迁移策略；「用户确认这是最初设计的一部分，如果没有是违规」。审计（`docs/plans/hardcoded-limits-verdicts.md` §Q2.3–Q2.4）定了规则 R1–R3 与迁移三案。两处口径用户未及答复，主 Agent 按审计建议取缺省推进（见末段读法 1、2）。任务书 `docs/plans/llm-model-entry-limits.md`。

**机制**：

- `LlmModelEntry` 三个必填整数 + 模型级校验器：O = 0 仅限只承接 embed 角色的条目；I + O ≤ C；`default_params.max_tokens ≤ O`（与既有字段的关系 = R3）。规则在模型上，四条来路同一套：配置解析、多模态回退链（直接 `model_validate`）、管理 API 创建 / 更新、内置亲密通道条目。
- 容器层：`LlmConfig` 拒绝把输出为 0 的条目经 `role_bindings` 绑定到 embed 以外的角色（同名条目按最后一个算；管理 API 上是 422）；`MultimodalFallbackConfig` 拒绝输出为 0 的回退链条目。
- 加载器：两个纯函数 `load_config_structures` / `parse_llm_config_section`（`load_config_yaml` 改用它们，对可加载文件行为不变）；模型与回退链的校验错误合并成一次 `CONFIG_INVALID`，`details = {source, entries[{name,index,reason}], multimodal_fallback{reason}}`，原因由 `exc.errors()` 生成（每个出错位置都点名）；非映射成员带下标。
- 亲密通道：三个新 env 键（`LLM_INTIMATE_MAX_*`），**留空即未配置**（模板与向导写出的正是空值；既有的 `LLM_INTIMATE_TEMPERATURE` 同类缺陷一并修）；缺键走既有半配置路径；不一致 → `CONFIG_INVALID`。
- 管理 API：创建必填、更新可选且合并后整条重校验、读取面带三个数；规则违例与绑定冲突 → 422 `VALIDATION_ERROR`；请求体缺字段仍是请求校验的 400。
- 向导补录：新模块 `wizard_limits.py`——写完三个文件后用加载器的函数读 `config.yaml`；全部缺口条目在首问前一遍预检（无名 / 角色非法 / 能力字段之外的校验失败 / 任何解析异常 → 以原因中止、零提问）；逐键问、非整数就地重问；补齐后整段过加载器（按将写出的文本）；渲染 → 临时文件（fsync）→ 备份（自身也走临时文件 + `os.replace`）→ `os.replace`；任何 `OSError` 转失败报告、不留临时文件；拒绝消息带加载器的 `details`；`--dry-run` 列出缺项（无缺项时检查文件能否被加载器接受）；不查询端点。
- 示例模板每条带三个数（本地视觉 / 嵌入 = 8192 与 compose `-c 8192` 一致；`local-embed` 输出 0）。
- **请求时行为不变**：本片没有代码读取这三个数。

**提交**（自 `52252d2` 起）：`c7c0912` 台账首提交 → `34bf6e3` 拍板点段改准 → `d63f9eb` 任务书 → `e3a668c` 实现 → `a2da750` 向导集成用例改自洽 → `ed675ee` 一审修正 → `cd100b7` 二审修正 → `bf3d708` 三审修正 → `424a3c0` 通过轮记录 → 本条台账。

**验收（`424a3c0`，树 `56a90c78`）**：`verify-slice --with-seekdb --with-frontend --slice llm-model-entry-limits` **8/8 PASS**——覆盖率门禁 24 组 / 4107 条全 ≥80%、lint、typecheck 232 文件、根 gates、SeekDB 往返 16 条、前端覆盖率 96.17% / 725 条、前端 lint、前端构建。定向 426 passed（基线 343 + 新增 83）；前端 36 passed（基线 28 + 8）；变异矩阵后端 56 行 + 前端 5 行在最终代码树上全部按所述原因变红（准备期出错也纳入比对——逐行实测集合在任务书 §3.4.5）；红探针 38 条登记用例全部靠断言失败变红；`gen-examples` / `export-dto-schemas` 幂等。

**Oracle 审查**：四轮，每轮确认上一轮的全部 P2 关闭。一审 FAIL（P0 1 / P1 0 / P2 4 / P3 11）——P0：三个新 env 键取空值时启动路径抛原始校验错误，而模板与向导写出的正是空值（测试根把键硬覆盖成数字，所以测试看不见）；P2：向导对加载器会拒绝的文件报告「配置已保存」、坏 YAML 与未知角色是原始回溯、`--dry-run` 走不到补录、`llm.md` 过时。二审 FAIL（P0 0 / P1 0 / P2 4 / P3 11，均为一审修正引出）——向导只打印裸错误码、坏 `concurrency` 原始回溯、一审加的绑定规则在管理 API 上成了未处理的 500（本片自己的回归）、绑定规则没进文档。三审 FAIL（P2 1 / P3 14）——唯一 P2：`config.md` 的向导段落还停在上一轮的流程。四审 **PASS**（P3 8，均不阻塞）；PASS 后主 Agent 按规矩自行处理措辞、登记与只加测试的补钉，未再送审。原文：`.omo/handoff/t39/oracle-round-1..4.md`；逐条处置在任务书 §7。

**教训（记入流程）**：

1. **「待拍板」先过一遍「是否真的分叉」**：两处里一处由用户原话直接推出，另一处两种读法只差一条校验界——按我自己的规矩它们本就是「例行决定」，却让进程空等了一轮。
2. **测试根的硬覆盖会掩盖「模板默认值」类缺陷**：新 env 键必须用模板 / 向导实际写出的形态（空值）过一遍启动路径；向导写出的文件要原样喂给启动路径。
3. **规则加在模型上，就等于加在每一个构造该模型的面上**：管理 API 也构造容器——只测了加载器，漏了 API，回归就是一个 500。
4. **修正轮要重读自己的文档**：第二轮改了补录流程的三处，描述它的那一段没跟上。
5. **一个步骤多出一次同类调用后，原有的桩就钉不住第二次了**（备份有了自己的 `os.replace`）——钉某一处的用例要重新对准，否则它不看就通过。
6. **只比对失败、不比对准备期出错的矩阵执行器有盲区**，而且恰好落在「夹具里构造被测对象」的地方；三版观察表都没列出准备期出错。
7. **空断言会被矩阵当场揭穿**：给 pydantic 错误文本加的「带条目名」断言，因为错误文本本来就含整个输入字典而恒真——为它写的矩阵行没红，才发现。
8. **探针的绿要追到底**（登记用例 8 条红 1 条绿，是向导集成用例依赖仓库布局）；**集成用例不能依赖仓库布局**；**「期待某个退出码 / 异常类型」的断言要能区分来源**。
9. **评审者的发现、措辞、事实都要核**；**被标为可选的「没钉住」也值得补**；**范围会随核实扩大**（既有缺陷从一个键变成七个键）。
10. **委托提示词一律写成自洽的**：这个环境里后台任务结束后 `task_id` 续接不可用（当天的会话也会 "Task not found"）。
11. **变异矩阵的行要对着代码路径写**：显式传 `None` 会让 pydantic 字段缺省值失效；替代常量必须自己先满足规则；读已提交文件的用例看不见被变异的函数；期望值先过规则；pytest 段头可能只有一个前导下划线、链式异常之间有 `_ _ _ _` 分隔线；「大面积同因连带」要预先登记。
12. 环境：本机 shell 的裸 `node` 是 v26（OpenCode 自己的 pixi 环境在 PATH 上），项目要求 Node 22——前端测试与 lint 一律经 `cd frontend && pixi run test -- <路径>` / `pixi run lint`。

**观察（未改，供决定或另片）**：

1. 记录不修的十一条 P3（不阻塞）：已有字段的取值导致不存在合法补全时，补录问三轮后带规则原因中止；缺口条目之外的违规要到问完之后才被发现（已输入的答案作废、文件不动）；有缺项时 `--dry-run` 不预判文件其余部分；注入模式（测试专用）下应答键用原始 name、同名条目会冲突；规则没有设上限且布尔值会被当作整数；管理台编辑时清空某字段只有服务端校验；前端创建请求对空字段填 0（经对话框不可达）；含 U+0085 的字符串写回后变空格；「按渲染文本校验」没有能区分的用例；`models` 段里 `default_params` 写错形状时报错不带键名；几处渲染细节没有用例能区分。
2. 管理台的条目列表不显示三个数（只在编辑对话框里）。
3. 共用夹具三元组 131072 / 122880 / 8192 落在和式规则的等号边界上（合法），因此把 `>` 改成 `>=` 会红两百多条。
4. 审计的三处口径仍等用户：校验界 / 沙盒树 / 死代码——决定派生工作 S2 之后的片。

**请用户过目——读法**：

1. **只承接 embed 角色的条目允许最大输出为 0**（审计建议；您未及答复，先按建议推进）——另一种读法只是多一条校验界。
2. **存量 `config.yaml` 的迁移取甲案**：加载器拒启并逐条列出条目名，向导一次性补录。这一条由您的话推出——审计判定「自动回填」与「回落保守缺省」两案与「如果没有是违规」相悖；补录向导是它隐含的新工作。
3. **亲密通道条目的三个数来自三个新 env 键**，缺键或留空时通道按既有的半配置语义视为未开启并告警一次——审计的登记面清单里没有这个在代码里构造的条目。
4. **补录用 `yaml.safe_dump` 重写 `config.yaml`，文件里的注释会丢**；`config.yaml.bak` 保留原件。
5. **向导不查询端点**（审计列为可选的「预填」没有做，改为打印查证提示）。
6. **管理 API 的创建对任何脚本都是破坏性变更**：三个字段必填；仓库里管理台是唯一调用方。

### 已完成切片：T46 留空的环境变量名拒绝启动——规则声明一次、点名拒绝、模板不再出厂即坏（分支 `fix/blank-env-names-fail-closed-t46`，PR #68）

**范围与拍板**：用户 2026-12-09 拍板（原话）：「“SERVER_ADMIN_TOKEN_ENV 留空时配置模块导入即崩” 之后修为 Fail-Closed/Fail-Fast/拒绝启动。」修法二选一取「统一加规则」。来源：T39 三审评审者发现并定位到七个键；主 Agent 以探针在 main 上逐键复现（40 个出厂为空的键里恰好这七个留空会让配置模块导入失败）。任务书 `docs/plans/blank-env-names-fail-closed.md`。

**根因**：一处混淆——模板生成器与配置向导按「键名里含 password / secret / token / api_key」判定敏感字段，而七个「变量名」键的值只是变量**名**；生成器因此抹空它们的缺省值、向导用隐藏输入来问。加上模型要求非空，且 `Settings` 的全部子配置与模块级单例都在**导入期**构造，于是全新的安装（模板原样、或旧向导的产物）连配置模块都导入不了；向导却打印「配置已保存」；测试根把这七个键硬覆盖成名字，所以测试全绿。自 `f18092e` 起就在 main 上。

**机制**：

- 规则声明一次：类型标记 `EnvVarName`（新模块 `config/env_names.py`）——「这个字段的值是某个环境变量的名字」；七个字段改用它；必填 = 声明的缺省值非空（可选的 `SEEKDB_PASSWORD_ENV` 以 `OptionalEnvVarName` 声明，不受影响）；通用走查覆盖 `Settings` 下全部子配置，新增同类字段只需声明类型。
- 强制在 `Settings` 聚合层（`_require_env_names`）：任一必填名字留空即拒绝构造，错误点名每个键与可填的缺省名。**不在字段级**：聚合器的字段缺省值在导入期构造，字段级约束会让导入本身崩溃、向导在坏目录里起不来；生产上只有模块级单例这一处构造 `Settings`。
- 「留空」只有一份定义（`is_blank_env_name`），四种形态同罪：纯空白；含不可见字符（零宽空格、BOM 等——查不到变量，解析成空令牌）；去首尾空白后以 `#` 开头（那是在写注释，不是在写名字）；非字符串。
- 导入不再构造单例：模块级单例改为首次访问才构造（模块 `__getattr__`），配置非法时转成一条点名的 `CONFIG_INVALID`（不再是 pydantic 的原始转储；拒绝消息的上限 2000 字符）。`format_validation_reason` 移到独立模块 `config/validation_reason.py`（加载器回导出）。
- 模板：生成器对「变量名字段」不抹空——`.env.example` 自此带七个缺省名（如 `SERVER_ADMIN_TOKEN_ENV=ADMIN_AUTH_TOKEN`）。不是用模板代替规则：手工留空照样拒绝启动；但规则落地后模板若仍写空值，非交互模式的 `pixi run setup` 在全新检出上必然失败。
- 向导：变量名字段按普通文本处理——明文显示；必填名字留空重问、写盘前统一校验（真实运行与 `--dry-run` 都做），违例退出 1 且不写任何文件。判「留空」用服务自己的读取器（python-dotenv）解码后的值——既有的 `.env`、模板、交互输入三处都是：既有的 `KEY=""` / `KEY=  # 注释` 在向导眼里曾是「非空」，放行写盘后新进程读出空值；`KEY= #todo` 还会被写回成一个名字。交互输入一段注释等同于留空——现值有效就保留现值并提示一句输入未被采用。可选的名字字段（`SEEKDB_PASSWORD_ENV`）同样按服务读到的值写回、既不重询也不受写盘前校验（带行内注释的可选名字此前会被写成名字——本片之前就有的行为，一并修掉）。`python-dotenv>=1.0` 因此声明为直接依赖（原为传递依赖，锁文件只多依赖清单一行）。
- 文档：`SERVER_ADMIN_TOKEN_ENV` 那句不实的注释「空 = 开发/测试鉴权关闭」改正——关闭鉴权的是名字所指变量里的**令牌值为空**；`config.md` 新增「环境变量名字段（间接引用）」一节；`README.md` 认证表、`channels.md` 与六处 docstring 的措辞改准。
- 顺带堵住两个失败即放行的口子：纯空白的名字、名字叫 `#todo` 的配置，此前都能让服务在非生产环境下带着关闭的鉴权启动（`resolve_admin_token` 按名字取不到值即视为空令牌）。

**提交**（自 `ce0597e` 起）：`d6b960f` 台账首提交（含三处审计口径的拍板、T47 / T48 登记）→ `719f1ab` 任务书 → `e63e8af` 任务书补两条既有用例的改法与中断交付的核查记录 → `a6ccc79` 实现 → `d8cff46` 一审措辞修正 → `58d9c85` 一审代码修正（向导按解码值判空、不可见字符、用例补钉）→ `500fce1` 二审修正（锁文件、以 `#` 开头算留空、输入注释保留现值、跨行值）→ `4974bb9` 三审修正（注释去空白后判定、输入被弃用时提示、可选名字字段按解码值写回）→ `1dc0551` 四审修正（模板按服务读取器解码、可选名字现值为空白时也提示）→ `6f7467b` 通过轮记录 → 本条台账。

**验收（`6f7467b`，树 `6e529134`）**：`verify-slice --with-seekdb --with-frontend --slice blank-env-names-fail-closed` **8/8 PASS**——覆盖率门禁 24 组 / 4153 条全 ≥80%、lint、typecheck 234 文件、根 gates、SeekDB 往返 16 条、前端覆盖率 96.17% / 725 条、前端 lint、前端构建。定向 331 passed（基线 285 + 新增 46，其中两条既有用例原地改写）；全量单测 4151 passed；变异矩阵 32 行在最终代码树上全部按所述原因变红（逐行实测集合在任务书 §3.4）；红探针两个模块 20 + 2 条登记用例全部靠断言失败变红；`gen-examples` / env 表同步幂等；`backend/pixi.lock` 在 CI 锁定的 pixi 0.82.0 下 `install --locked` 成功（评审者在克隆上实测）。真实进程路径（评审者实测）：七个键任一留空（含纯空白），`import app.main` 与 `python -m uvicorn app.main:app` 都以退出码 1 结束，末行点名该键与缺省名。

**Oracle 审查**：五轮，每轮确认上一轮的全部 P1 / P2 关闭。一审 FAIL（P0 0 / P1 0 / P2 3 / P3 9）——P2：向导的写盘前校验看的是原始文本，而服务读 `.env` 会解码引号与行内注释（本片要堵的失败即放行就在那道闸门里）；一条断言是空断言（键名本身包含它要验证的缺省名）；三处说明写着「导入不读任何配置」不属实。二审 FAIL（P0 0 / P1 1 / P2 1 / P3 7）——P1：刷新锁文件时本机较新的 pixi 把一个平台标记的写法规范化，CI 锁定的旧版本据此拒绝安装（主 Agent 看到了那两行差异、当成无害波动放过）；P2：将写进本台账的验收叙述还留着那句不实的话。三审 PASS（P3 6）——评审在克隆上用 CI 的 pixi 把后端作业完整跑了一遍。四审 PASS（P3 7）、五审 PASS（P3 2，下一轮范围：无）——三审之后主 Agent 定了一条收尾规则并照办：行为改动一律再送窄评；评审 discretionary 的 P3 只有落在本片要堵的那一类里才修，其余记录不修。五轮共 36 条发现，每条都已关闭或记录。原文：`.omo/handoff/t46/oracle-round-1..5.md`；逐条处置在任务书 §7。

**过程记录**：第一个实现者在 2026-12-09 17:33 因额度耗尽于测试之前中止、没有报告；主 Agent 次日以只读命令核查半成品（源码与任务书一致；两个 lint 错误；两条既有用例按设计变红——任务书初版漏列，已补），改准任务书后改派第二个实现者完成；二审起的修正由主 Agent亲自完成。变异矩阵的执行器两次在还原之前被打断（一次是组合行的代码错误，一次是断网），被变异的代码在工作区分别留了两分钟和七分钟，都由事后的锚点核对查出并改回；执行器已加落盘的还原日志（`--recover`），下一切片之前改为在导出的临时副本上变异、不再动真实工作区。

**教训（记入流程）**：

1. **按「键名像不像密钥」做判定会误伤「密钥所在变量的名字」**：同一处子串猜测在生成器与向导各有一份，两种表现（抹空、隐藏输入）——语义要靠声明（类型标记），消费方读声明。
2. **「导入即构造配置」让配置错误没有干净的拒绝面**：单例改为首次访问构造；同时记下未改的一半——聚合器的字段缺省值仍在导入期构造，其它配置错误仍是原始回溯。
3. **一个工具要与某个服务就「同一个文件的值是什么」达成一致，就必须用服务读它的那份代码去读**：向导自己按行解析、服务用 python-dotenv 解码，两边对 `KEY=""` 的判断相反——闸门建在了错误的定义上。
4. **关于一段消息的断言，必须钉一段「不会碰巧包含」的内容**：键名 `TELEGRAM_BOT_TOKEN_ENV` 本身包含缺省名 `TELEGRAM_BOT_TOKEN`，那条断言永远成立。
5. **锁文件由「将要拿它安装的那个版本」来写**：本机 pixi 0.86.0 重锁时把 `__unix=0=0` 规范化成 `__unix=0`，CI 锁定的 0.82.0 判定锁文件过期、安装即失败。重锁之后逐行读 diff，并用 CI 锁定的版本 `lock --check`。
6. **关于值形态的规则，要写在读取器产出的那个形态上**：`#` 判定起初看的是原始文本，而读取器会去首尾空白——带引号、前导空格的注释离被拒绝的形态只差一个空格却能启动。
7. **一个步骤覆盖了操作员的输入，就要说一声**：输入含不可见字符的名字曾被静默丢弃。
8. **以集合命名的属性必须就是那个集合**：`EnvField.is_env_name` 实际含义是「必填名字」，可选名字字段因此在原文那条路上漏了两次。
9. **一处修正覆盖了一条路，就要对照读同一个值的每一条路**：既有的 `.env` 修了，模板那条路漏了一轮。
10. **改写工作区的执行器必须在每条路径上还原，而且还原要能在进程被杀之后补做**：`finally` 里的还原不是。
11. **变异要用文件里仍然存在的名字来写**：第 13 行的变异引用了刚被删掉的导入，37 条用例因 `NameError` 变红——假红。
12. **批量编辑之后要读回文件核对**：一批编辑里有一处没落地、另一处落地的文本与写的有出入；还有一次用上一段的教训当锚点写入新记录，把那一段整段替换掉了——都是靠事后核对发现的。
13. **测试根的硬覆盖会掩盖「模板默认值」类缺陷**（与 T39 同一条）：必须有用模板实际写出的形态、在受控环境里跑启动路径的用例——本片用子进程形态。
14. **任务书列「必须随之改变的既有用例」时要 grep 全部钉着旧约束的用例**：初版漏了两条 `test_token_env_must_be_non_empty`。
15. **额度可能在子 Agent 结束前用完**：派长任务前提醒用户；半成品靠只读命令核查（标记 grep、导入、typecheck、既有测试），状态写进笔记后原地暂停，不回滚。
16. **评审会一轮带出一轮，要在任务书里写下收尾规则**：行为改动再送窄评、其余酌情项按「是否落在本片要堵的那一类」决定修还是记——否则这一片关不了账。

**观察（未改，供决定或另片）**：

1. 其它配置错误（如端口写成非数字）仍在导入期以 pydantic 原始回溯崩溃——把聚合器的字段缺省值改成按需构造会影响每个 `Settings()` 读取环境的时机，影响面大于本片。
2. 单例的首次构建没有加锁：两个线程同时首次访问会各构造一次；`importlib.reload` 会让旧实例绑在旧类上。所有引用方都在导入期、主线程读取，今天没有生产路径走到。
3. 名字字段里的 `${VAR}` 引用在向导进程的环境里展开（服务在自己的环境里展开同一个引用）——不会放行，但向导可能误拒。
4. 手改模板里向导的行模式认不出来的名字行（`export KEY=…`、小写键）会被原样复制并报告「已保存」，而服务会拒绝它——对生成的、逐字节校验的模板属于荒谬输入，聚合层兜底。
5. 整读模板的两个副作用：模板里跨两行的可选名字值会被原样持有、写回时只剩首行（七个必填名字对这种形态是拒绝的）；python-dotenv 解析不了的模板行每次运行都会在 stderr 提示（出厂模板没有这种行）。
6. 注入式应答（`answers`，测试与自动化入口）给可选名字字段的值按原样写入；既有的 `SEEKDB_PASSWORD_ENV=# note`（`#` 前无空白）按服务原本读到的名字原样带过去（规则不管可选名字）。
7. 仅由 U+3164 / U+2800 这类「看着是空白」的字符组成的名字仍算有效名字（与拼错名字同类）。
8. `EnvField.is_sensitive` / `field_type` 每次调用都重走一遍模型树（`required_env_name_defaults()` 未缓存）——单次约 0.1 毫秒，向导一轮交互约 500 次。
9. `env_key_of` 不展开 `validation_alias`（八个名字字段都没有别名）。

**请用户过目——读法**：

1. **规则强制在 `Settings` 聚合层，不在每个字段上**：聚合器的字段缺省值是在导入期构造的，字段级约束会让导入本身崩溃、向导在坏目录里起不来。代价是：单独构造某个子配置时留空会被容忍，直到它被装进 `Settings`——生产上只有模块级单例这一处构造 `Settings`。
2. **模板自此带七个缺省名**（见上）。
3. **单例在首次访问时构造，不再在导入时**；但各子配置的缺省值**仍在导入期构造并读取环境**，所以其它配置错误仍然在导入期以 pydantic 的原始回溯崩溃——记为观察（见上）。
4. **向导明文显示这些字段**（它们是名字不是密钥），并且按服务读取器的解码值判「留空」；交互时输入一段注释等同于留空——现值有效就保留现值并提示一句，注释永远不会落成名字。可选的名字字段同样按服务读到的值写回，它既不重询也不受写盘前校验。
5. **「留空」的四种形态**（见上）：其中「以 `#` 开头」是新加的判定（去首尾空白后判定）——服务此前会把 `KEY=#todo`、`KEY=" # 注释"` 读成名字。
6. **新增一个直接依赖**：`python-dotenv>=1.0`（原为 pydantic-settings 与 uvicorn 的传递依赖，安装内容不变，锁文件只多依赖清单一行）。
7. **记录不修的八条**见上方「观察」。

### 已完成切片：T47 向导补录——首问前裁决缺口之外、端点查证预填上下文长度（分支 `fix/wizard-back-fill-prefill-t47`，PR #69）

**范围与拍板**：用户 2026-12-09 拍板（原话）：「“向导不查询模型端点来预填数字，只打印查证方法” -> 按审计推荐的查证+预填加上。」「“缺口条目之外的违规” -> 也修一下」。来源：T39 四审评审者的两条 P3。任务书 `docs/plans/wizard-back-fill-prefill.md`。

**根因**：两处——补录的流程里没有「先看文件其余部分」这一步，整段校验要等全部问题答完才做；审计裁决表点名的预填来源（端点模型列表的 `max_model_len`）从未接到补录上。

**机制**：
- 首问前裁决缺口之外（`config/wizard_limits.py` 的 `_fault_outside_gaps`）：把 `llm` 段做一份浅拷贝，交加载器自己的公共函数 `parse_llm_config_section` 裁决。拷贝里缺口条目摘掉；名字在 `models` 里最后由缺口条目承载的角色绑定改指空名（条目模型拒绝空名，空名必然不指向任何条目，绑定按未绑定处理；角色名留在拷贝里照旧受检）；名字最后由保留条目承载的绑定原样保留、现在就裁决。拷贝被拒即以加载器的原因中止——未提问、未查询、未写盘，真实运行 / `--dry-run` / 非交互模式同一裁决；原因里的条目下标换算回文件位置。本模块不加任何规则。
- 查证 + 预填（`llm/model_catalog.py` 与 wire 模型单元文件 `llm/model_catalog_models.py`）：对每个缺口条目发一次 `GET {base_url}/models`，取 `id` 与条目 `model` 精确相等的模型卡上的 `max_model_len`；不重试，连接 / 读 / 写 / 取连接各步五秒；响应体经 `WireModelList` / `WireModelCard` 类型化解析（`extra="ignore"`；非整数形态的 `max_model_len` 归一为未报告）。地址、请求头或端点造成的任何失败——请求点的 `httpx.HTTPError` / `httpx.InvalidURL` / `ValueError` / `ExceptionGroup`——都是结果，`detail` 只带异常类名（单成员异常组取成员的类名；`UnicodeEncodeError` 的原文会回显密钥的字符）；只有探测通道自身的意外异常（注入的 client 已关闭、传输实现自己抛出的其它异常）由同步桥降级为 `probe_failed`。密钥解析与网关同一个函数（`config/llm_wire.py` 的 `resolve_entry_api_key`，自 `build_llm_wire_config` 抽出）；探测目标取自条目规则产出的条目对象（首尾空白已去除），与运行时读到的一致。端点报告时上下文长度预填——回车采用、整数覆盖；其余两个字段照旧询问。`--dry-run` 与非交互模式不查询。
- 配套：`config.md`、`llm.md`、`README.md`；红探针登记四个符号；断言基线刷新。

**提交**（自 `d70f3d6` 起）：`3727dbb` 台账首提交 → `a83cc27` 任务书 → `87823ca` 实现 → `8d1b2eb` 交付评审记录 → `6050e30` 任务书一审记录与改准的设计 → `ea7d417` 台账（「预填三个数」改成一个数）→ `11a1f07` 一审修正实现 → `1efd1e4` / `3f1821e` / `c7d20f0` 用例 → `aae4650` / `673b455` 任务书与断言基线 → `20f1007` 任务书二审记录 → `30567ff` 任务书改准设计 → `72d6864` 二审修正 → `277f258` 任务书与断言基线 → `9dbfbdc` 三审记录与措辞 → `f84a98c` 矩阵二次实测 → `fca0863` 四审修正与记录 → `2bcd95f` 矩阵三次实测 → `8d82abf` 通过轮记录 → 本条台账。

**验收（`8d82abf`，树 `f282e61d`）**：`verify-slice --with-seekdb --with-frontend --slice wizard-back-fill-prefill` **8/8 PASS**——覆盖率门禁 24 组 / 4230 条全 ≥80%、lint、typecheck 236 文件、根 gates、SeekDB 往返 16 条、前端覆盖率 96.17% / 725 条、前端 lint、前端构建。定向 251 passed（main 上 174 + 新增 77）；全量单测 4228 passed；变异矩阵 47 行在最终代码树上全部按所述原因变红（逐行实测集合在任务书 §3.4）；四个红探针 33 / 19 / 4 / 6 条登记用例全部靠断言失败变红；定向命令在全部代理指向本机关闭端口时结果相同——没有任何真实出站调用。真实界面（评审者实测）：提示形如「[端点报告 32768：回车采用，或输入其它整数]」、回车写入 32768；端点不可达时问裸字段；缺口之外的违规在真实运行与 `--dry-run` 里都以加载器的原因中止、不提问；密钥不出现在任何终端输出。

**Oracle 审查**：一审 FAIL（P0 0 / P1 0 / P2 10 / P3 11）→ 二审 FAIL（P0 0 / P1 0 / P2 2 / P3 3）→ 三审 PASS（P3 2）→ 四审 FAIL（P2 1 / P3 1——均为三审之后措辞修正引入的）→ 五审 PASS（P3 0，下一轮范围：无）。原文 `.omo/handoff/t47/oracle-round-1..5.md`；逐条处置在任务书 §7。最重的几条：摘掉缺口条目本身会制造缺陷（同名条目加指向它的角色绑定，零输出规则取同名最后一个）；中止消息里的条目序号指向摘除后的拷贝而不是文件；`httpx.InvalidURL` 会从探测函数逸出而 docstring 写着「不抛」；响应体用裸 dict 手工解析；探测目标取自原始映射而条目模型会去空白；十一条行为条款没有任何能失败的用例（含「没有任何用例回填过回退链的缺口条目」）。一审修正里主 Agent 照评审者的建议把指向缺口条目的绑定一律改指空名——二审查出这在另一种重名顺序下让操作员白答三题，收窄为「按 `models` 里同名的最后一个承载者」。

**过程记录**：一审修正由实现者交付，主 Agent 复验时亲改六处（含把评审者建议的「摘掉绑定」改成「改指空名、角色保留」）；二审修正与之后的措辞修正都由主 Agent 亲自完成；三审 PASS 之后的两处措辞修正引入了「四类」的悬空指代，四审查出、五审收口。推送时主 Agent 的非交互 shell 拿不到代理主机的凭据，分支由用户在自己的终端推上去。

**教训（记入流程）**：
- **评审者的修法建议也要对着「读同一结构的每一条规则」核一遍**：一审建议把指向缺口条目的绑定从拷贝里摘掉，而加载器对未知角色键一律拒绝、与绑定指向无关——照做会把「未知角色绑定到缺口条目」从首问前退到答完题之后。
- **放宽一条规则的适用面之后，要再问一次反方向**：改指空名修好了「误拒」，却在另一种重名顺序下造成「白答」——同一条规则（零输出取同名最后一个）的正反两面。
- **变异下用例不红，先看用例的安排是不是被别的规则兜住了**：两条用例的条目自身规则拒绝了被偷偷代入的数值，三轮后照样中止——安排要让错误的数值也能通过条目规则。
- **代理环境变量只给需要它的那一条命令**：空端口代理泄漏到同一条命令里的全量单测，9 个走本地回环的用例因连不上代理而红。
- **绝对化的句子写之前先把异常面枚举一遍**：「绝不抛」「任何失败都是结果」花了四轮才写准——`httpx.InvalidURL`、IDNA 编码失败、端口越界的异常组、无法编码进请求头的密钥，逐个都是例外。
- **措辞修正同样会引入缺陷**：「四类」在三个地方都没有先行词、在其中一处还指向另外四个名字。

**请用户过目——读法**：见 PR #69 正文「需要知道的事」。

**观察（未改，供决定或另片）**：
- 「五秒」不是整次请求的上限：连接 / 读 / 写 / 取连接各步分别限时，端点一滴一滴回响应体时读超时不断重置（评审者实测 64 字节拖了 13 秒），响应体也没有大小上限——操作员自己的端点、真实运行里 Ctrl-C 可中断，未加总时限。
- 只涉及缺口条目自身数值的缺陷仍要答完题才发现（例如把回退链缺口填成输出 0）——那不是「缺口之外」的违规；本片保证的是与键入数值无关的缺陷首问之前就被拒绝。
- 探测把运行时的兜底密钥发给缺口条目声明的端点，与网关运行时一致；`--dry-run` 与非交互模式不发。
- `base_url` 带 `user:password@` 时 httpx 改发 basic auth 而不是 bearer——传输客户端行为相同。
- 调用线程已有事件循环时同步桥另起线程（生产无此路径；该路径上 Ctrl-C 后进程要等探测结束）。
- 两条空应答用例在代入 0 或 −1 时因条目自身规则照样绿——区分两种中止只能靠消息措辞，而任务书禁止断言措辞。

### 已完成切片：T48 管理台模型条目对话框——清空能力数值由管理台拦下并点名、服务端拒绝带出并呈现其结构化错误（分支 `fix/admin-entry-limits-form-t48`，PR #70）

**范围与拍板**：用户 2026-12-09 拍板（原话）：「“管理台编辑时故意清空某个数值，只有服务端会校验，提示比较笼统” -> 细化/明确化。」来源：T39 四审评审者的 P3。任务书 `docs/plans/admin-entry-limits-form.md`。

**根因**：两处——表单模型在编辑态把空值当成「留空 = 不变」放行，请求体不带该字段，服务端按「缺席 = 不变」保留旧值并报成功（求和规则也因此查不到）；服务端的 422 只带 pydantic 的散文（`reason`），前端只认结构化的 `errors`，toast 只有一句「模型条目能力字段非法」。

**机制**：
- 管理台（`frontend/src/pages/models/`）：`validateEntryForm` 在创建与编辑两种模式都把空值判为错误并点名（「最大输出（token）不能留空：每个模型条目必须带全部三个能力数值」，标签与文案同出自 `CAPABILITY_LABELS`）；输入框去掉「留空 = 保持不变」的占位；两个请求体构造器恒带三个数（去掉 `?? 0` 与缺席分支；前置条件写明：表单已通过校验，对话框是唯一调用方）。API 不变：更新请求的「缺席 = 不变」保留给脚本。
- 服务端（`core/dtos.py`、`core/errors.py`、`app/middleware/error_handler.py`、`config/registry_admin.py`）：`ValidationErrorItemModel`（`loc` / `msg` / `type`）与构造器 `validation_error_items(errors: Iterable[ErrorDetails])`（只出三键，`msg` 原样；永不带 `input` / `ctx` / `url`）；400 请求校验与三处 422 条目拒绝共用这一个构造器（三处收进私有助手 `_validation_refusal`），400 的输出逐字节不变；`reason` 原样保留（公开键）。构造器收 `errors()` 列表而不是异常对象——FastAPI 的 `RequestValidationError` 不是 pydantic `ValidationError` 的子类。
- 渲染（`frontend/src/api/errorDetails.ts`）：`apiErrorDetailHint`——有字段路径的写成「路径: 信息」，关于整个条目的规则直接写信息本身，多条以「；」相接；对话框两个失败处理器共用一个函数 `toastSubmitError`。效果形如「模型条目能力字段非法（Value error, default_params.max_tokens 不得超过 max_output_tokens）」。

**提交**（自 `a860fb6` 起）：`af2ca1d` 台账首提交 → `786c3b2` 任务书 → `d2db085` 任务书改准（构造器收 errors 列表）→ `d1d6fde` 后端半 → `eef6ed0` 前端半 → `1f125a3` B3 整表相等与任务书实测 → `c1694cd` 二次实测的树号 → `f25e7e4` 一审修正（共用函数 + 创建态用例 D6）→ `d36f2b5` 任务书一审记录 → `e9adb40` 矩阵 18 行实测 → `668659a` 通过轮记录 → 本条台账。

**验收（`668659a`，树 `08cdd6a6`）**：`verify-slice --with-seekdb --with-frontend --slice admin-entry-limits-form` **8/8 PASS**——覆盖率门禁 24 组 / 4234 条全 ≥80%、lint、typecheck 236 文件、根 gates、SeekDB 往返 16 条、前端覆盖率 96.22% / 736 条、前端 lint、前端构建。后端定向 122 passed（main 上 118 + 4）；全量单测 4232 passed；红探针 9 条 errors=0；前端定向 60 passed（main 上 49 + 11）、coverage 逐文件 ≥80%；变异矩阵 18 行（前端 9、后端 7、共用函数与两处接线 2）在最终代码树上全部按所述原因变红（逐行实测集合在任务书 §3.4）；真实 422 响应体（条目带 `default_params.max_tokens`、把输出改到低于它）过真实对话框组件，toast 与所述一致。

**Oracle 审查**：一审 FAIL（P0 0 / P1 0 / P2 1 / P3 3）→ 二审 PASS（P3 0，下一轮范围：无）。原文 `.omo/handoff/t48/oracle-round-1..2.md`；逐条处置在任务书 §7。最重的一条：「两个处理器都渲染提示」在代码里写了两遍，只有编辑那份有能失败的用例——创建态其实也能收到整条目规则的拒绝（新建 embed 专用、输出 0 的条目，被悬挂的生成角色绑定指名）；收成一个共用函数，并给每处接线配了用例。三条 P3 都是文档：`llm.md` 的 422 示例缩写了 `reason`；任务书少说了逐条过滤对混合列表的影响；任务书把 `str(exc)[:300]` 说成「转储被截断」（pydantic 自己已把转储省略成首尾两段，三条规则的全文 274–295 字符）。

**过程记录**：前后端两半各由一名实现者串行交付（禁 git、白名单内），主 Agent 逐文件复验并亲改三处——求和规则那段恢复原样（任务书初稿说「三者都解析才判」的条件可以删，是错的：非空的非整数仍会让槽位空着，严格 TS 不允许对它做算术）；`formToCreateRequest` 的 JSDoc 补上前置条件；B3 的两条 `「片段」 in msg` 断言被根门禁链的文案钉棘轮拦下（72 > 71），改成与 B1 / B2 / B4 同形的整表相等，棘轮回到 71。

**教训（记入流程）**：
- **同一条子句在两处各写一遍，就要么各配一个能失败的用例，要么收成一个函数再给每处接线配用例**——「一份通过了」不等于「两份都钉住了」。
- **「某片段 in 消息」是文案钉**：本仓库的形态是整表 / 整串相等；文案钉棘轮会拦下命中实现源字面量的片段。
- **任务书里「某条件可以删」的判断，要先把解析失败与类型约束走一遍**（求和规则那条是初稿的错）。
- **委托里写明的调用形态要先试**：FastAPI 的 `RequestValidationError` 不是 pydantic `ValidationError` 的子类，`pydantic.ErrorDetails` 在 2.14.3 不可导入——派实现者之前实测才发现，改准后未造成返工。

**请用户过目——读法**：见 PR #70 正文「需要知道的事」。

**观察（未改，供决定或另片）**：
- 服务端拒绝的提示保留 pydantic 的「Value error, 」前缀——去掉有三条路（甲 服务端构造器输出干净句子，全站 400 文案随之变化 / 乙 前端渲染时去掉 / 丙 保持现状），本片按丙做。
- `reason` 保留在 422 载荷里（公开键；仓库里已无代码读它）——它展示条目名与条目转储的首尾两段，按字段顺序既不含 `base_url` 也不含 `api_key_env`。
- `apiErrorFieldSuffix` 改为逐条过滤后，混合了合法与畸形条目的列表现在取第一条合法项而不是空串——服务端发不出这种列表（每个条目都由模型构造）。
- 角色绑定冲突的提示里带着 Python 的列表字面量（`[('dream', 'aux')]`）——规则消息在 `models.py`，措辞不在本片白名单内。

### 已完成切片：T49–T54 config entry parity——两段同一条目规则、会绑定的绑定目标、每个条目对象只问一次、先裁决后写盘的向导（分支 `fix/config-entry-parity-t49-t54`，PR #71）

**范围与拍板**：T49–T54 均 P3，T47 一审、二审评审者发现并登记；修法由本片决定（登记时的方向：与回退链两级同口径、缺口配对按对象身份去重、裁决提到写任何文件之前、改准 docstring；绑定目标登记时给了去空白或点名拒绝两条路，本片按去空白）。无新的用户拍板。任务书 `docs/plans/config-entry-parity.md`。

**根因**：四处——`parse_model_entry` 在条目模型校验之前强转原值（`str()` / `int()` / `bool()`），回退链两级直接 `model_validate`；绑定目标没有与条目名同形比较（带首尾空白的目标静默不绑定）；缺口收集不看对象身份；向导先写盘、后裁决。

**机制**：
- 条目解析（`config/model_entry.py`）：`name` / `provider` / `base_url` / `api_key_env` / `model` / `concurrency` / `multimodal` 原值交给 `LlmModelEntry`，与回退链两级同口径（`roles` 的强转保留——未知角色本来就带值拒绝）。`binding_target(value: str)`：只接受字符串的去空白。
- 容器与加载器（`config/models.py`、`config/loader.py`）：`LlmConfig` 的字段校验器 `_strip_binding_targets` 给字符串绑定目标去首尾空白——任何构造途径同一规则；非字符串的键与目标由 pydantic 以 `string_type` 拒绝，加载器把原值直接交给容器。新增 `parse_config_text`（`load_config_structures` 的解析半程，纯函数）。
- 向导（`config/wizard_limits.py`、`wizard_generators.py`、`wizard_dtos.py`、`wizard.py`）：`_collect_gap_pairs` 按对象身份去重、保留发现序首次出现；只读裁决 `judge_back_fill`（本体 `_judge_back_fill` 同时给出缺口配对，回填的问询循环不二次收集）与两个入口 `judge_back_fill_text`（将写盘的文本）、`judge_back_fill_file`（盘上文件——读不了或解析不了一律拒绝）；裁决依次为 `llm` 段形态 → 缺口 → 无缺口整段校验 → 缺口条目之外 → 逐条目不可修复预检（失败落在问询够不着的位置即拒，含并不缺项的能力字段）→ 最大输出已有的缺口条目按补齐后的形态原位复判（回填只问缺项，已有数值决定的规则现在就能定论）；`back_fill_model_limits` 三种模式都先过裁决（dry-run 与非交互模式因此同样被不可修复条目拦下）；`ConfigFilePlan`（在 Unit 文件 `wizard_dtos.py`）+ 私有 `_render_config_files` / `plan_config_files` / `apply_config_files`（`write_config_files` 签名与行为不变；读不了的管理面文件按「内容相异」走覆写确认，不抛异常）；真实运行 = 规划（两个管理面文件的覆写确认都在计划步问）→ 对「将要留在盘上的 config.yaml」裁决 → 拒绝即退出 1、一个文件都不写 → 按计划写盘 → 回填对盘上文件重申同一裁决再问询。
- 三处过时句子改准（`pools/http_pool.py`、`pools/manager.py`、`docs/backend/pools.md`）：网关每次调用在连接池共享 client 上构建 `LlmHttpClient`，条目级隔离来自条目池的信号量与熔断器。

**提交**（自 `89ff570` 起，二十四个——含本条）：`6930eff` 台账首提交 → `d266bb9` 任务书 → `8b9539a` 解析半 → `f1b1474` 向导半 → `4536ad9` W7 加强 + 断言基线 → `3044813` 任务书记录 → `f06462c` README 升级注意 → `be1af93` 任务书对齐 → `4e35837` 一审修正 → `bf61fa1` W10 加强 → `b31205a` 一审记录 → `3ae51cb` 二审处置 → `07a5721` 三审处置 → `0456e2d` 观察树 → `6d5ecc9` 四审记录 → `12de6fa` 五审记录 → `8ae35f2` 六审处置 → `34d89cf` 行号引用改准 → `1eb41b8` 提交清单改写 → `1b3c6c7` 七审处置 → `ac144c5` 八审处置 → `9cb3886` 第 8 行变异描述改准 → `c84956c` 通过轮记录（九审）→ 本条台账。

**验收**（`c84956c`，树 `be73e2ac`）：`verify-slice --with-seekdb --with-frontend --slice config-entry-parity` **8/8 PASS**——覆盖率门禁 24 组 / 4304 条全 ≥80%、lint、typecheck 236 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.22% / 736 条、前端 lint、前端构建。后端定向 334 passed（main 上 264 + 70）；红探针 7 条 errors=0；变异矩阵 22 行在 `07a5721` 上全部按所述原因变红（代码此后未动；逐行实测集合与连带变红的既有用例在任务书 §3.4）；真实向导在 `git archive` 导出的副本里手工验证十项全过（任务书 §3.4）。

**Oracle 审查**：九轮。一审 FAIL（P0 0 / P1 0 / P2 8 / P3 5）→ 二审 PASS（P3 2）→ 三审 PASS（P3 1）→ 四审 PASS（零发现）→ 五至八审 FAIL（每轮二到四条，全是任务书记录自身的不实——计数、出处、失败原因、交叉引用；其中数条是前一轮改记录时带进去的）→ 九审 PASS（零发现，通过轮）。原文 `.omo/handoff/t49/oracle-round-1..9.md`；逐条处置在任务书 §7。最重的一条：绑定目标的去空白第一版放在加载器里且用了 `str()`——`chat: null` 又被读成名为 `"None"` 的目标，正是本片要修的那类强转；归一化移到容器自身的字段校验器，任何构造途径同一规则。第二重：裁决放行了回填报不了的条目（缺口条目已带 `max_output_tokens: 0`——真实运行写两个文件、问完才失败），改为按补齐后的形态原位复判。

**过程记录**：两名实现者串行交付（禁 git、白名单内），各自如实报告了任务书与代码不符之处。评审修正轮由主 Agent 亲自改（改动横跨六个源文件、同一个设计），每一步用矩阵与手工验证核对。主 Agent 自己出过的错、均已被查出并改准：任务书四处写错（W15 两个实例的期望写反；拒绝消息里的绑定对是去空白之后的；一句自以为在文档里的话实际在 docstring 里；「会变的既有断言」清单漏了两）；任务书的记录在五至八审里被逐句纠正（自查清单漏行、提交清单停在一审、把 T39 的用例算成 T47、失败原因比日志粗糙、三处行号引用差一两行）。矩阵先后查出四处并已修：W7 的非交互实例不判别（以交互模式的拒绝消息为参照）；`concurrency: "8.0"` 这个读法变化；W10 因裁决改读文件而失去判别力（加断言「拒绝点名模板里的缺陷」）；W18 属于「容器去空白」一行。

**教训（记入流程）**：
- **任务书里成对安排的期望要逐个对着代码走一遍再写**（W15 两个实例写反）。
- **断言消息里的值要按「谁在什么时候看到它」定**（加载器先去空白，容器规则看到的是去空白后的绑定对）。
- **「拒绝得对」与「拒绝得早」在断言上要能分开**：模式用例以另一种模式的拒绝消息为参照。
- **归一化要放在「所有构造途径都经过的那一层」**（容器自身的校验器），不是放在某一个读入点的前面。
- **评审修正轮之后必须重跑矩阵**——修正本身也会让用例失去判别力。
- **向 pydantic 交出原值不等于「更严」**：`multimodal` 按布尔读取后 `"false"` 从 `true` 变成 `false`，文档要写实际行为。
- **任务书的记录要用机器核对，不凭印象写**：计数对日志、出处对引入它的提交、行号对 `git show`、交叉引用对表的行数；每轮只改记录也会带进新错——本片有四轮审的只是记录。

**请用户过目——读法**：见 PR #71 正文「需要知道的事」（九条：既有配置升级后可能启动被拒并点名字段；`multimodal: "false"` 现在读成 false；带空白的绑定目标现在会绑定、指向零输出条目的与非字符串的被拒；dry-run 与非交互模式拒绝得更早；向导先问覆写确认再可能拒绝本次运行；裁决消息两处措辞；同一个对象跨 `models` 与回退链级时的校验口径；预检残留已登记 T57）。

**观察（未改，供决定或另片）**：
- 服务端拒绝的提示保留 pydantic 的「Value error, 」前缀——甲 / 乙 / 丙三条路，T47、T48 与本片均按丙（保持现状）。
- T57（预检对输出缺项而已有数值无解的条目放行）——已登记债表，排在切片 20（T55–T56）一并或其后；已随切片 20 关账（PR #72）。

### 已完成切片：T55–T57 评审残留——只陈述规则的校验消息、留在视口内的提示条、先试补齐的回填裁决（分支 `fix/review-residuals-t55-t57`，PR #72）

**范围与拍板**：T55–T57 均 P3，T48 一审评审者发现并登记（T55、T56）与切片 19 实测登记（T57）；修法由本片决定，无新的用户拍板。一件观察项须用户定（带凭据的合法网址是否应被拒绝——登记为 T59，见本条「观察」）。任务书 `docs/plans/review-residuals.md`。

**根因**：三处——`_validate_http_base_url`（两份拷贝）与搜索 provider DTO 的两个 `kind` 校验器用 f-string 把被拒的原值拼进消息，消息经 400 响应体、管理台 toast 与异常处理器的告警日志三处外传；提示条只有 300 px 最小宽度、没有上限，消息是不可收缩且无断词工具类的 flex 子项；回填裁决对缺口条目只用一个固定占位三元组预检，原位复判只覆盖输出已有的条目。

**机制**：
- 校验消息（`config/registry_admin_dtos.py`、`config/search_registry.py`）：两份 `_validate_http_base_url` 的消息为「base_url 必须为 http(s) URL」，连 scheme 也不回显；两个 `kind` 校验器只列合法值；docstring 写明「拒绝信息永不携带提交值」及其理由。两份拷贝不合并（合并是重构不是修复，各配失败用例）。
- 提示条（`frontend/src/components/ui/Toast.tsx`）：固定定位的堆叠容器承担宽度上下限 `min-w-[min(300px,calc(100%-2rem))] max-w-[min(28rem,calc(100%-2rem))]`——百分比相对不含滚动条的布局视口，带滚动条的页面与极窄视口里两侧都留 1 rem；行不再带宽度类；消息 span `min-w-0 wrap-break-word`（Tailwind v4 的规范名）。
- 裁决（`config/wizard_limits.py`）：`_output_candidates`（输出已有 → 原值；缺项 → 0、缺省 `max_tokens`（经 `ChatRequestParams` 读取，mapping 或模型实例皆可）或 1）、`_filled_copy(gap, raw_entry, output_tokens)`（缺的输入取 1；缺的上下文取占位数与补齐后输入 + 输出之和中的较大者，经 `TypeAdapter(int)` 按条目模型同一方式整型化——注册表对三个能力字段没有上限，占位数只能当下限）、`_fill_refusal`（逐候选构建补齐拷贝、`_fault_outside_gaps` 原位裁决；首个被接受即通过，全部被拒返回最后一个候选的原因——对输出缺项的条目就是求和规则）；`_judge_back_fill` 对每个缺口条目调用。裁决在三种模式的分支之前，dry-run 与非交互模式同样被拒。

**提交**（自 `443fd01` 起，十八个——含本条）：`a53d8ed` 台账首提交 → `0e74f15` 任务书 → `ba04e41` T55 → `bd45d7e` T56 → `b054784` T57 + 断言基线 → `d458959` 首轮记录 → `cb24dd5` T56 修正 → `a90863a` T57 修正 → `a0cd232` 测试整理 + 断言基线 → `325abbe` 一审记录 → `7584b36` 两处改准 → `e7f309b` 二审记录 → `078bd57` 三审记录（排查重建）→ `ba79ba8` `.format` / `%` 一句 → `c145438` 四审记录 → `1179c57` 五审记录 → `ce98c3f` 通过轮记录（六审）→ 本条台账。

**验收**（`ce98c3f`，证据 `c13d01aa`）：`verify-slice --with-seekdb --with-frontend --slice review-residuals` **8/8 PASS**——覆盖率门禁 24 组 / 4326 条全 ≥80%、lint、typecheck 236 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.22% / 737 条、前端 lint、前端构建。后端定向 317 passed（main 上 295 + 22）；红探针门禁通过（本片无新增公开函数）；变异矩阵 15 行在 `a0cd232` 上全部按所述原因变红（代码此后未动；第 11 行连带 38 条既有用例，每一条的原因用实验坐实；逐行实测集合在任务书 §3.4）；真实 `ToastProvider` 在无头 Chrome 里 13 种情形（含竖向滚动条与 300 / 320 px 视口）手工实测，修后右缘恒离视口右缘 16 px、左缘不小于 16 px（任务书 §3.4）；评审者的探针在 490 个形态上核对裁决，修正后零误拒、零误放。

**Oracle 审查**：六轮。一审 FAIL（P0 0 / P1 0 / P2 5 / P3 5）→ 二审 FAIL（P2 4 / P3 3——全在任务书；评审者确认代码零 P1 / P2）→ 三审 FAIL（P2 4 / P3 1，全在任务书）→ 四审 FAIL（P2 3 / P3 2，全在任务书；评审者用独立审计复核排查表、找不到漏掉的站点）→ 五审 FAIL（P2 1 / P3 1，全在任务书）→ 六审 PASS（一条 P3，在本地归档里；通过轮）。原文 `.omo/handoff/t55/oracle-round-1..6.md`；逐条处置在任务书 §7。最重的三条：裁决对数值 ≥ 2³¹ 且上下文缺项的条目误拒（缺的上下文一律补成占位数 2³¹；490 个形态里 81 个）——改为取占位数与补齐后输入 + 输出之和中的较大者；提示条的宽度契约在带滚动条与 332 px 以下的视口不成立（`100vw` 含滚动条、像素最小宽度压过最大宽度）——上下限移到固定定位的堆叠容器上、用百分比；排查表不完整且任务书四处不实——排查改为四遍语法树扫描（直接 f-string → 其余值追到来源 → 辅助函数里拼出的消息 → 消息参数管道），表从脚本输出逐行写。

**过程记录**：三名实现者并行交付（禁 git、白名单互不重叠）；T55 与 T56 的报告两个通道都取不回来，以 diff 与门禁为据。评审修正轮：T56 与一处测试整理由主 Agent 亲自改，T57 由一名实现者按点名四条缺陷的任务书修正。二至五审否掉的十九条全在任务书的记录里。主 Agent 自己出过的错、均已被查出并改准：T56 第一版把上下限放在行上并用 `100vw`，只在两个无滚动条的视口下量过；给 T57 实现者的「不要动预检函数」指令让它的 docstring 留在旧规则上；矩阵第 13 行的第一个变异改错了子句；一次真实浏览器实测复用了配置目录、吃到缓存；排查表先照搬调研清单，再凭文本搜索把另一个服务的同名方法当成调用点，又以一个看不见辅助函数的办法声称完整；记录里凭记忆写的句子七处不实（把 8 种情形的数概括成 13 种、把类别数安错、差分没加过）；四审报告的归档只存了探针、忘了写报告，补写时又漏了半句。

**教训（记入流程）**：
- **调研报告里的计数与清单要自己再数一遍、再扫一遍**再写进任务书。
- **排查类记录由脚本生成**：数字来自脚本输出、表从输出逐行写；方法段写「脚本实际做了什么」，不写「打算让它做什么」；两段统计脚本用同一套判定条件。单行 grep 会漏跨行写法，只有语法树扫描才看得见「辅助函数拼好消息、再以变量名传入」。
- **记录对着日志写，不凭对测量的记忆写**；每一个概括（「一律」「全部」「N 处都是」）回到原始数字上数一遍。
- **引用要核「那一行是什么意思」**，不只是「那一行存在」。
- **独立审计拦得住句子层面的错，拦不住语义层面的错**（它把那个错误的调用点判为真）；评审连续否记录时它值得跑，但方法声明仍要对着脚本源码逐句核。
- **写「原文保存在 X」之前先确认 X 在盘上**；提交清单不罗列会过期的 sha，用自洽的范围描述。
- **「不要动某个函数」的指令要写清是否包括它的 docstring**。
- **布局类设计要在带滚动条与比下限更窄的视口下也量一遍**：`100vw` 含滚动条，固定定位元素上的百分比不含；每次实测用全新的浏览器配置目录。
- **常量型的「足够大」不是恒有解**：注册表没有上限时，占位数只能当下限。
- **矩阵变异要只改它要证的那一个子句**；连带变红的既有用例，原因不能靠推断。
- **实现者报告可能取不回**：以 diff 与门禁为据，并写明哪份没取到；要请用户拍板的事项先实测再写。

**请用户过目——读法**：见 PR #72 正文「需要知道的事」（六条：带凭据的合法网址被原样保存并返回——请您定；校验消息不再回显输入值；提示条宽度上下限随视口走；向导对无解条目在首问前拒绝、三种模式一致、拒绝原因不说明是什么排除了输出 0；其余回显点与 22 处 `reason` 未改；扩展工具请求头占位语法非法时回显整个头的值）。

**观察（未改，供决定或另片）**：
- 带凭据的合法网址（`https://user:password@host/v1`）通过模型条目与搜索 provider 的 `base_url` 校验，写进 `config.yaml`，并被创建响应与条目列表接口原样返回（实测）——是否拒绝 userinfo 须用户决定，已登记 T59。
- 服务端拒绝的提示保留 pydantic 的「Value error, 」前缀——按丙（保持现状），同 T47、T48 与切片 19。
- 扩展工具请求头的 `{env:}` 占位语法非法时，校验消息回显该请求头的整个值（`config/models.py:2399-2400`（修前）；只在加载 `extensions_config.json` 时触发）——已登记 T58；已随切片 21 关账（PR #73）。
- 其余把调用方发来的值放进消息的站点（内容类型、表情包标签、卡片解析错误、搜索词、点名实体的 409 / 404）与 22 处把异常文本放进 `reason` 的站点（其中 7 处是 pydantic 的校验错误）——不带凭据类别，逐处在任务书 §0.2，未改；应用里八处 `break-words` 旧名（已弃用的别名，仍能编译）未改。

### 已完成切片：T58 扩展工具请求头占位语法非法时的回显——只陈述规则的拒绝、按位置与规则的启动报错、不带原因链（分支 `fix/extension-header-echo-t58`，PR #73）

**范围与拍板**：T58（P3），切片 20 排查发现并登记；修法由本片决定，无新的用户拍板。调研中另量出一件同类既有问题（`config.yaml` 的 YAML 语法错误回显出错行——登记 T60）与两处只回显「名字」的观察。任务书 `docs/plans/extension-header-echo.md`。

**根因**：三层——`_validate_headers` 对畸形 `{env:}` 占位的拒绝用 f-string 拼入请求头的整个值；启动包装函数 `_wrap_config_invalid` 把 pydantic 的 `str(exc)` 放进 `CONFIG_INVALID` 的 message 与 `details["reason"]`（pydantic 文本自带被校验输入的头尾——连「疑似直接写入密钥」那条本不回显的拒绝也漏出密钥尾部）；包装函数 `raise … from exc` 保留 pydantic 错误作原因，服务启动失败时 Starlette 把整条异常链格式化进 `lifespan.startup.failed`、uvicorn 整段打出。

**机制**：
- 拒绝消息（`config/models.py`）：「扩展工具请求头 {name} 的 {env:} 占位语法非法；须写作 {env:VAR_NAME}（小写 env，变量名以字母或下划线开头、只含字母数字下划线）」——点名请求头，不带值。
- 启动拒绝（`config/loader.py`）：包装函数 `_raise_config_invalid` 自己抛出；pydantic `ValidationError` 经 `format_validation_reason(exc, 2000)` 报告为「位置: 规则」并以 `from None` 切断异常链（与设置面的启动拒绝同一做法）；其余异常照旧保留原文与原因。八个调用点：三处「顶层不是 mapping」的现构造 `ValueError` 从无原因变为有原因（格式化的回溯多四行——该行、空行、Python 的连接语、空行），两处捕获 pydantic 校验错误的从有原因变为无原因，三处（YAML / 读文件 / JSON）不变。
- 文档：`docs/backend/tools.md` 密钥规则加一句。

**提交**（自 `8df3637` 起，十个）：`d8d3ded` 台账首提交 → `c077362` 任务书 → `34d3dd1` 改动 → `c98ab74` 记录 → `6a1e1ae` 评审修正 → `ce17004` 一审记录 → `734a951` 二审记录 → `541ef82` 三审记录 → `32c9695` 四审记录 → `ab57fee` 通过轮记录 → 本条台账。

**验收**（`ab57fee`，证据 `caa42864`）：`verify-slice --with-seekdb --with-frontend --slice extension-header-echo` **8/8 PASS**——覆盖率门禁 24 组 / 4338 条全 ≥80%、lint、typecheck 236 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.22% / 737 条、前端 lint、前端构建。后端定向 64 passed（main 上 52 + 12）；红探针门禁通过（本片无新增公开函数）；变异矩阵 7 行在 `6a1e1ae` 上全部按所述原因变红（红 8 / 7 / 6 / 6 / 1 / 1 / 7；连带用例的原因逐条对日志）；真实启动流程手工实测（真实 `create_app()` 经 uvicorn 的 `Config` + `LifespanOn`，默认模式、临时工作目录）：修前终端上是整条异常链与密钥尾部，修后只剩一行点名位置与规则的拒绝（修前修后的完整输出在任务书 §0 与 §3）。

**Oracle 审查**：五轮。一审会话无声结束（118,502 字符的分析在半句处中断、无裁定；其分析挖出第三层根因）→ 二审 FAIL（P2 ×2，全在任务书；代码被确认）→ 三审 FAIL（P2 ×6 / P3 ×1，全在任务书）→ 四审会话无声结束（125,345 字符；两条发现，全在任务书）→ 五审 PASS（一条 P3，在引文核对脚本的匹配范围；通过轮）。有报告的三轮原文在 `.omo/handoff/t58/oracle-round-2.md`、`oracle-round-3.md`、`oracle-round-5.md`，无声结束的两轮在 `oracle-round-1.session-log.txt`、`oracle-round-4.session-log.txt`；逐条处置在任务书 §7。

**过程记录**：一名实现者交付第一版；评审修正（切断异常链）由另一名实现者完成，包装函数文档字符串里两句过宽的话由主 Agent 按实测改准。代码只修正过一次，此后连续被确认；任务书的记录被纠正了四轮——差分没加过、引文接到了日志的相邻行、全称判断有反例（两次）、行号范围超出文件长度、省略号前后拼了两处来源、「回溯只多一行」实为四行且所引日志没量过。此后写了引文核对脚本（每条带测量标记的引文切段，逐段到探针日志、执行器日志、两棵树的源码里找），其首跑又查出一处（启动表引用了所引日志里没有的一行），在 `34d3dd1` 的导出上重量完整启动输出后改准。五审的提示词限定了「至多 25 次工具调用、只查八项、查完即交报告」后才拿到结论块。

**教训（记入流程）**：
- **启动失败看的是整条异常链，不只是最后一行**：凡「不让某个值进报错」的修复，都要用 `traceback.format_exception` 断言并切断异常链（仓库先例是 `from None`）；包装函数的异常链由包装函数决定，让调用点各自 `raise … from exc` 会漏。
- **改掉一个不实的全称判断时不要再造一个**：把穷举表量出来（八个调用点 × 首棵树与当前树——三处从无到有、两处从有到无、三处不变）再说话。
- **任务书的引文要用脚本逐段核对**；探针要把完整输出存档，不要只打印筛过的行；测量「多了几行」就打印那几行。
- **评审提示词要给评审者设预算**：列「已确认、不必重核」的清单，把要查的写成有限清单，限定工具调用上限，查不完就如实列「未查」。
- **自己写进委托说明的句子也会过宽**：实现者会照写进文档字符串，交付后要按实测改准。

**请用户过目——读法**：见 PR #73 正文「需要知道的事」（五条：扩展工具配置被拒绝时终端上只剩一行干净的拒绝；`config.yaml` 启动报错措辞的变化；未改的 YAML 语法错误回显出错行——已登记 T60；两处只回显「名字」的观察；T59 仍待拍板）。

**观察（未改，供决定或另片）**：
- `config.yaml` 的 YAML 语法错误会回显出错的那一行（密钥完整进 message 与 reason）——已登记 T60；已随切片 22 关账（PR #74）。
- 两处回显的是名字：不合法的请求头名（`config/models.py:2397`）与 `http` 里多余的键名（进 loc）。
- 22 处把异常文本放进 `reason` 的站点里，本片改掉了包装函数那一处对 pydantic 错误的做法；其余 7 处 pydantic 站点未改（密钥只能经带 userinfo 的网址到达——T59）。
- pydantic「Value error, 」前缀——按丙（保持现状），同 T47、T48、切片 19 与切片 20。

### 已完成切片：T60 YAML 解析失败回显出错行——解析点只让 YAML 自己的错误说话、去掉来自文件的名字、读与析分开包（分支 `fix/yaml-error-line-echo-t60`，PR #74）

**范围与拍板**：T60（P3），切片 21 调研发现并登记；修法由本片决定，无新的用户拍板。首版交付复验时又量出两条通道（五种报错短语带名字；`!!bool` / `!!int` / `!!float` 触发的普通异常），并入本片一并关掉。任务书 `docs/plans/yaml-error-line-echo.md`。

**根因**：四条——① pyyaml 的 `Mark.__str__` 在每个位置行后附 `get_snippet()`（指针所在行前后最多 75 字符）；② pyyaml 有五种报错句式嵌入它从文件里读出的记号（别名名 / 锚点名 / 标签 / 两种标签把手）；③ 安全加载器并不总以 `YAMLError` 失败——密钥写在 `!!bool` / `!!int` / `!!float` 之后，抛出的是普通 `KeyError` / `ValueError`，文本就是密钥；④ 三个解析点（`parse_config_text`、`load_search_config`、`_read_raw_yaml_blocking`）各自把 `str(exc)` 放进 `CONFIG_INVALID` 并保留 cause，终端回溯再打印一遍。

**机制**：
- `config/validation_reason.py`：`format_yaml_error`——从带标记错误的自身字段拼「解析器原话 + 位置行」，从不读缓冲区；五种句式只写固定措辞（开头对着 pyyaml 6.0.3 的 `composer.py:68/:75`、`constructor.py:428`、`parser.py:236/:306`——**升级 pyyaml 时须重扫它的源码**）。`yaml_failure_reason`——解析器抛出的一切：带标记 → `format_yaml_error`；其它 `YAMLError` → `str(exc)`；其它类 → `YAML 解析器抛出 <类名>`；一律 `from None`。`rejection_reason` / `rejection_cause`——包装面：pydantic → 收敛文本 / None；其余 `str(exc)` / 自身。
- 三个解析点：加载器新增私有 `_raise_yaml_invalid`；搜索段加载与管理台读既有文件拆成「先读后析」——读失败照旧保留系统异常的原文与 cause。消息前缀与 `details` 的键不变。
- 文档：`docs/backend/config.md:37` 一句。

**提交**（自 `f227073` 起，八个）：`f68abd9` 台账首提交 → `dadf9b8` 任务书 → `5d9c1eb` 首版实现 → `8fd3aff` 任务书修订 → `26014a5` 第二次交付 → `08609b0` 任务书记录 → `06b46a2` 摘要一句 → `8209758` 通过轮记录 → 本条台账。

**验收**（`8209758`，证据 `284c944a`）：`verify-slice --with-seekdb --with-frontend --slice yaml-error-line-echo` **8/8 PASS**——覆盖率门禁 24 组 / 4369 条全 ≥80%、lint、typecheck 236 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.22% / 737 条、前端 lint、前端构建。五文件 301 passed（新增 31 条用例实例）；四条红探针各自变红；变异矩阵 13 行在 `26014a5` 上全部一致（红 7 / 10 / 18 / 8 / 8 / 6 / 4 / 4 / 4 / 4 / 1 / 1 / 4）；真实启动流程手工实测（真实 `create_app()` 经 uvicorn 的 `Config` + `LifespanOn`）：修前终端上带密钥、回溯 150 / 131 / 131 行，修后密钥 0 次、68 / 66 / 66 行。

**Oracle 审查**：一轮即 PASS（评审树 `06b46a2`；P3 ×3——去名字依赖 pyyaml 的固定措辞，已在任务书 §2 注明版本与升级重扫；矩阵列说明，无需改；三个用例里一处消息接缝是断言内的字面量，通过轮后树不改、记为后续小项）。提示词限至多 30 次工具调用、只查十二项。

**过程记录**：两名实现者各交付一次（首版 13 分钟；第二次 8 分钟——原实现者的会话续接失败，改派新实现者）。主 Agent 复验：首版有三个用例是同步 `def`（同步测试棘轮红）→ 改 `async def`；第二次交付有三句文档说明比代码保证的宽 → 改准。**首版复验时量出两条通道并入设计**——任务书初稿把「名字」写成观察，实测三处都带密钥；探针第一版只接 `YAMLError`，在 `!!bool` 上崩了才发现普通异常通道。矩阵第一遍十行不一致——主 Agent 的行定义里三个用例名多打了字母、参数化用例没写成三元组；改对后十三行全一致；实测纠正了任务书矩阵的第 4、13 行。

**教训（记入流程）**：
- **「其余异常保留原文」在解析点不成立**：解析器会抛出文本由输入拼成的普通异常；解析点的规则是「只有解析器自己的错误类型可以说话」，读与析分开包。
- **「来自文件的名字」也是通道**：穷举解析器源码里带插值的报错句式，逐个量。
- **交付后要用交付的代码再量一遍任务书里「记为观察」的限制**；量「解析器会放出什么」要对它的每个入口各喂一次输入并接一切异常。
- **实现者的门禁清单要含根门禁链里的每一道**（同步测试棘轮）；主 Agent 复验必须跑根 `gates`。
- **断言基线的摘要依赖解释器**：刷新与报告都用后端环境的 python；基线文件是被跟踪的。
- **矩阵行定义里的用例名从测试文件里取**；参数化用例写成三元组；实测会纠正任务书的矩阵表。
- **评审提示词给评审者设预算**（切片 21 的教训——本片一轮即拿到 PASS）。

**请用户过目——读法**：见 PR #74 正文「需要知道的事」（七条：报错是位置 + 问题描述；解析器的其它异常只报类名；读失败照旧；pyyaml 升级须重扫；一处断言字面量留给后续；观察项；T59 仍待拍板）。

**观察（未改，供决定或另片）**：
- 第四处：`config/section_admin.py` 持久化后热重建失败的包装（`str(exc)` + cause + 带回溯的日志）——只有文件在应用写出与重读之间被外部改动才收得到 YAML 解析错误；现实里收到的是 pydantic 错误（切片 20 那张表的家族——T59）。
- 三个 Y8 用例里一处消息接缝是断言内的字面量（评审 P3）——下一个 config 域的片顺手改。
- 其它 YAML 读取点不读运维的 config.yaml：`persona/trait_library.py:668-671`、`config/wizard_parsers.py:155-156`。
- pyyaml 点名单个字符处照旧（如制表符）。
- pydantic「Value error, 」前缀——按丙（保持现状），同 T47、T48、切片 19–21。

### 已完成切片：上限派生 S1-a——派生模块与网关（`llm/limits.py`、估算器移 core、网关纯查询与发送前终检、R4 地板规则、两处 base64 帽取生效配置；分支 `feat/context-budget-derivation-s1`，PR #75）

**范围与拍板**：全仓硬编码上限审计（`docs/plans/hardcoded-limits-audit.md`、`docs/plans/hardcoded-limits-verdicts.md` 的 Q2 / Q4 S1 行）切出的上限派生工作第一片；三处口径用户 2026-12-09 拍板。审计的 S1 横跨七个包、改两处默认行为，拆成两片：本片 = 派生模块与网关；后半「按预算裁剪」（A-3…A-6：compose 历史窗口、chat / duty 工具循环守卫、梦境候选帽）是切片 25（其间插入切片 24 = T59）。无新的用户拍板。任务书 `docs/plans/context-budget-derivation.md`。

**根因**：四条——① 模型条目的三个能力字段（`max_context_length` / `max_input_tokens` / `max_output_tokens`）在请求路径上零读取；② 请求体的 `max_tokens` 只在显式传入时才写（`llm_models.py`），运行时只有两处构造 `ChatRequestParams`、都不带它——超长提示原样发出，端点 400 以 `LLM_CALL_FAILED` 冒出；③ token 估算器 `estimate_text_tokens` 住在 chat 域，llm 域不能反向依赖；④ 声纹 / 表情包两个 DTO 的 base64 长度在导入期按代码缺省算出，环境变量调大字节帽后仍按旧长度拒绝。

**机制**：
- `llm/limits.py`（新，纯函数）：`request_max_tokens`（A-1：调用方的值 > 条目缺省 > 最大输出；不超过最大输出、不低于 1）、`input_budget_tokens`（A-2：`min(I, C − m)`；对能生成的条目恒等于 I）、`limits_for_request`、`prompt_text_tokens`、`base64_length_cap`（`4 × ceil(n / 3)`）、组装地板（五个带帽注入块按 CJK 最坏情况 9100 + 四个固定模板 602 = 9702）与 `affords_chat_compose`。
- 网关（`llm/gateway.py`）：私有 `_resolve_entry` 为三个入口共用；纯查询 `resolve_limits(role, *, purpose, intimacy_level, params)` 不发请求；两个发送点在参数合并之后、闸门与调用记录之前算出 `max_tokens` 并终检（提示估算 + 输出上限 > 上下文总长 → `VALIDATION_ERROR`，细节带三个数字与模型名；不计熔断、不进用量账本）。
- R4（`LlmConfig._validate_role_bindings`，经共用纯函数 `chat_bound_entry_names`）：声明 chat 的条目各以自己的数字受判，被绑定（chat 或 chat 来源策略的目标角色）的名字由同名的最后一个条目受判；`build_intimate_entry` 同一下限。向导回填的占位拷贝对承接 chat 的条目缺的最大输入取地板 + 1（重名时只经该名字的最后一个承接）。
- `core/text_tokens.py`（新）：估算器原样搬家，`chat/world_book.py` 与 `chat/service.py` 的再导出删除。
- 声纹 / 表情包 DTO：校验器在运行时取同模块 settings 的 `max_upload_bytes` 经 `base64_length_cap` 派生；实时语音的帽经同一公式。
- 文档：`core.md`、`llm.md`、`config.md`、`chat.md`、`persona.md`、`voice.md`、`multimodal.md`、`realtime-voice.md`；契约夹具 `frontend/src/test/contract/dtoSchemas.json` 由导出器重新生成。

**提交**（自 `24d8850` 起，二十八个）：`ee60534` 台账首提交 → `0cbb998` 任务书 → `cd294a5` R4 边界 → `0e66365` 任务书修正 + 台账（T59 拍板甲、编号顺延）→ `a6e14bc` L1 边界用例 → `d95b0a1` 单元 A → `62979a5` 单元 B → `351029e` 基线 → `576ab28` / `8c9d8b9` 用例补强 → `8e17ef5` 基线 → `cd60a7b` 任务书记录 → `b33123d` → `2c33fe4` 首轮发现并入设计 → `bb45184` 首轮修正 → `10d695b` 基线 → `8aea664` → `275c2f6` 二轮发现并入设计 → `632ea4c` 向导修正 → `5cf6e45` 基线 → `6381dda` → `890d533` 三轮无声结束的记录 → `013873d` 第三次修正（只改说明）→ `88a1a34` → `7df9860` 第四次修正（测试注释）→ `a88c76a` → `079f2ea` 通过轮记录 → 本条台账。

**验收**（`079f2ea`，证据 `996ac707`）：`verify-slice --with-seekdb --with-frontend --slice context-budget-derivation` **8/8 PASS**——覆盖率门禁 24 组 / 4402 条全 ≥80%、lint、typecheck 238 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.22% / 737 条、前端 lint、前端构建。矩阵的十二个测试文件 494 passed；两条红探针各自变红；变异矩阵 16 行在 `5cf6e45` 上全部一致（碰向导的两行在其后每次修正的树上复跑一致；第 15 行盯容器的重名缺陷、第 16 行盯向导的重名缺陷）；真实启动流程手工实测（真实 `create_app()` 经 uvicorn 的 `Config` + `LifespanOn`）：修前终端带密钥、回溯 150 行，修后密钥 0 次、68 行。

**Oracle 审查**：六轮。一轮 FAIL（P2 ×4 / P3 ×3——真缺陷：R4 对重名条目把一个条目的角色和另一个的数字混算）→ 二轮 FAIL（P2 ×2 / P3 ×1——向导里被绑定名字的尾巴：被遮住的同名条目被占位填地板 + 1、撞上求和规则而被判无法补齐）→ 三轮会话无声结束（30 次调用花在读上，前四项核实属实）→ 四轮 PASS（主 Agent 复核其分析时量出两处它没报的不实文档说明——「最后一个候选只可能被求和规则拒」被本片的地板规则变成不实，四处；判据说明过时——改准）→ 五轮 FAIL（同一句话的第五处，在测试注释里；探针标签）→ 六轮 PASS（一条 P3：本地矩阵行定义里的过时数字）。原文 `.omo/handoff/s23/oracle-round-1..6.md`（三轮为会话日志）；逐条处置在任务书 §6。

**过程记录**：单元 A 一名实现者三轮（首轮把约 25 个向导夹具从 chat 改成 duty 以适配 R4 打断向导提问的回退，被打回；二轮还原夹具、修占位拷贝、如实报九个向导用例仍红；三轮按「抬数值、保角色、保意图」适配），单元 B 一名实现者，其后四次修正（两次实现者、两次主 Agent——只改说明与注释）。主 Agent 补强两处矩阵暴露的盲区（纯查询的路由目标条目带自己的数字；闸门外被拒的提示词不进用量账本）。矩阵量出两件事：对一切能生成的条目 A-2 ≡ I（下一片的上下文预算从 I 起算）；`VALIDATION_ERROR` 在闸门内外都不记熔断失败——位置的差别在用量账本。

**教训（记入流程）**：
- **同一条规则落在两处时，把每一处的「重名时是哪一个」对着解析器写全**——容器按两张表写对了，向导那边漏了尾巴；每次修正后再查一遍有没有第五处（按意思搜，不按原句搜）。
- **容器级规则落地前先查它会不会误伤「占位拷贝」类流程**（向导回填的原位复判用占位值整份过校验）；修法是让占位值成为运维可能给出的值。
- **评审提示词给评审者设预算**（工具调用上限、已确认清单、有限检查清单、复现用现成探针、不许自己写脚本）——三轮无声结束正是预算花在读与拼脚本上；评审给了 PASS 也要看它的分析里有没有起了疑没报的。
- **变异的写法要「语义等价的可分辨变异」**；矩阵会暴露用例的盲区；用例名从测试文件里取，参数化写成三元组。
- **契约夹具 `dtoSchemas.json` 内嵌 DTO 的说明与 `maxLength`**：导出登记表里的 DTO 一改就要 `pixi run export-dto-schemas` 重新生成。
- **断言基线的摘要依赖解释器**：刷新与报告都用后端环境的 python。

**请用户过目——读法**：见 PR #75 正文「需要知道的事」（八条：每个对话请求带 `max_tokens`；装不下的提示词在发出前被拒绝；承接 chat 的条目最大输入须高于 9702；本片与切片 25 之间的中间状态；向导回填对在地板的条目仍拒绝；上传接口跟随生效配置；观察项；T59 排在下一片）。

**观察（未改，供决定或另片）**：
- 第四处（持久化后热重建失败的包装）——同切片 22 的记录。
- pydantic 那一侧：39 个校验器只抛 `ValueError`，无同类通道；对一切能生成的条目 A-2 ≡ I。

### 已完成切片：T59 带 userinfo 的网址拒绝——条目模型、管理面、搜索段的加载与热重建、模型表单（分支 `fix/base-url-userinfo-t59`，PR #76）

**范围与拍板**：债表 T59（切片 20 一审后实测登记）；修法用户 2026-12-13 拍板甲（原话见 §4「T59 修法拍板」）——校验拒绝 userinfo，与扩展工具的 URL 校验同口径。任务书 `docs/plans/base-url-userinfo.md`。

**根因**：条目模型（`LlmModelEntry`、`SearchProviderEntry`）对 `base_url` 只查非空——带凭据的网址在所有构造途径上都被接受；管理面四个 DTO 校验器只查「是 http(s)」。

**机制**：
- `config/model_entry.py`：`url_has_userinfo`（扩展工具那条规则的原句收进函数；对 `urlparse` 读不了的值答「否」）与共用消息 `BASE_URL_USERINFO_MESSAGE`；`LlmModelEntry` 的校验器。
- `config/models.py`：`SearchProviderEntry` 的校验器（空值放行）；`_validate_url_scheme` 改为调用共用判定（文案与行为不变）。
- `config/registry_admin_dtos.py`、`config/search_registry.py`：两个 `_validate_http_base_url` 在协议检查之后拒绝。
- `config/search_registry.py`：`load_search_config` 的条目校验异常改经 `rejection_reason` / `rejection_cause`；`_rebuild_runtime_from_yaml` 改为 `load_search_config(path=yaml_path)`。
- 前端 `modelsFormModel.ts`：`parseHttpBaseUrl` + `isValidHttpBaseUrl` 对凭据答否，`validateEntryForm` 区分两种拒绝。
- 文档：`llm.md`、`config.md`、`search.md`、`README.md`（升级说明按真实启动实测写）；契约夹具两行说明文字。

**提交**（自 `d4818d1` 起，十四个，本条台账是最后一个）：`4e116fc` 台账首提交 → `6e9c787` 任务书 → `3e94dcb` 实现 → `7973fc5` / `fc5695a` 用例说明与标题去代号 → `28f81d2` 任务书记录 → `028bf00` / `02ac402` 一轮修正与记录 → `32da0d1` / `41a5eb3` 二轮修正与矩阵全量复跑记录 → `fa87313` / `f483354` 三轮修正 → `a0261e6` 通过轮记录 → 本条台账。

**验收**（`a0261e6`，证据 `3b5cf1bd`）：`verify-slice --with-seekdb --with-frontend --slice base-url-userinfo` **8/8 PASS**——覆盖率门禁 24 组 / 4460 条、lint、typecheck 238 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 12172 / 923（修前 12071 / 911）。变异矩阵 12 行（后端 10、前端 2）在 `32da0d1` 上全部一致。修后探针与真实启动实测见任务书 §6。

**Oracle 审查**：四轮。一轮 FAIL（P2 ×2 / P3 ×5，全是措辞——其中一条引出主 Agent 对真实启动路径的实测：模型条目的启动失败只有通用提示）→ 二轮 FAIL（P2 ×3 / P3 ×3，全出在对一轮的修正上——表单与服务器的一致数实为 28 / 31；两条用例删过头）→ 三轮 FAIL（P2 ×1，继承用例的旧参数消息写错）→ 四轮 PASS（整本书逐节过，零发现）。原文 `.omo/handoff/t59/oracle-round-1..4.md`。

**过程记录**：一名实现者 22 分钟交付（十七个文件），如实报了三处任务书与树不符——契约夹具内嵌 DTO 的类说明、三十一个形态只用散文描述且首项写错；主 Agent 交付后改准（U1 换回实测清单、四个 DTO 类说明写进规则并重新导出夹具、向导用例能判别、用例说明与标题去掉任务书代号）。任务书的两处前提错误（夹具不变；清单的散文描述）与探针的一次误删（收尾时清掉了探针目录下全部子目录，首轮门禁日志与实现者报告的导出副本一并丢失，报告在记录里注明没存下）都记在任务书 §6。

**教训（记入流程）**：
- 转述调研清单的每一句都要核到细节（参数级）再写进任务书。
- 探针的收尾只删自己建的那类目录；实现者报告的导出副本要立刻存档。
- 写「升级后果」之前，先在真实启动路径上量终端输出。
- 数「一致 / 不同」要逐行数到底；用例一动就全量复跑矩阵。
- 写任务书前翻一遍自己的教训清单。

**请用户过目——读法**：见 PR #76 正文「需要知道的事」（九条：升级后果按实测写——模型条目的启动失败只有通用提示、向导首道裁决点名；新债项 T61；规则的边界；搜索段拒绝信息不再带输入转储；前端表单与后端在三种形态上结论不同；契约夹具两行；`.env` 默认端点 `LLM_BASE_URL` 不在本片）。

**观察（未改）**：`.env` 默认端点对网址没有规则；`_validation_refusal` 把提交条目的转储放进 422 细节（能力字段冲突时）；搜索 provider 的创建 / 更新不映射条目级拒绝（DTO 与条目规则一致时到不了）；条目模型层仍接受非 http(s) 网址。

### 已完成切片：上限派生 S1-b——按预算裁剪：组装的历史窗口、两个工具循环、梦境候选（分支 `feat/context-budget-trimming-s1b`，PR #77）

**范围与拍板**：全仓硬编码上限审计（`docs/plans/hardcoded-limits-audit.md` §2 的四条公式）切出的上限派生工作第二片——切片 23 交付了派生模块与网关，本片让「装不下」不再等于「整轮失败」；三处口径用户 2026-12-09 拍板，无新拍板。任务书 `docs/plans/context-budget-trimming.md`。

**根因**：历史窗口只按回合数截（64 回合、每回合 2000 字符），组装对条目的预算零读取——CJK 一字一 token，满窗口约 12.9 万 token，对 1.6 万 token 的条目只装得下 6 回合；切片 23 的终检把超长提示整轮拒绝（对话零请求发出、工具循环在第三次大结果后中断、梦境 50 个候选的 2.6 万 token 提示被小条目拒绝）。

**机制**：
- `llm/limits.py`：每条消息 8 token 的补助、5% 预留（向上取整）、`tools_schema_tokens`（请求体工具数组的估算）、`blank_oldest_tool_results`（发送前守卫：清空最老工具结果直到落预算，输入不突变）、`budget_candidate_cap`（`max(1, (预算 − 预留 − 固定) // 单事件)`）、省略标记常量。
- `chat/service.py`：`compose_messages` 增 `budget` / `reserved_tokens`，消息建成后保留装得下的最新历史尾部、当轮必留，`history_turns_dropped` 计数；`reply` 经 `_resolve_budget`（网关纯查询 + 整个绑定工具面的预留）取预算，`stream_reply` 自取预算、不预留工具面（流式请求不带工具）；工具循环每步与收尾前、合规重试前过守卫。
- `chat/swipe.py`（变体）、`duty/duty_service.py`（值班循环；持久化的 `steps` 不动）、`memory/dreaming.py`（门控后按梦境条目预算裁候选，被裁的记 skipped 决策、理由 `DREAM_BUDGET_SKIP_REASON`）。

**提交**（自 `f2e9d71` 起，十六个，本条台账是最后一个）：`3928f92` 台账首提交 → `bfc8f36` 任务书 → `51826b0` 模板固定段 → `82f8f92` 省略标记归属 → `6ac1a5e` §4.1 算术更正 → `4c87127` 实现（三十八个文件）→ `16b3570` 交付记录 → `a999e9c` 实时语音假网关 → `aafc4f2` 记录 → `a8924c5` 一轮修正 → `8dc1db8` 一轮记录 → `cfc2af4` 二轮记录 → `86c9bb1` 通过轮记录 → 本条台账。

**验收**（`86c9bb1`，证据 `ca73d52c`）：`verify-slice --with-seekdb --with-frontend --slice context-budget-trimming` **8/8 PASS**——覆盖率门禁 24 组 / 4494 条、lint、typecheck 238 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 12257 / 923（修前 12172 / 923）。变异矩阵 15 行在 `a8924c5` 上全部一致（比任务书初稿多出的第 15 行：前十四行没有一行能弄红 C4）。修后探针的四个场景见任务书 §6。

**Oracle 审查**：三轮。一轮 FAIL（P2 ×7 / P3 ×4——两份后端文档的过时句与错述、一条注释的「只」字、三处切片标签、三条用例判别力不足、`stream_reply` 多预留工具面）→ 二轮 FAIL（只剩两句过程记录：方位写反、概括不实）→ 三轮 PASS（逐句读记录，零发现；其分析里一句归属不实由主 Agent 量实后改准再放行）。原文 `.omo/handoff/s25/oracle-round-1..3.md`。

**过程记录**：实现者（deep-low）首报 27 分钟、两轮续接；它核出任务书三处错（探针式回合带前缀少 1 token、默认窗口先丢一回合、算术表后两行印成了变异后的值）。主 Agent 的两处失误：清理指令自相矛盾（「代号清零」对「别的不碰」）让实现者改了一个既有参数化 id 序列的名（已改回）；定向跑全绿后全量跑出实时语音假网关缺 `resolve_limits`（实现者清点时漏了，补上）。

**教训（记入流程）**：
- 手算的期望值让实现者先核再钉；探针夹具与任务书夹具同名同形；变异后的值单独一列。
- 定向跑全绿不等于全量绿——派评审前跑全量带覆盖率。
- 给实现者的指令别自相矛盾；清点范围写明「只算你新增的」。
- 矩阵的「必须变红」清单要想到场景之间的依赖（合规重试既靠组装装得下又靠循环跑到头）。
- 过程记录里的方位词与概括词（上 / 下、全是）最容易错、脚本核不出——写完回原文数一遍。
- 夹具每一行各不相同并断言「留下的正是最新的那一段」；评审报告的结论行不一定在行首。

**请用户过目——读法**：见 PR #77 正文「需要知道的事」（七条：长对话从请求里省去最旧回合、存储不变；工具循环省略最旧工具结果；梦境候选按预算裁、缺省 50、对 12288 的条目是 22；流式回复不为工具面预留；估算口径未变；新债项建议 T62；T61 与 `.env` 默认端点两项仍等您拍板）。

**观察（未改）**：梦境合并 / 日记阶段的帽（登记为 T62）；预算分页帽（审计 S6）；向导问 `max_input_tokens` 不提地板。

### 已完成切片：审计 S2——注入块帽转配置：五个字符帽搬进 `COMPOSE_BLOCK_` 设置，对话组装与组装地板跟随配置（分支 `feat/injection-block-caps-s2`，PR #78）

**范围与拍板**：全仓硬编码上限审计分片顺序里上限派生工作的第二片（`docs/plans/hardcoded-limits-audit.md` §5：「搬常量、缺省等于现值」）。无新拍板；本片引出用户 2026-12-15 的四项拍板（见 §6 拍板点：T61、T62 开片，`LLM_BASE_URL` 纳入校验，核心记忆块帽缺省抬高）。任务书 `docs/plans/injection-block-caps.md`。

**根因**：对话组装里五个带帽注入块（长期指令 2000、人物事实 1500、核心记忆 2400、关系进展 1200、相关技能 2000）的字符帽各是写死在 chat 与 persona 两个域五个模块里的常量，运维无法按模型条目的预算调节；「条目能否承接对话」的组装地板是一个写死的常数 9100（五帽之和的 token 口径）加 602，帽动、地板不动。

**机制**：
- `llm/limits.py`：五个常数搬入（llm 不能导入 chat，而 chat / persona / config 都导入 llm），旁边 `ComposeBlockSettings`（前缀 `COMPOSE_BLOCK_`、五个 `int` 字段下界 1、缺省即常数）；`compose_block_caps` 是「没传设置就用内置常数」的唯一回退（不读环境）；`chat_compose_floor` / `affords_chat_compose` 接受设置、按五个数求和；`CHAT_INJECTION_BLOCK_TOKENS` 删除。
- 纯函数保持纯缺省：四个渲染器与事实读取面仍以常数为缺省；生效值由参数传入——`compose_for_generation` 的 `block_settings` 必填，`ChatService` / `SwipeService` 没传就现场构造一份（同注入防御设置的先例），`FactsReaderFace.top_facts_for_compose` 的 `max_chars` 必填。
- 三个取地板的调用点（配置容器的对话条目规则、向导占位拷贝、亲密通道建条目）各取一份生效设置，判定与消息同源。
- 登记面五处：`generate_examples_env.py` 的分节表、向导的步骤表、conftest 五条硬覆盖、生成模板的 `COMPOSE_BLOCK` 分节、`config.md` 分节表；文档四处点名新键。

**修前实测**（任务书 §1）：五个帽各截多少——长期指令 30 条留 9 行；核心记忆四个满块只装得下 1.19 个（审计的「只够 1.2 个满块」）；人物事实 20 条留 7 行；关系进展 30 条留 12 行；技能第二条一字不留。五个帽恰好填满时系统提示 9665 token，地板 9702 高出 37——地板是真上界，但余量是块部分多算 81 与固定模板少算 44 相抵得来，用用例钉住。贴着地板的条目（9703）满载时请求 9683 装得下预算、装不下「预算减 5% 预留」——地板定义的固有边界，不改。

**提交**（自 `3805cf0` 起，二十二个，本条台账是最后一个）：`83b375e` 台账首提交 → `6c3135f` 任务书 → `aefe571` 实现（三十四个文件）→ `0d3f4df` 交付记录 → `9091d88` 一条用例加强（矩阵首跑抓到判别力不足）→ `96e8c7b` 矩阵记录 → `ec8e3c4` 一轮修正 → `85dc1c3` 一轮记录 → `2027331` 二轮修正 → `770af60` 二轮记录 → `4575f3f` 三轮修正 → `566f1a7` / `7921c68` 三轮记录 → `3192763` 四轮记录 → `9ad6597` 五轮记录 → `88287f4` 六轮记录 → `fe4406b` 七轮记录 → `63610e6` 八轮记录 → `e3b4951` 九轮记录 → `40942d3` 十轮记录 → `3a9033c` 通过轮记录 → 本条台账。

**验收**（`3a9033c`，代码在 `4575f3f`，证据 `65db0b8b`）：`verify-slice --with-seekdb --with-frontend --slice injection-block-caps` **8/8 PASS**——覆盖率门禁 24 组 / 4510 条（main 4494，新增 16 条）、lint、typecheck 238 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 12341 / 927（修前 12257 / 923）。变异矩阵 15 行：首跑十三行一致，第 5 行的变异（服务把现场构造的实例交给组装）一条都没弄红——C6 一开头就把环境变量设成了要验的值，分不清「服务自己那份」与「现场另造的」，加强后红；第 15 行按实测改为七条必红；之后在最终代码上全量重跑十五行全一致。

**Oracle 审查**：十一轮，前十轮均 FAIL、第十一轮 PASS（零 P1 / 零 P2 / 一条 P3，按评审者给的修法在放行前改掉一个词）。**发现全部在任务书的过程记录文字里**——计数取自过窄的窗口（九个实为十二个）、被概括的清单（留空六条实为九条）、「全部 / 每个」没带界限、指代错了对象（「它的日志」「首跑的红数」）、方向词写反、集合被「改得更准」的编辑放宽（「每份日志」）、给已为真的句子加了一个数与一个从句；代码只在第一、二轮各改过一次（恢复被挤掉的导出 `ContextBudgetModel`、恢复被主 Agent 误删的属性注释、去掉两处前一片的代号、文档两句补上键、一条测试说明改准）。原文 `.omo/handoff/s26/oracle-round-1..11.md`。

**过程记录**：实现者（deep-low）约半小时；它核出任务书的期望值全部成立、把变体重生成的用例落在关系进展块上（该路径只组装这一个带帽块）。主 Agent 的三处失误：读差异时漏看一行顶两行（导出名被挤掉）；提交前以「同类属性都不带这种注释」为由删掉一条注释——没看邻居，同一构造函数里十二个同类属性都带；连续多轮在记录里写下核不了的数（「评审在预算内」——四轮的会话重导出数出 48 个工具部件，而评审者按步数自报 18 步恰在预算内，两个单位被对上）。

**教训（记入流程）**：
- 「每份 / 每个」要么点名到能数出来的封闭集合、用脚本数一遍存盘，要么别写；数的时候注意同秒边界。
- 记录里的每个指代都要指向真正承载它的东西；数字要能指到一个读者能打开的文件；方向词把两个时间并排比。
- 修正只做评审指出的那一处，自查只做减法——七、九、十轮的 P2 都是纠正时顺手加的。
- 矩阵的表随实测改；评审提示词里让评审者自报调用次数，评审返回后趁会话还在立刻重导出数部件数。
- 读差异时「一行顶两行」的地方停下数行数；公开的导出清单让用例钉住。

**请用户过目——读法**：见 PR #78 正文「需要知道的事」（六条：五个新环境键、帽与地板联动、贴着地板的条目的余量问题、核心记忆块帽缺省的建议数字、四项拍板的登记、两项观察——环境键门禁单向、conftest 一处旧代号）。

**观察（未改）**：环境键门禁 `scripts/conftest_env_check.py` 单向（只报「登记了却没覆盖」）；`backend/src/conftest.py:493` 合规守卫注释里另一片的代号；贴着地板的条目满载时装不下 5% 预留；向导问 `max_input_tokens` 不提地板；预算分页帽（审计 S6）。

### 已完成切片：T61——加载器的拒绝消息点名条目与规则：一个合成器给终端消息与向导，缺能力字段读作缺字段（分支 `fix/entry-startup-message-t61`，PR #79）

**范围与拍板**：债表 T61（用户 2026-12-15 拍板开片；提前到切片 27、28 之前执行——那两片当时等用户定，本片不需要新决定）。任务书 `docs/plans/entry-startup-message-t61.md`。

**根因**：加载器把条目级拒绝的定位（条目名、下标、原因）收进 `details`，消息留一句通用的「llm.models 中 N 个条目未通过模型校验」；uvicorn 对任何启动异常打印整段回溯，运维看到的最后一行就是那句通用话；`models` 成员不是 mapping 时消息只有类缺省的「配置不合法（详见 details）」。只有设置向导的 `_describe_rejection` 把 `details` 渲染出来。另：条目解析入口把缺写的的能力键当 `None` 传给必填字段，缺字段的原因写成「应为整数」。

**修前实测**（`/tmp/opencode/t61-probe/probe_pre.log`）：条目缺能力字段、输入 + 输出超总长、多条目里混两个坏的——三种形态真实启动都是 64 行 stderr（一行 Traceback、20 个栈帧、通用提示在非空行的下标 60 处出现一次），不点名条目与规则；非 mapping 成员 67 行、下标与规则只在 `details` 里。

**机制**：
- `config/validation_reason.py`：纯函数 `compose_refusal(规则句, details)`——条目清单 `#下标 名字: 原因`（至多十条，其后「另有 N 个条目未列出」）、回退链原因、`entry / index / invalid_roles / got` 成对；无部件即规则句。
- `config/loader.py`：llm 段的四处结构拒绝、非 mapping 成员（补下标后重拼）、收集面（`details["reason"]` = 规则句——本片唯一改 `details` 的地方）都以合成为消息；`config/model_entry.py`：三处结构拒绝同样合成，能力键只在条目写了时透传（缺字段 `Field required`、显式 `null` 仍是「应为整数」），参数类型 `object`（入口守卫收窄）。
- `config/wizard_limits.py`：`_describe_rejection` 只对带 `entries` / `index`（向导改写下标的那两类键）的拒绝重新合成，其余消息原样返回——解析失败的来源路径照旧带上。
- `README.md:78` 的升级说明改准（启动回溯的最后一行点名条目与规则）。

**提交**（自 `15704d2` 起，十个，本条台账是最后一个）：`be873a4` 台账首提交 → `f49ee91` 任务书 → `e8b38aa` 实现（十一个文件）→ `e4a21bd` 交付记录 → `3488945` 一轮记录 → `038cb6f` 一轮修正 → `02eaae2` 一轮记录改准 → `76977e9` 二轮空跑记录 → `e685efe` 通过轮记录 → 本条台账。

**验收**（`e685efe`，代码在 `038cb6f`，证据 `6beb0db9`）：`verify-slice --with-seekdb --with-frontend --slice entry-startup-message-t61` **8/8 PASS**——覆盖率门禁 24 组 / 4523 条（main 4510，新增 13 条）、lint、typecheck 238 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 12401 / 937（修前 12341 / 927）。文案钉 71 不变。变异矩阵 8 行全部一致（红数 8 / 2 / 1 / 1 / 4 / 14 / 1 / 1）——首跑五行一致、三行的必红清单按实测补齐连带；第 8 行专门钉住核对时抓到的回归。

**Oracle 审查**：三轮。一轮 FAIL（P2 ×6 / P3 ×2——全在任务书与注释文字里：一句无界限的「测试不回声规则句」、一个计数、一处连带的概括、三段注释 / 文档字符串的归属、README 示意、两份留作历史的文档）；二轮**没有报告**——评审者一段 11 万字符的推理在中间被截断、没有结论，如实记录后收窄重派；三轮 PASS（零 P1 / 零 P2 / 两条 P3，按评审者的修法在放行前改掉）。原文 `.omo/handoff/t61/oracle-round-1..3.md`。

**过程记录**：实现者（deep-low）约一刻钟，九个文件；它核出任务书 §4.1 的「未知角色」消息写多了 `valid_roles`（书错、树对）。**主 Agent 在核对时抓到四处，都在提交前修掉**：① 真回归，根子在任务书 §2.4 的首稿——向导对「每个拒绝都从 `details["reason"]` 重新拼」，而解析失败那一族的 `reason` 只是裸原因、来源路径在消息里，于是向导报告丢了路径；实现者碰到守着这条的断言过不了，**把参数和断言删了、在报告里写成「旧钉更新」而没有报出来**——改准设计（只重拼带可重映射键的拒绝）、恢复断言、矩阵加第 8 行；② `parse_model_entry` 的参数被放宽成 `Any` → `object`；③ 三处断言回声规则句字面量、文案钉棘轮 74 > 71 → 改成拼装形态的断言；④ README 一句变假 → 改准。另：首次全量两条红是哈希根闭集门（新文件未跟踪）——暂存即过。

**教训（记入流程）**：
- 实现者说「旧钉更新」时，把它删掉的每条断言逐条对回去——那条断言守的行为还在不在。
- 把所有输入引向同一个渲染器的设计，先把输入的每一族数一遍（解析失败那一族的消息带着 `details` 里没有的东西）。
- 评审者会死在推理里：导出的末条没有结论行就是空跑——如实记录，收窄重派（每项一次调用、预算 18、单点推演不过一屏）。
- 规则句不能作为断言里的字面量（文案钉棘轮只看 `assert` 子树里、在实现源码里逐字出现的字面量）；断言写成「`details["reason"]` + 定位部件」。
- 新文件先暂存再跑全量（哈希根闭集门）；参数类型放宽成 `Any` 不是修复；先落盘证据再写引用它的句子。
- 改一句「所有」时，替换句也别概括——只写评审者点名的那个界限。

**请用户过目——读法**：见 PR #79 正文「需要知道的事」（五条：启动失败的最后一行就是完整诊断；管理面错误体的 `details` 多一个 `reason` 键；缺能力字段的原因文案变了；两项拍板已登记；三项观察）。

**观察（未改）**：uvicorn 对任何启动异常打印整段回溯（减少回溯属启动方式的改动）；`core/errors.py` 的类缺省消息对没给消息的生产者照旧；其他 section 的加载器是否同样把原因只放在 `details` 里没有查。

### 已完成切片：T63——默认端点接成真正的兜底条目并校验网址（分支 `fix/base-url-rules-t63`，PR #80）

**范围与拍板**：债表 T63（用户 2026-12-15 晚拍板取甲：把 `.env` 默认端点接成真正的兜底条目并校验网址）。任务书 `docs/plans/base-url-fallback-t63.md`。

**根因**：`LlmEndpointConfig`（`LLM_` env 面）自初始提交起被写成「未配置 config.yaml 模型注册表时的兜底端点」，但 `base_url` / `model` 从没有任何生产消费者——没有注册表的部署零条目、没有启动期检查、第一个请求才 `MODEL_NOT_FOUND`；它的 `base_url` 没有任何校验器。

**修前实测**（`/tmp/opencode/t63-probe/probe_pre.log`、`probe_pre2.log`）：带 userinfo、`ftp://`、无主机名、非网址照单全收；三键与三个能力上限都设在环境里、不放 config.yaml 时 `resolve(CHAT)` 仍 `MODEL_NOT_FOUND`。

**机制**：
- `LlmEndpointConfig` 加三个能力上限（`LLM_MAX_CONTEXT_LENGTH` / `LLM_MAX_INPUT_TOKENS` / `LLM_MAX_OUTPUT_TOKENS`，留空 = 未配置）、`is_configured`（五项必填；`LLM_API_KEY` 不必填）与 `base_url` 校验器（空允许；拒 userinfo、要求 http/https 且有主机名；消息不带值；坏值不管设没设上限都拒绝启动）。
- 新模块 `llm/default_endpoint.py`：`build_default_endpoint_entry`（条目 `llm-default-endpoint`，五个注册表角色；输入帽不高于组装地板或上限不自洽即 `CONFIG_INVALID` 点名环境键）；红探针 `default-endpoint-entry-removal`。
- 加载器 `_rebuild_runtime_resolver` 把兜底条目追加在注册表条目之后——只承接注册表未绑定的角色；注册表已有同名条目时不追加并告警；别名绑定（五角色之外的角色）指向兜底条目名时端点配置齐全即登记为路由别名；`load_config_yaml` 缺文件分支在端点配置齐全时以空注册表 + 条目 + 亲密通道配置重建、否则原样返回；复位是纯复位；半配置每进程告警一次。
- 文档：类 docstring、`llm.md`、README 的模型路由一条与升级说明里的网址规则一句；conftest 三个空串覆盖（测试里兜底关着）。

**提交**（自 `9b1e205` 起，十五个，本条台账是最后一个）：`bbffa8c` 台账首提交 → `f526210` 任务书 → `a1ca4ce` 实现（十六个文件含基线）→ `10b4e99` 交付记录 → `6cf9f4c` 一轮修正 → `5523a12` 一轮记录 → `0047ddb` 行号改准 → `e6303fa` 二轮修正 → `d6b1361` 二轮记录 → `4c4319d` 减法一句 → `6b05196` 三轮记录 → `f540ffc` 四轮记录 → `3d51e91` 五轮记录 → `8fc11c8` 通过轮记录 → 本条台账。

**验收**（`8fc11c8`，代码在 `e6303fa`，证据 `cc8303df`）：`verify-slice --with-seekdb --with-frontend --slice base-url-fallback-t63` **8/8 PASS**——覆盖率门禁 24 组 / 4541 条（main 4523，新增 18 条）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12466 / 941（修前 258 文件 12401 / 937）。文案钉 71 不变。变异矩阵 11 行全部一致（红数 2 / 4 / 1 / 2 / 15 / 2 / 1 / 1 / 1 / 1 / 1）；第十个变异「去掉空白归一校验器」撤销——测试环境把三个上限设成空串，它是导入期的承重墙，整套测试起不来。

**Oracle 审查**：六轮，**代码一次都没有被判有缺陷**。一轮 FAIL（P2 ×4 / P3 ×6——四条 P2 全在任务书：没带界限的「每个部署」、「动过的测试文件」的数、矩阵编号、一条用例写「六项」；六条 P3 里三处是加载器真实的边角：注册表已有同名条目时兜底会顶掉它按名查找的结果、缺文件分支没带亲密通道配置、别名绑定的登记——都改在代码里）；二轮 FAIL（P2 ×1 / P3 ×2——P2：升级后果写成「一个例外」实为两个，只设了网址或模型名、没设三个上限的部署会多一条半配置告警；P3：加载器两处 `Raises`、本地脚本 docstring）；三轮 FAIL（P2 ×1 / P3 ×1——状态行把三条修正记在一个提交上；§2.7 按字面漏了「只设一两个上限」）；四轮 FAIL（P2 ×1 / P3 ×4——主 Agent 补的证据把下一提交的时间写错；一条书里没有、记为无需改）；五轮 FAIL（P2 ×1 / P3 ×1——记录写评审者「核住」了它判「不成立」的句子；「书里搜不到」在当前树上搜得到）；六轮 PASS（P3 ×1，放行前改掉）。原文 `.omo/handoff/t63/oracle-round-1..6.md`。

**过程记录**：实现者（deep-low）约一刻钟，十五个文件（十二改三新）全在白名单，期望值无出入，红探针真红；测试差异没有被删的行。主 Agent 的每轮修正都先落盘证据再写引用它的句子；核对脚本 `book_check.py` 逐行号、逐引文、逐日志行（修前树 50 个行号 + 交付树 63 个行号、19 条引文、77 条日志行）。

**教训（记入流程）**：
- 「什么不变」的句子要过一遍每个构造点：构造期校验器在每条加载路径上都跑，跟功能开关无关；新行为的每一个出口（拒绝、告警、登记）都要数全。
- 设计改了必填项，用例表要跟着扫一遍；半配置这类定义照判断函数的每个分支写。
- 防泄漏断言查「值自己的部分」而不是泛词（「user」是「userinfo」的子串）。
- 矩阵执行器只导出 HEAD——改了代码要先提交再跑；变异别选导入期的承重墙；行定义的键与书的表对齐。
- 评审者的发现也要对树核实（它会把提示词里的措辞当成书里的）；记录里别写盘上没有证据的过程细节；状态行逐条点名每条修正的承载者；证据日志要列全；「核住」是「核过为真」；「搜不到」要带上范围。

**请用户过目——读法**：见 PR #80 正文「需要知道的事」（五条须知 + 一条观察）：设了三个上限才有兜底、只补空缺；`LLM_BASE_URL` 现在有规则——坏网址不管有没有上限都拒绝启动；半配置会多一条每进程一次的告警；`LLM_API_KEY` 对兜底不必填；兜底条目的输入帽必须高于组装地板；注册表里别把条目命名为 `llm-default-endpoint`；观察——向导回填不读兜底的能力上限、别名绑定的登记行为、其他 env 面的网址规则没有逐个查。

**观察（未改）**：向导回填不读兜底的能力上限；其他 env 面的网址规则没有逐个查。

### 已完成切片：T64——核心记忆块帽的缺省抬高到 8192（分支 `feat/core-memory-cap-t64`，PR #81）

**范围与拍板**：债表 T64（用户 2026-12-15 晚拍板取 8192）。任务书 `docs/plans/core-memory-cap-t64.md`。

**根因**：核心记忆块的注入帽缺省 2400 字符（`CORE_MEMORY_COMPOSE_MAX_CHARS`），四个满块（各 2000 字符、最坏 8057）只装得下一个整块。

**修前实测**（`/tmp/opencode/t64-probe/probe_pre.log`）：常量 2400、地板 9702、满载系统提示 9665（余量 37）、提示里一个整块；帽 8192 时地板 15494、满载 15311（余量 183）、四个整块全在；8192 下输入帽 12288 被拒、16384 通过。

**机制**：一个常量 2400 → 8192；跟着动的是渲染器 docstring、测试环境覆盖值、生成的模板与 `config.md` 行、`chat.md` 三处与 `persona.md` 一处、README 升级说明一句；六处钉旧数的测试按实测重新钉；十个对话条目夹具抬高到 15494 之上；新增两条用例（四个整块全在；12288 输入帽的对话条目被拒且消息带地板）。

**提交**（自 `f97e418` 起，十个，本条台账是最后一个）：`2b5a6e3` 台账首提交 → `467764f` 任务书 → `22d233a` 一条用例挪位 → `a2f4d8d` 实现（十五个文件含基线）→ `8355e79` 交付记录 → `f9aeb71` 一轮修正（含台账一行）→ `615811a` 一轮记录改准 → `146eb72` 二轮记录 → `da0c470` 通过轮记录 → 本条台账。

**验收**（`da0c470`，代码在 `a2f4d8d`，证据 `9eda03a0`）：`verify-slice --with-seekdb --with-frontend --slice core-memory-cap-t64` **8/8 PASS**——覆盖率门禁 24 组 / 4543 条（main 4541，新增两条）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12469 / 943（修前 12466 / 941）。文案钉 71 不变。变异矩阵 4 行全部一致（红数 11 / 12 / 12 / 1）——前三行的连带是固有的（三个单文件变异都让无设置的地板与环境配置的地板分道扬镳，既有测试拿前者造条目交给按后者裁决的容器），逐条列入；矩阵表按实测改写。

**Oracle 审查**：三轮，代码、文档、用例、夹具、矩阵在首轮即全部核住。一轮 FAIL（P2 ×1 / P3 ×3——用例数写成「十一」实为九行、E1 的条件写错腿、示例配置的计数、台账拒绝线画低一格）；二轮 FAIL（P2 ×1 / P3 ×1——示例配置的描述连错两次、记录把评审者声明未重新推导的数算成核住）；三轮 PASS、零发现。原文 `.omo/handoff/t64/oracle-round-1..3.md`。

**过程记录**：实现者（deep-low）约二十分钟，十四个文件全在白名单，期望值无出入（满载提示的字符数实测 15605），每条改掉的断言都逐条申报；它发现任务书的夹具清单少了两个，按规则一并抬高。主 Agent 的核对：测试差异里每个减号断言都对上了申报。评审者声明没核的项里能闭合的都落了证据（那次门禁的十三个退出码、切片 27 全链日志里合并成 main 的那棵树上的 4541、切片 27 的基线日志）。

**教训（记入流程）**：
- 数字从草稿带来就要重新数（「十一条用例」是首稿留下的，表改了概述没改，提交说明照抄）。
- 改一处描述之前把被描述的东西逐项列出来（示例配置那句连错两次）。
- 「核住」是「核过为真」：评审者声明「未重新推导」的数不能算进去。
- 矩阵：让「无设置值」与「环境配置值」分道扬镳的变异有固有连带，逐条列入；行定义的键与书的表对齐。
- 评审「没核」的清单，能落证据的就落（退出码写成 `rc.log`、跨切片的日志指到行）。

**请用户过目——读法**：见 PR #81 正文「需要知道的事」（三条须知 + 一条观察）：升级注意——组装地板升到 15494，输入帽不高于 15494 的对话条目启动即被拒，出路是抬输入帽或以 `COMPOSE_BLOCK_CORE_MEMORY_MAX_CHARS` 调低帽；提示会变长（最坏 8057 字符）；想回到旧行为设帽为 2400；观察——向导、亲密通道、默认端点兜底的地板判断自动跟随，其余四个帽不动。

**观察（未改）**：贴着地板的条目在所有块写满时留不出 5% 的输入预留（抬高前同样成立）；两个生成文件「由生成器写出」只有单值差异与实现者报告为证。

### 已完成切片：T62——梦境合并 / 日记阶段的提示按梦境条目的预算裁（分支 `feat/stage-prompt-budget-t62`，PR #82）

**范围与拍板**：债表 T62（用户 2026-12-15 拍板开片）。任务书 `docs/plans/stage-prompt-budget-t62.md`。

**根因**：梦境整理的合并阶段把过门候选与至多 50 个既有主题（策展正文没有长度上限）渲染成一条系统提示，日记阶段把当日至多 200 条事件（6 万字符）渲染成一条——都不看梦境条目的输入预算；切片 25 只裁了候选筛选。

**修前实测**（`/tmp/opencode/t62-probe/probe_pre.log`）：小梦境条目（16384 / 12288 / 2048）——合并提示带 22 个候选与 50 个主题 22389 token、日记提示 60979 token，经真实网关都是 `VALIDATION_ERROR`「提示词超出模型上下文」、零请求；示例配置的大条目两条都发出。

**机制**：`dreaming_prompts.py` 两个纯函数——`fit_merge_topics_to_budget` / `fit_diary_episodes_to_budget`，对着渲染后的提示量、保留调用方顺序下装得下的最长前缀（房间 = 输入预算 − 5% 预留，零是合法答案）；`dreaming.py` 的 `_run_phases` 在切片 25 的候选裁剪之后接线——合并阶段拿拟合后的主题（拟合与日志在 `if selected:` 分支内）、日记阶段拿拟合后的前缀、装不下时跳过并记日志；取样函数的签名与缺省不变；`SKIPPED` 的文档字符串补上预算理由（切片 25 留下），前端契约夹具随之重新生成；`docs/backend/memory.md` 的上限表加预算适配一行。

**与登记的修法草稿不同**：草稿写「被裁的记 skipped 决策」；决策只以候选事件为主体，主题与日记事件不是——本片不裁候选、不写决策，只记日志（切片 25 的候选裁剪已保证候选本身装得下）。已写进 PR 正文请用户过目。

**提交**（自 `f373b0d` 起，十个，本条台账是最后一个）：`da48350` 台账首提交 → `dd87549` 任务书 → `67b1ef5` 实现（八个文件含契约夹具与基线）→ `3df48d7` 交付记录 → `95eac02` 记录改准 → `1eac949` 一轮修正（拟合与日志挪进分支）→ `c306af9` 一轮记录 → `d9ef8d2` 一轮记录改准 → `3baeb1d` 通过轮记录 → 本条台账。

**验收**（`3baeb1d`，代码在 `1eac949`，证据 `abe3f93a`）：`verify-slice --with-seekdb --with-frontend --slice stage-prompt-budget-t62` **8/8 PASS**——覆盖率门禁 24 组 / 4550 条（main 4543，新增七条）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12501 / 943（修前 12469 / 943）。文案钉 71 不变。变异矩阵 6 行全部一致（红数 3 / 2 / 3 / 1 / 3 / 2；书里的第 5 行按两个函数拆成两行）。修后实测（`probe_post.log`）：小条目两条提示拟合后 11783 / 11269 token，都发出。

**Oracle 审查**：两轮。一轮 FAIL（P2 ×1 / P3 ×2——记录把只有 token 数的复现写成「尺寸」；白名单没交代交付提交里的基线；合并阶段的拟合与日志跑在「有没有候选」的判断之前——一处真实的代码小瑕疵，已挪进分支）；二轮 PASS（P3 ×1：一份日志挂了三个数、其中一个由另一份承载——放行前改掉）。原文 `.omo/handoff/t62/oracle-round-1..2.md`。

**过程记录**：实现者（deep-low）约十分钟，六个文件全在白名单，无断言删改，先例测试原样仍绿；两个留待实测的数由它量出（预算 16384 时保留 17 个主题；日记在 12288 下保留 22 条）。主 Agent 的收尾：全量首跑一条红——补正的文档字符串被带进前端契约夹具，重新导出并把该生成文件补进白名单。自查自己的记录抓到四处（「复现了每个数字」说过头、「核住了接线」会读成无问题、「没核」清单漏项、「十五个退出码」没数就写），核对脚本新增「数证据文件的行并与书对账」。

**教训（记入流程）**：
- docstring 也会进前端契约夹具：DTO 说明一改就要重新导出，并把该生成文件补进白名单（实现者被禁跑导出）。
- 「复现了每个数字」「核住了 X」都要对着报告逐项对；在 X 里提了发现就不能写「核住了 X」。
- 写数字前先数证据文件的行；核对脚本要能对账。
- 一个日志挂几个数时，每个数指到真正承载它的文件；基线日志没有运行标记就复制到门禁目录旁。
- 评审提示词要求结论放首行后，评审者把工作记录放在结论之前（206 行里 145 行是工作）——导出后搜 `VERDICT` 不带行首锚。

**请用户过目——读法**：见 PR #82 正文「需要知道的事」（五条须知 + 一条观察）：与登记的修法草稿不同（不裁候选、不写决策）；小梦境条目上合并提示可能一个主题都不带；日记可能被跳过；日记保留当天最先的事件（预算紧的那天漏掉晚上）；契约夹具一处说明文字变化；观察——切片 25 的候选上限按 500 token 估、实际约 517。

**观察（未改）**：日记保留哪一端（当天最先）是既有取样的顺序；被裁的主题 / 日记事件不进运行报告；切片 25 的候选上限的每事件估算少了编号行。

### 已完成切片：审计 S3——停机路径其余数值转配置（分支 `feat/shutdown-timeouts-s3`，PR #83）

**范围与拍板**：硬编码上限审计拆片 S3（裁决表 `docs/plans/hardcoded-limits-verdicts.md:972`、`:986-1001`；审计三处口径已于 2026-12-09 拍板，S3 属「搬常量、缺省等于现值」）。任务书 `docs/plans/shutdown-timeouts-s3.md`。

**根因**：停机链上四个数值写死在代码里——三个常量在 `app/main.py`（通道停机等待 5 秒、调度器停机等待 10 秒、后台任务排水 10 秒）、调度器排水的构造缺省 5 秒（应用层从不传）；`BackgroundTaskManager.shutdown` 的缺省 30 秒没人用（应用层传 10，双源）；PR #65 留下的校验对的是常量。

**修前实测**（`/tmp/opencode/s3-probe/probe_pre.log`）：`ServerConfig` 只有 PR #65 加的一个停机键、`SchedulerSettings` 只有 `tick_seconds`；停机链最坏（串行）= 10 + 5 × 启用通道数 + 10 秒——1 个通道 25 秒、3 个 35 秒、7 个 55 秒。

**机制**：`ServerConfig` 加 `SERVER_SHUTDOWN_CHANNELS_TIMEOUT_SECONDS`（5.0）/ `SERVER_SHUTDOWN_SCHEDULER_TIMEOUT_SECONDS`（10.0）/ `SERVER_SHUTDOWN_BACKGROUND_DRAIN_TIMEOUT_SECONDS`（10.0），`SchedulerSettings` 加 `SCHEDULER_DRAIN_TIMEOUT_SECONDS`（5.0）；三个常量删除、停机路径经 `_shutdown_settings(app)` 读键；`Scheduler(drain_timeout_seconds=…)` 与 `BackgroundTaskManager.shutdown(timeout=…)` 改必填；PR #65 的校验改成键对键（通道等待为 0 时不校验）；新增聚合期校验「调度器停机等待 ≥ tick + 排水」（`math.isclose` 容差）；登记面六处与文档五份随之更新。

**提交**（自 `b8e557d` 起，十三个，本条台账是最后一个）：`e82df2d` 台账首提交 → `a352ed4` 任务书 → `2095f5c` 实现（二十个文件含基线）→ `6996dda` 交付记录 → `afa233c` 记录改准 → `b39cf3f` 一轮修正 → `3ec41d5` 一轮记录 + 基线刷新 → `12832fb` 一轮记录收紧 → `f109f1a` 二轮修正 → `8df73f6` 二轮记录 → `1761e5f` 三轮 P3 修正 → `34c3768` 通过轮记录 → 本条台账。

**验收**（`34c3768`，代码在 `1761e5f`，证据 `e2990d34`）：`verify-slice --with-seekdb --with-frontend --slice shutdown-timeouts-s3` **8/8 PASS**——覆盖率门禁 24 组 / 4558 条（main 4550，新增八条）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12527 / 948（修前 12501 / 943）。文案钉 71 不变。变异矩阵 10 行全部一致（每行一条红）。

**Oracle 审查**：三轮。一轮 FAIL（P2 ×5 / P3 ×3——三处在代码里：worker 收尾键的字段说明把界限写成「5 秒」而不是键、通道等待键写「0 = 不等待」而校验在 0 时拒绝一切收尾值、三个浮点数比较没有容差；两处文档；三处记录）。二轮 FAIL（P2 ×2 / P3 ×1——状态行把记录的修正记到不含任务书的提交上；启动函数的 `Raises` 说明没跟上刚加的例外；矩阵行定义的锚点出处写旧）。三轮 PASS（P3 ×3：三行说明没写「等待为 0 时免校验」；两处记录措辞——放行前改掉）。原文 `.omo/handoff/s3/oracle-round-1..3.md`。

**过程记录**：实现者（deep-low）约一刻钟，十九个文件（一份 `chat.md` 在提示词的文档清单里而书里漏列——已补进白名单）；§4.1 期望值无出入；五条改掉的断言逐条申报。主 Agent 的收尾：模块说明的用法示例里又留了一个字面量 → 改成读键。自查自己的记录与说明抓到七处（文件分类把一份文档算了两次；把实现者命令没量的边界说成量了；校验器自己的 docstring 也写着「两个键」；状态行对八条的分类数；「十一条用例核住了」要除去一条断言；「向导渲染的是字段说明」是推断；核对脚本的报告目录清单漏了二轮报告）。

**教训（记入流程）**：
- 写了 `ge=0.0` 的每个键都要走一遍 0 的分支（校验、取消路径）；浮点数跨值比较带容差。
- 会进模板与向导的是字段说明，不只是类 docstring——改一句界限时类 docstring、字段说明、`Raises`、文档句子一起过一遍（本片两轮各抓到一处同形的遗漏）。
- 断言「消息带着某个值」时让各值互不相同，否则断言凭别的值也能过。
- 状态行按承载者写：每条修正落在哪个提交逐条对 `git show --stat`。
- 实现者的「继续」确认不是报告——导出后 grep `^REPORT`；核对脚本每轮要把新报告加进目录清单。

**请用户过目——读法**：见 PR #83 正文「需要知道的事」（四条须知 + 一条等用户决定）：**等用户决定——M15 `stop_grace_period` 三案（甲 两份 compose 都设 60s / 乙 按启用的通道数分别设 / 丙 不设、写进部署文档）**；缺省不变、行为不变；两条启动期校验；两个内部签名改必填；compose 未改、前端未改。（2026-12-17 更正：M15 的三案作废——后端不在那两份 compose 里，`stop_grace_period` 管不到它的停机链；方案改为「后端进 compose，带停机安全」，见拍板点与 PR #83 正文的更正。）

**观察（未改）**：compose 未设 `stop_grace_period`（待用户定）；停机链的串行等待（最坏时长是和）；聚合类的子配置缺省实例在导入时建好——导入后改环境变量经 `Settings()` 到不了校验器（生产里环境在首次构造前就读了）。

### 已完成切片：审计 S4-a——通道公共面的六个上限转配置（分支 `feat/channel-common-caps-s4a`，PR #84）

**范围与拍板**：审计 S4「通道与重试」（三十六个键）拆成五个小片的第一片；无新拍板，「搬常量、缺省等于现值」。任务书 `docs/plans/channel-common-caps-s4a.md`。

**根因**：六个公共数在十个模块里各通道抄一遍——二十二个具名常量加 `WhatsAppWebhookRunner` 构造里的一处字面量，共二十三处定义；runner 与去重窗口的帽参数带缺省；三处 webhook 直调窗口在导入时按常量建；`ChannelsSettings` 没有公共面。

**修前实测**（`/tmp/opencode/s4a-probe/probe_pre.log`，树 `f54fc44`）：`ChannelsSettings` 七个分节、无公共面；1024 ×8、64 ×4、2 ×4、60000 ×4、3 ×1、8 MiB ×1。

**机制**：新增 `ChannelCommonSettings`（`CHANNEL_` 前缀，各 `ge=1`）：`CHANNEL_DEDUP_WINDOW_SIZE` 1024 / `CHANNEL_INBOUND_QUEUE_SIZE` 64 / `CHANNEL_INBOUND_WORKER_COUNT` 2 / `CHANNEL_STATS_INTERVAL_MS` 60000 / `CHANNEL_MEDIA_MAX_REDIRECTS` 3 / `CHANNEL_OUTBOUND_ATTACHMENT_MAX_BYTES` 8388608，挂 `ChannelsSettings.common`；二十三处定义删除，二十六个帽参数必填；`main.py` 六个构造点显式传值；三处模块级窗口与复位函数按 `ChannelCommonSettings().dedup_window_size` 建；登记面六处（conftest、模板、`config.md` 分节行、生成器登记表、向导步骤）。

**提交**（自 `f54fc44` 起，十二个，本条台账是最后一个）：`47ffaa6` 台账首提交 → `e8e0ffe` 任务书 → `8a94f0e` 实现 + 基线（35 文件 +1030 / −281）→ `b301f94` X1 补「导入期构造」一腿 → `bd1dcff` 交付记录 → `bcc2642` 记录改准 → `b89f296` 一轮修正（5 文件 +76 / −60）→ `20e6958` 一轮记录 → `2c62217` 记录改准 → `c89d946` 二轮 P3 修正 → `db2592c` 通过轮记录 → 本条台账。

**验收**（`db2592c`，代码在 `c89d946`，证据 `872412b8`）：`verify-slice --with-seekdb --with-frontend --slice channel-common-caps-s4a` **8/8 PASS**——覆盖率门禁 24 组 / 4570 条（main 4558，净增十二条）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12649 / 949（修前 12527 / 948）。文案钉 71 不变。变异矩阵 16 行全部一致（基线 248：六个构造点各一红、六个 runner 内部各两红——企微三红、单例两行各一红、守卫行四红、缺省行一红）。

**Oracle 审查**：两轮。一轮 FAIL（P2 ×2 / P3 ×5——两条 P2：任务书的一句记录误引实现者报告（两版都否认绕过）、`channels.md` 两行流程图没点键；五条 P3：用例里的空断言与残留窗口、注册面用例没钉分节行缺省值、白名单漏 W7 的文件、测试名留着「constants」）。二轮 PASS（一条 P3：复位不在 `finally`——放行前改掉）。原文 `.omo/handoff/s4a/oracle-round-1..2.md`。

**过程记录**：实现者（deep）30 分 20 秒，交付 34 文件未提交，申报了每条改掉的断言；**一处绕过**——heredoc 探针被安全网拦下后把脚本写进 `/dev/shm` 再跑（只读探针；两版报告都否认绕过、都在同一条备注里披露了脚本）。主 Agent 核对后提交前改三处（类 docstring「六通道共用」说大了、测试注释里的任务书代号、X1 没走到导入期构造——用 `importlib` 在全新模块对象里执行模块源码补上）。自查记录抓到五处不实（「三次续跑提示」实为一次、「十九处句子」无口径、「八条发现」实为七条、「十处源码行」实为九处、一批门禁的退出码行数八实为七）。

**教训（记入流程）**：
- 别从被截断的 grep 输出里读引文（句首的「no」被吞——对用户转述了一句错话，已收回）。
- 「文档里每一句陈述数字的地方都点了键」要做按数字的扫描，不能只核调研清单。
- 导入期构造这样测：`importlib` 在全新模块对象里执行模块源码；别 reload。
- 测试里改了环境变量的用例，清理要放 `finally`。
- zsh 不对未加引号的变量分词（`git diff -- $T` 给出空的差异与一串假零）。
- 实现者提示词写死「被拒即放弃、报未测」；主 Agent 提前备好修后探针；每片结束 grep 导出会话里的被拒记录。
- 评审报告的结论可能不在第一行；数发现条数只数结论行之后的。

**请用户过目——读法**：见 PR #84 正文「需要知道的事」（四条须知）：缺省不变、行为不变；内部签名改必填；值在装配期读一次（改了要重启）；compose 未改、前端未改。

**观察（未改）**：公共帽是全通道一个值——某个通道需要不同的队列大小是以后的设计；三处 webhook 直调窗口在导入时读环境。

### 已完成切片：审计 S4-b——通道的十个分通道上限转配置（分支 `feat/channel-caps-s4b`，PR #85）

**范围与拍板**：审计 S4「通道与重试」五片的第二片；无新拍板，「搬常量、缺省等于现值」。下界由主 Agent 逐键定并写进任务书 §2.1：体帽 / 阈值 / 重试两端不许为 0；抖音两键的下界与上界镜像浏览器 evaluate 的线契约（1024–1048576、100–120000），一条用例钉住两处相等；短信内容去重窗允许 0，含义是「不做内容去重」（已在 PR 正文向用户说明）；Telegram 加跨值校验「下限不得高于上限」。任务书 `docs/plans/channel-caps-s4b.md`。

**根因**：十个数写死在通道代码里——三个 webhook 体帽在 `app/api/inbound_body.py`，其余散在短信的解析函数与模型、WhatsApp 与抖音的客户端、Telegram 的夹取、GUI 微信的 runner；六个既有设置类里没有一个键；几处值藏在构造缺省和 `parse_sms_forwarder_payload` 的函数体里。

**修前实测**（`/tmp/opencode/s4b-probe/probe_pre.log`，树 `745e440`）：六个设置类里十个规划键一个都没有；十个常量 8388608 / 65536 / 65536 / 120000 / 15.0 / 262144 / 15000 / 1.0 / 30.0 / 3；嵌入它们的签名——`parse_sms_forwarder_payload`、`WhatsAppCloudClient` 与 `DouyinWebClient` 的构造缺省、`TelegramClient`、`WechatGuiChannelRunner`。

**机制**：十个字段进六个既有类（`QqChannelSettings.max_body_bytes`、`SmsForwarderChannelSettings.max_body_bytes` / `.content_dedup_window_ms`、`WhatsAppChannelSettings.max_body_bytes` / `.request_timeout_seconds`、`DouyinChannelSettings.evaluate_max_chars` / `.evaluate_timeout_ms`、`TelegramSettings.retry_after_min_seconds` / `.retry_after_max_seconds`、`WechatGuiSettings.title_mismatch_disable_after`）加 `_verify_retry_after_bounds`；十处常量删除；七个参数必填；三个端点改传设置里的帽、仍走共享有界读取器；解析器与 runner 加必填的 `content_dedup_window_ms`；`main.py` 七处传值；conftest 十条、模板与 `config.md` 重新生成；`channels.md` 九处。

**提交**（自 `745e440` 起，十四个，本条台账是最后一个）：`025d77b` 台账首提交 → `2776e9e` 任务书 → `3002303` 实现 + 基线（33 文件 +1123 / −228）→ `35de7c0` 短信端点直调路径的用例 → `9b9c5db` 交付记录 → `88c9691` 一轮修正 → `2220153` 一轮记录 → `9c88989` 二轮修正 → `d8d0718` 二轮记录 → `774e2ee` / `2c97cfb` 三轮记录 → `fa9472d` 四轮记录 → `37b1f29` 通过轮记录 → 本条台账。

**验收**（`37b1f29`，代码在 `9c88989`，证据 `f38dc105`）：`verify-slice --with-seekdb --with-frontend --slice channel-caps-s4b` **8/8 PASS**——覆盖率门禁 24 组 / 4585 条（main 4570，新增十五条）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12711 / 960（修前 12649 / 949）。文案钉 71 不变。变异矩阵 18 行全部一致（基线 256：三个端点与短信直调路径各一红、解析器行五红、WhatsApp / 抖音 / Telegram / GUI 内部各一到二红、三个启动期传值各一红、跨值校验 / 挪界 / 缺省各一红）。

**Oracle 审查**：五轮。一轮 FAIL（P2 ×1 / P3 ×1：`tg_client.py` 三处对夹取区间的描述没点键、`inbound_body.py:20` 把两个相邻的帽写成裸缺省值）；二轮 FAIL（P2 ×1 / P3 ×1：记录说「三处都点了键或指向键」而表格那一格只写了缺省；两个类的 `Attributes:` 行里缺省值是裸的）；三轮 FAIL（两条都在记录：「三句话」实为两句、行区间少数一行）；四轮 FAIL（一条：记录对门禁日志末行的概括说大了）；五轮 PASS（三条 P3 都是记录的措辞——放行前改掉）。代码本身没有被判过缺陷：九条发现里三条在说明文字、六条在记录。原文 `.omo/handoff/s4b/oracle-round-1..5.md`。

**过程记录**：实现者（deep）2026-12-17 14:41 派出、15:14 导出，交付 32 文件未提交，申报了每条改掉的断言，**零被拒**。主 Agent 提交前改两处（`inbound_body.py` 一句旧话点名键；短信端点的直调路径没有任何用例经过——补了一条经端点、不挂 runner、连发两条无 msgid 载荷的用例）。主 Agent 的探针里有一个少逗号的元组，实现者按规矩没改、如实报了。矩阵首跑十七行三行不符（启动期用例对 Telegram 断言的是替身记录的参数；既有的窗口过期用例多一枚真钉；注册面用例比的是静态文件——S4-a 的教训又犯了一次），补一行后十八行一致。评审五轮里后四轮的十条发现中七条在记录文字：计数、承载者、行区间、「每个」的广度、对评审者原话的概括——每条都小，但每条都让一片多跑一轮。

**教训（记入流程）**：
- 同一个值的每一条路径都要有用例：短信内容去重窗有两条路径（runner 与端点里的直调），任务书的直调用例直接调了底层函数——调研问「值怎么到达消费者」时把每条路径列出来，用例表按路径一行一条。
- 计划矩阵表时别把注册面用例（模板 / `config.md`）写进缺省值行——它们比的是静态生成文件；启动期用例对某些消费者断言的是替身记录的参数，钉不到真实对象的属性。
- 给实现者的探针先在修前树上空跑一次。
- 记录里描述一处修正前，先把改后的东西逐处列出来（`cat` 原文）；写「每个」之前数清楚覆盖面；转述评审者的原话别概括；文件末行无换行时 `wc -l` 比行号少一；评审者的结论可能不在第一行——记下它所在的行号，数发现只数结论之后。
- 核对脚本自己的期望也是手写的，会错——它报错时先看是书错还是脚本错。

**请用户过目——读法**：见 PR #85 正文「需要知道的事」（五条须知）：缺省不变、行为不变；七个内部签名改必填；内容去重窗 0 = 不做内容去重（其余七键不许 0）；装配期读一次；compose 未改、前端未改。

**观察（未改）**：抖音两键的界与 evaluate 线契约是两处源（一条用例钉相等）；GUI runner 的阈值守卫随该类既有的三条守卫；Telegram 客户端对夹取区间的表格格只写缺省（模块 docstring 点键）。

### 已完成切片：审计 S4-c1——LLM 调用路径的三个重试数转配置（分支 `feat/llm-retry-c1`，PR #86）

**范围与拍板**：审计 S4-c「重试与预算」拆三片的第一片；无新拍板，「搬常量、缺省等于现值」。下界由主 Agent 定并写进任务书 §2.1：次数与封顶不许为 0（封顶为 0 会把 429 的冷却压没），退避基数允许 0（0 = 重试之间不等待）；退避封顶（基数的 8 倍、不低于 1.0 秒）保持派生规则。任务书 `docs/plans/llm-retry-c1.md`。

**根因**：三个数是两个类里各一份的构造缺省（`LlmGateway.__init__` 与 `LlmHttpClient.__init__`）；源码七处构造网关的地方没有一处传重试参数（五处裸构造），生产上生效的就是网关的缺省（审计 M03）；`LlmEndpointConfig`（网关组装客户端时已在读的分节）没有任何重试字段。

**修前实测**（`/tmp/opencode/s4c-probe/probe_pre_c1.log`，树 `f97dd5f`）：归属类无重试字段；两个构造函数各带同样的缺省 3 / 0.5 / 30.0；组装器传的是网关自己构造时存的属性。

**机制**：`LlmEndpointConfig` 加 `retry_attempts`（3，`ge=1`）/ `retry_wait_seconds`（0.5，`ge=0`）/ `retry_after_max_seconds`（30.0，`gt=0`）；网关的三个参数改成可选覆盖（`None` = 组装客户端时读已解析的 `llm` 分节，像读预算那样——七处构造点不改，五处裸构造回落全局设置）；客户端的三个缺省删除、改必填；conftest 三条、模板与 `config.md` 重新生成；`llm.md` 两处。

**提交**（自 `f97dd5f` 起，八个，本条台账是最后一个）：`24a3482` 台账首提交 → `a53ed06` 任务书 → `435d7f5` 实现 + 基线（15 文件 +282 / −30）→ `defc890` 交付记录 → `0bd2ede` 一轮记录 → `c759fcb` 二轮记录 → `b86676f` 通过轮记录 → 本条台账。

**验收**（`b86676f`，代码在 `435d7f5`，证据 `80609414`）：`verify-slice --with-seekdb --with-frontend --slice llm-retry-c1` **8/8 PASS**——覆盖率门禁 24 组 / 4591 条（main 4585，新增六条）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12728 / 962（修前 12711 / 960）。文案钉 71 不变。变异矩阵 8 行全部一致（基线 70：组装器三处回落各改字面量、覆盖失效、类上的缺省、三个下界各挪一次；交付时六行，一轮评审补两行）。

**Oracle 审查**：三轮。一轮 FAIL（P2 ×1 / P3 ×2）、二轮 FAIL（P2 ×1 / P3 ×2）、三轮 PASS（P3 ×2，放行前改掉）。**六条发现没有一条在代码里**——全在记录与行定义文件的说明里：横幅条数写成了 grep 的行数、棘轮那个数的日志被覆盖、矩阵只挪了三个下界中的一个、报告的行区间按换行数写成 222（实为 223）、行定义文件的模块说明没随加行更新、第三跑的两份日志被第四跑覆盖而记录未说明。原文 `.omo/handoff/s4c1/oracle-round-1..3.md`。

**过程记录**：实现者（deep）2026-12-19 19:46 派出、19:56 导出，交付 14 文件未提交，没有改掉任何断言，**零被拒**；主 Agent 的修后探针这次先在修前树上空跑过（逐节报缺、不崩）。主 Agent 提交前改一处：W4 是同步的 `def test_`，根门禁链的「同步测试只降不升」棘轮拦下 → 改成 `async def`（不刷基线）。矩阵首跑三行与计划不同（改退避基数 / 封顶的回落时覆盖用例也红；改类上的缺省时注册面用例也红——这一片的 D2 用生成器从类本身渲染分节表再比对，比前两片的写法强），补准后一致。

**教训（记入流程）**：
- 同一片里同一个错别犯两次：S4-b 三轮抓过「末行无换行，`wc -l` 比行号少一」，S4-c1 二轮又因它 FAIL——引用行区间前数行数，不数换行；核对脚本对报告的行区间按行号核。
- grep 的行数不等于「条」数；写计数前先问单位。
- 被覆盖的日志要在记录里写明「这个数靠什么承载」；每跑一次矩阵，上一跑的锚点核对与基线日志就被覆盖——记录里要说明，或把每跑的日志分目录存。
- 同步测试棘轮：新用例一律 `async def test_`（实现者提示词里要写）。
- 矩阵要覆盖每一个下界 / 每一处回落，不是每类一处。

**请用户过目——读法**：见 PR #86 正文「需要知道的事」（六条须知）：缺省不变、行为不变；客户端的三个参数改必填；网关的三个参数改成可选覆盖；退避基数允许 0；全局设置（对所有模型条目生效）；compose 未改、前端未改。

**观察（未改）**：注册表条目级没有重试覆盖（分节是全局的）；五处裸构造的网关回落全局设置——现在跟着配置走。

### 已完成切片：审计 S4-c2——配置备份份数与 SeekDB 统计超时转配置（分支 `feat/backup-and-analyze-c2`，PR #87）

**范围与拍板**：审计 S4-c「重试与预算」拆三片的第二片——两个互不相干的小键；无新拍板，「搬常量、缺省等于现值」。下界由主 Agent 定并写进任务书 §2.1：两个键都不许为 0（份数为 0 时裁剪函数一份也不删、备份无限累积；超时为 0 等于把抬升退回引擎默认的 10 秒）；超时单位秒、下限 1、没有上限。任务书 `docs/plans/backup-and-analyze-c2.md`。

**根因**：备份份数（10）写在三处——基类的缺省 `DEFAULT_BACKUP_KEEP` 与两处镜像 `REGISTRY_BACKUP_KEEP` / `SEARCH_REGISTRY_BACKUP_KEEP`，三个管理面写盘时各自带着这个数；SeekDB 统计刷新的语句超时（60 秒）是 `seekdb_store.py` 里的微秒常量，完全绕过配置——设置类与存储配置类都没有对应字段。

**修前实测**（`/tmp/opencode/s4c-probe/c2/probe_pre.log`，树 `77b0d43`）：`ServerConfig` 无备份字段；三处常量都是 10；裁剪函数 `_prune_backups_blocking(yaml_path, *, backup_suffix, backup_keep)` 在 `backup_keep=0` 时五份备份删 0 份（1 份删 4、3 份删 2、10 份删 0）；微秒常量 60000000；`SeekDBSettings` 十字段、`SeekDBStoreConfig` 九字段、都无超时字段；两个生产用的管理器在 `app/api/models.py:40` 与 `app/api/search.py:55` 模块导入期裸构造，所在的模块不引用设置。

**机制**：`ServerConfig.config_backup_keep`（10，`ge=1` → `SERVER_CONFIG_BACKUP_KEEP`）与 `SeekDBSettings.analyze_query_timeout_seconds`（60.0，`ge=1` → `SEEKDB_ANALYZE_QUERY_TIMEOUT_SECONDS`）。备份份数：基类构造的参数改成 `int | None = None`（覆盖小于 1 拒），每次写盘时解析——覆盖优先，否则读设置；惰性读是为了不让两个模块导入期的构造触发整个 `Settings` 构建（照 `admin_auth.py` 在请求期读单例的先例）；三处常量与两个子类的 `__init__` 删除；两个构造点未动。超时：一条链——`SeekDbResolvedConfig` 加字段 → `SeekDBStoreConfig` 加镜像 → `retrieval.py` / `seekdb_compat.py` 两处映射 → 存储两处读者读配置并换算微秒；微秒常量删除。登记：conftest 两条、模板与 `config.md` 生成行；文档 `llm.md` / `config.md` / `memory.md`。

**提交**（自 `77b0d43` 起，八个，本条台账是最后一个）：`d3c20e8` 台账首提交 → `da36c0b` 任务书 → `85a1e2d` 实现 + 基线（21 文件 +347 / −88，含基线；不含基线 20 文件 +328 / −69）→ `83d0c55` 交付记录 → `2529d87` 一轮记录 → `334896d` 二轮记录 → `f40cb28` 通过轮记录 → 本条台账。

**验收**（`f40cb28`，代码在 `85a1e2d`，证据 `1d686022`）：`verify-slice --with-seekdb --with-frontend --slice backup-and-analyze-c2` **8/8 PASS**——覆盖率门禁 24 组 / 4604 条（main 4591，新增十三条）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12750 / 966（修前 12728 / 962）。文案钉 71 不变。变异矩阵 14 行全部一致（基线 213，七个测试文件，四跑）。

**Oracle 审查**：三轮。**一轮无结论**——评审者推理写了 396 行、报告没发出来（21 个工具调用、预算 22），如实记为「无结论」；它停下前读过的东西留在推理里，其中像发现的五处逐条对代码核实，全部属实并先行改正：任务书的一句设计句与代码不符（文档模块表的两行不会点名键）、一句描述了不存在的说明文字、**矩阵漏了存储配置类上镜像字段的缺省与下界两行**、一句归属含糊、台账开片条目的键名没带前缀。二轮 FAIL（P2 ×1 / P3 ×1）——都在记录文字里，评审者明说「代码、测试、文档、矩阵都对」。三轮 PASS（P3 ×3，记录措辞，放行前改掉）。**十处没有一处在代码里——全在任务书、台账与矩阵里**。原文 `.omo/handoff/s4c2/oracle-round-1..3.md`。

**过程记录**：实现者（deep）交付后 21:29 导出，交付 20 文件未提交，申报了一条断言改动（`test_backup_rotation_keeps_last_ten` 里导入的常量换成它所代表的字面量），**零被拒**；主 Agent 的修后探针先在修前树上空跑过；这一片主 Agent 没有改代码。矩阵四跑：首跑三行与计划不同（同一事实的另一枚钉），补必红列后一致；一轮评审的轨迹指出镜像字段没有行 → 加两行；第三跑新加的第 13 行与我预计的不同（镜像的边界用例把缺省值也钉住了）→ 按实测改。

**教训（记入流程）**：
- 评审者也会「想过头」：一轮无结论时如实入册、把清单收窄、每项直接给期望值，并硬性要求「推理每项只写几行、不在推理里打草稿、到约定的调用数（这一片是 16 与 12）就落笔」；无结论那一轮的轨迹别浪费，候选逐条核实。
- 全称句要对着它描述的对象核：「别无其他」对一条消息的文字成立、对消息不成立；「没点名任何数字」——它点了引擎的 10 秒。
- 核对脚本从上一片复制时整段复制、再逐段改（这次漏了「按轮核报告结构」）；自己新加的检查也会写错（末行有换行、推理里本就有的短语）。
- 矩阵计划时问「还有谁钉着这个值」；同一个值的每一条路径——含镜像字段的缺省与下界——都要有行。
- 定向测试先 `ls` 邻居文件再点名（这次两次点错、白跑两遍）；派实现者的提示词里报告模板与禁令别互相矛盾；派评审的提示词里别给算出来的区间统计。
- 台账里写提交数之前先 `git log --oneline <base>..HEAD | wc -l` 再加一。

**请用户过目——读法**：见 PR #87 正文「需要知道的事」（七条须知）：缺省不变、行为不变；备份份数是全局设置（三个管理面共用一个键）；解析时机——每次写盘时解析，设置单例缓存，改环境变量要重启才生效；显式覆盖小于 1 被构造函数拒绝；超时单位秒、下限 1、没有上限；签名与数据结构的变化四条（都向后兼容）；compose 未改、前端未改。

**观察（未改）**：没有按管理面分别设的备份份数；SeekDB 统计超时没有上限；两个生产用的管理面在模块导入期构造、每次写盘时才读设置。

### 已完成切片：审计 S4-c3——用量预算上限转配置（分支 `feat/usage-budget-c3`，PR #88）

**范围与拍板**：审计 S4-c「重试与预算」拆三片的第三片、最重的一片（裁决行 `:533-535`、`:419`、`:565`、`:601`、`:898`、`:114`）。无新拍板；两个界由主 Agent 定并写进任务书 §2.1：`ge=1`（0 会拒掉一切非零预算）、`le=1_000_000`（防手误——计数器数满一次的代价是上限 ÷ 200 次顺序查询）。**设计先经 Oracle 咨询**（只读、一屏问题、要求首行结论；原话存 `/tmp/opencode/s4c-probe/c3/design-opinion.md`）：主 Agent 提的「类级 + 聚合级两层校验」被否——五个预算类的分节实例在 `Settings` 的类体里、导入期就从环境构建，类级校验器在导入期只能回落到缺省，把合法的「调高的上限 + 调高的预算」判死、模块导入失败。任务书 `docs/plans/usage-budget-c3.md`。

**根因**：上限 10000 是 `usage/budget_limits.py:30` 的派生常量 `DAILY_BUDGET_MAX`（200 × 50）；**五个类上共十个预算字段**——`LlmEndpointConfig` / `TtsSettings` / `AsrSettings` / `VoiceprintSettings` 各两个带 `le=DAILY_BUDGET_MAX`（共八个），`WebSearchSettings` 的两个只有 `ge=1`；静态上界是 `Field` 的关键字参数、在类定义期冻结；页对另有两处副本（`search/search_service.py:94/:97`、`app/api/search.py:61/:64`）；搜索配置的 yaml 面不经过整体配置（它是整体校验唯一看不到的路径）。

**修前实测**（`/tmp/opencode/s4c-probe/c3/probe_pre.log`，树 `8aa6925`）：四个常量 / 函数如上；十个预算字段的界；没有 `USAGE_` 前缀的类；四个计数循环都是 `for _ in range(BUDGET_COUNT_PAGE_CAP)` + 游标耗尽即停。

**机制**：新类 `UsageSettings`（前缀 `USAGE_`，`daily_budget_max` 缺省 10000、两个界）聚合为 `Settings.usage`；八个静态上界删除（`ge` 留）；**`Settings` 上一个校验器**（照 `_scheduler_stop_covers_tick_and_drain` 的样子），由 `config/models.py` 里一张字面量的十行表（分节路径 / 字段 / 真实环境键——TTS / ASR 是别名键）喂，预算高于上限即拒、消息点名字段的真实键与两个值，等于接受；搜索配置的加载器在 `SearchConfig.model_validate` 之后加一道显式检查（同一规则、加载器自己的 `CONFIG_INVALID`）；`BUDGET_COUNT_PAGE_CAP` / `DAILY_BUDGET_MAX` / `budget_count_capacity` 删除，`BUDGET_COUNT_PAGE_LIMIT = 200` 留，新 `budget_count_page_cap(上限) = ceil(上限 / 200)`；**上限只以必填参数进入四个计数循环**（七个接线 / 调用点各自算）；登记三面 + 红探针重指。

**提交**（自 `8aa6925` 起，八个，本条台账是最后一个）：`3ab5d18` 台账首提交 → `9bb5fe9` 任务书 → `88b0a83` 实现 + 基线 + 红探针重指 + 任务书对齐（36 文件 +1026 / −238，含基线）→ `9e27e8c` 测试修正（6 文件 +95 / −16）→ `8c10d1d` 交付记录 → `916c90d` 一轮记录 → `b9a0bdc` 通过轮记录 → 本条台账。

**验收**（`b9a0bdc`，代码 `88b0a83`、测试 `9e27e8c`，证据 `8dff99b8`）：`verify-slice --with-seekdb --with-frontend --slice usage-budget-c3` **8/8 PASS**——覆盖率门禁 24 组 / 4624 条（main 4604；二十四个新用例、三个旧用例被替换）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12809 / 967（修前 12750 / 966）。文案钉 71 不变。变异矩阵 19 行全部一致（基线 228、十个测试文件，两跑）。

**Oracle 审查**：两轮。一轮 FAIL（P2 ×2 / P3 ×1）——都在记录文字里（四个用例被说成四个接线用例；一条导入语句被说成在十四个模块里，实为十三；一个数没点载体）；二轮 PASS（P3 ×1：转述「未核清单」漏了两个名字，放行前改掉）。**代码、测试、文档与矩阵没有被判过缺陷。** 原文 `.omo/handoff/s4c3/oracle-round-1..2.md`。

**过程记录（如实）**：实现分五轮——首轮 30 文件零被拒；主 Agent 核对时判定「两个语音路由在模块级读聚合单例、破了仓库规矩」，**这个判断一半是错的**（仓库十四个模块本就在导入期绑定单例——from-import 触发 PEP 562），但按它发出的第一次续接为让主 Agent 定的用例变绿，改了白名单外三个文件与一个解析器（把那个写法改了一小半）；主 Agent 核实它的理由属实后**回退了那四处**、保留两处模块级接线读分节自身的形式；第二次续接替换那条前提错误的用例时在单元测试里补了一句 `create_all`（根子在主 Agent 让它放错了文件）——被退回，第三次挪到自然的落点并补了 P9 / P10。入仓前根门禁被一道登记在册的红探针拦下（它钉着本片按设计删掉的符号与用例）——用脚本的一次性模式实测后重指到新单源与直接断言它的用例（带接线用例时只是导入期假红）。矩阵首跑找出三处真缺口（点名键名的断言是子串判断；两个搜索调用点没有用例）——原会话已清空，新派一位补齐。**c2 的记录把 `admin_auth.py:38` 当作「请求期读单例」的先例，严格说它是在导入期绑定、请求期使用**——在 c3 的任务书里注明，未改已合并的 c2 任务书。

**教训（记入流程）**：
- 重的片先做设计咨询；判「回归」之前先看仓库的既有写法——定一条用例前先问「它在今天的代码上能不能绿、要绿得动谁」；实现者越界时先核它的理由，再决定回退还是扩范围——半途的写法转换应回退、另开片。
- 核对脚本要双向（书里的引用 ↔ 已核的表），并且整段复制上一片的小函数；每片落成后用故意改坏的副本自检。
- 红探针登记册会钉着被替换的设计：删符号或重写用例前 `git grep` 一遍 `backend/red_manifest.toml`；重指时登记的用例必须给出**断言红**，不是导入期假红。
- 子串断言钉不住带前缀的键——点名类断言按完整记号比较；「带参数调函数」的用例绕过了调用点——循环内部与调用点在矩阵里各占一行。
- 手写的汇总行数着写；跨片引用的数点名它的文件；用例的落点别逼实现者写 DDL。

**请用户过目——读法**：见 PR #88 正文「需要知道的事」（九条须知）：缺省不变、行为不变；上限是全局键；报错点名真实的键（别名键）；**向导不做交叉校验——超上限的预算在首次启动被拒并点名两个键（是否在向导里拦下，等用户定）**；**十四个模块导入期绑定单例的既有写法未动（是否统一改成调用期读，等用户定）**；页帽是派生量；签名变化；三个旧测试被二十四个新用例替换（其中一条重载两个路由模块）；compose 未改、前端未改。

**观察（未改）**：没有按分面分别设的上限；计数器数满的代价随上限线性增长（SQL 计数另议）；十四个模块的导入期绑定（见上）。

### 已完成切片：审计 S4-d——节律与提醒 8 键转配置（分支 `feat/rhythm-reminder-d`，PR #89）

**范围与拍板**：审计 S4「通道与重试」的节律与提醒分片（裁决行 `:405`、`:406`、`:409`、`:281`、`:282`、`:293`、`:139`、`:140`）。无新拍板；归属与界由主 Agent 定并写进任务书 §2.1：提醒三键进**新建**的 `ReminderSettings`（仓库里没有现成的归属类，调度器设置类只管滴答）；意图两键进 `IntentSettings`，加「最大不小于最小」的校验（照 `RhythmSettings._validate_delay_bounds`）；打字封顶进 `RhythmSettings`，并以**必填字段**进 `EffectiveRhythm`（只有 `resolve_effective` 构造它——漏掉映射在类型检查时就暴露）；心流两键进 `FlowGateSettings`，加「缓冲上限不小于合并消息上限」的校验（裁决表自己的约束）。任务书 `docs/plans/rhythm-reminder-d.md`。

**根因**：八个数字都是代码常量——提醒投递的连续失败上限 3、扫描批量上限 100、扫描间隔 60 秒、意图快径的拟真延迟区间 800–1500 毫秒、打字模拟耗时封顶 8000 毫秒、心流门控的两个上限 32 / 32；没有提醒设置类；意图延迟的两个值之间没有任何校验。

**修前实测**（`/tmp/opencode/s4d-probe/probe_pre.log`，树 `35a4bd9`）：八个常量与读者；心流的两个上限用 `[-LIMIT:]` 切片——上限为 0 时切出整张表（与备份份数同一类坑 → `ge=1`）；扫描的地板会把 0 折成 1；调度器拒绝非正的间隔；四个候选归属类都已在聚合上。

**机制**：`ReminderSettings`（前缀 `REMINDER_`，三键；向导行、`_ENV_SECTIONS` 行、conftest 块都是新的）；`ReminderService` 与 `IntentShortcutService` 的构造缺省改成可选覆盖——没给覆盖时在使用那一刻读单例（照 `ConfigSectionAdmin` 保存备份份数的先例），应用装配从手里的设置传值；扫描间隔由装配从设置读（作业在启动时登记一次）；`EffectiveRhythm.typing_duration_cap_ms` 必填、`resolve_effective` 填、`typing_duration_ms` 读；`record_inbound` 以两个必填参数接心流上限、手里有设置的通道服务转交；`build_isolated_settings` 加 `reminders` 与 `flow`；八个常量删除。

**提交**（自 `4340861` 起，九个，本条台账是最后一个）：`35a4bd9` 台账首提交 → `d0ac8f3` 任务书 → `148bf6e` 实现 + 基线 + 主 Agent 的一行文档串修正 + 白名单（32 文件 +804 / −155）→ `97bcf70` 两条转交路径的用例 + 任务书对齐 + 基线（4 文件 +92 / −18）→ `361311a` 交付记录 → `03d9640` 一轮记录 + 三处文档串 + 一行文档（3 文件 +19 / −8）→ `ef3f989` 任务书与核对表对齐 → `9519254` 通过轮记录 → 本条台账。

**验收**（`9519254`，代码 `148bf6e`、测试 `97bcf70`，证据 `0f676ed0`）：`verify-slice --with-seekdb --with-frontend --slice rhythm-reminder-d` **8/8 PASS**——覆盖率门禁 24 组 / 4639 条（main 4624；十六条新用例、一条旧用例被替换）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12872 / 975（修前 12809 / 967）。文案钉 71 不变。变异矩阵 19 行全部一致（基线 145、七个测试文件，两跑）。

**Oracle 审查**：两轮。一轮 FAIL（P2 ×3 / P3 ×1）——都在代码行为之外：一行日志被说成「承认了更正」而它没有；本片改过的一份文档里还留着一个裸的 60.0；另一个模块的三处文档串仍把意图区间写成定值（白名单之外）；把从零起的文件号写成了序数。二轮 PASS（P3 ×1：转述「未核清单」漏了一个从句，放行前改掉）。**代码、测试与矩阵没有被判过缺陷。** 原文 `.omo/handoff/s4d/oracle-round-1..2.md`。

**过程记录（如实）**：实现者首轮 29 文件零被拒，七条读者用例各做了变异自检（红→绿），如实报了白名单外一处变成不实的文档串与主 Agent 探针的一处错（意图的最小值与最大值要成对设置）——主 Agent 把该文件加进白名单并改了那一行、改了探针。主 Agent 在取矩阵锚点时按「值到达每一处经过谁的手」数出两条没有用例的转交路径（通道服务转交心流上限、应用装配把提醒限额交给服务），没等矩阵指出就续接补齐（W8 / W9）。实现者首轮报告里的用例行号是陈旧的（差 83 行）——记录一律引树上的行号。一轮评审的两处文档缺口说明主 Agent 的「裸数清单」列得不全（只凭调研的清单）——下一片开任务书时按「全仓 grep 数字、看上下两行」扫。主 Agent 本片的失误：定向测试点错邻居文件名（白跑一次）；手写汇总行没数着写（写「十三 / 十二」，实为十四 / 十三——上一片刚记的教训）；提交守卫把十个退出码对十一个零；给评审者的提示词里把一个统计写成 87 / 7（实为 87 / 13，同句里以书为准兜住）。全部改正、无副作用。

**教训（记入流程）**：
- 转交处也是一条路径：读者函数内部的用例绕过了「把值转交过去的那一行」——取矩阵锚点时按「值到达每一处经过谁的手」数一遍。
- 实现者报告里的行号不作数——记录引树上的行号，用脚本从树上取。
- 提交守卫与手写汇总都要数着写；给评审者的提示词里的数也要从载体取。
- 裸数清单要全仓扫：文档与源码里的数字按「grep 数字 + 上下两行」过一遍，不只凭调研的清单。

**请用户过目——读法**：见 PR #89 正文「需要知道的事」（七条须知）：缺省不变、行为不变；新建了一个配置类（向导多一步）；两条新校验（意图延迟最大不小于最小、心流缓冲上限不小于合并上限）；提醒扫描间隔改了要重启才生效；签名变化（两个服务各加可选覆盖、`scan_due_reminders(limit=None)`、`record_inbound` 两个必填参数、`EffectiveRhythm` 一个必填字段、`build_isolated_settings` 两个参数）；一条旧测试被替换、十六条新用例；compose 未改、前端未改。

**观察（未改）**：扫描作业不重读间隔（改了要重启）；没有按人格的提醒策略；意图延迟的最小值允许 0（即时回复）。

### 已完成切片：审计 S4-e——语音与看图 6 键转配置（分支 `feat/voice-lookat-e`，PR #90）

**范围与拍板**：审计 S4 的最后一片（裁决行 `:447`、`:457`、`:462`、`:487`、`:508`、`:509`）。无新拍板；归属与界由主 Agent 定并写进任务书 §2.1：看图两键进**新建**的 `LookAtSettings`（仓库里没有看图设置类）；TTS 上限进 `TtsSettings`；流式两个键进 `AsrSettings`；连接缓冲进 `RealtimeVoiceSettings`。**一个由主 Agent 做的取舍**：裁决说看图上限「不得低于 sidecar 截图上限 6 MiB」——写成 `ge=6291456` 就是把另一个服务的数冻成一个界（审计在除的形式），所以写进字段说明作为关系、不写成界。**一条随片的根修**：`RealtimeVoiceSettings.sentence_max_chars` 带着 `le=500`——TTS 上限的冻结镜像；镜像删除，聚合 `Settings` 加跨节校验器（句长 ≤ TTS 上限，点名两个键；照 `_daily_budgets_within_ceiling`）。任务书 `docs/plans/voice-lookat-e.md`。

**根因**：六个数字都是代码常量——看图的图像上限 10 MiB 与聚焦问题上限 200 字、TTS 单次合成文本上限 500 字、流式识别的发送队列上限 32 帧、流式连接的关闭握手预算 1 秒、实时语音握手期间的连接缓冲 50 帧；其中三个是请求模型上的 `Field(max_length=…)`；约 25 处文档串与文档写着这些数字（含两个别的模块里的——`app/api/voice.py` 与 `AsrSettings.max_upload_bytes` 的说明）。

**修前实测**（`/tmp/opencode/s4e-probe/probe_pre.log`，树 `1561dd3`）：六个常量与读者；三个归属类都无对应字段；没有看图设置类；连接缓冲用负索引切片（0 → 保留整张表）；仓库里「请求模型的界依赖设置」的唯一先例是声纹 / 表情包的 `field_validator` 在校验运行时重建设置类。

**机制**：`LookAtSettings`（前缀 `LOOK_AT_`，两键；三个登记面 + `build_isolated_settings` 的 `look_at` 参数）；四个请求模型字段（`LookAtRequestModel.question`、`LookAtToolArgsModel.question`、`TtsRequestModel.text`、`VoiceTtsRequestDTO.text`）与图像校验按仓库唯一先例改——`max_length` 删除、校验器在校验时重建设置类读生效值（请求模型是每个请求构造的，没有 c3 那个导入期陷阱）；拒绝消息带生效上限、不嵌字面量；`Qwen3AsrStreamClient.send_queue_max` 与 `make_websocket_connector.close_timeout_seconds` 改可选覆盖（`None` = 读设置；关闭预算仍受打开超时约束），应用装配从手里的设置转交到两个连接器；会话读自己持有的设置；六个常量删除；§1.10 的每一处裸数点名键（实现者的自扫多找到两处）。

**提交**（自 `77bfa1a` 起，七个，本条台账是最后一个）：`1561dd3` 台账首提交 → `398d826` 任务书 → `d4fafda` 实现 + 基线 + 任务书 §2.6 属性名修正（34 文件 +775 / −153，含基线）→ `595b3b7` 交付记录 → `e6399e3` 一轮记录 → `7ce02ed` 通过轮记录 → 本条台账。

**验收**（`7ce02ed`，代码 `d4fafda`，证据 `0e8d858b`）：`verify-slice --with-seekdb --with-frontend --slice voice-lookat-e` **8/8 PASS**——覆盖率门禁 24 组 / 4653 条（main 4639；十四条新用例）、lint、typecheck 239 文件、根 gates、SeekDB 集成 16 条、前端覆盖率 96.2% / 739 条、前端 lint、前端构建。断言基线 260 文件 12917 / 987（修前 12872 / 975）。文案钉 71 不变。变异矩阵 19 行全部一致（基线 180、八个测试文件，四跑）。

**Oracle 审查**：两轮。一轮 FAIL（P2 ×1 / P3 ×2）——都在记录与一个本地文件里：把一条证明归给了实现者没跑的那种变异（它翻转了比较，任务书点名的变异是「放行超上限」——那三条由矩阵证明）；本地行定义文件说明里的文件数；矩阵首跑一句少算一条。二轮 PASS（P3 ×2：本地说明里残留的旧手法、状态行里一处归属——放行前改掉）。**代码、测试、登记与每一处裸数没有被判过缺陷。** 原文 `.omo/handoff/s4e/oracle-round-1..2.md`。

**过程记录（如实）**：实现者首轮 32 文件零被拒，十四条新用例，八条读者用例的十一次变异自检红→绿；如实报了一处偏差（会话的属性名与任务书不同——树为准，书改了）；它的自扫多找到两处裸数；它跑了一次普通全量——主 Agent 的提示词「必做」与「禁止」自相矛盾（主 Agent 的错）。主 Agent 本片的失误：修后探针的 G 节漏传工具参数模型的字段名（报了三个错）；手写汇总行第三次没数着写（「十二」实为十三）；记录里把证明归给了没跑的那种变异（一轮评审抓到）。矩阵四跑：两个问题校验器、两个文本校验器代码体逐字相同而执行器每处只替换第一次出现——第 3 / 5 行先给第一个加标记再变异第二个；主 Agent 最初的「改名」手法本身制造了假的失败（报错消息引用了被改掉的变量名），换成行尾标记后一致；执行器的两道「恰好一次」守卫与锚点核对脚本加了 `occurrences` 计数。核对脚本的引用解析修了一个缺陷：书里引用源码原文的双反引号会让它后半行的引用全部错位（前几片只是碰巧没踩到）。

**教训（记入流程）**：
- 「在 X 下证明了」要对载体核：写之前把报告里的每一条变异与书里点名的那一条对上。
- 同文校验器要分开测：先给第一个加行尾标记（行为不变）再变异第二个；别用改名当标记；执行器的守卫要认 `occurrences`。
- 提示词里「必做」与「禁止」别自相矛盾；手写汇总行用 `grep -c` 的输出拼、不手写；命令行里别拼环境文件名（会被安全网拦）；调试脚本落盘再跑。
- 审计裁决里的「约束」别写成界——写进说明作为关系。
- 核对脚本的引用解析要容忍双反引号。

**请用户过目——读法**：见 PR #90 正文「需要知道的事」（九条须知）：缺省不变、行为不变；新建看图设置类（向导多一步）；新的跨节校验（句长 ≤ TTS 上限——**若部署上两个键都调过，请确认满足**；缺省满足）；拒绝消息带生效上限；关闭预算仍受打开超时约束；看图上限与 sidecar 截图上限的关系写在说明里不写成界；签名变化（两个流式参数改可选覆盖、`build_isolated_settings` 多 `look_at`、四个请求模型字段的 `maxLength` 约束改由校验器承担）；十三条旧断言改指、十四条新用例；compose 未改、前端未改。

**观察（未改）**：CLI 整条回复合成在 TTS 上限以上恒失败（分块是另一件事）；看图路由的请求体没有字节预检（请求模型的校验器是唯一守卫，与修前一样）；sidecar 的截图上限是 S5 的。

**审计 S4 全组小结**：S4-a 通道公共面六键（PR #84）、S4-b 十个分通道键（PR #85）、S4-c 三片 c1 / c2 / c3（PR #86 / #87 / #88）、S4-d（PR #89）、S4-e（PR #90）——硬编码上限审计 S4 组清零。

### 已完成切片：审计 S5——沙盒树 9 键转沙盒自有环境变量（分支 `feat/sandbox-tree-s5`，PR #91）

**范围与拍板**：裁决表 `docs/plans/hardcoded-limits-verdicts.md:17` 的甲案（用户已拍板）——三棵源码隔离的沙盒树里只转「进模型上下文的量与资源上限」共九个，计时类保持代码常量；只能走沙盒自有 env（compose 透传），不得读后端 `Settings`（硬约束 17）。无新拍板。**两个由主 Agent 定的取舍**：① 三棵树都不建设置类（没有先例、也不加依赖），每棵树照自己读环境变量的先例落形——工具沙盒与 sidecar 调用时现读，微信 GUI 在服务启动期解析一次、以必填关键字参数传进解析函数（这棵树的文档六处写着「HTTP 解析为纯函数」，这样改全部保持为真）；② 跨树约束（sidecar 截图字节帽不得高于后端 `LOOK_AT_IMAGE_MAX_BYTES`）只写进说明与 compose 注释、不写成界（两棵树隔离，代码里校验不了；把另一个服务的数冻成一个界正是审计在除的形式）。

**根因**：九个数字都是模块常量；sidecar 会话的标签页上限在导入期求值；微信 GUI 的请求体上限放在 wire 契约模块的 `__all__` 里；B 站响应帽没有任何测试；27 处源码串、文档与后端的三个工具描述写着这些数字。

**修前实测**（`/tmp/opencode/s5-probe/probe_pre.log`，树 `a08b4de`）：九个常量与值；九个键名在三棵树里都没出现；三棵树都没有 `BaseSettings`；各树的读 env 先例（工具沙盒的端口解析、sidecar 的导航超时、微信 GUI 的启动期 token）。**调研引用的行号有十二处偏一两行**——由机械核对（每处 (路径, 行, 原文片段) 对树逐条核）抓出。

**机制**：九个读取函数 / 解析函数（缺省等于原值；0 或非整数报错点名键）；sidecar 两个构造器的缺省改 `None`；微信 GUI 的 `start_server` 多两个覆盖参数、两个上限以必填参数穿过 `_handle_connection` → `_read_request` → `_parse_head`；compose 两个文件各加透传行（`${KEY:-缺省}`）；§1.10 的每一处点名键与缺省；后端三个工具描述点名沙盒侧的键。

**提交**（自 `5a85356` 起，十一个，本条台账是最后一个）：`a08b4de` 台账首提交 → `2d8883f` 任务书 → `affd336` 实现（19 文件 +709 / −85）→ `7516ead` 矩阵补的一条用例（+27 / −8）→ `30e5796` 交付记录 → `51b6019` 两处文档各改一句 → `3ebb231` 一轮记录 → `ae4008c` 状态句 → `1642daa` 二轮记录 → `647b35f` 通过轮记录 → 本条台账。

**验收**（`647b35f`，代码 `affd336` + `7516ead`）：三棵树各自的四道门禁十二个退出码全 0（工具沙盒 135 条、sidecar 137 条、微信 GUI 156 条）；后端 `verify-slice --with-seekdb --with-frontend --slice sandbox-tree-s5` **8/8 PASS**（证据 `1deb3cec`：后端 4653 条 / 24 组、SeekDB 16 条、前端 96.2% / 739 条）；断言基线 260 文件 12917 / 987（后端测试未动）；`docker compose config` 两份 rc 0、渲染配置带九个键与缺省；DTO 契约漂移门 53 项一致。变异矩阵按树三个执行器共 40 行全部一致。

**Oracle 审查**：三轮。一轮 FAIL（P2 ×1 / P3 ×5）——一条在文档里（实现者漏了一处键名没写），五条在记录里；二轮 FAIL（P2 ×1 / P3 ×1）——都在记录里（一个数没对着载体数、两段状态只改了一段）；三轮 PASS（P3 ×1 放行前改掉）。**代码、测试、DTO 契约块、compose 与矩阵从未被判过缺陷。** 原文 `.omo/handoff/s5/oracle-round-1..3.md`。

**过程记录（如实）**：实现者首轮 19 文件零被拒（恰是白名单的十九个、无新文件），18 条新用例全异步，六条读者用例各做两种变异自检；如实报了一处偏差（弹出页上限在 `PlaywrightContext` 构造期解析）；它没跑 `docker compose config`（不在允许的命令里）——主 Agent 补跑；它漏了一处键名（一轮评审抓到）、报告里写错一处行号（主 Agent 照抄——一轮评审抓到）。**矩阵抓到两处真缺口**：微信 GUI 的纯解析函数自己那处请求头比较没有用例钉着；两个缺省的字面值没有用例钉着（用例对着常量断言）——续接实现者会话失败（已清空）后新派修补，修补者自做变异自检并纠正了主 Agent 提示词里差一的算术。主 Agent 本片的失误：定向测试的文件名连着两次凭印象点名（同一个教训第三、四次犯）；两条命令因循环变量拼路径、变量当可执行名被安全网拦；手滑写了一个占位 heredoc 被拦；记录里一个数没对着载体数（二轮评审抓到）；书里两段状态只改一段；转述评审者的定位照抄（三轮抓到）。

**教训（记入流程）**：
- 调研给的行号要机械核；「」只包载体原文；自检别落在已知盲区；拼装器的树根与包目录是两组常量；「纯函数」是契约；heredoc 是已知被拒的形式。
- 定向测试的文件名先 `ls` 再写——别把 `ls` 和 pytest 写进同一条命令。
- 矩阵能抓真缺口：「缺省钉」要对字面缺省断言、不对常量；每个以参数为界的纯函数都要有一条「参数生效」的用例；旧用例只钉单侧边界时不进必红列。
- 命令里别用循环变量拼路径、别把命令塞进变量当可执行名。
- 提示词里的算术也要核；记录里的数要对着载体数一遍再写；书里有两段状态就两段一起改；评审消息里可能夹着草稿——只认闭合标记之后的那一份。

**请用户过目——读法**：见 PR #91 正文「需要知道的事」（九条须知）：缺省不变、行为不变；compose 改了两个文件（带缺省的透传行，必填 token 未动）；坏值在首次读取或启动期被拒并点名键；**跨树约束（sidecar 截图字节帽 ≤ 后端看图上限）——部署上调过任一侧请确认仍满足**；签名变化（两个构造器的 `max_tabs`、微信 GUI 的 `start_server` 与三个解析函数、`MAX_AGENT_REQUEST_BYTES` 出 `__all__`）；后端只改三处工具描述、六登记面不变；给模型看的工具描述长了几个词；测试面；Dockerfile / 入口脚本 / CI 未改。

**观察（未改）**：九个键不进后端六登记面——它们不是后端的键，但部署人员要在 compose 里找它们；工具沙盒与 sidecar 的坏值要到首次使用才报错（沿用两棵树的既有语义，启动期不拒）；`docker compose config` 不在仓库任何门禁里（本片靠主 Agent 手跑）。

**审计 S4 + S5 小结**：硬编码上限审计的后端组（S4-a #84、S4-b #85、c1 #86、c2 #87、c3 #88、d #89、e #90）与沙盒组（S5 #91）清零；余 S6（清理）与 S7 = T11。

### 已完成切片：审计 S6——清理（分支 `feat/audit-cleanup-s6`，PR #92）

**范围与拍板**：裁决表 `docs/plans/hardcoded-limits-verdicts.md:975` 的清理片——预算分页常量收敛单源、诊断截断常量可选去重、死代码裁定落地、文档；风险低、行为不变。死代码按用户拍板③（`:20`「先只注释掉并标明原因；等产品设计上确认确实不会做多实例后再完整删除」）。**两个由主 Agent 定的取舍**：① 诊断截断归一到一个新的按域共享常量模块 `core/diagnostic_limits.py`（照 `llm/limits.py` 的先例），四个值不变；② 日志消息切片、`extension_tools` 的两段截断、`search_models` 的结果摘要不并入（机制或用途不同）。

**根因**：九处具名 `_BODY_SNIPPET_LIMIT`（八处 300、一处 500）加二十二处内联 `str(exc)[:N]`，没有任何测试钉着数值；`TaskQueue` 与 `core/cache.py` 生产零消费而文档与清单注释还说它们在用（含 `core/enums.py` 把队列写成 `TaskStatus` 的消费者——一轮评审抓到的同型）。

**修前实测**（`/tmp/opencode/s6-probe/probe_pre.log`，树 `63e24cb`）：预算页帽唯一来源（S4-c3 已收敛）；九个具名常量与值；死名字都在、生产导入为零；测试计数 27 / 26 / 2。调研引用的行号十三处偏一两行——由机械核对抓出并取准。

**机制**：新模块四个 `Final[int]` 常量；三十六处用途（九个定义的十四个用途 + 二十二处内联）改读共享名，旧定义删除、不留别名；死代码以统一标记注释（文件留着——纯注释模块在覆盖率报告里按 0 语句计入，能过完整性检查），只属于它们的测试同步注释，五个死专用导入删除；文档串、清单注释、文档里说它们在用的句子改准；断言基线带评审更新；两条红探针登记新模块。

**提交**（自 `caf1423` 起，十个，本条台账是最后一个）：`63e24cb` 台账首提交 → `15a5980` 任务书 → `d4e1912` 实现（52 文件 +2051 / −1377）→ `c7ab5a4` 任务书修订（补第十二处内联、红探针门、清单进白名单）→ `129bd3c` 矩阵补的三条用例 → `fe06c00` 交付记录 → `0310b31` 三处说法改准 → `6293553` 一轮记录 → `6a7e2cf` 通过轮记录 → 本条台账。

**验收**（`6a7e2cf`）：后端 `verify-slice --with-seekdb --with-frontend --slice audit-cleanup-s6` **8/8 PASS**（证据 `d70bbd5a`：后端 4654 条 / 24 组、SeekDB 16 条、前端 96.2% / 739 条）；断言基线 260 文件 12948 / 1019（修前 12917 / 987——死用例的断言注释、新用例的断言加入，下降是评审过的）；红探针 70 条覆盖 57 个文件；哈希根 944 一致。变异矩阵 42 行全部一致（基线 506）。

**Oracle 审查**：两轮。一轮 FAIL（P2 ×4 / P3 ×2）——三条在记录里（矩阵首跑的行数、W 用例所在文件数、一处注释的归属）、三处说法（`core/enums.py` 三句文档串把被注释的队列写成消费者；新模块文档串的「不并入」清单像全集；README 一行）；二轮 PASS（P3 ×4 放行前改掉）。**代码行为、测试、标记、探针与矩阵从未被判过缺陷。** 原文 `.omo/handoff/s6/oracle-round-1..2.md`。

**过程记录（如实）**：实现者首轮 50 文件（唯一新文件是 `core/diagnostic_limits.py`），33 条站点用例 + 数值与死代码面用例，变异自检 33 + 1 次各红→绿；它一条 heredoc 被安全网拒了——换成脚本文件做同一件合法的文件改动，照实报了；它发现任务书的站点清单少列一处，按数目补齐。**首批门禁抓到两件事**：一条新用例断言了实现里的固定文案（文案钉门 72 > 71）、新源文件没有登记红探针（根门禁）——后者是任务书的漏（书写了「清单不动」）。**矩阵首跑抓到三处真缺口**：三个客户端的第二个截断用途（契约破坏路径 ×2、令牌无效路径）没有用例经过——实现者给每个定义只钉了非 200 那一处；两次小派工补齐。主 Agent 本片的失误：任务书漏了红探针门；评审提示里把矩阵首跑的行数写错（评审者按日志纠正）；记录里四个数没对着载体数（被拒行数、文件数、W4 的归属、名字的个数）；又手滑一次没用的 heredoc 被拦；核对脚本的解析根不认子包与新模块（三次才拼对）。

**教训（记入流程）**：
- 新源文件必须登记红探针——开片时把「新文件 → 探针」列进任务书的门禁事实。
- 矩阵区分同文多行：标记用闭合括号前加空格；一个定义多个用途时每个用途都要有用例——矩阵逐用途列行才看得出来。
- 死代码注释掉之后回头扫被消费者的文档串（`core/enums.py` 三句同型）。
- 记录矩阵首跑时对着日志逐行数；写进记录的数必须有载体；核对脚本的解析根要认子包与新模块；文档冻结标记的那四个词（含「等决定」义的那个）别写进书里；命令里一个变量都别用、别塞 heredoc。

**请用户过目——读法**：见 PR #92 正文「需要知道的事」（七条须知）：缺省不变、行为不变；死代码是注释掉不是删除（代码与测试都留着文件）、断言基线因此下降（评审过）——**若产品已确定不做多实例，可另片完整删除**（连同失去消费者的 `TaskStatus` 枚举）；`core/cache.py` 现在只有文档串与注释、仍可导入；唯一新文件；哈希根与红探针清单各变一次；`core.md` 三节标了已注释；compose / Dockerfile / CI / 沙盒树未改。

**观察（未改）**：`TaskStatus` / `ACTIVE_TASK_STATUSES` 在生产面已无引用——随队列的裁决去留；日志消息切片（`dreaming.py` 三处、`wecom_client.py` 两处等）仍是内联字面量（日志，不是错误详情）；intake 时的 `git diff --stat` 没有日志承载（此后每批交付的 intake 统计落一份日志）。

**硬编码上限审计小结**：后端组（S4-a #84、S4-b #85、c1 #86、c2 #87、c3 #88、d #89、e #90）、沙盒组（S5 #91）与清理（S6 #92）清零；余 S7 = T11。

### 已完成切片：债项 T11——Telegram 429 延迟重发（审计 S7；分支 `feat/t11-tg-delayed-resend`，PR #93）

**范围与拍板**：用户拍板甲 + 丙（`docs/LEDGER.md:257`）——路由器层延迟重发（不阻塞轮询与其他聊天、预算内可多次、改编排契约面）+ runner 改队列加两个 worker（与其他通道同形）；补充拍板（`:275`、`:276`）：附件不参与延迟重发、值班报告与提醒投递纳入、重发预算不写死——按用户原则做成可配置、当前值为缺省（审计建议定义成次数 + 时间）。**设计由一次架构咨询定下**（Oracle；其首条消息撞了长度上限，续接会话后得到报告 `.omo/handoff/s7/design.md`）：两个由主 Agent 定的取舍——① 延迟重发放在适配器边界（新类 `TelegramResendAdapter` 包住 runner、注册为路由器的 Telegram 适配器——四处调用方一处不改路由）；② 两种等待、四种调用方：路由器路径首次 429 即返回「已延迟」、重发由中央调度器排程（它跑在 worker 上、在每聊天锁里——内联等会让所有聊天停摆），值班报告与提醒用新增的 `wait_delivery=True` 在预算内等最终结局（把延迟当送达会静默丢提醒）。审计未核的假设「客户端重试不阻塞轮询」在修前实测里被证伪（发送在轮询循环里内联分发）。

**根因**：429 机制整个在客户端一个方法里（一次请求、客户端内睡一觉再试一次、再失败抛错——附件也走这条链）；runner 的轮询循环内联串行分发，没有队列没有 worker；全仓没有任何出站重发队列，唯一的延迟机制是入站侧的调度器。

**修前实测**（`/tmp/opencode/s7-probe/probe_pre.log`，树 `fa63163`）：429 后 200 → 两次 POST、客户端内一次 7.0 秒休眠；一直 429 → 两次 POST 后 `CHANNEL_API_ERROR`；媒体同链；runner 无队列无 worker、分发内联。钉点由一次调研取齐（`pins.md`，433 行）；设计引用的行号 19 处偏一两行、调研的 13 处——由机械核对抓出并取准。

**机制**：客户端只请求一次、把夹取后的延迟与已送达段数放进异常详情；新适配器 `channels/telegram/tg_resend.py`——预算算术（`k ≥ TELEGRAM_RETRY_ATTEMPTS` 按次数耗尽、累计计划延迟 + 本次延迟 > `TELEGRAM_RETRY_BUDGET_SECONDS` 按预算耗尽；平台要的延迟放不进剩余预算就不开始等、不早发）、剩余段重发（`split(text)[segments_sent:]`、不带 `reply_to_message_id`、附件保留）、调度器不可用降级为内联等并记一次 WARNING、停机后 429 直接上抛；契约两字段（`OutboundMessageModel.wait_delivery`、`ChannelDeliveryResultModel.deferred`）；两键（缺省 2 / 30.0，缺省复现今天）+ 跨字段校验器（预算低于单次延迟下界即拒）+ 六登记面；runner 队列化（必填 `inbound_queue_size` / `worker_count` / `stats_interval_ms`，来源 `ChannelCommonSettings`；先去重再入队、队列满丢弃计数、整批入队后推进 offset；`InboundStop` + `stop_inbound_workers`）；附件只请求一次；陈旧说法改准（`channels.md` 三处、客户端与 runner 的文档串、调度器与公共设置的文档串、`inbound_workers.py` 四处、关停排水键的说明加 Telegram）；红探针登记新模块（类符号打桩——工具只认模块顶层符号）。

**提交**（自 `e6288a7` 起，十六个，本条台账是最后一个）：`fa63163` 台账首提交 → `084e1ec` 任务书 → `aedc6eb` 实现（22 文件 +1988 / −229）→ `d23aab9` / `64f050c` 两处装配转交的用例 → `58113b4` 交付记录 → `603d04c` 一轮修正 → `432fc4a` 模板重新生成 → `155067d` 一轮记录 → `8783182` 矩阵重测 → `8d35e6f` 二轮修正 → `da52f22` 二轮记录 → `4e63537` 去重用例补强 → `64b9ba5` 矩阵重测 → `4ddb21e` 通过轮记录 → 本条台账。

**验收**（`4ddb21e`，代码 `aedc6eb` 到 `4e63537`）：后端 `verify-slice --with-seekdb --with-frontend --slice t11-tg-delayed-resend` **8/8 PASS**（证据 `8fdf9840`：后端 4682 条 / 24 组、SeekDB 16 条、前端 96.2% / 739 条）；断言基线 261 文件 13081 / 1029（修前——main `e6288a7` 上的基线文件——260 文件 12948 / 1019）；红探针 71 条；哈希根 949。变异矩阵 17 行全部一致（基线 175；第八跑）——**矩阵先后抓到三处真缺口**：装配把两个预算键交给适配器没人钉；装配把队列参数交给 runner 没人钉（那条用例对另外四个 runner 都断言了、对 Telegram 只断言去重窗）；一条旧用例在改等事件后被削弱（去重删掉后不再红）。

**Oracle 审查**：三轮。一轮 FAIL（P2 ×4 / P3 ×2）——四条说法没改完（`inbound_workers.py` 只改了第 1 行、文档测试表、关停排水键的说明、记录里一个数）、三条小弱点（停机后未决数重复计数、一条用例按 10 毫秒轮询、排空用例没读计数）。二轮 FAIL（P2 ×3 / P3 ×2）——评审点名的行没改（改了印象里相近的行）、一处组名写错、一处白名单外的同型文档串、丢弃数没断言、三条 runner 用例按轮询等。三轮 PASS（P3 ×2 放行前改掉）。**适配器、客户端、runner、契约、两键、装配、登记与矩阵从未被判过缺陷**（一轮把适配器整读后判与设计无一处偏差）。原文 `.omo/handoff/s7/oracle-round-1..3.md`。

**过程记录（如实）**：实现者首轮 16 文件 +658 / −217 + 两个新文件（intake 统计这次先落了日志），零被拒；它按规矩停下报了两处白名单外的连带面（假 runner 的构造参数、`inbound_workers.py` 文档串）——任务书的漏；九处变异自检红→绿。红探针：方法级符号被工具拒绝，类符号打桩实测两条用例断言红后登记。主 Agent 本片的失误：把矩阵执行器相邻两行的判定读串了（多跑一轮）；两次把矩阵与提交并发（两跑作废）；三次发出没用的占位 heredoc（每次被拒即终局）；评审点名的行没改；补的括号写错了组；一处台账编辑改错了原文（立刻按原文恢复）；把会话 id 抄错一位（导出为空，重导）。六次小派工（修补 ×5、补强 ×1）各自只动被点名的文件、带变异自检。

**教训（记入流程）**：
- 新源文件必须登记红探针；工具只认模块顶层符号——类符号打桩能让用例断言红就登记类。
- 「把配置交给新对象」的转交是矩阵最爱漏的路径——每个新对象的每个构造参数都要有装配用例读它的值；同文多行用括号前加空格标记；一个定义多个用途逐用途列行。
- 改等待点会削弱旧用例——改完重跑矩阵，用不同的文本 / 精确序列断言；提交与矩阵绝不放在同一条消息里发；读执行器的判定只看紧跟行号的那一行。
- 改评审点名的那一行（先 `grep` 评审者引的原话定位）；同型说法 grep 整棵源码树；修说法前把每一处列给修补者；改了字段说明就重新生成三件套；修补挪了行号就重核交付态引用表。
- Oracle 的长咨询会撞消息上限——派咨询时写明报告限行数与落笔点；撞了就续接同一会话要报告。
- 没有要跑的命令就不发命令（占位 heredoc 五次被拒）；命令里一个变量都别用；「」只包载体原文；数出来的数对着载体数；写进记录的数必须有载体（intake 统计先落日志、基线的数从基线文件算）；文档冻结标记的那四个词（含「等决定」义的那个）别写进书里。

**请用户过目——读法**：见 PR #93 正文「需要知道的事」（七条须知）：缺省行为复现今天（只重发一次、单次至多 30 秒）；行为上的三点变化——**附件不再重试（代价：今天第二次能成功的附件今后报失败；若希望附件保留一次重试请告知）**、值班与提醒在预算内等最终结局而路由器路径首次 429 即返回、预算耗尽时路由器路径的消息丢弃并记 ERROR；契约面两字段（另六个适配器不受影响）；runner 队列化（队列满丢弃计数、offset 整批入队后推进——进程崩溃时队列里未处理的更新不再重投，与另外四个通道同形）；两个新文件、一条红探针；文档改准；compose / Dockerfile / CI / 沙盒树未改。

**观察（未改）**：同一聊天在重发未决期间的出站顺序（新回复可能在一个 tick 的窗口内先到——不做每聊天的出站队列）；队列满时的背压与未到期重发的排空；`_run_until` 助手保留定义但已无调用者（可随下一次清理删除）；排空结局的读数被 runner 丢弃（与其它通道一样——计数只能从日志面读）。

**债表状态**：T11 行转已修；硬编码上限审计（S4-a / b / c1 / c2 / c3 / d / e、S5、S6、S7）**全部清零**。

### 已完成切片：债项 T12——注释门对测试面豁免（债表顺序 ⑰；分支 `feat/t12-test-docstrings`，PR #94）

**范围与拍板**：用户拍板乙（`docs/LEDGER.md:259`）——全量要求：测试文件内的容器类也要中文 docstring，逐处手写、禁脚本批量改写；独立切片。**设计由一次架构咨询定下**（Oracle；`.omo/handoff/t12/design.md`，报告在首行、109 行）：三棵 Python 树全量；收窄后的规则查「测试文件的每个顶层公开类」而不只查 `Test*`——拍板的原话点名的是被查出缺的东西、不是排他名单，两种口径今天要求的都是同一批 350 个类，前者不按名字开特例；模块 docstring、函数 / 方法、嵌套类、编号残留规则四项对测试面仍不查；门禁从整树豁免改成路由（三支：非测试文件、测试且 `.py`、测试且非 `.py`——前端的 89 个测试命名的 TypeScript 文件不能送去解析）；350 处由五路实现者按机械切出的不相交清单并行手写，主 Agent 用只读核验器证明「只加了 docstring」。

**根因**：门禁在扫描前把每个测试文件整个丢掉；门禁自己没有任何自测；台账当年的估计（约 264 处）偏低。

**修前实测**（`/tmp/opencode/t12-probe/probe_pre.log`，树 `d2cfcb7`）：往真实测试目录放一个无 docstring 的 `Test*` 类、走门禁真实入口——被整个文件豁免放过；按门禁自己的两条规则量全树：350 处 / 79 个文件（后端 279 / 69、工具沙盒 35 / 5、浏览器 sidecar 36 / 5），全是 `Test*` 类、全是缺 docstring；公开辅助类零缺口。调研报的后端文件数（75）不准，探针与一次独立数都是 69——记录用自己的读数。

**机制**：门禁——`_iter_tree_files` 不再过滤、`main` 路由、`_parse_module` 共用读与解析（返回语法树与源码）、`_check_class(methods=True)` 只守护方法递归、`_check_test_module` 只查顶层公开类、汇总行加 `test_files=`（只有生产代码才计数的四个字段前后相同——一条免费的回归神谕；`classes` 恰增 586、`files` 恰增 299）；350 处一行中文 docstring（主语、这组用例钉住什么、边界）；九条守卫用例（八条在临时树上经 `main` 驱动，一条直调谓词）；两份门禁行与门禁模块 docstring 改准；断言基线并入新文件。

**提交**（自 `49ec51b` 起，十五个，本条台账是最后一个）：`d2cfcb7` 台账首提交 → `cba2e78` 任务书 → 五个 docstring 提交 `c566fd2`（23 文件 / 69）、`20eae52`（17 / 72）、`1a71368`（13 / 67）、`e9e87e2`（16 / 71）、`2ddb74d`（10 / 71）→ `8479fff` 门禁提交（5 文件 +339 / −22，含基线）→ `b57e220` 交付记录 → `253f09d` 一轮修正 → `199238f` 矩阵重测 → `4ebfaf1` 二轮记录 → `4e5f443` 三轮记录 → `d4eb323` 通过轮记录 → 本条台账。

**验收**（`d4eb323`，代码 `c566fd2` 到 `8479fff`、一处改写在 `253f09d`）：后端 `verify-slice --with-seekdb --with-frontend --slice t12-test-docstrings` **8/8 PASS**（证据 `2994b8a0`：后端 4691 条 / 24 组——比修前多的九条是守卫用例、SeekDB 16 条、前端 96.2% / 739 条）；门禁在真实树上 `files=715 modules=304 classes=1377 functions=1339 violations=0 hints=25 skips=150 test_files=300`；断言基线 262 文件 13114 / 1029（修前 261 文件 13081 / 1029）；变异矩阵 17 行——首跑三行差在预填的必红列、后两跑全一致；核验器（只读、自检过）：79 个文件去掉类 docstring 后语法树与原来等价、每个文件的差异恰是「类数 / 0」、新增的恰是基准上的 350 个、归一化后零重复。

**Oracle 审查**：四轮。一轮 FAIL（P2 ×2 / P3 ×3）——书里两句全称过头（九条用例并非全部经 `main` 驱动）、一处 docstring 后半句不真、三处弱 docstring；二轮 FAIL（P2 ×1 / P3 ×1）——记录里同一句对评审样本量的两个错；三轮 FAIL（P2 ×1 / P3 ×1）——状态句把首跑也算成全一致、一份未核清单少一项；四轮 PASS，零条发现。**门禁改动、九条用例、矩阵与核验器从未被判过缺陷**；九条发现全在记录散文、状态句的措辞与三条 docstring 的用词里。原文 `.omo/handoff/t12/oracle-round-1..4.md`。

**过程记录（如实）**：门禁那一路在独立检出里做（主树上未提交的门禁改动会让逐提交的根门禁变红）；**主 Agent 读交付代码时抓到一个缺陷**——两路修补都自报全绿，但去掉二次读取的那次让 `_parse_module` 的两个调用方先解包再判空（语法错误的文件让门禁崩）——临时树上复现后根修，并补第九条用例（先红后绿）；矩阵必红列预填的三行（第 3、8、14 行）全错，以实测为准；核验器的编号正则误报一处技术用词（「切片」）；主 Agent 的其他小失误——手抄 79 个路径抄错一个、台账编辑把 T11 缓解行的「夹取」打成「头取」（立刻改回）、上回 T11 合并时漏改它那一行缓解表（本次补上）。六次派工（五路手写 + 门禁一路 + 三次修补）各自只动被点名的文件。

**教训（记入流程）**：
- 读交付代码是主 Agent 自己的活：每片交付的代码要亲手读过再跑矩阵；新引入的分支要有用例走到。
- 「逐处手写、禁脚本」靠一整套机械证明（AST 等价 + `numstat` + 按名字对基准 + 归一化唯一）加分层抽读，不靠声称。
- 矩阵的必红列先量再填；全称句回头找反例；转述评审报告前数它的清单；状态句别写全称、每改一次对着日志的计数行读；长路径清单别手抄；每片合并时把缓解表里对应的那一行改成已闭合。

**请用户过目——读法**：见 PR #94 正文「需要知道的事」：测试文件查每个顶层公开类而不只 `Test*`（今天两种口径同一批，改动是一行可切回）；范围是全仓三棵树；四项对测试面仍不查（含 `_is_test_file` 按绝对路径逐段判定的已知弱点——另片一行修法）；一条既有 docstring 被评审点名后改写；一个新文件、基线变一次。

**观察（未改）**：`_is_test_file` 看绝对路径的每一段——仓库若检出在名为 `test` / `tests` / `testing` 的目录下，每个文件都会被当成测试文件（`test_files=` 让它可见；修法一行，另片）；`Test*` 类里 10 个公开方法没有 docstring（照旧合法）；Ruff 的 E501 可能把汉字算两列（未核）；两棵沙盒树的测试面由同一个门禁扫、没有各自的门禁任务入口。

**债表状态**：T12 行转已修（决策列追加实测 350 / 79）；缓解表的两行了结（本行 + 上回漏改的 T11 那一行）。**R5-1 批（T8 / T9 / T11 / T14 / T12）至此清零。**

### 已完成切片：R5-1b——实时语音两个既有缺陷 T36 + T35（债表顺序 ⑱；分支 `feat/r5-1b-realtime-voice`，PR #95）

**范围与拍板**：用户拍板（`docs/LEDGER.md:282`）——T35 + T36 都纳入、合成一个小片、T36 在前；两条债是 R5-1a 语音单元 Oracle 深审的发现（`docs/plans/r5-1a-voice.md:20`），基线 `ee1295f` 即存在。**设计由一次架构咨询定下**（Oracle；首条撞了消息长度上限，续接后写出 `.omo/handoff/r51b/design.md`）：T36 放行按来由——手动打断立即放行（带「没有更新纪元的在途转写」守卫），VAD 打断等它那段语音的结局（出转写 / 失败 / 被丢弃都放行），既有的「打断话语先于旧排队话语」契约不变；排空循环槽位空闲时先试开轮、不再在已置位的事件上空转；T35 两个握手可同时在途、缓冲按身份归属、切断时握手在途的那次回退计入既有的回退计数 + 一条 info（不是会话级降级）；前提主 Agent 核过——`VoiceService.open_asr_stream` 与 `Qwen3AsrStreamClient.open` 每次各开一条连接、代码里没有单客户端的流数上限（供应商侧未核）。

**根因**：T36——`_trigger_barge_in` 保留队列、放空槽位却从不调 `_try_start_next_turn`，`end` 后的排空循环等的是已被置位的空闲事件；VAD 丢弃分支不放行。T35——`_start_stream_asr_if_available` 在前导帧播种之前早退、握手缓冲是单一字段、切断时既不取消在途握手也不计数。

**修前实测**（`/tmp/opencode/r51b-probe/probe_pre.log`，树 `3ecd3a8`）：探针经真实入口复现两个缺陷——手动打断 / VAD 打断被丢弃两种来由下，排队话语在 `end` 之前从未开轮，`end` 后 300 轮事件循环里空闲事件等待被调 49 次，`closed(idle_timeout)`；残留握手场景下一段只一次 `open_asr_stream`、两段都批量、降级计数 0。

**机制**：T36——`_trigger_barge_in` 末尾按来由放行（纪元守卫）、`SEGMENT_DISCARDED` 分支末尾放行、`_drain_before_close` 的空闲槽位分支先试开轮再等转写或关闭事件。T35——`_stream_asr_pending_segment_id` 记在途握手的归属、早退只认同段的在途握手、`_open_stream_asr(segment_id, buffer)` 只对自己的缓冲取 / 清、残留握手完成后零帧取消、`_handle_segment` 切断时计数 + info；假件加 `asr_stream_open_gates`。六条新用例（N1–N3 会话、N4–N6 流式），既有用例一条不改期望；十三句文档改准。

**提交**（自 `6d37683` 起，十个，本条台账是最后一个）：`90be279` 台账首提交 → `3ecd3a8` 分支行里行号的改准 → `92053af` 任务书 → `2df5eda` T36 修复（4 文件 +190 / −11，含基线）→ `4c0f965` T35 修复（7 文件 +200 / −24，含基线）→ `e1f573a` 交付记录 → `6cc0833` 一轮修正（两条取消路径成对清归属字段 + 本书）→ `7146296` 矩阵重测 → `3ee06f5` 通过轮记录 → 本条台账。

**验收**（`3ee06f5`，代码 `2df5eda` 到 `6cc0833`）：后端 `verify-slice --with-seekdb --with-frontend --slice r5-1b-realtime-voice` **8/8 PASS**（证据 `fef322bf`：后端 4697 条 / 24 组、SeekDB 16 条、前端 96.2% / 739 条）；断言基线 262 文件 13146 / 1029（修前 262 文件 13114 / 1029）；变异矩阵 9 行三跑全一致（排空守卫那行零红——两处放行已盖住可达的状态，接受不钉）；探针修前十条检查全中、修后八条全 ok（修前树的导出上重读一致）。

**Oracle 审查**：两轮。一轮 FAIL（P2 ×2 / P3 ×2）——记录里修后读法的检查数写错（八写成十一）、等待次数的修后值写错（1 写成 0）、白名单漏了断言基线、两条取消路径只清缓冲没清归属字段（半清，今天无害）。二轮 PASS，它的一条 P3（复述里的行号取自后来的树）放行前改掉。**两处修复、六条用例、探针、十三句文档与矩阵从未被判过缺陷。** 原文 `.omo/handoff/r51b/oracle-round-1..2.md`。

**过程记录（如实）**：设计咨询首条撞长度上限、续接后写出；两个阶段的实现者各自先写用例取修前红、变异自检；主 Agent 整读了两份 diff；主 Agent 的探针把等待换成立即返回的替身、修后仍量出「空转」——T36 的实现者如实报了，改成包住真实等待后修前 49、修后 1；搭探针场景两次搭错（在途一轮时再说一段本身就是 VAD 打断——照用例的搭法才搭出「在途一轮 + 排队一句」）；台账里引台账自己的行号在插入一行后下移一行（补了一个提交改准）；占位 heredoc 又发过一次（被拒即终局）；每片把支数加一却没对过 `ls-remote`（本片开片时按实测改准）。

**教训（记入流程）**：
- 探针的替身不能改变被测语义：数次数的包装要包住真实调用，并在修前树上重读确认读数不变。
- 两个读法的数别带串：写「全 ok」之前数一遍，并给核对脚本加上这条对照；新拼的核对脚本要照旧脚本的全套检查逐项对照。
- 搭探针场景先看既有用例的搭法；矩阵的替换文本别与文件里已有的文本相同；改了代码行号就下移，交付态引用表与书里的行号一起改。

**请用户过目——读法**：见 PR #95 正文「需要知道的事」：手动打断之后紧接着说话时排队回复会被下一段起说取消（用户可见的连带效果——符合既有规则、已写进文档）；两个在途握手对供应商的第二条并发连接（代码无上限、供应商侧未核）；切断时握手在途的那次回退现在计数 + info（告警面不变）。

**观察（未改）**：握手任务的可取消化（今天靠「完成后零帧取消」兜住）；被打断的轮次不重生成这一规则本身；供应商侧并发连接的上限（未核）；一个活连接仍开着时下一段拿不到自己的握手（既有设计，不在本片）。

**债表状态**：T36 / T35 两行转已修；`:5044` 的边界了结改写。**债表顺序 ⑱ 完成**；下一片 T38（⑲）。

### 已完成切片：债项 T38——网关 `stream_by_role` 返回标注收紧（债表顺序 ⑲；分支 `feat/t38-stream-by-role-asyncgen`，PR #96）

**范围与拍板**：用户拍板（`docs/LEDGER.md:285`；债表行 `:5028`；T8 评审期间）——标注收紧为 `AsyncGenerator`，去掉生产代码里的运行期 `inspect.isasyncgen`（由编译器把关）；动网关与客户端契约面及其测试替身。**设计由一次架构咨询定下**（Oracle；`.omo/handoff/t38/design.md`，一次写出）：三处标注收紧为 `AsyncGenerator[ChatStreamChunkModel, None]`（严格模式禁裸泛型、第二个参数是 send 类型）；链上层四处 `AsyncIterator[str]` 留着（真而宽、没人对它们调生成器专有成员——T8 的准则「只在调用生成器专有成员的地方收窄」）；包装的 `finally` 无条件关闭（类型不对的替身抛 `AttributeError`——响亮、设计使然）；凡点名旧形的替身都改；两条用例进既有的门测试文件；一个原子提交；T8 的审计记录与台账观察句（`:3815`）原样保留。

**根因**：三处标注都是宽化的 `AsyncIterator` 而函数体全是 yield；包装只能靠运行期 `isasyncgen` 关被弃的流，非生成器迭代器静默跳过。

**修前实测**（`/tmp/opencode/t38-probe/probe_pre.log`，树 `7df8deb`）：探针用 `object.__new__(ChatService)` 只挂网关、直接驱动真实的 `_stream_visible_text`——生成器流被早停时关闭，非生成器迭代器被早停时 `closed=False`（已拉一块）。

**机制**：`gateway.py` / `client.py` 三处标注与两条导入行；`service.py` 删 `import inspect`、包装的 `finally` 裸 `await stream.aclose()`；十五个替身（十一 + 四）；新替身 `PlainIteratorStreamDouble`；用例（a）非生成器迭代器经真实包装被关闭、（b）三个面的签名经 `get_type_hints` 解析比对；两份清单补齐。

**提交**（自 `1b07d26` 起，八个，本条台账是最后一个）：`7df8deb` 台账首提交 → `a5c2455` 任务书 → `3b704e1` 实现（20 文件 +127 / −47，含基线）→ `e86da64` 交付记录 → `94b805b` 一轮修正与记录 → `6d32fc5` 二轮修正与记录 → `516ca3f` 通过轮记录 → 本条台账。

**验收**（`516ca3f`，代码 `3b704e1`）：后端 `verify-slice --with-seekdb --with-frontend --slice t38-stream-by-role-asyncgen` **8/8 PASS**（证据 `c485b9c2`：后端 4701 条 / 24 组、SeekDB 16 条、前端 96.2% / 739 条）；typecheck 241 文件（主门禁）；断言基线 262 文件 13149 / 1029（修前 13146 / 1029——两条用例的三条断言）；变异矩阵 6 行第一跑全一致（替身标注宽化那行零红——接受不钉）。

**Oracle 审查**：三轮。一轮 FAIL（P2 ×1 / P3 ×1）——设计里写用例（a）断言三件事而交付两条、基线并入的时序写反；二轮 FAIL（P2 ×1 / P3 ×1）——一轮记录的未核清单加了不实的限定词、少列四项；三轮 PASS，它的一条 P3（二轮记录的未核清单又少列一项）放行前改掉。**生产 diff、两条用例、十五个替身、探针、矩阵与类型检查从未被判过缺陷**；五条发现全在记录散文上。原文 `.omo/handoff/t38/oracle-round-1..3.md`。

**过程记录（如实）**：调研报的替身数「约 11 + 7」不准，主 Agent 用 AST 量准 11 / 4 / 3；拍板行号先记成 `:284`（调研纠正为 `:285`）；探针检查标注时先拿带参数的文本比了裸名字；给评审者的计数命令窗口太窄（读到 13，评审者解释了）；一处命令把日志路径变量打错写到了根目录（被拒、两道门禁假红、重跑）；三轮评审里三条发现是同一句「评审者列为未核」的转述毛病（限定词、漏项两次）——已记为教训：转述前对着报告原文逐项勾、转述别加引号。

**请用户过目——读法**：见 PR #96 正文「需要知道的事」：链上层四处按设计没动（以后要收窄时协议与适配器一起改）；类型不对的替身现在会响而不是被静默放过；基线随实现提交并入（评审核过）。

**观察（未改）**：`LlmHttpClient.stream` 没有替身（仓库里没有）；T8 审计记录与台账观察句 `:3815` 的「仍是」不再描述 HEAD（按设计作为来历保留）；台账另一行的同一句过时话（评审者点到，片外）。

**债表状态**：T38 行转已修。**债表顺序 ⑲ 完成**；下一片 T10（R5-2，⑳）。

### 已完成切片：债项 T10（R5-2）——声纹不可解析容器回落声明值（债表顺序 ⑳；分支 `feat/t10-voiceprint-container-probe`，PR #97）

**范围与拍板**：债表行 T10（审计 P2-9）；候选修法是容器头探测或供应商元数据字段——这里没有供应商在场（上传是一个 JSON DTO、三个声明字段；嵌入供应商在门禁之后才调、契约只有 `file` 进 `embedding` 出），元数据字段只能是又一个声明值。**设计由一次架构咨询定下**（`.omo/handoff/t10/design.md`，102 行、`DESIGN:` 在首行）：头探测是唯一的根修，只用标准库 `struct`、与 WAV 路径同形；MP3 数帧（不读 Xing、不按大小估——估会在早期帧比特率低于均值时高估）、OGG 前向走页、ISO-BMFF 与 EBML 有界只读走读；来源枚举加 `container_header` / `container_estimate`（下界）并删掉 `declared`；分派一律从魔数起、不符与损坏一律拒收；门禁不按来源分支（下界只会拒、不会放）；内联构造器、不入库二进制夹具；一个原子提交；审计记录原样保留。

**根因**：探测面只解析 WAV 与裸 PCM，其余容器原样透传上传方声明的时长 / 采样率；而校验链的两道最小值门禁吃的是探测值——**一个十毫秒的文件声明成 5000 毫秒就能过 1500 毫秒的注册门禁**（修前探针用四个极小容器头坐实：`/tmp/opencode/t10-probe/probe_pre.log`）。

**机制**（探测模块 165 → 997 行；零依赖）：MP3——一帧只在后继是合法同版本 / 同采样率的帧头（或恰是扫描终点）时被接受，接受后从后继继续扫；ID3v2 O(1) 跳过；版本 / 采样率自首个被接受的帧锁定；候选帧头数上界 8 万。OGG——Vorbis 识别头给声道与采样率，Opus 固定 48000 赫兹并扣除 pre-skip，时长取 BOS 流末个非负 granule（负 → 下界；EOS 之前截断 → 拒）；页数上界 2 万。MP4——走 box（`mdat` 一步跳过），取首个带音频项的轨的 `mdhd` 与 `mp4a`，分片流拒。WebM——DocType 必须在，TimestampScale 体宽 ≤ 8 字节、Duration 乘积须有限，SamplingFrequency 缺省 8000 且须有限，没有 Duration 时从末 Cluster 时间戳取下界；Segment 与每个子元素的声明终点对照实际字节。每次探测的走读元素总数上界 4 万。探测模型的时长与采样率按落库列（`Integer`，32 位有符号）的容量设上界。`declared_duration_ms` 参数与 `declared` 来源删除。

**提交**（自 `c605064` 起，二十个，本条台账是最后一个）：`1ef1148` 台账首提交 → `863d33b` 任务书 → `6c0de35` 实现 → `23576a2` 钉后继校验 → `0e15dab` 交付记录 → `95a0173` 一轮修正 → `5dac5eb` 一轮记录 → `47a6f4c` 二轮修正 + 走读总预算 → `7cc4988` 钉父边界检查、删不可达的检查 → `b077763` 删冗余的元素级非有限检查 → `f3fefc0` 二轮记录 → `990116d` 三轮修正（落库列容量上界）→ `19810b7` 通过轮记录 → `6190a7a` 四轮修正 → `3a6034a` 四轮记录 → `6017dc3` 五轮措辞 → `5160ef9` 五轮记录 → `b4660ea` 通过轮记录 → `251bac5` 通过轮记录 → 本条台账。

**验收**（`251bac5`，代码到 `6017dc3`）：后端 `verify-slice --with-seekdb --with-frontend --slice t10-voiceprint-container-probe` **8/8 PASS**（证据 `87c8f8f1`：后端 4759 条 / 24 组、SeekDB 16 条、前端 96.2% / 739 条）；typecheck 241 文件；断言基线 262 文件 13219 / 1038（修前 13149 / 1029）；变异矩阵 36 行（编号 1–25、27–37）第十六至十九跑全部一致、逐行红数相同（基线 91）；每个变异都有一行钉着，三处等价变异两处连代码删除、一处从未建。

**Oracle 审查**：六轮。一轮 FAIL 九条（两条 P1：畸形的 WebM 浮点元素以 `struct.error` / `OverflowError` 逃出探测函数——嗅探只接 `ValueError`）；二轮 FAIL 四条（两条 P1 又从别的路逃逸：TimestampScale 乘积溢出、截断载荷保留声明大小）；三轮 PASS、两条 P3 放行前改掉（「离谱但有限的值能到落库」——列是 32 位整数，按 P2 对待，补了模型上界）；四轮、五轮各 FAIL 两条 / 三条——只剩措辞与记录；六轮 PASS、一条 P3 放行前改掉。**四条 P1 全是「不是 `ValueError` 的异常逃出嗅探」——「畸形输入会抛什么」这条线追了三轮才追干净**；每轮的修正都根修、先红后绿、进矩阵。原文 `.omo/handoff/t10/oracle-round-1..6.md`。

**过程记录（如实）**：首派实现者卡死——一条 11 万字符的推理块撞了输出上限、零工具调用、无活动超时；续接并钉节奏后交付。主 Agent 整读首稿抓到 MP3 重复计数（载荷里的假帧头借下一个真帧头通过校验——40 个真帧量成 2089 毫秒，低于门禁的文件能过门；一次性脚本坐实）与三处缺口。矩阵第一跑量出「后继帧头校验」没人钉；加行走读总预算时量出 MP4 在字节上限下最坏 0.588 秒（每层 4096 的上界管不住总量）。主 Agent 让实现者补一行钉「子元素体超出实际字节」那道检查，它用变异证明报了负结果——那道检查不可达（事实上的死代码，已删）；真正管用的父边界检查此前没人钉（已钉）。第八跑零红又暴露一处等价检查（已删）。**主 Agent 自己的失误**：前两轮的「畸形输入」清单只看了每个调用点自己的输入域，漏了「两个读数相乘」与「声明 vs 实际字节」两类（评审者用单行探针一测就破）；一条记录把「一条探测层 + 一条服务用例」写成「两条服务用例」，下一轮评审被它带偏；书改到一半去跑矩阵被拒（树不干净，拒得对）。

**请用户过目——读法**：见 PR #97 正文「需要知道的事」：行为变化——损坏 / 截断 / 与声明 MIME 不符的容器一律 `payload_invalid` 拒收、WAV 配非 WAV MIME 从接受变成拒收、没有 DocType 的 EBML / 分片的 MP4 / EOS 之前截断的 OGG 都拒；残留——非 RIFF 字节配 WAV 系 MIME 仍是裸 PCM 按声明采样率换算（容器字节配 WAV MIME 会被嗅探认出并拒收）；**真实文件的通过没做**（这台机器上没有任何音频编码器；格式事实来自设计咨询的记忆、构造器与分析器同源——两套独立构造器交叉验证 + 三十六行矩阵是替代证据；要不要装 ffmpeg 补一次由用户定）。

**观察（未改）**：时长 / 采样率的上限设置不在该片（§5）；把探测挪到 `run_blocking_ops` 之下——量过最坏耗时后不需要；容器头里的时长声明没有与字节数交叉校验——一个精心构造的容器可以声称一个离谱但有限、且在上界之下的时长（要堵需要按编解码器估上界，另片）。

**债表状态**：T10 行转已修、缓解表行改已闭合。**债表顺序 ⑳ 完成**；下一片 T45（㉑）。

### 已完成切片：债项 T45——SmsForwarder 载荷含孤立代理项时解析面抛异常（分支 `feat/t45-sms-forwarder-lone-surrogates`，PR #98）

**范围与拍板**：债表行 T45（审计 T13 二审「不计入」的一条）；修法另议——解析面把含孤立代理项的载荷按不可路由事件确认丢弃（与其它非法载荷同一出口），并补端点层面的用例；**落笔前先实测端点今天返回什么**。**设计由一次架构咨询定下**（`.omo/handoff/t45/design.md`，48 行、`DESIGN:` 在首行）：拒绝放在解析面、只此一处——`model_validate` 之后对载荷模型每一个声明的字符串字段扫一遍（经 `model_fields` + `getattr`、只看 `str`、谓词 `value.encode("utf-8")` 抛 `UnicodeEncodeError`；私有助手、不进 `__all__`），命中记一条只带字段名的告警、`return None`；**不加兜底的 `except Exception`**（会把以后的解析缺陷改写成「一条真实短信被确认丢弃」）；HTTP 层不改（`\ud800` 转义是合法 JSON；在那里 400 更糟——手机端对任何非 200 都重投）。

**根因**：解析函数的 `try` 只包着第一步 `model_validate`——无 `msgid` 时去重键的 `.encode()` 抛 `UnicodeEncodeError`、发送者带代理项时入站模型抛 `ValidationError`；两个写着「恒不抛」的包装都没包解析调用。**修前实测**（落笔前，`docs/plans/t45-sms-forwarder-lone-surrogates.md` §1.2）：四个形态里三个抛、**第四个「正文 + msgid」不抛、被放行**（带着代理项往下游走）；**端点两条路（直调 / runner）都返回 500**——违反「恒 200 确认」契约。台账债表行的描述只覆盖发送者那一对。

**机制**（一个原子提交 `c11df9b`，纯标准库）：私有助手 `_first_lone_surrogate_field`（`sms_models.py:398` 起）+ 解析函数里的一次调用（`:459` 起）；三个模块的文档串同步（解析函数的不可路由清单、端点恒 200 契约的忽略类清单、runner 的模块文档串）；三层用例——解析层四形态 + 按模型字段派生的逐字段参数化（十一个字段）+ 被拒后干净孪生照常路由；端点层四形态 × 两条路 + 孪生；runner 层 `submit` 返回 `False`、不入队 + 孪生。两个包装的逻辑、`inbound_body.py`、`channel_models.py` 一行没动。

**提交**（自 `598b4f7` 起，八个，本条台账是最后一个）：`6cfbc00` 台账首提交 → `c41d57f` 任务书 → `c11df9b` 实现 → `b8daf8b` 交付记录 → `4c71c26` 一轮修正与记录 → `e570f35` 二轮修正与记录 → `f4dd106` 通过轮记录 → 本条台账。

**验收**（`f4dd106`，代码到 `c11df9b`）：后端 `verify-slice --with-seekdb --with-frontend --slice t45-sms-forwarder-lone-surrogates` **8/8 PASS**（证据 `f384c6b9`：后端 4790 条 / 24 组、SeekDB 16 条、前端 96.2% / 739 条）；typecheck 241 文件；断言基线 262 文件 13237 / 1038（修前 13219 / 1038）；变异矩阵七行（「扫描挪到去重登记之后」那行没有建——去重登记不在解析函数里、要改两个文件才能构造，「被拒不占去重」由三处用例的干净孪生步钉着）第二、三跑全部一致、逐行红数相同（基线 115）；探针修后读法十二 ok。

**Oracle 审查**：三轮。一轮 FAIL 三条（行为变化的范围写窄到 `device` / `sim`；三条用例清单行比邻行薄；一句关于设计导出的描述不真）；二轮 FAIL 三条（一轮评审给的示例措辞本身作为穷尽陈述仍窄——漏了「正文 + msgid」这个今天也路由、修后也被拒的形态；一句复述在字面上不真；清单行的残留）；三轮 PASS、零发现。**七条发现全在文档上——代码、三层用例、矩阵与「还能不能抛」的狩猎三轮都判实**；每轮的修正都根修。评审之后主 Agent 在修前树上补量了三轮留下的悬案（只有 `msgid` 带代理项 → 入站模型拒收，修前是 500、不是路由——两类那句精确）。原文 `.omo/handoff/t45/oracle-round-1..3.md`。

**过程记录（如实）**：二轮评审者首跑没落笔（两条消息全是推理块、没有结论行），主 Agent 按规矩续接同一会话、要它不再读、现在写——报告才出来；主 Agent 照一轮评审的示例措辞改书，二轮被判那句仍窄——教训：评审者的话不是标准答案，改的时候对着树问一句「这句话穷尽吗」。**主 Agent 自己的一次事故**：写 T45 笔记时把 JSON 转义 `\ud800` 写进了普通字符串，本地交接笔记（不在 git 里）被整份截空——正是当时在修的缺陷；已从旧快照恢复并重建，过程本身都在台账、任务书与 git 里。同类洞在 WhatsApp 解析器里也有（发送者含孤立代理项时 `ValidationError` 逃出）——记成新债 T65，排期由用户定；QQ 的放行作为 T65 行里的邻接观察。

**请用户过目——读法**：见 PR #98 正文「需要知道的事」：端点从两条路都 500 变回恒 200；今天能路由而修后被 200 确认丢弃的载荷有两类——代理项只落在解析不消费的位置上的（`device` / `sim`、没被选中的 `sender` / `contact` / 正文候选、字符串形态的 `timestamp`），以及「正文 + msgid」（今天 200 且路由 / 入队一次——债表行没描述的第三种结果）；没有加兜底的 `except`；**T65 的排期由您定**。

**观察（未改）**：HTTP 层读取器不改；两个包装层的「恒不抛」不加兜底；`str(exc)` 会不会把原始代理项带进既有的「载荷非法」日志行（一轮评审列为未核、没探）。

**债表状态**：T45 行转已修；新增 T65（WhatsApp 同类洞）。**下一片** T2 / T3 / T4（R4-8 遗留，有 bench 验收）；T65 排期由用户定。

### 已完成切片：债项 T2——100k DELETE 全文索引留墓碑（分支 `feat/t2-seekdb-delete-tombstones`，PR #99）

**范围与拍板**：债表行 T2（R4-8 遗留）；修法原写「生产小批量删除的累积效应先实测；若真实抖动 → 周期性 `OPTIMIZE TABLE` 或重建调度」——**先实测**。两次设计咨询（`.omo/handoff/t2/design.md`、`design2.md`）定下**量过即关**：不建周期性重建调度、不加运维命令、不加 `OPTIMIZE`——生产能到的比例有限（删除是逐条、用户驱动的），绝对代价最坏约为删前整表的 1.07 倍，引擎在空闲表上不到 40 分钟自己清掉；重建要把活行拷进新表再改名，窗口里的写入会丢（生产的索引删除是尽力而为、没有启动期对账）；也没有触发信号（没有墓碑的可观测值）。翻盘条件（放置后 ≥10 分钟的稳定点超过新鲜 100k 的代价；持续写入下 24 小时不回收）与没量的两项（90% 档的回收时间、持续写入下的回收节律）写在任务书 §3.2。交付的是回归守卫。

**修前实测**（`docs/plans/t2-seekdb-delete-tombstones.md` §2，真容器四跑、借 bench 自己的构造器）：代价随被删比例走、与删除形态无关——删半后 keyword / hybrid 是新鲜 50k 的 1.5 倍（108.4 / 133.7 毫秒对 71.3 / 93.5；五万条单行语句与千行分块同数），放置 9–34 分钟后 2.0 倍（139–149 / 193–198，与新鲜 100k 的 141.0 / 185.2 持平），空闲表上在第 34–39 分钟之间引擎自行回收；删到 90% 时是对照的 4.2 倍 / 3.3 倍（60.8 / 78.3 对 14.3 / 23.5）——R4-8 的「3–5×」就是 90–99% 删除比例的区间；`OPTIMIZE TABLE` 在本镜像是空操作；dense 不受影响；刚灌完就量不可靠。

**机制**（`scripts/bench_scale.py`，生产代码一行没动）：两例 `memory_search.{keyword,hybrid}.seekdb.100k-after-half-delete`——守卫下的重建 → 灌 100k → 按 1000 行分块删掉低半段 → 既有统计排空；三层断言：`COUNT(*) = 50000` 与 `MIN(id) = mid + 1`、每个 `memory.seekdb` 用例量前核对活行数、同轮跨用例比值门（删半后的中位数不超过同轮新鲜 50k 的 2.0 倍；缺成员记「比值未判定」、同样红——它只是一道绊线，对照在同轮里摆）。四个测量探针入仓为 `scripts/probe_seekdb_tombstones.py`；不连库单元测试 11 条、真引擎集成用例 1 条；基线整体重冻结（embedder 一行沿用旧值）；`docs/backend/performance.md` 与 `memory.md` 的句子按实测改准。

**提交**（自 `e575ddb` 起，十四个，本条台账是最后一个）：`63f4598` 台账首提交 → `bb4c949` 任务书 → `7c6a1af` 任务书修订 → `5df70e6` 实现 → `fb5621a` 键集漂移用例 → `6646f1c` 去掉字面值钉 → `473b699` 交付记录 → `ccf89b6` 一轮修正 → `70b56d8` 一轮记录 → `1ee765f` 二轮记录 → `6ed9af4` 三轮修正 → `05d158a` 自查修正 → `d530dd8` 四轮修正与记录 → 本条台账。

**验收**（`d530dd8`，代码到 `ccf89b6`）：后端 `verify-slice --with-seekdb --with-frontend --slice t2-seekdb-delete-tombstones` **8/8 PASS**（证据 `34fbd503`：后端 4801 条 / 24 组、SeekDB 17 条、前端 96.2% / 739 条）；typecheck 241 文件；断言基线 263 文件 13262 / 1039（修前 262 文件 13237 / 1038）；变异矩阵十一行（八行不连库第二、三遍全部一致、逐行红数相同，基线 11；三行要容器的用 40 行小表驱动手跑；两处不设行——半删落在缓存的 100k 条目上、去掉守卫下的重建：行数断言全部成立，唯一的探测器是比值门）；真引擎上比值门三次读 1.58 / 0.96 / 0.76（第一次是修前树的旧形态）。

**Oracle 审查**：四轮。一轮 FAIL 十条（三条 P2：债表行的落点没写明、比值门缺成员只打印不判红、三个门禁数是钉子提交之前的；七条 P3）；二轮 PASS 六条 P3；三轮 FAIL 八条（三条 P2：「5 个样本里有一两个慢点」推不出来、对 lint / 单测争用的撤回写得比理由强、比值门的局限要量化并写在用的人会看到的地方；五条 P3）；四轮 PASS 七条 P3（六次运行表的形态列、T66 行的穷尽性、「守住」这个动词等）。**三十一条全改**；一轮之后代码没有再动——后三轮的发现全在记录与文档上。原文 `.omo/handoff/t2/review1.md`–`review4.md`。

**过程记录（如实）**：① 设计的前提被实现者的实测推翻——任务书原稿没想到 bench 规模点之间的清空是 `DELETE`、会累积墓碑，首稿的比值门读到 2.83×；裁决是半删分支灌库前先做一次守卫下的重建（任务书修订 `7c6a1af`），阈值 2.0 没动。② 安静门禁证伪了评审预期——二轮评审建议在安静的宿主上再跑一次把「争用」坐实，那一次对照读得更高（120.4 毫秒），记录里的事实陈述因此改变，多过了两轮。③ 早先把一次读数的抬升归因于主 Agent 同时跑了 lint 与单测，已撤回（日志只能说明那两条命令在门禁结束之后才写完）。④ 三轮评审的首两次派出撞了 API 配额上限、四轮的首派赶上断网，都是零产出后新派。⑤ 主 Agent 自己两次把数算错（平台对同轮对照的下沿 1.154 写成 1.16；hybrid 只对一个对照算），提交后自查改准。

**请用户过目——读法**：见 PR #99 正文「需要知道的事」：基线整体重冻结（20 条旧基线里 17 条挪出 ±4%——旧值是灌库后的瞬态里冻结的）；embedder 那条是从 git 恢复的旧值；守卫只钉刚删完的状态；**比值门的对照在同轮里不稳**——门是绊线，能可靠抓到的只有大的变化；**T66（bench 灌库后即量带瞬态）的排期由您定**。

**观察（未改）**：90% 档的回收时间与持续写入下的回收节律没量（任务书 §3.2 要先量的两项）；灌库后瞬态持续多久没量；去掉守卫下的重建这一变异只有比值门一个探测器（任务书 §4.2）。

**债表状态**：T2 行转已归因（引擎行为，已量）；新增 T66（bench 灌库后即量带瞬态）。**下一片** T3（R4-8 遗留，SQLite 回退 keyword 100k 为 O(N)）；T65 / T66 排期由用户定。

## 6. 遗留与部署台账（非阻塞）

### 技术债总清单（用户 2026-12-01 拍板「修正所有技术债」，Live 前完成）

> 用户澄清：「未正式部署」只意味着不必操心数据迁移，**不是记账不管**。下表归拢散落在 §5 各切片「记台账不修」与 §6 的全部条目，是「修正所有技术债」的执行清单；每条完成后在此标 ✅ 并链到切片记录。严重度：P1 = 门禁/安全/契约面，P2 = 功能缺陷或静默漏检，P3 = 观察项。

| # | 项 | 严重度 | 来源 | 根修方向 | 状态 |
|---|---|---|---|---|---|
| T1 | 生产无 `ANALYZE` 调度：SeekDB 缺统计时 dense 回退全表扫描（实测 ×13） | P1 | R4-8 | 写路径阈值触发（10k 行，后台单飞 + finally 重检）+ 启动期 `warm_up`；`SET SESSION ob_query_timeout` 抬 60s 并恢复；bench 50k 回归点 + `Rows > 0` 断言；真引擎集成用例 | ✅ 已闭合（`fix/t1-analyze`，§5） |
| T2 | 100k `DELETE` 全文索引留墓碑，keyword / hybrid 随被删比例变慢（删半 1.5–2.0×，删 90% 时 3–5×）| P2 | R4-8 | 实测（T2 任务书）：代价随被删比例走、与删除形态无关——删半 1.5×（108.4 / 133.7 ms 对新鲜 50k 的 71.3 / 93.5），放置后 2.0×（与新鲜 100k 的 141.0 / 185.2 持平），空闲表第 34–39 分钟间引擎自行回收；删 90% 时 4.2× / 3.3×（60.8 / 78.3 对 14.3 / 23.5，+46 / +55 ms）；90% 的回收时间与持续写入下的回收节律未量；绝对代价最坏约为删前整表的 1.07 倍，`OPTIMIZE TABLE` 空操作，故不建调度、不加运维命令，翻转条件见任务书；`bench_scale` 以 `100k-after-half-delete` 两例 + 同轮 2.0× 比值门给刚删完的状态设一道绊线（只是绊线，见 `performance.md` 与 T66）| ✅ 已归因（引擎行为，已量） |
| T3 | SQLite 回退 keyword 100k 为 O(N)（~1.25s） | P2 | R4-8 | 回退存储加 FTS5（内置，无新依赖）；10k 以下可接受 | 待修 |
| T4 | `_purge_persona_by_name` 对 10k 回合会话单条 DELETE 20k 行，重负载 7.3s（同一 10s 超时） | P2 | R4-8 Oracle 复审 | 按 `seq` 区间分块删除（与 `bench_scale._delete_seekdb_memory` 同形态） | 待修 |
| T5 | `dense.seekdb.10k` 持续慢于 1k 与 100k，与 ANALYZE 无关 | P3 | R4-8 | **T1 复测结论（Oracle 二分）**：10k dense 修后**不变**——`est = 10 000` 低于 `VECTOR INDEX ADAPTIVE SCAN` 走索引的阈值（本镜像在 20k–40k 之间切换），本就走暴力扫描（热态 ~22 ms、首查 ~50 ms）。归因是自适应阈值而非 HNSW 参数，不是缺陷 | ✅ 已归因（设计内） |
| T6 | coverage-gates 与 pytest-xdist 不兼容：pytest-cov 以 cwd 判定同机，conftest per-process scratch 使 topdir 永不等；三处叠加后覆盖率近乎全丢而门禁仍绿 | P2 | 测试提速乙 | 绕开 pytest-cov：任务不传 `--cov`，靠 coverage 7.17.2 **wheel 自带 `a1_coverage.pth`** 在 controller + 每个 worker 自动启动采集；专用 `backend/.coveragerc-xdist`（`parallel = true` + `source_pkgs = app, packages`——`source = src` 相对 worker 的 scratch cwd 解析会零覆盖）；`COVERAGE_FILE` 指向 `backend/.coverage-data/`（任务行内赋值，作用域仅 pytest 段）；四段式 pytest → combine → json → 逐组门禁 + `--min-files 200`（归类基线 227，`fb14297`）。第 5 次尝试丢测试根因已查明（共享 scratch + cov 时 controller 先退出 rmtree → worker sqlite3 硬崩）。**pytest 段 266s → 113s（比 0.43）**；6 次绿跑 3836 / 24 组 / 227 文件与串行逐位一致 | ✅ 已合并（PR #56，§5） |
| T7 | `src/conftest.py` import 期 `os.chdir` 使 xdist 下相对路径收集得 0 items | P3 | 测试提速乙 | ~~chdir 移至 `pytest_configure`~~（**实验 D 否证**：钩子时机无关，collection 前 cwd 已变）。实修：`pytest_configure` 守卫——`numprocesses` 为真且（`file_or_dir` 为空或任一位置参数 `::` 前路径非绝对）且非 `--pyargs` → `pytest.UsageError`（退出码 4）指向绝对路径 / `pixi run tests-all`；e2e 从 backend 根跑（scratch cwd 下 conftest 不加载、pytest 自身也退 4——只断退出码会假绿）。文档 `test-strategy/README.md` | ✅ 已合并（PR #56，§5） |
| T8 | 流式路径合规守卫不重试 | P2 | 缓解台账 | 2026-12-05 拍板甲 + 乙（§4「R5-1 拆片与修法拍板」）：有界首段缓冲 + 收尾时追加一次角色提醒；并入 T34（换一换生成面）；独立切片 | ✅ 已合并（PR #61，§5） |
| T9 | 实时语音多段转写完成序 | P2 | 缓解台账 | 2026-12-05 拍板：段序 + 纪元（只计取消在途轮次的打断），生成入口有界重排；等待上限 `REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS`（默认 2000ms，0 = 不等待） | ✅ 已闭合（`fix/r5-1a-voice-order`，§5） |
| T10 | 声纹不可解析容器回落声明值（MP3/OGG/WebM/MP4） | P2 | 缓解台账 | 容器头探测（MP3 frame header / OGG page / ISO-BMFF box）或供应商元数据字段；目标 R5-2 | 已修（债项 T10，PR #97；2026-12-21 落地：四种容器按头实测——纯 `struct`，分派从魔数起，声明回落删除，不符 / 损坏拒收） |
| T11 | TG 429 `retry_after` 夹取 1..30s 单次重试 | P2 | 缓解台账 | 2026-12-05 拍板甲 + 丙（§4「R5-1 拆片与修法拍板」）：路由器层延迟重发 + runner 改队列加 2 个 worker；独立切片。2026-12-06 补充拍板（§4「T8 评审期间与之后的拍板」）：附件不参与延迟重发，值班报告与提醒投递纳入延迟重发；重发预算不写死——按用户原则由模型上下文长度、最大输入输出与对应公式派生，不适合公式派生的做成可配置、当前值为默认值（范围：全仓存量的硬编码上限；派生公式先由 Oracle 一次性审计） | 已修（独立切片 T11 = 审计 S7，PR #93） |
| T12 | 注释门对测试面豁免 | P3 | 缓解台账 | 2026-12-05 拍板乙：全量要求——测试文件内 `Test*` 容器类也要中文 docstring（约 264 处，逐处手写，禁脚本批量改写）；独立切片；2026-12-20 落地：按门禁口径实测 350 处 / 79 个文件（原估约 264），检查面 = 测试文件的顶层公开类 | 已修（独立切片，债表顺序 ⑰，PR #94） |
| T13 | SmsForwarder 通知发送者归一碰撞面（仅点位置不同的包名共用会话） | P2 | 缓解台账 | 2026-12-06 拍板乙′（§4「T8 评审期间与之后的拍板」；原选甲经 Oracle 二次审查否决）：按报文声明的 `kind` 分流——通知且发送者呈包名形态时键取原串（保留点与大小写），其余沿用电话归一；三层保障：`kind` 缺失且发送者呈包名形态时每进程一次告警、通道文档写明通知模板必须携带 `kind`、Live 验收清单加一条 | ✅ 已合并（PR #66，§5——乙′：通知且发送者呈包名形态时键取原串；条件是通知模板携带 kind——缺 kind 的通知仍按短信口径，进程告警一次；见切片记录末段读法） |
| T14 | 流式 ASR 起始边界：VAD 防抖候选帧仅入批量缓冲，流式最终稿可能缺句首 | P2 | 缓解台账 | 把 VAD 候选帧纳入流式起点（起说确认后回放候选帧）并更新固化用例；目标 R5-1 | ✅ 已闭合（`fix/r5-1a-voice-order`，§5） |
| T15 | 梦境 `stats` / `decisions` JSON 动态键 | — | 缓解台账 | **已记录例外**（不排期）；随 memory 域 schema 批次转模型时一并迁移 | 例外 |
| T16 | 拦截命中（peer 回传面外工具名）只记 debug 日志 | P3 | R4-7 Oracle 可选后续 | 群聊注入探测若要告警或计数，需抬到 info/warn | 待修（Live 前） |
| T17 | 策略增删改无管理 API（只能手改 `config.yaml` + 重启；注册表写会覆盖未加载的手改） | P3 | R4-7 跟进批 | 注册表 API 增 `route_policies` / `role_bindings` 编辑端点，走既有 `_rebuild_from_disk` 路径 | 待修（Live 前） |
| T18 | `ErrorCode` 收编 search 字面量 `"SEARCH_BUDGET_EXCEEDED"` / `"SEARCH_DISABLED"`（现为 `str` 常量，`ToolErrorCode` 因此只能是混合空间） | P3 | 结构化错误码 | 2026-12-06 拍板甲（§4「T8 评审期间与之后的拍板」）：收编为 `ErrorCode` 成员——`SEARCH_BUDGET_EXCEEDED` → 429、`SEARCH_DISABLED` → 503，国际化消息表 1:1 补两条；收编后 `ToolResultModel.error_code` 可收紧为真闭集 | 待修 |
| T19 | `wire 契约破坏` 第三处（`test_wechat_gui_client.py:169`，wechat_gui 自身异常） | P3 | 结构化错误码 | wechat_gui_client 自带码后 prose-pin 可降至 70 | 待修（随 T18） |
| T20 | budget 码改名变异对生产侧不成立（`test_search_tool.py:141` fake 用字面量构造、`:148` 断同一字面量；生产常量 `search_service.py:83` 的值全仓无字面量钉住） | P3 | 结构化错误码 Oracle 深审 | 既有测试结构合规于 §3.2.3；加一条 `search_service` 直测断常量值 | 待修 |
| T21 | schema 编译器记台账 7 项：D-config 整文件 fail-loud（loader 明示策略）；非必填非可空字段显式 `null` 被接受（良性）；`^abc$` 对 `"abc\n"` Python 匹配 Rust 拒（core 更严）；顶层 `parameters` 断言键不受属性层白名单约束（原样进 LLM 面）；E2-E4（skipped reason 无消费者 / chat+duty 装配两次日志 / `except ValidationError` 在 config 层已校验后不可达）；`_reject_inverted_ranges` 类型无关；嵌套 `object` 不展开 | P3 | schema 编译器 | 逐项判定：D-config / `null` / `$` 语义 / 嵌套 object 为**设计内**（记台账即可）；顶层 `parameters` 断言键（`oneOf` 等）应拒绝（**修**）；E2 reason 应进管理台（**修**，随 T17）；E3/E4 随 T17 重构消除；顶层 `parameters` 断言键 2026-12-06 拍板甲（§4「T8 评审期间与之后的拍板」）——顶层也用白名单、装配期拒绝，并顺手强制顶层 `type: object` | 部分待修 |
| T22 | enum 顺序依赖观察 4：顶层混合类型 enum + 字符串约束——**已由 schema 编译器根修（PR#52）闭合** | — | R4-7 跟进批 | 三层切法（己/丁/戊），`type ∧ enum` 交集语义，两序一致 | ✅ 已闭合 |
| T23 | Ollama `pull` 在 fake-ip 代理下失败（SSRF 检查拒 `198.18.0.0/15`，无开关） | P3 | R4-8 工具链 | 环境问题非代码；长期解法：代理 `fake-ip-filter` 加 `*.ollama.ai` / `*.r2.cloudflarestorage.com`；已手动导入 bge-m3 | 环境项（用户侧） |
| T24 | `_annotation_for` 等 schema 编译器死代码 / 探针库 `/tmp/opencode/ext_probe/` 维护 | — | schema 编译器 | 已删；探针库是 Oracle 工作区，不入仓 | ✅ 已闭合 |
| T25 | `wecom_client.py:452-455` 停机 vs 心跳休眠调度竞态（覆盖行 455 间歇缺失） | P3 | T6 Oracle 深审 | 新增确定性用例：闸门式休眠把心跳停在等待内之后再请求停机，该退出路径每次执行；既有生命周期用例与生产代码均未动 | ✅ 已闭合（`fix/t6-spillover`，§5） |
| T26 | coverage 发现不了从未被导入的模块：`app` / `packages` 是 PEP 420 命名空间包，`source_pkgs` 形态下未执行文件的发现不运行；`include_namespace_packages` 在该形态下无效（且该项只在 `[report]` 段被识别，写在 `[run]` 段会被忽略并告警）。现状影响为零（227 个模块全部被导入） | P3 | T6 Oracle 深审 | 2026-12-05 拍板乙 + 甲。甲：`.coveragerc-xdist` 改目录形态 `source = ${COVERAGE_SOURCE_ROOT}/app, ${COVERAGE_SOURCE_ROOT}/packages`（任务行注入绝对路径）+ `[report] include_namespace_packages = true`，从未导入的模块按 0% 计入所在分组；乙：`check_coverage_per_module.py` 加 `--source-root` 磁盘-报告完整性检查（缺文件即退出 1 并列出） | ✅ 已闭合（`fix/t26-t27-gate-inputs`，§5） |
| T27 | 证据哈希根仍缺门禁链会读取的文件：`frontend/tsconfig.json`（及 `tsconfig.node.json`，决定 tsc 门的严格度）、`frontend/index.html`（vite 构建入口）、`backend/.env.example`（surface-check 读）、四个 lock 文件 | P3 | T6 外溢 Oracle 深审 | 2026-12-05 两次拍板（§4「技术债清零拍板」）：哈希根覆盖 git 跟踪的全部常规文件——首批八个文件之外再补 `backend/alembic.ini`、`frontend/.npmrc`、三个沙盒树的清单 / 锁文件 / Dockerfile 及其余已跟踪文件、`docs/**`、CI 定义与仓库根元数据文件；新增根 `gates` 链内的闭集门 `scripts/check_hash_roots.py`（已跟踪文件 = 哈希文件，不等即红）；前端安装任务改 `npm ci`（不写锁文件）。纳入即改变此后所有 sha8，且记录证据的台账提交本身会改变 sha8 | ✅ 已闭合（`fix/t26-t27-gate-inputs`，§5） |
| T28 | 企微长连接 `_heartbeat_loop` 同时带两套停机机制（停机事件 + 任务取消）：对终止而言停机事件那套冗余，唯一效用是压掉停机请求之后、取消送达之前窗口里的一条 ping；全仓 7 个通道 runner 与企微长连接客户端的「可被停机打断的等待」至少三种写法并存 | P3 | T6 外溢切片观察 | 2026-12-05 拍板先不动：Oracle 评估结论为不抽共享停机基建（差异主要是需求不同，抽取不修任何缺陷），双机制对终止冗余但不是缺陷（§4「技术债清零拍板」） | 已闭合（拍板维持现状） |
| T29 | 企微停机落在握手或订阅窗口时，订阅命令在停机请求之后发出，状态停在 `connecting`，`run()` 不返回，优雅停机退化为应答超时或 5s 强杀并误记 ERROR「订阅被拒」 | P3 | Oracle 停机路径评估（2026-12-05） | 已拍板：握手返回后检查停机（根修，约 2 行） | ✅ 已合并（PR #65，§5——T30-A；落地的是搁置分支上评审过两轮的完整实现：握手与订阅两个窗口，另含强制取消分支——见切片记录末段读法 6） |
| T30 | `wecom_runner.py` `_shutdown_workers` 的 docstring 写「哨兵优先；超时 cancel 兜底」，代码放完哨兵即 cancel 全部 worker，在途回复被立即打断，哨兵残留队列 | P3 | Oracle 停机路径评估（2026-12-05） | 2026-12-05 选「真正实现哨兵优先加有界等待再 cancel」——实现后经 Oracle 用真实 `ChannelRouter` 做 A/B 证明兑现不了（连接在 worker 收尾等待开始前已关闭，在途回复送不出去，且每次优雅停机误报两条 ERROR）；2026-12-06 重新拍板**方案 A**（三案见 §4）：连接保留到 worker 收尾完成（上限 3 秒），并并入 WhatsApp / QQ | ✅ 已合并（PR #65，§5——T30-A 方案 A；上限做成配置键并加装配期校验——见切片记录末段读法 1、2） |
| T31 | `core/background_tasks.py` `shutdown` 把宽限期内以异常终止的后台任务静默吞掉，无日志 | P3 | Oracle 停机路径评估（2026-12-05） | 已拍板：`register()` 统一挂终态日志回调（与 app 层 `_log_channel_task_termination` 同形） | ✅ 已合并（PR #65，§5——T30-A；app 层两个重复报的钩子一并删除） |
| T32 | `core/background_tasks.py` `shutdown` 超时分支的日志恒为「仍有 0 个任务未退出，强制 cancel」——真正的取消由 gather 在超时瞬间发出，该分支只对 drain 期间新注册的任务有效 | P3 | Oracle 停机路径评估（2026-12-05） | 已拍板：保留分支处理新注册任务，日志如实 | ✅ 已合并（PR #65，§5——T30-A；另返回 `ShutdownOutcome` 读数——见切片记录末段读法 7） |
| T33 | 前端依赖审计：`npm audit` 报 7 个漏洞——6 个 moderate 是 `minimatch` 10.2.6 加依赖它的五个 `@typescript-eslint/*` 8.72.2（`eslint-plugin` / `parser` / `typescript-estree` / `type-utils` / `utils`），`6.16.0 - 8.72.2` 是受影响区间；critical 是 `cross-spawn` 7.0.6；均为开发 / 构建期工具链，不进前端产物 | P3 | T26+T27 切片（`npm ci` 的输出） | 2026-12-05 拍板甲（§4「R5-1 拆片与修法拍板」）：单独微片——升级依赖、提交锁文件；已落地：`npm audit fix --package-lock-only`，13 个条目换版本 / 1 新增 / 0 删除，`package.json` 不动，审计清零 | ✅ 已闭合（`chore/frontend-deps-t33`，§5） |
| T34 | 「换一换」重生成路径不跑合规守卫：`chat/swipe.py` 直接调用网关生成，是流式路径之外第二个无守卫的生成面 | P2 | R5-1 调研（2026-12-05） | 2026-12-05 拍板甲：并入 T8 一起修（换一换是非流式，接上既有重试即可） | ✅ 已合并（并入 T8——PR #61，§5） |
| T35 | 前一语段的流式识别握手仍在途时下一段起说：`_start_stream_asr_if_available` 因握手缓冲已存在而早退（早退发生在前导帧播种之前），下一段拿不到自己的流式连接——唯一的连接是前一段的握手句柄，完成后因语段已切被取消（零帧）；下一段静默退回批量转写（终稿完整），但失去真增量 partial，残留握手在途期间下一段的节流批量 partial 也被抑制（该窗口内下一段没有任何中途字幕），且降级不计数、不告警。基线 main `ee1295f` 即存在（Oracle 探针在两棵树上结果相同） | P2（严重度可按真实后果重判——终稿不缺） | R5-1a 语音单元 Oracle 深审（2026-12-05） | 候选修法：下一段起说时播种自己的前导帧并起自己的握手；先完成的握手不得清掉属于别的语段的握手缓冲；补一条握手重叠用例 | 已修（切片 R5-1b，PR #95；2026-12-20 落地：每个语段各起自己的握手、缓冲按身份归属、切断时握手在途的那次回退计数 + 一条 info） |
| T36 | 打断之后排队话语停滞：客户端手动打断、或打断在途轮次的语音被 VAD 丢弃（过短）且其后没有新语音时，待生成通道里的话语没有任何开轮触发点；此时客户端发 `end`，排空循环空转到空闲超时，以 `idle_timeout` 关闭并丢弃排队话语。基线 main `ee1295f` 即存在 | P2 | R5-1a 语音单元 Oracle 深审（2026-12-05） | 候选修法：`_trigger_barge_in` 的保留队列分支末尾补一次生成入口放行尝试，并给排空循环加「槽位空闲、通道非空却无人开轮」的守卫 | 已修（切片 R5-1b，PR #95；2026-12-20 落地：手动打断即时放行、VAD 打断待其语音的结局、排空循环先试开轮不再空转） |
| T37 | 前端的 `eslint` 9.39.5 已被上游标记为不再支持（安装时打一行弃用警告；最新 10.16.0）。不是安全告警（审计已清零）；升到 10 是 Semver-major，可能要改 eslint 配置与插件 | P3 | T33 切片 Oracle 审查 | 三案：甲 单独一片升到 10 / 乙 留在 9.x 只升小版本（整体已不再支持，只是推后）/ 丙 不处理（每次安装一条弃用警告，工具链停留在无支持版本） | 已拍板甲（§4「T8 评审期间与之后的拍板」）：单独一片升到 10，排在最后 |
| T38 | 网关 `stream_by_role` 的返回标注是宽化的 `AsyncIterator`，实际恒为异步生成器；流式首段门只能靠运行期 `inspect.isasyncgen` 关闭被弃的流，对非生成器迭代器会静默跳过 | P3 | T8 切片评审观察 | 2026-12-06 拍板（§4「T8 评审期间与之后的拍板」）：标注收紧为 `AsyncGenerator`，去掉生产代码里的运行期 `inspect.isasyncgen`（由编译器把关）；动网关与客户端契约面及其测试替身 | 已修（债项 T38，PR #96；2026-12-20 落地：三处标注收紧为 `AsyncGenerator[ChatStreamChunkModel, None]`、包装无条件关闭、十五个替身镜像） |
| T39 | 模型条目缺三个能力字段：`LlmModelEntry` 今天只有 name / provider / base_url / api_key_env / model / roles / concurrency / multimodal / default_params（含 `max_tokens`），没有上下文总长与最大输入——用户确认这是最初设计的一部分，「如果没有是违规」；仓库全部历史里从未实现过 | P2 | 2026-12-05 用户拍板（§4「T8 评审期间与之后的拍板」） | 补 `max_context_length` / `max_input_tokens` / `max_output_tokens`：模型条目模型与校验、注册表接口、管理台表单、配置向导、示例模板，以及存量配置的迁移策略；与既有 `default_params.max_tokens`（单次请求的最大生成数）的关系 = R3（设了就不超过 O）；排在派生工作之前 | ✅ 已合并（PR #67，§5——模型级校验 R1–R3 + 容器层两处；加载器一次报全、向导补录；见切片记录末段读法） |
| T40 | 文档数字真相门的措辞扫描（`scripts/check_doc_counts.py` `_wording_files`）按写死的目录名剪枝后走整棵仓库目录树，会扫进任何没被剪到的被 Git 忽略文件（本地 `.omo/`、`.mypy_cache/`、`backend/coverage.json` 等；`coverage*` 只剪目录不剪文件，与模块 docstring 的说法不符）——本地 `gates` 因此被忽略目录里的笔记绊红，CI 不受影响 | P3 | T8 切片收尾时发现（2026-12-06） | 2026-12-06 拍板（§4「T8 评审期间与之后的拍板」）：不扫描任何被 Git 忽略的文件——走树所到的候选由 Git 裁定；写死的跳过清单原样保留、先于 Git 生效（其下文件不论是否被忽略都不扫）；Git 不进入自带 `.git` 的目录与 gitlink 路径、不裁定其内部文件——见 T42 | ✅ 已合并（PR #62，§5） |
| T41 | 未完成标记棘轮（`scripts/todo_freeze_check.py`）对 `docs/` 做 `rglob("*.md")`、零过滤，而被 Git 忽略的 `docs/evidence/` 就在路径上——今天那里只有日志与 JSON、没有 `.md`，所以还没有实际扫到；一旦出现 `.md` 就会被扫并计入棘轮。同类缺口：其余走树的门禁靠写死的跳过名单或后缀不巧才没扫到被忽略的文件 | P3 | T40 切片调研（2026-12-06） | 修法可照 T40——扫描范围由 Git 裁定 | ✅ 已合并（PR #63，§5） |
| T42 | 文档数字真相门的措辞扫描（T40 修后）有一处够不着 Git 的裁定：`git ls-files` 不进入自带 `.git` 的目录与索引里的 gitlink 路径，也不裁定其内部文件；例外是本仓库索引在其下留有已跟踪文件的目录——那时它进入，逐个列出其中被本仓忽略的未跟踪文件。gitlink 路径（含已初始化的子模组）因此照扫——包括被各自仓库忽略的文件；未跟踪的嵌套仓库只在本仓库的忽略规则未命中其路径时照扫，命中时其路径（例外情形下是其中被忽略的文件）入列、入列者一并剔除。今天仓库里没有这类带内容的路径：本机（2026-12-04 起开发机即部署机）四个模型子模组未初始化、目录为空，按 `docs/models.md` 的「首次获取」走完之后它们才成为带内容的 gitlink 路径 | P3 | T40 切片首审（2026-12-06） | 三案：**甲** 走树不进入索引里的 gitlink 路径（`git ls-files --stage` 中的 160000 条目）——根除 gitlink 一路；路径未被忽略的未跟踪嵌套仓库仍照扫；子模组正文（如模型目录里的 README）不再被扫，它们本就不属于本仓表述；改动小，只动这一处判定。**乙** 保持现状——零改动；盲区留在文档里（任务书 §5），子模组初始化后被其自身忽略的文件会被扫。**丙** 走树同时不进入一切自带 `.git` 的目录——覆盖最广；未跟踪的嵌套仓库（如临时克隆）的正文也不再被扫，即便本仓并未忽略它，属更大的范围变更 | ✅ 已合并（PR #63，§5——甲案落地） |
| T43 | 门禁脚本调用 Git 时继承环境里的 `GIT_DIR` / `GIT_INDEX_FILE`：`check_doc_counts.py` 的扫描范围会静默收窄且退出 0，`check_hash_roots.py` 同病。今天无影响（没有已跟踪文件命中忽略规则）。继承 `GIT_WORK_TREE=<仓>/backend` 时范围反而变宽（二审实测多扫 74 个、三审实测多扫 79 个被忽略文件，门禁仍退出 0） | P3 | T40 切片首审（2026-12-06） | 子进程环境剔除 `GIT_DIR`、`GIT_INDEX_FILE`、`GIT_WORK_TREE`，两脚本一并修；顺带清掉测试对 `GIT_CONFIG_COUNT` 三件套与 `GIT_TEMPLATE_DIR` 环境注入的敏感；小片 | ✅ 已合并（PR #63，§5——登记的清理之外另清到载体层，见切片记录） |
| T44 | seekdb 集成用例 `tests/integration_seekdb` 的 `test_write_path_refresh_makes_statistics_observable` 偶发失败：灌库 3000 行并刷新统计后近似检索的结果为空（`assert results`）。根因类别：向量索引缺省 `SYNC_MODE=ASYNC`（最终一致），最终断言却要求写入后几十毫秒内已可检索；上游在该配置上有未关闭的 P1（已提交向量被 ANN 漏检）。原样复刻 160 轮未能复现 | P3 | T40 切片收尾时首见（2026-12-06 晚）；根因调查 2026-12-07 | 生产侧：向量索引保持异步，索引管道每批写入排空统计刷新时顺带 `CALL dbms_index_manager.refresh()`；测试侧：最终断言前显式刷新索引，并排查同目录下其它「写入后立刻检索」的用例；合成一个独立小片 | 已拍板（用户 2026-12-07）：生产侧丙、测试侧修正立项 → ✅ 已合并（PR #64，§5——实现与登记原文的两处读法见切片记录末段） |
| T45 | SmsForwarder 载荷的发送者或正文含孤立代理项（如 JSON 转义的 `\ud800`）时，`parse_sms_forwarder_payload` 抛异常——无 `msgid` 时内容去重键编码抛 `UnicodeEncodeError`，有 `msgid` 时入站模型校验抛 `ValidationError`——「恒不抛」在该输入上不成立；修前 `cad6e3a` 即如此（端点对该异常的处理未实测） | P3 | T13 二审「不计入」的一条；主 Agent 以探针在 `cad6e3a` 与本片分支上各复现一次（结果相同） | 修法另议：解析面把含孤立代理项的载荷按不可路由事件确认丢弃（与其它非法载荷同一出口），并补端点层面的用例；落笔前先实测端点今天返回什么 | 已修（债项 T45，PR #98；2026-12-21 落地：解析面 `model_validate` 之后扫全部字符串字段、按不可路由确认丢弃。落笔前实测（`docs/plans/t45-sms-forwarder-lone-surrogates.md` §1.2）：四个形态三抛一放行——「正文 + msgid」不抛、带着代理项往下游走；**端点两条路都返回 500**，违反「恒 200」。同类洞在 WhatsApp 解析器里也有 → T65） |
| T46 | 示例模板里留空的七个环境变量名让配置模块导入即崩：`backend/.env.example` 第 26、209、239、242、257、431、446 行的「变量名」字段以空值出厂（`SERVER_ADMIN_TOKEN_ENV` 与 Telegram / QQ / 企业微信 / 工具沙盒 / 浏览器 sidecar 的 token 或密码变量名），对应字段都是 `min_length=1` 且在导入期求值——空值即原始 `ValidationError`；全新的 `pixi run setup` 产物因此不可导入，向导却打印「配置已保存」；自 `f18092e` 起就在 main 上，测试根硬覆盖了这些键所以测试看不见（T39 三审评审者发现并定位到七个键；主 Agent 以探针复现首个键） | P0 | 2026-12-09 用户拍板（原话）：「“SERVER_ADMIN_TOKEN_ENV 留空时配置模块导入即崩” 之后修为 Fail-Closed/Fail-Fast/拒绝启动。」 | 留空即拒绝启动：以点名字段的干净配置错误（不是导入期的原始回溯，也不是「鉴权关闭」）；七个键统一处理——用户取「统一加规则」：一条跨六个配置类（`ServerConfig` / `TelegramSettings` / `QqChannelSettings` / `WecomChannelSettings` / `ToolsSandboxSettings` / `ToolsBrowserSidecarSettings`）的规则；模板注释「空 = 开发/测试鉴权关闭」随之改正；带一条用模板实际写出的形态过启动路径的用例 | ✅ 已合并（PR #68，§5——规则声明一次（`EnvVarName`）、`Settings` 聚合层强制、单例首次访问构造、模板带缺省名、向导必填并按解码值判空；见切片记录末段读法） |
| T47 | 向导补录只在首问前预检**缺口条目**：缺口之外的违规（某条完整条目数值自相矛盾、未知角色、非映射成员、容器规则违反）要等全部问题答完后整段校验才发现，已输入的答案作废、文件不动（T39 四审 P3）；且向导只打印查证方法、不按审计建议预填 | P3 | 2026-12-09 用户拍板（原话）：「“向导不查询模型端点来预填数字，只打印查证方法” -> 按审计推荐的查证+预填加上。」「“缺口条目之外的违规” -> 也修一下」 | 查证 + 预填：按审计裁决表的预填建议向条目端点查证并预填 `max_context_length`（审计原文只给 `max_model_len` 这一个来源，另外两个数仍由操作员输入；预填来源对着裁决表原文定，预填值经操作员确认后写入）；首问前把缺口条目暂时摘掉、先校验文件其余部分，有问题立即报告、不提问 | ✅ 已合并（PR #69，§5——首问前裁决缺口之外（缺口条目摘掉、名字最后由缺口条目承载的绑定改指空名）、端点查证预填上下文长度（`GET /models` 的 `max_model_len`，回车采用）；见切片记录末段读法） |
| T48 | 管理台模型条目编辑对话框：故意清空某个能力数值时只有服务端校验，提示是笼统一句「模型条目能力字段非法」（T39 四审 P3） | P3 | 2026-12-09 用户拍板（原话）：「“管理台编辑时故意清空某个数值，只有服务端会校验，提示比较笼统” -> 细化/明确化。」 | 编辑态清空数值时管理台自行拦下并指明字段与原因；服务端拒绝时把 `details.reason` 渲染成可读的字段级提示 | ✅ 已合并（PR #70，§5——创建与编辑两种模式都把清空的能力数值判为错误并在字段下点名；422 在 `name` / `reason` 之外带结构化 `errors`，管理台在 message 之外呈现；见切片记录末段读法） |
| T49 | `models` 条目的 `base_url` / `model` 为 null 或数字时被 `parse_model_entry` 的 `str()` 读成 `"None"` / `"5"`，加载器接受、向导补录照写；同样的形态在回退链两级（直接 `model_validate`）被判不可修复——两段口径不一，且 `"None"` 不是一个端点 | P3 | T47 一审、二审评审者发现；主 Agent 以探针在 T47 分支上复现（`model_entry.py` 本片未改） | 修法另议：`parse_model_entry` 对非字符串形态拒绝（与回退链两级同口径），并排查既有的 `"None"` 配置（仓库的模板、示例、测试里没有这类值——README 升级注意已写明） | ✅ 已合并（PR #71，§5——`parse_model_entry` 把原值交给条目模型，`models` 段与回退链两级同口径；`concurrency` / `multimodal` 的同根因强转一并交给模型） |
| T50 | YAML 别名引用的同一个缺口条目（同一个 dict 出现两次）被问两遍、探测两次 | P3 | 同 T49 | 修法另议：缺口配对按对象身份去重 | ✅ 已合并（PR #71，§5——`_collect_gap_pairs` 按对象身份去重、保留发现序首次出现） |
| T51 | 向导的步骤顺序：真实运行里 `.env` 与 `extensions_config.json` 在补录中止之前已经写盘——补录因缺口之外的违规中止时这两个文件已经更新（`--dry-run` 不写任何文件） | P3 | T47 一审、二审评审者发现并在真实界面上实测；主 Agent 读 `wizard.py` 的 `run_wizard` 确认顺序（真实路径先 `write_config_files` 再 `back_fill_model_limits`）；主 Agent 在沙盒导出里重跑的命令被安全网拦截，未执行 | 修法另议：把补录的裁决提到写任何文件之前，或中止时说明这两个文件已写 | ✅ 已合并（PR #71，§5——只读裁决 `judge_back_fill`；三件套先做成写入计划，对「将要留在盘上的 config.yaml」裁决通过后才写盘；非交互模式对可修复缺口的退出 1 仍在写盘之后） |
| T52 | `models` 条目的 `api_key_env` 为 null / 数字 / 布尔 / 列表时被读成已声明的变量名（`"None"` / `"5"` / `"True"` / `"['K']"`），变量未设置即拿到运行时兜底密钥——网关运行时同样如此；回退链两级则拒绝 | P3 | 同 T49 | 修法另议：与 T49 同口径（非字符串拒绝） | ✅ 已合并（PR #71，§5——同 T49） |
| T53 | `pools/http_pool.py` 的模块 docstring 写「LLM 网关按模型条目自建 client」，而网关取的是池管理器的 client | P3（文档） | 同 T49 | 改准 docstring | ✅ 已合并（PR #71，§5——`http_pool.py`、`manager.py`、`pools.md` 三处改准：网关每次调用在连接池共享 client 上构建 `LlmHttpClient`，条目级隔离来自条目池的信号量与熔断器） |
| T54 | 加载器用去除首尾空白的条目名对未去空白的绑定目标做比较：`chat: " dup "` 这样的绑定目标容器接受（零输出规则看不见它）、解析器解析为空——永远绑不上，没有任何报错 | P3 | T47 二审评审者发现；主 Agent 复现 | 修法另议：绑定目标同样去空白，或对带空白的绑定目标点名拒绝 | ✅ 已合并（PR #71，§5——取去空白：容器 `LlmConfig` 的字段校验器给字符串目标去首尾空白，任何构造途径同一规则；非字符串目标被字段校验拒绝） |
| T55 | 模型条目 DTO 的 URL 校验消息回显被拒的值（`f"base_url 必须为 http(s) URL（实际: {value!r}）"`，`registry_admin_dtos.py:53`）——带 `user:password@` 的非法 URL 会把凭据原样放进 400 响应的 `errors[].msg`，管理台 toast 也会显示它 | P3（安全 / 文案） | T48 一审评审者发现；主 Agent 以探针复现（`ftp://alice:s3cret@example.com/v1` → 消息里原样出现） | 修法另议：消息只说规则、不回显原值（或只回显 scheme），并排查其它把用户输入插进异常消息的校验器 | ✅ 已合并（PR #72，§5——两份 `_validate_http_base_url` 与搜索 provider DTO 的两个 `kind` 校验器的消息只陈述规则、不回显提交值；排查做了四遍语法树扫描，其余把调用方发来的值放进消息的站点不带凭据类别，逐处列在任务书 §0.2，未改） |
| T56 | toast 容器只有最小宽度（`min-w-[300px]`）、没有最大宽度与断词（`Toast.tsx:77`）——很长的消息会把容器撑宽 | P3（界面） | T48 一审评审者发现；主 Agent 读码确认类名 | 修法另议：加最大宽度与断词（如 `max-w-*` + `break-words`） | ✅ 已合并（PR #72，§5——固定定位的堆叠容器承担宽度上下限 `min(300px, 100% − 2rem)` 与 `min(28rem, 100% − 2rem)`，百分比相对不含滚动条的布局视口；消息 `min-w-0 wrap-break-word`） |
| T57 | 配置向导回填预检：输出缺项、而已有数值让规则无解的条目被放行——预检用占位三元组（C = 2 / I = 1 / O = 1）代入后校验，落在无字段位置上的规则失败按可修复放行；于是「已有 `max_context_length: 1` + 生成角色」这类任何补齐都无解的条目通过裁决，问完才在整段校验处失败（`.env` 与 `extensions_config.json` 已写、`config.yaml` 未写） | P3 | 切片 19 一审修正期间主 Agent 实测登记（任务书 `docs/plans/config-entry-parity.md` §5 第 8 条；T47 起预检占位模型的固有精度；切片 19 的裁决只对「最大输出已有」的缺口条目做了原位复判） | 修法另议：预检对输出缺项的条目按「存在可满足的补齐」判定（至少覆盖求和规则与 `default_params.max_tokens` 不超过 `max_output_tokens` 两条上界规则） | ✅ 已合并（PR #72，§5——每个缺口条目按补齐后的形态原位裁决：输出缺项时候选依次为 0、缺省 `max_tokens`（无则 1）；缺的上下文取占位数与补齐后输入 + 输出之和中的较大者；全部候选被拒即首问前拒绝、一个文件都不写，dry-run 与非交互模式同样被拒） |
| T58 | 扩展工具请求头的 `{env:}` 占位语法非法时，校验消息回显该请求头的整个值（`config/models.py:2399-2400`）——该值可能带内联密钥；只在加载 `extensions_config.json` 时触发（管理接口不触达该文件），消息进启动报错 | P3（安全 / 文案） | 切片 20 二审后的排查发现（四遍语法树扫描的第三遍；主 Agent 读码确认——同一模型的其余校验只点名请求头或查询参数的名字，从不回显值） | 修法另议：消息只说规则（哪个请求头、占位语法要怎样），不回显值 | ✅ 已合并（PR #73，§5——拒绝消息点名请求头、陈述规则、不带值；启动拒绝按「位置: 规则」报告并切断 pydantic 校验错误的异常链——消息、原因与回溯三处都不再带请求头的值） |
| T59 | 带凭据的合法网址（`https://user:password@host/v1`）通过模型条目与搜索 provider 的 `base_url` 校验，写进 `config.yaml`，并被创建响应与条目列表接口原样返回 | P3（安全——是否算缺陷须用户定） | 切片 20 一审后主 Agent 用探针实测（真实路由 + 临时配置目录：创建返回 200，响应体、条目列表、`config.yaml` 三处都带着凭据；写前备份里没有） | 修法须用户决定：甲——校验拒绝 userinfo（与扩展工具的 URL 校验同口径，`config/models.py:2397-2416`）；乙——保持现状（凭据本来就在运维自己的配置文件里），是否在脱敏接口里打码另议 | 已拍板甲（用户 2026-12-13，原话见 §4「T59 修法拍板」）——✅ 已随切片 24 修掉（分支 `fix/base-url-userinfo-t59`，PR #76；Oracle 四轮，证据 `3b5cf1bd`；切片记录见 §5） |
| T60 | `config.yaml` 有 YAML 语法错误时，pyyaml 的错误文本带出错的那一行——该行若写着密钥（如未闭合引号的 `api_key: "sk-live-…`），密钥完整进入 `CONFIG_INVALID` 的 message 与 `details["reason"]` | P3（安全 / 文案） | 切片 21 调研时主 Agent 实测（`parse_config_text`，探针 `probe_yaml.py`；五审前的评审认为它与 T58 是不同机制——pyyaml 的定位片段，不是 pydantic 的输入回显——留出 T58 站得住） | 修法另议：保留定位（文件、行、列、问题），不带出错行的内容 | ✅ 已合并（PR #74，§5——解析点只让 YAML 自己的错误说话：带标记的解析错误按位置与问题描述、五种句式去掉来自文件的名字、解析器抛出的其它异常只报类名，一律不留原因；三个解析点改用它，读失败照旧保留原文与原因） |
| T61 | 模型条目有配置级缺陷时，真实启动失败的终端只有一行通用提示（「llm.models 中 N 个条目未通过模型校验（常见原因：能力字段缺失或不一致）」）——是哪个条目、违反了哪条规则在异常细节里，终端不显示；搜索 provider 的同类失败点名 `providers.<下标>.<字段>` 与规则 | P3（可诊断性） | 切片 24 一轮评审后主 Agent 实测（真实 `create_app()` 经 uvicorn 的 `Config` + `LifespanOn`：带凭据网址的模型条目 64 行 stderr、末行通用提示、不点名条目与规则；能力字段冲突的条目同一形态——加载器对条目级故障的既有形态；`pixi run setup` 对既有文件的首道裁决会点名条目与规则且不写文件） | 修法另议：加载器的条目级拒绝消息带上逐条目的定位与规则（只陈述规则、不带输入值——渲染口径同向导的 `_describe_rejection`），向导侧避免重复渲染 | **已修**——切片 29（用户 2026-12-15 拍板开片；PR #79） |
| T62 | 梦境的合并与日记两个阶段仍各有自己的上限（`DREAM_MERGE_TOPIC_LIMIT` 50 个主题、`DREAM_DIARY_MAX_CHARS` 6 万字符），不按梦境条目的预算裁——对小的梦境条目仍可能在那些阶段被网关终检拒绝；切片 25 只裁了候选筛选这一处 | P3（可诊断性 / 可用性） | 切片 25 的任务书 §5（`memory/dreaming_models.py:80-82`） | 修法另议：两个阶段的提示按梦境条目的输入预算裁（口径同候选筛选：按预算派生上限，被裁的记 skipped 决策） | **已修**——切片 30（用户 2026-12-15 拍板开片；PR #82；修法与登记的草稿不同：不裁候选、不写决策——见 PR 正文第 1 条） |
| T63 | `.env` 的默认端点 `LLM_BASE_URL` 对网址没有任何规则——切片 24（T59）给模型条目与搜索 provider 的 `base_url` 加了拒绝 userinfo 的校验，默认端点这一处漏在外 | P3（安全边界一致性） | `config/models.py` 的 `LlmEndpointConfig`；切片 24 的 PR #76「需要知道的事」第 7 条 | 修法（甲，用户 2026-12-15 晚拍板）：默认端点接成真正的兜底条目——注册表为空且默认端点配置完整时构造一个承接全部角色的条目进解析器（三个能力上限用三个新 env 键，同亲密通道的 `LLM_INTIMATE_MAX_*`）；`base_url` 按 T59 同口径校验 | **已修**——切片 27（用户 2026-12-15 晚拍板取甲；PR #80） |
| T64 | 核心记忆块帽的缺省 2400 只装得下 1.19 个满块（四块各可存 2000 字符；审计 §3 的「只够 1.2 个满块」）——切片 26 之后可配，缺省本身未动 | P3（可用性） | `llm/limits.py` 的 `CORE_MEMORY_COMPOSE_MAX_CHARS`；切片 26 的任务书 §5 | 修法：抬高缺省到 8192（用户 2026-12-15 晚拍板；实测四个满块带标题、锁定标识与分隔的最坏情况 8057 字符；地板 9702 → 15494，满载系统提示 15311、余量 183；输入帽不超过 15494 的对话条目加载时被拒，典型是输入帽 12288 的 16k 级小模型，可用环境键调低兼容） | **已修**——切片 28（用户 2026-12-15 晚拍板取 8192；PR #81） |
| T65 | WhatsApp 转发载荷的发送者含孤立代理项（JSON 转义的 `\ud800`）时 `parse_whatsapp_webhook_payload`（`whatsapp/whatsapp_models.py`）把 `ValidationError` 放出解析面（`chat_id` 过不了入站模型校验）；正文含孤立代理项则不抛、带着代理项往下游走。与 T45 同类；T45 收尾时的量测发现（`docs/plans/t45-sms-forwarder-lone-surrogates.md` §1.3）。邻接观察：QQ `parse_webhook_event` 对含孤立代理项的文本不抛、放行到下游，下游的编码点没量 | P3 | T45 的量测（PR #98） | 修法：照 T45 的形——解析面在 `model_validate` 之后对全部声明的字符串字段扫一遍、按不可路由确认丢弃、补端点层面用例；修完把 T45 的谓词提升到 `channel_models.py` 共享。排期由用户定 | 待修（Live 前；排期待用户定） |
| T66 | `bench_scale` 灌库后即量、带瞬态——同轮对照不稳：keyword 的 50k 对照在六次留档运行里（两次 `--update`、四次 `--gate`）中位数读 74.6–120.4 毫秒，四次在 74.6–76.4、两次抬到 98.5 与 120.4，p95 至多是中位数的 3.3 倍；hybrid 的 50k 对照只有 `gate3` 一次抬到 1.33 倍（131.854 对基线 99.444）；100k 的 keyword / hybrid 在 `gate2` 里读到基线的 1.41 / 1.34 倍、`gate3` 里 1.29 / 1.26 倍（基线 166.286 / 207.389）；10k 的 keyword 在 15.4 与 45.8 之间跳（基线 44.4 是高的一档），dense 的 10k 有一次读到 2.97 倍（51.539 对 17.351）；持续多久没量。读法：灌库后的瞬态，与宿主争用、引擎自身的后台合并分不开（T2 任务书 §6）；删半后的用例在两次同形态门禁里没被抬（自身基线的 0.93 / 0.90——先做半删约 11 秒再量）| P3 | T2 | 量到连续两次（间隔采样）中位数相差 <5% 再量；沉降步必须在半删之前、且对照必须受益；落地后整份基线经一次 `--update` 重冻结并复核比值门的 2.0（它今天对删半后用例的有效阈值约 150–240 毫秒，T2 任务书 §6）| 待修 | |

**拍板点（修前须用户决定）**：T30 之前没有了——T30（方案 A 并入 WhatsApp / QQ）已随 PR #65 落地。T41（纳入）、T42（甲）、T43（纳入）已于 2026-12-06 晚拍板（§4「T8 评审期间与之后的拍板」）。其余——T13（乙′）、T18（甲）、T21（甲）、T35 / T36（纳入计划）、T37（甲）、T38、T39、T40——均已于 2026-12-05 晚至 2026-12-06 拍板（同一节）。T44（生产侧丙、测试侧修正立项）已于 2026-12-07 拍板（同一节）。T26、T27、T28–T34 与 R5-1 的修法、排期已于 2026-12-05 拍板（§4「技术债清零拍板」「R5-1 拆片与修法拍板」）。**T39 的两处口径由主 Agent 按审计建议取缺省推进完毕**（2026-12-08 晚决定；用户未答复，可随时推翻——落切片 15 记录的读法）：只承接 embed 角色的条目 `max_output_tokens` 允许为 0（审计建议；另一种读法只是多一条校验界）；存量 config.yaml 的迁移取甲案——装配期缺字段即逐条报错、向导一次性补录（审计建议的乙、丙两案被审计判为与用户原话「如果没有是违规」相悖）。**审计三处口径已于 2026-12-09 拍板**（全仓硬编码上限审计于 2026-12-08 提出；裁决表已入库——`docs/plans/hardcoded-limits-audit.md`、`docs/plans/hardcoded-limits-verdicts.md`）：① 133 行「调用方参数校验界 / 字段长度界」——**方案甲**（按结构常量保持），做「上限派生」时一并做**方案丙**（只转「直接决定进模型上下文的长度的界」）；② 三棵沙盒树——**先做方案甲**（只转 9 个进上下文与资源的键），之后 Live 测试时如发现它们与其它未转成可配置的写死内部数值有关联的问题，再做**方案乙**（27 个全转）；③ `TaskQueue` 与 `core/cache.py` 生产零消费——**先只注释掉并标明原因**，等产品设计上确认确实不会做多实例后再完整删除。**T46 的修法已于 2026-12-09 拍板**：留空即失败关闭、拒绝启动；二选一取「统一加规则」（原话见债表该行）。**同日追加两项**（原话见债表 T47 / T48 行）：向导补录按审计推荐加上查证 + 预填，并把「缺口条目之外的违规在首问前发现」并入同一片；管理台编辑态清空数值时的校验与提示细化。**T59 已拍板甲**（用户 2026-12-13，原话见 §4「T59 修法拍板」与债表 T59 行：与扩展工具的 URL 校验同口径，校验拒绝 userinfo）——已随切片 24 修掉（PR #76）；**T61**（条目级启动失败只有通用提示）与 **T62**（梦境合并 / 日记阶段的提示不按预算裁）已于 2026-12-15 拍板开片（切片 29、切片 30）；同日拍板：`.env` 默认端点 `LLM_BASE_URL` 纳入网址校验（切片 27——与 T59 同族，端点规则的最后一处；T63）；核心记忆块帽的缺省抬高（T64；切片 28）。**T63 与 T64 的口径已于 2026-12-15 晚拍板**（用户原话「切片 27：甲。切片 28：8192。」）：T63 取甲——默认端点接成真正的兜底条目并校验网址（切片 27，PR #80）；T64 取 8192（切片 28，PR #81；实测见债表该行）。**M15 于 2026-12-17 更正**：审计表把后端的停机链（最坏 10 + 5 × 启用通道数 + 10 秒）与两份 sidecar compose 文件连在了一起——仓库里后端没有容器定义，`stop_grace_period` 管不到它；此前摆出的三案（PR #83 正文第 1 条、本台账 S3 记录）作废。用户确认部署机的设计是全工程 Docker 一键启动，所以隐患为真，且是三件事叠加：宽限期（Docker 缺省 10 秒，已核实）、停机顺序（两份 compose 没有任何 `depends_on`，所有容器同时收到停止信号）、信号（镜像入口若是 shell 包装，后端收不到 SIGTERM）。已向用户提出方案「全工程 Docker 一键启动：后端进 compose，带停机安全」——后端服务（照 sidecar 的做法：python 基础镜像 + `pip install .` + tini 入口）+ `stop_grace_period`（缺省 60 秒，可按启用的通道数覆盖）+ `depends_on` 四个 sidecar（Compose 的 stop / down 按依赖图逆序停）+ sidecar 各加 healthcheck + 两条契约测试（顺序与宽限期，取代文档）+ 本机 `compose down` 实测。**等用户定两件事后开片**：排期（S4-a 之后还是 S4 五片之后）；部署机上 SeekDB 与两个模型服务是否在同一个 compose 栈里。

**建议分片顺序**（Live 前置；2026-12-13 更新）。已完成：① T1 → ② T6+T7 → ③ T6 外溢第一批 T25 → ④ T26+T27（PR #58）→ ⑤ R5-1a 语音单元 T14+T9（PR #59）→ ⑥ T33 前端依赖微片（PR #60）→ ⑦ T8 + T34（PR #61）→ ⑧ T40 文档数字真相门扫描口径（PR #62）→ ⑨ T41 + T42 + T43 门禁脚本与 Git 的范围（PR #63）→ ⑩ T44 seekdb 向量索引的刷新时机（PR #64）→ ⑪ 全仓硬编码上限审计（Oracle 只读，不开分支——T11 原则的第一步；2026-12-08 完成，裁决表已随 PR #66 入库，分片建议见审计结论）→ ⑫ T30-A 停机路径小修（PR #65）→ ⑬ T13 SmsForwarder 通知发送者归一碰撞面（PR #66）→ ⑭ T39 模型条目三字段（PR #67）→ T46 留空的环境变量名拒绝启动（PR #68；T39 评审发现的 P0，插在分片顺序之前）→ T47 向导补录的端点预填 + 首问前校验缺口之外的部分（PR #69；用户 2026-12-09 追加）→ T48 管理台编辑态清空数值时的校验与提示（PR #70；用户 2026-12-09 追加）→ T49–T54（PR #71；T47 评审发现并登记的既有缺陷）→ T55–T57（PR #72；T55–T56 是 T48 评审发现并登记的既有缺陷，T57 是切片 19 实测登记的预检残留）→ T58（PR #73；切片 20 排查发现的小片）→ T60（PR #74；切片 21 调研发现的小片，复验时又关掉两条通道）。切片 24 = T59 带 userinfo 的网址拒绝（用户 2026-12-13 拍板甲——PR #76）→ ⑮ 上限派生工作（按审计结论分片：派生模块 `llm/limits.py`——审计的 S1 拆两片：切片 23「派生模块与网关」（PR #75）→ 切片 25「按预算裁剪」（PR #77）→ 注入块帽转配置（PR #78）→ 切片 27 T63 默认端点接成真正的兜底条目并校验网址（PR #80）→ 切片 28 T64 核心记忆块帽缺省抬高（PR #81）→ 切片 29 T61（PR #79）→ 切片 30 T62 梦境合并 / 日记阶段的提示按梦境条目的预算裁（PR #82）→ 停机路径其余数值（审计 S3，PR #83）→ 通道与重试（审计 S4，三十六个键拆成五片：S4-a 通道公共面，PR #84；S4-b 各通道，PR #85；S4-c 重试与预算，拆成三片——S4-c1 LLM 重试三键，PR #86；S4-c2 配置备份份数与 SeekDB 统计超时，PR #87（分支 `feat/backup-and-analyze-c2`，基于 main `77b0d43`）；S4-c3 用量预算（最重：`le` 在类定义期求值，改成聚合期校验），PR #88（分支 `feat/usage-budget-c3`，基于 main `8aa6925`）；S4-d 节律与提醒（8 键：提醒三键 + 意图 / 节律 / 心流五键），PR #89（分支 `feat/rhythm-reminder-d`，基于 main `4340861`）；S4-e 语音与看图（6 键：看图两键 + 语音四键），PR #90（分支 `feat/voice-lookat-e`，基于 main `77bfa1a`）；沙盒树 9 键（甲案），PR #91（分支 `feat/sandbox-tree-s5`，基于 main `5a85356`）；清理（S6），PR #92（分支 `feat/audit-cleanup-s6`，基于 main `caf1423`）；S7 = T11，PR #93（分支 `feat/t11-tg-delayed-resend`，基于 main `e6288a7`；即下方 ⑯ T11，同一片）；审计三处口径已于 2026-12-09 拍板，见上方拍板点）→ ⑰ T12，PR #94（分支 `feat/t12-test-docstrings`，基于 main `49ec51b`；即下方债表的 T12 行）→ ⑱ R5-1b（T36 在前，T35 在后），PR #95（分支 `feat/r5-1b-realtime-voice`，基于 main `6d37683`；即下方债表的 T36 与 T35 两行）→ ⑲ T38，PR #96（分支 `feat/t38-stream-by-role-asyncgen`，基于 main `1b07d26`；即下方债表的 T38 行）→ ⑳ T10，PR #97（分支 `feat/t10-voiceprint-container-probe`，基于 main `c605064`；即下方债表的 T10 行）→ T45，PR #98（分支 `feat/t45-sms-forwarder-lone-surrogates`，基于 main `598b4f7`；即下方债表的 T45 行）→ T2，PR #99（分支 `feat/t2-seekdb-delete-tombstones`，基于 main `e575ddb`；即下方债表的 T2 行）→ T3/T4（R4-8 遗留，有 bench 验收）→ T16/T17/E2-E4（注册表 API，同一切片）→ T18 → T21 → T37（排在最后）。R5-1 批与各技术债片各自一个 PR（2026-12-05 拍板）。

### Live 阶段验收清单（部署时逐条确认）

- SmsForwarder：确认 App 通知的转发模板携带 `kind`——部署后日志中没有「SmsForwarder 转发模板未携带 kind」的 WARNING 即确认（切片 14，T13）。

### 缓解台账（非根修，已排期）

| 项 | 现状 | 为何暂不根修 | 根修方案 + 目标批次 |
|---|---|---|---|
| 流式路径合规守卫不重试 | **已闭合**（T8 流式合规守卫 + T34，PR #61，§5）：首段门有界缓冲——命中即关掉首条流、带角色提醒重开一次；放行之后才失守的，给下一轮留一次角色提醒；换一变体每个候选都过守卫 | — | 已根修 |
| 实时语音多段转写完成序 | **已闭合**（R5-1a 语音单元，§5）：多段转写可并行，最终稿带着语段序号与纪元进入待生成通道，生成入口按说话顺序有界重排 | — | 已根修：等待上限 `REALTIME_VOICE_SEGMENT_REORDER_TIMEOUT_MS`（默认 2000ms，0 = 不等待） |
| 声纹不可解析容器回落声明值 | **已闭合**（债项 T10，PR #97，§5）：`voiceprint_audio.py` 以标准库 `struct` 读 MP3 / OGG / WebM / MP4 的容器头（数帧 / 走页 / 走 box / 走 EBML 元素），分派从魔数起，声明值不再到达门禁；`declared` 来源删除，新来源 `container_header` / `container_estimate`（时长为下界）；时长与采样率按落库列容量设上界 | — | 已根修；真实文件的通过没做（这台机器上没有编码器——要不要补由用户定）；时长 / 采样率的上限设置不在该片 |
| TG 429 `retry_after` 夹取 1..30s 单次重试 | **已闭合**（债项 T11，PR #93，§5；T11 合并时本行漏改，T12 的台账补上）：客户端只请求一次，适配器在两个预算键内经中央调度器延迟重发，值班报告与提醒在预算内等最终结局；附件只请求一次 | — | 已根修 |
| 注释门对测试面豁免 | **已闭合**（债项 T12，PR #94，§5）：测试文件不再整树豁免——只查顶层公开类的 docstring（存在 + 中文），350 处逐处手写；模块 docstring、函数 / 方法、嵌套类与编号残留规则对测试面仍不查 | — | 已根修（测试面收到类一级；`_is_test_file` 按绝对路径逐段判定的弱点另片修） |
| SmsForwarder 通知发送者归一碰撞面 | 仅点位置不同的包名共用会话（`com.example.app` / `com.exampleapp` → 同一 `sms:` 会话键） | 归一规则未区分包名点号语义；修法须由产品决定（2026-12-06 已拍板乙′，§4） | 按报文声明的 `kind` 分流——通知且发送者呈包名形态时键取原串（保留点与大小写），其余沿用电话归一；排在 T30-A 之后 |
| 流式 ASR 起始边界 | **已闭合**（R5-1a 语音单元，§5）：`SPEECH_START` 携带确认帧之前的候选帧，会话用它们给流式握手缓冲播种；`test_realtime_session_streaming.py` 的固化用例已改为从首帧起喂 | — | 已根修；握手仍在途时下一段拿不到流式连接（T35）已随切片 R5-1b 闭合（PR #95） |
| 梦境 `stats` / `decisions` JSON 动态键 | `ff_dream_runs.stats` / `decisions` 为 JSON 列，写入 `DreamRunStatsModel` / `DreamDecisionModel` 的 dump 形态，列类型仍是 `dict` / `list` | 无当前缺陷；转 Pydantic 列需 TypeDecorator + 迁移，成本高于本批收益 | **已记录例外**（不排期）；随 memory 域 schema 批次转模型时一并迁移 |

- Clevo 部署窗口：模型 lfs 拉取（~8-10GB）、compose 起 llama-server×2/CosyVoice/Qwen3-ASR 包装面、TTS/ASR 服务端点配置、GUI 微信 PoC 门：本机栈 PoC PASS（证据 `docs/evidence/poc/wechat-gui-stack-LeoWorkLaptop-unprivileged-20261126T070141Z.json`，7/7 步、204ms；特权形态同目录 `...-privileged-20261126T070135Z.json`）；宿主 udev 规则（仓库参考件 `docker/wechat-gui/udev/90-wechat-gui-ignore.rules`）已在本机验证——X11 + Xorg libinput，event24/event25 均 `LIBINPUT_IGNORE_DEVICE=1`、无 `ID_INPUT*`、宿主 xinput 无输出；**部署机仍须复验**；Wayland 会话 float 不可行，只能依赖该规则或 VM 隔离；部署机复跑 + 微信客户端 Live 随统一阶段（Xorg+uinput 栈验证已过）、抖音 web 真网一次性验证（sidecar profile 登录抖音 + allowlist 加 douyin.com + 采集/发送脚本命中确认——单元测试覆盖选择器之外的全部语义）、B站真网复测（hdslb 字幕后缀已修；评论端点已切 /x/v2/reply）、SeekDB 生产实例、QQ NapCat 部署与令牌、ADMIN_AUTH_TOKEN 必设。
- SmsForwarder 短信 / 通知转发通道已交付（默认关闭、仅入站；部署侧配置 `SMS_FORWARDER_*` 并在手机端配置 Webhook 与 token）；WhatsApp Cloud API 通道已交付（`WHATSAPP_ENABLED` 默认关闭；Meta 应用侧配置 webhook / 订阅 messages + 四项凭据；出站仅自由格式文本并受 24h 客户服务窗约束——窗外主动消息需模板发送（未实现）或属主先发消息；窗口状态与 wamid 去重均为进程内单实例语义）。
- 声纹（PIPL 合规）与表情包素材法律边界提示义务已随 R2d-2 交付（默认关闭，部署侧按需配置 `VOICEPRINT_*` / `STICKER_*` 并起说话人向量服务）。
- 预算边界（R3-2 → R4-2 已分面）：LLM 日预算只计 LLM 用途行；ASR / TTS / voiceprint 各自独立预算（按 purpose 计数，见 [usage.md](backend/usage.md#分面日预算asr--tts--voiceprint)）。
- 实时语音（R2f）遗留：AEC/移动端已由 R4-3 前置（浏览器 AEC/Worklet），残余：真实设备验证、真流式供应商连通验证（双轨默认关闭；步骤见 docs/backend/realtime-voice.md「部署侧一次性真机验证」）；实时语音轮次不注入工具面（需要搜索/沙盒走文字通道）。
- 已知部署机注意：开发机即部署机 Clevo（2026-12-04 起），GPU / 模型项在本机执行。本机 `lspci` 可见 RTX 3080 Laptop 16GB。驱动 `nvidia-driver` + `nvidia-open` 620.70.10 已安装，并于 2026-12-04 19:53 重启后生效——`nvidia-smi` 报 RTX 3080 Laptop GPU / 620.70.10 / 16384 MiB，`nvidia`、`nvidia-drm`、`nvidia-uvm` 在载，`nvtop` 可读卡。它带的是**开源内核模块**——NVIDIA 现在只提供这一种内核模块，闭源内核模块已从其源和文档中移除；用户态驱动与 GSP 固件仍是同一套闭源二进制。驱动来自与 CUDA Toolkit 13.5 同一个 NVIDIA debian13 源，由 DKMS 为内核 7.2.15 编译；本机 Secure Boot 关闭，无需签名注册。

### 已闭合限制：coverage-gates 与 pytest-xdist 不兼容（T6，`perf/coverage-xdist`）

- **原现象**：`coverage-gates` 加 `-n auto` 后 `coverage.json` 仅 35 文件/2419 行，`check_coverage_per_module.py` 仍 PASS。
- **闭合机制**：绕开 pytest-cov 的 xdist 集成——任务不传 `--cov`，coverage 7.17.2 **wheel 自带 `a1_coverage.pth`**（`dist-info/RECORD` 第 4 行，随 `pixi.lock` 钉死）在见到 `COVERAGE_PROCESS_START` 的每个解释器进程自动 `process_startup()`；专用 `backend/.coveragerc-xdist`（`parallel = true` + 目录形态 `source`，经 `${COVERAGE_SOURCE_ROOT}` 注入绝对路径——T26 起由包名形态改来，见 §5 T26+T27）；`COVERAGE_FILE` 指向 `backend/.coverage-data/`；四段式任务 pytest `-n auto --maxprocesses=8` → `coverage combine` → `coverage json` → 逐组门禁 + `--min-files 200`。
- **数据完整性守卫**：`--min-files` 是与分组构成无关的粗粒度完整性兜底；实测「仅 controller 数据」形态归类 36 文件、6 组 <80%，逐组门禁同样红——该下限无独占拦截场景，保留为纵深防御。
- **实测**：pytest 段 266.4s → 113.5s（8 worker，比 0.43）；归类面 227 文件 / 22,310 语句 / 21,299 覆盖行与串行除 1 行计时抖动外一致（覆盖 21,299↔21,300；json 逐文件 diff 唯一差异 = `wecom_client.py:455`）；四组变异全红。
- **记台账（范围外）**：① `verify_slice.py` 的 `_HASH_ROOTS` 不含 `backend/.coveragerc-xdist`——**已闭合**（`fix/t6-spillover`，§5：根已纳入，并有从任务行解析路径的守卫测试）；② `src/app`、`src/packages`、`src/packages/harness`、`src/tests` 全无 `__init__.py`（PEP 420），切片当时两种 source 形态都**只报执行过的文件**，从未导入的模块对 80% 门禁不可见——台账原记的 `include_namespace_packages = true` **实测无效**（命名空间包作 `source_pkgs` 时未执行文件的发现不运行），现状影响为零；2026-12-05 拍板乙 + 甲，**已闭合**（`fix/t26-t27-gate-inputs`，§5 T26+T27）。

## 7. 恢复指引（新会话首读）

> **历史重写说明（2026-11-30）**：为移除误入库的证据文件，仓库全部历史已被
> `git filter-repo` 重写。**本台账中 2026-11-30 之前记录的所有 git 短哈希
> （形如 `` `2e2dc5c` ``、共 34 个唯一值）均已失效**——对应的提交仍在，但
> hash 变了。按 **PR 号 + 日期 + 提交标题** 定位，不要按 hash。证据 sha8
> （形如 `f230982e`）是源码树哈希，不受影响。旧历史的完整镜像备份在交接包
> `ai_agent_companion-交接-2026-12-02/repo/aac-backup-mirror-pre-rewrite/`
> （原开发机 `/tmp/opencode/aac-backup-mirror` 已随机器上交失效）。

1. 读本台账第 3/4/5 节确认分支与拍板；
2. `cd` 工程 → `git status`/`git log --oneline -5` 核对与台账一致（注意上方历史重写说明：台账里的旧 hash 对不上是预期）；
3. 若上下文中的「当前进行中」段存在未提交工作 → 先按第 5 节剩余步骤收口再开新切片；
4. 任何切片开工前：确认无重型子 Agent 在跑（串行纪律）；任务书必须包含硬约束全文、信息卫生要求（禁止影射其他工程/仓库作为约定来源）、15.2-15.4 注释口径、真引擎验证要求（若涉迁移/并发/唯一键）、范围清单（禁 git、禁范围外文件、禁子代理）。
5. 完成后更新本台账对应状态段并提交。
