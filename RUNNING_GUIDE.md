# Running Anomaly Wiki

## Prerequisites

- Docker + Docker Compose
- Node.js 20+ and npm (for local frontend dev only)
- `openssl` CLI (for key generation)

---

## 1. Generate the RSA signing key

The auth service signs JWTs with an RSA private key that must exist on disk before
any container starts.

### Option A — unencrypted (local development only)

```bash
mkdir -p services/researcher-auth-service/secrets
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 \
  -out services/researcher-auth-service/secrets/rsa_private.pem
```

Leave `AUTH_PRIVATE_KEY_PASSPHRASE` empty (or unset) in `.env`.

### Option B — passphrase-protected (recommended for production)

```bash
mkdir -p services/researcher-auth-service/secrets
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 \
  -aes-256-cbc -pass pass:your-strong-passphrase \
  -out services/researcher-auth-service/secrets/rsa_private.pem
```

Then set the same passphrase in `.env`:

```
AUTH_PRIVATE_KEY_PASSPHRASE=your-strong-passphrase
```

> **Migration note:** if you add `AUTH_PRIVATE_KEY_PASSPHRASE` to an existing deployment
> that has an unencrypted key, delete the old key file and regenerate it with Option B.
> The service will refuse to start if the passphrase setting and the key file do not match.

The docker-compose mounts this directory read-only at `/etc/secrets/auth/` inside
the container (see the `volumes` entry for `researcher-auth-service`).

---

## 2. Create the environment file

```bash
cp .env.example .env
```

Edit `.env` if you want non-default credentials. For production, replace every
`change-me-in-production` value. `AUTH_SALT_LOOKUP_SECRET` is used to return
deterministic fake password salts for unknown accounts, and
`AUTH_ADMIN_INTERNAL_TOKEN` is shared only between api-gateway and
researcher-auth for admin role-management calls. `RABBITMQ_ERLANG_COOKIE` must
be the same value for all RabbitMQ nodes in the cluster.

Existing deployments that already have an `auth_db.user` table need the
`client_salt` column before the new auth flow can work:

```sql
ALTER TABLE "user" ADD COLUMN IF NOT EXISTS client_salt VARCHAR(64);
```

Accounts created before `client_salt` was introduced cannot log in through the
new client-derived password flow until their credentials are reset or recreated.

---

## 3. Start the backend stack

```bash
docker compose up --build
```

This starts:

| Service | Exposed port |
|---|---|
| PostgreSQL | 5432 |
| RabbitMQ (AMQP) | 5672 |
| RabbitMQ Management UI | 15672 |
| MinIO API | 9000 |
| MinIO Console | 9001 |
| OpenSearch | 9200 |
| API Gateway | **8000** |

All services depend on their upstream dependencies being healthy before they start.
First boot is slower (~2 min) because the OpenSearch cluster elects a manager and
initialises its index. If you are switching from the old singleton RabbitMQ or
OpenSearch setup, use `docker compose down -v` once before the first clustered
boot to clear the old local volumes.

Health check:

```bash
curl http://localhost:8000/health
```

---

## 4. Start the frontend

### Option A — dev server (recommended for development)

```bash
cd frontend
npm install        # first time only
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

The frontend reads `NEXT_PUBLIC_GATEWAY_URL` from `frontend/.env.local`
(already set to `http://localhost:8000`). No changes needed.

### Option B — production build (Docker)

Add the following service to `docker-compose.yml` (or run standalone):

```bash
docker build \
  --build-arg NEXT_PUBLIC_GATEWAY_URL=http://localhost:8000 \
  -t anomaly-wiki-frontend \
  frontend/

docker run -p 3000:3000 anomaly-wiki-frontend
```

---

## 5. Create the first account

1. Open [http://localhost:3000/register](http://localhost:3000/register).
2. Register with any email + password (≥ 8 chars).
3. All new accounts receive the **Researcher** role.
4. To promote a user to **Editor** or **Admin**, update the `role` column directly
   in the `auth_db.user` table via psql or any Postgres client:

```sql
-- connect: psql -h localhost -U admin -d auth_db
UPDATE "user" SET role = 'editor' WHERE email = 'your@email.com';
```

---

## Stopping the stack

```bash
docker compose down          # stop containers, keep volumes
docker compose down -v       # stop and delete all data volumes
```

---

## Service URLs at a glance

| URL | What it is |
|---|---|
| http://localhost:3000 | Frontend |
| http://localhost:8000/docs | API Gateway interactive docs (Swagger) |
| http://localhost:9001 | MinIO console (admin / admin123) |
| http://localhost:15672 | RabbitMQ management (guest / guest) |
| http://localhost:9200 | OpenSearch REST API |
