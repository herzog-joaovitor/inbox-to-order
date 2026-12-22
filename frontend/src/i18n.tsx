import { createContext, useContext } from 'react'

export type Lang = 'pt' | 'en'

const pt = {
  orders: 'Pedidos', results: 'Resultados', newOrder: 'Nova mensagem',
  intro: 'Cole a mensagem de um cliente e veja o pedido sair pronto. O que ficar em dúvida, uma pessoa decide.',
  samplesTitle: 'Ou comece com um exemplo',
  sender: 'Remetente (e-mail ou telefone)', message: 'Mensagem', attach: 'Anexar PDF', send: 'Ler pedido',
  sending: 'Enviando…', sendFailed: 'Não foi possível enviar. Confira a mensagem e tente de novo.',
  tooMany: 'Muitos pedidos enviados desta rede. Tente de novo em uma hora.',
  privacy: 'Demonstração: use dados inventados. Só este navegador vê seus pedidos, apagados após 24 horas.',
  offline: 'Sem conexão com o servidor. Tentando de novo…',
  empty: 'Nenhum pedido ainda.', loading: 'Carregando…',
  original: 'Mensagem original', openPdf: 'Abrir PDF', order: 'Pedido', customer: 'Cliente',
  unknownCustomer: 'Cliente não identificado', choose: 'Escolha…', po: 'Nº do pedido do cliente',
  delivery: 'Entrega', product: 'Produto', quantity: 'Qtd', unit: 'Un', none: 'não informado',
  addLine: 'Adicionar item', removeLine: 'Remover item', approve: 'Aprovar e enviar ao ERP', reject: 'Recusar',
  incomplete: 'Escolha o cliente e complete todos os itens para aprovar.',
  saveFailed: 'Não foi possível salvar. O pedido pode ter mudado: recarregue a página.',
  reading: 'Lendo a mensagem…', corrections: 'Correções feitas na revisão', removed: 'removido', added: 'adicionado',
  readBy: 'Lido por', rules: 'regras', auto: 'Aprovado automaticamente', person: 'Aprovado por uma pessoa',
  why: 'Por que precisa de revisão',
  status: {
    received: 'Lendo', needs_review: 'Revisar', approved: 'Enviando ao ERP', exported: 'No ERP',
    rejected: 'Recusado', failed: 'Falhou',
  },
  failed: {
    extract_failed: 'Não foi possível ler esta mensagem.', export_failed: 'O ERP não aceitou o pedido.',
  } as Record<string, string>,
  samples: {
    whatsapp: 'WhatsApp informal', correction: 'Cliente muda de ideia', ambiguous: 'Pedido ambíguo', pdf: 'Pedido em PDF',
  },
  flags: {
    not_an_order: 'Não parece um pedido novo', customer_unknown: 'Remetente desconhecido',
    customer_mismatch: 'O nome citado não é o do remetente', date_unclear: 'Data de entrega vaga',
    date_past: 'A data de entrega já passou', po_not_in_source: 'O número do pedido não está na mensagem',
    no_lines: 'Nenhum item encontrado', duplicate_product: 'O mesmo produto aparece mais de uma vez',
    unread_numbers: 'Há números na mensagem que não entraram no pedido', extractor_doubt: 'Há uma dúvida sobre a mensagem',
    ai_unavailable: 'IA indisponível agora: lido por regras simples', line_not_in_source: 'Trecho não encontrado na mensagem',
    product_unknown: 'Produto não reconhecido', product_ambiguous: 'Serve para mais de um produto',
    quantity_missing: 'Sem quantidade', quantity_not_in_source: 'Quantidade não está na mensagem',
    unit_not_sold: 'Produto não vendido nesta unidade', large_line: 'Valor muito alto', quantity_not_whole: 'Quantidade quebrada',
  } as Record<string, string>,
  resultsIntro: 'Cada leitor recebe os mesmos pedidos de teste, com resposta conhecida e fora dos usados para ajustar o sistema.',
  headline: (n: number): string => (n === 1 ? 'pedido errado aprovado sem revisão' : 'pedidos errados aprovados sem revisão'),
  ofAuto: (n: number) => `entre ${n} aprovados automaticamente`,
  correct: 'Pedidos 100% corretos', linesCorrect: 'Itens corretos', automatic: 'Sem precisar de uma pessoa',
  time: 'Tempo por pedido', byKind: 'Pedidos corretos por tipo', measured: 'Medido em',
  kinds: {
    list: 'Lista', sentence: 'Texto corrido', email: 'E-mail', table: 'Tabela', pdf: 'PDF', handwritten: 'Casos difíceis',
  } as Record<string, string>,
  noAi: 'A leitura por IA ainda não foi medida: por enquanto, só as regras têm resultado.',
  synthetic: 'Os pedidos de teste, clientes e produtos são inventados.', rulesName: 'Regras (sem IA)',
}

const en: typeof pt = {
  orders: 'Orders', results: 'Results', newOrder: 'New message',
  intro: "Paste a customer's message and get a finished order. Anything doubtful is left for a person to decide.",
  samplesTitle: 'Or start with an example',
  sender: 'Sender (email or phone)', message: 'Message', attach: 'Attach PDF', send: 'Read order',
  sending: 'Sending…', sendFailed: "Couldn't send it. Check the message and try again.",
  tooMany: 'Too many orders sent from this network. Try again in an hour.',
  privacy: 'Demo: use made-up data. Only this browser can see your orders, which are deleted after 24 hours.',
  offline: "Can't reach the server. Trying again…",
  empty: 'No orders yet.', loading: 'Loading…',
  original: 'Original message', openPdf: 'Open PDF', order: 'Order', customer: 'Customer',
  unknownCustomer: 'Unknown customer', choose: 'Choose…', po: "Customer's order no.",
  delivery: 'Delivery', product: 'Product', quantity: 'Qty', unit: 'Unit', none: 'not given',
  addLine: 'Add item', removeLine: 'Remove item', approve: 'Approve and send to ERP', reject: 'Reject',
  incomplete: 'Choose the customer and complete every item to approve.',
  saveFailed: "Couldn't save. The order may have changed: reload the page.",
  reading: 'Reading the message…', corrections: 'Corrections made in review', removed: 'removed', added: 'added',
  readBy: 'Read by', rules: 'rules', auto: 'Approved automatically', person: 'Approved by a person',
  why: 'Why it needs review',
  status: {
    received: 'Reading', needs_review: 'Review', approved: 'Sending to ERP', exported: 'In ERP',
    rejected: 'Rejected', failed: 'Failed',
  },
  failed: { extract_failed: "This message couldn't be read.", export_failed: 'The ERP refused the order.' },
  samples: {
    whatsapp: 'Informal WhatsApp', correction: 'Customer changes their mind', ambiguous: 'Ambiguous order', pdf: 'PDF order',
  },
  flags: {
    not_an_order: "Doesn't look like a new order", customer_unknown: 'Unknown sender',
    customer_mismatch: "The name given isn't the sender's", date_unclear: 'Vague delivery date',
    date_past: 'The delivery date has passed', po_not_in_source: "The order number isn't in the message",
    no_lines: 'No items found', duplicate_product: 'The same product appears more than once',
    unread_numbers: "Some numbers in the message aren't in the order", extractor_doubt: 'Something in the message is unclear',
    ai_unavailable: 'AI unavailable right now: read by simple rules', line_not_in_source: 'Text not found in the message',
    product_unknown: 'Product not recognised', product_ambiguous: 'Fits more than one product',
    quantity_missing: 'No quantity', quantity_not_in_source: "Quantity isn't in the message",
    unit_not_sold: 'Not sold in this unit', large_line: 'Unusually high value', quantity_not_whole: 'Not a whole quantity',
  },
  resultsIntro: 'Every reader gets the same test orders, with known answers, kept apart from those used to tune the system.',
  headline: (n) => (n === 1 ? 'wrong order approved without review' : 'wrong orders approved without review'),
  ofAuto: (n) => `out of ${n} approved automatically`,
  correct: 'Orders fully correct', linesCorrect: 'Items correct', automatic: 'No person needed',
  time: 'Time per order', byKind: 'Correct orders by type', measured: 'Measured on',
  kinds: {
    list: 'List', sentence: 'Running text', email: 'Email', table: 'Table', pdf: 'PDF', handwritten: 'Hard cases',
  },
  noAi: "Reading with AI hasn't been measured yet: for now only the rules have a result.",
  synthetic: 'The test orders, customers and products are made up.', rulesName: 'Rules (no AI)',
}

export const TEXT = { pt, en }
export const LangContext = createContext<Lang>('pt')
export const useLang = () => useContext(LangContext)
export const useText = () => TEXT[useLang()]
