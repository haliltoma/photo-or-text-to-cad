import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
// @ts-expect-error plain .mjs script without types
import { dumpSchema, schemaToTypes } from '../../scripts/gen-types.mjs'

const app = resolve(__dirname, '../..')
const read = (p: string): string => readFileSync(resolve(app, p), 'utf8')

describe('generated wire contracts', () => {
  it('schema/contracts.schema.json matches core/contracts.py', () => {
    expect(dumpSchema()).toBe(read('schema/contracts.schema.json'))
  })
  it('src/shared/contracts.gen.ts matches the committed schema', async () => {
    expect(await schemaToTypes(read('schema/contracts.schema.json'))).toBe(
      read('src/shared/contracts.gen.ts')
    )
  })
  it('knows the station set and statuses the UI depends on', () => {
    const ts = read('src/shared/contracts.gen.ts')
    for (const word of ['passed_waived', 'waivable', 'fix_station', 'station_waived', 'numeric_verify'])
      expect(ts).toContain(word)
  })
})

describe('design tokens', () => {
  it('the app copy equals app/design/tokens.css', () => {
    expect(read('src/renderer/styles/tokens.css')).toBe(read('design/tokens.css'))
  })
})
