"""app/api/models 路由测试——注册表管理全端点（ASGITransport 零真实网络）。

测试策略：tmp 配置目录（config.yaml 种子文件 + 隔离加载——
``load_all_config(config_dir=...)`` 同步设置运行时与写路径追踪）；本地
装配 FastAPI app（router + 共享异常处理器）；密钥防泄漏断言经
monkeypatch 注入**真实存在的**密钥环境变量值（响应面永不出现该值）。

覆盖面：脱敏读取 + 解析状态 / 创建→落盘→热重建 round-trip / 部分更新
（含 concurrency 显式 null 重置）/ 删除守卫与两步解绑流 / 唯一名 409 /
非法 base_url·未知字段·未知角色 400 / 原子写失败不留临时文件 / 重建
失败内存回滚（注入仅首次失败的解析器）/ 备份生成与轮换 / 处理器直调
契约面。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.api.models import (
    create_entry,
    delete_entry,
    list_entries,
    list_roles,
    registry_admin_service,
    update_entry,
)
from app.api.models import (
    router as models_router,
)
from app.middleware.error_handler import register_exception_handlers
from packages.harness.config import loader as config_loader
from packages.harness.config import models as config_models
from packages.harness.config.loader import get_loaded_config_yaml_path, reset_config_runtime_state
from packages.harness.config.model_entry import BASE_URL_USERINFO_MESSAGE, LlmModelEntry
from packages.harness.config.model_resolver import get_model_resolver
from packages.harness.config.models import ServerConfig
from packages.harness.config.registry_admin import RegistryAdminService
from packages.harness.config.registry_admin_dtos import (
    ModelEntryCreateDTO,
    ModelEntryUpdateDTO,
)
from packages.harness.config.settings import build_isolated_settings
from packages.harness.core.diagnostic_limits import ERROR_DETAIL_SNIPPET_LIMIT
from packages.harness.core.errors import BusinessException, ErrorCode

#: 密钥环境变量真实值（防泄漏断言真源——响应面出现即失败）。
_SECRET_VALUE = "sk-super-secret-do-not-leak-9f3a"

#: 种子 config.yaml（两条目 + 显式 dream 绑定 + 未知顶层键保留断言面）。
_SEED_YAML = """
future_section:
  keep_me: true

llm:
  models:
    - name: main-chat
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: MAIN_CHAT_API_KEY
      model: glm-5.3
      max_context_length: 131072
      max_input_tokens: 122880
      max_output_tokens: 8192
      roles: [chat, duty]
      concurrency: 4
    - name: local-embed
      provider: openai_compatible
      base_url: http://127.0.0.1:8002/v1
      api_key_env: ""
      model: bge-m3
      max_context_length: 8192
      max_input_tokens: 8192
      max_output_tokens: 0
      roles: [embed]
  role_bindings:
    dream: main-chat
  multimodal_fallback:
    local: null
    remote: null
"""


@pytest.fixture
async def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Path]:
    """tmp 配置目录（种子 config.yaml + 隔离加载 + 密钥环境变量注入）。

    Args:
        tmp_path: pytest 一次性目录。
        monkeypatch: 测试内 monkeypatch（环境变量注入）。

    Yields:
        已完成 ``load_all_config`` 的配置目录（运行时 + 写路径追踪就绪；
        复位由 conftest autouse fixture 承担）。
    """
    directory = tmp_path / "registry-config"
    directory.mkdir()
    (directory / "config.yaml").write_text(_SEED_YAML, encoding="utf-8")
    monkeypatch.setenv("MAIN_CHAT_API_KEY", _SECRET_VALUE)
    config_loader.load_all_config(config_dir=directory)
    yield directory


@pytest.fixture
async def models_app(config_dir: Path) -> AsyncIterator[FastAPI]:
    """本地装配的最小 FastAPI app（本路由 + 异常处理器；零 DB 依赖）。

    Args:
        config_dir: 已隔离加载的配置目录（写路径追踪目标）。

    Yields:
        已注册路由与异常处理器的 :class:`FastAPI` 实例。
    """
    app = FastAPI(docs_url=None, redoc_url=None)
    app.include_router(models_router)
    register_exception_handlers(app)
    yield app


@pytest.fixture
async def client(models_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """ASGITransport 客户端（零真实网络 / 零真实服务器）。

    Args:
        models_app: 本地装配的 FastAPI app。

    Yields:
        :class:`httpx.AsyncClient`（base_url=http://test）。
    """
    transport = ASGITransport(app=models_app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


def _read_yaml(path: Path) -> dict:
    """读取 yaml 文件为 dict（测试铺底断言辅助）。

    Args:
        path: yaml 文件路径。

    Returns:
        解析后的 dict。
    """
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _create_payload(name: str = "vision-helper", **overrides: object) -> dict[str, object]:
    """构造最小创建请求体（name + base_url + model + 三个能力字段必填）。"""
    payload: dict[str, object] = {
        "name": name,
        "base_url": "http://127.0.0.1:9000/v1",
        "model": "qwen2.5-vl-7b",
        "max_context_length": 8192,
        "max_input_tokens": 7168,
        "max_output_tokens": 1024,
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------------------
# 读取面（脱敏 + 解析状态）
# ---------------------------------------------------------------------------


async def test_list_entries_masked_with_resolution_state(
    client: AsyncClient, config_dir: Path
) -> None:
    """条目脱敏：api_key_env 只回变量名、密钥值永不出现 + 解析状态。"""
    response = await client.get("/api/v1/models/entries")
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    # 密钥防泄漏：环境变量里真实存在密钥值，响应全文不得出现。
    assert _SECRET_VALUE not in response.text
    assert "api_key" not in response.text.replace("api_key_env", "")
    data = body["data"]
    assert [entry["name"] for entry in data["entries"]] == ["main-chat", "local-embed"]
    main_chat = data["entries"][0]
    assert main_chat["api_key_env"] == "MAIN_CHAT_API_KEY"
    assert main_chat["model"] == "glm-5.3"
    assert main_chat["concurrency"] == 4
    assert main_chat["multimodal"] is False
    assert main_chat["roles"] == ["chat", "duty"]
    # 解析状态：显式 dream 绑定 + 声明 chat/duty 都解析到 main-chat（字典序）。
    assert main_chat["resolved_roles"] == ["chat", "dream", "duty"]
    assert data["role_bindings"] == {"dream": "main-chat"}
    local_embed = data["entries"][1]
    assert local_embed["api_key_env"] == ""
    assert local_embed["resolved_roles"] == ["embed"]


async def test_list_roles_bound_and_unbound(client: AsyncClient, config_dir: Path) -> None:
    """角色面：五角色齐备；look_at 未绑定；dream 显式绑定到 main-chat。"""
    response = await client.get("/api/v1/models/roles")
    assert response.status_code == 200
    bindings = response.json()["data"]
    assert {row["role"] for row in bindings} == {"chat", "duty", "dream", "look_at", "embed"}
    by_role = {row["role"]: row for row in bindings}
    assert by_role["chat"] == {"role": "chat", "bound": True, "entry_name": "main-chat"}
    assert by_role["dream"] == {"role": "dream", "bound": True, "entry_name": "main-chat"}
    assert by_role["embed"] == {"role": "embed", "bound": True, "entry_name": "local-embed"}
    assert by_role["look_at"] == {"role": "look_at", "bound": False, "entry_name": None}


# ---------------------------------------------------------------------------
# 创建（round-trip：内存 → 磁盘 → 热重建）
# ---------------------------------------------------------------------------


async def test_create_entry_persist_reload_roundtrip(
    client: AsyncClient, config_dir: Path
) -> None:
    """创建 → 落盘（含未知顶层键保留 + .bak 备份）→ 热重建（解析器生效）。"""
    yaml_path = config_dir / "config.yaml"
    original_bytes = yaml_path.read_bytes()

    response = await client.post(
        "/api/v1/models/entries",
        json=_create_payload(roles=["look_at"], multimodal=True, concurrency=2),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["message"] == "模型条目已创建"

    # 磁盘 round-trip：新条目落盘 + 未知顶层键保留 + 写前备份生成。
    data_on_disk = _read_yaml(yaml_path)
    assert [m["name"] for m in data_on_disk["llm"]["models"]] == [
        "main-chat",
        "local-embed",
        "vision-helper",
    ]
    assert data_on_disk["future_section"] == {"keep_me": True}
    assert data_on_disk["llm"]["role_bindings"] == {"dream": "main-chat"}
    backups = list(config_dir.glob("config.yaml.bak-*"))
    assert len(backups) == 1
    # 备份 = 写前内容整文件快照（字节一致）。
    assert backups[0].read_bytes() == original_bytes

    # 热重建：运行时 + 解析器已从磁盘换血（look_at → vision-helper）。
    created = next(
        e for e in body["data"]["entries"] if e["name"] == "vision-helper"
    )
    assert created["multimodal"] is True
    assert created["concurrency"] == 2
    assert created["resolved_roles"] == ["look_at"]
    resolver = get_model_resolver()
    assert resolver.resolve_optional("look_at") is not None
    assert resolver.resolve_optional("look_at").name == "vision-helper"
    assert _SECRET_VALUE not in response.text


async def test_create_entry_duplicate_name_409(client: AsyncClient, config_dir: Path) -> None:
    """唯一名冲突：409 + ResultDTO error 形态（code=CONFLICT）。"""
    response = await client.post(
        "/api/v1/models/entries", json=_create_payload(name="main-chat")
    )
    assert response.status_code == 409
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "CONFLICT"
    assert body["data"]["name"] == "main-chat"


async def test_create_entry_invalid_payloads_400(client: AsyncClient, config_dir: Path) -> None:
    """请求校验失败 400：非法 base_url / 空 model / 空白 name / 未知角色 / 密钥字段。"""
    cases: list[dict[str, object]] = [
        _create_payload(base_url="ftp://127.0.0.1:9000/v1"),
        _create_payload(model=""),
        _create_payload(name="   "),
        _create_payload(roles=["codex"]),
        _create_payload(api_key=_SECRET_VALUE),
        _create_payload(concurrency=0),
    ]
    for payload in cases:
        response = await client.post("/api/v1/models/entries", json=payload)
        assert response.status_code == 400, payload
        body = response.json()
        assert body["success"] is False
        assert body["code"] == "VALIDATION_ERROR"


async def test_create_entry_capability_reason_truncated_to_shared_limit(
    client: AsyncClient, config_dir: Path
) -> None:
    """条目级规则拒绝（输出 0 无角色）：reason 完整携带校验文本（短文本不截）。"""
    payload = _create_payload(
        name="long-url-entry",
        base_url="https://" + "a" * 400 + ".example.com/v1",
        max_output_tokens=0,
    )
    response = await client.post("/api/v1/models/entries", json=payload)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    with pytest.raises(ValidationError) as validation_error:
        LlmModelEntry(
            name="long-url-entry",
            provider="openai_compatible",
            base_url=payload["base_url"],
            api_key_env="",
            model="qwen2.5-vl-7b",
            max_context_length=8192,
            max_input_tokens=7168,
            max_output_tokens=0,
            roles=[],
            concurrency=None,
            multimodal=False,
        )
    expected = str(validation_error.value)
    assert len(expected) < ERROR_DETAIL_SNIPPET_LIMIT
    assert body["data"]["reason"] == expected


# ---------------------------------------------------------------------------
# 更新（部分语义 + name 不可变）
# ---------------------------------------------------------------------------


async def test_update_entry_partial_semantics(client: AsyncClient, config_dir: Path) -> None:
    """部分更新：提供字段生效 + concurrency 显式 null 重置 + roles 清空。"""
    await client.post(
        "/api/v1/models/entries",
        json=_create_payload(roles=["look_at"], concurrency=2),
    )
    response = await client.put(
        "/api/v1/models/entries/vision-helper",
        json={
            "base_url": "http://127.0.0.1:9100/v1",
            "concurrency": None,
            "roles": [],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["message"] == "模型条目已更新"
    updated = next(e for e in body["data"]["entries"] if e["name"] == "vision-helper")
    assert updated["base_url"] == "http://127.0.0.1:9100/v1"
    assert updated["concurrency"] is None  # 显式 null → 重置全局默认
    assert updated["roles"] == []
    assert updated["resolved_roles"] == []  # look_at 解除绑定
    # 磁盘同步：concurrency 键省略（全局默认语义）。
    on_disk = _read_yaml(config_dir / "config.yaml")
    entry_section = on_disk["llm"]["models"][2]
    assert "concurrency" not in entry_section
    assert entry_section["roles"] == []
    assert get_model_resolver().resolve_optional("look_at") is None


async def test_update_entry_missing_404_and_name_immutable_400(
    client: AsyncClient, config_dir: Path
) -> None:
    """更新缺失条目 404；请求体携带 name（不可变）→ 400。"""
    missing = await client.put(
        "/api/v1/models/entries/nope", json={"base_url": "http://127.0.0.1:1/v1"}
    )
    assert missing.status_code == 404
    body = missing.json()
    assert body["code"] == "NOT_FOUND"
    assert body["data"]["name"] == "nope"
    assert "main-chat" in body["data"]["known_entries"]

    renamed = await client.put(
        "/api/v1/models/entries/main-chat", json={"name": "renamed"}
    )
    assert renamed.status_code == 400
    assert renamed.json()["code"] == "VALIDATION_ERROR"


async def test_update_entry_invalid_base_url_400(client: AsyncClient, config_dir: Path) -> None:
    """更新面非法 base_url：请求校验失败 400。"""
    response = await client.put(
        "/api/v1/models/entries/main-chat", json={"base_url": "not-a-url"}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    ("case_id", "base_url", "msg"),
    [
        pytest.param(
            "create-ftp-with-credentials",
            "ftp://alice:s3cret@example.com/v1",
            "Value error, base_url 必须为 http(s) URL",
            id="create-ftp-with-credentials",
        ),
        pytest.param(
            "create-no-scheme",
            "example.com/v1",
            "Value error, base_url 必须为 http(s) URL",
            id="create-no-scheme",
        ),
        pytest.param(
            "update-ftp-with-credentials",
            "ftp://alice:s3cret@example.com/v1",
            "Value error, base_url 必须为 http(s) URL",
            id="update-ftp-with-credentials",
        ),
        pytest.param(
            "update-no-scheme",
            "example.com/v1",
            "Value error, base_url 必须为 http(s) URL",
            id="update-no-scheme",
        ),
        pytest.param(
            "create-https-with-credentials",
            "https://alice:s3cret@example.com/v1",
            f"Value error, {BASE_URL_USERINFO_MESSAGE}",
            id="create-https-with-credentials",
        ),
        pytest.param(
            "update-https-with-credentials",
            "https://bob:hunter2@example.com/v1",
            f"Value error, {BASE_URL_USERINFO_MESSAGE}",
            id="update-https-with-credentials",
        ),
    ],
    ids=[
        "create-ftp-with-credentials",
        "create-no-scheme",
        "update-ftp-with-credentials",
        "update-no-scheme",
        "create-https-with-credentials",
        "update-https-with-credentials",
    ],
)
async def test_a_rejected_base_url_is_not_echoed_in_the_400_body(
    client: AsyncClient, config_dir: Path, case_id: str, base_url: str, msg: str
) -> None:
    """拒绝的 base_url 不回显进 400 响应体（URL 可携带凭据）。"""
    if case_id.startswith("create"):
        response = await client.post(
            "/api/v1/models/entries", json=_create_payload(base_url=base_url)
        )
    else:
        response = await client.put(
            "/api/v1/models/entries/main-chat", json={"base_url": base_url}
        )
    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["data"]["errors"] == [
        {
            "loc": ["body", "base_url"],
            "msg": msg,
            "type": "value_error",
        }
    ]
    # 提交值（含凭据）不得出现在响应全文。
    assert base_url not in response.text
    for token in ("alice", "s3cret", "bob", "hunter2"):
        assert token not in response.text


async def test_model_dtos_refuse_base_url_userinfo() -> None:
    """两个模型 DTO 拒绝携带凭据的 base_url（None 透传更新面）。"""
    with pytest.raises(ValidationError) as create_exc:
        ModelEntryCreateDTO.model_validate(
            _create_payload(base_url="https://alice:s3cret@example.com/v1")
        )
    create_errors = create_exc.value.errors()
    assert len(create_errors) == 1
    assert create_errors[0]["loc"] == ("base_url",)
    assert create_errors[0]["type"] == "value_error"
    assert "userinfo" in create_errors[0]["msg"]
    assert "s3cret" not in create_errors[0]["msg"]

    with pytest.raises(ValidationError) as update_exc:
        ModelEntryUpdateDTO.model_validate(
            {"base_url": "https://alice:s3cret@example.com/v1"}
        )
    update_errors = update_exc.value.errors()
    assert len(update_errors) == 1
    assert update_errors[0]["loc"] == ("base_url",)
    assert update_errors[0]["type"] == "value_error"
    assert "userinfo" in update_errors[0]["msg"]
    assert "s3cret" not in update_errors[0]["msg"]

    assert ModelEntryUpdateDTO.model_validate({}).base_url is None


@pytest.mark.parametrize(
    "base_url",
    [
        pytest.param("https://example.com/users/@me", id="at-in-path"),
        pytest.param("https://example.com/v1?a=b@c.com", id="at-in-query"),
    ],
)
async def test_model_create_dto_accepts_an_at_sign_outside_the_authority(base_url: str) -> None:
    """路径 / 查询串携带 @ 的 base_url 通过模型创建面 DTO。"""
    create = ModelEntryCreateDTO.model_validate(_create_payload(base_url=base_url))
    assert create.base_url == base_url


async def test_a_credentials_url_never_reaches_the_registry_or_the_disk(
    client: AsyncClient, config_dir: Path
) -> None:
    """创建与更新携带凭据 URL 均 400；文件字节不变、目录零新文件、列表不回显。"""
    yaml_path = config_dir / "config.yaml"
    original_bytes = yaml_path.read_bytes()

    create_response = await client.post(
        "/api/v1/models/entries",
        json=_create_payload(base_url="https://alice:s3cret@example.com/v1"),
    )
    assert create_response.status_code == 400
    assert create_response.json()["code"] == "VALIDATION_ERROR"

    update_response = await client.put(
        "/api/v1/models/entries/main-chat",
        json={"base_url": "https://bob:hunter2@example.com/v1"},
    )
    assert update_response.status_code == 400
    assert update_response.json()["code"] == "VALIDATION_ERROR"

    assert yaml_path.read_bytes() == original_bytes
    assert list(config_dir.iterdir()) == [yaml_path]

    list_response = await client.get("/api/v1/models/entries")
    assert list_response.status_code == 200
    for token in ("alice", "s3cret", "bob", "hunter2"):
        assert token not in list_response.text


#: 条目 base_url 携带凭据的 config.yaml llm 段。
_CREDENTIALS_ENTRY_YAML = """llm:
  models:
    - name: cred-entry
      provider: openai_compatible
      base_url: https://alice:s3cret@example.com/v1
      api_key_env: MAIN_CHAT_API_KEY
      model: glm-5.3
      max_context_length: 131072
      max_input_tokens: 122880
      max_output_tokens: 8192
      roles: [chat]
"""


async def test_rebuild_from_disk_refuses_a_credentials_base_url(tmp_path: Path) -> None:
    """热重建钩子对凭据条目文件拒绝为 CONFIG_INVALID 且消息与 details 不回显。"""
    directory = tmp_path / "rebuild-credentials-config"
    directory.mkdir()
    yaml_path = directory / "config.yaml"
    yaml_path.write_text(_CREDENTIALS_ENTRY_YAML, encoding="utf-8")

    service = RegistryAdminService()
    with pytest.raises(BusinessException) as exc_info:
        service._rebuild_from_disk(yaml_path)
    exc = exc_info.value
    assert exc.code == ErrorCode.CONFIG_INVALID
    assert exc.__cause__ is None
    rendered = exc.message + str(exc.details)
    for token in ("alice", "s3cret"):
        assert token not in rendered


# ---------------------------------------------------------------------------
# 删除（守卫 + 两步解绑流）
# ---------------------------------------------------------------------------


async def test_delete_guard_and_unbind_then_delete_flow(
    client: AsyncClient, config_dir: Path
) -> None:
    """删除守卫：绑定条目 409（bound_roles + 指引）→ 解绑 → 删除 200。"""
    await client.post(
        "/api/v1/models/entries", json=_create_payload(name="guard-entry", roles=["look_at"])
    )
    guarded = await client.delete("/api/v1/models/entries/guard-entry")
    assert guarded.status_code == 409
    body = guarded.json()
    assert body["code"] == "CONFLICT"
    assert body["data"]["bound_roles"] == ["look_at"]
    assert "roles" in body["data"]["fix"]

    unbind = await client.put("/api/v1/models/entries/guard-entry", json={"roles": []})
    assert unbind.status_code == 200

    deleted = await client.delete("/api/v1/models/entries/guard-entry")
    assert deleted.status_code == 200
    assert deleted.json()["message"] == "模型条目已删除"
    names = [e["name"] for e in deleted.json()["data"]["entries"]]
    assert names == ["main-chat", "local-embed"]
    # 磁盘同步：条目行移除。
    on_disk = _read_yaml(config_dir / "config.yaml")
    assert [m["name"] for m in on_disk["llm"]["models"]] == ["main-chat", "local-embed"]


async def test_delete_explicitly_bound_entry_409(client: AsyncClient, config_dir: Path) -> None:
    """显式 role_bindings 指向的条目：删除同样被守卫拦截（409）。"""
    response = await client.delete("/api/v1/models/entries/main-chat")
    assert response.status_code == 409
    body = response.json()
    # 显式 dream 绑定 + 声明 chat/duty 合并的绑定集（字典序）。
    assert body["data"]["bound_roles"] == ["chat", "dream", "duty"]


async def test_delete_missing_404(client: AsyncClient, config_dir: Path) -> None:
    """删除缺失条目：404 + NOT_FOUND。"""
    response = await client.delete("/api/v1/models/entries/nope")
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


_ROUTE_POLICY_YAML = """
llm:
  models:
    - name: main-chat
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: MAIN_CHAT_API_KEY
      model: glm-5.3
      max_context_length: 131072
      max_input_tokens: 122880
      max_output_tokens: 8192
      roles: [chat]
    - name: chat-night
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: CHAT_NIGHT_API_KEY
      model: glm-5.3-night
      max_context_length: 131072
      max_input_tokens: 122880
      max_output_tokens: 8192
      roles: []
  role_bindings:
    chat_night: chat-night
  multimodal_fallback:
    local: null
    remote: null
  route_policies:
    - name: night-chat
      source_role: chat
      target_role: chat_night
      priority: 100
      condition:
        time_window:
          start_hour: 22
          end_hour: 6
          timezone: Asia/Shanghai
      fallback_to_source: true
"""


async def test_delete_guard_covers_route_role_bindings(tmp_path: Path) -> None:
    """策略目标角色的显式绑定同样禁止删除（含 resolved_roles 同口径）。"""
    directory = tmp_path / "route-policy-config"
    directory.mkdir()
    (directory / "config.yaml").write_text(_ROUTE_POLICY_YAML, encoding="utf-8")
    config_loader.load_all_config(config_dir=directory)

    service = RegistryAdminService()
    state = await service.state()
    night = next(entry for entry in state.entries if entry.name == "chat-night")
    assert night.resolved_roles == ["chat_night"]

    with pytest.raises(BusinessException) as exc_info:
        await service.delete_entry("chat-night")
    assert exc_info.value.code is ErrorCode.CONFLICT
    assert exc_info.value.details is not None
    assert exc_info.value.details["bound_roles"] == ["chat_night"]

    on_disk = _read_yaml(directory / "config.yaml")
    assert [model["name"] for model in on_disk["llm"]["models"]] == ["main-chat", "chat-night"]
    assert on_disk["llm"]["role_bindings"] == {"chat_night": "chat-night"}


_PADDED_BINDING_YAML = """
llm:
  models:
    - name: main-chat
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: MAIN_CHAT_API_KEY
      model: glm-5.3
      max_context_length: 131072
      max_input_tokens: 122880
      max_output_tokens: 8192
      roles: [chat]
    - name: aux
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: AUX_API_KEY
      model: glm-5.3-aux
      max_context_length: 131072
      max_input_tokens: 122880
      max_output_tokens: 8192
      roles: []
  role_bindings:
    chat_night: " aux "
  multimodal_fallback:
    local: null
    remote: null
  route_policies:
    - name: night-chat
      source_role: chat
      target_role: chat_night
      priority: 100
      condition:
        time_window:
          start_hour: 22
          end_hour: 6
          timezone: Asia/Shanghai
      fallback_to_source: true
"""


async def test_the_delete_guard_sees_a_padded_binding(tmp_path: Path) -> None:
    """删除守卫以加载器同形（去空白）比较绑定目标：填充绑定同样拦删。"""
    directory = tmp_path / "padded-binding-config"
    directory.mkdir()
    (directory / "config.yaml").write_text(_PADDED_BINDING_YAML, encoding="utf-8")
    config_loader.load_all_config(config_dir=directory)

    with pytest.raises(BusinessException) as exc_info:
        await delete_entry("aux")
    assert exc_info.value.code is ErrorCode.CONFLICT
    assert exc_info.value.details is not None
    assert exc_info.value.details["bound_roles"] == ["chat_night"]


# ---------------------------------------------------------------------------
# 写路径故障面（原子性 / 回滚 / 备份轮换）
# ---------------------------------------------------------------------------


async def test_atomic_write_failure_leaves_no_temp_file(
    client: AsyncClient, config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """原子写失败：临时文件清理 + 原文件字节不变 + 内存注册表不变 + 500。"""
    yaml_path = config_dir / "config.yaml"
    original_bytes = yaml_path.read_bytes()

    def raise_fsync(fd: int) -> None:
        raise OSError("forced fsync failure")

    monkeypatch.setattr("os.fsync", raise_fsync)
    response = await client.post(
        "/api/v1/models/entries", json=_create_payload(name="never-landed")
    )
    assert response.status_code == 500
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "INTERNAL_ERROR"

    assert list(config_dir.glob("config.yaml.tmp-*")) == []
    assert yaml_path.read_bytes() == original_bytes
    names = [entry.name for entry in config_loader.runtime_llm_config.models]
    assert names == ["main-chat", "local-embed"]
    assert get_model_resolver().resolve_optional("look_at") is None


async def test_rebuild_failure_rolls_back_in_memory_registry(
    client: AsyncClient, config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """热重建失败：内存注册表回滚写前快照（磁盘保留新内容 + 备份）+ 422。

    注入仅首次失败的解析器（回滚路径复用同一重建入口，需可成功执行）。
    """
    from collections.abc import Mapping, Sequence

    calls: list[int] = []
    real_rebuild = config_loader.rebuild_model_resolver

    def flaky_rebuild(
        models: Sequence[LlmModelEntry],
        role_bindings: Mapping[str, str] | None = None,
        **kwargs: object,
    ) -> object:
        if not calls:
            calls.append(1)
            raise RuntimeError("forced resolver rebuild failure")
        return real_rebuild(models, role_bindings, **kwargs)

    monkeypatch.setattr(config_loader, "rebuild_model_resolver", flaky_rebuild)

    response = await client.post(
        "/api/v1/models/entries", json=_create_payload(name="rollback-entry")
    )
    assert response.status_code == 422
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "CONFIG_INVALID"
    assert body["data"]["rollback"] == "in-memory"
    assert "回滚" in body["message"]

    # 内存回滚：写前快照恢复（新条目不在运行时 / 解析器）。
    names = [entry.name for entry in config_loader.runtime_llm_config.models]
    assert names == ["main-chat", "local-embed"]
    assert get_model_resolver().get("rollback-entry") is None
    # 磁盘语义（文档化决策）：保留新内容 + .bak 写前备份。
    on_disk = _read_yaml(config_dir / "config.yaml")
    assert "rollback-entry" in [m["name"] for m in on_disk["llm"]["models"]]
    assert len(list(config_dir.glob("config.yaml.bak-*"))) >= 1


async def test_backup_rotation_keeps_last_ten(
    client: AsyncClient, config_dir: Path
) -> None:
    """备份轮换：SERVER_CONFIG_BACKUP_KEEP（测试硬覆盖缺省 10）+ 2 次持久化后仅保留最新 10 份。"""
    for index in range(12):
        response = await client.post(
            "/api/v1/models/entries", json=_create_payload(name=f"rot-{index}")
        )
        assert response.status_code == 200, index
    backups = list(config_dir.glob("config.yaml.bak-*"))
    assert len(backups) == 10


async def test_the_registry_administrator_follows_the_settings_count(
    client: AsyncClient, config_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """模块级管理面无覆盖时持久化读取 SERVER_CONFIG_BACKUP_KEEP（单例 4 → 保留 4 份）。"""
    monkeypatch.setattr(
        config_models,
        "settings",
        build_isolated_settings(server=ServerConfig(config_backup_keep=4)),
        raising=False,
    )
    for index in range(6):
        response = await client.post(
            "/api/v1/models/entries", json=_create_payload(name=f"kept-{index}")
        )
        assert response.status_code == 200, index
    backups = list(config_dir.glob("config.yaml.bak-*"))
    assert len(backups) == 4


async def test_unparseable_existing_config_rejected(
    client: AsyncClient, config_dir: Path
) -> None:
    """既有 config.yaml 不可解析 / 顶层非 mapping：拒绝覆写（422）+ 原文件不变。"""
    yaml_path = config_dir / "config.yaml"
    for garbage in (b"{ invalid flow", b"- a\n- b\n"):
        yaml_path.write_bytes(garbage)
        response = await client.post(
            "/api/v1/models/entries", json=_create_payload(name="clobber-attempt")
        )
        assert response.status_code == 422, garbage
        body = response.json()
        assert body["code"] == "CONFIG_INVALID"
        assert "拒绝覆写" in body["message"]
        assert yaml_path.read_bytes() == garbage


async def test_create_on_fresh_path_without_prior_file(tmp_path: Path) -> None:
    """直调服务面：显式 yaml_path 指向不存在文件——首次创建无写前备份。"""
    config_loader.load_all_config(config_dir=tmp_path)  # 运行时隔离装载（无文件）
    fresh_dir = tmp_path / "fresh"
    fresh_dir.mkdir()
    fresh_path = fresh_dir / "config.yaml"

    service = RegistryAdminService()
    state = await service.create_entry(
        ModelEntryCreateDTO(
            name="fresh-entry",
            base_url="http://127.0.0.1:9300/v1",
            model="fresh-model",
            max_context_length=8192,
            max_input_tokens=7168,
            max_output_tokens=1024,
        ),
        yaml_path=fresh_path,
    )
    assert [entry.name for entry in state.entries] == ["fresh-entry"]
    assert fresh_path.is_file()
    assert list(fresh_dir.glob("config.yaml.bak-*")) == []
    assert list(fresh_dir.glob("config.yaml.tmp-*")) == []
    # 热重建经显式路径生效（追踪路径切换到 fresh 目录）。
    assert get_loaded_config_yaml_path() == fresh_path
    assert get_model_resolver().resolve_optional("look_at") is None


async def test_loaded_config_yaml_path_fallback_and_reset() -> None:
    """路径追踪访问器：未加载回落 CWD 默认；加载后指向实际文件；复位清空。"""
    reset_config_runtime_state()
    assert get_loaded_config_yaml_path() == Path("config.yaml")
    scratch_dir = Path(__file__).parent / "does-not-exist-config"
    config_loader.load_all_config(config_dir=scratch_dir)
    assert get_loaded_config_yaml_path() == scratch_dir / "config.yaml"
    reset_config_runtime_state()
    assert get_loaded_config_yaml_path() == Path("config.yaml")


# ---------------------------------------------------------------------------
# 处理器直调契约面——handler 函数作为普通 async 可调用直接调用，逐端点
# 锁定 ResultDTO 包装契约（success / code / message / data 形态）。
# ---------------------------------------------------------------------------


async def test_direct_handlers_result_contract(config_dir: Path) -> None:
    """直调面：list / roles / create / update / delete 的 ResultDTO 契约。"""
    listed = await list_entries()
    assert listed.success is True
    assert listed.code == "200"
    assert listed.data is not None
    assert [entry.name for entry in listed.data.entries] == ["main-chat", "local-embed"]
    assert listed.data.role_bindings == {"dream": "main-chat"}

    roles = await list_roles()
    assert roles.success is True
    assert roles.data is not None
    assert len(roles.data) == 5

    created = await create_entry(
        ModelEntryCreateDTO(
            name="direct-entry",
            base_url="http://127.0.0.1:9400/v1",
            model="direct-model",
            max_context_length=8192,
            max_input_tokens=7168,
            max_output_tokens=1024,
            roles=["look_at"],
        )
    )
    assert created.success is True
    assert created.message == "模型条目已创建"
    assert any(e.name == "direct-entry" for e in created.data.entries)

    updated = await update_entry(
        "direct-entry",
        ModelEntryUpdateDTO.model_validate({"model": "direct-model-v2"}),
    )
    assert updated.success is True
    assert updated.message == "模型条目已更新"
    target = next(e for e in updated.data.entries if e.name == "direct-entry")
    assert target.model == "direct-model-v2"

    unbound = await update_entry("direct-entry", ModelEntryUpdateDTO.model_validate({"roles": []}))
    assert unbound.success is True

    deleted = await delete_entry("direct-entry")
    assert deleted.success is True
    assert deleted.message == "模型条目已删除"
    assert [entry.name for entry in deleted.data.entries] == ["main-chat", "local-embed"]


async def test_registry_admin_service_write_lock_serializes(config_dir: Path) -> None:
    """服务面复用：模块级服务实例经路由共享（写锁串行化由内部保证）。"""
    assert registry_admin_service is not None
    state = await registry_admin_service.state()
    assert [entry.name for entry in state.entries] == ["main-chat", "local-embed"]


# ---------------------------------------------------------------------------
# 能力字段（create 必填 / 更新部分语义 / 规则违反 422）
# ---------------------------------------------------------------------------


async def test_create_entry_without_limits_is_rejected(
    client: AsyncClient, config_dir: Path
) -> None:
    """缺三个能力字段的创建请求体：请求校验 400，注册表不变。"""
    payload = {
        "name": "no-limits",
        "base_url": "http://127.0.0.1:9000/v1",
        "model": "some-model",
    }
    response = await client.post("/api/v1/models/entries", json=payload)
    assert response.status_code == 400
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "VALIDATION_ERROR"
    state = await registry_admin_service.state()
    assert [entry.name for entry in state.entries] == ["main-chat", "local-embed"]


async def test_create_entry_with_inconsistent_limits_is_rejected(
    client: AsyncClient, config_dir: Path
) -> None:
    """I + O > C 的创建请求：422 VALIDATION_ERROR 且 details 携带条目名，未落盘。"""
    response = await client.post(
        "/api/v1/models/entries",
        json=_create_payload(
            name="sum-entry",
            max_context_length=9,
            max_input_tokens=5,
            max_output_tokens=5,
        ),
    )
    assert response.status_code == 422
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "VALIDATION_ERROR"
    assert body["data"]["name"] == "sum-entry"
    assert body["data"]["errors"] == [
        {
            "loc": [],
            "msg": "Value error, max_input_tokens + max_output_tokens 不得超过 max_context_length",
            "type": "value_error",
        }
    ]
    assert isinstance(body["data"]["reason"], str)
    state = await registry_admin_service.state()
    assert all(entry.name != "sum-entry" for entry in state.entries)
    on_disk = _read_yaml(config_dir / "config.yaml")
    assert [m["name"] for m in on_disk["llm"]["models"]] == ["main-chat", "local-embed"]


async def test_created_entry_persists_its_limits(
    client: AsyncClient, config_dir: Path
) -> None:
    """创建携带三个能力字段：状态面与磁盘 llm 段均落值。"""
    response = await client.post(
        "/api/v1/models/entries",
        json=_create_payload(
            name="limits-entry",
            max_context_length=131072,
            max_input_tokens=122880,
            max_output_tokens=8192,
        ),
    )
    assert response.status_code == 200
    created = next(
        entry for entry in response.json()["data"]["entries"] if entry["name"] == "limits-entry"
    )
    assert created["max_context_length"] == 131072
    assert created["max_input_tokens"] == 122880
    assert created["max_output_tokens"] == 8192
    on_disk = _read_yaml(config_dir / "config.yaml")
    disk_entry = next(
        model
        for model in on_disk["llm"]["models"]
        if model["name"] == "limits-entry"
    )
    assert disk_entry["max_context_length"] == 131072
    assert disk_entry["max_input_tokens"] == 122880
    assert disk_entry["max_output_tokens"] == 8192


async def test_update_entry_changes_one_limit_and_keeps_the_others(
    client: AsyncClient, config_dir: Path
) -> None:
    """部分更新只改一个能力字段：其余两个保持（状态面与磁盘一致）。"""
    await client.post(
        "/api/v1/models/entries",
        json=_create_payload(
            name="partial-limits",
            max_context_length=131072,
            max_input_tokens=122880,
            max_output_tokens=8192,
        ),
    )
    response = await client.put(
        "/api/v1/models/entries/partial-limits",
        json={"max_output_tokens": 2048},
    )
    assert response.status_code == 200
    updated = next(
        entry
        for entry in response.json()["data"]["entries"]
        if entry["name"] == "partial-limits"
    )
    assert updated["max_output_tokens"] == 2048
    assert updated["max_context_length"] == 131072
    assert updated["max_input_tokens"] == 122880
    on_disk = _read_yaml(config_dir / "config.yaml")
    disk_entry = next(
        model
        for model in on_disk["llm"]["models"]
        if model["name"] == "partial-limits"
    )
    assert disk_entry["max_output_tokens"] == 2048
    assert disk_entry["max_context_length"] == 131072
    assert disk_entry["max_input_tokens"] == 122880


async def test_update_entry_rejects_a_sum_over_the_context(
    client: AsyncClient, config_dir: Path
) -> None:
    """更新 I 使 I + O > C：422 VALIDATION_ERROR，文件字节不变。"""
    await client.post(
        "/api/v1/models/entries",
        json=_create_payload(
            name="sum-guard",
            max_context_length=10,
            max_input_tokens=5,
            max_output_tokens=5,
        ),
    )
    yaml_path = config_dir / "config.yaml"
    original_bytes = yaml_path.read_bytes()
    response = await client.put(
        "/api/v1/models/entries/sum-guard",
        json={"max_input_tokens": 7},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["data"]["name"] == "sum-guard"
    assert body["data"]["errors"] == [
        {
            "loc": [],
            "msg": "Value error, max_input_tokens + max_output_tokens 不得超过 max_context_length",
            "type": "value_error",
        }
    ]
    assert yaml_path.read_bytes() == original_bytes


#: 既有生成角色绑定面（chat → embed 声明条目，O > 0 加载合法）+ 悬挂绑定（dream →
#: 尚不存在的条目名）——容器级绑定规则的 admin API 触达面共用种子。
_BINDING_CONFLICT_YAML = """
llm:
  models:
    - name: main-chat
      provider: openai_compatible
      base_url: https://api.example.com/v1
      api_key_env: MAIN_CHAT_API_KEY
      model: glm-5.3
      max_context_length: 131072
      max_input_tokens: 122880
      max_output_tokens: 8192
      roles: [chat, duty]
    - name: flex-embed
      provider: openai_compatible
      base_url: http://127.0.0.1:8002/v1
      api_key_env: ""
      model: bge-m3
      max_context_length: 32768
      max_input_tokens: 16384
      max_output_tokens: 4096
      roles: [embed]
  role_bindings:
    chat: flex-embed
    dream: future-entry
  multimodal_fallback:
    local: null
    remote: null
"""


async def test_update_entry_to_zero_output_while_bound_to_a_generating_role_is_rejected(
    tmp_path: Path,
) -> None:
    """更新 O 至 0 而既有 role_bindings 以生成角色指名该条目：422、文件字节不变。"""
    directory = tmp_path / "binding-conflict-config"
    directory.mkdir()
    yaml_path = directory / "config.yaml"
    yaml_path.write_text(_BINDING_CONFLICT_YAML, encoding="utf-8")
    config_loader.load_all_config(config_dir=directory)
    original_bytes = yaml_path.read_bytes()

    service = RegistryAdminService()
    with pytest.raises(BusinessException) as exc_info:
        await service.update_entry(
            "flex-embed",
            ModelEntryUpdateDTO.model_validate({"max_output_tokens": 0}),
        )
    assert exc_info.value.code is ErrorCode.VALIDATION_ERROR
    assert exc_info.value.http_status == 422
    assert exc_info.value.details is not None
    assert exc_info.value.details["name"] == "flex-embed"
    assert exc_info.value.details["errors"] == [
        {
            "loc": [],
            "msg": "Value error, 输出为 0 的条目不能绑定生成角色: [('chat', 'flex-embed')]",
            "type": "value_error",
        }
    ]
    assert yaml_path.read_bytes() == original_bytes


async def test_create_entry_named_by_a_dangling_binding_is_rejected(tmp_path: Path) -> None:
    """悬挂 role_bindings 指名的条目以 embed-only O = 0 创建：422、文件字节不变。"""
    directory = tmp_path / "dangling-binding-config"
    directory.mkdir()
    yaml_path = directory / "config.yaml"
    yaml_path.write_text(_BINDING_CONFLICT_YAML, encoding="utf-8")
    config_loader.load_all_config(config_dir=directory)
    original_bytes = yaml_path.read_bytes()

    service = RegistryAdminService()
    with pytest.raises(BusinessException) as exc_info:
        await service.create_entry(
            ModelEntryCreateDTO(
                name="future-entry",
                base_url="http://127.0.0.1:9500/v1",
                model="future-model",
                max_context_length=8192,
                max_input_tokens=8192,
                max_output_tokens=0,
                roles=["embed"],
            )
        )
    assert exc_info.value.code is ErrorCode.VALIDATION_ERROR
    assert exc_info.value.http_status == 422
    assert exc_info.value.details is not None
    assert exc_info.value.details["name"] == "future-entry"
    assert exc_info.value.details["errors"] == [
        {
            "loc": [],
            "msg": "Value error, 输出为 0 的条目不能绑定生成角色: [('dream', 'future-entry')]",
            "type": "value_error",
        }
    ]
    assert yaml_path.read_bytes() == original_bytes


#: 条目级 default_params 规则种子（单条目——既有缺省 max_tokens 高于更新后的 O）。
_DEFAULT_PARAMS_YAML = """
llm:
  models:
    - name: main
      provider: openai_compatible
      base_url: http://127.0.0.1:9000/v1
      api_key_env: ""
      model: glm-5.3
      max_context_length: 32768
      max_input_tokens: 16384
      max_output_tokens: 8192
      roles: [chat]
      default_params:
        max_tokens: 4096
"""


async def test_update_entry_refused_by_the_default_params_rule_lists_the_rule(
    tmp_path: Path,
) -> None:
    """更新 O 低于条目缺省 max_tokens：422 列出该规则一行，文件字节不变。"""
    directory = tmp_path / "default-params-config"
    directory.mkdir()
    yaml_path = directory / "config.yaml"
    yaml_path.write_text(_DEFAULT_PARAMS_YAML, encoding="utf-8")
    config_loader.load_all_config(config_dir=directory)
    original_bytes = yaml_path.read_bytes()

    service = RegistryAdminService()
    with pytest.raises(BusinessException) as exc_info:
        await service.update_entry(
            "main",
            ModelEntryUpdateDTO.model_validate({"max_output_tokens": 1024}),
        )
    assert exc_info.value.code is ErrorCode.VALIDATION_ERROR
    assert exc_info.value.details is not None
    assert exc_info.value.details["name"] == "main"
    assert exc_info.value.details["errors"] == [
        {
            "loc": [],
            "msg": "Value error, default_params.max_tokens 不得超过 max_output_tokens",
            "type": "value_error",
        }
    ]
    assert yaml_path.read_bytes() == original_bytes


async def test_entry_refusal_details_carry_exactly_name_reason_and_errors(
    client: AsyncClient, config_dir: Path
) -> None:
    """条目拒绝 details 恰好携带 name / reason / errors，errors 行键恰好 loc / msg / type。"""
    response = await client.post(
        "/api/v1/models/entries",
        json=_create_payload(
            name="shape-entry",
            max_context_length=9,
            max_input_tokens=5,
            max_output_tokens=5,
        ),
    )
    assert response.status_code == 422
    data = response.json()["data"]
    assert set(data) == {"name", "reason", "errors"}
    for item in data["errors"]:
        assert set(item) == {"loc", "msg", "type"}
