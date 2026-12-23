import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Catalog, Order } from './api'
import { segments } from './highlight'
import { TEXT } from './i18n'
import { Review } from './Review'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const catalog: Catalog = {
  customers: [{ code: 'C001', name: 'Padaria' }],
  products: [
    {
      sku: 'A',
      name: 'Leite integral',
      price_cents: 1,
      units: { UN: 1, CX: 12 },
      default_unit: 'CX',
    },
    { sku: 'B', name: 'Bacon', price_cents: 1, units: { KG: 1 }, default_unit: 'KG' },
  ],
}
const order: Order = {
  id: 1,
  status: 'needs_review',
  sender: 'x',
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
    {
      source_text: '2 cx leite',
      sku: 'A',
      quantity: 2,
      unit: 'CX',
      match_score: 0.8,
      flags: ['product_ambiguous'],
    },
  ],
}

test('links each line to its own place in the message', () => {
  const lines = [
    { source_text: '2 azeite' },
    { source_text: '2 azeite' },
    { source_text: 'missing' },
  ]
  expect(segments('oi 2 azeite, 2 azeite', lines)).toEqual([
    { text: 'oi ', line: null },
    { text: '2 azeite', line: 0 },
    { text: ', ', line: null },
    { text: '2 azeite', line: 1 },
  ])
})

test('both languages explain the same flags', () => {
  expect(Object.keys(TEXT.en.flags)).toEqual(Object.keys(TEXT.pt.flags))
})

test('a doubtful product must be chosen before approving', async () => {
  const fetch = vi.fn(async (_url: string, init?: RequestInit) =>
    Response.json(init?.method === 'POST' ? { ...order, status: 'exported', lines: [] } : order),
  )
  vi.stubGlobal('fetch', fetch)
  render(<Review id={1} catalog={catalog} onChange={() => {}} />)

  const approve = await screen.findByRole('button', { name: TEXT.pt.approve })
  expect(approve).toBeDisabled()
  fireEvent.change(screen.getByLabelText(TEXT.pt.product), { target: { value: 'B' } })
  expect(screen.getByLabelText(TEXT.pt.unit)).toHaveValue('KG') // bacon isn't sold by the box
  fireEvent.click(approve)
  await waitFor(() => expect(screen.getByText(TEXT.pt.status.exported)).toBeInTheDocument())
  const sent = JSON.parse(
    fetch.mock.calls.find(([, init]) => init?.method === 'POST')![1]!.body as string,
  )
  const ids = fetch.mock.calls.map(
    ([, init]) => (init!.headers as Record<string, string>)['X-Visitor'],
  )
  expect(ids[0]).toMatch(/^[0-9a-f-]{36}$/)
  expect(new Set(ids).size).toBe(1) // every request comes from the same visitor
  expect(sent.lines).toEqual([{ source_text: '2 cx leite', sku: 'B', quantity: 2, unit: 'KG' }])
})
