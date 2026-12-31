import { useEffect, useRef } from 'react'
import { glossary, translate } from '../preferences'

export default function PreferencesPanel({ preferences, onChange }) {
  const detailsRef = useRef(null)
  const t = (phrase) => translate(preferences.language, phrase)
  useEffect(() => {
    const closeOnOutsideClick = (event) => {
      if (detailsRef.current?.open && !detailsRef.current.contains(event.target)) {
        detailsRef.current.open = false
      }
    }
    document.addEventListener('pointerdown', closeOnOutsideClick)
    return () => document.removeEventListener('pointerdown', closeOnOutsideClick)
  }, [])
  return (
    <details
      ref={detailsRef}
      className="preference-menu"
      onKeyDown={(event) => {
        if (event.key === 'Escape') detailsRef.current.open = false
      }}
    >
      <summary className="btn-ghost">{t('Display & language')}</summary>
      <div className="preferences-backdrop" aria-hidden="true" onClick={() => { detailsRef.current.open = false }} />
      <div className="preference-popover">
        <label>{t('Language')}
          <select value={preferences.language} onChange={(event) => onChange('language', event.target.value)}>
            <option value="en">English</option>
            <option value="es">Español</option>
            <option value="hi">हिन्दी</option>
            <option value="te">తెలుగు</option>
            <option value="ml">മലയാളം</option>
            <option value="ta">தமிழ்</option>
          </select>
        </label>
        {[
          ['largerText', 'Larger text'],
          ['highContrast', 'High contrast'],
          ['keyboardNavigation', 'Keyboard-first navigation'],
          ['reducedMotion', 'Reduce motion'],
          ['plainLanguage', 'Plain-language help'],
        ].map(([key, title]) => <label className="preference-toggle" key={key}>
          <input type="checkbox" checked={preferences[key]} onChange={(event) => onChange(key, event.target.checked)} />
          <span>{t(title)}</span>
        </label>)}
        <p className="field-note">{t('Navigation and glossary are translated. Clinical records remain in their original language.')}</p>
        {preferences.plainLanguage && <section className="plain-language-glossary" aria-label={t('Glossary')}>
          <h2>{t('Glossary')}</h2>
          <dl>{glossary(preferences.language).map(([term, explanation]) => <div key={term}><dt>{term}</dt><dd>{explanation}</dd></div>)}</dl>
        </section>}
      </div>
    </details>
  )
}
