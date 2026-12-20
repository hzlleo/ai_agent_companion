# 债项 T10：声纹不可解析容器回落声明值——任务书

**状态。** 已写出，未实现。修前实测于 `1ef1148`（`/tmp/opencode/t10-probe/probe_pre.log`），钉点由一次调研取齐（`.omo/handoff/t10/inquiry.md`，报告从第 82 行起），设计由一次架构咨询定下（`.omo/handoff/t10/design.md`，报告在其第一行起、共 102 行），本书引用的每一行在入册前由核对脚本对树核过。

**一片一句话。** 债项 T10（R5-2；债表行 `docs/LEDGER.md:5025`、缓解表行 `docs/LEDGER.md:5095`、审计记录 P2-9 `docs/LEDGER.md:2345`）：零依赖的声纹音频探测面对 MP3 / OGG / WebM / MP4 不解析、时长与采样率沿用上传方的声明值——声明值能过一个真实的短文件的门禁。修法：容器头探测（纯 `struct` 手写，与 WAV 路径同形），声明值不再到达门禁。

## 1. 修前实测（`1ef1148`）

**1.1 探测面。** `probe_audio`（`backend/src/packages/harness/voice/voiceprint_audio.py:132` 起）三条路：RIFF 魔数走 WAV 头解析（`:156-157`；`_probe_wav_header` `:48` 起，手写的块走读；`source=wav_header`）；WAV 系 MIME 而无 RIFF 走裸 PCM（`:158-159`；`_probe_raw_pcm` `:105` 起，按声明采样率换算；`source=raw_pcm`）；**其余一律把声明的时长 / 采样率原样透传**（`:160-165`；`channels=1`、`source=declared`）。模块文档串把这个边界写成锁定的设计（`:3`、`:12`），又写着实测优先于声明（`:15`）；函数的文档串首行（`:139`）与它的 Raises（`:151`）也带着这个边界。来源枚举 `VoiceprintAudioProbeSource`（`backend/src/packages/harness/voice/voiceprint_models.py:357` 起）三个值 `wav_header` / `raw_pcm` / `declared`（`:362`）；探测模型 `:379` 起；上传模型的三个声明字段 `:255`、`:258`；MIME 白名单 `:75` 起（WAV 三种 + MP3 两种 + OGG / WebM / MP4 / M4A）。仓库里没有任何代码或依赖解析这四种容器（`backend/pyproject.toml:177` 的「不新增依赖」锁），没有真实音频夹具。

**1.2 唯一的生产调用方。** `VoiceprintService._validate_sample`（`backend/src/packages/harness/voice/voiceprint_service.py:692` 起）：MIME 白名单（`:721-722`）→ base64 → 字节上限 → `probe_audio`（`:753` 起，把声明值传进去 `:756`；`ValueError` → `PAYLOAD_INVALID` `:759`）→ **两道门禁吃探测值**：时长低于下限 `AUDIO_TOO_SHORT`（`:766`）、采样率低于下限 `SAMPLE_RATE_TOO_LOW`（`:773`）→ 落库时长与采样率（`:367` 起）。`VoiceprintSettings` 只有最小值（`voiceprint_models.py:166`、`:172`）没有上限——**所以声明值能让一个真实的短文件 / 低采样率文件过门禁**。ORM 行没有 `source` 列（`backend/src/packages/harness/voice/voiceprint_orm.py:65` 是时长列）；**生产代码里没有任何地方读 `probe.source`**（主 Agent 独立确认）。注册与校验两条路都经它（`voiceprint_service.py:445` 是校验的调用）。

**1.3 既有的用例。** `backend/src/tests/unit/test_voiceprint_audio.py` 七条；唯一的容器用例 `test_probe_non_wav_container_falls_back_to_declared`（`:62` 起）喂的是 `b"ID3-not-really-parsed"`（`:65`）——不是一个合法的 MP3；没有 OGG / WebM / MP4 的用例。WAV 的构造器 `_wav_bytes` 在 `backend/src/tests/unit/test_voiceprint_service.py:44` 起；服务层三条声明谎用例（`:511` 起等三条）钉着实测头赢过声明——只对 WAV：实测头赢过声明。API 用例只上传 `audio/wav`。

**修前探针**（`/tmp/opencode/t10-probe/probe_pre.py`，从 `backend/` 以 `pixi run python` 跑；`--fixed` 即修后读法）：用代码构造四个极小的容器头——MP3（ID3v2 + 三个 MPEG-1 Layer III 帧，128 kbps / 44100 赫兹）、OGG（BOS 页带 Vorbis 识别头 1 声道 / 44100 赫兹 + EOS 页 granule = 441 采样）、WebM（首版的构造器写错了——EBML 大小没带 vint 标志位、没有 Tracks 元素，不是一个合法的 WebM；修前读数不受影响：容器 MIME 下对任何字节都回落；交付时改正，修后读法用改正后的构造器——带 DocType webm、Info 的 TimestampScale 与 Duration 10 毫秒、Tracks / Audio 的 SamplingFrequency 44100 赫兹）、MP4（ftyp M4A、moov/mvhd、trak/mdia/mdhd 时长 441 采样、stsd/mp4a 44100 赫兹）——各声明 5000 毫秒 / 44100 赫兹。四条检查全中（`RESULT PASS | reading the defect`）：**四个容器都返回 `source='declared'`、`duration_ms=5000`、过 1500 毫秒的注册门禁**，而每个头里写着约十毫秒。

**1.4 陈述这些的文档。** 模块文档串（`voiceprint_audio.py:1`、`:3`、`:12`）；`voiceprint_models.py:245`、`:247`（上传模型的说明）、`:368`（枚举的来源语义）、`:375`（声道的说明）；`voiceprint_service.py:26`、`:707`；`docs/backend/voice.md:35`（模块行）、`:315`（数据模型行）、`:329`、`:337`（校验链）、`:409`（嵌入供应商的契约——只有 `file` 进、只有 `embedding` 出）、`:455`（用例清单）。

## 2. 设计（架构咨询定下；每条附理由）

**2.1 头探测是唯一的根修。** 上传是一个 JSON DTO——base64 音频加三个声明字段；唯一的外部方是嵌入供应商，它在门禁**之后**才被调用、契约里只有 `file` 进 `embedding` 出（`docs/backend/voice.md:409`）——时长与采样率从不回来。「供应商元数据字段」在这里没有所指：只能是又一个声明值，正是今天的洞。锁照旧：只用标准库 `struct`（`voiceprint_audio.py:21` 已在用）。

**2.2 四种容器各探到什么。** 全在 `voiceprint_audio.py` 里；「精确」= 从结构读出，「下界」= 可证不超过真值。咨询声明：这一节的格式事实来自它的记忆、本会话没读规范——所以 §2.6 的真实文件通过是必做。
- **MP3**：采样率从帧头精确读出（MPEG 1：44100 / 48000 / 32000；MPEG 2：22050 / 24000 / 16000；MPEG 2.5：11025 / 12000 / 8000）。时长**数帧**：MPEG 1 每帧 1152 采样、MPEG 2 / 2.5 每帧 576；Layer III 的帧长 `144 × 比特率 // 采样率 + 填充`（MPEG 1）或 `72 × 比特率 // 采样率 + 填充`。不读 Xing / VBRI、不按大小乘比特率估——估会在早期帧的比特率低于均值时高估（短文件过门）；Xing 只在上界之外省点功夫。±1 帧：Xing / Info 帧是一个合法的静音帧、会被数进去（44.1 kHz 下 26 毫秒）。一帧只在 pos + 帧长处是合法且同版本 / 层 / 采样率的帧头、或恰是扫描终点时被接受——这是杀掉载荷内假同步的东西；版本 / 层 / 采样率从第一个被接受的帧锁定；出现采样率不同的合法帧头 → 抛。非法帧头：比特率索引 0（自由格式）或 15、版本 01、层 00、采样率索引 3。ID3v2 跳 `10 + syncsafe 大小`（页脚标志 0x10 置位时再 +10），最多连续四个——O(1)，几兆的标签从不被扫；ID3v1（`audio[-128:-125] == b"TAG"`）让扫描提前 128 字节结束。上界 `MP3_MAX_SCAN_FRAMES = 20_000`（44.1 kHz 下 ≥ 522 秒）；到上界时时长是累计值、`source=container_estimate`。
- **OGG**：前向走页（链是精确的；有界之下不必倒着找 `OggS`）。页头 `<4sBBqIIiB` 27 字节，然后 `nseg` 个 lace 字节，然后 `sum(lace)` 的正文。首页必须是 BOS 且是 Vorbis（`0x01 "vorbis"`：声道 u8 @11、采样率 u32 LE @12）或 Opus（`"OpusHead"`：声道 u8 @9、pre_skip u16 @10）。Opus 的采样率固定 48000——OpusHead 里的输入采样率只是信息。时长 = BOS 串行号的最后一个非负 granule ÷ 采样率；Opus 是 `(granule − pre_skip) ÷ 48000`。别的编解码器（FLAC / Speex / Theora）、断链、没有非负 granule → 抛。上界 `OGG_MAX_SCAN_PAGES = 20_000` → `container_estimate`（取最后一个 granule）。链式流只量第一个逻辑流。
- **MP4（ISO-BMFF）**：顶层按大小走（`>I4s`；大小 1 → 64 位 largesize；大小 0 → 到文件尾）。`audio[4:8] == b"ftyp"` 认出它；`mdat` 一步跳过——`moov` 在文件尾（非 faststart）的文件不多花一分。`moov → trak → mdia → mdhd`（FullBox；v0 时 timescale @+12 / 时长 u32 @+16，v1 时 @+20 / 时长 u64 @+24）→ 时长 × 1000 // timescale（向下取整，与 WAV 路径 `voiceprint_audio.py:98` 同）。`mdia → minf → stbl → stsd` 的第一个 `mp4a`：声道 u16 @+24、采样率 u32 16.16 @+32 → 值 >> 16。`moov` 里有 `mvex`（分片）或版本 2 的样本项 → 抛。
- **WebM（EBML）**：vint 读法（长度来自前导零；ID 保留标志位、大小去掉它；全一的大小 = 未知）。魔数 `1A 45 DF A3`；EBML 头的 DocType `0x4282` 必须是 `webm` 或 `matroska`。Segment `0x18538067` 的子元素：Info `0x1549A966`（TimestampScale `0x2AD7B1` uint、缺省 1 000 000 纳秒；Duration `0x4489` 4 或 8 字节浮点 → `Duration × TimestampScale // 1_000_000`）、Tracks `0x1654AE6B` → TrackEntry `0xAE` 且 TrackType `0x83` = 2 → Audio `0xE1` → SamplingFrequency `0xB5` 浮点、Channels `0x9F`；其余按大小跳过。没有 Duration（直播 / MediaRecorder 的输出）：末个 Cluster `0x1F43B675` 的 Timestamp `0xE7` + 其 SimpleBlock `0xA3` / Block `0xA0` 子元素里最大的 int16 相对时间码 → `container_estimate`。第一个 Cluster 之前没有 Info 或 Tracks、或没有音频轨 → 抛。
- **深度与规模**：有界只读的走读器是对的深度；只看前 N 千字节对 MP4（`moov` 在尾）不可接受、对别的也不省——每次走读都是 O(box 数 / 元素数)、从不是 O(字节数)。走读的健全边界：每次 ≤ 4096 个 box / 元素、每个子元素在父元素之内、大小 ≥ 8。估算：MP3 约 105 行、OGG 约 55、MP4 约 70、EBML 约 105、嗅探 + 分派约 30——给这个 165 行的模块加约 365 行。放在同一个文件里：新源文件要在红探针清单里登记。

**2.3 来源的取值。** 两个新成员——`CONTAINER_HEADER = "container_header"`（采样率与时长都从结构读出）与 `CONTAINER_ESTIMATE = "container_estimate"`（采样率仍精确、时长是下界）——并**删掉 `DECLARED`**。不按容器分成员：voice 包里没有东西读 `probe.source`、ORM 行没有这一列，枚举只是契约。没有 Xing 的 VBR MP3 不需要估——每帧都数、时长精确；估的状态只在三种情形出现：到了扫描上界、末个 granule 是 −1、WebM 没有 Duration。两道门禁（`voiceprint_service.py:766`、`:773`）原样不动、不按 `source` 分支：两道都吃实测值，下界 ≥ 下限是可靠的通过，下界只会拒、不会放——要紧的那个方向关上了。

**2.4 分派与错误契约。** 五种形态一律从魔数起、MIME 作家族校验；一切失败都是 `PAYLOAD_INVALID`。`probe_audio` 内的顺序：（1）`audio[:4] == b"RIFF"` → `_probe_wav_header`，不变；（2）`_sniff_container(audio)` → 一个探测结果或 `None`（认出 = 魔数 + 解析成功）：结果的家族 ≠ 声明 MIME 的家族 → 抛；相符 → 返回；（3）`None` 且 WAV 系 MIME → `_probe_raw_pcm`，不变；（4）`None` 且容器 MIME → 抛。于是：MP3 字节声明成 `audio/wav` 被拒（今天被当裸 PCM 按声明采样率量错）、损坏或截断的容器像损坏的 WAV 一样被拒、**声明回落不复存在**。不符之所以拒收而不是照量：声明的 MIME 是供应商与磁盘收到的东西——`VOICEPRINT_MIME_EXTENSIONS[sample.content_type.lower()]`（`voiceprint_service.py:347`）给存盘文件与 multipart 文件名、`sample.content_type` 是 multipart 的内容类型（`backend/src/packages/harness/voice/voiceprint_embedding.py:140`）——那里撒谎会变成下游解码器的错误提示。**要宣告的行为变化**：WAV 字节配非 WAV 的 MIME 今天被接受（RIFF 检查在 MIME 检查之前），以后拒收。残留、按设计不变：非 RIFF 字节配 WAV 系 MIME、没有任何解析器认出——仍是裸 PCM 按声明采样率换算。一个错误码、不加新的 `VoiceprintRejectReason`（`voiceprint_models.py:429` 起）。`declared_duration_ms` 参数从 `probe_audio`（`voiceprint_audio.py:144`）与调用处（`voiceprint_service.py:756`）删掉——它没有读者了；`declared_sample_rate_hz` 的文档收窄到裸 PCM 的用途（`voiceprint_audio.py:145`）。

**2.5 用例与夹具。** 内联构造器、不入库二进制夹具（照 `_wav_bytes` 的先例；确定性的；每个损坏用例就是构造器坏一个字段；入库的二进制对评审不透明）。容器构造器放在 `test_voiceprint_service.py` 的 `_wav_bytes` 旁边、保持既有的单向导入（`test_voiceprint_audio.py:14` 从服务用例文件导入）。因为构造器与分析器建立在同一批记忆的格式事实上，关账前的一次**真实文件通过**是必做（§2.6）。既有的 `test_probe_non_wav_container_falls_back_to_declared`（`:62` 起）变成 `test_probe_corrupt_container_rejected` 的 MP3 行：`b"ID3-not-really-parsed"` 正是 ID3 魔数、没有合法的标签、没有帧，必须抛 `ValueError`。用例不钉错误句（只用文件里已有的短 `match=` 记号）、不钉私有助手名与参数个数、不钉写成数字的上界——导入常量。
- 探测用例（`test_voiceprint_audio.py`，全 `async def`、一行中文文档串）：MP3 三帧 → 78 毫秒 / 44100 / `CONTAINER_HEADER`；MPEG 2 的 576 采样帧；VBR 流逐帧数；载荷内的假同步被忽略；扫描上界 → `CONTAINER_ESTIMATE`、时长 = N × 1152 × 1000 // 44100。OGG Vorbis 441 采样 @ 44100 → 10 毫秒；Opus 480 + 312 → 48000 下 10 毫秒。WebM 读 Duration 与 SamplingFrequency；没有 Duration 时从末块取下界。MP4 读 mdhd 与 mp4a（441 / 44100 → 10 毫秒）；`moov` 在 `mdat` 之后；分片 MP4 被拒。参数化的损坏容器拒收（每种容器一个坏头；旧的 `:62-72` 字节是 MP3 行）；容器声明成 `audio/wav` 被拒；WAV 声明成容器 MIME 被拒；含容器魔数的 WAV 字节仍是 WAV；容器 MIME 下没有容器魔数被拒。
- 服务用例（`test_voiceprint_service.py`）：参数化的注册声明谎（10 毫秒的容器声明 5000 毫秒 / 44100 赫兹 → `AUDIO_TOO_SHORT`、不调嵌入）；校验路径的 MP3 声明谎（`matched=False` + `AUDIO_TOO_SHORT`，`voiceprint_service.py:449`）；OGG 声明采样率谎（Vorbis 4000 赫兹声明 44100 → `SAMPLE_RATE_TOO_LOW`）；参数化的损坏容器 → `PAYLOAD_INVALID`；容器声明成 WAV → `PAYLOAD_INVALID`。

**2.6 真实文件的通过（关账前必做、不入库）。** 实现者或主 Agent 在这台机器上对真实文件各跑一遍四个解析器——ffmpeg 压的 MP3（CBR 与 VBR）、OGG Vorbis、Opus、WebM、`moov` 在尾的 M4A；Chrome MediaRecorder 录的 WebM；手机语音备忘录的 M4A——并把结果与最坏情况的扫描耗时（20 000 帧、20 000 页）记进台账的关账记录。**这台机器上今天没有任何编码器**（ffmpeg / sox / lame / oggenc / opusenc 都没有；apt 里有 ffmpeg 可装）——装不装由用户定；装不了就以构造器与变异自检为准、把这一点写进记录。

**2.7 提交的形。** 一个提交：探测、枚举、两个测试文件、三份文档、台账。拆开会让某个中间提交里模块文档串（`voiceprint_audio.py:3`、`:12`）与 `docs/backend/voice.md:315` 不真；仓库自己的规矩是「代码变更未同步文档视为未完成」。台账：`docs/LEDGER.md:5025` 转已修、`docs/LEDGER.md:5095` 改成已闭合行、分支行 `docs/LEDGER.md:148` 改成关账态；`:2345` 等审计记录是历史、不动。

**2.8 风险。** 事件循环上的 CPU：`_validate_sample` 是同步的、在异步路由里内联跑（`backend/src/app/api/voiceprints.py:204`、`:235`）——违背 README 的 CPU / IO 阻塞只经 `run_blocking_ops` 的规矩。算术、未测：10 MiB 的 MP3 在 128 kbps 下约 25 100 帧、320 kbps 下约 10 000、64 kbps（MPEG 2）下约 50 200、8 kbps（36 字节帧）下约 291 000；按每帧 2–4 微秒算是 50–100 毫秒 / 20–40 / 100–200 / 0.6–1.2 秒——扫描上界为此存在：20 000 帧的最坏情况约 40–80 毫秒。OGG：10 MiB 的 Opus 约 105 000 页；20 000 页的上界把它压到同一量级。量出来的最坏情况若超过约 50 毫秒就把上界减半；仍不够才把探测挪到 `run_blocking_ops` 之下。格式事实来自记忆——构造器与分析器同源，绿测试证明不了真实文件能解析；事实错了的表现是响的 `PAYLOAD_INVALID`、不是静默通过。误判：含 `OggS` / `ID3` 的 WAV 仍是 WAV（RIFF 先查）；MP4 里的 ID3 标签看不见（box 走读按大小跳、MP4 由 @4 的 `ftyp` 认）。VBR 无漂移——每帧都数。巨大的 ID3v2 O(1) 跳过。嵌入供应商收到的字节不变、文件名与内容类型仍来自声明的 MIME——变的是短的、损坏的、贴错标签的载荷不再到达它。接受的代价：WAV 配非 WAV 的 MIME 从接受变成 `PAYLOAD_INVALID`。

**2.9 矩阵的行（量过之后填实测值；咨询列了二十三行，归并成下面的十三行）。**

| # | 变异 | 必红（预填） |
|---|---|---|
| 1 | MP3 的认出（ID3 / 同步）去掉 | MP3 三帧用例（抛而不是 78 毫秒） |
| 2 | MP3 采样率表 / 索引读错 | MP3 三帧用例（采样率）；MPEG 2 用例 |
| 3 | MP3 每帧采样数 / 帧长公式错 | MP3 三帧用例；MPEG 2 用例 |
| 4 | MP3 的下一帧头校验去掉 | 假同步用例 |
| 5 | ID3v2 跳过去掉 / 页脚标志忽略 | MP3 三帧用例（构造器总带标签） |
| 6 | MP3 扫描上界去掉 | 扫描上界用例 |
| 7 | OGG granule 读错（字节序、页数当 granule）/ 末页选择换成首页 | Vorbis 用例（后者读成 0 毫秒） |
| 8 | Opus 的固定 48000 换成 OpusHead 输入率 / pre-skip 不减 | Opus 用例（采样率 / 时长） |
| 9 | WebM TimestampScale 缺省或 Duration 浮点宽度 / SamplingFrequency 读错 | WebM 用例 |
| 10 | WebM 末块分支去掉 | WebM 无 Duration 用例 |
| 11 | MP4 mdhd 版本 / 偏移错、mp4a 采样率不移位、走读只到头部或停在 `mdat`、`mvex` 检查去掉 | MP4 用例 / `moov` 在尾用例 / 分片用例 |
| 12 | 按 MIME 分派恢复（容器 MIME → 声明）、损坏头当声明 / 裸 PCM 不抛 | 容器 MIME 下无魔数被拒、损坏参数化各行；服务层两条 |
| 13 | 不符检查去掉、嗅探跑到 RIFF 检查之前、估的状态并进 `container_header` | 容器声明成 WAV 被拒 / WAV 声明成容器被拒；含魔数的 WAV；扫描上界用例 / WebM 无 Duration 用例 |

## 3. 白名单

**源码**：`backend/src/packages/harness/voice/voiceprint_audio.py`（四个探测函数、嗅探、两个上界常量、分派、文档串）、`backend/src/packages/harness/voice/voiceprint_models.py`（枚举的两个成员、三处说明文字）、`backend/src/packages/harness/voice/voiceprint_service.py`（删 `declared_duration_ms` 的传参 `:756`；两处说明文字 `:26`、`:707`——`_validate_sample` 的逻辑不动）。

**测试**：`backend/src/tests/unit/test_voiceprint_audio.py`、`backend/src/tests/unit/test_voiceprint_service.py`（构造器与用例）、`scripts/.assertion_baseline.json`。

**文档**：`docs/backend/voice.md`（`:35`、`:315`、`:329`、`:337`、`:455`）、`docs/LEDGER.md`（收尾时）、本书。

## 4. 用例与矩阵

**4.1 用例。** §2.5 的探测用例与服务用例；既有用例里只有 `test_probe_non_wav_container_falls_back_to_declared` 换形成拒收用例的 MP3 行——其余不改期望；`probe_audio` 的既有调用点随参数删除机械地少一个关键字。全部 `async def`、零真实等待、不钉错误句、不钉私有名、不钉数字上界。

**4.2 矩阵。** §2.9 的十三行——量过之后填实测值。

## 5. 不在本片

最大时长 / 采样率的上限设置；裸 PCM 语义的任何改动；分片 MP4 与 Opus 以外的 OGG 编解码器（FLAC / Speex）；链式 OGG 的第二个逻辑流；把探测挪到 `run_blocking_ops` 之下（量过最坏耗时再议）；前端上传器发什么容器（未读）；审计记录的改写。

## 6. 状态

已写出，未实现。实现、矩阵与评审的记录在交付时写在这里。
