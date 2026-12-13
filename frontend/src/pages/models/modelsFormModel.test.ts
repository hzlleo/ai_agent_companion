import { describe, expect, it } from 'vitest'
import {
  CAPABILITY_LABELS,
  createEmptyEntryForm,
  entryToFormState,
  formToCreateRequest,
  formToUpdateRequest,
  isValidHttpBaseUrl,
  validateEntryForm,
  type ModelEntryFormState,
} from './modelsFormModel'
import { mockModelEntry } from '@/test/server'

describe('isValidHttpBaseUrl', () => {
  it('http(s) + host 合法；其余非法', () => {
    expect(isValidHttpBaseUrl('http://127.0.0.1:8001/v1')).toBe(true)
    expect(isValidHttpBaseUrl('https://api.example.com/v1')).toBe(true)
    expect(isValidHttpBaseUrl('ftp://example.com')).toBe(false)
    expect(isValidHttpBaseUrl('not-a-url')).toBe(false)
    expect(isValidHttpBaseUrl('http://')).toBe(false)
    expect(isValidHttpBaseUrl('')).toBe(false)
  })

  it('F1：携带凭据的 URL 非法；路径携带 @ 合法', () => {
    expect(isValidHttpBaseUrl('https://alice:s3cret@example.com/v1')).toBe(false)
    expect(isValidHttpBaseUrl('https://:s3cret@example.com/v1')).toBe(false)
    expect(isValidHttpBaseUrl('https://example.com/users/@me')).toBe(true)
  })
})

describe('validateEntryForm', () => {
  it('合法创建表单通过', () => {
    const form = {
      ...createEmptyEntryForm(),
      name: 'main',
      base_url: 'http://127.0.0.1:8001/v1',
      model: 'companion-main',
      max_context_length: '131072',
      max_input_tokens: '122880',
      max_output_tokens: '8192',
    }
    expect(Object.keys(validateEntryForm(form, 'create'))).toHaveLength(0)
  })

  it('requires each capability limit in create mode', () => {
    for (const key of ['max_context_length', 'max_input_tokens', 'max_output_tokens'] as const) {
      const form = {
        ...createEmptyEntryForm(),
        name: 'main',
        base_url: 'http://127.0.0.1:8001/v1',
        model: 'companion-main',
        max_context_length: '131072',
        max_input_tokens: '122880',
        max_output_tokens: '8192',
        [key]: '',
      }
      const errors = validateEntryForm(form, 'create')
      expect(errors[key]).toContain(CAPABILITY_LABELS[key])
      expect(errors[key]).toContain('不能留空')
    }
  })

  it('rejects a zero context or input limit', () => {
    const base = {
      ...createEmptyEntryForm(),
      name: 'main',
      base_url: 'http://127.0.0.1:8001/v1',
      model: 'companion-main',
      max_context_length: '131072',
      max_input_tokens: '122880',
      max_output_tokens: '8192',
    }
    expect(validateEntryForm({ ...base, max_context_length: '0' }, 'create')['max_context_length']).toBeTruthy()
    expect(validateEntryForm({ ...base, max_input_tokens: '0' }, 'create')['max_input_tokens']).toBeTruthy()
  })

  it('allows a zero output limit only for embed-only entries', () => {
    const base: ModelEntryFormState = {
      ...createEmptyEntryForm(),
      name: 'main',
      base_url: 'http://127.0.0.1:8001/v1',
      model: 'companion-main',
      max_context_length: '8192',
      max_input_tokens: '8192',
      max_output_tokens: '0',
      roles: ['embed'],
    }
    expect(validateEntryForm(base, 'create')['max_output_tokens']).toBeUndefined()
    const emptyRoles: ModelEntryFormState = { ...base, roles: [] }
    expect(validateEntryForm(emptyRoles, 'create')['max_output_tokens']).toBeTruthy()
  })

  it('rejects a sum of input and output over the context', () => {
    const form = {
      ...createEmptyEntryForm(),
      name: 'main',
      base_url: 'http://127.0.0.1:8001/v1',
      model: 'companion-main',
      max_context_length: '10',
      max_input_tokens: '7',
      max_output_tokens: '5',
    }
    const errors = validateEntryForm(form, 'create')
    expect(errors['max_context_length']).toContain('不得超过上下文总长')
  })

  it('requires each capability limit in edit mode as well', () => {
    const base = entryToFormState(mockModelEntry())
    for (const key of ['max_context_length', 'max_input_tokens', 'max_output_tokens'] as const) {
      const errors = validateEntryForm({ ...base, [key]: '' }, 'edit')
      expect(errors[key]).toContain(CAPABILITY_LABELS[key])
      expect(errors[key]).toContain('不能留空')
      for (const other of ['max_context_length', 'max_input_tokens', 'max_output_tokens'] as const) {
        if (other !== key) {
          expect(errors[other]).toBeUndefined()
        }
      }
    }
  })

  it('checks the sum in edit mode', () => {
    const form = { ...entryToFormState(mockModelEntry()), max_context_length: '20000' }
    const errors = validateEntryForm(form, 'edit')
    expect(errors['max_context_length']).toContain('不得超过上下文总长')
  })

  it('缺 name（创建）/ 非法 base_url / 空 model → 逐字段错误', () => {
    const form = createEmptyEntryForm()
    const errors = validateEntryForm(form, 'create')
    expect(errors['name']).toContain('必填')
    expect(errors['base_url']).toContain('http(s)')
    expect(errors['model']).toContain('必填')
  })

  it('F2：凭据 base_url 报凭据错误；无 scheme 报 http(s) 错误', () => {
    const credentialsForm = {
      ...createEmptyEntryForm(),
      name: 'main',
      base_url: 'https://alice:s3cret@example.com/v1',
      model: 'companion-main',
      max_context_length: '131072',
      max_input_tokens: '122880',
      max_output_tokens: '8192',
    }
    const credentialsErrors = validateEntryForm(credentialsForm, 'create')
    expect(credentialsErrors['base_url']).toContain('不能携带凭据')
    expect(credentialsErrors['base_url']).not.toContain('http(s)')

    const schemeForm = { ...credentialsForm, base_url: 'ftp://example.com' }
    const schemeErrors = validateEntryForm(schemeForm, 'create')
    expect(schemeErrors['base_url']).toContain('http(s)')
    expect(schemeErrors['base_url']).not.toContain('不能携带凭据')
  })

  it('编辑模式不校验 name（不可变）', () => {
    const form = { ...createEmptyEntryForm(), base_url: 'http://x/v1', model: 'm' }
    const errors = validateEntryForm(form, 'edit')
    expect(errors['name']).toBeUndefined()
  })

  it('api_key_env 超长 / concurrency 非法 → 错误', () => {
    const form = {
      ...createEmptyEntryForm(),
      name: 'n',
      base_url: 'http://x/v1',
      model: 'm',
      api_key_env: 'K'.repeat(129),
      concurrency: '0',
    }
    const errors = validateEntryForm(form, 'create')
    expect(errors['api_key_env']).toContain('128')
    expect(errors['concurrency']).toContain('不小于 1')
  })

  it('重置勾选时跳过 concurrency 数值校验', () => {
    const form = {
      ...createEmptyEntryForm(),
      name: 'n',
      base_url: 'http://x/v1',
      model: 'm',
      concurrency: 'abc',
      resetConcurrency: true,
    }
    expect(validateEntryForm(form, 'edit')['concurrency']).toBeUndefined()
  })
})

describe('entryToFormState', () => {
  it('读取面 → 表单态（roles 过滤未知值；concurrency null → 空串）', () => {
    const entry = mockModelEntry({
      roles: ['chat', 'ghost-role'],
      concurrency: 4,
    })
    const form = entryToFormState(entry)
    expect(form.name).toBe('main')
    expect(form.roles).toEqual(['chat'])
    expect(form.concurrency).toBe('4')
    expect(form.resetConcurrency).toBe(false)

    const nullConcurrency = entryToFormState(mockModelEntry({ concurrency: null }))
    expect(nullConcurrency.concurrency).toBe('')
  })
})

describe('formToCreateRequest / formToUpdateRequest', () => {
  it('创建：concurrency 留空 → null（全局默认）', () => {
    const form = { ...createEmptyEntryForm(), name: 'n', base_url: 'http://x/v1', model: 'm' }
    const request = formToCreateRequest(form)
    expect(request.concurrency).toBeNull()
    expect(request.roles).toEqual([])
  })

  it('创建：concurrency 填写 → 数值', () => {
    const form = {
      ...createEmptyEntryForm(),
      name: 'n',
      base_url: 'http://x/v1',
      model: 'm',
      concurrency: '8',
    }
    expect(formToCreateRequest(form).concurrency).toBe(8)
  })

  it('更新：concurrency 三态（留空=缺席 / 填写=数值 / 重置=null）且不携带 name', () => {
    const base = { ...createEmptyEntryForm(), name: 'main', base_url: 'http://x/v1', model: 'm' }
    expect(formToUpdateRequest(base)).not.toHaveProperty('concurrency')
    expect(formToUpdateRequest({ ...base, concurrency: '8' }).concurrency).toBe(8)
    expect(formToUpdateRequest({ ...base, resetConcurrency: true }).concurrency).toBeNull()
    expect(formToUpdateRequest(base)).not.toHaveProperty('name')
  })

  it('formToCreateRequest sends the three limits as numbers', () => {
    const form = {
      ...createEmptyEntryForm(),
      name: 'main',
      base_url: 'http://x/v1',
      model: 'm',
      max_context_length: '131072',
      max_input_tokens: '122880',
      max_output_tokens: '8192',
    }
    const request = formToCreateRequest(form)
    expect(request.max_context_length).toBe(131072)
    expect(request.max_input_tokens).toBe(122880)
    expect(request.max_output_tokens).toBe(8192)
    expect(typeof request.max_context_length).toBe('number')
    expect(typeof request.max_input_tokens).toBe('number')
    expect(typeof request.max_output_tokens).toBe('number')
  })

  it('formToUpdateRequest carries the three limits as numbers', () => {
    const request = formToUpdateRequest(entryToFormState(mockModelEntry()))
    expect(request.max_context_length).toBe(131072)
    expect(request.max_input_tokens).toBe(122880)
    expect(request.max_output_tokens).toBe(8192)
    expect(typeof request.max_context_length).toBe('number')
    expect(typeof request.max_input_tokens).toBe('number')
    expect(typeof request.max_output_tokens).toBe('number')
  })
})
