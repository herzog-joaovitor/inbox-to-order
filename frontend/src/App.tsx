import { useCallback, useEffect, useState } from 'react'
import { api, type Catalog, type OrderSummary } from './api'
import { Compose } from './Compose'
import { LangContext, TEXT, type Lang } from './i18n'
import { Results } from './Results'
import { Review } from './Review'

function useHash() {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const update = () => setHash(location.hash)
    addEventListener('hashchange', update)
    return () => removeEventListener('hashchange', update)
  }, [])
  return hash
}

export function App() {
  const [lang, setLang] = useState<Lang>(() =>
    localStorage.getItem('lang') === 'en' ? 'en' : 'pt',
  )
  const [catalog, setCatalog] = useState<Catalog>()
  const [orders, setOrders] = useState<OrderSummary[]>()
  const [offline, setOffline] = useState(false)
  const hash = useHash()
  const t = TEXT[lang]
  const orderId = Number(hash.match(/^#\/orders\/(\d+)$/)?.[1]) || null

  useEffect(() => {
    document.documentElement.lang = lang === 'pt' ? 'pt-BR' : 'en'
    localStorage.setItem('lang', lang)
  }, [lang])

  const refresh = useCallback(async () => {
    try {
      setOrders(await api.orders())
      setCatalog((await (catalog ?? api.catalog())) as Catalog)
      setOffline(false)
    } catch {
      setOffline(true)
    }
  }, [catalog])

  useEffect(() => void refresh(), [refresh])

  // Orders only change by themselves while being read or sent, so an idle page asks for nothing.
  const waiting = offline || orders?.some((o) => o.status === 'received' || o.status === 'approved')
  useEffect(() => {
    if (!waiting) return
    const timer = setInterval(() => {
      if (!document.hidden) void refresh()
    }, 4000)
    return () => clearInterval(timer)
  }, [waiting, refresh])

  const customerName = (order: OrderSummary) =>
    catalog?.customers.find((c) => c.code === order.customer_code)?.name ?? order.sender

  return (
    <LangContext value={lang}>
      <header className="bar">
        <a className="brand" href="#/">
          Inbox <mark>to</mark> Order
        </a>
        <nav>
          <a href="#/" aria-current={hash !== '#/results' ? 'page' : undefined}>
            {t.orders}
          </a>
          <a href="#/results" aria-current={hash === '#/results' ? 'page' : undefined}>
            {t.results}
          </a>
        </nav>
        <button
          className="lang"
          onClick={() => setLang(lang === 'pt' ? 'en' : 'pt')}
          aria-label={lang === 'pt' ? 'Switch to English' : 'Mudar para português'}
        >
          {lang === 'pt' ? 'EN' : 'PT'}
        </button>
      </header>
      {offline && (
        <p className="notice" role="status">
          {t.offline}
        </p>
      )}
      {hash === '#/results' ? (
        <Results />
      ) : (
        <div className={`desk${orderId ? ' has-order' : ''}`}>
          <aside>
            <a className="new" href="#/" aria-current={orderId ? undefined : 'page'}>
              + {t.newOrder}
            </a>
            {orders?.length === 0 && <p className="quiet">{t.empty}</p>}
            <ul>
              {orders?.map((order) => (
                <li key={order.id}>
                  <a
                    href={`#/orders/${order.id}`}
                    aria-current={order.id === orderId ? 'page' : undefined}
                  >
                    <span>{customerName(order)}</span>
                    <small>
                      #{order.id}
                      {order.has_pdf && ' · PDF'}
                    </small>
                    <em className={`status ${order.status}`}>{t.status[order.status]}</em>
                  </a>
                </li>
              ))}
            </ul>
          </aside>
          <main>
            {orderId === null ? (
              <Compose onSent={refresh} />
            ) : catalog ? (
              <Review key={orderId} id={orderId} catalog={catalog} onChange={refresh} />
            ) : (
              <p className="quiet">{t.loading}</p>
            )}
          </main>
        </div>
      )}
    </LangContext>
  )
}
