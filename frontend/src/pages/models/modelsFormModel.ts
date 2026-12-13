/**
 * 模型条目表单模型（typed form model）：字段态 / 校验 / 请求体转换。
 *
 * 本工程约定：
 * - 创建与编辑共用一套字段态（编辑期 name 只读——后端不可变标识）；
 * - 校验与后端 DTO 契约对齐（name 1-128 / base_url http(s) 且无凭据 / model
 *   1-256 / api_key_env ≤128 / concurrency ≥1 整数或留空 / 三个能力
 *   字段创建与编辑均必填且满足 I + O ≤ C 与 embed 专用 O=0 规则），
 *   前端先拦一道，后端 400/409/422 形态仍可能到达（服务端校验兜底）；
 * - concurrency 的三态：留空 = 创建时全局默认 / 编辑时不变；
 *   「重置全局默认」勾选（仅编辑）= 显式 null；
 * - 三个能力字段：创建与编辑均必填（每个条目必须带全部三个能力数值），
 *   请求体恒携带三个数值；I + O ≤ C 在三个数值均可解析时校验。
 */

import type {
  ModelEntryCreateRequest,
  ModelEntryMasked,
  ModelEntryUpdateRequest,
  ModelRole,
} from '@/types/model-registry'

/** 五角色全集（表单勾选面）。 */
export const MODEL_ROLES: ModelRole[] = ['chat', 'duty', 'dream', 'look_at', 'embed']

/** 角色 → 中文标签。 */
export const ROLE_LABELS: Record<ModelRole, string> = {
  chat: '主对话',
  duty: '值班任务',
  dream: '梦境生成',
  look_at: '多模态查看',
  embed: '向量化',
}

/** 三个能力字段的键（对话框标签与校验文案的键集）。 */
type CapabilityLimitKey = 'max_context_length' | 'max_input_tokens' | 'max_output_tokens'

/** 三个能力字段键 → 中文标签（对话框标签与校验文案的唯一来源）。 */
export const CAPABILITY_LABELS: Record<CapabilityLimitKey, string> = {
  max_context_length: '上下文总长（token）',
  max_input_tokens: '最大输入（token）',
  max_output_tokens: '最大输出（token）',
}

/** 模型条目表单字段态。 */
export interface ModelEntryFormState {
  /** 条目唯一标识（编辑期只读）。 */
  name: string
  /** provider 类型。 */
  provider: string
  /** API 基础 URL（http(s)）。 */
  base_url: string
  /** API Key 环境变量名（空 = 免鉴权端点）。 */
  api_key_env: string
  /** 模型名。 */
  model: string
  /** 上下文总长（token，字符串态；创建与编辑均必填）。 */
  max_context_length: string
  /** 最大输入 token 数（字符串态；创建与编辑均必填）。 */
  max_input_tokens: string
  /** 最大输出 token 数（字符串态；创建与编辑均必填）。 */
  max_output_tokens: string
  /** 声明角色集（勾选面）。 */
  roles: ModelRole[]
  /** 并发上限（字符串态；空 = 创建全局默认 / 编辑不变）。 */
  concurrency: string
  /** 编辑期显式重置并发为全局默认（请求体 concurrency=null）。 */
  resetConcurrency: boolean
  /** 是否支持多模态输入。 */
  multimodal: boolean
}

/** 字段错误集（字段名 → 中文错误文案）。 */
export type ModelEntryFormErrors = Record<string, string>

/** 新建空表单。 */
export function createEmptyEntryForm(): ModelEntryFormState {
  return {
    name: '',
    provider: 'openai_compatible',
    base_url: '',
    api_key_env: '',
    model: '',
    max_context_length: '',
    max_input_tokens: '',
    max_output_tokens: '',
    roles: [],
    concurrency: '',
    resetConcurrency: false,
    multimodal: false,
  }
}

/** 条目读取面 → 表单态（编辑锚点预填）。 */
export function entryToFormState(entry: ModelEntryMasked): ModelEntryFormState {
  return {
    name: entry.name,
    provider: entry.provider,
    base_url: entry.base_url,
    api_key_env: entry.api_key_env,
    model: entry.model,
    max_context_length: String(entry.max_context_length),
    max_input_tokens: String(entry.max_input_tokens),
    max_output_tokens: String(entry.max_output_tokens),
    roles: entry.roles.filter((role): role is ModelRole =>
      (MODEL_ROLES as string[]).includes(role),
    ),
    concurrency: entry.concurrency === null ? '' : String(entry.concurrency),
    resetConcurrency: false,
    multimodal: entry.multimodal,
  }
}

/** base_url 解析（http(s) scheme + 非空 host；不通过返回 null）。 */
function parseHttpBaseUrl(value: string): URL | null {
  try {
    const parsed = new URL(value.trim())
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return null
    }
    if (parsed.host === '') {
      return null
    }
    return parsed
  } catch {
    return null
  }
}

/**
 * base_url 校验（http(s) scheme + 非空 host + 无凭据——与后端 _validate_http_base_url 对齐）。
 * userinfo 判定的例外：`https://@host/v1` 的空 userinfo 在此读作无凭据而放行，由服务端拒绝。
 * 另有既有的解析器差异：`https:///v1`、`https:x//host/v1` 这类没有授权部分的形态，WHATWG 解析器
 * 读得出主机而放行，python 的 `urlparse` 读不出——服务端以「必须为 http(s) URL」拒绝。
 */
export function isValidHttpBaseUrl(value: string): boolean {
  const parsed = parseHttpBaseUrl(value)
  return parsed !== null && parsed.username === '' && parsed.password === ''
}

/** 能力字段表单定义（键 → 边界下限；embed 专用 0 规则单独裁决）。 */
const CAPABILITY_LIMITS: readonly { key: CapabilityLimitKey; min: number }[] = [
  { key: 'max_context_length', min: 1 },
  { key: 'max_input_tokens', min: 1 },
  { key: 'max_output_tokens', min: 0 },
]

/**
 * 表单整体校验：
 * - name（仅创建必校验）：1-128 字符；
 * - provider：必填；
 * - base_url：必填且为 http(s) URL，且不携带凭据（user:pass@）；
 * - model：1-256 字符；
 * - api_key_env：≤128 字符；
 * - concurrency：留空合法；填了须为 ≥1 整数；
 * - 能力字段：创建与编辑均必填——留空即报错（每个模型条目必须带全部
 *   三个能力数值）；填了须为整数（C ≥ 1 / I ≥ 1 / O ≥ 0，O = 0 仅限
 *   只承接 embed 角色的条目）；I + O ≤ C 在三个数值均可解析时校验
 *   （留空 / 非整数的字段已在各自字段报错，不重复计数）。
 *
 * @returns 错误集（空对象 = 校验通过）。
 */
export function validateEntryForm(form: ModelEntryFormState, mode: 'create' | 'edit'): ModelEntryFormErrors {
  const errors: ModelEntryFormErrors = {}
  if (mode === 'create') {
    const name = form.name.trim()
    if (name.length < 1 || name.length > 128) {
      errors['name'] = '条目名必填，且长度为 1-128 个字符'
    }
  }
  if (form.provider.trim() === '') {
    errors['provider'] = 'provider 类型必填'
  }
  const base = parseHttpBaseUrl(form.base_url)
  if (base === null) {
    errors['base_url'] = 'API 基础 URL 必须为 http(s) URL（如 http://127.0.0.1:8001/v1）'
  } else if (base.username !== '' || base.password !== '') {
    errors['base_url'] = 'API 基础 URL 不能携带凭据（user:pass@）——密钥请经 API Key 环境变量名提供'
  }
  const model = form.model.trim()
  if (model.length < 1 || model.length > 256) {
    errors['model'] = '模型名必填，且长度为 1-256 个字符'
  }
  if (form.api_key_env.length > 128) {
    errors['api_key_env'] = 'API Key 环境变量名长度不得超过 128 个字符'
  }
  if (!form.resetConcurrency && form.concurrency.trim() !== '') {
    const parsed = Number(form.concurrency)
    if (!Number.isInteger(parsed) || parsed < 1) {
      errors['concurrency'] = '并发上限须为不小于 1 的整数（留空 = 全局默认/不变）'
    }
  }

  const limitValues: Record<string, number | undefined> = {}
  for (const { key, min } of CAPABILITY_LIMITS) {
    const raw = form[key].trim()
    if (raw === '') {
      errors[key] = `${CAPABILITY_LABELS[key]}不能留空：每个模型条目必须带全部三个能力数值`
      continue
    }
    const parsed = Number(raw)
    if (!Number.isInteger(parsed) || parsed < min) {
      errors[key] =
        key === 'max_output_tokens'
          ? '最大输出须为不小于 0 的整数（0 仅限只承接 embed 角色的条目）'
          : '须为不小于 1 的整数'
      continue
    }
    limitValues[key] = parsed
  }
  const output = limitValues['max_output_tokens']
  if (output === 0 && !(form.roles.length > 0 && form.roles.every((role) => role === 'embed'))) {
    errors['max_output_tokens'] = '最大输出为 0 仅限只承接 embed 角色的条目'
    delete limitValues['max_output_tokens']
  }
  const context = limitValues['max_context_length']
  const input = limitValues['max_input_tokens']
  const outputForSum = limitValues['max_output_tokens']
  if (context !== undefined && input !== undefined && outputForSum !== undefined) {
    if (input + outputForSum > context) {
      errors['max_context_length'] =
        `最大输入 + 最大输出（${input + outputForSum}）不得超过上下文总长（${context}）`
    }
  }
  return errors
}

/** 并发上限收敛（表单字符串 → 请求体数值语义）。 */
function concurrencyToRequestValue(form: ModelEntryFormState): number | null | undefined {
  if (form.resetConcurrency) {
    return null
  }
  const trimmed = form.concurrency.trim()
  if (trimmed === '') {
    return undefined
  }
  const parsed = Number(trimmed)
  return Number.isInteger(parsed) && parsed >= 1 ? parsed : undefined
}

/** 能力字段收敛（表单字符串 → 请求体数值）。 */
function capabilityLimitToNumber(raw: string): number {
  return Number(raw.trim())
}

/**
 * 表单态 → 创建请求体。
 *
 * 前置条件同 formToUpdateRequest：表单已通过 validateEntryForm（能力字段
 * 均为合法数值——留空在提交前已被拦下）。
 */
export function formToCreateRequest(form: ModelEntryFormState): ModelEntryCreateRequest {
  return {
    name: form.name.trim(),
    provider: form.provider.trim(),
    base_url: form.base_url.trim(),
    api_key_env: form.api_key_env.trim(),
    model: form.model.trim(),
    max_context_length: capabilityLimitToNumber(form.max_context_length),
    max_input_tokens: capabilityLimitToNumber(form.max_input_tokens),
    max_output_tokens: capabilityLimitToNumber(form.max_output_tokens),
    roles: form.roles,
    concurrency: concurrencyToRequestValue(form) ?? null,
    multimodal: form.multimodal,
  }
}

/**
 * 表单态 → 部分更新请求体。
 *
 * 前置条件：表单已通过 validateEntryForm（对话框为唯一调用方且提交前
 * 先校验）——能力字段恒携带三个数值（留空在提交前已被拦下）。name 不
 * 携带——后端不可变标识；concurrency 三态：留空 = 缺席 / 填写 = 数值 /
 * 勾选重置 = 显式 null。
 */
export function formToUpdateRequest(form: ModelEntryFormState): ModelEntryUpdateRequest {
  const concurrency = concurrencyToRequestValue(form)
  return {
    provider: form.provider.trim(),
    base_url: form.base_url.trim(),
    api_key_env: form.api_key_env.trim(),
    model: form.model.trim(),
    max_context_length: capabilityLimitToNumber(form.max_context_length),
    max_input_tokens: capabilityLimitToNumber(form.max_input_tokens),
    max_output_tokens: capabilityLimitToNumber(form.max_output_tokens),
    roles: form.roles,
    ...(concurrency === undefined ? {} : { concurrency }),
    multimodal: form.multimodal,
  }
}
