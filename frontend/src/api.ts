export type Status =
  | 'received' | 'needs_review' | 'approved' | 'exported' | 'rejected' | 'failed'

export interface Line {
  source_text: string
  sku: string | null
  quantity: number | null
  unit: string | null
  match_score: number | null
  flags: string[]
}

export interface OrderSummary {
  id: number
  status: Status
  sender: string
  received_at: string
  customer_code: string | null
  has_pdf: boolean
  approved_by: 'auto' | 'person' | null
}

export interface Order extends OrderSummary {
  body: string
  source: string
  po_number: string | null
  delivery_date: string | null
  flags: string[]
  doubts: string[]
  erp_number: string | null
  error: string | null
  lines: Line[]
  corrections: { field: string; before: string | null; after: string | null }[]
  extractions: { model: string; neurons: number; seconds: number }[]
}

export interface Product {
  sku: string
  name: string
  price_cents: number
  units: Record<string, number>
  default_unit: string
}
export interface Customer { code: string; name: string }
export interface Catalog { products: Product[]; customers: Customer[] }

export interface Sample {
  id: 'whatsapp' | 'correction' | 'ambiguous' | 'pdf'
  sender: string
  text: string
  as_pdf: boolean
}

export interface Score {
  orders: number
  orders_correct: number
  lines_wanted: number
  lines_correct: number
  auto_approved: number
  wrong_auto_approved: number
}
export interface EvalReport extends Score {
  extractor: 'rules' | 'ai'
  model: string | null
  date: string
  neurons_per_order: number
  median_seconds: number | null
  by_kind: Record<string, Score>
}

export interface Reviewed {
  customer_code: string
  po_number: string | null
  delivery_date: string | null
  lines: { source_text: string; sku: string; quantity: number; unit: string }[]
}

const BASE = import.meta.env.VITE_API_URL ?? ''

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, path: string) {
    super(`${status} ${path}`)
    this.status = status
  }
}

/** A random id kept in this browser. The server shows an order only to the visitor who sent it. */
function visitor() {
  const id = localStorage.getItem('visitor') ?? crypto.randomUUID()
  localStorage.setItem('visitor', id)
  return id
}

async function send(path: string, init?: RequestInit) {
  const headers = { ...init?.headers, 'X-Visitor': visitor() }
  const response = await fetch(`${BASE}/api${path}`, { ...init, headers })
  if (!response.ok) throw new ApiError(response.status, path)
  return response
}

const request = async <T>(path: string, init?: RequestInit): Promise<T> => (await send(path, init)).json()

export const api = {
  catalog: () => request<Catalog>('/catalog'),
  samples: () => request<Sample[]>('/samples'),
  results: () => request<EvalReport[]>('/eval'),
  orders: () => request<OrderSummary[]>('/orders'),
  order: (id: number) => request<Order>(`/orders/${id}`),
  document: async (id: number) => (await send(`/orders/${id}/document`)).blob(),
  submit: (sender: string, body: string, file: File | null) => {
    const form = new FormData()
    form.set('sender', sender)
    form.set('body', body)
    if (file) form.set('file', file)
    return request<OrderSummary>('/orders', { method: 'POST', body: form })
  },
  approve: (id: number, reviewed: Reviewed) =>
    request<Order>(`/orders/${id}/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(reviewed),
    }),
  reject: (id: number) => request<Order>(`/orders/${id}/reject`, { method: 'POST' }),
}
