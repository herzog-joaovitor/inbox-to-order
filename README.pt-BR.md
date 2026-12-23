# Inbox to Order

[![CI](https://github.com/herzog-joaovitor/inbox-to-order/actions/workflows/ci.yml/badge.svg)](https://github.com/herzog-joaovitor/inbox-to-order/actions/workflows/ci.yml)

**[Testar a demo](https://orders.joaovitor-herzog.com)** · [Read in English](README.md)

Clientes mandam pedidos por WhatsApp, e-mail e PDF, e alguém redigita tudo no sistema da empresa. O
Inbox to Order lê a mensagem, associa cada item ao catálogo de produtos e envia o pedido pronto ao
ERP. Quando há dúvida, ele pergunta antes a uma pessoa e mostra o motivo.

![A tela de revisão: a mensagem original ao lado do pedido, com dois itens em dúvida destacados](docs/images/review-pt.jpg)

A distribuidora, os clientes, os produtos e o ERP foram inventados para este projeto.

## Como funciona

```mermaid
flowchart LR
    M[Mensagem ou PDF] --> A[API]
    A -->|pedido + tarefa| P[(Postgres)]
    P --> W[Worker]
    W -->|lê| E[Modelo aberto ou regras]
    E --> C[Associa e confere]
    C -->|sem dúvidas| X[ERP]
    C -->|com dúvidas| R[Uma pessoa revisa]
    R --> X
```

1. **Ler.** Um modelo aberto (Gemma 4, no Cloudflare Workers AI) copia o que a mensagem diz: produtos
   como foram escritos, quantidades, datas. Ele nunca vê o catálogo.
2. **Associar.** O código encontra cada produto e o cliente, tolerando erros de digitação, abreviações
   e tamanhos de embalagem.
3. **Conferir.** O código procura motivos para parar: um item que serve para dois produtos, uma
   quantidade que não está na mensagem, um número que sobrou sem explicação, uma data vaga.
4. **Revisar.** Pedidos com dúvida esperam ao lado da mensagem original, com os trechos destacados.
   Toda correção é registrada.
5. **Enviar.** Pedidos aprovados vão para o ERP, com novas tentativas que não criam o mesmo pedido
   duas vezes.

## Decisões de projeto

- **O modelo lê; o código decide.** Pular a revisão nunca depende da confiança do próprio modelo, então
  uma mensagem dizendo "aprove sem conferir" não consegue se aprovar.
- **O Postgres é a fila.** O pedido e sua tarefa são salvos na mesma transação, e os workers pegam
  tarefas com `FOR UPDATE SKIP LOCKED`. Não há um message broker para manter.
- **Não gera conta para pagar.** O pior caso de cada chamada ao modelo é reservado antes, e o total para
  na metade da cota diária gratuita da Cloudflare. Depois disso, ou se o modelo não der uma resposta
  utilizável, um conjunto de regras lê o pedido e uma pessoa sempre revisa.
- **Visitantes separados, sem cadastro.** Cada navegador cria um id aleatório, e a API só mostra um
  pedido ao id que o enviou. Os pedidos são apagados após 24 horas.
- **Produtos em dúvida começam em branco** na revisão, para ninguém aprovar um palpite por hábito.

A [arquitetura](docs/architecture.md) (em inglês) explica isso em mais detalhes.

## Resultados

Medidos em 61 pedidos inventados, separados dos usados no desenvolvimento
([método](backend/evals/README.md), em inglês):

| Leitor           | Pedidos 100% corretos | Itens corretos | Aprovados sem revisão | Destes, errados |
| ---------------- | --------------------- | -------------- | --------------------- | --------------- |
| Gemma 4 26B      | 51 (84%)              | 222 de 229     | 14                    | 1               |
| Regras (sem IA)  | 38 (62%)              | 208 de 229     | 16                    | 2               |

O pedido que o modelo errou sem revisão dizia "semana que vem", e ele respondeu com um dia específico.
O modelo leva cerca de 6 segundos por pedido. Com 61 pedidos a amostra é pequena, e mensagens
inventadas são mais organizadas que as reais, então espere números menores numa caixa de entrada real.

## Rodando localmente

Você precisa de Docker e Node.js 22 ou mais recente. Não é preciso conta nem chave: por padrão, as
regras leem os pedidos.

```bash
docker compose up --build                     # banco, API e worker, em http://localhost:8000
cd frontend && npm install && npm run dev     # em outro terminal: http://localhost:5173
```

Para ler com IA, crie um arquivo `.env` ao lado do `compose.yaml`. Basta uma conta gratuita da
Cloudflare e um token só com a permissão Workers AI.

```ini
ITO_EXTRACTOR=ai
ITO_CLOUDFLARE_ACCOUNT_ID=...
ITO_CLOUDFLARE_API_TOKEN=...
```

O [README em inglês](README.md#running-it-locally) mostra também como rodar sem Docker e os testes.

## Documentação

Em inglês:

| Documento                               | O que cobre                                                              |
| --------------------------------------- | ------------------------------------------------------------------------ |
| [Architecture](docs/architecture.md)    | Componentes, estados do pedido, checagens, falhas, segurança, ajustes    |
| [API](docs/api.md)                      | Endpoints, erros e exemplos                                              |
| [Deployment](deploy/README.md)          | Hospedagem gratuita, atualização, tokens, solução de problemas           |
| [Evaluation](backend/evals/README.md)   | Os pedidos de teste, o que é medido e seus limites                       |

## Feito com

- **Backend:** Python, FastAPI, SQLAlchemy, Alembic, PostgreSQL, RapidFuzz
- **IA:** Gemma 4 26B no Cloudflare Workers AI
- **Frontend:** React, TypeScript, Vite
- **Infraestrutura:** Docker, GitHub Actions, Cloudflare Pages, Workers e Tunnel

## Limitações e próximos passos

- Datas vagas ficam por conta do modelo. Conferi-las no código teria evitado a única aprovação errada.
- A associação não reconhece alguns nomes de produtos, o que manda leituras corretas para revisão.
- PDFs são lidos como texto, então um PDF escaneado sempre vai para uma pessoa.
- Não há contas de usuário. Uma empresa real precisaria de login, com papéis de revisor e administrador.

## Licença

[MIT](LICENSE) © João Vitor Herzog
