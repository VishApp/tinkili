import { useState } from 'react'
import { request } from '../shared/api'
import type { Plan } from '../shared/model'
import { useWords } from '../shared/ui'

export function ReportChart({ chart }: { chart: NonNullable<Plan['chart']> }) {
  const { t } = useWords()
  if (!chart.rows.length) return null
  const max = Math.max(1, ...chart.rows.map((r) => Math.abs(r.value ?? 0)))
  const rows = chart.rows.map(({ label, display, value }, index) => (
    <div key={index} className="report-row">
      <bdi>{t(label)}</bdi>
      <span className="report-track" aria-hidden="true">
        {value !== null && <span style={{
          width: (100 * Math.abs(value) / max) + '%',
          backgroundColor: value < 0 ? 'var(--a-danger)' : undefined,
        }} />}
      </span>
      <bdi className="report-amount">{value === null ? t('No data') : display}</bdi>
    </div>
  ))
  return (
    <div className="report-visual report-breakdown">
      {rows.slice(0, 7)}
      {rows.length > 7 && (
        <details>
          <summary>{t('Show all')} ({rows.length})</summary>
          {rows.slice(7)}
        </details>
      )}
    </div>
  )
}

export function RememberReport({ id }: { id: string }) {
  const { t } = useWords()
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  async function remember() {
    setState('saving')
    try {
      await request('remember', { id })
      setState('saved')
    } catch {
      setState('error')
    }
  }
  return (
    <div className="remember-report" role="status">
      {state === 'saved' ? t('Remembered for this shop. Answers use fresh figures.') : (
        <>
          <button type="button" className="link" disabled={state === 'saving'} onClick={remember}>
            {t('Remember this question')}
          </button>
          <small>{state === 'error' ? t('Could not save. Ask again.') : t('Use this calculation for the same wording for 30 days.')}</small>
        </>
      )}
    </div>
  )
}

const reportLabel = (value: string) => value.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase())

type SavedCalculation = {
  id: string
  topic: string
  period: string
  view: string
  lang: string
  hasItem: boolean
  expiresAt: string
}

export function SavedReports() {
  const { t } = useWords()
  const [rules, setRules] = useState<SavedCalculation[]>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  async function refresh(id?: string) {
    if (busy) return
    setBusy(true)
    setError(false)
    try {
      const result = await request<{ rules: SavedCalculation[] }>(
        id ? 'forget' : 'remember', id ? { id } : undefined,
      )
      setRules(result.rules)
    } catch {
      setError(true)
    } finally {
      setBusy(false)
    }
  }
  return (
    <details className="activity" onToggle={e => { if (e.currentTarget.open) void refresh() }}>
      <summary>{t('Saved calculations')}</summary>
      <p className="small">{t('Only the report settings are saved. Every answer uses current records.')}</p>
      <div aria-live="polite">
        {busy && <p className="small">{t('Loading…')}</p>}
        {error && (
          <button className="link" onClick={() => void refresh()}>{t('Could not load. Try again.')}</button>
        )}
        {!busy && !error && !rules?.length && <p className="small">{t('No saved calculations.')}</p>}
        {rules?.map((rule) => (
          <div className="row" key={rule.id}>
            <div>
              <strong>{t(reportLabel(rule.topic))}</strong>
              <p className="small">
                {t(reportLabel(rule.period))} · {rule.lang}
                {rule.view !== 'auto' && <> · {t(rule.view)}</>}
                {rule.hasItem && <> · {t('One item')}</>}
              </p>
              <p className="small">{t('Expires')} {new Date(rule.expiresAt).toLocaleDateString('en-IN', {
                timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric',
              })}</p>
            </div>
            <button type="button" className="link" disabled={busy} onClick={() => void refresh(rule.id)}>
              {t('Forget')}
            </button>
          </div>
        ))}
      </div>
    </details>
  )
}
