import { useEffect, useState } from 'react'
import { api, type EvalReport } from './api'
import { useLang, useText } from './i18n'
import { modelName } from './model'

export function Results() {
  const t = useText()
  const locale = useLang() === 'pt' ? 'pt-BR' : 'en-GB'
  const [reports, setReports] = useState<EvalReport[]>()
  useEffect(() => {
    api.results().then(setReports, () => {})
  }, [])
  if (!reports)
    return (
      <main className="results">
        <p className="quiet">{t.loading}</p>
      </main>
    )

  const share = (part: number, whole: number) => (whole ? part / whole : 0)
  const percent = (part: number, whole: number) =>
    share(part, whole).toLocaleString(locale, { style: 'percent' })
  const seconds = (s: number | null) =>
    s === null
      ? '-'
      : s < 0.05
        ? '< 0,1 s'.replace(',', locale === 'pt-BR' ? ',' : '.')
        : `${s.toLocaleString(locale, { maximumFractionDigits: 1 })} s`

  return (
    <main className="results">
      <p className="lead">{t.resultsIntro}</p>
      {reports.map((r) => (
        <article key={r.model ?? r.extractor}>
          <h2>{r.model ? modelName(r.model) : t.rulesName}</h2>
          <p className="headline">
            <b>{r.wrong_auto_approved}</b>{' '}
            <span>
              {t.headline(r.wrong_auto_approved)}
              <br />
              {t.ofAuto(r.auto_approved)}
            </span>
          </p>
          <dl className="facts">
            <div>
              <dt>{t.correct}</dt>
              <dd>
                {percent(r.orders_correct, r.orders)}{' '}
                <small>
                  {r.orders_correct}/{r.orders}
                </small>
              </dd>
            </div>
            <div>
              <dt>{t.linesCorrect}</dt>
              <dd>
                {percent(r.lines_correct, r.lines_wanted)}{' '}
                <small>
                  {r.lines_correct}/{r.lines_wanted}
                </small>
              </dd>
            </div>
            <div>
              <dt>{t.automatic}</dt>
              <dd>
                {percent(r.auto_approved, r.orders)}{' '}
                <small>
                  {r.auto_approved}/{r.orders}
                </small>
              </dd>
            </div>
            <div>
              <dt>{t.time}</dt>
              <dd>{seconds(r.median_seconds)}</dd>
            </div>
          </dl>
          <h3>{t.byKind}</h3>
          <ul className="kinds">
            {Object.entries(r.by_kind).map(([kind, s]) => (
              <li key={kind}>
                <span>{t.kinds[kind] ?? kind}</span>
                <i aria-hidden="true">
                  <i style={{ width: `${share(s.orders_correct, s.orders) * 100}%` }} />
                </i>
                <span>
                  {s.orders_correct}/{s.orders}
                </span>
              </li>
            ))}
          </ul>
          <p className="quiet">
            {t.measured} {new Date(`${r.date}T12:00`).toLocaleDateString(locale)}
          </p>
        </article>
      ))}
      {!reports.some((r) => r.extractor === 'ai') && <p className="reasons">{t.noAi}</p>}
      <p className="quiet">{t.synthetic}</p>
    </main>
  )
}
