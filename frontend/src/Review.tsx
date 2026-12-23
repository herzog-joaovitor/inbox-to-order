import { useEffect, useState } from 'react'
import { api, type Catalog, type Line, type Order } from './api'
import { modelName } from './model'
import { segments } from './highlight'
import { useLang, useText } from './i18n'

async function openPdf(id: number) {
  const tab = window.open('', '_blank') // before the download, or browsers block it as a pop-up
  try {
    const url = URL.createObjectURL(await api.document(id))
    if (tab) tab.location.href = url
  } catch {
    tab?.close()
  }
}

export function Review({
  id,
  catalog,
  onChange,
}: {
  id: number
  catalog: Catalog
  onChange: () => void
}) {
  const t = useText()
  const [order, setOrder] = useState<Order>()
  const [active, setActive] = useState<number | null>(null)

  const settled = order && !['received', 'approved'].includes(order.status)
  useEffect(() => {
    if (settled) return
    const load = () =>
      api.order(id).then(
        (next) => {
          setOrder(next)
          onChange()
        },
        () => {},
      )
    void load()
    const timer = setInterval(load, 1000)
    return () => clearInterval(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, settled])

  if (!order) return <p className="quiet">{t.loading}</p>
  const run = order.extractions.at(-1)

  return (
    <div className="review">
      <section aria-label={t.original}>
        <div className="heading">
          <h2>{t.original}</h2>
          {order.has_pdf && (
            <button type="button" className="link" onClick={() => void openPdf(id)}>
              {t.openPdf}
            </button>
          )}
        </div>
        <div className="paper">
          <p className="from">{order.sender}</p>
          <p className="message">
            {segments(order.source || order.body, order.lines).map((segment, i) =>
              segment.line === null ? (
                segment.text
              ) : (
                <mark
                  key={i}
                  onMouseEnter={() => setActive(segment.line)}
                  onMouseLeave={() => setActive(null)}
                  className={[
                    order.lines[segment.line].flags.length ? 'doubt' : '',
                    active === segment.line ? 'active' : '',
                  ].join(' ')}
                >
                  {segment.text}
                </mark>
              ),
            )}
          </p>
        </div>
        {run && (
          <p className="quiet">
            {t.readBy}{' '}
            {run.model === 'rules'
              ? t.rules
              : `${modelName(run.model)} · ${run.seconds.toFixed(1)} s`}
          </p>
        )}
      </section>
      <section aria-label={t.order}>
        <div className="heading">
          <h2>
            {t.order} #{order.id}
          </h2>
          <em className={`status ${order.status}`}>{t.status[order.status]}</em>
        </div>
        {order.status === 'received' && (
          <p className="quiet" role="status">
            {t.reading}
          </p>
        )}
        {order.error && <p className="error">{t.failed[order.error] ?? order.error}</p>}
        {order.status === 'needs_review' ? (
          <Editor
            order={order}
            catalog={catalog}
            active={active}
            setActive={setActive}
            onSaved={(next) => {
              setOrder(next)
              onChange()
            }}
          />
        ) : (
          order.lines.length > 0 && (
            <Sheet order={order} catalog={catalog} setActive={setActive} active={active} />
          )
        )}
      </section>
    </div>
  )
}

interface Linked {
  active: number | null
  setActive: (line: number | null) => void
}

function Sheet({ order, catalog, active, setActive }: { order: Order; catalog: Catalog } & Linked) {
  const t = useText()
  const lang = useLang()
  const name = (sku: string | null) => catalog.products.find((p) => p.sku === sku)?.name ?? '?'
  return (
    <>
      <dl className="facts">
        <div>
          <dt>{t.customer}</dt>
          <dd>
            {catalog.customers.find((c) => c.code === order.customer_code)?.name ??
              t.unknownCustomer}
          </dd>
        </div>
        <div>
          <dt>{t.po}</dt>
          <dd>{order.po_number ?? t.none}</dd>
        </div>
        <div>
          <dt>{t.delivery}</dt>
          <dd>
            {order.delivery_date
              ? new Date(`${order.delivery_date}T12:00`).toLocaleDateString(
                  lang === 'pt' ? 'pt-BR' : 'en-GB',
                )
              : t.none}
          </dd>
        </div>
      </dl>
      <ol className="lines">
        {order.lines.map((line, i) => (
          <li
            key={i}
            className={active === i ? 'active' : ''}
            onMouseEnter={() => setActive(i)}
            onMouseLeave={() => setActive(null)}
          >
            <b>
              {line.quantity} {line.unit}
            </b>{' '}
            {name(line.sku)} <small>{line.sku}</small>
          </li>
        ))}
      </ol>
      {order.erp_number && <p className="stamp">{order.erp_number}</p>}
      {order.approved_by && (
        <p className="quiet">{order.approved_by === 'auto' ? t.auto : t.person}</p>
      )}
      {order.corrections.length > 0 && (
        <>
          <h3>{t.corrections}</h3>
          <ul className="corrections">
            {order.corrections.map((c, i) => (
              <li key={i}>
                <del>{c.before ?? t.added}</del> → <ins>{c.after ?? t.removed}</ins>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  )
}

type Draft = Line & { key: number }
const REVIEWABLE = (flag: string) => flag !== 'extractor_doubt'

function Editor({
  order,
  catalog,
  active,
  setActive,
  onSaved,
}: { order: Order; catalog: Catalog; onSaved: (order: Order) => void } & Linked) {
  const t = useText()
  const [customer, setCustomer] = useState(order.customer_code ?? '')
  const [po, setPo] = useState(order.po_number ?? '')
  const [delivery, setDelivery] = useState(order.delivery_date ?? '')
  // A product the matcher wasn't sure about starts empty, so nobody approves a guess by habit.
  const [lines, setLines] = useState<Draft[]>(() =>
    order.lines.map((line, key) => ({
      ...line,
      key,
      sku: line.flags.some((f) => f === 'product_unknown' || f === 'product_ambiguous')
        ? null
        : line.sku,
    })),
  )
  const [state, setState] = useState<'idle' | 'saving' | 'error'>('idle')
  const bySku = new Map(catalog.products.map((p) => [p.sku, p]))

  const change = (key: number, patch: Partial<Draft>) =>
    setLines(lines.map((line) => (line.key === key ? { ...line, ...patch } : line)))

  function chooseProduct(line: Draft, sku: string) {
    const product = bySku.get(sku)
    const keep = product && line.unit && line.unit in product.units
    change(line.key, {
      sku: sku || null,
      unit: keep ? line.unit : (product?.default_unit ?? line.unit),
    })
  }

  const complete =
    customer &&
    lines.length > 0 &&
    lines.every(
      ({ sku, quantity, unit }) =>
        sku && quantity && quantity > 0 && unit && unit in (bySku.get(sku)?.units ?? {}),
    )

  async function save(action: () => Promise<Order>) {
    setState('saving')
    try {
      onSaved(await action())
    } catch {
      setState('error')
    }
  }
  const approve = () =>
    save(() =>
      api.approve(order.id, {
        customer_code: customer,
        po_number: po.trim() || null,
        delivery_date: delivery || null,
        lines: lines.map(({ source_text, sku, quantity, unit }) => ({
          source_text,
          sku: sku!,
          quantity: quantity!,
          unit: unit!,
        })),
      }),
    )

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        void approve()
      }}
    >
      {(order.flags.length > 0 || order.doubts.length > 0) && (
        <div className="reasons">
          <h3>{t.why}</h3>
          <ul>
            {order.flags.filter(REVIEWABLE).map((flag) => (
              <li key={flag}>{t.flags[flag] ?? flag}</li>
            ))}
            {order.doubts.map((doubt) => (
              <li key={doubt} lang="pt-BR">
                {doubt}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="fields">
        <label className={customer ? '' : 'doubt'}>
          {t.customer}
          <select value={customer} onChange={(e) => setCustomer(e.target.value)}>
            <option value="">{t.choose}</option>
            {catalog.customers.map((c) => (
              <option key={c.code} value={c.code}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t.po}
          <input value={po} maxLength={50} onChange={(e) => setPo(e.target.value)} />
        </label>
        <label className={order.flags.includes('date_unclear') && !delivery ? 'doubt' : ''}>
          {t.delivery}
          <input type="date" value={delivery} onChange={(e) => setDelivery(e.target.value)} />
        </label>
      </div>
      <ol className="lines editing">
        {lines.map((line) => {
          const units = Object.keys(
            bySku.get(line.sku ?? '')?.units ?? { CX: 1, FD: 1, KG: 1, UN: 1 },
          )
          const badUnit = !line.unit || !units.includes(line.unit)
          return (
            <li
              key={line.key}
              className={active === line.key ? 'active' : ''}
              onMouseEnter={() => setActive(line.key)}
              onMouseLeave={() => setActive(null)}
            >
              {line.source_text && <q>{line.source_text}</q>}
              <div className="row">
                <input
                  type="number"
                  min="0"
                  step="any"
                  aria-label={t.quantity}
                  className={line.quantity ? '' : 'doubt'}
                  value={line.quantity ?? ''}
                  onChange={(e) => change(line.key, { quantity: e.target.valueAsNumber || null })}
                />
                <select
                  aria-label={t.unit}
                  className={badUnit ? 'doubt' : ''}
                  value={badUnit ? '' : line.unit!}
                  onChange={(e) => change(line.key, { unit: e.target.value })}
                >
                  {badUnit && <option value="">?</option>}
                  {units.map((u) => (
                    <option key={u}>{u}</option>
                  ))}
                </select>
                <select
                  aria-label={t.product}
                  className={line.sku ? 'grow' : 'grow doubt'}
                  value={line.sku ?? ''}
                  onChange={(e) => chooseProduct(line, e.target.value)}
                >
                  <option value="">{t.choose}</option>
                  {catalog.products.map((p) => (
                    <option key={p.sku} value={p.sku}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="icon"
                  aria-label={t.removeLine}
                  onClick={() => setLines(lines.filter((l) => l.key !== line.key))}
                >
                  ×
                </button>
              </div>
              {line.flags.length > 0 && (
                <p className="flags">{line.flags.map((f) => t.flags[f] ?? f).join(' · ')}</p>
              )}
            </li>
          )
        })}
      </ol>
      <button
        type="button"
        className="add"
        onClick={() =>
          setLines([
            ...lines,
            {
              key: Math.max(-1, ...lines.map((l) => l.key)) + 1,
              source_text: '',
              sku: null,
              quantity: null,
              unit: 'UN',
              match_score: null,
              flags: [],
            },
          ])
        }
      >
        + {t.addLine}
      </button>
      <div className="actions">
        <button className="primary" disabled={!complete || state === 'saving'}>
          {t.approve}
        </button>
        <button
          type="button"
          disabled={state === 'saving'}
          onClick={() => void save(() => api.reject(order.id))}
        >
          {t.reject}
        </button>
      </div>
      {!complete && <p className="quiet">{t.incomplete}</p>}
      {state === 'error' && (
        <p className="error" role="alert">
          {t.saveFailed}
        </p>
      )}
    </form>
  )
}
