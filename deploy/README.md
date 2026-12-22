# Deploying at no cost

```mermaid
flowchart LR
    B[Browser] --> P[Cloudflare Pages<br>web app and /api]
    P --> G[Gateway Worker]
    G -->|private tunnel| A[API]
    subgraph Any server with Docker
        A --- D[(Postgres)]
        K[Worker] --- D
    end
    K --> M[Workers AI]
```

The server opens no ports and needs no domain or certificate: a `cloudflared` container connects out to
Cloudflare, and only the gateway Worker can use that connection. So the project can share a server
with others without either knowing.

- **Web app:** Cloudflare Pages builds `frontend/` on every push to `main`. Its `functions/` folder
  passes `/api` to the gateway through a service binding named `GATEWAY`.
- **Gateway:** [`gateway/`](../gateway), a small Worker with no public address. It adds the visitor's
  address, which the API needs for its limits. It reaches the API through Workers VPC, which is free
  while in beta.
- **API, worker and database:** Docker Compose, in this folder.
- **AI:** Workers AI, held to half of its free daily allowance.

## The server

It needs Docker, and about 1 GB of memory and 3 GB of disk to spare.

```bash
git clone https://github.com/herzog-joaovitor/inbox-to-order.git
cd inbox-to-order/deploy
cp .env.example .env && nano .env
docker compose up -d --build
docker compose logs tunnel              # should say "Registered tunnel connection"
curl https://inbox-to-order.pages.dev/api/health
```

The tunnel uses QUIC, so the server must be able to send UDP to port 7844.

To update: `git pull && docker compose up -d --build`. To remove it: `docker compose down --volumes`.

## The gateway

Only when `gateway/` changes: `cd gateway && npx wrangler deploy`.
