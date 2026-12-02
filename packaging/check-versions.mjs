// One version, two files: app/package.json and core/pyproject.toml must agree; when RELEASE_TAG
// (e.g. v0.1.0-alpha.1) is given, it must be "v<version>" or "v<version>-<label>".
// Exit 1 with a message otherwise. Usage: node packaging/check-versions.mjs [vX.Y.Z[-label]]
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const app = JSON.parse(readFileSync(join(root, 'app', 'package.json'), 'utf8')).version
const toml = readFileSync(join(root, 'core', 'pyproject.toml'), 'utf8')
const core = /^version\s*=\s*"([^"]+)"/m.exec(toml)?.[1]
const tag = process.argv[2] || process.env.RELEASE_TAG || ''
const problems = []
if (app !== core) problems.push(`app/package.json says ${app}, core/pyproject.toml says ${core}`)
if (tag && !(tag === `v${app}` || tag.startsWith(`v${app}-`))) {
  problems.push(`tag ${tag} does not match version ${app} (expected v${app} or v${app}-<label>)`)
}
if (problems.length) {
  for (const p of problems) console.error(`version check failed: ${p}`)
  process.exit(1)
}
console.log(`versions agree: ${app}${tag ? ` (tag ${tag})` : ''}`)
