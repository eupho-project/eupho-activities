// Node 24, no Electron or npm setup required. Only use the synthetic fixture.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { registerHooks } from 'node:module'
import assert from 'node:assert/strict'

const [, , desktop, fixture] = process.argv
const url = pathToFileURL(resolve(desktop, 'src/modules/apps/binding.ts')).href
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL === url && specifier === './descriptor') {
      return next('./descriptor.ts', context)
    }
    return next(specifier, context)
  },
})
const { bindPage, checkReply } = await import(url)
const { app, page, result } = JSON.parse(readFileSync(fixture, 'utf8'))
const binding = bindPage(app, page)
const answer = checkReply(binding, { slot: 'load', date: '2026-01-01' }, result)
assert.equal(answer.readOnly, true)
assert.equal(answer.readonlyRows.length, 4)
console.log(binding.page.title, answer.readonlyRows.map(row => row.text))
