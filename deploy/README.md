# Deployment

The [demo](https://orders.joaovitor-herzog.com) runs on free plans: the web app and AI on Cloudflare, and
the rest on any server with Docker.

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

The server opens no ports for this project and needs no domain or certificate: a `cloudflared`
container connects out to Cloudflare, and the gateway Worker reaches the API through that connection.
So the project can share a server with others without either knowing.

- [Setting up the server](#setting-up-the-server)
- [Operating it](#operating-it)
- [Tokens](#tokens)
- [Troubleshooting](#troubleshooting)
- [Setting up Cloudflare from scratch](#setting-up-cloudflare-from-scratch)

## Setting up the server

It needs Docker with Compose, about 1 GB of memory and 3 GB of disk to spare, and permission to send
UDP to port 7844, which the tunnel uses.

```bash
git clone https://github.com/herzog-joaovitor/inbox-to-order.git
./inbox-to-order/deploy/setup.sh
```

The script asks for the Cloudflare account id and [two tokens](#tokens), makes up a database password,
saves them all in `deploy/.env`, starts everything, and waits until the website can reach the server.
Running it again is safe: it only asks for what is missing.

It can also run without questions, for example from another script: put `CLOUDFLARE_ACCOUNT_ID`,
`CLOUDFLARE_API_TOKEN` and `TUNNEL_TOKEN` in its environment. Its tests are in
`backend/tests/test_setup_script.py`, and CI starts this Compose file, without the tunnel, on every push.

## Operating it

Run these in `deploy/`:

| Task                  | Command                                          |
| --------------------- | ------------------------------------------------ |
| See what is running   | `docker compose ps`                              |
| Follow the logs       | `docker compose logs -f api worker tunnel`       |
| Update it by hand     | `git pull && docker compose up -d --build`       |
| Stop it               | `docker compose stop`                            |
| Remove it and **all its data** | `docker compose down --volumes`         |

- After a crash or a server restart, everything starts again by itself.
- The demo's **backend** follows `main` and updates itself once the tests pass, with
  [this script](https://github.com/herzog-joaovitor/line-watch/blob/main/deploy/auto-update.sh).
- Database migrations run on every update, before the API and worker start.
- The **web app** updates itself: Cloudflare Pages tests and builds `frontend/` on every push to `main`.
- The **gateway** updates itself too: Cloudflare Workers Builds tests and deploys `gateway/` when a push to
  `main` changes it. If a test fails, the version already online stays.
- There is nothing to back up. Orders are deleted after 24 hours, and the tokens can be replaced.

## Tokens

`deploy/.env` is the only place they are kept. Git ignores it, and only the user who ran the script can
read it.

| Setting                 | Where to get it                                                                        |
| ----------------------- | -------------------------------------------------------------------------------------- |
| `CLOUDFLARE_API_TOKEN`  | Cloudflare dashboard > Manage Account > Account API Tokens. It needs only Workers AI. Shown once. |
| `TUNNEL_TOKEN`          | Cloudflare dashboard > Networking > Tunnels > `inbox-to-order` > Tunnel token          |

To replace one, delete its line from `.env` and run `./setup.sh` again. Leave `DB_PASSWORD` as it is:
Postgres only reads it when the database is first created.

## Troubleshooting

| Symptom                                        | Likely cause and fix                                                      |
| ---------------------------------------------- | ------------------------------------------------------------------------- |
| The site says it can't reach the server        | See `docker compose ps`, then `docker compose logs tunnel`. It should say `Registered tunnel connection`. |
| The tunnel keeps trying to connect             | The server's firewall blocks outgoing UDP on port 7844.                   |
| The tunnel says its token is invalid           | Replace `TUNNEL_TOKEN`.                                                   |
| Every order says the AI is unavailable         | See `docker compose logs worker`. `HTTP 401` or `403` means the API token is wrong; no error means the day's allowance is used up, until midnight UTC. |
| The API can't log in to the database           | `DB_PASSWORD` changed after the database was created. Put the old one back. |

## Setting up Cloudflare from scratch

Only for hosting your own copy. The ids and addresses in this repository belong to the demo.

1. **Tunnel.** Create one under Networking > Tunnels. Its token goes on the server.
2. **VPC service.** Create an HTTP service in Workers VPC that uses the tunnel, with the host name
   `api.inbox-to-order.internal` and port 8000. Workers VPC is in beta, and free for now.
3. **Gateway.** Put the service's id in `gateway/wrangler.jsonc`, then `cd gateway && npx wrangler deploy`.
   To have it follow `main`, connect the repository under the Worker's Settings > Builds, with `gateway` as
   the root directory, `gateway/*` as the only watched path and `cd ../frontend && npm ci && npm test` as the
   build command, because its tests are there.
4. **Pages.** Create a project from the repository with the root directory `frontend`, the build command
   `npm test && npm run build`, the output directory `dist` and the variable `NODE_VERSION=22`. Add a service
   binding named `GATEWAY` to the gateway Worker, then deploy again.
5. **Setup script.** Change the site's address at the end of `setup.sh` to yours.
