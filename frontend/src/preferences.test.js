import assert from 'node:assert/strict'
import test from 'node:test'
import {
  SUPPORTED_LANGUAGES,
  glossary,
  readPreferences,
  translate,
} from './preferences.js'

const addedLanguages = [
  ['te', 'భాష', 'సమ్మతి'],
  ['ml', 'ഭാഷ', 'സമ്മതം'],
  ['ta', 'மொழி', 'ஒப்புதல்'],
]

for (const [language, languageLabel, consentLabel] of addedLanguages) {
  test(`${language} translates navigation and the patient glossary`, () => {
    assert.equal(translate(language, 'Language'), languageLabel)
    assert.equal(glossary(language)[0][0], consentLabel)
    assert.equal(glossary(language).length, 6)
    assert.notEqual(translate(language, 'Care coordination'), 'Care coordination')
    assert.equal(
      translate(language, 'Good to see you, {name}').includes('{name}'),
      true,
    )
  })
}

test('all six language choices are recognized when reading saved preferences', () => {
  const originalStorage = globalThis.localStorage
  let storedPreferences = ''
  globalThis.localStorage = {
    getItem: (key) => key === 'healthharbor_preferences' ? storedPreferences : null,
  }

  try {
    for (const language of SUPPORTED_LANGUAGES) {
      storedPreferences = JSON.stringify({ language })
      assert.equal(readPreferences().language, language)
    }

    storedPreferences = JSON.stringify({ language: 'unsupported' })
    assert.equal(readPreferences().language, 'en')
  } finally {
    if (originalStorage === undefined) {
      delete globalThis.localStorage
    } else {
      globalThis.localStorage = originalStorage
    }
  }
})
