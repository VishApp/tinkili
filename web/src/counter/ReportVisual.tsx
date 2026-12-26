import { useState, type CSSProperties } from 'react'
import { money, type ReportInsight, type Series, type Plan, type ForecastQuality } from '../shared/model'
import { useWords } from '../shared/ui'
import './report-visual.css'
import './forecast.css'

const maximum = (series: Series) =>
  series.reduce((max, point) => Math.max(max, point.value ?? 0), 0)
const scale = (value: number, max: number) => (max ? (100 * value) / max : 0) + '%'

const forecastText = {
  en: {
    average: 'Daily average', weekday: 'Weekday pattern', recent: 'Recent sales weighted more',
    sparse: 'Too little history to compare methods', error: 'Average error per day',
    tests: 'one-day checks', baseline: 'Simple average error',
  },
  ml: {
    average: 'ദിവസ ശരാശരി', weekday: 'ആഴ്ചയിലെ ദിവസം അനുസരിച്ച്', recent: 'സമീപകാല വിൽപ്പനയ്ക്ക് കൂടുതൽ ഭാരം',
    sparse: 'രീതികൾ താരതമ്യം ചെയ്യാൻ കണക്കുകൾ പോരാ', error: 'ദിവസത്തെ ശരാശരി പിശക്',
    tests: 'ഒരു ദിവസത്തെ പരിശോധനകൾ', baseline: 'സാധാരണ ശരാശരിയുടെ പിശക്',
  },
  hi: {
    average: 'दैनिक औसत', weekday: 'हफ़्ते के दिन के अनुसार', recent: 'हाल की बिक्री को ज़्यादा वज़न',
    sparse: 'तुलना के लिए रिकॉर्ड कम हैं', error: 'रोज़ की औसत चूक',
    tests: 'एक-दिन के अनुमान जाँचे', baseline: 'साधारण औसत की चूक',
  },
}

function ForecastNote({ data }: { data: ForecastQuality }) {
  const { t, locale } = useWords()
  const words = locale.id === 'ml' ? forecastText.ml : locale.id === 'hi' ? forecastText.hi : forecastText.en
  if (data.method === 'none') return <small>{t('No data')}</small>
  return (
    <div className="forecast-note">
      <span>{words[data.method]} · {data.days} {t(data.days === 1 ? 'Day' : 'days')}</span>
      {data.checks ? (
        <small>
          {data.checks} {words.tests} · {words.error} {data.mae}
          {data.method !== 'average' && <> · {words.baseline} {data.baselineMae}</>}
        </small>
      ) : <small>{words.sparse}</small>}
    </div>
  )
}

function Breakdown({ series, estimate, quality }: {
  series: Series; estimate: boolean; quality?: ForecastQuality[]
}) {
  const { t } = useWords()
  const max = maximum(series)
  const rows = series.map(({ label, value }, i) => (
    <div className="report-row" key={i}>
      <bdi>{t(label)}</bdi>
      <span className="report-track" aria-hidden="true">
        {value !== null && <span style={{ width: scale(value, max) }} />}
      </span>
      <bdi className="report-amount">
        {value === null ? t('No data') : estimate ? value.toLocaleString('en-IN') : money(value)}
      </bdi>
    </div>
  ))
  return (
    <div className="report-visual report-breakdown">
      {estimate && <strong>{t('Buy list')} · {t('Estimate')}</strong>}
      {rows.slice(0, 5)}
      {rows.length > 5 && (
        <details>
          <summary>{t('Show all')} ({rows.length})</summary>
          {rows.slice(5)}
        </details>
      )}
      {quality && (
        <details className="forecast-details">
          <summary>{t('Why')}</summary>
          {quality.map((data, i) => (
            <div key={i}>
              <bdi>{t(series[i].label)}</bdi>
              <ForecastNote data={data} />
            </div>
          ))}
        </details>
      )}
    </div>
  )
}

function Trend({ data }: { data: Exclude<ReportInsight, { kind: 'restock' }> }) {
  const { t, locale, english } = useWords()
  const { series } = data
  const last = series.length - 1
  const [selected, select] = useState(last)
  const max = maximum(series)
  const caption = data.kind === 'sales'
    ? t(data.metric === 'profit' ? 'Gross profit' : 'Daily sales')
    : t(data.product)
  const low = series.reduce((min, point) => Math.min(min, point.value ?? 0), 0)
  const span = max - low
  const format = new Intl.DateTimeFormat(locale.id + '-IN', {
    day: 'numeric',
    month: 'short',
    timeZone: 'Asia/Kolkata',
  })
  const date = (label: string) =>
    /^\d{4}-\d{2}-\d{2}$/.test(label) ? format.format(new Date(label)) : label
  const { label, value } = series[selected]
  const plural: Record<string, string> = {
    pack: 'packs', loaf: 'loaves', piece: 'pieces', bottle: 'bottles', box: 'boxes', bag: 'bags',
  }
  function amount(value: number | null) {
    if (value === null) return t('No data')
    if (data.kind === 'sales') return money(value)
    const unit = english && value !== 1 ? plural[data.unit] ?? data.unit : t(data.unit)
    return value.toLocaleString('en-IN') + ' ' + unit
  }
  const size = {
    '--report-bin': 100 / series.length + '%',
    '--baseline': scale(-low, span),
  } as CSSProperties
  return (
    <div className="report-visual report-trend">
      <div className="report-caption">
        <span><bdi>{caption}</bdi> · <bdi>{date(label)}</bdi></span>
        <bdi className="report-amount">{amount(value)}</bdi>
      </div>
      <div className="report-plot" style={size}>
        {series.map((point, i) => (
          <span key={i} aria-hidden="true" className={i === selected ? 'is-current' : undefined}>
            {point.value === null ? (
              <i className="report-gap" />
            ) : point.value === 0 ? (
              <i className="report-zero" />
            ) : (
              <i
                className={point.value < 0 ? 'report-loss' : undefined}
                style={{
                  height: scale(Math.abs(point.value), span),
                  bottom: scale(Math.min(0, point.value) - low, span),
                }}
              />
            )}
          </span>
        ))}
        <input
          type="range"
          min={0}
          max={last}
          value={selected}
          aria-label={caption}
          aria-valuetext={date(label) + ' · ' + amount(value)}
          onChange={(event) => select(event.currentTarget.valueAsNumber)}
        />
      </div>
      <div className="report-axis" aria-hidden="true">
        <bdi>{date(series[0].label)}</bdi>
        {series.some((point) => point.value === null) && <span>– {t('No data')}</span>}
        <bdi>{date(series[last].label)}</bdi>
      </div>
    </div>
  )
}

export function InventoryTable({ rows, explainOnly }: {
  rows: NonNullable<Plan['stockRows']>; explainOnly?: boolean
}) {
  const { t } = useWords()
  if (!rows.length) return null
  return (
    <div className="report-visual inventory-report">
      {!explainOnly && <table>
        <thead>
          <tr><th>{t('Item')}</th><th>{t('In stock')}</th><th>{t('Buy')}</th></tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.name}>
              <th scope="row">
                <bdi>{t(row.name)}</bdi> <small>{t(row.unit)}</small>
              </th>
              <td>{row.available}</td>
              <td>{row.buy === null ? t('No data') : row.buy ? <strong>+{row.buy}</strong> : '0'}</td>
            </tr>
          ))}
        </tbody>
      </table>}
      <details className="forecast-details">
        <summary>{t('Why')}</summary>
        {rows.map((row) => (
          <div key={row.name}>
            <bdi>{t(row.name)}</bdi>
            {row.days > 0 && <> · {t('Sales')} {row.sold} {t(row.unit)}</>}
            {row.forecast && <ForecastNote data={row.forecast} />}
          </div>
        ))}
      </details>
    </div>
  )
}

export function ReportVisual({ insight }: { insight: ReportInsight }) {
  const { series } = insight
  if (!series.length) return null
  if (insight.kind === 'restock') return <Breakdown series={series} estimate quality={insight.quality} />
  if (insight.kind === 'sales' && insight.period === 'day')
    return <Breakdown series={series} estimate={false} />
  if (series.length < 2) return null
  const key = [insight.kind === 'units' ? insight.item : 'sales', series.length, series[0].label]
  return <Trend key={key.join(':')} data={insight} />
}
