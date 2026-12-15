import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'

const ROOT = process.cwd()
const BASELINE_PATH = path.join(ROOT, 'eslint-baseline.json')
const ESLINT_BIN = path.join(ROOT, 'node_modules', 'eslint', 'bin', 'eslint.js')

const res = spawnSync(process.execPath, [ESLINT_BIN, 'src', '--format', 'json'], {
  cwd: ROOT,
  encoding: 'utf8',
  maxBuffer: 50 * 1024 * 1024,
})

if (!res.stdout) {
  console.error(res.stderr || 'ESLint produced no output.')
  process.exit(res.status || 1)
}

const results = JSON.parse(res.stdout)
const currentCounts = {}
let totalErrors = 0
let totalWarnings = 0
const rulesOfHooksErrors = []

for (const file of results) {
  const rel = path.relative(ROOT, file.filePath).replace(/\\/g, '/')
  for (const msg of file.messages) {
    if (msg.severity === 1) {
      totalWarnings += 1
      continue
    }
    if (msg.severity === 2) {
      totalErrors += 1
      const ruleId = msg.ruleId || 'unknown'
      if (ruleId === 'react-hooks/rules-of-hooks') {
        rulesOfHooksErrors.push(`${rel}:${msg.line}:${msg.column} ${msg.message}`)
      }
      if (!currentCounts[rel]) currentCounts[rel] = {}
      currentCounts[rel][ruleId] = (currentCounts[rel][ruleId] || 0) + 1
    }
  }
}

if (rulesOfHooksErrors.length > 0) {
  console.error('react-hooks/rules-of-hooks errors are never baselined:')
  for (const e of rulesOfHooksErrors) console.error('  ' + e)
  process.exit(1)
}

if (process.argv.includes('--update')) {
  const sorted = Object.fromEntries(
    Object.keys(currentCounts)
      .sort()
      .map((k) => [k, Object.fromEntries(Object.keys(currentCounts[k]).sort().map((r) => [r, currentCounts[k][r]]))])
  )
  fs.writeFileSync(BASELINE_PATH, JSON.stringify({ totalErrors, counts: sorted }, null, 2) + '\n', 'utf8')
  console.log(`Updated eslint-baseline.json: ${totalErrors} baselined errors, ${totalWarnings} warnings.`)
  process.exit(0)
}

if (!fs.existsSync(BASELINE_PATH)) {
  console.error('Missing eslint-baseline.json. Run with --update first.')
  process.exit(1)
}

const baseline = JSON.parse(fs.readFileSync(BASELINE_PATH, 'utf8')).counts || {}
const regressions = []

for (const [file, rules] of Object.entries(currentCounts)) {
  for (const [rule, count] of Object.entries(rules)) {
    const allowed = (baseline[file] && baseline[file][rule]) || 0
    if (count > allowed) {
      regressions.push(`${file} [${rule}]: ${count} > baseline ${allowed}`)
    }
  }
}

if (regressions.length > 0) {
  console.error('ESLint baseline regression detected:')
  for (const r of regressions) console.error('  ' + r)
  process.exit(1)
}

console.log(`ESLint baseline passed (${totalErrors} baselined errors, ${totalWarnings} warnings, 0 regressions, 0 rules-of-hooks errors).`)
