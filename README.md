# AI Crypto Signal Bot

Production-ready AI-powered crypto signal generation and Telegram notification
system, built with Clean Architecture in Python 3.12.

## Features

- Multi-exchange market data via CCXT (Binance, Bybit, OKX, Bitget — spot & futures)
- Technical Indicator Engine (EMA, SMA, VWAP, RSI, MACD, ADX, ATR, Supertrend, Bollinger Bands, Volume Profile, Donchian, Ichimoku)
- Smart Money Concept Engine (Order Blocks, Breaker Blocks, FVG, Liquidity Sweeps/Grabs, BOS/CHoCH, Premium/Discount, Mitigation, Displacement, Institutional Candles)
- AI Signal Engine combining trend, indicator, and SMC confluence into BUY/SELL/NO_TRADE with confidence + risk scoring and reasoning
- Risk Management Engine (dynamic sizing, ATR stop-loss, daily loss limits, consecutive-loss cooldown, trailing stop, break-even, partial take-profit)
- Telegram Bot on `python-telegram-bot` v22 (`/start`, `/help`, `/status`, `/settings`, `/signal`, `/history`, `/admin`)
- FastAPI Dashboard API with JWT auth and Swagger docs
- PostgreSQL + SQLAlchemy (async) + Alembic migrations
- Docker Compose deployment: one command starts Postgres, Redis, the API, the Telegram bot, and the scheduler, each waiting on real healthchecks
- GitHub Actions CI/CD with automatic semantic versioning

## Quickstart (Docker — recommended)

This is the one-command path. It builds the images, starts PostgreSQL and
Redis, waits until both report **healthy**, runs Alembic migrations
automatically, then starts the API, Telegram bot, and scheduler containers.

```bash
git clone <repo-url> crypto-signal-bot
cd crypto-signal-bot
cp .env.example .env        # fill in your real Telegram/exchange/JWT secrets
docker compose up -d --build
```

Check everything came up healthy:

```bash
docker compose ps
```

You should see `postgres`, `redis`, `api`, `bot`, and `scheduler` all listed
as `healthy` (give it 30–60s on first boot — Postgres has to initialize its
data directory, and the API has to run migrations before its healthcheck can
pass). Then:

- API: http://localhost:8000/health and http://localhost:8000/docs (Swagger)
- Postgres: exposed on `localhost:5432` too, if you want to connect a local
  client (psql, DBeaver, etc.)
- Redis: exposed on `localhost:6379` too, same reasoning

Follow logs for a specific service, or all of them:

```bash
docker compose logs -f api
docker compose logs -f          # everything
```

Stop the stack (data persists in named volumes):

```bash
docker compose down
```

Wipe the database and Redis data too (fresh start):

```bash
docker compose down -v
```

### Production

Layer the production overlay on top of the base stack (no ports published
for Postgres/Redis, resource limits, always-restart):

```bash
docker compose -f docker-compose.yml -f docker/docker-compose.prod.yml up -d --build
```

### Local overrides (optional)

For local-only tweaks (e.g. a different host port because 5432/6379 are
already taken by something else on your machine), copy the example override
file — `docker-compose.override.yml` at the project root is picked up by
Compose automatically, no `-f` flag needed:

```bash
cp docker/docker-compose.override.yml.example docker-compose.override.yml
```

## Quickstart (without Docker)

Only PostgreSQL and Redis need Docker in this path — the app itself runs
directly with your local Python. Useful for active development with
auto-reload.

```bash
git clone <repo-url> crypto-signal-bot
cd crypto-signal-bot
cp .env.example .env
docker compose up -d postgres redis     # just the two dependencies
make dev-install
make migrate
make run-api                            # terminal 1
make run-bot                            # terminal 2
make run-scheduler                      # terminal 3
```

`.env`'s `DATABASE_URL`/`REDIS_URL` should point at `localhost` for this
path (that's the default in `.env.example`) — Docker publishes 5432/6379 to
the host, so `localhost` resolves correctly whether the app is a bare
process or a container talking to itself.

## Why the original `ConnectionRefusedError` happened

Two independent problems, both fixed now:

1. **No Postgres/Redis server was actually running.** `docker/docker-compose.yml`
   was a scaffolded placeholder with no service definitions — `docker compose up`
   against it started nothing. The root `docker-compose.yml` now defines real
   `postgres` and `redis` services with persistent volumes and healthchecks.
2. **`.env`'s `DATABASE_URL` was malformed** — it had `DATABASE_URL=` duplicated
   inside its own value and used the plain `postgresql://` scheme instead of
   `postgresql+asyncpg://`, which `src/config/settings.py` validates and
   rejects. This alone would have raised a `pydantic.ValidationError` on
   startup even with a Postgres server present. Fixed in `.env`.

## Configuration

`DATABASE_URL` and `REDIS_URL` in `.env` use `localhost` for non-Docker runs
(see Quickstart above). The `api`/`bot`/`scheduler` **containers** don't
actually read those two values from `.env` — `docker-compose.yml`'s
`x-app-env` block overrides them to `postgres`/`redis` (the Compose service
names) automatically, since containers can't reach each other via
`localhost`. You don't need to edit anything for this — it's automatic —
but it's worth knowing if you're wondering why a container log shows a
different host than what's in your `.env` file.

`POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` in `.env` are what the
`postgres` container uses to initialize the database on first boot (via the
official `postgres` image's standard environment variables) — keep them in
sync with the credentials embedded in `DATABASE_URL`.

Full variable reference: every setting is validated by
`src/config/settings.py`; the inline comments in `.env.example` document
each group.

## Documentation

| Guide | Purpose |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Folder structure, data flow, module dependency diagram |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Local setup, prerequisites, first run |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | Full `.env` variable reference |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Docker Compose, Nginx, CI/CD release flow |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common errors and fixes, by module |
| [docs/BEST_PRACTICES.md](docs/BEST_PRACTICES.md) | Risk config guidance, strategy tuning |
| [docs/API_REFERENCE.md](docs/API_REFERENCE.md) | Swagger UI, auth flow, example requests |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Branching, commits, PR process |
| [SECURITY.md](SECURITY.md) | Vulnerability disclosure policy |

> The files under `docs/` are still scaffolded placeholders (out of scope
> for this fix, which focused on Docker/Postgres/Redis startup) — treat the
> Quickstart and Configuration sections above as the current source of truth
> until they're filled in.

## Project Structure

```
crypto-signal-bot/
├── src/
│   ├── config/            # Settings, logging
│   ├── core/               # Entities, value objects, interfaces, exceptions (zero deps)
│   ├── infrastructure/       # Exchange, database, cache, security, Telegram, AI adapters
│   ├── application/            # Services, strategies, indicators, SMC, analyzers, use cases
│   ├── api/                       # FastAPI dashboard API
│   ├── scheduler/                    # APScheduler background jobs
│   ├── utils/                          # Shared helpers
│   └── main.py                          # Entry point (--service api|bot|scheduler|all)
├── tests/                  # unit/ + integration/, mirrors src/ layout
├── alembic/                  # DB migrations (env.py wired to Base.metadata + Settings)
├── docker/                     # Dockerfiles, entrypoints, healthchecks, Postgres init, Nginx
├── web-dashboard/                # React + TailwindCSS frontend (not yet implemented)
├── .github/workflows/               # CI/CD
├── docs/                               # Full documentation set (placeholders — see note above)
├── docker-compose.yml                    # The stack: postgres, redis, api, bot, scheduler
└── pyproject.toml                          # Dependencies + tool config (ruff, mypy, pytest)
```

## Module Implementation Status

| Module | Status |
|---|---|
| Configuration (`config/settings.py`) | ✅ Implemented |
| Logging (`config/logger.py`) | ✅ Implemented |
| Core domain (entities, VOs, interfaces, exceptions) | ✅ Implemented |
| Database (models, repositories, Alembic) | ✅ Implemented |
| Exchange module (CCXT client, factory, rate limiter, retry) | ✅ Implemented |
| Indicator / SMC / AI Signal / Risk engines | ✅ Implemented |
| Telegram Bot (PTB v22) | ✅ Implemented |
| Dashboard API (FastAPI) | ✅ Implemented |
| Docker Compose deployment (Postgres, Redis, API, bot, scheduler) | ✅ Implemented |
| Web Dashboard (React) | ⬜ Not yet implemented |
| Nginx reverse proxy / TLS | ⬜ Not yet implemented |
| `docs/*.md` guides | ⬜ Placeholder content |

## License

Proprietary — see [LICENSE](LICENSE).
