import { Icon } from '../shared/Art'
import type { Plan } from '../shared/model'
import './turn-form.css'

export function TurnForm({ form, busy, send }: {
  form: NonNullable<Plan['form']>
  busy: boolean
  send: (value: string) => void
}) {
  return (
    <form className="turn-form" onSubmit={event => {
      event.preventDefault()
      const values = [...new FormData(event.currentTarget).values()].map(value => String(value).trim())
      if (values.every(Boolean)) send(values.join(' · '))
    }}>
      {form.facts.length > 0 && <p className="review-line" dir="auto">{form.facts.join(' · ')}</p>}
      {form.fields.map((field, index) => (
        <label key={index}>
          <bdi>{field.label}</bdi>
          <input name={'value' + index} type={field.type}
            inputMode={field.type === 'number' ? (field.step === 0.01 ? 'decimal' : 'numeric') : 'text'}
            required min={field.min} max={field.max} step={field.step ?? 1}
            disabled={busy} autoComplete="off" />
        </label>
      ))}
      <button type="submit" disabled={busy} aria-label={form.fields[0].label}>
        <Icon name="arr" size={22} />
      </button>
    </form>
  )
}
