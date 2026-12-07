import assert from 'node:assert/strict'
import test from 'node:test'
import { COPY } from './copy.js'

test('the industry benchmark note is bilingual and does not imply a legal cap', () => {
  const english = COPY.en.results
  const bahasa = COPY.bm.results

  assert.match(english.industryGuideNote, /LIAM \/ MTA \/ PIAM/)
  assert.match(english.industryGuideNote, /26 common services/)
  assert.match(english.industryGuideNote, /not statutory fee caps/)
  assert.match(bahasa.industryGuideNote, /LIAM \/ MTA \/ PIAM/)
  assert.match(bahasa.industryGuideNote, /26 perkhidmatan/)
  assert.match(bahasa.industryGuideNote, /bukan had fi undang-undang/)
  assert.ok(english.industryGuideTitle && english.industryGuideLink)
  assert.ok(bahasa.industryGuideTitle && bahasa.industryGuideLink)
})
