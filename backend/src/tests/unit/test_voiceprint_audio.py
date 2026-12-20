"""声纹音频探测 Unit 测试——WAV 头 / 裸 PCM / 四类容器头实测与不符拒收。

真实 WAV 载荷由 ``test_voiceprint_service._wav_bytes`` 构造，四类容器由同
文件 ``_mp3_bytes`` / ``_ogg_vorbis_bytes`` / ``_ogg_opus_bytes`` /
``_webm_bytes`` / ``_mp4_bytes`` 构造（与注册 / 校验用例同源，避免两套头格
式漂移）。本测试锁定「声明不构成门槛依据」的探测层事实：可解析形态一律
以头部 / 字节长度 / 容器结构实测值为准；结构非法或与声明 MIME 不符拒收。
"""

from __future__ import annotations

import struct

import pytest

from packages.harness.voice.voiceprint_audio import probe_audio
from packages.harness.voice.voiceprint_models import VoiceprintAudioProbeSource
from tests.unit.test_voiceprint_service import (
    _mp3_bytes,
    _mp4_bytes,
    _ogg_opus_bytes,
    _ogg_vorbis_bytes,
    _wav_bytes,
    _webm_bytes,
)


async def test_probe_wav_reads_header_duration_and_rate() -> None:
    """WAV 头实测：时长 / 采样率 / 声道来自 fmt 与 data 块。"""
    audio = _wav_bytes(b"header", duration_ms=1_500, sample_rate_hz=16_000, channels=1)
    probe = probe_audio(
        audio,
        content_type="audio/wav",
        declared_sample_rate_hz=44_100,
    )
    assert probe.source is VoiceprintAudioProbeSource.WAV_HEADER
    assert probe.duration_ms == 1_500
    assert probe.sample_rate_hz == 16_000
    assert probe.channels == 1


async def test_probe_wav_different_rate_and_channels() -> None:
    """不同采样率 / 双声道同样按头内声明换算（不被上传方声明覆盖）。"""
    audio = _wav_bytes(b"stereo", duration_ms=1_000, sample_rate_hz=8_000, channels=2)
    probe = probe_audio(
        audio,
        content_type="audio/x-wav",
        declared_sample_rate_hz=8_000,
    )
    assert probe.source is VoiceprintAudioProbeSource.WAV_HEADER
    assert probe.duration_ms == 1_000
    assert probe.sample_rate_hz == 8_000
    assert probe.channels == 2


async def test_probe_raw_pcm_uses_declared_rate_and_byte_length() -> None:
    """裸 PCM（无 RIFF）：按声明采样率与字节长度换算 1 秒。"""
    audio = b"\x00" * 32_000  # 16000 采样 × 单声道 × 16 位 = 1s
    probe = probe_audio(
        audio,
        content_type="audio/wav",
        declared_sample_rate_hz=16_000,
    )
    assert probe.source is VoiceprintAudioProbeSource.RAW_PCM
    assert probe.duration_ms == 1_000
    assert probe.sample_rate_hz == 16_000
    assert probe.channels == 1


async def test_probe_wav_rate_past_the_column_bound_rejected() -> None:
    """WAV 头内采样率超出落库列容量（32 位有符号）→ ValueError，不落库。"""
    fmt_block = struct.pack("<HHIIHH", 1, 1, 3_000_000_000, 8_000, 2, 16)
    audio = b"RIFF" + struct.pack("<I", 36) + b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt_block
    audio += b"data" + struct.pack("<I", 0)
    with pytest.raises(ValueError):
        probe_audio(audio, content_type="audio/wav")


async def test_probe_raw_pcm_rate_past_the_column_bound_rejected() -> None:
    """裸 PCM 声明采样率超出落库列容量（32 位有符号）→ ValueError，不落库。"""
    with pytest.raises(ValueError):
        probe_audio(
            b"\x00" * 32_000,
            content_type="audio/wav",
            declared_sample_rate_hz=3_000_000_000,
        )


async def test_probe_truncated_wav_header_rejected() -> None:
    """截断头（data 段声明长度超出实际字节）→ ValueError。"""
    audio = _wav_bytes(b"truncated", duration_ms=1_000)
    with pytest.raises(ValueError, match="截断"):
        probe_audio(
            audio[:44],
            content_type="audio/wav",
            declared_sample_rate_hz=16_000,
        )


async def test_probe_invalid_wav_magic_rejected() -> None:
    """RIFF 魔数在但非 WAVE 容器 → ValueError（不回落裸 PCM）。"""
    with pytest.raises(ValueError, match="WAV"):
        probe_audio(
            b"RIFF\x10\x00\x00\x00AVI ",
            content_type="audio/wav",
            declared_sample_rate_hz=16_000,
        )


async def test_probe_missing_data_chunk_rejected() -> None:
    """只有 fmt 块、缺 data 块 → ValueError。"""
    fmt_block = b"fmt " + (16).to_bytes(4, "little") + (
        1).to_bytes(2, "little") + (1).to_bytes(2, "little") + (
        16_000).to_bytes(4, "little") + (32_000).to_bytes(4, "little") + (
        2).to_bytes(2, "little") + (16).to_bytes(2, "little")
    body = b"RIFF" + (4 + len(fmt_block)).to_bytes(4, "little") + b"WAVE" + fmt_block
    with pytest.raises(ValueError, match="data"):
        probe_audio(
            body,
            content_type="audio/wav",
            declared_sample_rate_hz=16_000,
        )


async def test_probe_mp3_counts_frames_over_declared() -> None:
    """MP3 逐帧计数：3 帧实测 78ms/44100Hz/单声道，不采纳声明值。"""
    probe = probe_audio(_mp3_bytes(), content_type="audio/mpeg")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 78
    assert probe.sample_rate_hz == 44_100
    assert probe.channels == 1


async def test_probe_mp3_mpeg2_counts_576_sample_frames() -> None:
    """MPEG 2 Layer III 每帧 576 采样：2 帧实测 52ms/22050Hz。"""
    probe = probe_audio(_mp3_bytes(frames=2, mpeg2=True), content_type="audio/mpeg")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 52
    assert probe.sample_rate_hz == 22_050
    assert probe.channels == 1


async def test_probe_mp3_counts_every_frame_of_a_vbr_stream() -> None:
    """VBR 逐帧计数不漂移：逐帧不同比特率仍合计 3 帧 / 78ms。"""
    probe = probe_audio(
        _mp3_bytes(frames=3, bits_per_frame=[128, 64, 160]),
        content_type="audio/mpeg",
    )
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 78
    assert probe.sample_rate_hz == 44_100


async def test_probe_mp3_ignores_false_sync_inside_frames() -> None:
    """载荷内假同步被逐帧头校验排除：仍 3 帧 78ms 而非 104ms。"""
    probe = probe_audio(_mp3_bytes(frames=3, false_sync=True), content_type="audio/mpeg")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 78


async def test_probe_mp3_false_sync_validated_by_the_next_header_not_counted() -> None:
    """被下一真帧头背书的假同步（313+104=417）不多计：40 帧实测 1044ms 而非 2089ms。"""
    probe = probe_audio(
        _mp3_bytes(frames=40, validated_false_sync=True),
        content_type="audio/mpeg",
    )
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 40 * 1152 * 1000 // 44_100
    assert probe.sample_rate_hz == 44_100


async def test_probe_mp3_false_header_in_garbage_before_the_first_frame_not_counted() -> None:
    """首帧前垃圾里的另一采样率假帧头（48000Hz）不计且不锁帧链：3 帧实测 78ms/44100Hz。"""
    probe = probe_audio(_mp3_bytes(frames=3, leading_garbage=True), content_type="audio/mpeg")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 78
    assert probe.sample_rate_hz == 44_100


async def test_probe_mp3_scan_bound_reports_lower_bound() -> None:
    """数帧到扫描上界：时长为累计下界且 source=container_estimate。"""
    from packages.harness.voice.voiceprint_audio import MP3_MAX_SCAN_FRAMES

    frames = MP3_MAX_SCAN_FRAMES + 5
    probe = probe_audio(
        _mp3_bytes(frames=frames, bits_per_frame=[32] * frames),
        content_type="audio/mpeg",
    )
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_ESTIMATE
    assert probe.duration_ms == MP3_MAX_SCAN_FRAMES * 1152 * 1000 // 44_100
    assert probe.sample_rate_hz == 44_100


async def test_probe_mp3_junk_before_the_frames_is_bounded() -> None:
    """无标签 0xFF 垃圾前缀逐字节成为候选：超过 MP3_MAX_CANDIDATES → ValueError。"""
    from packages.harness.voice.voiceprint_audio import MP3_MAX_CANDIDATES

    with pytest.raises(ValueError):
        probe_audio(
            _mp3_bytes(junk_prefix=MP3_MAX_CANDIDATES + 1000),
            content_type="audio/mpeg",
        )


async def test_probe_ogg_vorbis_reads_granule_and_rate() -> None:
    """OGG Vorbis 从末 granule 实测：441 采样/44100Hz → 10ms/单声道。"""
    probe = probe_audio(_ogg_vorbis_bytes(), content_type="audio/ogg")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 10
    assert probe.sample_rate_hz == 44_100
    assert probe.channels == 1


async def test_probe_ogg_opus_is_48k_minus_pre_skip() -> None:
    """Opus 采样率固定 48000：时长扣除 pre_skip（792−312 → 10ms），头内输入率不采纳。"""
    probe = probe_audio(_ogg_opus_bytes(), content_type="audio/ogg")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 10
    assert probe.sample_rate_hz == 48_000


async def test_probe_ogg_final_negative_granule_is_a_lower_bound() -> None:
    """BOS 流末页 granule −1：时长取此前 granule 记下界 → container_estimate。"""
    probe = probe_audio(
        _ogg_vorbis_bytes(final_negative_granule=True),
        content_type="audio/ogg",
    )
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_ESTIMATE
    assert probe.duration_ms == 10
    assert probe.sample_rate_hz == 44_100


async def test_probe_webm_reads_duration_and_sampling_frequency() -> None:
    """WebM 从 Info Duration 与 SamplingFrequency 实测：20×500_000ns → 10ms/44100Hz。"""
    probe = probe_audio(_webm_bytes(), content_type="audio/webm")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 10
    assert probe.sample_rate_hz == 44_100
    assert probe.channels == 1


async def test_probe_webm_without_duration_lower_bounds_from_last_block() -> None:
    """WebM 无 Duration：末 Cluster 时间戳 + 块相对时间码合成下界 → 500ms/container_estimate。"""
    probe = probe_audio(
        _webm_bytes(duration_ms=None, timestamp_scale_ns=1_000_000),
        content_type="audio/webm",
    )
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_ESTIMATE
    assert probe.duration_ms == 500
    assert probe.sample_rate_hz == 44_100


async def test_probe_webm_with_duration_does_not_walk_the_clusters() -> None:
    """有 Duration 时不走长簇（块数超过健全上界）：仍按 Duration 实测 → 10ms/container_header。"""
    from packages.harness.voice.voiceprint_audio import WALK_MAX_ELEMENTS

    assert WALK_MAX_ELEMENTS < 4200
    probe = probe_audio(_webm_bytes(long_cluster=True), content_type="audio/webm")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 10
    assert probe.sample_rate_hz == 44_100


async def test_probe_webm_sampling_frequency_defaults_to_8000() -> None:
    """Audio 缺 SamplingFrequency：按 Matroska 缺省 8000Hz 实测。"""
    probe = probe_audio(
        _webm_bytes(omit_sampling_frequency=True),
        content_type="audio/webm",
    )
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 10
    assert probe.sample_rate_hz == 8_000
    assert probe.channels == 1


async def test_probe_mp4_reads_mdhd_and_mp4a() -> None:
    """MP4 从 mdhd timescale/duration 与 mp4a 实测：441 采样/44100Hz → 10ms/双声道。"""
    probe = probe_audio(_mp4_bytes(), content_type="audio/mp4")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 10
    assert probe.sample_rate_hz == 44_100
    assert probe.channels == 2


async def test_probe_mp4_with_trailing_moov() -> None:
    """非 faststart（moov 在 mdat 之后）：顶层遍历到尾仍取得同一实测值。"""
    probe = probe_audio(_mp4_bytes(trailing_moov=True), content_type="audio/mp4")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 10
    assert probe.sample_rate_hz == 44_100


async def test_probe_mp4_measures_the_audio_track_when_video_comes_first() -> None:
    """视频轨在前（timescale 30000）：取音频轨的 mdhd / mp4a → 10ms/44100Hz。"""
    probe = probe_audio(_mp4_bytes(video_first=True), content_type="audio/mp4")
    assert probe.source is VoiceprintAudioProbeSource.CONTAINER_HEADER
    assert probe.duration_ms == 10
    assert probe.sample_rate_hz == 44_100
    assert probe.channels == 2


async def test_probe_mp4_packed_with_empty_boxes_is_bounded() -> None:
    """塞满空 box 的 MP4：元素总数超过健全上界 → ValueError（最坏耗时与载荷大小无关）。"""
    from packages.harness.voice.voiceprint_audio import WALK_MAX_ELEMENTS

    with pytest.raises(ValueError):
        probe_audio(
            _mp4_bytes(packed_boxes=(11, WALK_MAX_ELEMENTS - 1)),
            content_type="audio/mp4",
        )


async def test_probe_fragmented_mp4_rejected() -> None:
    """分片 MP4（moov 内 mvex）→ ValueError 拒收。"""
    with pytest.raises(ValueError, match="MIME"):
        probe_audio(_mp4_bytes(fragmented=True), content_type="audio/mp4")


@pytest.mark.parametrize(
    ("audio", "content_type"),
    [
        (b"ID3-not-really-parsed", "audio/mpeg"),
        (_ogg_vorbis_bytes(corrupt=True), "audio/ogg"),
        (_webm_bytes(corrupt=True), "audio/webm"),
        (_webm_bytes(duration_body_width=2), "audio/webm"),
        (_webm_bytes(duration_body_width=5), "audio/webm"),
        (_webm_bytes(duration_inf=True), "audio/webm"),
        (_webm_bytes(sampling_frequency_inf=True), "audio/webm"),
        (_ogg_vorbis_bytes(final_negative_granule=True)[:-10], "audio/ogg"),
        (_mp4_bytes(video_first=True, audio_without_mdhd=True), "audio/mp4"),
        (_mp4_bytes(corrupt=True), "audio/mp4"),
        (_webm_bytes(timestamp_scale_body=b"\xff" * 129), "audio/webm"),
        (
            _webm_bytes(timestamp_scale_body=b"\x01" + b"\xff" * 7, duration_value=1e300),
            "audio/webm",
        ),
        (_webm_bytes(info_last=True, cut=3), "audio/webm"),
        (_webm_bytes(cut=3), "audio/webm"),
        (_webm_bytes(info_last=True, cut=3, segment_size_unknown=True), "audio/webm"),
        (_webm_bytes(segment_size_short=20), "audio/webm"),
        (_webm_bytes(timestamp_scale_body=b"\xff" * 8, duration_value=1.0), "audio/webm"),
        (_webm_bytes(sampling_frequency_value=1e300), "audio/webm"),
        (_webm_bytes(omit_doctype=True), "audio/webm"),
    ],
    ids=[
        "mp3",
        "ogg",
        "webm",
        "webm-duration-width-2",
        "webm-duration-width-5",
        "webm-duration-inf",
        "webm-rate-inf",
        "ogg-cut-before-eos",
        "mp4-audio-no-mdhd",
        "mp4",
        "webm-scale-129ff",
        "webm-scale-max-duration-huge",
        "webm-cut-in-duration",
        "webm-cut-in-tracks",
        "webm-cut-in-duration-unknown-segment",
        "webm-info-overflows-segment",
        "webm-duration-huge",
        "webm-rate-huge",
        "webm-no-doctype",
    ],
)
async def test_probe_corrupt_container_rejected(audio: bytes, content_type: str) -> None:
    """损坏容器（构造器各坏一个字段）→ ValueError，不回落声明值。"""
    with pytest.raises(ValueError, match="MIME"):
        probe_audio(audio, content_type=content_type)


@pytest.mark.parametrize(
    ("audio", "content_type"),
    [
        (_mp3_bytes(), "audio/wav"),
        (_ogg_vorbis_bytes(), "audio/wav"),
        (_webm_bytes(), "audio/wav"),
        (_mp4_bytes(), "audio/wav"),
    ],
    ids=["mp3", "ogg", "webm", "mp4"],
)
async def test_probe_container_declared_as_wav_rejected(audio: bytes, content_type: str) -> None:
    """容器字节声明成 WAV 系 MIME：不再按裸 PCM 量错 → ValueError。"""
    with pytest.raises(ValueError, match="MIME"):
        probe_audio(audio, content_type=content_type)


async def test_probe_wav_declared_as_container_mime_rejected() -> None:
    """WAV 字节声明成容器 MIME：无容器魔数可嗅探 → ValueError。"""
    with pytest.raises(ValueError, match="MIME"):
        probe_audio(_wav_bytes(b"x", duration_ms=100), content_type="audio/mpeg")


async def test_probe_wav_bytes_containing_container_magics_stay_wav() -> None:
    """数据段含容器魔数字节的 WAV：RIFF 先认，仍按 wav_header 实测。"""
    audio = _wav_bytes(b"OggS" + b"ID3" + b"\x1a\x45\xdf\xa3" + b"x", duration_ms=100)
    probe = probe_audio(audio, content_type="audio/wav", declared_sample_rate_hz=16_000)
    assert probe.source is VoiceprintAudioProbeSource.WAV_HEADER
    assert probe.duration_ms == 100
    assert probe.sample_rate_hz == 16_000


async def test_probe_no_container_magic_under_container_mime_rejected() -> None:
    """声明容器 MIME 但载荷无任何容器魔数 → ValueError（声明回落不复存在）。"""
    with pytest.raises(ValueError, match="MIME"):
        probe_audio(b"plain text junk bytes" * 2, content_type="audio/ogg")
