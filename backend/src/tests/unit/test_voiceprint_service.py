"""声纹服务测试——同意闸 / 注册 / 校验 / 删除 / 撤回 / 保存期 / 人格隔离。

覆盖面：默认关闭配置；同意授予（版本校验 / 幂等）与撤回（清样本留凭证）；
注册（最小样本数 / 实测时长 / 实测采样率 / 类型 / 字节 / 重复哈希 / 向量
维度）；校验（命中 / 阈值下 / 实测短音频拒识 / 无样本）；声明撒谎被实测
拒绝；档案删除幂等；保存期清理；人格 × 发送者隔离；失败路径文件回滚。
"""

from __future__ import annotations

import base64
import json
import struct
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import packages.harness.voice.voiceprint_orm as voiceprint_orm  # noqa: F401  模型注册副作用导入（共享建表）
from packages.harness.core import time_utils
from packages.harness.core.errors import BusinessException, ErrorCode
from packages.harness.persona.service import bind_persona_context
from packages.harness.voice.voiceprint_models import (
    VOICEPRINT_CONSENT_TEXT_VERSION,
    VoiceprintConsentGrantDTO,
    VoiceprintEnrollRequestDTO,
    VoiceprintRejectReason,
    VoiceprintSampleUploadModel,
    VoiceprintSettings,
    VoiceprintVerifyReason,
    VoiceprintVerifyRequestDTO,
)
from packages.harness.voice.voiceprint_orm import VoiceprintConsentRow, VoiceprintSampleRow
from packages.harness.voice.voiceprint_service import VoiceprintService

#: 测试人格上下文轴（PersonaMixin 无外键——任意字符串 ID 即隔离轴）。
PERSONA_A = "vp-alpha"
PERSONA_B = "vp-beta"
SENDER = "user-1"


def _wav_bytes(
    seed: bytes,
    *,
    duration_ms: int = 2000,
    sample_rate_hz: int = 16000,
    channels: int = 1,
) -> bytes:
    """构造真实 WAV 载荷（RIFF/fmt/data 头 + 确定性 PCM 数据段）。

    Args:
        seed: 数据段填充种子（同种子同载荷——哈希去重 / 向量映射用）。
        duration_ms: 数据段时长（毫秒——头内真实值）。
        sample_rate_hz: 采样率（赫兹——头内真实值）。
        channels: 声道数。

    Returns:
        完整 WAV 字节。
    """
    frames = max(1, sample_rate_hz * duration_ms // 1000)
    data_length = frames * channels * 2
    payload = (seed * (data_length // len(seed) + 1))[:data_length]
    block_align = channels * 2
    byte_rate = sample_rate_hz * block_align
    fmt_block = struct.pack(
        "<HHIIHH", 1, channels, sample_rate_hz, byte_rate, block_align, 16
    )
    data_block = b"data" + struct.pack("<I", len(payload)) + payload
    riff_size = 4 + 8 + len(fmt_block) + len(data_block)
    return (
        b"RIFF"
        + struct.pack("<I", riff_size)
        + b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt_block))
        + fmt_block
        + data_block
    )


#: MP3 Layer III 比特率表（kbps——表内位置 = 帧头 4 比特索引 − 1）。
_MP3_V1_L3_KBPS: tuple[int, ...] = (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_MP3_V2_L3_KBPS: tuple[int, ...] = (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)


def _mp3_frame_header(kbps_index: int, *, mpeg2: bool, rate_48k: bool = False) -> bytes:
    """构造合法 MPEG Layer III 帧头（MPEG 1 44100Hz / rate_48k 时 48000Hz / MPEG 2 22050Hz，单声道，无 CRC）。"""
    byte1 = 0xF3 if mpeg2 else 0xFB
    byte2 = ((kbps_index + 1) << 4) | ((1 << 2) if rate_48k else 0)
    return bytes((0xFF, byte1, byte2, 0xC0))


def _mp3_bytes(
    frames: int = 3,
    *,
    bits_per_frame: list[int] | None = None,
    mpeg2: bool = False,
    false_sync: bool = False,
    validated_false_sync: bool = False,
    leading_garbage: bool = False,
    junk_prefix: int = 0,
) -> bytes:
    """构造真实 MP3 载荷（ID3v2 标签内埋一个诱饵帧头 + 逐帧合法的 Layer III 帧链）。

    Args:
        frames: 帧数（MPEG 1 每帧 1152 采样 / 缺省 128kbps·44100Hz；MPEG 2 每帧 576 / 64kbps·22050Hz）。
        bits_per_frame: 每帧比特率 kbps（VBR 用；None = 全部缺省值）。
        mpeg2: True = MPEG 2 帧（22050Hz / 576 采样每帧）。
        false_sync: 在第二帧载荷内植入一个假同步头（应由逐帧校验排除）。
        validated_false_sync: 每帧载荷偏移 313 处植入 32kbps 假帧头——
            其帧长 104 恰落到下一真帧头位置（会被下一真帧头背书的假同步）。
        leading_garbage: 在 ID3 标签前放一段含假帧头的垃圾——假帧头是另一
            采样率（48000Hz）且其后继不是合法帧头，不得计入也不得锁定。
        junk_prefix: 无 ID3 标签，前缀该字节数的 0xFF 垃圾后直接接帧链
            （候选帧头数上界形态）。

    Returns:
        完整 MP3 字节。
    """
    # ID3v2 标签：syncsafe 大小 500 的标签体，体内偏移 187 处埋一个 96kbps
    # 合法帧头——其帧长 313 恰落到标签后的首帧头位置，跳过标签不生效就会
    # 多计一帧。
    kbps_table = _MP3_V2_L3_KBPS if mpeg2 else _MP3_V1_L3_KBPS
    frame_multiplier = 72 if mpeg2 else 144
    rate_hz = 22_050 if mpeg2 else 44_100
    kbps_default = 64 if mpeg2 else 128
    tag_body = bytearray(500)
    if not leading_garbage:
        decoy = _mp3_frame_header(6, mpeg2=False)
        tag_body[187 : 187 + len(decoy)] = decoy
    tag = b"ID3" + bytes([3, 0, 0, 0, 0, 3, 116]) + bytes(tag_body)
    kbps_list = bits_per_frame if bits_per_frame is not None else [kbps_default] * frames
    if junk_prefix:
        parts: list[bytes] = [b"\xff" * junk_prefix]
    else:
        parts = [tag]
    if leading_garbage:
        # 标签前 120 字节垃圾：起头两字节 0xFF 同步形态（Layer I，解析即拒）
        # 让裸帧同步嗅探认出 MP3；偏移 30 处埋一个 128kbps / 48000Hz 合法
        # 形态帧头——帧长 384 的后继落在全零标签体内，不构成合法帧链，
        # 不得计入也不得锁定帧链。
        garbage = bytearray(b"\x11" * 120)
        garbage[0:2] = b"\xff\xff"
        false_header = _mp3_frame_header(_MP3_V1_L3_KBPS.index(128), mpeg2=False, rate_48k=True)
        garbage[30 : 30 + len(false_header)] = false_header
        parts.insert(0, bytes(garbage))
    for index, kbps in enumerate(kbps_list):
        length = frame_multiplier * kbps * 1000 // rate_hz
        payload = bytearray(b"\x00" * (length - 4))
        if false_sync and index == 1:
            payload[6:10] = _mp3_frame_header(8, mpeg2=False)
        if validated_false_sync and index + 1 < frames:
            payload[309:313] = _mp3_frame_header(0, mpeg2=False)
        parts.append(_mp3_frame_header(kbps_table.index(kbps), mpeg2=mpeg2) + bytes(payload))
    return b"".join(parts)


def _ogg_page(header_type: int, granule: int, serial: int, seq: int, payload: bytes) -> bytes:
    """构造 OGG 页（27 字节页头 + lace 表 + 正文；≤255 字节正文单段直放）。"""
    header = (
        b"OggS"
        + bytes((0, header_type))
        + struct.pack("<qIIiB", granule, serial, seq, 0, 1)
        + bytes((len(payload) & 0xFF,))
    )
    return header + payload


def _ogg_vorbis_bytes(
    samples: int = 441,
    *,
    rate_hz: int = 44_100,
    channels: int = 1,
    corrupt: bool = False,
    final_negative_granule: bool = False,
) -> bytes:
    """构造真实 OGG Vorbis 载荷（BOS 识别头 + EOS 页，granule = 总采样数）。

    Args:
        samples: 总采样数（写入 EOS 页 granule——探测的时长依据）。
        rate_hz: 头内采样率（识别头 @12，LE u32）。
        channels: 头内声道数（识别头 @11）。
        corrupt: True = 识别头类型字节换成 0x03（注释头）——非法形态。
        final_negative_granule: True = EOS 页后再追加一页 granule −1
            （末页负 granule——时长为下界的形态）。

    Returns:
        完整 OGG 字节。
    """
    type_byte = 0x03 if corrupt else 0x01
    ident = (
        bytes((type_byte,)) + b"vorbis"
        + struct.pack("<IBI", 0, channels, rate_hz)
        + struct.pack("<iii", 0, 0, 0)
        + b"\x00\x01"
    )
    pages = _ogg_page(0x02, 0, 0x1234, 0, ident)
    if final_negative_granule:
        pages += _ogg_page(0x00, samples, 0x1234, 1, b"")
        pages += _ogg_page(0x04, -1, 0x1234, 2, b"")
    else:
        pages += _ogg_page(0x04, samples, 0x1234, 1, b"")
    return pages


def _ogg_opus_bytes(
    pcm_samples: int = 480,
    *,
    pre_skip: int = 312,
    input_rate_hz: int = 44_100,
    channels: int = 1,
) -> bytes:
    """构造真实 OGG Opus 载荷（OpusHead 内埋与 48000 无关的诱饵输入采样率）。

    Args:
        pcm_samples: 有效 PCM 采样数（granule = pcm_samples + pre_skip）。
        pre_skip: 头内 pre_skip（LE u16 @10——时长须扣除）。
        input_rate_hz: OpusHead 输入采样率（仅信息值——探测须固定 48000）。
        channels: 头内声道数（@9）。

    Returns:
        完整 OGG Opus 字节。
    """
    ident = (
        b"OpusHead"
        + bytes((1, channels))
        + struct.pack("<H", pre_skip)
        + struct.pack("<I", input_rate_hz)
        + struct.pack("<hB", 0, 0)
    )
    return (
        _ogg_page(0x02, 0, 0x4321, 0, ident)
        + _ogg_page(0x04, pcm_samples + pre_skip, 0x4321, 1, b"")
    )


def _ebml_vint(value: int) -> bytes:
    """编码 EBML 变长整数（首字节前置零定长、含标记位——ID 与大小共用）。"""
    length = 1
    while value >= (1 << (7 * length)):
        length += 1
    return (value | (1 << (7 * length))).to_bytes(length, "big")


def _ebml_uint_payload(value: int) -> bytes:
    """编码 EBML 无符号整数元素体（最小大端字节，非 vint）。"""
    return value.to_bytes(max(1, (value.bit_length() + 7) // 8), "big")


def _ebml_element(eid: int, payload: bytes) -> bytes:
    """构造一个 EBML 元素（ID 字节自带标记位直写 + 大小 vint + 元素体）。"""
    id_bytes = eid.to_bytes(max(1, (eid.bit_length() + 7) // 8), "big")
    return id_bytes + _ebml_vint(len(payload)) + payload


def _webm_bytes(
    *,
    duration_ms: int | None = 10,
    duration_body_width: int | None = None,
    duration_inf: bool = False,
    sampling_frequency_inf: bool = False,
    sampling_frequency_value: float | None = None,
    timestamp_scale_ns: int = 500_000,
    corrupt: bool = False,
    long_cluster: bool = False,
    omit_sampling_frequency: bool = False,
    timestamp_scale_body: bytes | None = None,
    duration_value: float | None = None,
    cut: int = 0,
    info_last: bool = False,
    omit_doctype: bool = False,
    segment_size_unknown: bool = False,
    segment_size_short: int = 0,
) -> bytes:
    """构造真实 WebM 载荷（EBML 头 + Segment/Info/Tracks；无 Duration 时两个 Cluster）。

    Args:
        duration_ms: Info Duration（毫秒，按 timestamp_scale_ns 折算成
            scale 单位写 float64；None = 不写 Duration——直播形态）。
        timestamp_scale_ns: TimestampScale 纳秒值（刻意写非缺省值——防止
            探测把它折叠成缺省 1_000_000 仍算对）。
        duration_body_width: Duration 元素体字节数（None = 标准 float64；
            非 None 时写该宽度的全零体——4/8 之外的宽度即非法形态）。
        duration_inf: True = Duration 元素体写 float64 +inf（非有限值形态）。
        sampling_frequency_inf: True = SamplingFrequency 元素体写 float64 +inf
            （非有限值形态）。
        sampling_frequency_value: SamplingFrequency 元素体直写的 float64 值
            （None = 按 44100.0 写；1e300 等非平常值形态）。
        corrupt: True = DocType 换成 mkvx——非法形态。
        long_cluster: True = 单一 Cluster 塞入超过健全上界的极小 SimpleBlock
            （长簇形态——有 Duration 时探测不得下走 Cluster）。
        omit_sampling_frequency: True = Audio 元素省略 SamplingFrequency
            （Matroska 缺省 8000Hz）。
        timestamp_scale_body: TimestampScale 元素体原始字节（None = 按
            timestamp_scale_ns 编码；非 None 时直写——129 字节全 0xFF、
            2⁶⁴−1 等超宽无符号形态）。
        duration_value: Duration 元素体直写的 float64 值（None = 按
            duration_ms 折算；1e300 等非平常值形态）。
        cut: 构造完成后从尾部截掉的字节数（声明大小保持原样——截断
            形态，落点须在末个元素的体内）。
        info_last: True = Segment 内 Tracks 先于 Info（缺省 Info 先——
            走读在 Tracks 处遇缓冲尽头）。
        omit_doctype: True = EBML 头不含 DocType（空头形态）。
        segment_size_unknown: True = Segment 大小写成未知的 8 字节 vint——直播 / MediaRecorder 形态。
        segment_size_short: Segment 声明的大小比实际载荷少这么多字节——子元素超出父边界。

    Returns:
        完整 WebM 字节。
    """
    doctype = b"mkvx" if corrupt else b"webm"
    ebml = _ebml_element(
        0x1A45DFA3,
        b"" if omit_doctype else _ebml_element(0x4282, doctype),
    )
    if timestamp_scale_body is not None:
        info_body = _ebml_element(0x2AD7B1, timestamp_scale_body)
    else:
        info_body = _ebml_element(0x2AD7B1, _ebml_uint_payload(timestamp_scale_ns))
    if duration_value is not None:
        info_body += _ebml_element(0x4489, struct.pack(">d", duration_value))
    elif duration_ms is not None:
        if duration_inf:
            info_body += _ebml_element(0x4489, struct.pack(">d", float("inf")))
        elif duration_body_width is not None:
            info_body += _ebml_element(0x4489, b"\x00" * duration_body_width)
        else:
            duration_units = duration_ms * 1_000_000 // timestamp_scale_ns
            info_body += _ebml_element(0x4489, struct.pack(">d", float(duration_units)))
    info = _ebml_element(0x1549A966, info_body)
    if omit_sampling_frequency:
        audio_body = b""
    elif sampling_frequency_inf:
        audio_body = _ebml_element(0xB5, struct.pack(">d", float("inf")))
    elif sampling_frequency_value is not None:
        audio_body = _ebml_element(0xB5, struct.pack(">d", sampling_frequency_value))
    else:
        audio_body = _ebml_element(0xB5, struct.pack(">d", 44_100.0))
    audio = _ebml_element(
        0xE1,
        audio_body + _ebml_element(0x9F, b"\x01"),
    )
    track = _ebml_element(0xAE, _ebml_element(0x83, b"\x02") + audio)
    tracks = _ebml_element(0x1654AE6B, track)
    segment_body = tracks + info if info_last else info + tracks
    if long_cluster:
        blocks = b"".join(_ebml_element(0xA3, b"\x81\x00\x00\x00") for _ in range(4200))
        segment_body += _ebml_element(0x1F43B675, _ebml_element(0xE7, _ebml_uint_payload(0)) + blocks)
    elif duration_ms is None:
        block = _ebml_element(0xA3, b"\x81" + struct.pack(">h", 0) + b"\x00" + b"\x00" * 4)
        last_block = _ebml_element(0xA3, b"\x81" + struct.pack(">h", 100) + b"\x00" + b"\x00" * 4)
        first = _ebml_element(0x1F43B675, _ebml_element(0xE7, _ebml_uint_payload(0)) + block)
        last = _ebml_element(0x1F43B675, _ebml_element(0xE7, _ebml_uint_payload(400)) + last_block)
        segment_body += first + last
    if segment_size_unknown:
        out = ebml + b"\x18\x53\x80\x67" + b"\x01\xff\xff\xff\xff\xff\xff\xff" + segment_body
    elif segment_size_short:
        out = ebml + b"\x18\x53\x80\x67" + _ebml_vint(len(segment_body) - segment_size_short) + segment_body
    else:
        out = ebml + _ebml_element(0x18538067, segment_body)
    return out[: len(out) - cut] if cut else out


def _mp4_bytes(
    samples: int = 441,
    *,
    rate_hz: int = 44_100,
    channels: int = 2,
    trailing_moov: bool = False,
    fragmented: bool = False,
    corrupt: bool = False,
    video_first: bool = False,
    audio_without_mdhd: bool = False,
    packed_boxes: tuple[int, int] | None = None,
) -> bytes:
    """构造真实 MP4 (ISO-BMFF) 载荷（ftyp + moov/mvhd + trak/mdia/mdhd + minf/stbl/stsd/mp4a）。

    Args:
        samples: mdhd 媒体时长（timescale 单位 = 采样数——探测的时长依据）。
        rate_hz: mp4a 采样率（16.16 定点写头）与 mdhd timescale。
        channels: mp4a 声道数（@+24）。
        trailing_moov: True = mdat 在 moov 之前（非 faststart 形态）。
        fragmented: True = moov 内加 mvex（分片流——须被拒收）。
        corrupt: True = mdhd 版本字节换成 1 但体保持 v0 尺寸——非法形态。
        video_first: True = moov 内先放一个视频 trak（timescale 30000——
            探测须取音频轨的 mdhd / mp4a）。
        audio_without_mdhd: True = 音频 trak 的 mdia 省略 mdhd（时长不可测
            的非法形态——探测须拒收而非回落他轨 mdhd）。
        packed_boxes: (空 trak 数, 每 trak 内空 mdia 数)——设置时 moov 在
            真实 trak 之前塞入这些只装空 ``mdia`` box 的 trak（走读须先
            遍历全部垃圾轨才到达真实轨——总量上界的靶形）。

    Returns:
        完整 MP4 字节。
    """

    def box(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", 8 + len(payload)) + kind + payload

    mdhd_version = 1 if corrupt else 0
    mdhd_body = (
        bytes((mdhd_version, 0, 0, 0))
        + b"\x00" * 8
        + struct.pack(">IIII", rate_hz, samples, 0, 0x55C40000)
    )
    mdhd = box(b"mdhd", mdhd_body)
    mp4a_body = (
        b"\x00" * 6
        + struct.pack(">H", 1)
        + b"\x00" * 8
        + struct.pack(">HH", channels, 16)
        + b"\x00" * 4
        + struct.pack(">I", rate_hz << 16)
        + b"\x00" * 4
        + b"esds"
    )
    mp4a = box(b"mp4a", mp4a_body)
    stsd = box(b"stsd", b"\x00\x00\x00\x00" + struct.pack(">I", 1) + mp4a)
    minf = box(b"minf", box(b"stbl", stsd))
    mdhd_part = b"" if audio_without_mdhd else mdhd
    mdia = box(b"mdia", mdhd_part + minf)
    trak = box(b"trak", mdia)
    mvhd = box(b"mvhd", b"\x00" * 12 + struct.pack(">IIII", rate_hz, samples, 0, 0x00010000) + b"\x00" * 80)
    moov_payload = mvhd + trak
    if packed_boxes is not None:
        packed_traks, packed_mdias = packed_boxes
        empty_mdia = struct.pack(">I", 8) + b"mdia"
        moov_payload = mvhd + box(b"trak", empty_mdia * packed_mdias) * packed_traks + trak
    if video_first:
        video_mdhd = box(b"mdhd", b"\x00\x00\x00\x00" + b"\x00" * 8 + struct.pack(">IIII", 30_000, 666, 0, 0x55C40000))
        video_mp4v = box(b"mp4v", b"\x00" * 6 + struct.pack(">H", 1) + b"\x00" * 16 + b"\x00" * 4 + b"avcC")
        video_stsd = box(b"stsd", b"\x00\x00\x00\x00" + struct.pack(">I", 1) + video_mp4v)
        video_minf = box(b"minf", box(b"stbl", video_stsd))
        video_trak = box(b"trak", box(b"mdia", video_mdhd + video_minf))
        moov_payload = mvhd + video_trak + trak
    if fragmented:
        moov_payload += box(b"mvex", box(b"trex", b"\x00" * 24))
    moov = box(b"moov", moov_payload)
    mdat = box(b"mdat", b"\x00" * 16)
    ftyp = box(b"ftyp", b"M4A " + struct.pack(">I", 0) + b"M4A ")
    return ftyp + mdat + moov if trailing_moov else ftyp + moov + mdat


class FakeEmbedding:
    """测试用说话人向量提供方（按音频字节映射向量）。"""

    def __init__(self) -> None:
        self.vectors: dict[bytes, list[float]] = {}
        self.calls: list[tuple[bytes, str, str]] = []
        self.failure: BusinessException | None = None

    async def embed(self, audio: bytes, filename: str, content_type: str) -> list[float]:
        """返回配置向量（未配置时缺省 [1, 0]）。"""
        self.calls.append((audio, filename, content_type))
        if self.failure is not None:
            raise self.failure
        return list(self.vectors.get(audio, [1.0, 0.0]))


class _RacingVoiceprintService(VoiceprintService):
    """首个样本落盘后插入并发胜者行（模拟预检窗口外的唯一键竞态）。"""

    def __init__(self, race_session: AsyncSession, **kwargs: Any) -> None:
        """初始化并保存竞态会话。"""
        super().__init__(**kwargs)
        self._race_session = race_session
        self._raced = False

    async def _write_sample_file(
        self, sender_id: str, digest: str, extension: str, audio: bytes
    ) -> Path:
        """落盘后在首个样本上补一条同哈希竞争行（提交时同批 flush 撞唯一键）。"""
        path = await super()._write_sample_file(sender_id, digest, extension, audio)
        if not self._raced:
            self._raced = True
            self._race_session.add(
                VoiceprintSampleRow(
                    sender_id=sender_id,
                    sample_path=str(path),
                    sample_sha256=digest,
                    duration_ms=2000,
                    sample_rate_hz=16000,
                    embedding=json.dumps([1.0, 0.0], ensure_ascii=False),
                    embedding_dim=2,
                )
            )
        return path


def _settings(**overrides: object) -> VoiceprintSettings:
    """构造已启用的测试配置（注册门槛收窄到便于覆盖的数值）。"""
    values: dict[str, object] = {
        "enabled": True,
        "embedding_base_url": "http://voiceprint.test",
        "min_samples": 2,
        "max_samples": 10,
        "max_batch_samples": 10,
        "min_sample_duration_ms": 1000,
        "min_verify_duration_ms": 800,
        "min_sample_rate_hz": 8000,
        "max_upload_bytes": 1_000_000,
        "retention_days": 30,
    }
    values.update(overrides)
    return VoiceprintSettings.model_validate(values)


def _sample(
    seed: bytes,
    *,
    duration_ms: int = 2000,
    sample_rate_hz: int = 16000,
    declared_duration_ms: int | None = None,
    declared_sample_rate_hz: int | None = None,
    content_type: str = "audio/wav",
) -> VoiceprintSampleUploadModel:
    """构造一条真实 WAV 注册样本（头内时长 / 采样率可声明撒谎对照）。

    Args:
        seed: PCM 数据段填充种子。
        duration_ms: 头内真实时长（毫秒）。
        sample_rate_hz: 头内真实采样率（赫兹）。
        declared_duration_ms: 上传方声明时长（None = 与头内一致）。
        declared_sample_rate_hz: 上传方声明采样率（None = 与头内一致）。
        content_type: 声明 MIME 类型。

    Returns:
        注册样本上传模型。
    """
    audio = _wav_bytes(
        seed, duration_ms=duration_ms, sample_rate_hz=sample_rate_hz
    )
    return VoiceprintSampleUploadModel(
        audio_base64=base64.b64encode(audio).decode("ascii"),
        content_type=content_type,
        duration_ms=duration_ms if declared_duration_ms is None else declared_duration_ms,
        sample_rate_hz=(
            sample_rate_hz
            if declared_sample_rate_hz is None
            else declared_sample_rate_hz
        ),
    )


async def _grant(service: VoiceprintService, session: AsyncSession, sender: str = SENDER) -> None:
    """铺底一条有效同意。"""
    await service.grant_consent(
        session, sender, VoiceprintConsentGrantDTO(consent_text_version=VOICEPRINT_CONSENT_TEXT_VERSION)
    )


async def test_settings_default_disabled_and_provider_closed() -> None:
    """缺省配置：功能关闭且未配置向量提供方。"""
    settings = VoiceprintSettings()
    assert settings.enabled is False
    assert settings.embedding_base_url == ""
    assert settings.min_samples >= 1
    assert settings.similarity_threshold == pytest.approx(0.75)
    assert settings.min_sample_duration_ms == 1500
    assert settings.min_verify_duration_ms == 1000
    assert settings.max_upload_bytes == 10485760
    assert settings.storage_dir == "data/voiceprints"


async def test_settings_rejects_inconsistent_sample_bounds() -> None:
    """样本上限低于下限 / 单批上限大于总上限 → 配置校验拒绝。"""
    with pytest.raises(ValueError):
        VoiceprintSettings(min_samples=5, max_samples=3)
    with pytest.raises(ValueError):
        VoiceprintSettings(min_samples=1, max_samples=3, max_batch_samples=4)
    with pytest.raises(ValueError):
        VoiceprintSettings(min_samples=5, max_samples=10, max_batch_samples=3)


async def test_notice_contains_pipl_duties(db_session: AsyncSession) -> None:
    """告知文本覆盖目的 / 范围 / 保存期 / 撤回权。"""
    service = VoiceprintService(settings=_settings(retention_days=90))
    notice = service.notice()
    assert notice.retention_days == 90
    for keyword in ("目的", "范围", "保存期", "撤回权", "隔离"):
        assert keyword in notice.text


async def test_enroll_requires_consent(db_session: AsyncSession) -> None:
    """未授予同意 → 409（同意先于处理）。"""
    service = VoiceprintService(settings=_settings())
    async with bind_persona_context(PERSONA_A):
        with pytest.raises(BusinessException) as exc_info:
            await service.enroll(
                db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")])
            )
    assert exc_info.value.code == ErrorCode.CONFLICT
    assert exc_info.value.details["reason"] == "consent_required"


async def test_disabled_feature_blocks_processing_but_not_management(
    db_session: AsyncSession,
) -> None:
    """功能关闭 / 提供方未配置：注册与校验 409，但同意 / 档案管理仍可用。"""
    for settings in (
        _settings(enabled=False),
        _settings(embedding_base_url=""),
    ):
        service = VoiceprintService(settings=settings, embedding=FakeEmbedding())
        async with bind_persona_context(PERSONA_A):
            profile = await service.get_profile(db_session, SENDER)
            consent = await service.grant_consent(db_session, SENDER, VoiceprintConsentGrantDTO())
            with pytest.raises(BusinessException) as enroll_error:
                await service.enroll(
                    db_session,
                    SENDER,
                    VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")]),
                )
            with pytest.raises(BusinessException) as verify_error:
                await service.verify(
                    db_session,
                    SENDER,
                    VoiceprintVerifyRequestDTO(sample=_sample(b"query")),
                )
            await service.withdraw_consent(db_session, SENDER)
        assert profile.sample_count == 0
        assert consent.active is True
        assert enroll_error.value.code == ErrorCode.CONFLICT
        assert verify_error.value.code == ErrorCode.CONFLICT


async def test_grant_consent_idempotent_and_version_checked(db_session: AsyncSession) -> None:
    """同版本有效同意幂等返回；版本不一致 422。"""
    service = VoiceprintService(settings=_settings())
    async with bind_persona_context(PERSONA_A):
        first = await service.grant_consent(db_session, SENDER, VoiceprintConsentGrantDTO())
        second = await service.grant_consent(db_session, SENDER, VoiceprintConsentGrantDTO())
        assert first.id == second.id
        assert first.active is True
        with pytest.raises(BusinessException) as exc_info:
            await service.grant_consent(
                db_session, SENDER, VoiceprintConsentGrantDTO(consent_text_version="v0")
            )
    assert exc_info.value.code == ErrorCode.VALIDATION_ERROR


async def test_enroll_writes_samples_files_and_profile(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """注册成功：样本行 / 文件落盘 / 档案聚合（条数 / 时长 / 同意）。"""
    embedding = FakeEmbedding()
    service = VoiceprintService(
        settings=_settings(), embedding=embedding, storage_root=tmp_path
    )
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        result = await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(samples=[_sample(b"sample-one"), _sample(b"sample-two")]),
        )
        profile = await service.get_profile(db_session, SENDER)
    assert result.accepted == 2
    assert result.rejected == []
    assert profile.sample_count == 2
    assert profile.total_duration_ms == 4000
    assert profile.consent is not None and profile.consent.active is True
    files = list(tmp_path.rglob("*.wav"))
    assert len(files) == 2
    assert all(
        path.read_bytes() in {_wav_bytes(b"sample-one"), _wav_bytes(b"sample-two")}
        for path in files
    )
    assert len(embedding.calls) == 2


async def test_enroll_concurrent_conflict_converges_to_duplicate(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """预检后撞唯一键：整体回滚、清理本批文件，并按 duplicate 语义抛 409。"""
    service = _RacingVoiceprintService(
        db_session, settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path
    )
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        with pytest.raises(BusinessException) as exc_info:
            await service.enroll(
                db_session,
                SENDER,
                VoiceprintEnrollRequestDTO(samples=[_sample(b"winner"), _sample(b"loser")]),
            )
        profile = await service.get_profile(db_session, SENDER)
    assert exc_info.value.code == ErrorCode.CONFLICT
    assert exc_info.value.details["reason"] == VoiceprintRejectReason.DUPLICATE.value
    assert profile.sample_count == 0
    assert list(tmp_path.rglob("*.wav")) == []


async def test_enroll_below_min_samples_rejected(db_session: AsyncSession) -> None:
    """请求样本数低于注册下限 → 422（批量门槛在同意之后校验）。"""
    service = VoiceprintService(settings=_settings(min_samples=3), embedding=FakeEmbedding())
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        with pytest.raises(BusinessException) as exc_info:
            await service.enroll(
                db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"x"), _sample(b"y")])
            )
    assert exc_info.value.code == ErrorCode.VALIDATION_ERROR


async def test_enroll_rejects_invalid_samples_partially(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """类型 / base64 / 字节 / 时长 / 采样率非法样本逐条拒收，合法样本照常入库。"""
    service = VoiceprintService(
        settings=_settings(max_upload_bytes=100_000), embedding=FakeEmbedding(), storage_root=tmp_path
    )
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        result = await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(
                samples=[
                    _sample(b"ok-1"),  # 合法（2000ms 真实 WAV）
                    _sample(b"ok-2"),
                    _sample(b"big", duration_ms=4000),  # 实测 4s → 字节超上限
                    _sample(b"short", duration_ms=500),
                    _sample(b"rate", sample_rate_hz=4000),
                    _sample(b"gif", content_type="image/gif"),
                    VoiceprintSampleUploadModel(
                        audio_base64="!!!not-base64!!!",
                        content_type="audio/wav",
                        duration_ms=2000,
                        sample_rate_hz=16000,
                    ),
                ]
            ),
        )
    assert result.accepted == 2
    reasons = {item.reason for item in result.rejected}
    assert reasons == {
        VoiceprintRejectReason.PAYLOAD_TOO_LARGE,
        VoiceprintRejectReason.AUDIO_TOO_SHORT,
        VoiceprintRejectReason.SAMPLE_RATE_TOO_LOW,
        VoiceprintRejectReason.UNSUPPORTED_CONTENT_TYPE,
        VoiceprintRejectReason.PAYLOAD_INVALID,
    }


async def test_enroll_duplicate_hash_skipped(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """同音频重复上传按哈希幂等跳过（不重复落盘）。"""
    service = VoiceprintService(
        settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path
    )
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"same"), _sample(b"other")])
        )
        result = await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"same"), _sample(b"third")])
        )
    assert result.accepted == 1
    assert [item.reason for item in result.rejected] == [VoiceprintRejectReason.DUPLICATE]
    assert len(list(tmp_path.rglob("*.wav"))) == 3


async def test_enroll_embedding_dim_mismatch(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """同档案内向量维度不一致 → 该样本拒收。"""
    embedding = FakeEmbedding()
    embedding.vectors[_wav_bytes(b"first")] = [1.0, 0.0]
    embedding.vectors[_wav_bytes(b"second")] = [1.0, 0.0, 0.0]
    service = VoiceprintService(
        settings=_settings(), embedding=embedding, storage_root=tmp_path
    )
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(samples=[_sample(b"first"), _sample(b"tail")]),
        )
        result = await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(samples=[_sample(b"second"), _sample(b"fourth")]),
        )
    reasons = [item.reason for item in result.rejected]
    assert VoiceprintRejectReason.EMBEDDING_DIM_MISMATCH in reasons


async def test_enroll_embedding_failure_rolls_back_files(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """向量提供方失败 → LLM_CALL_FAILED 且已写文件回滚清理。"""
    embedding = FakeEmbedding()
    service = VoiceprintService(
        settings=_settings(), embedding=embedding, storage_root=tmp_path
    )
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        embedding.failure = BusinessException(code=ErrorCode.LLM_CALL_FAILED, message="down")
        with pytest.raises(BusinessException) as exc_info:
            await service.enroll(
                db_session,
                SENDER,
                VoiceprintEnrollRequestDTO(samples=[_sample(b"one"), _sample(b"two")]),
            )
        profile = await service.get_profile(db_session, SENDER)
    assert exc_info.value.code == ErrorCode.LLM_CALL_FAILED
    assert profile.sample_count == 0
    assert list(tmp_path.rglob("*.wav")) == []


async def test_verify_matched_and_below_threshold(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """校验：同向向量命中；正交向量低于阈值。"""
    embedding = FakeEmbedding()
    embedding.vectors[_wav_bytes(b"enroll-1")] = [1.0, 0.0]
    embedding.vectors[_wav_bytes(b"enroll-2")] = [1.0, 0.0]
    embedding.vectors[_wav_bytes(b"query-match")] = [0.9, 0.1]
    embedding.vectors[_wav_bytes(b"query-other")] = [0.0, 1.0]
    service = VoiceprintService(
        settings=_settings(similarity_threshold=0.8),
        embedding=embedding,
        storage_root=tmp_path,
    )
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(samples=[_sample(b"enroll-1"), _sample(b"enroll-2")]),
        )
        matched = await service.verify(
            db_session, SENDER, VoiceprintVerifyRequestDTO(sample=_sample(b"query-match"))
        )
        rejected = await service.verify(
            db_session, SENDER, VoiceprintVerifyRequestDTO(sample=_sample(b"query-other"))
        )
    assert matched.matched is True
    assert matched.reason is VoiceprintVerifyReason.MATCHED
    assert matched.similarity > 0.8
    assert rejected.matched is False
    assert rejected.reason is VoiceprintVerifyReason.BELOW_THRESHOLD


async def test_verify_short_audio_rejected_without_embedding(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """短音频拒识：不调用向量提供方。"""
    embedding = FakeEmbedding()
    service = VoiceprintService(settings=_settings(), embedding=embedding, storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")])
        )
        calls_before = len(embedding.calls)
        result = await service.verify(
            db_session,
            SENDER,
            VoiceprintVerifyRequestDTO(sample=_sample(b"short", duration_ms=100)),
        )
    assert result.matched is False
    assert result.reason is VoiceprintVerifyReason.AUDIO_TOO_SHORT
    assert len(embedding.calls) == calls_before



async def test_verify_declared_duration_lie_rejected_by_measured_header(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """声明长于实测：100ms 音频声明 5000ms → 仍按实测短音频拒识且不调用向量。"""
    embedding = FakeEmbedding()
    service = VoiceprintService(settings=_settings(), embedding=embedding, storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")])
        )
        calls_before = len(embedding.calls)
        result = await service.verify(
            db_session,
            SENDER,
            VoiceprintVerifyRequestDTO(
                sample=_sample(b"lie", duration_ms=100, declared_duration_ms=5000)
            ),
        )
    assert result.reason is VoiceprintVerifyReason.AUDIO_TOO_SHORT
    assert len(embedding.calls) == calls_before


async def test_enroll_declared_duration_lie_rejected_by_measured_header(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """注册同样以实测为准：短音频声明长时长 → 逐条 AUDIO_TOO_SHORT 拒收。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        result = await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(
                samples=[
                    _sample(b"lie-1", duration_ms=100, declared_duration_ms=5000),
                    _sample(b"lie-2", duration_ms=200, declared_duration_ms=9000),
                ]
            ),
        )
    assert result.accepted == 0
    assert [item.reason for item in result.rejected] == [
        VoiceprintRejectReason.AUDIO_TOO_SHORT,
        VoiceprintRejectReason.AUDIO_TOO_SHORT,
    ]


async def test_enroll_declared_sample_rate_lie_rejected_by_measured_header(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """采样率同样实测：头内 4000Hz 声明 16000Hz → SAMPLE_RATE_TOO_LOW。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        result = await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(
                samples=[
                    _sample(
                        b"rate-lie",
                        sample_rate_hz=4000,
                        declared_sample_rate_hz=16000,
                    ),
                    _sample(b"rate-ok"),
                ]
            ),
        )
    assert result.accepted == 1
    assert [item.reason for item in result.rejected] == [
        VoiceprintRejectReason.SAMPLE_RATE_TOO_LOW
    ]


def _container_sample(
    audio: bytes,
    content_type: str,
    *,
    duration_ms: int,
    sample_rate_hz: int,
) -> VoiceprintSampleUploadModel:
    """构造一条容器样本（头内实测值由构造器决定，声明字段可撒谎对照）。

    Args:
        audio: 容器音频字节（由容器构造器产出）。
        content_type: 声明 MIME 类型。
        duration_ms: 上传方声明时长（毫秒）。
        sample_rate_hz: 上传方声明采样率（赫兹）。

    Returns:
        注册样本上传模型。
    """
    return VoiceprintSampleUploadModel(
        audio_base64=base64.b64encode(audio).decode("ascii"),
        content_type=content_type,
        duration_ms=duration_ms,
        sample_rate_hz=sample_rate_hz,
    )


@pytest.mark.parametrize(
    ("audio", "content_type"),
    [
        (_mp3_bytes(), "audio/mpeg"),
        (_ogg_vorbis_bytes(), "audio/ogg"),
        (_webm_bytes(), "audio/webm"),
        (_mp4_bytes(), "audio/mp4"),
    ],
    ids=["mp3", "ogg", "webm", "mp4"],
)
async def test_enroll_container_declared_duration_lie_rejected_by_measured_header(
    audio: bytes, content_type: str, db_session: AsyncSession, tmp_path: Path
) -> None:
    """容器声明时长谎：10 毫秒级载荷声明 5000ms → 逐条 AUDIO_TOO_SHORT 且不调嵌入。"""
    embedding = FakeEmbedding()
    service = VoiceprintService(settings=_settings(), embedding=embedding, storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        result = await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(
                samples=[
                    _container_sample(audio, content_type, duration_ms=5_000, sample_rate_hz=44_100),
                    _container_sample(audio, content_type, duration_ms=5_000, sample_rate_hz=44_100),
                ]
            ),
        )
    assert result.accepted == 0
    assert [item.reason for item in result.rejected] == [
        VoiceprintRejectReason.AUDIO_TOO_SHORT,
        VoiceprintRejectReason.AUDIO_TOO_SHORT,
    ]
    assert embedding.calls == []


async def test_verify_mp3_declared_duration_lie_rejected(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """校验路径 MP3 声明时长谎：78ms 声明 5000ms → matched=False + audio_too_short，不调嵌入。"""
    embedding = FakeEmbedding()
    service = VoiceprintService(settings=_settings(), embedding=embedding, storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")])
        )
        calls_before = len(embedding.calls)
        result = await service.verify(
            db_session,
            SENDER,
            VoiceprintVerifyRequestDTO(
                sample=_container_sample(
                    _mp3_bytes(), "audio/mpeg", duration_ms=5_000, sample_rate_hz=44_100
                )
            ),
        )
    assert result.matched is False
    assert result.reason is VoiceprintVerifyReason.AUDIO_TOO_SHORT
    assert len(embedding.calls) == calls_before


async def test_enroll_ogg_declared_sample_rate_lie_rejected(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """OGG 声明采样率谎：Vorbis 实测 4000Hz 声明 44100Hz → SAMPLE_RATE_TOO_LOW。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path)
    audio = _ogg_vorbis_bytes(samples=8_000, rate_hz=4_000)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        result = await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(
                samples=[
                    _container_sample(audio, "audio/ogg", duration_ms=2_000, sample_rate_hz=44_100),
                    _sample(b"rate-ok"),
                ]
            ),
        )
    assert result.accepted == 1
    assert [item.reason for item in result.rejected] == [
        VoiceprintRejectReason.SAMPLE_RATE_TOO_LOW
    ]


@pytest.mark.parametrize(
    ("audio", "content_type"),
    [
        (b"ID3-not-really-parsed", "audio/mpeg"),
        (_ogg_vorbis_bytes(corrupt=True), "audio/ogg"),
        (_webm_bytes(corrupt=True), "audio/webm"),
        (_mp4_bytes(corrupt=True), "audio/mp4"),
    ],
    ids=["mp3", "ogg", "webm", "mp4"],
)
async def test_enroll_corrupt_container_rejected_as_payload_invalid(
    audio: bytes, content_type: str, db_session: AsyncSession, tmp_path: Path
) -> None:
    """损坏容器 → PAYLOAD_INVALID 拒收，合法 WAV 同批照常入库。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        result = await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(
                samples=[
                    _container_sample(audio, content_type, duration_ms=5_000, sample_rate_hz=44_100),
                    _sample(b"ok"),
                ]
            ),
        )
    assert result.accepted == 1
    assert [item.reason for item in result.rejected] == [
        VoiceprintRejectReason.PAYLOAD_INVALID
    ]


async def test_enroll_container_declared_as_wav_rejected_as_payload_invalid(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """MP3 字节声明 audio/wav：不再按裸 PCM 量错 → PAYLOAD_INVALID 拒收。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        result = await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(
                samples=[
                    _container_sample(
                        _mp3_bytes(), "audio/wav", duration_ms=5_000, sample_rate_hz=44_100
                    ),
                    _sample(b"ok"),
                ]
            ),
        )
    assert result.accepted == 1
    assert [item.reason for item in result.rejected] == [
        VoiceprintRejectReason.PAYLOAD_INVALID
    ]


async def test_verify_uses_verify_duration_band_not_enroll_threshold(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """校验时长落在 [校验门槛, 注册门槛) 区间：正常比对，不套注册门槛报 422。"""
    embedding = FakeEmbedding()
    embedding.vectors[_wav_bytes(b"enroll")] = [1.0, 0.0]
    service = VoiceprintService(
        settings=_settings(min_sample_duration_ms=1000, min_verify_duration_ms=800),
        embedding=embedding,
        storage_root=tmp_path,
    )
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session,
            SENDER,
            VoiceprintEnrollRequestDTO(samples=[_sample(b"enroll"), _sample(b"enroll-2")]),
        )
        result = await service.verify(
            db_session,
            SENDER,
            VoiceprintVerifyRequestDTO(sample=_sample(b"query-band", duration_ms=900)),
        )
    assert result.matched is True
    assert result.reason is VoiceprintVerifyReason.MATCHED


async def test_verify_without_samples(db_session: AsyncSession, tmp_path: Path) -> None:
    """无样本档案：拒识原因 no_samples。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        result = await service.verify(
            db_session, SENDER, VoiceprintVerifyRequestDTO(sample=_sample(b"query"))
        )
    assert result.matched is False
    assert result.reason is VoiceprintVerifyReason.NO_SAMPLES


async def test_withdraw_clears_samples_and_keeps_consent_history(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """撤回：样本行 / 文件清除；同意行保留并写撤回时间。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")])
        )
        result = await service.withdraw_consent(db_session, SENDER)
        profile = await service.get_profile(db_session, SENDER)
    assert result.deleted_samples == 2
    assert result.consent.revoked_at_ms is not None
    assert profile.sample_count == 0
    assert profile.consent is None
    assert list(tmp_path.rglob("*.wav")) == []
    async with bind_persona_context(PERSONA_A):
        rows = list((await db_session.execute(select(VoiceprintConsentRow))).scalars().all())
    assert len(rows) == 1
    assert rows[0].revoked_at_ms is not None


async def test_withdraw_without_consent_not_found(db_session: AsyncSession) -> None:
    """无有效同意时撤回 → 404。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding())
    async with bind_persona_context(PERSONA_A):
        with pytest.raises(BusinessException) as exc_info:
            await service.withdraw_consent(db_session, SENDER)
    assert exc_info.value.code == ErrorCode.NOT_FOUND


async def test_delete_profile_is_idempotent(db_session: AsyncSession, tmp_path: Path) -> None:
    """删除档案：样本 + 文件清除；重复删除返回 0。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")])
        )
        first = await service.delete_profile(db_session, SENDER)
        second = await service.delete_profile(db_session, SENDER)
    assert first.deleted_samples == 2
    assert second.deleted_samples == 0
    assert list(tmp_path.rglob("*.wav")) == []


async def test_retention_purge_removes_expired_samples(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """超过保存期的样本在读取前清理（行 + 文件）。"""
    current = [time_utils.now_ms()]
    service = VoiceprintService(
        settings=_settings(retention_days=1),
        embedding=FakeEmbedding(),
        storage_root=tmp_path,
        clock=lambda: current[0],
    )
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")])
        )
        current[0] += 2 * 86_400_000
        profile = await service.get_profile(db_session, SENDER)
    assert profile.sample_count == 0
    assert list(tmp_path.rglob("*.wav")) == []


async def test_persona_isolation_for_same_sender(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """同一发送者在两人格下的档案互不可见（人格 × 发送者隔离）。"""
    embedding = FakeEmbedding()
    service = VoiceprintService(settings=_settings(), embedding=embedding, storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session)
        await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")])
        )
        profile_a = await service.get_profile(db_session, SENDER)
    async with bind_persona_context(PERSONA_B):
        profile_b = await service.get_profile(db_session, SENDER)
        await _grant(service, db_session)
        await service.enroll(
            db_session, SENDER, VoiceprintEnrollRequestDTO(samples=[_sample(b"c"), _sample(b"d")])
        )
        profile_b_after = await service.get_profile(db_session, SENDER)
    assert profile_a.sample_count == 2
    assert profile_b.sample_count == 0
    assert profile_b_after.sample_count == 2


async def test_list_profiles_includes_consent_only_senders(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """列表包含已同意未注册的发送者（管理面可见状态）。"""
    service = VoiceprintService(settings=_settings(), embedding=FakeEmbedding(), storage_root=tmp_path)
    async with bind_persona_context(PERSONA_A):
        await _grant(service, db_session, "consent-only")
        await _grant(service, db_session, "enrolled")
        await service.enroll(
            db_session,
            "enrolled",
            VoiceprintEnrollRequestDTO(samples=[_sample(b"a"), _sample(b"b")]),
        )
        profiles = await service.list_profiles(db_session)
    by_sender = {profile.sender_id: profile for profile in profiles}
    assert set(by_sender) == {"consent-only", "enrolled"}
    assert by_sender["consent-only"].sample_count == 0
    assert by_sender["enrolled"].sample_count == 2
