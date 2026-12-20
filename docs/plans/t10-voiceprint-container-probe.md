# 债项 T10：声纹不可解析容器回落声明值——任务书

**状态。** Delivered on `6c0de35`（钉子 `23576a2`、一轮修正 `95a0173`、二轮修正 `47a6f4c`、钉子 `7cc4988`、`b077763`、三轮修正 `990116d`、钉子 `6190a7a`、五轮措辞 `6017dc3`）：四种容器的头探测、分派从魔数起、声明回落删除；矩阵三十六行第十六至十九跑全部一致；三轮与六轮评审 PASS（三轮的两条 P3 与六轮的一条 P3 都在放行前改掉），四轮与五轮评审的发现已改正。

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
- **MP3**：采样率从帧头精确读出（MPEG 1：44100 / 48000 / 32000；MPEG 2：22050 / 24000 / 16000；MPEG 2.5：11025 / 12000 / 8000）。时长**数帧**：MPEG 1 每帧 1152 采样、MPEG 2 / 2.5 每帧 576；Layer III 的帧长 `144 × 比特率 // 采样率 + 填充`（MPEG 1）或 `72 × 比特率 // 采样率 + 填充`。不读 Xing / VBRI、不按大小乘比特率估——估会在早期帧的比特率低于均值时高估（短文件过门）；Xing 只在上界之外省点功夫。±1 帧：Xing / Info 帧是一个合法的静音帧、会被数进去（44.1 kHz 下 26 毫秒）。一帧只在 pos + 帧长处是合法且同版本 / 层 / 采样率的帧头、或恰是扫描终点时被接受——这是杀掉载荷内假同步的东西；版本 / 层 / 采样率从第一个被接受的帧锁定；出现采样率不同的合法帧头 → 抛。非法帧头：比特率索引 0（自由格式）或 15、版本 01、层 00、采样率索引 3。ID3v2 跳 `10 + syncsafe 大小`（页脚标志 0x10 置位时再 +10），最多连续四个——O(1)，几兆的标签从不被扫；ID3v1（`audio[-128:-125] == b"TAG"`）让扫描提前 128 字节结束。上界 `MP3_MAX_SCAN_FRAMES = 20_000`（44.1 kHz 下 ≥ 522 秒）；到上界时时长是累计值、`source=container_estimate`。一轮评审后补的一条：被检查的候选帧头数另有上界 `MP3_MAX_CANDIDATES`（被接受的与被拒的一并计数——否则一段 `0xFF` 垃圾会让每个字节都成为一次候选，见 §2.8）。
- **OGG**：前向走页（链是精确的；有界之下不必倒着找 `OggS`）。页头 `<4sBBqIIiB` 27 字节，然后 `nseg` 个 lace 字节，然后 `sum(lace)` 的正文。首页必须是 BOS 且是 Vorbis（`0x01 "vorbis"`：声道 u8 @11、采样率 u32 LE @12）或 Opus（`"OpusHead"`：声道 u8 @9、pre_skip u16 @10）。Opus 的采样率固定 48000——OpusHead 里的输入采样率只是信息。时长 = BOS 串行号的最后一个非负 granule ÷ 采样率；Opus 是 `(granule − pre_skip) ÷ 48000`。别的编解码器（FLAC / Speex / Theora）、断链、没有非负 granule → 抛。上界 `OGG_MAX_SCAN_PAGES = 20_000` → `container_estimate`（取最后一个 granule）。链式流只量第一个逻辑流。一轮评审后补的一条：BOS 流在它的 EOS 页之前用尽了字节（末页内截断）→ 抛，不按前一个 granule 记精确。
- **MP4（ISO-BMFF）**：顶层按大小走（`>I4s`；大小 1 → 64 位 largesize；大小 0 → 到文件尾）。`audio[4:8] == b"ftyp"` 认出它；`mdat` 一步跳过——`moov` 在文件尾（非 faststart）的文件不多花一分。`moov → trak → mdia → mdhd`（FullBox；v0 时 timescale @+12 / 时长 u32 @+16，v1 时 @+20 / 时长 u64 @+24）→ 时长 × 1000 // timescale（向下取整，与 WAV 路径 `voiceprint_audio.py:98` 同）。`mdia → minf → stbl → stsd` 的第一个 `mp4a`：声道 u16 @+24、采样率 u32 16.16 @+32 → 值 >> 16。`moov` 里有 `mvex`（分片）或版本 2 的样本项 → 抛。
- **WebM（EBML）**：vint 读法（长度来自前导零；ID 保留标志位、大小去掉它；全一的大小 = 未知）。魔数 `1A 45 DF A3`；EBML 头的 DocType `0x4282` 必须是 `webm` 或 `matroska`。Segment `0x18538067` 的子元素：Info `0x1549A966`（TimestampScale `0x2AD7B1` uint、缺省 1 000 000 纳秒；Duration `0x4489` 4 或 8 字节浮点 → `Duration × TimestampScale // 1_000_000`）、Tracks `0x1654AE6B` → TrackEntry `0xAE` 且 TrackType `0x83` = 2 → Audio `0xE1` → SamplingFrequency `0xB5` 浮点、Channels `0x9F`；其余按大小跳过。没有 Duration（直播 / MediaRecorder 的输出）：末个 Cluster `0x1F43B675` 的 Timestamp `0xE7` + 其 SimpleBlock `0xA3` / Block `0xA0` 子元素里最大的 int16 相对时间码 → `container_estimate`。第一个 Cluster 之前没有 Info 或 Tracks、或没有音频轨 → 抛。二轮评审后补的三条：TimestampScale 的元素体宽于 8 字节 → 抛；`Duration × TimestampScale` 的乘积不是有限值 → 抛；Segment 的声明终点、或任一子元素的声明终点超出实际字节 → 抛（截断的载荷保留着声明的大小）。
- **深度与规模**：有界只读的走读器是对的深度；只看前 N 千字节对 MP4（`moov` 在尾）不可接受、对别的也不省——每次走读都是 O(box 数 / 元素数)、从不是 O(字节数)。走读的健全边界：每次 ≤ 4096 个 box / 元素、每个子元素在父元素之内、大小 ≥ 8；二轮评审后补的一条：每次探测走读的元素总数另有上界（4 万——每层的上界管不住总量，见 §2.8 的实测）。估算：MP3 约 105 行、OGG 约 55、MP4 约 70、EBML 约 105、嗅探 + 分派约 30——给这个 165 行的模块加约 365 行。放在同一个文件里：新源文件要在红探针清单里登记。

**2.3 来源的取值。** 两个新成员——`CONTAINER_HEADER = "container_header"`（采样率与时长都从结构读出）与 `CONTAINER_ESTIMATE = "container_estimate"`（采样率仍精确、时长是下界）——并**删掉 `DECLARED`**。不按容器分成员：voice 包里没有东西读 `probe.source`、ORM 行没有这一列，枚举只是契约。没有 Xing 的 VBR MP3 不需要估——每帧都数、时长精确；估的状态只在三种情形出现：到了扫描上界、末个 granule 是 −1、WebM 没有 Duration。两道门禁（`voiceprint_service.py:766`、`:773`）原样不动、不按 `source` 分支：两道都吃实测值，下界 ≥ 下限是可靠的通过，下界只会拒、不会放——要紧的那个方向关上了。

**2.4 分派与错误契约。** 五种形态一律从魔数起、MIME 作家族校验；一切失败都是 `PAYLOAD_INVALID`。`probe_audio` 内的顺序：（1）`audio[:4] == b"RIFF"` → `_probe_wav_header`，不变；（2）`_sniff_container(audio)` → 一个探测结果或 `None`（认出 = 魔数 + 解析成功）：结果的家族 ≠ 声明 MIME 的家族 → 抛；相符 → 返回；（3）`None` 且 WAV 系 MIME → `_probe_raw_pcm`，不变；（4）`None` 且容器 MIME → 抛。于是：MP3 字节声明成 `audio/wav` 被拒（今天被当裸 PCM 按声明采样率量错）、损坏或截断的容器像损坏的 WAV 一样被拒、**声明回落不复存在**。不符之所以拒收而不是照量：声明的 MIME 是供应商与磁盘收到的东西——`VOICEPRINT_MIME_EXTENSIONS[sample.content_type.lower()]`（`voiceprint_service.py:347`）给存盘文件与 multipart 文件名、`sample.content_type` 是 multipart 的内容类型（`backend/src/packages/harness/voice/voiceprint_embedding.py:140`）——那里撒谎会变成下游解码器的错误提示。**要宣告的行为变化**：WAV 字节配非 WAV 的 MIME 今天被接受（RIFF 检查在 MIME 检查之前），以后拒收。残留、按设计不变：非 RIFF 字节配 WAV 系 MIME、没有任何解析器认出——仍是裸 PCM 按声明采样率换算。三轮评审后补的一条：探测模型的时长与采样率按落库列的容量设上界（`Integer`，32 位有符号）——一个声称离谱但有限时长的容器以前能到落库那一步才溢出；现在模型校验就拒（校验错误是 `ValueError` 的子类，嗅探接住），一处守住所有容器的路径。四轮评审后补的两条：WAV 头内的采样率与裸 PCM 的声明采样率超出这个容量时同样被拒——这两条路径在嗅探之外构造模型，校验错误原样抛出（pydantic 的英文消息）、由服务层的 `except ValueError` 接住照旧映射为 `PAYLOAD_INVALID`；以前这样的值会过探测。一个错误码、不加新的 `VoiceprintRejectReason`（`voiceprint_models.py:429` 起）。`declared_duration_ms` 参数从 `probe_audio`（`voiceprint_audio.py:144`）与调用处（`voiceprint_service.py:756`）删掉——它没有读者了；`declared_sample_rate_hz` 的文档收窄到裸 PCM 的用途（`voiceprint_audio.py:145`）。

**2.5 用例与夹具。** 内联构造器、不入库二进制夹具（照 `_wav_bytes` 的先例；确定性的；每个损坏用例就是构造器坏一个字段；入库的二进制对评审不透明）。容器构造器放在 `test_voiceprint_service.py` 的 `_wav_bytes` 旁边、保持既有的单向导入（`test_voiceprint_audio.py:14` 从服务用例文件导入）。因为构造器与分析器建立在同一批记忆的格式事实上，关账前的一次**真实文件通过**是必做（§2.6）。既有的 `test_probe_non_wav_container_falls_back_to_declared`（`:62` 起）变成 `test_probe_corrupt_container_rejected` 的 MP3 行：`b"ID3-not-really-parsed"` 正是 ID3 魔数、没有合法的标签、没有帧，必须抛 `ValueError`。用例不钉错误句（只用文件里已有的短 `match=` 记号）、不钉私有助手名与参数个数、不钉写成数字的上界——导入常量。
- 探测用例（`test_voiceprint_audio.py`，全 `async def`、一行中文文档串）：MP3 三帧 → 78 毫秒 / 44100 / `CONTAINER_HEADER`；MPEG 2 的 576 采样帧；VBR 流逐帧数；载荷内的假同步被忽略；扫描上界 → `CONTAINER_ESTIMATE`、时长 = N × 1152 × 1000 // 44100。OGG Vorbis 441 采样 @ 44100 → 10 毫秒；Opus 480 + 312 → 48000 下 10 毫秒。WebM 读 Duration 与 SamplingFrequency；没有 Duration 时从末块取下界。MP4 读 mdhd 与 mp4a（441 / 44100 → 10 毫秒）；`moov` 在 `mdat` 之后；分片 MP4 被拒。参数化的损坏容器拒收（每种容器一个坏头；旧的 `:62-72` 字节是 MP3 行）；容器声明成 `audio/wav` 被拒；WAV 声明成容器 MIME 被拒；含容器魔数的 WAV 字节仍是 WAV；容器 MIME 下没有容器魔数被拒。
- 服务用例（`test_voiceprint_service.py`）：参数化的注册声明谎（10 毫秒的容器声明 5000 毫秒 / 44100 赫兹 → `AUDIO_TOO_SHORT`、不调嵌入）；校验路径的 MP3 声明谎（`matched=False` + `AUDIO_TOO_SHORT`，`voiceprint_service.py:449`）；OGG 声明采样率谎（Vorbis 4000 赫兹声明 44100 → `SAMPLE_RATE_TOO_LOW`）；参数化的损坏容器 → `PAYLOAD_INVALID`；容器声明成 WAV → `PAYLOAD_INVALID`。

**2.6 真实文件的通过（关账前必做、不入库）。** 实现者或主 Agent 在这台机器上对真实文件各跑一遍四个解析器——ffmpeg 压的 MP3（CBR 与 VBR）、OGG Vorbis、Opus、WebM、`moov` 在尾的 M4A；Chrome MediaRecorder 录的 WebM；手机语音备忘录的 M4A——并把结果与最坏情况的扫描耗时（20 000 帧、20 000 页）记进台账的关账记录。**这台机器上今天没有任何编码器**（ffmpeg / sox / lame / oggenc / opusenc 都没有；apt 里有 ffmpeg 可装）——装不装由用户定；装不了就以构造器与变异自检为准、把这一点写进记录。

**2.7 提交的形。** 一个提交：探测、枚举、两个测试文件、三份文档、台账。拆开会让某个中间提交里模块文档串（`voiceprint_audio.py:3`、`:12`）与 `docs/backend/voice.md:315` 不真；仓库自己的规矩是「代码变更未同步文档视为未完成」。台账：`docs/LEDGER.md:5025` 转已修、`docs/LEDGER.md:5095` 改成已闭合行、分支行 `docs/LEDGER.md:148` 改成关账态；`:2345` 等审计记录是历史、不动。

**2.8 风险。** 事件循环上的 CPU：`_validate_sample` 是同步的、在异步路由里内联跑（`backend/src/app/api/voiceprints.py:204`、`:235`）——违背 README 的 CPU / IO 阻塞只经 `run_blocking_ops` 的规矩。算术、未测：10 MiB 的 MP3 在 128 kbps 下约 25 100 帧、320 kbps 下约 10 000、64 kbps（MPEG 2）下约 50 200、8 kbps（36 字节帧）下约 291 000；按每帧 2–4 微秒算是 50–100 毫秒 / 20–40 / 100–200 / 0.6–1.2 秒——扫描上界为此存在：20 000 帧的最坏情况约 40–80 毫秒。OGG：10 MiB 的 Opus 约 105 000 页；20 000 页的上界把它压到同一量级。量出来的最坏情况若超过约 50 毫秒就把上界减半；仍不够才把探测挪到 `run_blocking_ops` 之下。**一轮评审后的实测**（`/tmp/opencode/t10-probe/mp3_cost.py`，1 MiB 的 `0xFF` 垃圾声明成 `audio/mpeg`）：修正实现者量得上界只数被接受的帧时 0.453 秒（按字节上限 10 MiB 外推约 4.5 秒——每个字节都成为一次被拒的候选）、加了候选上界之后 0.036 秒（`.omo/handoff/t10/impl4-report.md`）；主 Agent 复跑修后的代码读到 0.037 秒（`/tmp/opencode/t10-probe/gatesF/mp3_cost.log`）——上界让最坏情况平在与载荷大小无关的约 36 毫秒。**MP4 走读的实测**（二轮评审后，`/tmp/opencode/t10-probe/mp4_cost.py`）：`moov` 里塞满 8 字节空 box 的 10 MiB 载荷（130 万个）在只有每层上界时走读 0.588 秒（`/tmp/opencode/t10-probe/gatesG/mp4_cost.log`；1 MiB 0.058 秒），加了每次探测的元素总数上界之后 0.021 秒（`/tmp/opencode/t10-probe/gatesH/mp4_cost.log`）。格式事实来自记忆——构造器与分析器同源，绿测试证明不了真实文件能解析；事实错了的表现是响的 `PAYLOAD_INVALID`、不是静默通过。误判：含 `OggS` / `ID3` 的 WAV 仍是 WAV（RIFF 先查）；MP4 里的 ID3 标签看不见（box 走读按大小跳、MP4 由 @4 的 `ftyp` 认）。VBR 无漂移——每帧都数。巨大的 ID3v2 O(1) 跳过。嵌入供应商收到的字节不变、文件名与内容类型仍来自声明的 MIME——变的是短的、损坏的、贴错标签的载荷不再到达它。接受的代价：WAV 配非 WAV 的 MIME 从接受变成 `PAYLOAD_INVALID`。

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

**4.2 矩阵（实测值；树 `6190a7a`，基线 91——两个测试文件）。** 三十六行（编号 1–25 与 27–37：第 26 行撤了——见下），行定义 `.omo/handoff/t10/rows_t10.py`，锚点是交付代码的原文、各命中一次；执行器跑探测用例与服务用例两个文件；参数化用例按实例比对。§2.9 的十三行归并里：嗅探跑到 RIFF 检查之前那一行经实现者的变异自检判为等价变异（嗅探按位置锚定），不设行；四处修复、矩阵第一跑的发现、三轮评审与走读总预算的检查各加行。第十六跑与第十七跑全部一致、逐行的红数相同（`/tmp/opencode/t10-probe/run16/`、`run17/`）；更早的几跑改了必红列、行与锚点（§6）。

| # | 变异 | 必红（实测——红数） |
|---|---|---|
| 1 | MP3 的认出（ID3 分支）去掉 | 六条 MP3 探测用例、MP3 字节声明成 WAV 被拒、校验路径的 MP3 声明谎、注册容器声明成 WAV 的 MP3 行、注册容器声明谎的 MP3 行（10） |
| 2 | MP3 采样率表错（MPEG 1 的第一项） | 同上六条里的五条（MPEG 2 用例不红）+ 首帧前垃圾里的假帧头用例 + 四条服务用例（10） |
| 3 | MP3 每帧采样数错（1152 → 576） | MP3 三帧、VBR、假同步、被后继背书的假同步、扫描上界、首帧前垃圾（6） |
| 4 | MP3 下一帧头校验去掉（后继非法也接受） | 首帧前垃圾里的孤立假帧头不计（1——矩阵第一跑时此处零红，补的用例） |
| 5 | ID3v2 跳过去掉（从 0 扫） | MP3 三帧、MPEG 2、VBR、假同步、被后继背书的假同步（5——标签里的诱饵帧头被首帧背书） |
| 6 | MP3 扫描上界去掉 | 扫描上界用例（1） |
| 7 | MP3 接受后不从后继继续扫 | 被后继背书的假同步用例（1） |
| 8 | OGG granule 字节序错 | 三条 OGG 用例 + 容器声明成 WAV 的 OGG 行 + 注册容器声明谎的 OGG 行 + 注册 OGG 声明采样率谎（6——字节序错让时长离谱，上界把它拒了，最后那条拿到的拒收原因随之变了） |
| 9 | Opus 的固定 48000 换成 OpusHead 输入率 | Opus 用例（1） |
| 10 | OGG 末页负 granule 记成精确 | 末页负 granule 用例（1） |
| 11 | WebM 的 Duration 分支去掉 | WebM 三条 + 容器声明成 WAV 的 WebM 行 + 注册容器声明谎的 WebM 行（5） |
| 12 | WebM 末块分支去掉 | 无 Duration 用例（1） |
| 13 | WebM 有 Duration 仍走 Cluster | 长 Cluster 用例（1） |
| 14 | WebM 采样率缺省 8000 去掉 | 缺省 8000 用例（1） |
| 15 | MP4 mp4a 采样率不移位 | MP4 三条 + 容器声明成 WAV 的 MP4 行 + 注册容器声明谎的 MP4 行（5——不移位的采样率越过上界，探测层的 MP4 行与服务层的 MP4 行随之红） |
| 16 | MP4 走读停在 `mdat` | `moov` 在尾用例（1） |
| 17 | MP4 音频轨不在首位时拒收 | 视频在前的用例（1） |
| 18 | MP4 的 `mvex` 检查去掉 | 分片用例（1） |
| 19 | 容器 MIME 下无魔数不拒（当裸 PCM） | 无魔数被拒、分片、垃圾前缀用例、塞满空 box 的用例、损坏参数化十九行、服务层损坏四行（27） |
| 20 | 不符检查去掉 | 注册容器声明成 WAV + 探测层容器声明成 WAV 四行（5） |
| 21 | WAV 与容器 MIME 不符不拒 | WAV 声明成容器 MIME 被拒（1） |
| 22 | MP3 到上界不记估 | 扫描上界用例（1） |
| 23 | 服务层的时长门禁去掉 | 注册容器声明谎四行、校验 MP3 声明谎、WAV 注册声明谎、逐样本拒收、校验 WAV 声明谎、校验短音频（9） |
| 24 | MP3 帧长公式错（差一字节） | 与第 2 行同一组（10） |
| 25 | WebM 浮点宽度检查去掉（`struct.error` 逃逸） | 损坏参数化的两行：Duration 元素体 2 字节、5 字节（2） |
| 26 | （撤）Duration 元素级的非有限检查去掉 | 等价变异——无穷大或 NaN 乘上 TimestampScale 仍非有限，乘积检查必然接住；第八跑零红，那两行已删（`b077763`） |
| 27 | WebM 采样率非有限检查去掉 | 损坏参数化的一行：SamplingFrequency 为正无穷（1） |
| 28 | MP3 的锁移回接受之前 | 首帧前垃圾里的假帧头用例——它的假帧头改成 48000 赫兹后，锁得太早会让真帧全部冲突（1） |
| 29 | OGG 的 EOS 要求去掉 | 损坏参数化的一行：EOS 页内截断（1） |
| 30 | MP4 音频轨缺 mdhd 时不拒 | 损坏参数化的一行：视频在前、音频轨没有 mdhd（1） |
| 31 | MP3 候选帧头上界去掉 | 垃圾前缀后接三帧的用例（1——没有上界时它量出 78 毫秒而不是抛） |
| 32 | WebM TimestampScale 体宽检查去掉 | 损坏参数化的一行：129 字节的 `0xFF`（1） |
| 33 | WebM Duration × TimestampScale 乘积非有限检查去掉 | 损坏参数化的两行：Duration 为正无穷、TimestampScale 取最大值配 1e300（2） |
| 34 | WebM 父边界检查去掉 | 损坏参数化的一行：Info 声明超出 Segment 但没超出文件（1——没有这道检查文件照量） |
| 35 | WebM EBML 头缺 DocType 的检查去掉 | 损坏参数化的一行：没有 DocType（1） |
| 36 | 走读总预算去掉 | 塞满空 box 的 MP4 用例（1——没有预算时它量出 10 毫秒而不是抛） |
| 37 | 探测模型按时长 / 采样率的落库列容量设的上界去掉 | 损坏参数化的两行（离谱但有限的时长、离谱但有限的采样率）、WAV 头内采样率越界、裸 PCM 声明采样率越界（4——没有上界时四个都被量出来） |

## 5. 不在本片

最大时长 / 采样率的上限设置；裸 PCM 语义的任何改动；分片 MP4 与 Opus 以外的 OGG 编解码器（FLAC / Speex）；链式 OGG 的第二个逻辑流；把探测挪到 `run_blocking_ops` 之下（量过最坏耗时再议）；前端上传器发什么容器（未读）；审计记录的改写。

## 6. 状态

**状态。** Delivered on `6c0de35`（钉子 `23576a2`、一轮修正 `95a0173`、二轮修正 `47a6f4c`、钉子 `7cc4988`、`b077763`、三轮修正 `990116d`、钉子 `6190a7a`、五轮措辞 `6017dc3`），矩阵三十六行第十六至十九跑全部一致；三轮与六轮评审 PASS（三轮的两条 P3 与六轮的一条 P3 都在放行前改掉），四轮与五轮评审的发现已改正。

**钉点与设计。** 调研一次写成：`.omo/handoff/t10/inquiry.md`（`wc -l` 212，`REPORT:` 在第 82 行，标记在第 2 与 81 行；导出 9 条消息，报告在末条 `message-8`）；它纠正了主 Agent 三处行号（开片插入分支行后台账各行下移一行）。设计由一次咨询写成：`.omo/handoff/t10/design.md`（`wc -l` 102，`DESIGN:` 在首行，自报 16 次；重数 24 个工具部件、4 条带工具的消息、共 5 条——`/tmp/opencode/t10-probe/recount-design.log`；导出里 `message-3` 是一条 527 行、只有推理块、没有报告的未完成消息——它第一次落笔撞了上限，`message-4` 以 `DESIGN:` 起，取末条 `message-4`，与留存件逐字节相同）。修前实测于 `1ef1148`（`/tmp/opencode/t10-probe/probe_pre.log`）。

**实现——三段。** 首派卡死：47 分钟里一个文件没动——读完书、设计与五个文件后，一条约 11 万字符的推理把构造器的字节布局在脑子里算完、撞了输出上限、零工具调用，30 分钟无活动超时（导出 `/tmp/opencode/t10-probe/impl1/`，10 条）。续接同一会话并钉节奏（每条消息推理不超过十行、以工具调用结尾、一次一个单元、每条命令带超时）后交付**首稿**（导出 `impl1-run2/`，150 条，报告在末条 `message-149`）：`.omo/handoff/t10/impl1-report.md`（`wc -l` 45，`REPORT:` 在首行）——先写用例取修前红（23 failed / 6 passed）、再改代码，四个文件 82 passed；十六处变异自检，其中一处是等价变异；门禁全 0；它如实报了三件事：主 Agent 的探针 `--fixed` 崩（探针还在传被删掉的关键字）、探针的 WebM 头不是合法的 WebM（主 Agent 的构造器写错）、真实文件通过做不了（这台机器没有编码器）。

**主 Agent 整读首稿，发现四处。** ① MP3 重复计数——接受一帧后扫描没跳到后继，载荷里的假帧头只要后继落在下一个真帧头上就被再数一次；一次性脚本坐实（`/tmp/opencode/t10-probe/exploit_mp3.log`：40 个真帧 1044 毫秒量成 2089 毫秒——低于 1500 毫秒门禁的文件能过门）。② OGG 末页的 granule 为 −1 时设计说记估、代码记精确。③ MP4 的第一条轨不是音频时整个拒收、时长还可能取自视频轨。④ WebM 有 Duration 仍逐块走 Cluster（单个大 Cluster 超过健全上界会把合法文件拒掉）、缺 SamplingFrequency 时没按规范取 8000。四处交回同一会话（导出 `impl1-run3/`，210 条，报告在末条 `message-209`）：`.omo/handoff/t10/impl2-report.md`（`wc -l` 39，`REPORT:` 在第 9 行——前面 7 行是推理块）——每处配用例、先红后绿；它顺手抓到一处自己引入的漏洞——找到音频轨就 break 会漏掉尾随的 `mvex`——并把检查改成整遍走；四个文件 87 passed；门禁全 0；实验读数回到 78 / 78 / 1044 / 1044。

**矩阵第一跑的发现与钉子。** 第一跑（`/tmp/opencode/t10-probe/run1/`，二十四行之前的二十三行）十行与预填不符：两处是真的——第 4 行下一帧头校验去掉零红：改成接受后从后继继续扫之后载荷里的假同步不再被看到，原用例钉的是新修法、后继校验本身没人钉；主 Agent 选的「每帧采样数」变异太弱（1152 → 1153 只有 40 帧那条抓得到）——拆成每帧采样数与帧长公式两行。其余八行是主 Agent 预填错。原会话已结束、续接不上，新派一个自洽提示词的实现者补钉子（导出 `impl3/`，34 条，报告在末条 `message-33`）：`.omo/handoff/t10/impl3-report.md`（`wc -l` 22，`REPORT:` 在第 7 行）——一个构造器开关（ID3 标签前放一段含假帧头的垃圾；开关打开时标签不埋诱饵，否则诱饵会被首帧背书）与一条用例（三帧仍量出 78 毫秒）；变异下 104 ≠ 78 红、还原后绿；四个文件 88 passed；它如实报了一处偏离——垃圾以两个 `0xFF` 起头，否则嗅探认不出 MP3、用例到不了数帧循环。第二跑四行与预填不符（都是必红集合——第 1 行下新用例的文件以裸同步起头、走的是裸同步分支所以不红）；第三跑与第四跑二十四行全部一致、逐行红数相同。

**主 Agent 自己的修正。** 探针：`--fixed` 按签名决定传不传被删的关键字；WebM 构造器改成真正的 EBML（大小带 vint 标志位、带 Tracks / Audio / SamplingFrequency）；修后读法不再引用已删的 `declared`——四条全 ok（`/tmp/opencode/t10-probe/gatesC/probe_fixed.log`：78 / 10 / 10 / 10 毫秒、采样率 44100、门禁看到真相）——探针的四个构造器独立于实现者的，两套构造器量出的值相同。任务书 §1 那句四个真实的容器头改准。门禁（`/tmp/opencode/t10-probe/gatesC/`、`gatesD/`）：typecheck 241 文件；lint；注释门 0；docs-truth；doc-counts；文案钉 71；覆盖门 4739 条；根门禁 0。断言基线在主 Agent 整读交付代码之后并入——262 文件 13219 / 1034（修前 13149 / 1029）。

**交付的行（树 `6190a7a`）。** `backend/src/packages/harness/voice/voiceprint_audio.py`（997 行）：扫描上界 `:71`、候选上界 `:75`、走页上界 `:78`、走读上界 `:81`、总预算上界 `:85`、`_WalkBudget` `:88` 起；MP3 数帧 `:285` 起、候选上界的检查 `:319`、接受后从后继继续扫 `:333` 与 `:346`；OGG 走页 `:364` 起、末页负 granule `:429`、EOS 之前截断 `:438`；MP4 的音频项 `:536` 起、走 box `:576` 起、`mvex` 整遍走 `:605`、音频轨缺 mdhd `:623`；EBML 子元素走读 `:700` 起、父边界 `:731`；浮点宽度守卫 `:743` 起、宽度检查 `:748`；WebM 采样率缺省 `:805`、非有限守卫 `:815`、走元素 `:824` 起、缺 DocType `:862`、Segment 超出实际字节 `:871`、TimestampScale 体宽 `:888`、只在无 Duration 时进 Cluster `:901`、乘积非有限 `:912`；嗅探 `:928` 起；分派 `:955` 起——WAV 与声明 MIME 不符 `:984`、嗅探家族与声明不符 `:990`、容器 MIME 下无魔数 `:997`。`backend/src/packages/harness/voice/voiceprint_models.py`：两个成员 `:362-363`、落库列容量的上界 `:369`、估的三种情形 `:379`、按上界设的两个字段 `:389-390`。`backend/src/packages/harness/voice/voiceprint_service.py`：模块说明 `:26`、`_validate_sample` 的文档串 `:707`、调用点 `:753-756`。构造器在 `backend/src/tests/unit/test_voiceprint_service.py`：`_mp3_bytes` `:95` 起（垃圾前缀开关 `:103`）、`_ogg_vorbis_bytes` `:171`、`_ogg_opus_bytes` `:208`、`_webm_bytes` `:258` 起（宽度开关 `:261`、Segment 声明偏小开关 `:275`）、`_mp4_bytes` `:365` 起（无 mdhd 开关 `:374`）；服务用例 `:983`、`:1009`、`:1035`、`:1069`、`:1092`。探测用例在 `backend/src/tests/unit/test_voiceprint_audio.py`：`:70`、`:79`、`:125`、`:161`、`:172`、`:194`、`:222`、`:253`、`:264`、`:293`、`:302`、`:367`、`:383`、`:389`、`:395`、`:404`。`docs/backend/voice.md`：`:35`、`:315`、`:329`、`:337`、`:455`。

**提交。** `6c0de35`——一个原子提交：探测模块 165 → 913 行、枚举、服务层的调用点与两处说明、两个测试文件、`voice.md`、本书的一句、基线（8 文件 +1472 / −72；不含基线 7 文件 +1465 / −65）；`23576a2`——钉子（3 文件 +25 / −5；不含基线 2 文件 +22 / −2）；`95a0173`——一轮评审的修正（7 文件 +134 / −48；不含基线 6 文件 +131 / −45；模块 913 → 939 行）；`47a6f4c`——二轮修正与走读总预算（4 文件 +156 / −41；不含基线 3 文件 +153 / −38；模块 939 → 998 行）；`7cc4988`——钉父边界检查、删不可达的检查（3 文件 +16 / −5）；`b077763`——删冗余的元素级非有限检查（1 文件、2 行删除；模块 994 行）；`990116d`——三轮评审后的修正（4 文件 +20 / −6）；`6190a7a`——四轮评审后的钉子（4 文件 +30 / −5；不含基线 3 文件 +27 / −2；模块 997 行）；`6017dc3`——五轮评审后的措辞（2 文件 +2 / −2）；`5160ef9`——五轮记录（1 文件 +13 / −5）。

**评审三轮——PASS（树 `f3fefc0`；P3 ×2、零 P1、零 P2；自报 14 次；44 个工具部件、15 条带工具的消息、共 16 条（`/tmp/opencode/t10-probe/recount-r3.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t10/oracle-round-3.md`（`wc -l` 69），与导出逐字节相同。它按四类清单（每个调用点的输入域、两个读数相乘的乘积、声明的大小与实际字节、走读的总量）把模块 hunted 了一遍，跑了五条单行探针（一条被安全网拒掉——动态拼的 shell 源——如实报了）、typecheck 与两文件 87 条；判两处删除成立（没有输入因此被接受或抛别的异常）；三十五行逐数成立。两条 P3，放行前都改掉：

1. **离谱但有限的值能到落库**：TimestampScale 取 2^64−1 配 Duration 1.0 → `duration_ms` 为 18446744073709；Cluster 时间戳 129 字节 → 一个 1032 位的估算；有限的 SamplingFrequency 1e300。评审者说插入会不会溢出取决于列的类型、它没读——主 Agent 读了：`voiceprint_orm.py` 的两列都是 `Integer`（32 位有符号），所以这条按 P2 对待。*已根修*：探测模型的两个字段按列的容量设上界 `PROBE_COLUMN_MAX`——一处守住所有容器的路径；两行损坏参数化修前红（两个 `DID NOT RAISE`）。
2. **两处入口的 Raises 漏了总预算的抛错**。*已补齐*。

修正由一个自洽提示词的实现者完成（导出 `impl9/`，32 条，报告在末条 `message-31`）：`.omo/handoff/t10/impl9-report.md`（`wc -l` 16，`REPORT:` 在首行）。提交 `990116d`；四个文件 103 → 105；覆盖门 4757 条；基线 262 文件 13219 / 1036；根门禁 0（`/tmp/opencode/t10-probe/gatesK/`）。**矩阵随之上界重跑**：加第 37 行；第 19 行的损坏参数化长到十九行；第 8 行的必红集合多一条服务用例、第 15 行多两条（5 → 6、3 → 5，`run11` 对 `run14`）——字节序错与采样率不移位会让数值离谱、现在被上界拒掉，那几条服务用例拿到的拒收原因随之变了。第十二跑与第十三跑两行与预填不符（都是这两处）；第十四跑与第十五跑三十六行全部一致、逐行红数相同（基线 89）。

它列为未核：行定义文件（第 19 行的必红列、锚点、撤行的注释）；二轮报告的其余部分（第 3、4 条发现、它对矩阵行的复述、它的未核清单）；`impl6-report.md` 与 `impl7-report.md` 的正文；`gatesH/`、`gatesI/`、`gatesJ/` 里两个耗时日志之外的日志与 95 → 103、4753 → 4755 的计数；`duration_ms` / `sample_rate_hz` 的列类型与插入路径（主 Agent 此后读了、改了）；格式事实（mp4a 的偏移、EBML vint 的长度、pydantic 的 `ValidationError` 基类）来自记忆、没读规范；其余测试正文与另外三个 voiceprint 测试文件。

**评审四轮——FAIL（树 `19810b7`；窄——只确认三轮 PASS 之后的修正；P2 ×1、P3 ×1、零 P1；自报 8 次；22 个工具部件、7 条带工具的消息、共 8 条（`/tmp/opencode/t10-probe/recount-r4.log`）；结论不在末条的第一行——第 2 行到第 96 行是推理块（里面还有一份草稿），`VERDICT: FAIL` 在第 97 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t10/oracle-round-4.md`（`wc -l` 151），与导出逐字节相同。它判修正成立（上界覆盖七处构造点、两行用例各钉一个上界、两处 Raises 补齐、三十六行逐数成立），并用三条单行探针证明。两条发现，每条对载体核实后处理：

1. **P2——本书写「第 8 行与第 15 行的必红集合各多两条服务用例」不真**：第 8 行多一条（5 → 6）、第 15 行多两条（3 → 5），与本书自己的表也不一致。*已改准*。
2. **P3——上界的注释只说了嗅探那一条路径**：WAV 头与裸 PCM 两条路径在嗅探之外构造模型，校验错误以 pydantic 的英文消息原样逃出 `probe_audio`、由服务层的 `except ValueError` 接住——结果仍是 `PAYLOAD_INVALID`，但注释与 `probe_audio` 的 Raises 没说清，且这两条路径的行为变化（超出列容量的 WAV 采样率 / 声明采样率现在被拒）记录没带。*处置*（主 Agent 自己改——位置已知、量很小）：注释与 Raises 改准；两条路径各补一条用例钉住上界（WAV 头内采样率 3 000 000 000；裸 PCM 声明采样率 3 000 000 000——前者要手写 fmt 块，构造器算出的 byte rate 会溢出）；§2.4 补上这两条路径的行为变化。提交 `6190a7a`；四个文件 105 → 107；覆盖门 4759 条；基线 262 文件 13219 / 1038；根门禁 0（`/tmp/opencode/t10-probe/gatesL/`）。矩阵第 37 行随之四个红；第十六跑与第十七跑三十六行全部一致、逐行红数相同（基线 91）。

它列为未核：129 字节的 Cluster 时间戳是读出来判的、没探；`run12` / `run13` 的不符明细只读了两条汇总与第 8 / 15 行；`run15` 的逐行只以 md5 与 `run14` 相同确认；`gatesK/` 的根门禁与 lint / 注释门 / docs-truth / 文案钉日志；第 37 与 19 行之外的锚点、服务用例构造器之外的正文、API 的 schema 有没有给声明的裸 PCM 采样率设上界；pydantic 的 `ValidationError` 基类（探针显示了效果、没读源码）；本书第 1–73 行里除状态句与 §2.4 之外的；`impl9/` 其余 31 条；`docs/LEDGER.md` 与 `docs/backend/voice.md`；`4757`、`13219 / 1036` 与 `105 passed` 是从日志读的。

**评审五轮——FAIL（树 `3a6034a`；窄——只确认四轮的两条修正；P2 ×1、P3 ×2、零 P1；自报 8 次；26 个工具部件、9 条带工具的消息、共 10 条（`/tmp/opencode/t10-probe/recount-r5.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t10/oracle-round-5.md`（`wc -l` 64），与导出逐字节相同。它判四轮的修正成立——注释与 Raises 对着嗅探的 `try` 与服务层的 `except`、两行用例各钉自己那条路径（`row-37.log` 里上界去掉时两条都 `DID NOT RAISE`）、手写的 WAV 头走到了构造模型那一步（`byte_rate` 与 `block_align` 被解出来但从不校验）、改准的那句对着 `run11` 与 `run14`——并用两条单行探针证明。三条发现，每条对载体核实后处理——都是改字，主 Agent 自己改的：

1. **P2——§4.2 第 15 行的括注说「两条服务用例随之红」不真**：多出来的是一条探测层用例与一条服务用例（`row-15.log`）；四轮评审说第 15 行多两条服务用例，正是被这句括注带偏的。*已改准*。
2. **P3——四轮的未核清单少抄一项**（「`4757`、`13219 / 1036` 与 `105 passed` 是从日志读的」这个保留）。*已补上*。
3. **P3——注释与 Raises 里那句一律按 payload_invalid 拒收说过了头**：容器字节配 WAV 系 MIME 时嗅探返回空、分派去量裸 PCM、并不拒——这是 §2.4 写明的残留，到达列的值仍受上界约束。*已改准*为「容器 MIME 下」（提交 `6017dc3`，2 文件、只改字；四个文件 107；门禁全 0；根门禁 0）。

**矩阵在措辞修正之后重跑。** 执行器先拒了一次——书改了没提交、树不干净（拒绝得对）；提交之后第十八跑与第十九跑三十六行全部一致、逐行红数与第十六 / 十七跑相同（`/tmp/opencode/t10-probe/run18/`、`run19/`；基线 91）。

它列为未核：`_wav_bytes` 与它算出的 byte rate 为什么会溢出——手写的字节是照用例取的；第 8 行在上界之前的必红集合（`run11` 只有汇总行，「多一条服务用例」靠的是 `run12` 的 `UNEXPECTED`）；`row-{8,15,37}.log` 是执行器的工作日志、按汇总而不是时间戳归到第十六 / 十七跑；`R` 的身份取自 `row-15.log`、不是映射表；`gatesL/` 的注释门 / docs-truth / doc-counts / todo 日志与「根门禁 0」只看了最后一行、没复跑；除服务层之外还有没有别的 `probe_audio` 调用方、API 的 schema 有没有给声明的裸 PCM 采样率设上界（四轮带过来的）；pydantic 的 `ValidationError` 基类（探针的回溯显示了效果、没读源码）；本书第 1–73 行与 154–193 行里点名的之外、`docs/LEDGER.md`、`docs/backend/voice.md` 五行之外；没跑 pytest、门禁、矩阵执行器与 `verify-slice`。

**评审二轮——FAIL（树 `5dac5eb`；P1 ×2、P2 ×1、P3 ×1；自报 14 次；32 个工具部件、9 条带工具的消息、共 10 条（`/tmp/opencode/t10-probe/recount-r2.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t10/oracle-round-2.md`（`wc -l` 96），与导出逐字节相同。它核了一轮的九条修正、矩阵的七行新行与三十一行逐数、一轮记录的每个数，跑了 typecheck 与两文件 79 条，并用四条单行探针喂畸形载荷。四条发现，每条对载体核实后处理：

1. **P1——TimestampScale 是无界 uint，`Duration × TimestampScale` 的乘积溢出**（129 字节的 `0xFF` 体 → `int too large to convert to float`；2^64−1 配 1e300 → `cannot convert float infinity to integer`）。一轮的守卫只看了 Duration 自己。*已根修*：体宽于 8 字节抛、乘积非有限抛；损坏参数化加两行。
2. **P1——截断的载荷保留声明的大小、走读不比实际字节**：`_ebml_float` 量的是声明宽度、不是实际切片 → `struct.error`。*已根修*：Segment 的声明终点超出实际字节抛、浮点量实际切片；损坏参数化加两行（`webm-cut-in-tracks` 修前已绿——自然布局的截断本来就响——照实记）；修正实现者按最小修法另加的子元素体超出实际字节检查后来被矩阵证明不可达、已删（见下）。
3. **P2——EBML 头没有 DocType 也被接受**（文档串与本书都说必须是 webm / matroska）。*已根修*：缺 DocType 抛；损坏参数化加一行。
4. **P3——`impl4-report.md` 的几处行号是它最后一次编辑之前的**。留存件是实现者的原话、与导出逐字节相同，不改；本书「交付的行」是 HEAD 的（评审者核过：当时全部成立）。行定义文件里陈旧的提交 6c0de35 那一句已改。

二轮修正由一个自洽提示词的实现者完成（导出 `impl5/`，35 条，报告在末条 `message-34`；`message-31` 里有一份草稿）：`.omo/handoff/t10/impl5-report.md`（`wc -l` 18，`REPORT:` 在第 5 行）——每处先红后绿，红线如实；四个文件 95 → 100；门禁全 0。主 Agent 整读 diff 后按四类清单（每个调用点的输入域、两个读数相乘的乘积、声明的大小与实际字节、走读的总量）复核——前两轮的清单只看了第一类，这是漏掉两条 P1 的原因。

**走读总预算——主 Agent 量的。** 评审者把三种走读在字节上限下的最坏耗时列为未核；主 Agent 量了 MP4（§2.8）：每层的上界管不住总量。*已根修*（一个自洽提示词的实现者；导出 `impl6/`，31 条，报告在末条 `message-30`）：`.omo/handoff/t10/impl6-report.md`（`wc -l` 19，`REPORT:` 在第 5 行）——`_WALK_MAX_TOTAL = 40_000`、`_WalkBudget`、两个走读函数与三个助手带预算参数；用例「塞满空 box 的 MP4」修前 `DID NOT RAISE`、修后抛；复量 0.020 秒（主 Agent 0.021）；四个文件 101。

**矩阵加行时量出两处。** （一）主 Agent 让实现者补一行去钉子元素体超出实际字节那道检查，它**用变异证明报了负结果**（`.omo/handoff/t10/impl7-report.md`，`wc -l` 10，结论在首行；导出 `impl7/` 33 条、`message-32`）：Segment 大小未知时 `segment_end` 就是文件尾，父边界检查数值相同、先响；EBML 头走读里那道检查能挡的每种情形都有别的检查也会拒——它事实上不可达。它加的行 `webm-cut-in-duration-unknown-segment`（构造器开关 `segment_size_unknown`）钉的是父边界检查；四个文件 102。（二）真正管用的父边界检查此前没有任何用例钉着（元素声明超出父元素但没超出文件——去掉它文件照量）。*处置*（`.omo/handoff/t10/impl8-report.md`，`wc -l` 61，`REPORT:` 在第 27 行——前面 25 行是推理块；导出 `impl8/` 31 条、`message-30`）：删那两行不可达的检查、`_ebml_children` 的 Raises 改回只说父边界；构造器开关 `segment_size_short` 与行 `webm-info-overflows-segment`——变异（父边界检查关掉）下恰这一行 `DID NOT RAISE`、其余 49 条绿；四个文件 103。提交 `7cc4988`。

**第八跑的零红——再删一处。** 第 26 行（Duration 元素级的非有限检查去掉）零红：乘积检查在它后面——无穷大或 NaN 乘上 TimestampScale 仍非有限，必然被接住。等价变异；主 Agent 自己删了那两行（两行删除、位置已知：`b077763`；四个文件 103、门禁全 0），撤第 26 行；第 33 行（乘积检查去掉）从此连带 `webm-duration-inf` 也红（两行）。

**矩阵随二轮修正重跑。** 加五行（32–36）、第 11 / 12 / 13 行的锚点随代码改形；第八跑（`run8/`，三十六行）两行与预填不符（第 19 行的损坏参数化长到十七行、还多了总预算用例；第 26 行零红）；第九跑（`run9/`，三十五行）一行（第 33 行的集合）；第十跑与第十一跑三十五行全部一致、逐行红数相同（基线 87）。二轮之后的门禁（`gatesH/`、`gatesI/`、`gatesJ/`）：typecheck 241 文件；lint；注释门 0；docs-truth；doc-counts；文案钉 71；覆盖门 4755 条；根门禁 0；基线 262 文件 13219 / 1036。

它列为未核：第 2 条的自然布局（Info 在前）是从代码推的、没探；WebM / OGG / MP4 走读在字节上限下的最坏耗时（MP4 此后由主 Agent 量了）；`VoiceprintAudioProbeModel` 的校验器（负的 Duration）；没被 `95a0173` 改动的几处未重读；执行器怎么应用锚点；`gatesF/probe_fixed.log` 的 MP3 那行；既有的 WAV / 裸 PCM 用例、服务用例的构造器之外的正文与另外三个测试文件；格式事实来自记忆、没读规范；扫描里与 T10 无关的 `4096` 命中。

**评审一轮——FAIL（树 `0e15dab`；P1 ×2、P2 ×3、P3 ×4；自报 14 次；28 个工具部件、7 条带工具的消息、共 8 条（`/tmp/opencode/t10-probe/recount-r1.log`）；结论在末条的第一行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t10/oracle-round-1.md`（`wc -l` 108），与导出逐字节相同。它整读了模块（913 行）、核了矩阵四份日志、五份报告的每个数、交付的每一行，自己跑了 typecheck 与实验脚本。九条发现，每条对载体核实后处理：

1. **P1——WebM 的浮点元素宽度不是 4 或 8 字节时抛 `struct.error`**：逃出嗅探（只接 `ValueError`），不会被映射成 `PAYLOAD_INVALID`。*已根修*：`_ebml_float` 对宽度设守卫；损坏参数化加两行（元素体 2 字节、5 字节）。
2. **P1——无穷大的 Duration / SamplingFrequency 抛 `OverflowError`**：同一条逃逸路。*已根修*：两处 `math.isfinite` 守卫；损坏参数化加两行。
3. **P2——MP3 的版本 / 采样率锁在接受之前**：垃圾里另一个采样率的假帧头会锁死链、让真帧全部冲突；文档串与本书说的都是「首个被接受的帧」。*已根修*：锁移到两个接受分支之下；垃圾用例的假帧头改成 48000 赫兹——锁得太早时该用例在旧代码上红（抛冲突）。
4. **P2——三处文档串漏了末页负 granule 记估这一情形**。*已改准*（探测函数、模块文档串、枚举的来源语义）。
5. **P2——本书「`message-3` 与 `message-4` 都以 `DESIGN:` 起」不真**：`message-3` 是 527 行、只有推理块、没有报告的未完成消息。*已改准*（钉点与设计那一段，一次写出也照实改了）。
6. **P3——MP4 音频轨没有 mdhd 时时长回落到别的轨**。*已根修*：抛；损坏参数化加一行（视频在前、音频轨没有 mdhd）。
7. **P3——OGG 末页内截断被量成精确**。*已根修*：BOS 流没有走到 EOS 就用尽字节 → 抛；损坏参数化加一行。
8. **P3——测试导入私有常量、两处文档串写了 4096**。*已改准*：常量公开为 `WALK_MAX_ELEMENTS` 并进 `__all__` 与 `voice.md` 的名字列；两处文档串改成「超过健全上界」。
9. **P3——MP3 扫描对被拒候选没有上界**。*已量、已根修*：1 MiB 的 `0xFF` 垃圾 0.453 秒 → 加 `MP3_MAX_CANDIDATES` 后 0.036 秒（§2.8）；新用例：垃圾前缀后接三帧 → 抛。

修正由一个自洽提示词的实现者一次做完（导出 `impl4/`，74 条，报告在末条 `message-69`）：`.omo/handoff/t10/impl4-report.md`（`wc -l` 36，`REPORT:` 在第 7 行——前面 5 行是推理块）——每处先红后绿，红线如实（`struct.error: unpack requires a buffer of 4 bytes`、`OverflowError: cannot convert float infinity to integer`、`Failed: DID NOT RAISE ValueError`）；它记了三处假设：第 1 条的「两行」读成宽度 2 与 5；第 7 条的行用三页构造器（两页的构造器截断后本来就没有非负 granule、修前已抛、红不了）；第 9 条的新用例只断言抛（嗅探把具体消息统一成 MIME 不符）。四个文件 95 passed（88 + 7）；门禁全 0；覆盖门 4747 条；基线 262 文件 13219 / 1035。主 Agent 整读了修正的 diff，并按畸形输入会抛什么这条线把模块里所有会抛非 `ValueError` 的调用点过了一遍（WAV 的 `unpack` 有长度守卫、OGG 的 `unpack_from` 有页头长度守卫、MP3 的表索引先校验、BMFF 的 largesize 与 box 边界有守卫、mdhd 有长度守卫、EBML 读 ID / 大小有越界检查、浮点宽度与非有限值现在有守卫、TimestampScale 永不为零）——没再找到漏网的。**两条 P1 是主 Agent 整读首稿时漏掉的**（只顾帧与页的逻辑、没逐个分支问输入域）。

**矩阵随修正重跑。** 加七行（25–31）；第 7 行与第 11 行的锚点随代码改形；第 19 行的损坏参数化从四行长到十行、还多了垃圾前缀用例。第五跑（`/tmp/opencode/t10-probe/run5/`）只有第 19 行与预填不符（主 Agent 的改写没落上）；第六跑与第七跑三十一行全部一致、逐行红数相同（基线 79）。

它列为未核：第 1、2 条没经 `probe_audio` 复现（读出来的——修正实现者用红线复现了）；`design/message-3` 闭合标记之后有没有 `DESIGN:`（主 Agent 核了：没有——527 行止于闭合标记）；§6 里没点名的几道门的日志与修前基线；`_validate_sample` 的 diff 之外、第 23 行在服务文件里的锚点、每个锚点是否恰命中一次；既有的 WAV / 裸 PCM 服务用例与另外三个测试文件的正文；格式事实来自记忆、没读规范。

**真实文件的通过没做。** 这台机器没有任何编码器（`/tmp/opencode/t10-probe/encoders.log`）；装不装 ffmpeg 由用户定。构造器与分析器同源于设计咨询记忆的格式事实——所以主 Agent 的探针另写了一套构造器作交叉验证，四个解析器对两套构造器量出的值相同。

**评审六轮——PASS（树 `b4660ea`；窄——只确认五轮的三条措辞修正、记录与最终树上的矩阵；P3 ×1、零 P1、零 P2；自报 7 次；19 个工具部件、6 条带工具的消息、共 7 条（`/tmp/opencode/t10-probe/recount-r6.log`）；结论不在末条的第一行——第 2 行到第 145 行是推理块，`VERDICT: PASS` 在第 146 行；末条 `git status --porcelain` 为空）。** 报告照原样存自会话末条：`.omo/handoff/t10/oracle-round-6.md`（`wc -l` 192），与导出逐字节相同。它判五轮的三条修正成立：拒收的范围对四条路径逐一为真（容器 MIME 下的容器 → 嗅探接住后拒；WAV 头与裸 PCM → 原样抛出、服务层接住；容器字节配 WAV 系 MIME → 量成裸 PCM、不拒——§2.4 写明的残留）；§4.2 第 15 行对着 `row-15.log` 的五个 id；抄过来的清单八项全在；最终树上的矩阵 `run16` 至 `run19` 四份逐字节相同；五轮记录逐句成立。一条 P3：两段状态句把只改注释的 `6017dc3` 归在钉子里——*已改准*（「五轮措辞」）。它列为未核：执行器在脏树上的那次拒绝没有载体——主 Agent 如实记：被拒绝的那份日志被随后的成功重跑覆盖了，只留在会话的命令输出里；`run18` / `run19` 的锚点核对日志；`gatesM/` 的注释门 / docs-truth / doc-counts / todo / typecheck / 核对脚本日志；`_sniff_container` 的 `except` 没重读（取自它的文档串与 `row-15.log`）；`row-15.log` 的五个 id 读自 `FAILED` 行、不是回溯；`oracle-round-4.md` 只读第 136–153 行、本书第 181–203 行没读（阅读器截在 180 行）；没跑 pytest、门禁、矩阵执行器与 `verify-slice`。

**通过轮。** 第六次派出，评审树 `b4660ea`；六轮里三轮与六轮 PASS、一轮 / 二轮 / 四轮 / 五轮 FAIL。代码缺陷在前三轮修完——四条 P1——两轮各两条非 `ValueError` 的异常逃出嗅探；后三轮只剩措辞与记录。

**已核。**（`/tmp/opencode/t10-probe/`：`probe_pre.log`、`recount-design.log`、`refs_check.py`、`encoders.log`、`exploit_mp3.py`、`mp3_cost.py`、`mp4_cost.py` 与各自的日志、`gatesB/` 至 `gatesM/`、`run1/` 至 `run19/`、`recount-r1.log` 至 `recount-r6.log`、`reports-identical.log`、`impl1/`、`impl1-run2/`、`impl1-run3/`、`impl3/` 至 `impl9/`、`design/`、`inquiry/`、`oracle1/` 至 `oracle6/`；行定义与装配器在 `.omo/handoff/t10/`。）
