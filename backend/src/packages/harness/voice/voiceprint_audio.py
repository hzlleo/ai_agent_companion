"""voice 域音频探测 Unit——WAV 头 / 裸 PCM / MP3·OGG·WebM·MP4 容器头探测（零外部依赖）。

设计边界（锁定）：五种形态一律以实测为准；容器结构非法 / 截断 / 与声明
MIME 不符抛 ``ValueError``，不回落声明值。

    - **WAV（RIFF/WAVE）**：遍历 ``fmt `` / ``data`` 块，从头部实测
      采样率、声道、位深与数据长度，换算时长；头非法 / 缺块 / 数据段
      截断抛 ``ValueError``（服务层映射为样本拒收）；
    - **裸 PCM**：``audio/wav`` 系 MIME 但载荷无 RIFF 头时，按声明采样
      率与字节长度换算时长（单声道 16 位假设——工程内语音通道的上行
      形态）；
    - **容器头**（MP3 / OGG / WebM / MP4）：自容器结构实测——MP3 数
      Layer III 帧（候选帧头数受 ``MP3_MAX_CANDIDATES`` 约束；采样率
      自帧头精确读出）；OGG 取 BOS 流末个非负
      granule（Opus 固定 48000 并扣除 pre_skip）；WebM 取 Info 的
      Duration 与 Tracks 音轨采样率（缺 Duration 时自末 Cluster 时间戳
      合成下界）；MP4 取 mdhd 时长与 stsd/mp4a 采样率、声道；BMFF /
      EBML 走读的元素总数另有上界。数帧 /
      走页各有上界（``MP3_MAX_SCAN_FRAMES`` / ``OGG_MAX_SCAN_PAGES``）：
      到上界（或 WebM 缺 Duration、BOS 流末页 granule 为负）时时长为
      可证下界，记 ``container_estimate``；其余 ``container_header``
      （采样率一律精确）；
    - **不符拒收**：嗅探到的容器与声明 MIME 家族不符（如 MP3 字节声明
      ``audio/wav``）、RIFF 与容器 MIME 不符、容器 MIME 下无任何容器
      魔数——一律抛 ``ValueError``（声明的 MIME 是向量提供方与磁盘
      命名的依据）；裸 PCM 语义不变（非 RIFF 字节配 WAV 系 MIME 且无
      解析器认出时仍按声明采样率换算）。

实测优先于声明：同一载荷的声明与实测不一致时，服务层的时长 / 采样率
门槛与落库元数据均采用实测值。
"""

from __future__ import annotations

import math
import struct

from packages.harness.voice.voiceprint_models import (
    VoiceprintAudioProbeModel,
    VoiceprintAudioProbeSource,
)

__all__ = [
    "MP3_MAX_CANDIDATES",
    "MP3_MAX_SCAN_FRAMES",
    "OGG_MAX_SCAN_PAGES",
    "RAW_PCM_BYTES_PER_SAMPLE",
    "RAW_PCM_CHANNELS",
    "WALK_MAX_ELEMENTS",
    "probe_audio",
]

#: 裸 PCM 换算假设（字节/采样——16 位）与声道数（单声道）。
RAW_PCM_BYTES_PER_SAMPLE: int = 2
RAW_PCM_CHANNELS: int = 1

#: WAV 系 MIME（无 RIFF 头时按裸 PCM 解释）。
_WAV_MIME_TYPES: frozenset[str] = frozenset({"audio/wav", "audio/x-wav", "audio/wave"})

#: 容器家族 ↔ 声明 MIME 映射（嗅探家族 ≠ 声明家族即拒收）。
_CONTAINER_MIME_FAMILIES: dict[str, str] = {
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/ogg": "ogg",
    "audio/webm": "webm",
    "audio/mp4": "mp4",
    "audio/x-m4a": "mp4",
}

#: MP3 数帧走读上界（44.1kHz 下 ≥ 522 秒）——到上界时长记可证下界。
MP3_MAX_SCAN_FRAMES: int = 20_000

#: MP3 候选帧头检查上界（被接受的与被拒的一并计数——防 0xFF 垃圾
#: 逐字节耗尽事件循环）。
MP3_MAX_CANDIDATES: int = 80_000

#: OGG 走页上界——到上界时长取末 granule 记可证下界。
OGG_MAX_SCAN_PAGES: int = 20_000

#: BMFF / EBML 走读的元素数健全上界（防畸形 box / 元素环）。
WALK_MAX_ELEMENTS: int = 4096

#: 一次探测内走读的元素总数上界（每层各有上界之外，总量也设上界——
#: 防塞满空 box 的载荷；按实测每个元素约 0.45 微秒，最坏约 18 毫秒）。
_WALK_MAX_TOTAL: int = 40_000


class _WalkBudget:
    """一次探测内可走读的元素总数预算。"""

    __slots__ = ("_label", "_remaining")

    def __init__(self, label: str) -> None:
        """初始化预算：记超额信息前缀，余量从总额起扣。

        Args:
            label: 超额信息前缀（``f"{label}总数超过健全上界"``）。
        """
        self._label = label
        self._remaining = _WALK_MAX_TOTAL

    def spend(self, count: int) -> None:
        """扣除一层走读的元素数；累计余量为负即超总额。

        Args:
            count: 本层走读的元素数。

        Raises:
            ValueError: 累计元素总数超过健全上界。
        """
        self._remaining -= count
        if self._remaining < 0:
            raise ValueError(f"{self._label}总数超过健全上界")

_RIFF_MAGIC = b"RIFF"
_WAVE_MAGIC = b"WAVE"
_WAV_HEADER_MIN_BYTES = 12
#: PCM（1）与 IEEE float（3）——语音样本的合法 WAV 编码。
_WAV_AUDIO_FORMATS: frozenset[int] = frozenset({1, 3})


def _probe_wav_header(audio: bytes) -> VoiceprintAudioProbeModel:
    """解析 RIFF/WAVE 头并换算实测元数据。

    Args:
        audio: 完整音频字节（RIFF 魔数已确认）。

    Returns:
        实测元数据（``source=wav_header``）。

    Raises:
        ValueError: 头长度不足 / 非 WAVE / 缺 ``fmt `` 或 ``data`` 块 /
            ``fmt `` 块过短 / 编码或位深非法 / 数据段长度超出实际字节
            （截断头）。
    """
    if len(audio) < _WAV_HEADER_MIN_BYTES or audio[8:12] != _WAVE_MAGIC:
        raise ValueError("WAV 头非法：缺少 RIFF/WAVE 魔数")
    offset = 12
    fmt: tuple[int, int, int, int, int, int] | None = None
    data_start: int | None = None
    data_size: int | None = None
    while offset + 8 <= len(audio):
        chunk_id = audio[offset : offset + 4]
        size = int.from_bytes(audio[offset + 4 : offset + 8], "little")
        body_start = offset + 8
        if chunk_id == b"fmt ":
            if size < 16 or body_start + 16 > len(audio):
                raise ValueError("WAV fmt 块过短或截断")
            fmt = struct.unpack("<HHIIHH", audio[body_start : body_start + 16])
        elif chunk_id == b"data":
            data_start = body_start
            data_size = size
        if fmt is not None and data_start is not None:
            break
        offset = body_start + size + (size & 1)
    if fmt is None:
        raise ValueError("WAV 缺少 fmt 块")
    if data_start is None or data_size is None:
        raise ValueError("WAV 缺少 data 块")
    audio_format, channels, sample_rate_hz, _byte_rate, _block_align, bits = fmt
    if audio_format not in _WAV_AUDIO_FORMATS:
        raise ValueError(f"WAV 编码不支持：audio_format={audio_format}")
    if channels < 1 or sample_rate_hz <= 0 or bits <= 0:
        raise ValueError("WAV fmt 字段非法：声道 / 采样率 / 位深须为正")
    if data_start + data_size > len(audio):
        raise ValueError("WAV data 段截断：声明长度超出实际字节")
    bytes_per_frame = channels * (bits // 8)
    if bytes_per_frame <= 0:
        raise ValueError("WAV 位深非法：不足一字节")
    frames = data_size // bytes_per_frame
    return VoiceprintAudioProbeModel(
        duration_ms=frames * 1000 // sample_rate_hz,
        sample_rate_hz=sample_rate_hz,
        channels=channels,
        source=VoiceprintAudioProbeSource.WAV_HEADER,
    )


def _probe_raw_pcm(audio: bytes, sample_rate_hz: int) -> VoiceprintAudioProbeModel:
    """按声明采样率与字节长度换算裸 PCM 时长（单声道 16 位假设）。

    Args:
        audio: 裸 PCM 字节。
        sample_rate_hz: 声明采样率（换算依据）。

    Returns:
        实测元数据（``source=raw_pcm``；采样率非法时时长记 0，交由服务
        层的采样率门槛拒收）。
    """
    if sample_rate_hz <= 0:
        return VoiceprintAudioProbeModel(
            duration_ms=0,
            sample_rate_hz=sample_rate_hz,
            channels=RAW_PCM_CHANNELS,
            source=VoiceprintAudioProbeSource.RAW_PCM,
        )
    bytes_per_second = sample_rate_hz * RAW_PCM_CHANNELS * RAW_PCM_BYTES_PER_SAMPLE
    return VoiceprintAudioProbeModel(
        duration_ms=len(audio) * 1000 // bytes_per_second,
        sample_rate_hz=sample_rate_hz,
        channels=RAW_PCM_CHANNELS,
        source=VoiceprintAudioProbeSource.RAW_PCM,
    )


#: MP3 Layer III 比特率表（kbps——表内位置 = 帧头 4 比特索引 − 1）。
_MP3_BITRATES_V1_LAYER3: tuple[int, ...] = (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_MP3_BITRATES_V2_LAYER3: tuple[int, ...] = (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
_MP3_RATES_V1: tuple[int, ...] = (44_100, 48_000, 32_000)
_MP3_RATES_V2: tuple[int, ...] = (22_050, 24_000, 16_000)
_MP3_RATES_V25: tuple[int, ...] = (11_025, 12_000, 8_000)


def _mp3_skip_id3v2(audio: bytes) -> int:
    """跳过连续 ID3v2 标签（syncsafe 大小 + 页脚标志，至多 4 个），返回扫描起点。

    Args:
        audio: 完整音频字节。

    Returns:
        首个可能帧位置（O(1) 跳过——几兆的标签从不被逐字节扫描）。

    Raises:
        ValueError: 标签头截断 / 大小非法（非 syncsafe）/ 声明大小超出
            实际字节。
    """
    pos = 0
    for _ in range(4):
        if audio[pos : pos + 3] != b"ID3":
            break
        if len(audio) - pos < 10:
            raise ValueError("MP3 ID3v2 标签头截断")
        flags = audio[pos + 5]
        size_bytes = audio[pos + 6 : pos + 10]
        if any(byte > 0x7F for byte in size_bytes):
            raise ValueError("MP3 ID3v2 标签大小非法（非 syncsafe）")
        size = (size_bytes[0] << 21) | (size_bytes[1] << 14) | (size_bytes[2] << 7) | size_bytes[3]
        pos += 10 + size + (10 if flags & 0x10 else 0)
        if pos > len(audio):
            raise ValueError("MP3 ID3v2 标签截断：声明大小超出实际字节")
    return pos


def _mp3_frame_fields(audio: bytes, pos: int) -> tuple[int, int, int, int, int, int, int] | None:
    """解析 pos 处候选帧头；非法形态返回 None。

    Args:
        audio: 完整音频字节。
        pos: 候选帧头位置。

    Returns:
        ``(版本, 采样率索引, 采样率, 每帧采样数, 帧长, 声道数, 填充)``
        七元组；同步字缺失 / 版本 01 / 非 Layer III / 自由或非法比特率 /
        非法采样率索引时 None。
    """
    if pos + 4 > len(audio) or audio[pos] != 0xFF:
        return None
    byte1 = audio[pos + 1]
    byte2 = audio[pos + 2]
    byte3 = audio[pos + 3]
    if byte1 & 0xE0 != 0xE0:
        return None
    version = (byte1 >> 3) & 0x03
    layer = (byte1 >> 1) & 0x03
    bitrate_index = (byte2 >> 4) & 0x0F
    rate_index = (byte2 >> 2) & 0x03
    padding = (byte2 >> 1) & 0x01
    mode = (byte3 >> 6) & 0x03
    if version == 0x01 or layer != 0x01 or rate_index == 0x03 or bitrate_index in (0x00, 0x0F):
        return None
    if version == 0x03:
        sample_rate = _MP3_RATES_V1[rate_index]
        bitrate_kbps = _MP3_BITRATES_V1_LAYER3[bitrate_index - 1]
        samples_per_frame = 1152
        length = 144 * bitrate_kbps * 1000 // sample_rate + padding
    else:
        sample_rate = _MP3_RATES_V2[rate_index] if version == 0x02 else _MP3_RATES_V25[rate_index]
        bitrate_kbps = _MP3_BITRATES_V2_LAYER3[bitrate_index - 1]
        samples_per_frame = 576
        length = 72 * bitrate_kbps * 1000 // sample_rate + padding
    channels = 1 if mode == 3 else 2
    return version, rate_index, sample_rate, samples_per_frame, length, channels, padding


def _probe_mp3_header(audio: bytes) -> VoiceprintAudioProbeModel:
    """MP3 容器头探测：逐帧计数 Layer III 帧得时长（帧链逐帧校验）。

    版本 / 采样率自首个被接受的帧锁定；一帧仅在其 ``pos + 帧长`` 处是同
    版本 / 采样率的合法帧头、或恰为扫描终点时被接受（杀掉载荷内假同步）。
    数帧到 :data:`MP3_MAX_SCAN_FRAMES` 上界时时长为累计下界
    （``container_estimate``），否则精确（``container_header``）。

    Args:
        audio: 完整音频字节。

    Returns:
        实测元数据（采样率自帧头精确读出；声道取自首帧通道模式）。

    Raises:
        ValueError: ID3v2 标签非法 / 截断；无任何合法帧链成立；候选帧头
            过多；已锁定帧链后出现版本 / 采样率冲突的合法帧头。
    """
    scan_start = _mp3_skip_id3v2(audio)
    scan_end = len(audio)
    if scan_end >= 128 and audio[scan_end - 128 : scan_end - 125] == b"TAG":
        scan_end -= 128
    locked: tuple[int, int] | None = None
    rate_hz = 0
    channels = 1
    samples_total = 0
    frames = 0
    candidates = 0
    search_from = scan_start
    while frames < MP3_MAX_SCAN_FRAMES:
        index = audio.find(b"\xff", search_from, scan_end)
        if index == -1:
            break
        candidates += 1
        if candidates > MP3_MAX_CANDIDATES:
            raise ValueError("MP3 帧链校验失败：候选帧头过多")
        search_from = index + 1
        fields = _mp3_frame_fields(audio, index)
        if fields is None:
            continue
        version, rate_index, sample_rate, samples_per_frame, length, frame_channels, _pad = fields
        if locked is not None and (version, rate_index) != locked:
            raise ValueError("MP3 帧头版本 / 采样率与已锁定帧链冲突")
        if index + length > scan_end:
            continue
        if index + length == scan_end:
            frames += 1
            samples_total += samples_per_frame
            search_from = index + length
            if locked is None:
                locked = (version, rate_index)
                rate_hz = sample_rate
                channels = frame_channels
            continue
        successor = _mp3_frame_fields(audio, index + length)
        if successor is None:
            continue
        if (successor[0], successor[1]) != (version, rate_index):
            raise ValueError("MP3 帧头版本 / 采样率与已锁定帧链冲突")
        frames += 1
        samples_total += samples_per_frame
        search_from = index + length
        if locked is None:
            locked = (version, rate_index)
            rate_hz = sample_rate
            channels = frame_channels
    if frames == 0:
        raise ValueError("MP3 帧链校验失败：无合法 Layer III 帧")
    source = VoiceprintAudioProbeSource.CONTAINER_HEADER
    if frames >= MP3_MAX_SCAN_FRAMES:
        source = VoiceprintAudioProbeSource.CONTAINER_ESTIMATE
    return VoiceprintAudioProbeModel(
        duration_ms=samples_total * 1000 // rate_hz,
        sample_rate_hz=rate_hz,
        channels=channels,
        source=source,
    )


def _probe_ogg_header(audio: bytes) -> VoiceprintAudioProbeModel:
    """OGG 容器头探测：前向走页，取 BOS 流末个非负 granule 换算时长。

    首页须为 BOS 且携带 Vorbis（采样率自识别头读出）或 Opus（输出采样率
    固定 48000、时长扣除 pre_skip）；其余编解码器、断链、无非负 granule
    抛 ``ValueError``。走页到 :data:`OGG_MAX_SCAN_PAGES` 上界或 BOS 流
    末页 granule 为负时时长取末 granule 记可证下界（``container_estimate``），
    否则精确。

    Args:
        audio: 完整音频字节。

    Returns:
        实测元数据（链式流只量首个逻辑流）。

    Raises:
        ValueError: 页头 / 段表 / 正文截断；页链在 EOS 前截断；首页非 BOS；
            编解码器不支持；BOS 流无非负 granule。
    """
    if len(audio) < 27 or audio[:4] != b"OggS":
        raise ValueError("OGG 页头非法：缺 OggS 魔数")
    pos = 0
    bos_serial: int | None = None
    last_granule: int | None = None
    bos_final_negative = False
    bos_eos = False
    rate_hz = 0
    channels = 1
    pre_skip = 0
    is_opus = False
    pages = 0
    while pos + 27 <= len(audio) and pages < OGG_MAX_SCAN_PAGES:
        if audio[pos : pos + 4] != b"OggS":
            raise ValueError("OGG 页链断裂")
        _version, header_type, granule, serial, _seq, _crc, nseg = struct.unpack_from(
            "<BBqIIiB", audio, pos + 4
        )
        lacing_start = pos + 27
        if lacing_start + nseg > len(audio):
            raise ValueError("OGG 段表截断：超出实际字节")
        lacing = audio[lacing_start : lacing_start + nseg]
        body_len = sum(lacing)
        body_start = lacing_start + nseg
        if body_start + body_len > len(audio):
            raise ValueError("OGG 页正文截断")
        body = audio[body_start : body_start + body_len]
        if bos_serial is None:
            if not header_type & 0x02:
                raise ValueError("OGG 首页非 BOS")
            if body[:7] == b"\x01vorbis":
                if len(body) < 16:
                    raise ValueError("OGG Vorbis 识别头截断")
                channels = body[11]
                rate_hz = int.from_bytes(body[12:16], "little")
            elif body[:8] == b"OpusHead":
                if len(body) < 12:
                    raise ValueError("OGG Opus 识别头截断")
                channels = body[9]
                pre_skip = int.from_bytes(body[10:12], "little")
                rate_hz = 48_000
                is_opus = True
            else:
                raise ValueError("OGG 编解码器不支持（仅 Vorbis / Opus）")
            bos_serial = serial
        elif serial == bos_serial:
            bos_final_negative = granule < 0
            if granule >= 0:
                last_granule = granule
        pages += 1
        if serial == bos_serial and header_type & 0x04:
            bos_eos = True
            break
        pos = body_start + body_len
    if not bos_eos and pages < OGG_MAX_SCAN_PAGES:
        raise ValueError("OGG 页链在 EOS 之前截断")
    if rate_hz <= 0:
        raise ValueError("OGG 识别头采样率非法")
    if last_granule is None:
        raise ValueError("OGG BOS 流无非负 granule：时长不可测")
    if is_opus:
        duration_ms = max(0, (last_granule - pre_skip) * 1000 // 48_000)
    else:
        duration_ms = last_granule * 1000 // rate_hz
    source = VoiceprintAudioProbeSource.CONTAINER_HEADER
    if pages >= OGG_MAX_SCAN_PAGES or bos_final_negative:
        source = VoiceprintAudioProbeSource.CONTAINER_ESTIMATE
    return VoiceprintAudioProbeModel(
        duration_ms=duration_ms,
        sample_rate_hz=rate_hz,
        channels=max(1, channels),
        source=source,
    )


def _bmff_children(audio: bytes, start: int, end: int, budget: _WalkBudget) -> list[tuple[bytes, int, int]]:
    """ISO-BMFF 直接子 box 走读：返回（类型, 载荷起点, 载荷终点）列表。

    支持 largesize（size=1 → 64 位）与 size=0（至父边界）；每层至多
    :data:`WALK_MAX_ELEMENTS` 个 box，每个 box 须完整落在父边界内且
    大小 ≥ 头长。

    Args:
        audio: 完整音频字节。
        start: 父区域起点。
        end: 父区域终点。
        budget: 本次探测共用的元素总数预算（本层走读即记一笔）。

    Returns:
        直接子 box 列表（不递归）。

    Raises:
        ValueError: largesize 头截断；box 大小非法 / 超出父边界；box 数
            超过健全上界。
    """
    boxes: list[tuple[bytes, int, int]] = []
    pos = start
    while pos + 8 <= end:
        if len(boxes) >= WALK_MAX_ELEMENTS:
            raise ValueError("MP4 box 数超过健全上界")
        size = int.from_bytes(audio[pos : pos + 4], "big")
        kind = audio[pos + 4 : pos + 8]
        header_len = 8
        if size == 1:
            if pos + 16 > end:
                raise ValueError("MP4 largesize 头截断")
            size = int.from_bytes(audio[pos + 8 : pos + 16], "big")
            header_len = 16
        elif size == 0:
            size = end - pos
        if size < header_len or pos + size > end:
            raise ValueError("MP4 box 大小非法或超出父边界")
        boxes.append((kind, pos + header_len, pos + size))
        pos += size
    budget.spend(len(boxes))
    return boxes


def _mp4_mdhd_duration_ms(audio: bytes, start: int, end: int) -> int:
    """从 mdhd（FullBox）读媒体时长：``ticks × 1000 // timescale`` 向下取整。

    Args:
        audio: 完整音频字节。
        start: mdhd 载荷起点（版本字节起）。
        end: mdhd 载荷终点。

    Returns:
        实测时长毫秒（v0 / v1 布局皆支持）。

    Raises:
        ValueError: 载荷截断；版本不支持；timescale 非法。
    """
    body = audio[start:end]
    if len(body) < 4:
        raise ValueError("MP4 mdhd 载荷截断")
    version = body[0]
    if version == 0:
        if len(body) < 20:
            raise ValueError("MP4 mdhd v0 载荷截断")
        timescale = int.from_bytes(body[12:16], "big")
        ticks = int.from_bytes(body[16:20], "big")
    elif version == 1:
        if len(body) < 32:
            raise ValueError("MP4 mdhd v1 载荷截断")
        timescale = int.from_bytes(body[20:24], "big")
        ticks = int.from_bytes(body[24:32], "big")
    else:
        raise ValueError(f"MP4 mdhd 版本不支持：{version}")
    if timescale <= 0:
        raise ValueError("MP4 mdhd timescale 非法")
    return ticks * 1000 // timescale


def _mp4_audio_entry(audio: bytes, start: int, end: int, budget: _WalkBudget) -> tuple[int, int] | None:
    """从 minf→stbl→stsd 的首个 ``mp4a`` 读采样率（16.16 定点）与声道数。

    Args:
        audio: 完整音频字节。
        start: minf 载荷起点。
        end: minf 载荷终点。
        budget: 本次探测共用的元素总数预算（本层走读即记一笔）。

    Returns:
        (采样率赫兹, 声道数) 二元组；本 minf 无 ``mp4a``（如视频轨）时
        None。

    Raises:
        ValueError: stsd 载荷截断；样本项截断；版本 2 样本项。
    """
    for kind1, start1, end1 in _bmff_children(audio, start, end, budget):
        if kind1 != b"stbl":
            continue
        for kind2, start2, end2 in _bmff_children(audio, start1, end1, budget):
            if kind2 != b"stsd":
                continue
            entries_start = start2 + 8
            if entries_start + 8 > end2:
                raise ValueError("MP4 stsd 载荷截断")
            for kind3, entry_start, entry_end in _bmff_children(audio, entries_start, end2, budget):
                if kind3 != b"mp4a":
                    continue
                if entry_end - entry_start < 36:
                    raise ValueError("MP4 mp4a 样本项截断")
                box_base = entry_start - 8
                entry_version = int.from_bytes(audio[box_base + 16 : box_base + 18], "big")
                if entry_version >= 2:
                    raise ValueError("MP4 版本 2 样本项不支持")
                channels = int.from_bytes(audio[box_base + 24 : box_base + 26], "big")
                rate_fixed = int.from_bytes(audio[box_base + 32 : box_base + 36], "big")
                return rate_fixed >> 16, max(1, channels)
    return None


def _probe_iso_bmff_header(audio: bytes) -> VoiceprintAudioProbeModel:
    """MP4（ISO-BMFF）容器头探测：mdhd 得时长，stsd/mp4a 得采样率与声道。

    顶层按大小走读（``mdat`` 一步跳过——``moov`` 在尾的文件不多花一分）；
    ``moov`` 内 ``mvex``（分片流）或版本 2 样本项抛 ``ValueError``。

    Args:
        audio: 完整音频字节（``audio[4:8] == b"ftyp"`` 已由嗅探确认）。

    Returns:
        实测元数据（时长 × 1000 // timescale 向下取整）。

    Raises:
        ValueError: 缺 moov / mdhd / mp4a；分片流；box 走读越界。
    """
    if len(audio) < 8 or audio[4:8] != b"ftyp":
        raise ValueError("MP4 头非法：缺 ftyp")
    budget = _WalkBudget("MP4 box ")
    moov: tuple[int, int] | None = None
    for kind, box_start, box_end in _bmff_children(audio, 0, len(audio), budget):
        if kind == b"moov":
            moov = (box_start, box_end)
            break
    if moov is None:
        raise ValueError("MP4 缺 moov box")
    duration_ms: int | None = None
    rate_hz = 0
    channels = 1
    for kind, _moov_start, _moov_end in _bmff_children(audio, moov[0], moov[1], budget):
        if kind == b"mvex":
            raise ValueError("MP4 为分片流（mvex）：时长不可测")
    for kind, moov_start, moov_end in _bmff_children(audio, moov[0], moov[1], budget):
        if kind != b"trak":
            continue
        track_ms: int | None = None
        audio_entry: tuple[int, int] | None = None
        for kind2, trak_start, trak_end in _bmff_children(audio, moov_start, moov_end, budget):
            if kind2 != b"mdia":
                continue
            for kind3, mdia_start, mdia_end in _bmff_children(audio, trak_start, trak_end, budget):
                if kind3 == b"mdhd" and track_ms is None:
                    track_ms = _mp4_mdhd_duration_ms(audio, mdia_start, mdia_end)
                elif kind3 == b"minf" and audio_entry is None:
                    audio_entry = _mp4_audio_entry(audio, mdia_start, mdia_end, budget)
        if audio_entry is not None:
            rate_hz, channels = audio_entry
            if track_ms is None:
                raise ValueError("MP4 音频轨缺 mdhd：时长不可测")
            duration_ms = track_ms
            break
    if duration_ms is None:
        raise ValueError("MP4 缺 mdhd：时长不可测")
    if rate_hz <= 0:
        raise ValueError("MP4 无音频样本轨（mp4a）：采样率不可测")
    return VoiceprintAudioProbeModel(
        duration_ms=duration_ms,
        sample_rate_hz=rate_hz,
        channels=channels,
        source=VoiceprintAudioProbeSource.CONTAINER_HEADER,
    )


#: WebM（EBML）元素 ID（Matroska 语义）。
_EBML_ID_DOCTYPE = 0x4282
_EBML_ID_SEGMENT = 0x18538067
_EBML_ID_INFO = 0x1549A966
_EBML_ID_TIMESTAMP_SCALE = 0x2AD7B1
_EBML_ID_DURATION = 0x4489
_EBML_ID_TRACKS = 0x1654AE6B
_EBML_ID_TRACK_ENTRY = 0xAE
_EBML_ID_TRACK_TYPE = 0x83
_EBML_ID_AUDIO = 0xE1
_EBML_ID_SAMPLING_FREQUENCY = 0xB5
_EBML_ID_CHANNELS = 0x9F
_EBML_ID_CLUSTER = 0x1F43B675
_EBML_ID_TIMESTAMP = 0xE7
_EBML_ID_SIMPLE_BLOCK = 0xA3
_EBML_ID_BLOCK = 0xA0

#: 合法 DocType 值域。
_WEBM_DOCTYPES: frozenset[bytes] = frozenset({b"webm", b"matroska"})


def _ebml_read_id(data: bytes, pos: int) -> tuple[int, int] | None:
    """读 EBML ID vint（保留标记位）：返回（ID, 总长）；越界返回 None。

    Args:
        data: 完整数据。
        pos: 起始位置。

    Returns:
        (ID 值, vint 总长) 二元组；首字节为 0 或越界时 None。
    """
    if pos >= len(data):
        return None
    first = data[pos]
    if first == 0:
        return None
    length = 8 - first.bit_length() + 1
    if pos + length > len(data):
        return None
    return int.from_bytes(data[pos : pos + length], "big"), length


def _ebml_read_size(data: bytes, pos: int) -> tuple[int, int] | None:
    """读 EBML 大小 vint（去标记位）：返回（大小, 总长）；全一 = 未知记 −1。

    Args:
        data: 完整数据。
        pos: 起始位置。

    Returns:
        (大小, vint 总长) 二元组；大小 −1 表示未知（全一）；越界时 None。
    """
    marked = _ebml_read_id(data, pos)
    if marked is None:
        return None
    raw, length = marked
    value = raw & ((1 << (7 * length)) - 1)
    if value == (1 << (7 * length)) - 1:
        return -1, length
    return value, length


def _ebml_children(audio: bytes, start: int, end: int, budget: _WalkBudget) -> list[tuple[int, int, int]]:
    """走读 EBML 父元素的直接子元素：返回（ID, 载荷起点, 载荷终点）列表。

    Args:
        audio: 完整音频字节。
        start: 父区域起点。
        end: 父区域终点。
        budget: 本次探测共用的元素总数预算（本层走读即记一笔）。

    Returns:
        直接子元素列表（不递归；未知大小的子元素不支持）。

    Raises:
        ValueError: ID / 大小非法或未知；子元素体超出父边界或实际字节
            （截断）；元素数超过健全上界。
    """
    children: list[tuple[int, int, int]] = []
    pos = start
    while pos < end:
        if len(children) >= WALK_MAX_ELEMENTS:
            raise ValueError("WebM 元素数超过健全上界")
        id_read = _ebml_read_id(audio, pos)
        if id_read is None:
            raise ValueError("WebM 元素 ID 非法")
        eid, id_len = id_read
        size_read = _ebml_read_size(audio, pos + id_len)
        if size_read is None or size_read[0] < 0:
            raise ValueError("WebM 元素大小非法或未知")
        size, size_len = size_read
        body_start = pos + id_len + size_len
        if body_start + size > end:
            raise ValueError("WebM 元素体超出父边界")
        if body_start + size > len(audio):
            raise ValueError("WebM Segment 超出实际字节：截断")
        children.append((eid, body_start, body_start + size))
        pos = body_start + size
    budget.spend(len(children))
    return children


def _ebml_uint(audio: bytes, start: int, end: int) -> int:
    """读 EBML 无符号整数元素体（大端）。"""
    return int.from_bytes(audio[start:end], "big")


def _ebml_float(audio: bytes, start: int, end: int) -> float:
    """读 EBML 浮点元素体（4 或 8 字节大端）。"""
    body = audio[start:end]
    width = len(body)
    if width not in (4, 8):
        raise ValueError("WebM 浮点元素宽度非法（须 4 或 8 字节）")
    fmt = ">d" if width == 8 else ">f"
    return float(struct.unpack(fmt, body)[0])


def _webm_cluster_span(audio: bytes, start: int, end: int, budget: _WalkBudget) -> tuple[int, int]:
    """读 Cluster 的（Timestamp, 块最大相对时间码）——均按 TimestampScale 单位。

    Args:
        audio: 完整音频字节。
        start: Cluster 载荷起点。
        end: Cluster 载荷终点。
        budget: 本次探测共用的元素总数预算（本层走读即记一笔）。

    Returns:
        (时间戳, SimpleBlock/Block 子元素最大 int16 相对时间码) 二元组。

    Raises:
        ValueError: 块体截断。
    """
    timestamp = 0
    max_rel: int | None = None
    for eid, body_start, body_end in _ebml_children(audio, start, end, budget):
        if eid == _EBML_ID_TIMESTAMP:
            timestamp = _ebml_uint(audio, body_start, body_end)
        elif eid in (_EBML_ID_SIMPLE_BLOCK, _EBML_ID_BLOCK):
            track_vint = _ebml_read_id(audio, body_start)
            if track_vint is None or body_start + track_vint[1] + 3 > body_end:
                raise ValueError("WebM 块体截断")
            rel = int.from_bytes(
                audio[body_start + track_vint[1] : body_start + track_vint[1] + 2],
                "big",
                signed=True,
            )
            max_rel = rel if max_rel is None else max(max_rel, rel)
    return timestamp, max_rel if max_rel is not None else 0


def _webm_audio_track(audio: bytes, start: int, end: int, budget: _WalkBudget) -> tuple[int, int] | None:
    """在 Tracks 内找首个音频轨（TrackType=2），返回（采样率, 声道数）；无则 None。

    Args:
        audio: 完整音频字节。
        start: Tracks 载荷起点。
        end: Tracks 载荷终点。
        budget: 本次探测共用的元素总数预算（本层走读即记一笔）。

    Returns:
        (采样率赫兹, 声道数) 二元组；无 TrackType=2 的轨时 None。

    Raises:
        ValueError: 采样率非法。
    """
    for eid, entry_start, entry_end in _ebml_children(audio, start, end, budget):
        if eid != _EBML_ID_TRACK_ENTRY:
            continue
        track_type: int | None = None
        rate_hz = 8_000
        channels = 1
        for child_id, child_start, child_end in _ebml_children(audio, entry_start, entry_end, budget):
            if child_id == _EBML_ID_TRACK_TYPE:
                track_type = _ebml_uint(audio, child_start, child_end)
            elif child_id == _EBML_ID_AUDIO:
                for audio_id, audio_start, audio_end in _ebml_children(audio, child_start, child_end, budget):
                    if audio_id == _EBML_ID_SAMPLING_FREQUENCY:
                        frequency = _ebml_float(audio, audio_start, audio_end)
                        if not math.isfinite(frequency):
                            raise ValueError("WebM 采样率非有限值")
                        rate_hz = round(frequency)
                    elif audio_id == _EBML_ID_CHANNELS:
                        channels = _ebml_uint(audio, audio_start, audio_end)
        if track_type == 2 and rate_hz > 0:
            return rate_hz, max(1, channels)
    return None


def _probe_webm_header(audio: bytes) -> VoiceprintAudioProbeModel:
    """WebM（EBML）容器头探测：Info Duration 精确；缺 Duration 从末 Cluster 合成下界。

    EBML 头须含 DocType 且为 ``webm`` / ``matroska``；Info 与 Tracks 须出现在
    首个 Cluster 之前且存在音频轨（TrackType=2）；时长 = Duration ×
    TimestampScale ÷ 10⁶（毫秒）——无 Duration（直播 / MediaRecorder 形态）
    时取末 Cluster 时间戳加其块最大相对时间码，记 ``container_estimate``。

    Args:
        audio: 完整音频字节（EBML 魔数已由嗅探确认）。

    Returns:
        实测元数据。

    Raises:
        ValueError: DocType 缺失或不支持；TimestampScale 体过宽或
            Duration × TimestampScale 乘积超出可表示范围；Segment / 元素体
            超出实际字节（截断）；Segment 缺 Info / Tracks；Cluster 先于
            Info / Tracks；无音频轨；既无 Duration 也无 Cluster；元素走读
            越界。
    """
    if len(audio) < 4 or audio[:4] != b"\x1a\x45\xdf\xa3":
        raise ValueError("WebM 头非法：缺 EBML 魔数")
    magic = _ebml_read_id(audio, 0)
    if magic is None or magic[0] != 0x1A45DFA3:
        raise ValueError("WebM 头非法：EBML ID 非法")
    header_size = _ebml_read_size(audio, magic[1])
    if header_size is None or header_size[0] < 0 or magic[1] + header_size[1] + header_size[0] > len(audio):
        raise ValueError("WebM EBML 头截断")
    header_end = magic[1] + header_size[1] + header_size[0]
    budget = _WalkBudget("WebM 元素 ")
    saw_doctype = False
    for eid, body_start, body_end in _ebml_children(audio, magic[1] + header_size[1], header_end, budget):
        if eid == _EBML_ID_DOCTYPE:
            saw_doctype = True
            if audio[body_start:body_end] not in _WEBM_DOCTYPES:
                raise ValueError("WebM DocType 不支持（仅 webm / matroska）")
    if not saw_doctype:
        raise ValueError("WebM EBML 头缺 DocType")
    segment_id = _ebml_read_id(audio, header_end)
    if segment_id is None or segment_id[0] != _EBML_ID_SEGMENT:
        raise ValueError("WebM 缺 Segment 元素")
    segment_size = _ebml_read_size(audio, header_end + segment_id[1])
    if segment_size is None:
        raise ValueError("WebM Segment 大小非法")
    segment_body_start = header_end + segment_id[1] + segment_size[1]
    if segment_size[0] >= 0 and segment_body_start + segment_size[0] > len(audio):
        raise ValueError("WebM Segment 超出实际字节：截断")
    segment_end = len(audio) if segment_size[0] < 0 else segment_body_start + segment_size[0]
    scale_ns = 1_000_000
    duration: float | None = None
    audio_track: tuple[int, int] | None = None
    clusters: list[tuple[int, int]] = []
    saw_cluster = False
    saw_info = False
    saw_tracks = False
    for eid, body_start, body_end in _ebml_children(audio, segment_body_start, segment_end, budget):
        if eid == _EBML_ID_INFO:
            saw_info = True
            if saw_cluster:
                raise ValueError("WebM Info 出现在首个 Cluster 之后")
            for child_id, child_start, child_end in _ebml_children(audio, body_start, body_end, budget):
                if child_id == _EBML_ID_TIMESTAMP_SCALE:
                    if child_end - child_start > 8:
                        raise ValueError("WebM TimestampScale 非法")
                    scale_ns = _ebml_uint(audio, child_start, child_end) or 1_000_000
                elif child_id == _EBML_ID_DURATION:
                    duration = _ebml_float(audio, child_start, child_end)
        elif eid == _EBML_ID_TRACKS:
            saw_tracks = True
            if saw_cluster:
                raise ValueError("WebM Tracks 出现在首个 Cluster 之后")
            audio_track = _webm_audio_track(audio, body_start, body_end, budget)
        elif eid == _EBML_ID_CLUSTER:
            saw_cluster = True
            if not saw_info or not saw_tracks:
                raise ValueError("WebM Cluster 出现在 Info / Tracks 之前")
            if duration is None:
                clusters.append(_webm_cluster_span(audio, body_start, body_end, budget))
    if not saw_info or not saw_tracks:
        raise ValueError("WebM Segment 缺 Info 或 Tracks")
    if audio_track is None:
        raise ValueError("WebM 无音频轨")
    rate_hz, channels = audio_track
    source = VoiceprintAudioProbeSource.CONTAINER_HEADER
    if duration is not None:
        if not math.isfinite(duration):
            raise ValueError("WebM Duration 非有限值")
        total_ns = duration * scale_ns
        if not math.isfinite(total_ns):
            raise ValueError("WebM Duration 超出可表示范围")
        duration_ms = int(total_ns) // 1_000_000
    else:
        if not clusters:
            raise ValueError("WebM 既无 Duration 也无 Cluster：时长不可测")
        last_timestamp, max_rel = clusters[-1]
        duration_ms = (last_timestamp + max_rel) * scale_ns // 1_000_000
        source = VoiceprintAudioProbeSource.CONTAINER_ESTIMATE
    return VoiceprintAudioProbeModel(
        duration_ms=duration_ms,
        sample_rate_hz=rate_hz,
        channels=channels,
        source=source,
    )


def _sniff_container(audio: bytes) -> tuple[str, VoiceprintAudioProbeModel] | None:
    """按魔数嗅探并解析容器：返回（家族, 实测元数据）；不认识 / 解析失败返回 None。

    Args:
        audio: 完整音频字节。

    Returns:
        ``(家族, 探测元数据)`` 二元组；魔数不在或容器结构非法 / 截断时
        None（由调用方按声明 MIME 决定裸 PCM 或拒收）。
    """
    try:
        if audio[:3] == b"ID3":
            return "mp3", _probe_mp3_header(audio)
        if audio[:4] == b"OggS":
            return "ogg", _probe_ogg_header(audio)
        if len(audio) >= 8 and audio[4:8] == b"ftyp":
            return "mp4", _probe_iso_bmff_header(audio)
        if audio[:4] == b"\x1a\x45\xdf\xa3":
            return "webm", _probe_webm_header(audio)
        if len(audio) >= 2 and audio[0] == 0xFF and audio[1] & 0xE0 == 0xE0:
            # 裸帧同步起头的 MP3：仅在帧链逐帧校验通过时才算认出。
            return "mp3", _probe_mp3_header(audio)
    except ValueError:
        return None
    return None


def probe_audio(
    audio: bytes,
    *,
    content_type: str,
    declared_sample_rate_hz: int = 0,
) -> VoiceprintAudioProbeModel:
    """探测音频实测元数据（WAV 头 / 裸 PCM / 四类容器头）。

    Args:
        audio: 解码后的音频字节。
        content_type: 上传方声明的 MIME 类型。
        declared_sample_rate_hz: 上传方声明的采样率（仅裸 PCM 换算依据）。

    Returns:
        实测元数据（来源见 :class:`VoiceprintAudioProbeModel`）。

    Raises:
        ValueError: 载荷带 RIFF 魔数但 WAV 结构非法 / 截断，或 RIFF 与声明
            MIME 家族不符；容器结构非法 / 截断（MP3 帧链不成立、OGG 编解码
            器不支持或页链断裂、WebM 缺 Info / 音轨、MP4 缺 moov / mdhd /
            mp4a 或分片流）；嗅探到的容器与声明 MIME 家族不符；容器 MIME
            下无任何容器魔数（服务层映射为 PAYLOAD_INVALID 拒收）。
    """
    normalized_type = content_type.strip().lower()
    if audio[:4] == _RIFF_MAGIC:
        wav_probe = _probe_wav_header(audio)
        if normalized_type not in _WAV_MIME_TYPES:
            raise ValueError(f"WAV 容器与声明 MIME {normalized_type} 不符")
        return wav_probe
    sniffed = _sniff_container(audio)
    if sniffed is not None:
        family, probe = sniffed
        if _CONTAINER_MIME_FAMILIES.get(normalized_type) != family:
            raise ValueError(
                f"容器 {family} 与声明 MIME {normalized_type} 不符"
            )
        return probe
    if normalized_type in _WAV_MIME_TYPES:
        return _probe_raw_pcm(audio, declared_sample_rate_hz)
    raise ValueError(f"声明 MIME {normalized_type} 但音频载荷无任何可识别容器头")
