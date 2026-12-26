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
