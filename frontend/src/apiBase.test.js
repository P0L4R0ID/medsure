import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { resolveApiBaseUrl } from './apiBase.js'

test('production API URL points at Render and strips a trailing slash', () => {
  assert.equal(resolveApiBaseUrl(' https://medsure-api.onrender.com/ ', false),
    'https://medsure-api.onrender.com')
})

test('local dev and unconfigured production have clean fallbacks', () => {
  assert.equal(resolveApiBaseUrl(undefined, true), 'http://localhost:8000')
  assert.equal(resolveApiBaseUrl(undefined, false), '')
})

test('Vercel rewrites client-side routes to the SPA', () => {
  const config = JSON.parse(readFileSync(new URL('../vercel.json', import.meta.url), 'utf8'))
  assert.deepEqual(config.rewrites, [{ source: '/(.*)', destination: '/index.html' }])
})
