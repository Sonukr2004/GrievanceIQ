import { describe, expect, it } from 'vitest'
import { readable, rolePath, taxonomy } from './api'

describe('display and route mappings', () => {
  it('formats API state labels for display', () => {
    expect(readable('CENTRAL_REVIEW')).toBe('Central Review')
    expect(readable(null)).toBe('—')
  })
  it('includes fallback categories and four role workspaces', () => {
    expect(Object.values(rolePath)).toHaveLength(4)
    expect(Object.values(taxonomy).every(items => items.includes('OTHER'))).toBe(true)
  })
})
