/**
 * ApiError details 校验错误提取——表单提交失败 toast 附注 / 提示用。
 *
 * 后端 400 校验错误（RequestValidationError）与模型注册表 422 条目裁决
 * （VALIDATION_ERROR）的 details 均携带 ``{errors: [{loc, msg, type}, ...]}``
 * 形态的列表：400 逐字段定位，422 的条目裁决为整体规则（loc 为空）。
 * 本助手从该列表提取可读文本——首条错误的字段路径附注（apiErrorFieldSuffix，
 * loc 以 ``.`` 拼接、数字段渲染为 ``[n]`` 下标、剥离 ``body`` / ``query`` /
 * ``path`` 前缀）与全部条目的拼接提示（apiErrorDetailHint）。
 */

import type { ApiError } from './client'

/** 后端校验错误 details.errors 单条形态（loc 可能混合字符串与下标）。 */
interface FieldErrorItem {
  loc: (string | number)[]
  msg: string
}

/**
 * 判别单条 ``errors`` 条目是否形态合法（``loc`` 为字符串 / 下标数组且
 * ``msg`` 为字符串）。
 *
 * @param item 待判别条目（unknown）。
 * @returns 合法时 true（谓词收窄为 FieldErrorItem）。
 */
function isFieldErrorItem(item: unknown): item is FieldErrorItem {
  if (typeof item !== 'object' || item === null) {
    return false
  }
  const { loc, msg } = item as { loc?: unknown; msg?: unknown }
  if (!Array.isArray(loc) || typeof msg !== 'string') {
    return false
  }
  return loc.every((part) => typeof part === 'string' || typeof part === 'number')
}

/**
 * 提取 details.errors 中全部形态合法的条目。
 *
 * @param details ApiError.details（unknown——形态不保证）。
 * @returns 合法条目列表；details 缺失、errors 非数组或条目形态不符时为空数组。
 */
function fieldErrorItems(details: unknown): FieldErrorItem[] {
  if (typeof details !== 'object' || details === null) {
    return []
  }
  const errors: unknown = (details as { errors?: unknown }).errors
  if (!Array.isArray(errors)) {
    return []
  }
  const items: unknown[] = errors
  return items.filter(isFieldErrorItem)
}

/**
 * 判别并提取 details 中首个形态合法的 ``errors`` 条目。
 *
 * @param details ApiError.details（unknown——形态不保证）。
 * @returns 首条 ``{loc, msg}``；无形态合法条目时返回 null。
 */
function firstFieldError(details: unknown): FieldErrorItem | null {
  return fieldErrorItems(details)[0] ?? null
}

/**
 * 字段路径拼接（loc → 可读路径）。
 *
 * 剥离开头的 ``body`` / ``query`` / ``path`` 段；数字段渲染为前一字段的
 * 下标（``entries[2]``），其余以 ``.`` 相接。
 *
 * @param loc 后端 loc 数组（字符串 / 下标混合）。
 * @returns 形如 ``card.character_book.entries[2].secondary_keys`` 的路径。
 */
export function formatFieldLoc(loc: (string | number)[]): string {
  const parts = loc[0] === 'body' || loc[0] === 'query' || loc[0] === 'path' ? loc.slice(1) : loc
  let result = ''
  for (const part of parts) {
    if (typeof part === 'number') {
      result += `[${part}]`
    } else {
      result += result === '' ? part : `.${part}`
    }
  }
  return result
}

/**
 * toast 附注后缀：首条校验错误的 ``（字段路径: 错误信息）``。
 *
 * @param error 表单提交失败抛出的 ApiError。
 * @returns 形如 ``（card.character_book.entries[2].secondary_keys: selective=True 条目必须…）``
 *     的附注；details 无结构化 errors 时返回空串（无附注）。
 */
export function apiErrorFieldSuffix(error: ApiError): string {
  const first = firstFieldError(error.details)
  if (first === null) {
    return ''
  }
  const path = formatFieldLoc(first.loc)
  if (path === '') {
    return ''
  }
  return `（${path}: ${first.msg}）`
}

/**
 * toast 可读提示：details.errors 全部条目拼为一段文本。
 *
 * 字段定位条目渲染为 ``字段路径: 信息``（路径经 formatFieldLoc）；``loc``
 * 为空的条目——关于整体对象的规则（如模型注册表 422 条目裁决的模型级
 * 校验器）——直接渲染信息本身；条目之间以 ``；`` 相接。模型注册表 422
 * 在 ``reason`` 之外携带与 400 路径相同的 ``errors`` 列表形态。
 *
 * @param error 表单提交失败抛出的 ApiError。
 * @returns 形如 ``max_output_tokens: Input should be …；Value error, …``
 *     的提示；无形态合法条目时返回空串。
 */
export function apiErrorDetailHint(error: ApiError): string {
  return fieldErrorItems(error.details)
    .map((item) => {
      const path = formatFieldLoc(item.loc)
      return path === '' ? item.msg : `${path}: ${item.msg}`
    })
    .join('；')
}
