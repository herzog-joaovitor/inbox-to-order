import { useEffect, useState, type SubmitEvent } from 'react'
import { api, ApiError, type Sample } from './api'
import { useText } from './i18n'

export function Compose({ onSent }: { onSent: () => void }) {
  const t = useText()
  const [samples, setSamples] = useState<Sample[]>([])
  const [sender, setSender] = useState('')
  const [body, setBody] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [state, setState] = useState<'idle' | 'sending' | 'error' | 'tooMany'>('idle')

  useEffect(() => {
    api.samples().then(setSamples, () => {})
  }, [])

  async function use(sample: Sample) {
    setSender(sample.sender)
    if (!sample.as_pdf) {
      setBody(sample.text)
      setFile(null)
      return
    }
    try {
      const response = await fetch('/sample-order.pdf')
      if (!response.ok) throw new Error()
      setBody('')
      setFile(new File([await response.blob()], 'pedido-7781.pdf', { type: 'application/pdf' }))
    } catch {
      setState('error')
    }
  }

  async function send(event: SubmitEvent) {
    event.preventDefault()
    setState('sending')
    try {
      const order = await api.submit(sender, body, file)
      onSent()
      location.hash = `#/orders/${order.id}`
    } catch (error) {
      setState(error instanceof ApiError && error.status === 429 ? 'tooMany' : 'error')
    }
  }

  return (
    <form className="compose" onSubmit={send}>
      <h1>{t.intro}</h1>
      <p className="label">{t.samplesTitle}</p>
      <div className="samples">
        {samples.map((sample) => (
          <button type="button" key={sample.id} onClick={() => void use(sample)}>
            {t.samples[sample.id]}
          </button>
        ))}
      </div>
      <label>
        {t.sender}
        <input
          required
          maxLength={200}
          value={sender}
          onChange={(e) => setSender(e.target.value)}
        />
      </label>
      <label>
        {t.message}
        <textarea
          className="paper"
          rows={9}
          maxLength={10000}
          required={!file}
          value={body}
          onChange={(e) => setBody(e.target.value)}
        />
      </label>
      <div className="actions">
        <label className="attach">
          <input
            type="file"
            accept="application/pdf"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
          {file ? file.name : t.attach}
        </label>
        {file && (
          <button
            type="button"
            className="icon"
            aria-label={`× ${file.name}`}
            onClick={() => setFile(null)}
          >
            ×
          </button>
        )}
        <button className="primary" disabled={state === 'sending'}>
          {state === 'sending' ? t.sending : t.send}
        </button>
      </div>
      {state === 'error' && (
        <p className="error" role="alert">
          {t.sendFailed}
        </p>
      )}
      {state === 'tooMany' && (
        <p className="error" role="alert">
          {t.tooMany}
        </p>
      )}
      <p className="quiet">{t.privacy}</p>
    </form>
  )
}
