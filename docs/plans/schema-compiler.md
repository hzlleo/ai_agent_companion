# 扩展工具参数 schema 编译器根修——任务书

> 用户拍板（2026-12-01）：三层切法（己 边界收口 + 丁 `check_schema` 元校验 + 戊 编译器重写），`args_model: type[BaseModel]` 契约不变；B1（约束无 `type`）装配期拒绝；A8（可空枚举）选项 A——`type: [X, "null"]` → `T | None`。
> 真源：本文件 + `docs/LEDGER.md` §2 硬约束全文。Oracle 两轮审查的判定已固化在本文（探针脚本在 `/tmp/opencode/ext_probe/p*.py`，实现方可复用为验收脚本）。
> 分三片 **S1 → S2 → S3**，各自独立提交、独立验收、独立 Oracle 审。S1 先行（消灭 P1，不依赖其他两片）。

## 0. 背景（现状缺陷，全部有探针实证）

编译器 `backend/src/packages/harness/tools/extension_tools.py`（`_annotation_for` :108 / `_field_constraints` :142 / `_reject_inverted_ranges` :197 / `_verify_enum_members` :235 / `_probe_values` :287 / `_verify_args_model` :322 / `_build_args_model` :377，`create_model` :408）把管理员写的 JSON Schema 编译成 pydantic Model，并用「探针值试校验」探测矛盾。

| ID | 级 | 缺陷 |
|---|---|---|
| **D-esc** | **P1** | `create_model`（:408）不在任何 try 内，`register_extension_tools` 只捕 `BusinessException`/`ValidationError` → **11 种管理员可触发形态逃逸到 `_register_extensions` → 进程启动失败**：非法正则、负长度、`minLength: 10**30`、属性名 `_private`（`PydanticUserError`）/ `model_dump`（`ValueError`）、**lookbehind `(?<=a)b` / 反向引用 `(a)\1`**（ECMA-262 合法，pydantic-core 用 Rust regex 不支持 → `SchemaError`）。与 docstring「扩展配置不阻塞启动」矛盾。 |
| D-shadow | P2 | 属性名 `json/copy/schema/model_fields/model_config/model_extra` 遮蔽 BaseModel 属性，仅 `UserWarning` 后照常注册。 |
| A1 | P2 | 顶层 enum 顺序依赖：`["a",1]`+pattern 放行、`[1,"a"]` 拒绝。同一机制覆盖 `null`/`bool` 成员 × `pattern`/`minLength`/`minimum`。根因：`_verify_enum_members` 首个通过即 `return`、裸 `TypeError` 即 `raise`。 |
| A2 | P2 | 两套探测语义：enum 循环「任一通过即放行」vs 通用循环「任一探针裸 TypeError 即拒绝」→ 同一 schema 顶层放行、items 级拒绝。 |
| A3 | P2 | items 级「enum 无成员满足约束」漏检（通用循环 `except ValidationError: continue` 吞掉）→ 注册成死 schema。 |
| A4 | P2 | 跨属性 baseline 污染：`baseline[prop]=probes[0]` + 整模型校验 → 错误归因随属性顺序翻转。 |
| A5 | P2 | **`default` 完全不校验**（无 `validate_default`；探针只测显式值）→ LLM 省略参数时 `minimum`/`enum`/`pattern`/`type` 全绕过；`create_model` 对 5 种坏 default 全部静默。 |
| A6 | P3 | `required` 引用未声明属性静默忽略。 |
| A7 | 观察 | `oneOf/anyOf/allOf/$ref/const/format/nullable` 静默忽略但原样透传进 LLM 工具面（:726-728）。 |
| A8 | P3 | `type: ["string","null"]`（标准可空写法）→ `isinstance(str)` 不命中 → `Any` → 约束全丢。 |
| B1 | P2 | `type` 缺省 → **所有约束丢弃**（三处 `schema_type ==` 门）。 |
| B2 | P2 | `enum=[1,"a"]` 无 type → 恒放行且约束丢弃。 |
| B3 | P2 | **`type` 遇 `enum` 即失效**：`_annotation_for` 看 `type` 之前就返回 `Literal`（:119-125）→ `{"type":"integer","enum":["a","b"]}` 运行期接受 `"a"`。 |
| B5 | 观察 | `enum: []` / 非列表静默忽略。 |
| C2 | P2 | `registry._validate_args`（:238）在 `execute` 的 try 之外，`except (ValidationError, TypeError)` 是异常类型白名单 → 内置手写 `args_model` 的 validator 抛 `KeyError/AttributeError/IndexError/ZeroDivisionError/RecursionError` **直接泄漏出 `execute`**，违反「恒不抛」契约（`chat/service.py:1712`、`duty/duty_service.py:320` 无 try）。 |
| E1 | P3 | skipped reason：跨属性污染时 prop 错；「均不满足」不列成员与冲突约束；约束名用 pydantic 名（`ge`/`min_length`）非 JSON Schema 键名。 |

**架构根因**：编译器没有自己的 schema 语义（是「pydantic 碰巧能表达的子集」）；探测证据单位是「整模型异常类型」而非「单属性单成员结果」；**隔离边界按异常类型而非按边界划定**（装配期与运行期两处同一模式）。

## 1. S1 —— 己：边界收口（Short，先行）

### 1.1 改动

**`extension_tools.py::_build_args_model`**：`create_model(...)`（:408）包进 try：
```python
with warnings.catch_warnings():
    warnings.simplefilter("error", UserWarning)   # D-shadow：遮蔽名 → 装配期拒绝
    try:
        args_model = create_model(...)
    except (jsonschema.exceptions.SchemaError, PydanticUserError, ValueError, TypeError) as exc:
        raise _extension_error(tool_name, f"参数 schema 无法编译: {type(exc).__name__}: {str(exc)[:160]}") from exc
    except UserWarning as exc:
        raise _extension_error(tool_name, f"参数 schema 属性名遮蔽 BaseModel 属性: {exc}") from exc
```
（`jsonschema.exceptions.SchemaError` 在 S2 加入；S1 阶段只列 pydantic 三类 + `UserWarning`。注意 `pydantic_core.SchemaError` 与 `jsonschema.exceptions.SchemaError` 同名——分开 import，别混。）

**`registry.py::_validate_args`**（:238-260）：
- `except (ValidationError, TypeError)` 拆为 `except ValidationError`（保留「参数校验失败」文案 + warning）+ `except Exception`（`logger.opt(exception=True).warning(...)` + 同样返回 `None`；reason 文案「参数校验异常」）。**不要**移进 `execute` 的 try——会把校验失败标成「执行器异常」。
- 删除 :255-257 那段「Literal 叠 pattern 抛裸 TypeError」注释（S3 后失真）。

**`extension_registry.py::register_extension_tools`** 循环：`except BusinessException` / `except ValidationError` 之后加末位 `except Exception` → `logger.opt(exception=True).warning("外部工具装配异常，已跳过: ...")` + skipped（reason = `f"装配异常: {type(exc).__name__}: {str(exc)[:160]}"`）。pydantic 会抛裸 `RuntimeError`（`StrictInt + pattern`），己白名单对未知类型不设防。

### 1.2 验收（探针 `/tmp/opencode/ext_probe/p4_d_escape.py`、`p5_main_escape.py`、`p6b_c_leak.py`、`p12_boundary.py`）

- **p4 矩阵 0 ESCAPED**：D-E1/2/3/4/5/6/11/12/16/18/19/30 全部 skipped 带 reason（含 lookbehind / 反向引用 → reason 含「无法编译」+ pydantic 原文）。
- **p12.1 D-shadow** 6 例（`json/copy/schema/model_fields/model_config/model_extra`）→ skipped；**p12.2 合法 schema 零误伤**（`""`/`my-param`/`a.b` 属性名不触发 UserWarning，照常注册）。
- **p12.4 泄漏矩阵 0 LEAK**：validator 抛 `KeyError/AttributeError/IndexError/ZeroDivisionError/RecursionError` → `execute` 返回 `ok=False`，不抛；`asyncio.CancelledError` 仍传播。
- **p13.2 兜底网**：裸 `RuntimeError` → skipped，日志带 traceback。
- 既有 `test_extension_tools.py` / `test_tools_registry.py` / `test_extension_registry.py` 全绿；`test_execute_mixed_literal_constraint_type_error_isolated` 保留（S3 前仍可达）。
- 新增守卫（`test_extension_tools.py` / `test_tools_registry.py`）：每种逃逸形态至少一条 → `pytest.raises`-free，断言 `report.skipped[0].reason` 含工具名 + 可读原因（机器值：`isinstance`/`in`）；`_validate_args` 的五类泄漏各一条 → `execute` 返回 `ok is False`；兜底网一条。**全 `async def`**（sync 棘轮基线 0）。

## 2. S2 —— 丁：`check_schema` 元校验（Short）

### 2.1 改动

- `backend/pyproject.toml` dev 之外：`jsonschema>=4.20` 进**运行时依赖**（装配期调用，不是 dev）。lock 应恰增 5 包：`jsonschema` / `attrs` / `jsonschema-specifications` / `referencing` / `rpds-py`（Rust `.so`，linux-64 有 manylinux 轮子）。**确认 Docker prod 镜像基础平台有对应轮子**（`docker/Dockerfile` 的基础镜像 → 查 `rpds-py` 该平台 manylinux/musllinux 轮子存在）。
- `extension_tools.py::_build_args_model` 开头、§1.1 的 try 之内：
  ```python
  Draft202012Validator.check_schema(schema.model_dump(exclude_none=True, by_alias=True), format_checker=None)
  ```
  **`format_checker=None` 必须**——默认 format_checker 用 Python `re` 校验 `pattern`，会把 `\p{L}+`/`\z`（Rust 合法）误拒。正则裁决权只归 pydantic-core。`jsonschema.exceptions.SchemaError` → `_extension_error(tool_name, f"参数 schema 非法: {exc.message[:160]}")`。
- **不要**放进 `JsonSchema` config 模型——那会把语义错误升级成整文件 `CONFIG_INVALID`（D-config，loader.py:25 明示 fail-loud），单工具隔离是更好的失败形态。
- 手写三条（`check_schema` 不覆盖）：`set(required) - set(properties)` 非空 → 拒（A6）；`enum == []` → 拒（B5）；`_reject_inverted_ranges` **保留**（`check_schema` 不认为 `minimum>maximum` 是矛盾）。

### 2.2 验收（探针 `p11_meta.py`）

- p11.2 矩阵：REJECT 项（负长度 / `type` 数组重复或非法值 / `enum` 非列表 / `properties` 子值非 schema / `items: [...]` 元组形态）→ skipped；**`\p{L}+` 不被拒**（证明 `format_checker=None` 生效）。
- A6 / 空 enum / 倒置范围三条手写检查各有守卫。
- `pixi.lock` diff 恰 5 包；prod 镜像构建通过（或至少 `pip download rpds-py --platform <镜像平台>` 成功）。

## 3. S3 —— 戊：编译器重写（Medium）

### 3.1 改动

**`_scalar_type(sub) -> tuple[Any, bool]`** 新助手（替代 `_annotation_for` 的 type 分派 + `_field_constraints` 的三处 `==` 门）：
- `type` 为 `str` → `(T, False)`，T ∈ `StrictStr/StrictInt/StrictFloat/bool/list/dict[str, Any]`；`"null"` 字符串、未知 type → 拒（现为 Any）。
- `type` 为 `list` → **恰两元素、含一个 `"null"`、另一个 ∈ 六基类型、顺序无关** → `(T, True)`。其他数组（`["integer","string"]`、`["null"]`、三元素）→ 拒。决定性理由：混合联合叠约束编译通过但运行期对不匹配分支抛裸 `TypeError`——即使 C2 修了该分支也静默不可用。
- `type` 缺省 → `(Any, False)` 但受 §3.2 B1 白名单约束。

**enum → `field_validator(mode="after")`**（删 `_annotation_for` 的 `Literal` 分支 :119-124）：
- 基类型严格（`T | None`），after-validator 做类型严格成员匹配（`type(v) is type(m) and v == m`；`None == None` 通过）→ **type 与 enum AND**（B3），顺序依赖结构上不可能（A1）。
- **None 旁路**：`if v is None and not is_required: return v`——`is_required` 必须由 validator 工厂以 **bool 显式传入**，不能闭包捕获循环变量（Oracle 探针第一版即踩坑）。
- **items 级 enum**：enum 规则推到每个元素（after-validator 遍历列表）——去 `Literal` 后 `list[Annotated[StrictStr, ...]]` 会让 `["c"]` 绕过 enum（现状 enforced）。

**`Field(validate_default=True)`**（A5）：非必填无 default 时 `Field(default=None)`，注解 `T | None`——`validate_default=True` 会校验 None，对 `T | None` 通过；enum 字段靠 §3.1 None 旁路。

**B1 白名单形态**：`type` 缺省时只允许注解类键（`description/title/default/examples/deprecated/$comment`），**其余任何键（含 `enum`、七种值约束）→ 装配期拒**。enum 无 type 自动落入拒绝（疑点 3 判定），无需例外。

**封闭关键字集**（A7）：有 type 的属性也拒绝未实现断言（`oneOf/anyOf/allOf/$ref/nullable/exclusiveMinimum/exclusiveMaximum/multipleOf/uniqueItems/not/if-then-else`）；`format` 进「允许忽略的注解键」（2020-12 默认注解非断言，忽略合规）；`const` 一行归一为单成员 enum。

**`_verify_args_model` 重写**：
- **删** `_probe_values`（:287）+ 通用探针循环。
- **保留但换形态**：enum 成员探针 → `model_validate({name: member})` + loc 过滤到本字段（`error["loc"][0] == name`），**不拼 baseline**；全部成员失败即拒（同时覆盖 B3 与 `enum ∩ 约束 = ∅`）。items 级同形态 `model_validate({name: [member]})`。
- **新增** default 探针：装配期一次 `model_validate({})`，`type != "missing"` 的错误非空即拒（loc 精确定位到坏字段）。
- `_reject_inverted_ranges` **重新挂到逐属性编译路径**（删 `_verify_args_model` 时勿丢）。

**reason 文本**（E1）：统一含工具名、属性名、**JSON Schema 键名**（`minimum`/`minLength`）、冲突成员值。

### 3.2 验收（探针 `p7_proto.py`、`p9_defaults.py`、`p10_types_array.py`、`p13_items_enum.py`）

- **p7 / p9.4**：`["a",1]` 与 `[1,"a"]` 两序结果**完全一致**；`{"type":"integer","enum":["a","b"]}` 两成员 `int_type` → REJECT（B3）；`enum:["a","b"]+pattern:^c$` → REJECT（∩=∅）。
- **p9.2/9.3 D1–D6**：`minimum=5,default=0` / enum 外默认值 / 类型错默认值 / minLength 违反 / 会触发 TypeError 的默认成员 → 全部**装配期**拒；合法 default 放行。
- **p10.1/10.2 A8**：六基类型 `[X,"null"]` 全部正常；`["asc","desc",null]+[string,null]` 必填 → `"asc"`/`None` OK、`"x"` value_error、`5` string_type；enum 不含 null 时 `None` 被 enum 拒；`type:"string"` 时 `None` 被 type 拒。
- **p10.3 疑点 4**：`["integer","string"]` / `["string","null","integer"]` / `["null"]` / `type:"null"` → 全部装配期拒。
- **p13.3 items 级矩阵**：`[1]` → string_type（非裸 TypeError）；`["c"]` 对 `enum:["a","b"]` → 拒；items `enum:[a]+pattern:^b$` → 装配期拒。
- **B1**：`{"pattern":...}` / `{"enum":["a","b"]}` / `{"minimum":5}` 无 type → 拒；`{"description":"x"}` 无 type → 放行（Any）。
- 既有 `test_value_contradictory_schema_rejected_at_assembly` / `test_enum_constraint_with_satisfying_member_accepted` / `test_incompatible_schema_skipped_at_registration` / `test_mixed_literal_with_incompatible_constraint_fails_controlled` **逐条判定**：断言仍成立 → 零改动；行为按拍板变化（如 items 级 `[1,"a"]` 从 skipped 变可用、顶层 `["a",1]` 从放行变拒绝）→ 改断言并在报告列明。
  - **勘误（深审 S3 偏离 2 判定）**：「顶层 `["a",1]` 从放行变拒绝」措辞不准。按 §3.1 的 `type ∧ enum` 交集语义，`type:"string"`+`pattern:"^a$"`+`["a",1]` 的成员 `"a"` 同时满足 type 与 enum 与 pattern → **两序一致：注册**；成员 `1` 被 type 拒（`string_type`）。A1 的缺陷是顺序依赖，闭合 = 两序一致，不等于拒绝。
- `test_execute_mixed_literal_constraint_type_error_isolated`（registry 直测）**保留**——S3 后对扩展工具不可达，仍是内置手写模型的纵深防御。
- `docs/backend/tools.md:58-74` 重写「执行面清单」：type 严格（含 enum）、type 数组规则、B1 白名单、default 校验、封闭关键字集、Rust regex 方言（lookbehind/反向引用不支持，`$` 更严）；删掉顺序依赖的描述。
- `docs/LEDGER.md` §5 记录（主 Agent）。

## 4. 记台账不修（本切片非范围）

- D-config：config 层整文件 fail-loud（loader.py:25 明示策略）；顶层 `type: ["object","null"]` 仍整文件拒。
- 非必填非可空字段显式 `null` 被接受（现状；良性——执行器 `extension_tools.py:619` 剔 None）。
- `^abc$` 对 `"abc\n"`：Python 匹配、Rust 拒（core 更严，良性）。
- 顶层 `parameters.type` 未强制为 `object`。
- E2-E4：skipped reason 无消费者（只落 warning）；chat + duty 装配两次打两次日志；`except ValidationError` 分支在 config 层已校验后不可达。

## 5. 实施纪律（子 Agent 必读）

- **禁任何 git 命令**（含 status/diff/log/add/commit）；禁子代理；只跑本片列出的测试 + 改动文件 `mypy`/`ruff check`；全量门禁由主 Agent 跑。
- **删除或替换既有测试必须在报告中逐条列明**。
- 新增 pytest 断言用机器值，**禁钉措辞**（prose-pin 基线 75）；**全 `async def`**（sync 棘轮基线 0）；禁 `noqa`/`type:ignore`/裸 dict 传 DTO/lazy import。
- 注释 Google Style 中文，禁元数据（禁「Oracle」「任务书」「P1」「戊」字样进代码注释）。
- S1 不碰 S2/S3 范围（不加依赖、不改编译器语义）；S2 不碰 S3 范围（不改 enum/default 语义）；发现范围外问题 → 报告，不修。

## 6. 报告格式

逐条：修改位置（文件:行）/ 新增用例清单 / 既有测试改动清单（列明）/ 变异矩阵 / 验收探针输出（贴关键行）/ 命令 + 退出码 / 偏离任务书之处（逐条理由）。
