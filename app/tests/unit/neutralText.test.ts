import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative, resolve } from 'node:path'
import ts from 'typescript'
import { describe, expect, it } from 'vitest'
import { CLIENT_NAMES } from '../../src/shared/aiClients'

const SRC = resolve(__dirname, '../../src')
/** The one file allowed to name products: the list of AI clients and their documentation. */
const CLIENT_LIST = join(SRC, 'shared', 'aiClients.ts')

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return sourceFiles(path)
    return /\.(ts|tsx)$/.test(name) && !name.endsWith('.gen.ts') ? [path] : []
  })
}

/** Everything the user can read (string, template and JSX text) plus every identifier, with its line. */
function visibleWords(file: string): { kind: string; text: string; line: number }[] {
  const text = readFileSync(file, 'utf8')
  const sf = ts.createSourceFile(
    file,
    text,
    ts.ScriptTarget.Latest,
    true,
    file.endsWith('x') ? ts.ScriptKind.TSX : ts.ScriptKind.TS
  )
  const out: { kind: string; text: string; line: number }[] = []
  const add = (kind: string, node: ts.Node, value: string): void =>
    void out.push({ kind, text: value, line: sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1 })
  const walk = (node: ts.Node): void => {
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) add('string', node, node.text)
    else if (ts.isTemplateHead(node) || ts.isTemplateMiddle(node) || ts.isTemplateTail(node))
      add('template', node, node.text)
    else if (ts.isJsxText(node)) add('jsx-text', node, node.text)
    else if (ts.isIdentifier(node)) add('identifier', node, node.text)
    ts.forEachChild(node, walk)
  }
  walk(sf)
  return out
}

describe('the interface is not tied to one AI', () => {
  const files = sourceFiles(SRC).filter((f) => f !== CLIENT_LIST)

  it('scans the real source tree', () => {
    expect(files.length).toBeGreaterThan(40)
  })

  it('no user-visible text or identifier says "Claude" outside the list of AI clients', () => {
    const hits = files.flatMap((f) =>
      visibleWords(f)
        .filter((w) => /claude/i.test(w.text))
        .map((w) => `${relative(SRC, f)}:${w.line} ${w.kind} ${JSON.stringify(w.text.slice(0, 60))}`)
    )
    expect(hits).toEqual([])
  })

  it('the list of AI clients is where the names live', () => {
    expect(CLIENT_NAMES['claude-code']).toBe('Claude Code')
    expect(CLIENT_NAMES['claude-desktop']).toBe('Claude Desktop')
    expect(visibleWords(CLIENT_LIST).some((w) => /claude/i.test(w.text))).toBe(true)
  })

  it('the checker itself sees a violation (so a clean result means something)', () => {
    const probe = join(SRC, '..', 'tests', 'unit', 'neutralText.test.ts')
    expect(visibleWords(probe).some((w) => w.kind === 'string' && /claude/i.test(w.text))).toBe(true)
  })
})
