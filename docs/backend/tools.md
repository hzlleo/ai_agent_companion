# 外部工具扩展（extensions_config.json → ToolRegistry）

管理员可在本地 `extensions_config.json` 中声明 HTTP 工具，启动时装配进
`ToolRegistry`，由 duty / chat 工具循环经 LLM function calling 调用。
工具的执行面在 `packages/harness/tools/extension_tools.py`（执行器）与
`extension_registry.py`（装配），配置模型在 `config/models.py`。

## 配置文件与开关

- 路径：`backend/extensions_config.json`（由 `pixi run setup` 从
  `extensions_config.example.json` 复制；运行时由 `config/loader.py` 与
  `config.yaml` 同一 `config_dir` 加载）。
- 总开关：`enabled`（默认 `false`）。文件缺失、`enabled=false` 或
  `tools=[]` 时**零注册**，默认部署不产生该面的日志噪声。
- 同名覆盖：`allow_override_builtin`（默认 `false`）。为 `false` 时，扩展
  工具与任何已注册工具（内置 `get_current_time` / `search_memory`、沙盒 /
  浏览器 / 搜索工具）同名即拒绝注册并记 warning；置 `true` 才放行覆盖。
- 示例数据单一真相源：`ExtensionsConfig.default_tools()`；
  `pixi run gen-examples` 重新生成 `extensions_config.example.json`。

## 字段表

`ExtensionsConfig` 顶层：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `enabled` | bool | `false` | 外部工具扩展总开关 |
| `allow_override_builtin` | bool | `false` | 允许扩展工具覆盖已注册工具 |
| `tools` | list[ExtensionTool] | `[]` | 工具声明列表 |

`ExtensionTool`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | str | 工具名称（唯一标识，进入 LLM 工具面；`^[A-Za-z0-9_-]{1,64}$`） |
| `description` | str | 工具描述（模型调用时机说明） |
| `parameters` | JSON Schema | 工具参数 schema；执行前按此 schema 校验并物化默认值（执行面见下节） |
| `kind` | `"http"` | 执行面类型（当前仅 HTTP） |
| `http` | HttpToolTargetModel | 执行目标（`kind=http` 时必填） |
| `expose_to_peer` | bool | 默认 `false`：仅 owner 回合可见；`true` 才对群聊 peer / 平台 untrusted 回合暴露 |

`HttpToolTargetModel`：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `url` | str | — | 目标地址（http/https；可含 `{参数名}` 占位；**不支持** `{env:}`——密钥请走 header） |
| `method` | `GET` / `POST` | `POST` | POST 发送 JSON body=参数；GET 发送未占位参数为查询串 |
| `headers` | mapping[str, str] | `{}` | 请求头；值可含 `{env:VAR_NAME}` 占位（密钥只存变量名） |
| `timeout_ms` | int | `5000` | 单次请求超时（上限 `30000`） |
| `response_max_bytes` | int | `65536` | 响应体字节上限（流式读取累计超限即中止并受控失败） |
| `result_path` | str | `""` | 从响应 JSON 提取结果的点路径（空 = 整个文档） |

## 参数 JSON Schema 执行面

`parameters` 在构造期编译为参数校验模型，执行前按下列**实际执行面**校验。
编译器按自己的 schema 语义裁决，不依赖「pydantic 碰巧能表达的子集」；未实现
的断言关键字在装配期拒绝，不会静默透传成模型的虚假预期。

- **`type`（严格类型）**：`string` / `integer` / `number` / `boolean` /
  `array` / `object`。**不做字符串强转**——`"2"` 不满足 `integer`，`1` 不满足
  `boolean`，`1` 不满足 `string`；`number` 同时接受整数与浮点。`type` 与
  `enum` / 值约束按**交集**裁决，`type` 不会因出现 `enum` 而失效。
- **可空写法**：`type` 数组仅接受**恰两元素、一个为 `"null"`、另一个为上述
  基类型**的形态（顺序无关，如 `["string", "null"]`），映射为「基类型 |
  None」。混合联合 `["integer", "string"]`、仅 `["null"]`、三元素数组与
  字符串 `"null"` 一律装配期拒绝——混合联合叠加约束会在运行期对不匹配
  分支抛裸异常，因此不进入执行面。
- **`enum`**：成员匹配要求 Python 类型与值都相等（`true` 与 `1` 互不匹配）。
  必填字段的可空枚举只有成员含 `None` 时 `None` 才通过；非必填字段的
  `None` 是「未提供」的物化值。数组元素级 `enum`（`items.enum`）逐元素
  匹配。
- **`default`**：非必填字段的默认值在装配期按类型与全部约束校验；不满足
  约束的默认值使该工具装配失败——避免模型省略参数时在运行期才失败。
- **值约束**：`required`、`pattern`、`minimum` / `maximum`、`minLength` /
  `maxLength`、`items`（数组元素类型与元素级上述约束，含 `enum`）、
  `minItems` / `maxItems`、`additionalProperties`（`false` = 拒绝额外键）。
- **`type` 缺省**：只允许标注类键（`description` / `title` / `default` /
  `examples` / `deprecated` / `$comment` / `format`）与下方「封闭关键字集」
  列出的忽略键，注解为任意值；出现 `enum`、值约束、`items`、`properties`
  等任何非标注键即装配期拒绝（缺类型时无法判定约束归属，静默丢弃会制造
  虚假约束）。
- **封闭关键字集（白名单）**：编译器只接受显式支持的关键字，其余一律装配
  期拒绝——未实现的断言（`oneOf` / `anyOf` / `allOf` / `not` / `if` /
  `then` / `else` / `$ref` / `nullable` / `exclusiveMinimum` /
  `exclusiveMaximum` / `multipleOf` / `uniqueItems` / `contains` /
  `prefixItems` / `minContains` / `unevaluatedItems` / `propertyNames` /
  `patternProperties` / `minProperties` / `maxProperties` /
  `dependentRequired` / `dependentSchemas`）静默透传会让模型按未生效的
  约束组织参数。有 `type` 时允许的键为 `type` / `enum` / `const` /
  `pattern` / `minLength` / `maxLength` / `minimum` / `maximum` /
  `minItems` / `maxItems` / `items`，加上标注与忽略键。忽略键不参与校验：
  `description` / `title` / `default` / `examples` / `deprecated` /
  `$comment` / `format` / `contentEncoding` / `contentMediaType` /
  `contentSchema` / `readOnly` / `writeOnly` / `$defs` / `$id` /
  `$anchor`；嵌套 `object` 的 `properties` / `required` /
  `additionalProperties` 也被接受但不展开——`object` 只校验为映射，内部
  属性约束不进入执行面。
- **布尔 schema 未支持**：`properties` 的值或 `items` 写成 `false` / `true`
  时装配期拒绝（编译器只为映射形态生成字段与元素约束，布尔形态会被静默
  当作空模式）。
- **嵌套数组 enum 未支持**：`items` 的直接层 `enum`（含 `const`）逐元素
  校验；更深的数组元素 `enum`（如 `items.items.enum`，深度 ≥ 2）没有逐
  元素校验器，装配期拒绝而不是静默丢弃。
- **`const` 与 `enum` 交集**：两者同时声明时按「类型与值都相等」求交；
  交集为空（两约束矛盾）装配期拒绝，交集非空则归一为只接受 `const` 值。
- **整数键接受 `.0` 写法**：`minLength` / `maxLength` / `minItems` /
  `maxItems` 接受 `2.0` 这类整值浮点并按整数归一执行；`minimum` /
  `maximum` 本就接受浮点，照常生效。
- **矛盾 schema 装配期拒绝**：`enum` 全部成员都不满足 `type` 与值约束、
  `default` 不满足自身约束、范围倒置（`minimum > maximum` / `minLength >
  maxLength` / `minItems > maxItems`）均使该工具跳过并记录 reason（含工具
  名、属性名与 `enum` / `pattern` / `minimum` 等 JSON Schema 键名），不进入
  注册表。
- **正则方言**：`pattern` 由 pydantic-core 的 Rust regex 引擎裁决。支持
  `\p{L}` 等 Unicode 类；**不支持** lookbehind（`(?<=a)b`）与反向引用
  （`(a)\1`），此类 schema 在装配期以「无法编译」隔离；`$` 只匹配绝对结尾
  （比 Python `re` 严格，`^abc$` 不匹配 `"abc\n"`）。


## 密钥规则

- header 值以 `{env:VAR_NAME}` 引用进程环境变量；构造期缺失即装配失败。
- 占位剔除后的剩余字面仍按密钥形态检查（大小写不敏感）：`Bearer ` /
  `Basic ` / `sk-` 前缀（后跟非空字面）或剩余字面长度 > 32 → 拒绝。
- URL **不支持** `{env:}`（装配期拒绝——运行期不会替换，会按字面发送）；
  URL 禁止 userinfo（`http://user:pass@host`）。
  查询串中的常见密钥参数名（`key` / `token` / `apikey` / `api_key` /
  `api-key` / `secret` / `access_token` / `auth_token`）先剔除 `{...}`
  参数占位，剩余字面 ≥16 字符 → 拒绝，密钥必须改走 header 的 `{env:}`
  占位（`?access_token={user_access_token}` 合法）。
- 加载期拒绝点名位置与规则（`tools.<下标>.http.headers: …`），请求头的值
  不进入启动期报错。

## 装配与可见性

聊天通道与 duty 两个工具面在启动期共用同一装配入口：总开关开启时，扩展
工具同时进入 duty 注册表与通道 chat 注册表（chat 装配不依赖
`DUTY_ENABLED`——只关 duty 时聊天工具面照常携带扩展）。

可见性默认 **owner-only**：`expose_to_peer=false` 的扩展工具名交给
`ChatService`，在非 owner 回合（群聊 peer / 平台 untrusted）从工具列表
结构性剔除；执行面由服务端按本轮可执行名集拦截，不依赖模型是否看到——
模型即使回传被剔除的名字也不进入执行器，反馈与「未注册工具」走同一
受控路径（不区分「存在但本轮不可见」与「不存在」，隐藏工具名不进入
模型上下文）；短路反馈的 `error_code` 与未注册工具同为
`UNREGISTERED_TOOL`，模型无法凭错误码区分二者。`expose_to_peer=true`
才在 peer 回合可见并可执行。内置 `edit_core_memory` 恒为 owner-only
（不受扩展配置影响）。

## 完整示例

```json
{
  "enabled": true,
  "allow_override_builtin": false,
  "tools": [
    {
      "name": "query_local_calendar",
      "description": "查询本地日历服务在指定日期的日程事件。",
      "parameters": {
        "type": "object",
        "properties": {
          "date": {"type": "string", "description": "日期（YYYY-MM-DD）"}
        },
        "required": ["date"],
        "additionalProperties": false
      },
      "kind": "http",
      "http": {
        "url": "http://127.0.0.1:8091/calendar/query",
        "method": "POST",
        "headers": {"X-Auth-Token": "{env:CALENDAR_API_TOKEN}"},
        "timeout_ms": 5000,
        "response_max_bytes": 65536,
        "result_path": "events"
      }
    }
  ]
}
```

## 占位与密钥规则

- **参数占位**：`url` 与 `headers` 值中的 `{参数名}` 在执行期替换为调用
  参数。`url` 占位值做 URL 编码（`/` 也编码）；占位引用的参数必须在
  `parameters.properties` 中声明，否则装配期拒绝该工具。
- **header 换行**：header 占位替换值含 `\r` / `\n` 时受控失败，防止头
  注入。
- **密钥只存 env 名**：header 值用 `{env:VAR_NAME}` 引用环境变量，构造期
  解析；变量缺失时该工具装配失败并被跳过（warn-and-continue），其它工具
  照常注册。模型层拒绝直接写入 `Bearer …`、`sk-…` 或长度超过 32 的
  字面值——长密钥必须走 env 占位。
- **method 与 body**：POST 的 JSON body 为调用参数；GET 仅把未在 URL 占位
  中消费的参数放入查询串。

## 信任边界

扩展端点**由管理员在本地 `extensions_config.json` 中定义**，装配层不做
私网地址拦截（允许 `127.0.0.1` 等本地服务）；信任边界就是该文件本身。
运行时仍强制：协议白名单（`HttpToolTargetModel` 仅接受 http/https）、
请求超时上限、响应字节上限、**禁重定向**（`follow_redirects=False`——端点
不能把请求带向配置之外的地址）。若需限制出站目标，应在管理员配置层
只填受控端点，而不是期待本层做 SSRF 判定。

## 错误语义

工具失败**永不抛出到对话层**：传输失败 / 超时 / 非 2xx / 响应超限 /
非 JSON / `result_path` 未命中均归一为携带 `error_code` 的
`ToolResultModel(ok=False)`，由 LLM 自行决定后续动作（与内置 / 沙盒工具
一致）。非 2xx 错误文本包含状态码与截断后的响应片段（不含响应头）。

失败结果同时携带人读 `error` 与机器码 `error_code`：`error` 供 LLM 理解
并调整下一步，`error_code` 供日志、持久化与测试做稳定分类，两者并存、
互不替代。工具层自产的失败码是封闭词表：

| `error_code` | 触发条件 |
|---|---|
| `UNREGISTERED_TOOL` | 工具名不在注册表（含 chat 回合的 owner-only 短路，见上文可见性） |
| `ARGUMENT_VALIDATION_FAILED` | 调用参数未通过 args_model / schema 校验 |
| `ARGUMENT_VALIDATION_ERROR` | 参数校验器自身抛出非校验异常（已隔离） |
| `EXECUTOR_ERROR` | 执行器抛出非业务异常 |
| `EXTENSION_PLACEHOLDER_MISSING` | 占位引用的参数缺失 |
| `EXTENSION_PLACEHOLDER_INVALID` | 占位替换值含换行（头注入防护） |
| `EXTENSION_TIMEOUT` | 请求超时 |
| `EXTENSION_TRANSPORT_ERROR` | 传输 / URL / 编码错误 |
| `EXTENSION_HTTP_STATUS` | 非 2xx 响应 |
| `EXTENSION_RESPONSE_TOO_LARGE` | 响应体超过字节上限 |
| `EXTENSION_INVALID_JSON` | 响应不是合法 JSON |
| `EXTENSION_RESULT_PATH_MISSING` | `result_path` 未命中 |

执行器抛出 `BusinessException` 时，其 `code` 符合机器码形态（大写蛇形、
≤64 字符）即原样作为 `error_code` 传播（如 `SEARCH_BUDGET_EXCEEDED` /
`LLM_REQUEST_FAILED`），以保留最具体成因；不符合形态的码回退
`EXECUTOR_ERROR`，不破坏「执行恒不上抛」契约。

## 与内置工具的优先级

装配顺序在所有内置 / 平台工具之后；默认 `allow_override_builtin=false`
时扩展工具不能覆盖已注册工具。装配结果记录注册数与跳过数（
`ExtensionRegistrationReportModel`），跳过原因进入 warning 日志。
