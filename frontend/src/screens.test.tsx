import '@testing-library/jest-dom/vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import type { Catalog, EvalReport, Order, OrderSummary, Status } from './api'
import { App } from './App'
import { TEXT } from './i18n'

// The whole app against a stand-in for the server.

const t = TEXT.pt
const catalog: Catalog = {
  customers: [{ code: 'C001', name: 'Padaria' }],
  products: [
    { sku: 'A', name: 'Leite', price_cents: 1, units: { UN: 1, CX: 12 }, default_unit: 'CX' },
    { sku: 'B', name: 'Bacon', price_cents: 1, units: { KG: 1 }, default_unit: 'KG' },
  ],
}
const samples = [
  { id: 'whatsapp', sender: '+55 27', text: '2 cx leite', as_pdf: false },
  { id: 'pdf', sender: 'hotel@x.example', text: 'PEDIDO', as_pdf: true },
]

const order = (id: number, status: Status, changes: Partial<Order> = {}): Order => ({
  id,
  status,
  sender: 'x@x.example',
  received_at: '',
  customer_code: 'C001',
  has_pdf: false,
  approved_by: null,
  body: '2 cx leite',
  source: '2 cx leite',
  po_number: null,
  delivery_date: null,
  flags: [],
  doubts: [],
  erp_number: null,
  error: null,
  corrections: [],
  extractions: [],
  lines: [
    { source_text: '2 cx leite', sku: 'A', quantity: 2, unit: 'CX', match_score: 1, flags: [] },
  ],
  ...changes,
})

type Answer = (init?: RequestInit) => unknown
let routes: Record<string, Answer>
let fetch: ReturnType<typeof vi.fn<(url: string, init?: RequestInit) => Promise<Response>>>
const down = () => {
  throw new TypeError('Failed to fetch')
}
const requests = (path: string) => fetch.mock.calls.filter(([url]) => url === path)

function open(hash = '', orders: OrderSummary[] = []) {
  routes['/api/orders'] ??= () => orders
  location.hash = hash
  return render(<App />)
}
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))
const write = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } })

beforeEach(() => {
  localStorage.clear()
  routes = { '/api/catalog': () => catalog, '/api/samples': () => samples }
  fetch = vi.fn(async (url, init) => {
    const answer = routes[url]?.(init) ?? new Response('', { status: 404 })
    return answer instanceof Response ? answer : Response.json(answer)
  })
  vi.stubGlobal('fetch', fetch)
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('sending a message', () => {
  test('starts from an example and opens the new order', async () => {
    const orders: Order[] = []
    routes['/api/orders'] = (init) => {
      if (init?.method !== 'POST') return orders
      orders.push(order(5, 'exported', { erp_number: 'ERP-000005', approved_by: 'auto' }))
      return orders[0]
    }
    routes['/api/orders/5'] = () => orders[0]
    open()
    expect(await screen.findByText(t.empty)).toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: t.samples.whatsapp }))
    click(t.send)

    expect(await screen.findByText('ERP-000005')).toBeInTheDocument()
    expect(screen.getByText(t.auto)).toBeInTheDocument()
    const post = requests('/api/orders').find(([, init]) => init?.method === 'POST')!
    const form = post[1]!.body as FormData
    expect([form.get('sender'), form.get('body')]).toEqual(['+55 27', '2 cx leite'])
    // It is in the list too, under the customer's name.
    expect(screen.getByRole('link', { name: /Padaria\s*#5/ })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })

  test('attaches the example PDF, which can be taken off again', async () => {
    routes['/sample-order.pdf'] = () => new Response('%PDF')
    open()
    fireEvent.click(await screen.findByRole('button', { name: t.samples.pdf }))
    expect(await screen.findByText('pedido-7781.pdf')).toBeInTheDocument()
    expect(screen.getByLabelText(t.message)).not.toBeRequired()
    click('× pedido-7781.pdf')
    expect(screen.getByLabelText(t.message)).toBeRequired()
  })

  test.each([
    [429, t.tooMany],
    [500, t.sendFailed],
  ])('keeps the text and says why when the server answers %i', async (status, message) => {
    routes['/api/orders'] = (init) => (init?.method === 'POST' ? new Response('', { status }) : [])
    open()
    write(t.sender, 'me')
    write(t.message, '3 azeite')
    click(t.send)
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(screen.getByLabelText(t.message)).toHaveValue('3 azeite')
    expect(screen.getByRole('button', { name: t.send })).toBeEnabled()
  })
})

describe('the list of orders', () => {
  test('asks again only while something is still being read', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let status: Status = 'received'
    routes['/api/orders'] = () => [order(1, status)]
    open()
    expect(await screen.findByText(t.status.received)).toBeInTheDocument()

    status = 'needs_review'
    await act(() => vi.advanceTimersByTimeAsync(4100))
    expect(screen.getByText(t.status.needs_review)).toBeInTheDocument()
    const before = requests('/api/orders').length
    await act(() => vi.advanceTimersByTimeAsync(20_000))
    expect(requests('/api/orders')).toHaveLength(before)
  })

  test('says when the server is away and recovers by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    routes['/api/orders'] = down
    open()
    expect(await screen.findByText(t.offline)).toBeInTheDocument()
    routes['/api/orders'] = () => []
    await act(() => vi.advanceTimersByTimeAsync(4100))
    expect(screen.queryByText(t.offline)).not.toBeInTheDocument()
  })

  test('remembers the language', async () => {
    open()
    click('Switch to English')
    expect(await screen.findByText(TEXT.en.empty)).toBeInTheDocument()
    expect(document.documentElement.lang).toBe('en')
    cleanup()
    open()
    expect(screen.getByRole('button', { name: 'Mudar para português' })).toBeInTheDocument()
  })
})

describe('an order', () => {
  test('waits for the reader, then shows what was corrected', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let current = order(1, 'received', { lines: [], source: '' })
    routes['/api/orders/1'] = () => current
    open('#/orders/1')
    expect(await screen.findByText(t.reading)).toBeInTheDocument()

    current = order(1, 'exported', {
      approved_by: 'person',
      delivery_date: '2026-11-10',
      corrections: [
        { field: 'line', before: '2 CX B', after: '2 CX A' },
        { field: 'line', before: null, after: '1 KG B' },
      ],
      extractions: [{ model: '@cf/google/gemma-4-26b-a4b-it', neurons: 6, seconds: 1.234 }],
    })
    await act(() => vi.advanceTimersByTimeAsync(1100))
    expect(screen.getByText('10/11/2026')).toBeInTheDocument()
    expect(screen.getByText(t.person)).toBeInTheDocument()
    expect(screen.getByText('2 CX B')).toBeInTheDocument()
    expect(screen.getByText(t.added)).toBeInTheDocument()
    expect(screen.getByText(/1\.2 s/)).toBeInTheDocument()
  })

  test('can be corrected line by line before it is approved', async () => {
    routes['/api/orders/1'] = () =>
      order(1, 'needs_review', { customer_code: null, flags: ['customer_unknown'], doubts: ['?!'] })
    routes['/api/orders/1/approve'] = () => order(1, 'approved')
    open('#/orders/1')
    const approve = await screen.findByRole('button', { name: t.approve })
    expect(screen.getByText(t.flags.customer_unknown)).toBeInTheDocument()
    expect(screen.getByText('?!')).toBeInTheDocument()
    expect(approve).toBeDisabled()

    write(t.customer, 'C001')
    expect(approve).toBeEnabled()
    click(`+ ${t.addLine}`)
    expect(approve).toBeDisabled() // the new line is still empty
    const [, added] = screen
      .getAllByRole('listitem')
      .filter((li) => within(li).queryByRole('spinbutton'))
    fireEvent.change(within(added).getByLabelText(t.product), { target: { value: 'B' } })
    fireEvent.change(within(added).getByLabelText(t.quantity), { target: { value: '1.5' } })
    fireEvent.click(screen.getAllByRole('button', { name: t.removeLine })[0])
    write(t.po, ' 77 ')
    write(t.delivery, '2026-11-10')
    fireEvent.click(approve)

    await waitFor(() => expect(requests('/api/orders/1/approve')).toHaveLength(1))
    expect(JSON.parse(requests('/api/orders/1/approve')[0][1]!.body as string)).toEqual({
      customer_code: 'C001',
      po_number: '77',
      delivery_date: '2026-11-10',
      lines: [{ source_text: '', sku: 'B', quantity: 1.5, unit: 'KG' }],
    })
  })

  test('can be refused, and keeps the work when saving fails', async () => {
    let answer: unknown = new Response('', { status: 409 })
    routes['/api/orders/1'] = () => order(1, 'needs_review')
    routes['/api/orders/1/reject'] = () => answer
    open('#/orders/1')
    await screen.findByRole('button', { name: t.reject })
    write(t.po, '77')
    click(t.reject)
    expect(await screen.findByRole('alert')).toHaveTextContent(t.saveFailed)
    expect(screen.getByLabelText(t.po)).toHaveValue('77')

    answer = order(1, 'rejected')
    click(t.reject)
    expect(await screen.findByText(t.status.rejected)).toBeInTheDocument()
  })

  test('says why it failed', async () => {
    routes['/api/orders/1'] = () => order(1, 'failed', { error: 'export_failed' })
    open('#/orders/1')
    expect(await screen.findByText(t.failed.export_failed)).toBeInTheDocument()
  })

  test('opens its PDF in a new tab, and closes the tab if that fails', async () => {
    const tab = { location: { href: '' }, close: vi.fn() }
    vi.spyOn(window, 'open').mockReturnValue(tab as unknown as Window)
    URL.createObjectURL = () => 'blob:pdf'
    routes['/api/orders/1'] = () => order(1, 'exported', { has_pdf: true })
    routes['/api/orders/1/document'] = () => new Response('%PDF')
    open('#/orders/1')
    fireEvent.click(await screen.findByRole('button', { name: t.openPdf }))
    await waitFor(() => expect(tab.location.href).toBe('blob:pdf'))

    routes['/api/orders/1/document'] = down
    click(t.openPdf)
    await waitFor(() => expect(tab.close).toHaveBeenCalled())
  })
})

test('the results show each reader in numbers', async () => {
  const report: EvalReport = {
    extractor: 'rules',
    model: null,
    date: '2026-12-20',
    neurons_per_order: 0,
    median_seconds: 0.01,
    orders: 50,
    orders_correct: 40,
    lines_wanted: 200,
    lines_correct: 190,
    auto_approved: 25,
    wrong_auto_approved: 1,
    by_kind: {
      list: { orders: 10, orders_correct: 9 } as EvalReport['by_kind'][string],
    },
  }
  routes['/api/eval'] = () => [report]
  open('#/results')
  const rules = (await screen.findByRole('heading', { name: t.rulesName })).closest('article')!
  expect(rules).toHaveTextContent(`1 ${t.headline(1)}`)
  for (const text of ['80% 40/50', '95% 190/200', '50% 25/50', '< 0,1 s', '9/10', '20/12/2026'])
    expect(rules).toHaveTextContent(text)
  expect(screen.getByText(t.noAi)).toBeInTheDocument()
})
