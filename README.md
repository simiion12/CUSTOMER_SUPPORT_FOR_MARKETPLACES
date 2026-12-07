# Customer Support for Marketplaces

Backend of a customer-support platform for marketplace sellers: automatic WhatsApp messages after an order (sent through Chatwoot), a conversations inbox, call lists for agents, vouchers and statistics.

Project for the TPSS course (software design patterns).

## Features

- Order and review sync from the main platform, signed with HMAC.
- Message templates and sending rules; automatic WhatsApp template sends with tracked links.
- Conversations inbox: threads, reply, resolve, snooze.
- Call lists, call outcomes, order confirmations and voucher promises.
- Statistics on sends, responses and calls.

## Architecture

```
sync / webhook / link click -> typed event -> ARQ queue (Redis) -> worker -> handler -> repository -> PostgreSQL
```

An entry point verifies the request and publishes a typed Pydantic event. The worker runs it as a command and passes it to the handler registered for its type. Dashboard routes are layered router -> service -> repository.

A send first claims its row with `ON CONFLICT`, so no message goes out twice. A job that fails is retried when the error is transient and otherwise stored in the `dead_letter_jobs` table.

Stack: Python 3.14, FastAPI, SQLAlchemy (async), PostgreSQL, ARQ on Redis, Docker Compose.

## Design patterns

| Category | Pattern | Classes | Files |
|---|---|---|---|
| Creational | Singleton | `RedisManager` | `src/core/redis.py` |
| Creational | Builder | `TemplateMessageBuilder` (builder), `TemplateMessage` (product), `MessagingService._compose` (director) | `src/services/messaging/params.py`, `src/services/messaging/schemas.py`, `src/services/messaging/service.py` |
| Creational | Abstract Factory | `Integrations`, `LiveIntegrations`, `FakeIntegrations`; products `ChatwootApi`, `MainApi`, `FileStorage` | `src/integrations/factory.py`, `src/integrations/fakes.py`, `src/integrations/chatwoot/api.py`, `src/integrations/sellup/api.py`, `src/core/storage.py` |
| Structural | Adapter | `CdnClient` adapts boto3 to `FileStorage` | `src/integrations/cdn/client.py`, `src/core/storage.py` |
| Structural | Proxy | `CachedMainApiClient` in front of `MainApiClient`, both implementing `MainApi` | `src/integrations/sellup/client.py`, `src/integrations/sellup/api.py` |
| Structural | Facade | `MessagingService` | `src/services/messaging/service.py` |
| Behavioral | Strategy | `EventHandler`, one handler class per event type, chosen through `HANDLERS` | `src/services/webhooks/handlers/` |
| Behavioral | State | `DispatchState`, `PendingState`, `SentState`, `FailedState`, `SkippedState` | `src/services/messaging/states.py` |
| Behavioral | Command | `Command`, five commands, invoker `run_command` | `src/tasks/commands.py`, `src/tasks/jobs.py` |

## Run locally

Only Docker is needed. Host ports 5434, 6377 and 8002 must be free.

```
cp .env.example .env
docker compose run --rm backend sh -c 'LOCAL_DATABASE_URL=$DATABASE_URL alembic upgrade head'
docker compose up -d
```

The first line creates the local configuration, the second builds the image and creates the database schema, the third starts the API and the worker. The API is at `http://localhost:8002`, with its OpenAPI page at `/docs`.

`.env.example` sets `INTEGRATIONS=fake`: Chatwoot, the main API and file storage are replaced by in-memory stand-ins. `INTEGRATIONS=live` uses the real services configured in `.env`. In both modes the dashboard routes verify tokens against AWS Cognito, so they need a real account.

The web interface is a separate frontend application and is not part of this repository.
