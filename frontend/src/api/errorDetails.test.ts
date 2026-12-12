import { describe, expect, it } from 'vitest'
import { ApiError } from './client'
import { apiErrorDetailHint, apiErrorFieldSuffix, formatFieldLoc } from './errorDetails'

describe('formatFieldLoc', () => {
  it('剥离 body 前缀 + 点号拼接', () => {
    expect(formatFieldLoc(['body', 'card', 'character_book', 'entries', 2, 'secondary_keys'])).toBe(
      'card.character_book.entries[2].secondary_keys',
    )
  })

  it('query / path 前缀同样剥离；无前缀原样拼接', () => {
    expect(formatFieldLoc(['query', 'persona_id'])).toBe('persona_id')
    expect(formatFieldLoc(['path', 'personaId', 'card'])).toBe('personaId.card')
    expect(formatFieldLoc(['display_name'])).toBe('display_name')
  })

  it('连续下标渲染为多重下标', () => {
    expect(formatFieldLoc(['body', 'rows', 0, 'cells', 3])).toBe('rows[0].cells[3]')
  })
})

describe('apiErrorFieldSuffix', () => {
  it('details.errors 首条 → （路径: 信息）附注', () => {
    const error = new ApiError('请求校验失败', {
      code: 'VALIDATION_ERROR',
      status: 400,
      details: {
        errors: [
          {
            loc: ['body', 'card', 'character_book', 'entries', 2, 'secondary_keys'],
            msg: 'Value error, selective=True 条目必须携带非空 secondary_keys',
            type: 'value_error',
          },
          { loc: ['body', 'name'], msg: 'second error', type: 'value_error' },
        ],
      },
    })
    expect(apiErrorFieldSuffix(error)).toBe(
      '（card.character_book.entries[2].secondary_keys: Value error, selective=True 条目必须携带非空 secondary_keys）',
    )
  })

  it('details 无 errors（null / 非对象 / 空数组 / 形态不符）→ 空串附注', () => {
    expect(apiErrorFieldSuffix(new ApiError('冲突', { details: null }))).toBe('')
    expect(apiErrorFieldSuffix(new ApiError('冲突', { details: 'plain text' }))).toBe('')
    expect(apiErrorFieldSuffix(new ApiError('冲突', { details: { errors: [] } }))).toBe('')
    expect(apiErrorFieldSuffix(new ApiError('冲突', { details: { errors: 'not-array' } }))).toBe('')
    expect(
      apiErrorFieldSuffix(new ApiError('冲突', { details: { errors: [{ loc: 'name', msg: 1 }] } })),
    ).toBe('')
    expect(apiErrorFieldSuffix(new ApiError('冲突', { details: { errors: [{ loc: [], msg: 'x' }] } }))).toBe(
      '',
    )
  })

  it('仅 body 单段 loc（剥离后为空）→ 空串附注', () => {
    expect(
      apiErrorFieldSuffix(
        new ApiError('请求校验失败', {
          details: { errors: [{ loc: ['body'], msg: '整体校验失败' }] },
        }),
      ),
    ).toBe('')
  })
})

describe('apiErrorDetailHint', () => {
  it('整体规则条目（loc 为空）→ 信息本身', () => {
    const error = new ApiError('模型条目能力字段非法', {
      details: {
        errors: [
          {
            loc: [],
            msg: 'Value error, default_params.max_tokens 不得超过 max_output_tokens',
            type: 'value_error',
          },
        ],
      },
    })
    expect(apiErrorDetailHint(error)).toBe(
      'Value error, default_params.max_tokens 不得超过 max_output_tokens',
    )
  })

  it('字段定位条目 → 路径: 信息', () => {
    const error = new ApiError('请求校验失败', {
      details: {
        errors: [
          {
            loc: ['body', 'max_output_tokens'],
            msg: 'Input should be greater than or equal to 0',
            type: 'greater_than_equal',
          },
        ],
      },
    })
    expect(apiErrorDetailHint(error)).toBe('max_output_tokens: Input should be greater than or equal to 0')
  })

  it('多条目 → 以「；」相接', () => {
    const error = new ApiError('请求校验失败', {
      details: {
        errors: [
          { loc: ['body', 'max_output_tokens'], msg: 'first rule', type: 'greater_than_equal' },
          { loc: [], msg: 'whole-entry rule', type: 'value_error' },
        ],
      },
    })
    expect(apiErrorDetailHint(error)).toBe('max_output_tokens: first rule；whole-entry rule')
  })

  it('details 为 null / errors 非数组 / 条目缺 msg / 无 details → 空串', () => {
    expect(apiErrorDetailHint(new ApiError('冲突', { details: null }))).toBe('')
    expect(apiErrorDetailHint(new ApiError('冲突', { details: { errors: 'not-array' } }))).toBe('')
    expect(apiErrorDetailHint(new ApiError('冲突', { details: { errors: [{ loc: ['body', 'name'] }] } }))).toBe('')
    expect(apiErrorDetailHint(new ApiError('冲突', {}))).toBe('')
  })
})
