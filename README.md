# HealthHarbor

HealthHarbor is a consent-aware healthcare exchange prototype for patients,
physicians, and clinical laboratories. It provides scoped consent, a staged
laboratory workflow, local development mode, and optional Keycloak/OIDC,
HAPI FHIR R4, and Hyperledger Fabric integrations.

The patient workspace includes a filtered health timeline, in-app care and
record-access alerts, readable PDF and FHIR Bundle exports, editable consent
templates, and patient-approved referrals to verified providers. Consent
expiry reminders are generated when the patient loads the alerts inbox; they
are not scheduled push notifications.

Care coordination supports appointment requests, decisions, rescheduling, and
cancellation; patient medication-history review flags; and provider-reviewed
record-correction requests. Corrections never silently alter the original
clinical entry. Provider and organization directory profiles include
specialties, languages, services, and descriptive availability; availability
is informational and is not a live booking slot. Organization-scoped
operations dashboards summarize workflow delays, FHIR synchronization
failures, and service health without exposing patient identifiers.

Navigation and the glossary are available in English, Spanish, Hindi, Telugu,
Malayalam, and Tamil. Larger text, high contrast, keyboard-first navigation,
reduced motion, and plain-language glossary preferences are also available.
Clinical records remain in their source language.

The PostgreSQL-backed Compose deployment and HAPI FHIR R4 startup/database
schema were verified on the user's Arch Linux machine on 2026-11-25. End-to-end
FHIR resource operations, live Keycloak authentication, Fabric ledger commits,
ZAP findings, and meaningful load-test results remain unverified. See
[PROJECT_STATUS.md](./PROJECT_STATUS.md) for the evidence and remaining work.
See [IMPLEMENTATION_STATUS.md](./IMPLEMENTATION_STATUS.md) for current
phase-level verification, [ARCHITECTURE_REVIEW.md](./ARCHITECTURE_REVIEW.md)
for the system boundaries, [COMPLETION_ROADMAP.md](./COMPLETION_ROADMAP.md)
for remaining acceptance work, [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md)
for safe startup and recovery commands, [INTEGRATION_GUIDE.md](./INTEGRATION_GUIDE.md)
for an isolated synthetic-data walkthrough, and
[TESTING_REPORT.md](./TESTING_REPORT.md) for actual test evidence and
limitations. The source-level review is in
[SECURITY_ASSESSMENT.md](./SECURITY_ASSESSMENT.md); it is not a substitute for
a live ZAP scan.

## Download and run locally

These instructions start an isolated local demo using SQLite, local
authentication, and local FHIR mode. They use a dedicated
`backend/healthharbor-demo.db` file and API port `8002`, so the frontend does
not accidentally connect to a separate Docker backend on port `8000`.

Use a **fresh extracted checkout** for the demo. Do not point these commands at
a database that contains data you need to preserve. The migration and seed
steps create schema and synthetic records in the dedicated demo database.

### Windows (PowerShell)

Install the prerequisites from an elevated or regular PowerShell window:

```powershell
winget install --exact --id Python.Python.3.12
winget install --exact --id OpenJS.NodeJS.LTS
```

Close and reopen PowerShell after installation. Download the GitHub ZIP, then
extract it to a new folder:

```powershell
$zip = Join-Path $env:TEMP "Health-Harbour-main.zip"
$extractTo = Join-Path $HOME "Downloads\Health-Harbour-extracted"

Invoke-WebRequest `
  -Uri "https://github.com/AvinashCreates/Health-Harbour/archive/refs/heads/main.zip" `
  -OutFile $zip
New-Item -ItemType Directory -Force -Path $extractTo | Out-Null
Expand-Archive -LiteralPath $zip -DestinationPath $extractTo
Set-Location (Join-Path $extractTo "Health-Harbour-main")
```

If that extraction folder already contains a checkout, choose a new empty
`$extractTo` directory rather than extracting over it.

In **PowerShell terminal 1**, prepare the backend and its fresh demo database:

```powershell
Set-Location "$HOME\Downloads\Health-Harbour-extracted\Health-Harbour-main\backend"
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

$env:DATABASE_URL = "sqlite:///./healthharbor-demo.db"
$env:APP_ENV = "development"
$env:AUTH_PROVIDER = "local"
$env:FHIR_MODE = "local"
$env:FABRIC_ENABLED = "false"
alembic upgrade head

$securePassword = Read-Host "Choose a local demo password" -AsSecureString
$env:DEMO_SEED_PASSWORD = [System.Net.NetworkCredential]::new("", $securePassword).Password
python seed.py
Remove-Item Env:DEMO_SEED_PASSWORD

uvicorn main:app --host 127.0.0.1 --port 8002
```

Keep terminal 1 open. Open **PowerShell terminal 2** for the frontend:

```powershell
Set-Location "$HOME\Downloads\Health-Harbour-extracted\Health-Harbour-main\frontend"
npm ci
$env:VITE_API_BASE = "http://127.0.0.1:8002"
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

### Arch Linux

Install the required tools and the Python version compatible with the pinned
backend dependencies:

```bash
sudo pacman -S --needed curl unzip nodejs npm uv
uv python install 3.12
```

Download and extract the GitHub ZIP into a new directory:

```bash
cd ~/Downloads
curl -fL \
  https://github.com/AvinashCreates/Health-Harbour/archive/refs/heads/main.zip \
  -o Health-Harbour-main.zip
mkdir -p Health-Harbour-extracted
unzip -q Health-Harbour-main.zip -d Health-Harbour-extracted
cd Health-Harbour-extracted/Health-Harbour-main
```

Use a new, empty `Health-Harbour-extracted` directory if one from an earlier
download already exists.

In **terminal 1**, prepare and start the backend:

```bash
cd ~/Downloads/Health-Harbour-extracted/Health-Harbour-main/backend
uv venv --python 3.12 .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt

export DATABASE_URL="sqlite:///./healthharbor-demo.db"
export APP_ENV=development
export AUTH_PROVIDER=local
export FHIR_MODE=local
export FABRIC_ENABLED=false
alembic upgrade head

read -rsp "Choose a local demo password: " DEMO_SEED_PASSWORD
printf '\n'
export DEMO_SEED_PASSWORD
python seed.py
unset DEMO_SEED_PASSWORD

uvicorn main:app --host 127.0.0.1 --port 8002
```

Keep terminal 1 open. Open **terminal 2** for the frontend:

```bash
cd ~/Downloads/Health-Harbour-extracted/Health-Harbour-main/frontend
npm ci
export VITE_API_BASE=http://127.0.0.1:8002
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

### Open and verify the app

Open **http://127.0.0.1:5173** in a browser. The API documentation is at
**http://127.0.0.1:8002/docs**.

On Windows, check backend status from a third PowerShell terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8002/health/live
Invoke-RestMethod http://127.0.0.1:8002/health/ready
```

On Arch Linux, check backend status from a third terminal:

```bash
curl -fsS http://127.0.0.1:8002/health/live
curl -fsS http://127.0.0.1:8002/health/ready
```

The local demo users share the password entered at the hidden
`DEMO_SEED_PASSWORD` prompt. The password must be 16–72 UTF-8 bytes and include
uppercase, lowercase, numeric, and special characters. The seed script does
not print or provide a default password:

| Role | Email |
|---|---|
| Patient | `asha.patient@example.com` |
| Patient | `vikram.patient@example.com` |
| Physician | `priya.doctor@example.com` |
| Physician | `arjun.doctor@example.com` |
| Laboratory | `lab@example.com` |
| Administrator | `admin@example.com` |

Re-running the seed script does not reset passwords for accounts that already
exist. Rotate or disable legacy demo users explicitly before using a database
outside local development.

After upgrading an existing database, legacy physician and laboratory
accounts are mapped to **pending** registry profiles. They are intentionally
not exchange-eligible until a platform administrator verifies the provider or
approves the organization, and the provider has an active organization
affiliation. Complete those steps in **Care network** before following the
clinical workflow with legacy accounts.

Public local registration creates patient accounts only. Staff accounts must
be provisioned by an authenticated administrator. An administrator associates
technicians with labs using `POST /auth/laboratory-memberships`. For
organization consent, an administrator must also link each named physician to
the lab organization with `POST /auth/organization-memberships`; removing that
membership immediately invalidates the physician's organization-based grants.

For production, set `APP_ENV=production` and configure a strong
`INITIAL_ADMIN_PASSWORD`, `INITIAL_ADMIN_EMAIL`, and `INITIAL_ADMIN_NAME` only
for the one-time seed command. Production seeding creates only that
administrator; it does not create synthetic patients, physicians, or clinical
workflow data. Do not pass bootstrap credentials to the long-running API
process. Existing demo accounts in an already-populated database are not
automatically deleted or rotated; review and disable them before production.
For a one-time Docker bootstrap, set `APP_ENV=production` in the Compose
environment, export the initial administrator's email/name, enter the password
at a hidden prompt, and pass those three variables only to
`docker compose exec -e ... backend python seed.py`.

## Core workflow

1. A patient chooses a physician directly or a healthcare organization plus
   one named physician in that organization, then selects FHIR resource scopes
   and a duration of 1–30 days. All grants are limited to treatment purpose
   and can be revoked early.
2. The physician selects a consented patient and a laboratory, then creates a
   ServiceRequest with an `Idempotency-Key`. Retrying the same key returns the
   same request; reusing it for different input is rejected.
3. That laboratory accepts the request and assigns one of its registered
   technicians.
4. The assigned technician registers a specimen, starts processing, and
   submits preliminary observations and a report.
5. The laboratory reviewer finalizes the report.
6. The requesting physician reviews it while active DiagnosticReport consent
   remains in force.

The backend rejects invalid transitions, unauthorized labs, technicians not
assigned to the lab, and technicians not assigned to a specific request.
Patient consent checks run server-side on protected reads and writes.

## Verified organization and provider registry

The **Care network** workspace supports organization and provider
applications, status feedback, verified directories, provider affiliation
invitations, and organization-scoped membership management. Platform
administrators review applications and can suspend or reinstate organizations
and providers. Provider status and each organization affiliation are
independent; exchange eligibility is checked from current database state.

Registry endpoints are under `/api/v1`. Organization administrators can only
manage organizations assigned to them, and a provider must accept an
invitation before an organization administrator can activate the affiliation.
The platform administrator has read-only affiliation oversight. Public
directories exclude pending organizations, unverified providers, and private
verification references.

Review is a manual prototype workflow. Evidence references are opaque IDs and
are not uploaded or independently checked; do not claim official registry
verification or production credential assurance. The registry migration is
additive, but verify it against a disposable PostgreSQL database before
applying it to any deployment.

## Patient-provider care initiation

Patients can initiate a care connection with a verified provider affiliated
with an approved organization from the Care network directory. Providers can
accept or decline connections and can send record-access requests for specific
FHIR resource categories and an explicit 1–30 day duration. Patients review the
provider, organization, purpose, scopes, duration, and reason in Sharing &
access before approval or rejection.

Approving a provider request creates the existing resource-scoped, expiring,
revocable `Consent` record. It does not bypass consent checks or grant access
before approval. Rejection or provider cancellation creates no consent.
Suspended providers, suspended organizations, and ended affiliations cannot
initiate or approve these workflows.

## Consent-aware clinical files

The Files workspace supports private PDF, JPEG, PNG, TXT, and CSV uploads up
to 10 MiB. Patients can add records to their own file center. A physician can
upload or view a patient's files only while that patient has granted active
`Document` consent. Laboratory staff can upload workflow-linked files only
for their lab's or technician's assigned requests; file access remains
restricted to that workflow. Patients can remove files from their own record,
including files uploaded by their care team. Administrators do not receive
clinical-file access.

File bytes are stored off-chain behind the `LocalDocumentStorage` adapter in a
private local directory (`backend/uploads`
by default) and are exposed only through authenticated API downloads.
`DocumentReference` resources contain metadata and a protected download URL;
clinical file contents are not written to the audit ledger. Compose uses a
separate persistent `clinical_files` volume. Back up this storage together
with the database and protect it with deployment-level encryption, access
controls, malware scanning, and retention policies before any real-world use.
The prototype does not provide those production storage safeguards.

## Cross-hospital exchange

Approved healthcare providers can initiate cross-hospital exchange requests
for a patient and source organization. The patient explicitly approves,
rejects, or revokes access. Approval creates the existing scoped consent
record; it does not grant organization-wide access or copy source documents.

Source-document listings require active patient Document consent, a clean
processing state, matching source organization, and the requesting provider's
current verified/affiliated status. Document import records preserve source
organization, receiving organization, source checksum, importing provider,
consent reference, and integrity status without duplicating bytes or changing
source ownership.

## Document encryption and malware scanning

Set `DOCUMENT_ENCRYPTION_REQUIRED=true` and provide
`DOCUMENT_ENCRYPTION_KEY` as 32 bytes of base64 or hexadecimal key material to
encrypt new files with AES-256-GCM. Wrong/missing keys and tampered ciphertext
fail closed. Encryption metadata identifies the algorithm and a derived key ID;
existing plaintext files are preserved as legacy records and are never rewritten
automatically. This is an application-level key mechanism, not a managed KMS;
operators must protect and rotate keys outside the repository.

Set `DOCUMENT_SCAN_REQUIRED=true` and `DOCUMENT_SCANNER=clamav` with
`CLAMAV_HOST`, `CLAMAV_PORT`, and `CLAMAV_TIMEOUT_SECONDS` to enable the
ClamAV TCP adapter. Required scanner failures keep documents unavailable and
return clear API errors. The scanner adapter is not live-verified unless a real
ClamAV service is tested. Antivirus scanning is not a substitute for malware
remediation, content controls, or end-to-end security review.

## Tests

```bash
# Backend tests use a disposable, migrated SQLite database. Do not point
# DATABASE_URL at a demo database or any database containing data to preserve.
cd backend
source .venv/bin/activate
export DATABASE_URL="sqlite:///./healthharbor-tests.db"
export AUTH_PROVIDER=local
export FHIR_MODE=local
export FABRIC_ENABLED=false
alembic upgrade head
alembic check
python -m unittest discover -s . -p 'test*.py'

cd ../frontend
npm ci
npm test
npm run build

# Optional Fabric Go module checks from the project root.
cd ..
(cd fabric/chaincode && go test ./... && go vet ./...)
(cd fabric/adapter && go test ./... && go vet ./...)
```

The backend suite covers authorization, consent, the clinical and laboratory
workflows, referrals, appointments, medication review, record corrections,
provider and organization directories, operational metrics, FHIR
synchronization, files, and security controls. Frontend unit tests cover
supported-language preferences, navigation translations, and the patient
glossary. Integration tests use mocks for Keycloak token verification, HAPI
resource validation/versioning, and Fabric outbox commit behavior; they do not
replace live interoperability tests.

**Latest local verification (2026-12-31):** 110 backend tests passed with one
test skipped; all 4 frontend unit tests passed; the Vite production build
succeeded. The backend run used a freshly migrated, isolated SQLite database
and local integration modes. These results do not establish live external
service interoperability or production readiness.

The current-stack k6 runner ramps through 10, 30, and 50 virtual users and
can include an authenticated, role-appropriate read endpoint. It saves a
JSON summary under `security/reports`; see
[`RESEARCH_EVALUATION.md`](./RESEARCH_EVALUATION.md) for controlled test
commands and reporting requirements. Both shell runners are restricted to
loopback targets. `backend/loadtest.py` provides a Python-only GET smoke load
at concurrency 1, 10, and 50 and now also validates that the target is a
loopback origin. Neither runner writes clinical data. Do not treat old
prototype benchmark numbers as current results.

## PostgreSQL Compose deployment

```bash
cp .env.example .env
# Replace every placeholder credential/key before running. Seed credentials
# are entered separately for the one-shot command and are not given to the API.
docker compose up --build
# Export a strong, unique password in the shell first; it is not stored in the
# backend container or printed by the seeder.
read -rsp "Local demo seed password: " DEMO_SEED_PASSWORD; printf '\n'
export DEMO_SEED_PASSWORD
docker compose exec -e DEMO_SEED_PASSWORD backend python seed.py
unset DEMO_SEED_PASSWORD
```

The backend container runs `alembic upgrade head` before starting FastAPI.
User-provided deployment output confirmed PostgreSQL healthy and the backend
connected; see [PROJECT_STATUS.md](./PROJECT_STATUS.md). This confirms the
reported local setup, not production readiness or backup/recovery behavior.
Database creation scripts only run when the PostgreSQL data volume is first
initialized. SQLite remains the default for local development. Uploaded file
bytes persist in the separate `clinical_files` volume; include it in backups.
`DB_PASSWORD` is embedded in the Compose SQLAlchemy URL, so use a URL-safe
hexadecimal value (for example, generate one with `openssl rand -hex 32`).

## Optional external integrations

### Keycloak / OpenID Connect

[`deployment/keycloak/healthharbor-realm.json`](./deployment/keycloak/healthharbor-realm.json)
configures a public browser client with Authorization Code + PKCE, verified
email, realm roles, and the API audience.

1. In root `.env`, set `AUTH_PROVIDER=keycloak` and replace the Keycloak admin
   password. Set `KEYCLOAK_ISSUER` to the issuer in the token and
   `KEYCLOAK_JWKS_URL` to the endpoint reachable from the API container.
2. In `frontend/.env`, set `VITE_AUTH_PROVIDER=keycloak` and confirm the
   Keycloak URL, `healthharbor` realm, and client ID.
3. Run `docker compose --profile identity up --build`, then run the frontend.
   The realm is imported on first startup of a fresh database.
4. Patient self-registration is completed by Keycloak and provisioned locally
   after a token with verified email and the patient realm role is received.
   Create staff in Keycloak with the matching role, then provision the local
   profile by subject in the admin UI. Profiles are never linked by email
   alone.

#### Google sign-in through Keycloak

Google sign-in is brokered by Keycloak; the browser application never receives
the Google client secret. In the Keycloak Admin Console, add an OpenID Connect
identity provider with alias `google` (or set
`VITE_KEYCLOAK_GOOGLE_IDP_ALIAS` to the alias you choose), configure its
Google-issued client ID and secret there, and map the verified email, name,
and profile attributes into the Keycloak user. Keep the realm's `PATIENT`
default role for newly brokered accounts. Do not map Google identities to
physician, laboratory, or administrator roles.

After the identity provider is configured, set
`VITE_KEYCLOAK_GOOGLE_ENABLED=true` in `frontend/.env` and restart Vite. New
Google users are provisioned as patients after Keycloak returns a verified
email and patient role. Doctor profiles continue through the existing
professional verification and organization-affiliation workflow; laboratory
and administrator roles remain organization-provisioned. A Google login
alone never grants staff permissions.

### Location-aware care discovery

The Care network directory can search verified physicians by name,
specialization, and distance from the patient's current browser location.
Location permission is requested only when the patient chooses nearby search;
those coordinates are used for that request and are not saved to the patient's
profile. Organization representatives can add facility coordinates by using
the on-site location button or by copying a pin's coordinates from Google Maps.
Facility coordinates are returned in the public directory only after the
organization is approved. Browser location access requires `localhost` or an
HTTPS deployment. The current map links use Google Maps URLs and do not need a
Google Maps API key.

The location-coordinate migration is
[`backend/migrations/versions/b6d2f91a0c47_organization_location_coordinates.py`](./backend/migrations/versions/b6d2f91a0c47_organization_location_coordinates.py).

### QR identity connections

The Care network workspace can issue a random, revocable identity QR token
that expires after 10 minutes. Only its SHA-256 hash is persisted. A scan
requires an authenticated account and returns a minimal verified profile;
it never contains or grants access to clinical records. Patient-to-provider
scans can start a care connection, while provider-to-patient scans create a
limited access request for patient approval. The patient still grants or
revokes FHIR-scoped consent through Sharing & access. QR codes can be revoked
before expiry, and camera scanning requires a secure browser context; manual
token entry is available when the browser lacks QR camera support.

The QR persistence migration is
[`backend/migrations/versions/c9a47f2d1e60_short_lived_identity_qr_codes.py`](./backend/migrations/versions/c9a47f2d1e60_short_lived_identity_qr_codes.py).

The realm has been renamed from `wirachain` to `healthharbor`. Existing
Keycloak deployments still using the old realm need an operator-managed realm
migration or a fresh realm import; changing the application name does not
rename an already provisioned Keycloak realm.
The browser client allows `localhost` and `127.0.0.1` on Vite's 5173/4173
ports. If the realm already exists, importing this JSON will not update it;
add the matching redirect URIs, web origins, and post-logout redirect URIs to
the existing client in Keycloak.

To create the initial application administrator, first create and verify an
administrator user in Keycloak, then run this operator-controlled one-time
command from the API environment:

```bash
AUTH_PROVIDER=keycloak python provision_keycloak_admin.py \
  --subject '<keycloak-user-id>' --email 'admin@example.com' --name 'System Admin'
```

### HAPI FHIR R4

The HAPI container explicitly overrides Spring Boot's Hibernate dialect using
`SPRING_APPLICATION_JSON`. This is necessary because the HAPI-specific
`HIBERNATE_DIALECT` environment variable was present in the container but did
not prevent the observed H2-style `blob`/`clob` DDL from reaching PostgreSQL.
The configuration also disables contextual JDBC LOB creation, which
PostgreSQL's JDBC driver does not implement. Set `FHIR_MODE=hapi` and run
`docker compose --profile fhir up --build`.
The API validates resources with `$validate`, checks references, uses
conditional version updates, and treats HAPI as authoritative for reads.
`/health` checks for an R4 `CapabilityStatement`. For a host-run API process,
use `FHIR_SERVER_URL=http://localhost:8081/fhir`; the Compose-internal URL is
`http://hapi:8080/fhir`. After changing the HAPI database configuration,
recreate only the HAPI container with
`docker compose --profile fhir up -d --force-recreate hapi`; do not remove the
PostgreSQL volume. Confirm HAPI startup logs no longer contain `blob` or
`clob` schema errors and the expected tables exist, then
verify `/fhir/metadata` reports `CapabilityStatement` / `4.0.1`, the expected
database tables exist, and backend `/health` reports `fhir: hapi`. These
startup checks passed on the user's machine on 2026-11-25. FHIR resource
create/read/update operations still need to pass before end-to-end
interoperability is considered tested.

A durable `fhir_sync_outbox` queues stable FHIR resource payloads with payload
hashes, retry state, and reconciliation visibility. Admin endpoints report and
process synchronization state under `/api/v1/admin/fhir/sync`. The application
database remains authoritative for ownership and authorization; HAPI visibility
never grants access. Local/FHIR mirror tests pass, but live HAPI create/read/
update/search and reconciliation remain unverified until a disposable HAPI
server is available.

### Hyperledger Fabric

Chaincode, a commit-confirming Gateway adapter, and setup instructions are in
[`fabric/README.md`](./fabric/README.md). Deploy a Fabric network before
setting `FABRIC_ENABLED=true`. Copy the operator identity certificate, private
key, and peer TLS CA certificate to the ignored `fabric-identity/` directory
(readable by container UID 10001). Configure one shared random Gateway token
and a separate random `FABRIC_PSEUDONYM_KEY` of at least 32 bytes, then run
`docker compose --profile fabric up --build`. The Fabric test-network named
`net` must already be running. The transactional outbox stores keyed
pseudonyms and hashes, not clinical or identifying data. Events are marked
committed only after the Gateway confirms a transaction ID. No live ledger
commit is claimed unless a network confirms it.

### OWASP ZAP and k6

Against a running local service, use the passive ZAP baseline and the k6
current-stack health test:

```bash
TARGET_URL=http://localhost:8000 sh security/run-zap-baseline.sh
TARGET_URL=http://localhost:8000 VUS=10 DURATION=1m sh security/run-k6.sh
```

Both runners use Docker. ZAP output is written to the ignored
`security/reports/` directory. The supplied k6 test reports API readiness and,
if `AUTH_TOKEN` is supplied, authenticated profile responses. These are
reproducible test configurations only; no scan or load result has been
produced.

## Security and scalability notes

- In production, set `JWT_SECRET` to a unique secret of at least 32 characters;
  startup rejects missing or documented development placeholder values.
- `CORS_ORIGINS` is an explicit comma-separated allowlist.
- API responses include no-store and baseline browser security headers.
- Passwords are bcrypt-hashed in local mode. Synthetic data only; do not use
  this prototype to store real patient data.
- Login failures are stored in the shared database, so API workers using the
  same database and `JWT_SECRET` share account lockouts. The limiter does not
  replace network-level abuse controls.
- The supplied ZAP and k6 runners refuse non-loopback targets and are intended
  for controlled local evaluation only. A ZAP baseline is not a full
  penetration test; no current scan or meaningful load result is available.
- Organization-level authorization beyond lab-to-technician membership and
  formal production hardening remain future work.
