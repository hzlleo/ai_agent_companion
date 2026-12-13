"""base64 请求体长度帽边界测试——声纹 / 表情包 DTO（按生效字节帽派生）。

覆盖矩阵：长度上限不再由代码默认在导入期冻结，而是校验运行时按生效
字节帽经 ``base64_length_cap``（``4 × ceil(n / 3)``）派生——默认字节帽下
上限恰好通过、超一字符拒绝（B1）；env 调大字节帽后旧上限载荷放行、调低
后默认尺寸载荷拒绝（B2）；设置默认字节帽与代码默认常量保持同源。
"""

from __future__ import annotations

import base64

import pytest
from pydantic import ValidationError

from packages.harness.llm.limits import base64_length_cap
from packages.harness.multimodal.sticker_models import (
    STICKER_MAX_UPLOAD_BYTES,
    StickerSettings,
    StickerUploadItemModel,
)
from packages.harness.voice.voiceprint_models import (
    VOICEPRINT_MAX_UPLOAD_BYTES,
    VoiceprintSampleUploadModel,
    VoiceprintSettings,
)

#: 声纹校验器拒绝信息中点名生效字节帽的片段（prose-pin 约定：实现串以
#: 模块级常量持有，在断言字面之外比较）。
_VOICEPRINT_CAP_SOURCE_FRAGMENT = "max_upload_bytes="

#: 表情包校验器拒绝信息中点名生效字节帽的片段（同上）。
_STICKER_CAP_SOURCE_FRAGMENT = "max_upload_bytes="

#: B2 调大场景的字节帽（20 MiB——与任务书实测口径一致）。
_RAISED_BYTE_CAP = 20971520

#: B2 调低场景的字节帽（设置字段下界 1024）。
_LOWERED_BYTE_CAP = 1024


async def test_voiceprint_audio_base64_boundary() -> None:
    """声纹载荷：按生效字节帽派生的上限长度通过，超一字符拒绝。"""
    byte_cap = VoiceprintSettings().max_upload_bytes
    length_cap = base64_length_cap(byte_cap)
    accepted = VoiceprintSampleUploadModel(
        audio_base64="A" * length_cap,
        duration_ms=0,
        sample_rate_hz=0,
    )
    assert len(accepted.audio_base64) == length_cap
    with pytest.raises(ValidationError) as over:
        VoiceprintSampleUploadModel(
            audio_base64="A" * (length_cap + 1),
            duration_ms=0,
            sample_rate_hz=0,
        )
    message = str(over.value.errors()[0]["msg"])
    assert str(length_cap + 1) in message
    assert str(length_cap) in message
    assert _VOICEPRINT_CAP_SOURCE_FRAGMENT + str(byte_cap) in message


async def test_voiceprint_base64_cap_covers_default_byte_cap() -> None:
    """声纹载荷：默认字节帽的 base64 编码恰好通过，多一个编码单元拒绝。"""
    byte_cap = VoiceprintSettings().max_upload_bytes
    length_cap = base64_length_cap(byte_cap)
    exact = base64.b64encode(b"x" * byte_cap).decode("ascii")
    assert len(exact) == length_cap
    VoiceprintSampleUploadModel(audio_base64=exact, duration_ms=0, sample_rate_hz=0)
    oversized = base64.b64encode(b"x" * (byte_cap + 3)).decode("ascii")
    assert len(oversized) > length_cap
    with pytest.raises(ValidationError):
        VoiceprintSampleUploadModel(
            audio_base64=oversized, duration_ms=0, sample_rate_hz=0
        )


async def test_voiceprint_dto_cap_follows_raised_byte_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """声纹 B2（调大）：env 调大字节帽后，超过旧代码默认上限的载荷放行。"""
    monkeypatch.setenv("VOICEPRINT_MAX_UPLOAD_BYTES", str(_RAISED_BYTE_CAP))
    assert VoiceprintSettings().max_upload_bytes == _RAISED_BYTE_CAP
    old_cap = base64_length_cap(VOICEPRINT_MAX_UPLOAD_BYTES)
    raised_cap = base64_length_cap(_RAISED_BYTE_CAP)
    assert raised_cap > old_cap
    accepted = VoiceprintSampleUploadModel(
        audio_base64="A" * (old_cap + 1),
        duration_ms=0,
        sample_rate_hz=0,
    )
    assert len(accepted.audio_base64) == old_cap + 1


async def test_voiceprint_dto_cap_follows_lowered_byte_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """声纹 B2（调低）：env 调低字节帽后，默认尺寸载荷在 DTO 层拒绝。"""
    monkeypatch.setenv("VOICEPRINT_MAX_UPLOAD_BYTES", str(_LOWERED_BYTE_CAP))
    assert VoiceprintSettings().max_upload_bytes == _LOWERED_BYTE_CAP
    default_cap = base64_length_cap(VOICEPRINT_MAX_UPLOAD_BYTES)
    lowered_cap = base64_length_cap(_LOWERED_BYTE_CAP)
    assert lowered_cap < default_cap
    with pytest.raises(ValidationError):
        VoiceprintSampleUploadModel(
            audio_base64="A" * default_cap, duration_ms=0, sample_rate_hz=0
        )


async def test_sticker_image_base64_boundary() -> None:
    """表情包载荷：按生效字节帽派生的上限长度通过，超一字符拒绝。"""
    byte_cap = StickerSettings().max_upload_bytes
    length_cap = base64_length_cap(byte_cap)
    accepted = StickerUploadItemModel(
        image_base64="A" * length_cap,
        source_note="自绘",
    )
    assert len(accepted.image_base64) == length_cap
    with pytest.raises(ValidationError) as over:
        StickerUploadItemModel(
            image_base64="A" * (length_cap + 1),
            source_note="自绘",
        )
    message = str(over.value.errors()[0]["msg"])
    assert str(length_cap + 1) in message
    assert str(length_cap) in message
    assert _STICKER_CAP_SOURCE_FRAGMENT + str(byte_cap) in message


async def test_sticker_base64_cap_covers_default_byte_cap() -> None:
    """表情包载荷：默认字节帽的 base64 编码恰好通过，多一个编码单元拒绝。"""
    byte_cap = StickerSettings().max_upload_bytes
    length_cap = base64_length_cap(byte_cap)
    exact = base64.b64encode(b"x" * byte_cap).decode("ascii")
    assert len(exact) == length_cap
    StickerUploadItemModel(image_base64=exact, source_note="自绘")
    oversized = base64.b64encode(b"x" * (byte_cap + 3)).decode("ascii")
    assert len(oversized) > length_cap
    with pytest.raises(ValidationError):
        StickerUploadItemModel(image_base64=oversized, source_note="自绘")


async def test_sticker_dto_cap_follows_raised_byte_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """表情包 B2（调大）：env 调大字节帽后，超过旧代码默认上限的载荷放行。"""
    monkeypatch.setenv("STICKER_MAX_UPLOAD_BYTES", str(_RAISED_BYTE_CAP))
    assert StickerSettings().max_upload_bytes == _RAISED_BYTE_CAP
    old_cap = base64_length_cap(STICKER_MAX_UPLOAD_BYTES)
    raised_cap = base64_length_cap(_RAISED_BYTE_CAP)
    assert raised_cap > old_cap
    accepted = StickerUploadItemModel(
        image_base64="A" * (old_cap + 1),
        source_note="自绘",
    )
    assert len(accepted.image_base64) == old_cap + 1


async def test_sticker_dto_cap_follows_lowered_byte_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """表情包 B2（调低）：env 调低字节帽后，默认尺寸载荷在 DTO 层拒绝。"""
    monkeypatch.setenv("STICKER_MAX_UPLOAD_BYTES", str(_LOWERED_BYTE_CAP))
    assert StickerSettings().max_upload_bytes == _LOWERED_BYTE_CAP
    default_cap = base64_length_cap(STICKER_MAX_UPLOAD_BYTES)
    lowered_cap = base64_length_cap(_LOWERED_BYTE_CAP)
    assert lowered_cap < default_cap
    with pytest.raises(ValidationError):
        StickerUploadItemModel(image_base64="A" * default_cap, source_note="自绘")


async def test_dto_caps_derive_from_settings_defaults() -> None:
    """设置默认字节帽与代码默认常量同源（conftest env 硬覆盖一致——改一处不会漂移）。"""
    assert VoiceprintSettings().max_upload_bytes == VOICEPRINT_MAX_UPLOAD_BYTES
    assert StickerSettings().max_upload_bytes == STICKER_MAX_UPLOAD_BYTES
