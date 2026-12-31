# HealthHarbor — Review Presentation Content

## Presentation purpose

**Suggested title:** HealthHarbor: A Patient-Centric, Consent-Aware Healthcare
Information Exchange

**Subtitle:** Connecting patients, physicians, laboratories, and healthcare
organizations through FHIR-aligned workflows

- **Presenter:** `[Name]`
- **Department / institution:** `[Add details]`
- **Review date:** `[Add date]`

### Evidence key for the presentation

- **Implemented:** present in the repository.
- **Locally tested:** exercised by automated tests or a synthetic workflow.
- **Partially verified:** a service or startup was observed, but end-to-end
  operations were not demonstrated.
- **Proposed / predicted:** an objective or expected benefit, not an observed
  result.

> **Academic integrity note:** The project documentation does not contain a
> complete systematic literature review. The literature slide below is a
> focused, cited synthesis, not a claim that a PRISMA review was conducted.
> Add any department-mandated papers before final submission.

---

## Slide 1 — Title

# HealthHarbor
### A patient-centric, consent-aware healthcare information exchange

- Connect patients, physicians, laboratories, and healthcare organizations.
- Combine scoped patient consent, clinical workflows, FHIR resource exchange,
  and traceable document provenance.
- Research prototype; not a production clinical system.

**Visual suggestion:** Show a patient at the center, connected to a doctor,
laboratory, and two hospitals.

---

## Slide 2 — Project story at a glance (STAR)

| STAR stage | HealthHarbor story |
|---|---|
| **Situation** | Patient records are distributed across providers and organizations, making continuity and controlled sharing difficult. |
| **Task** | Build an existing application into a patient-controlled exchange prototype with interoperable workflows and enforceable access boundaries. |
| **Action** | Extend its React/FastAPI architecture with an organization/provider registry, consent controls, clinical and laboratory workflows, FHIR mappings, protected files, audit trails, and optional integrations. |
| **Result** | A broad prototype and synthetic clinical journey are implemented and locally tested. Some external integrations, production safeguards, and performance outcomes remain unverified. |

**Talk track:** The result is a tested prototype foundation—not proof of
clinical benefit, production readiness, or live interoperability across
independent hospitals.

---

## Slide 3 — S: Situation and problem relevance

### The problem

- Clinical information is spread across hospitals, doctors, and laboratories.
- Patients may need to carry or repeatedly provide reports, prescriptions, and
  prior test results when changing providers.
- A new clinician may not have timely access to relevant history.
- Sharing records too broadly creates privacy and security risks; sharing too
  narrowly can interrupt care.
- Different systems need common data structures and clear authorization rules
  before they can exchange information safely.

### Why it matters

- Care transitions require relevant information to follow the patient.
- Laboratory orders and results involve several actors and status changes.
- Patients need to understand who can see which records and for how long.
- Cross-organization access needs accountability, not just a file-transfer
  feature.

**Problem statement:** How can a patient authorize the right healthcare
participant to access the right information, for a defined purpose and period,
across an end-to-end clinical workflow?

**Visual suggestion:** Contrast “siloed records” with a patient-mediated,
consent-controlled exchange.

---

## Slide 4 — S: Literature and standards snapshot

### What the selected literature and standards contribute

- **Healthcare blockchain evidence:** Agbo, Mahmoud, and Eklund’s systematic
  review describes a growing set of proposed healthcare blockchain use cases,
  while identifying a shortage of adequate prototypes and studies that
  characterize effectiveness [1].
- **Care-transition evidence:** Marien et al.’s systematic review of electronic
  medication-reconciliation tools reports that evaluations often focus on
  usability, adherence, and satisfaction, with limited evidence on clinical
  impact [2].
- **Interoperability foundation:** HL7 FHIR defines a resource-based standard
  for exchanging healthcare information. FHIR provides an exchange model; it
  does not by itself establish a participating organization’s identity or
  authorize every application request [3].
- **Consent representation:** FHIR R4 includes a Consent resource describing
  healthcare consumer choices, recipients, purposes, actions, and periods [4].
- **Permissioned ledger context:** Hyperledger Fabric is designed for
  identifiable participants and permissioned enterprise networks. Its use
  still requires a justified trust model and measured operational overhead [5].

### Relevance to this project

The literature supports evaluating an integrated workflow and its controls,
rather than presenting FHIR or blockchain use alone as evidence of improved
health outcomes.

**Visual suggestion:** Three columns: *Interoperability* (FHIR), *patient
control* (Consent), *evidence gap* (prototype and evaluation).

---

## Slide 5 — S: Research gap and research question

### Focused gap identified

The project targets the integration gap between:

1. Standardized clinical resources.
2. Verified provider and organization participation.
3. Patient-selected, resource-scoped, time-limited access.
4. Real clinical workflows across doctor, lab, and patient roles.
5. Cross-organization provenance and auditable access.

A standards-compliant data format alone does not ensure that access is
authorized. A ledger alone does not make clinical data interoperable or
clinically useful. The system must combine these concerns and test where the
integration succeeds or fails.

### Research question

> Can a FHIR-aligned healthcare exchange prototype enforce explicit,
> time-limited, revocable patient consent across a patient–physician–laboratory
> workflow while maintaining traceable document provenance?

### Scope boundary

This prototype evaluates software behavior and integration foundations. It
does **not** establish improved clinical outcomes, regulatory compliance, or
production-scale performance.

---

## Slide 6 — T: Objectives and requirements analysis

### Main objective

Design, implement, and evaluate a secure prototype for patient-controlled
sharing of clinical information between participating healthcare actors.

### Specific objectives

1. Represent patients, providers, organizations, affiliations, and roles.
2. Let patients grant or reject access to selected resource categories for a
   bounded period, and revoke access early.
3. Implement a doctor-to-laboratory workflow from test request through report
   and physician review.
4. Protect clinical files and preserve source, organization, and import
   provenance.
5. Map relevant workflow data to FHIR resources and support synchronization
   through an outbox.
6. Record audit events and prepare selected pseudonymous events for optional
   permissioned-ledger delivery.
7. Evaluate functional correctness, authorization denials, interoperability,
   usability, and performance using synthetic data.

### Core requirements

- **Functional:** onboarding and registry, provider discovery, care requests,
  consent, files, cross-hospital exchange, prescriptions, lab workflows,
  FHIR synchronization, administration, and audit.
- **Non-functional:** least privilege, tenant isolation, fail-closed behavior,
  recoverable synchronization, bounded listings, readable user flows, and
  deployable integration boundaries.

---

## Slide 7 — A: Proposed solution and architecture

### System layers

1. **Web application:** role-oriented React workspaces.
2. **API and policy layer:** FastAPI authenticates requests, checks role,
   ownership, affiliation, consent, purpose, expiry, and revocation.
3. **Application database:** SQLAlchemy models and Alembic migrations;
   PostgreSQL is the deployment target, while isolated SQLite is used for local
   tests.
4. **Clinical exchange:** FHIR R4-shaped resource builders, server adapter,
   synchronization outbox, retries, and status tracking.
5. **Protected document storage:** document bytes remain off-chain; metadata,
   checksums, processing state, and provenance are maintained by the
   application.
6. **Trust and operations:** application audit hash chain and optional
   Hyperledger Fabric gateway/outbox.
7. **Identity:** local development authentication or optional Keycloak/OIDC.

### Data flow

`Patient consent → authorized API operation → clinical workflow/resource → audit and synchronization queues → authorized recipient`

**Important design decision:** PostgreSQL/application authorization is the
source of truth. FHIR is an interoperability target, and Fabric is intended for
selected provenance events—not for storing clinical files or making access
decisions.

**Visual suggestion:** Use the seven layers as a simple left-to-right system
diagram; visually separate clinical data (off-chain) from ledger events.

---

## Slide 8 — A: Main user journey and implemented capabilities

### Patient-controlled care journey

1. A patient discovers an eligible provider or organization.
2. The patient initiates a care connection or reviews a record-access request.
3. The patient approves or rejects resource scopes and a duration of 1–30 days.
4. A physician with current eligibility and consent creates a laboratory
   ServiceRequest.
5. The laboratory accepts it and assigns a technician.
6. The technician records specimen and observation information and prepares a
   report; an authorized reviewer finalizes it.
7. The physician reviews the result and may create a prescription or clinical
   review.
8. The patient sees available files, reports, prescriptions, and active access
   grants, and may revoke future access.

### Additional capabilities

- Healthcare organization and provider application/review flows.
- Organization affiliations and role-scoped administration.
- Protected file upload/download and cross-hospital exchange requests.
- Location-aware provider discovery, facility coordinates, and external map
  links.
- Short-lived identity QR codes for identity resolution.
- Patient timeline, in-app access/care alerts, readable PDF and FHIR exports,
  consent templates, and patient-approved referrals.
- Appointment requests, mutual rescheduling decisions, and cancellation;
  medication-history review flags; and provider-reviewed correction requests
  that do not silently modify clinical records.
- Provider directory details for specialties, languages, services, and
  informational availability; organization-scoped operational dashboards for
  workflow delays, FHIR sync failures, and service health.
- English, Spanish, Hindi, Telugu, Malayalam, and Tamil navigation/glossary,
  plus text-size, contrast, keyboard, reduced-motion, and plain-language
  preferences. Clinical records remain in their source language.

**Important clarification:** QR codes identify a participant; scanning does not
grant clinical-record access. Location features use browser geolocation,
coordinates, nearby search, and map links; an embedded Google Maps/Places
integration is not claimed.

---

## Slide 9 — A: Innovation and research contribution

### Contribution of this prototype

- **Integrated workflow:** connects patient authorization with a multi-step
  doctor–laboratory–patient workflow instead of treating the product as
  standalone file storage.
- **Consent at the authorization boundary:** protected operations recheck
  patient, grantee, scope, purpose, validity, revocation, provider eligibility,
  and affiliation on the backend.
- **Provenance-preserving exchange:** tracks source and receiving organizations
  and import metadata without treating the ledger as clinical storage.
- **Recoverable interoperability:** queues FHIR synchronization with stable
  keys, retry state, and reconciliation support.
- **Trust separation:** database state governs access; FHIR supports exchange;
  the optional ledger records selected verifiable events.
- **Incremental extension:** the existing application is extended, preserving
  its architecture and workflows rather than being rebuilt from scratch.

### Claim boundary

The contribution is an **engineering integration and locally tested prototype**.
It is not a new FHIR standard, a new blockchain protocol, or evidence that
blockchain improves patient outcomes.

---

## Slide 10 — A: Technology stack

| Area | Technology / role |
|---|---|
| Frontend | React 18, Vite, JavaScript, CSS |
| API | Python, FastAPI, Pydantic, Uvicorn |
| Persistence | SQLAlchemy; PostgreSQL deployment target; SQLite for isolated local testing |
| Schema evolution | Alembic migrations |
| Authentication | Local JWT development mode; optional Keycloak with OIDC/OAuth 2.0 Authorization Code + PKCE |
| Interoperability | HL7 FHIR R4 resource mappings; optional HAPI FHIR R4 server |
| Ledger integration | Hyperledger Fabric, Go chaincode, HTTP gateway adapter, transactional outbox |
| Documents | Private off-chain storage; optional AES-256-GCM encryption and ClamAV scanning |
| Infrastructure | Docker Compose |
| Verification tools | Python unittest/API/security scripts; Go tests; optional OWASP ZAP and k6 runners |

**Configuration note:** HAPI, Keycloak, Fabric, encryption, and scanning are
optional/configuration-dependent integrations. Their presence in the code or
Compose configuration must not be presented as proof of a live, end-to-end
integration.

---

## Slide 11 — A: Privacy, security, and safety controls

- Role-based API access plus ownership, organization, membership, and workflow
  checks.
- Consent scoped by patient, selected FHIR resource type, purpose, grantee, and
  expiry; early revocation blocks subsequent authorized requests.
- Protected downloads are authenticated; document bytes are not stored on the
  ledger.
- Uploads use allowlisted categories, size limits, checksums, and private
  storage paths.
- Optional AES-256-GCM encryption and ClamAV scanning are configuration-based;
  failed required security services are designed to fail closed.
- FHIR and Fabric workers use outbox/retry patterns instead of treating a
  network outage as a successful synchronization.
- QR tokens are short-lived identity tokens, not credentials or consent.

### Safety boundary

Revocation can block future application retrievals; it cannot erase a copy
already downloaded by an authorized recipient. Encryption, scanning, external
identity, and ledger controls require properly configured real services before
they can be claimed as deployed protections.

---

## Slide 12 — A: Challenges faced and engineering responses

| Challenge | Response in the prototype | Remaining concern |
|---|---|---|
| Multiple roles and organizations create complex access boundaries | Centralized server-side checks for role, ownership, current organization affiliation, and consent | Validate against real multi-organization deployments and threat models |
| Consent may expire or be revoked during a workflow | Recheck consent at protected reads/writes and before cross-organization retrieval/import | Test race conditions against the deployed database and services |
| External FHIR service may fail or be unavailable | Use an outbox with stable resource keys, retry state, permanent-failure handling, and reconciliation | Live HAPI CRUD, conformance, references, and recovery still need verification |
| Ledger availability must not make data appear committed prematurely | Separate audit and Fabric outbox; keep clinical files off-chain | Fabric transaction commit has not been verified in the current evaluation |
| File confidentiality and malware risks | Private storage abstraction; optional encryption/scanner adapters; explicit processing states | Production KMS, backups, scanner service, retention, and operational controls remain |
| UI workflows can drift from backend behavior | Role-specific workspaces, patient-focused coordination, language/accessibility preferences, and explicit state/error handling | Build and focused tests pass; broader mobile, accessibility, and user acceptance remain |
| Environment startup can obscure application health | Local API port documented as 8002; readiness now checks schema as well as connectivity | Recheck readiness in each deployment and migration environment |

---

## Slide 13 — R: Results and findings

### Functionality demonstrated in local/synthetic testing

- A complete synthetic clinical journey passed through patient consent,
  laboratory order, lab acceptance/assignment, specimen, observations, report,
  physician review, prescription, patient history, audit, and FHIR outbox
  state.
- Synthetic tests also cover referrals, notifications, appointments,
  medication review, record-correction workflows, directory profiles, and
  organization-scoped operational metrics.
- On 2026-12-31, the complete backend suite passed **110 tests**, with **one
  test skipped**. The run used a freshly migrated, isolated SQLite database
  and local integration modes.
- The frontend's **4 language/preference unit tests passed**, including the
  Telugu, Malayalam, and Tamil navigation/glossary entries; the current Vite
  production build also succeeded.
- Browser smoke checks exercised patient appointment submission, the provider
  operations dashboard, translated navigation/glossary, and preference
  persistence. These are targeted checks, not a full usability or accessibility
  study.

### Partial external-service evidence

- Prior user-provided deployment output confirmed PostgreSQL Compose health,
  backend database health, and HAPI FHIR 7.4.0 startup with R4 metadata
  (`4.0.1`).
- That startup evidence does not establish end-to-end FHIR resource
  create/read/update, live Keycloak login, or Fabric transaction commits.

### Finding

Local tests support the core authorization and workflow design, but the
evidence is not sufficient to claim production readiness or measured clinical
benefit.

---

## Slide 14 — R: Limitations and what is not yet proven

- **Live FHIR interoperability:** HAPI startup/metadata has been observed, but
  current end-to-end CRUD, `$validate`, reference integrity, and failure
  recovery remain to be demonstrated on the deployed stack.
- **Authentication:** Keycloak/OIDC paths and token handling have local/mock
  tests; live Google-brokered login, account linking, refresh, and logout need
  verification.
- **Blockchain:** Fabric adapter/chaincode and outbox behavior exist, but a
  committed live Fabric transaction is not evidenced.
- **Performance:** no current-stack throughput, p95/p99 latency, resource
  utilization, or ledger-overhead measurement is recorded.
- **Security assessment:** automated tests are not a penetration test; ZAP has
  not been run on the current deployment.
- **Frontend:** the current production build and focused language/preference
  tests pass. Broad mobile, screen-reader, keyboard-only, and accessibility
  acceptance across all workflows remains outstanding.
- **Data and governance:** test workflows use synthetic data. Provider and
  organization review is a prototype workflow and does not independently
  validate credentials with an authoritative registry.
- **Clinical evaluation:** no human-subject usability study, clinical outcome
  study, or care-quality measurement has been conducted.

**Speaker emphasis:** Present these as evaluation boundaries and next work—not
as hidden failures or as evidence that the features are already validated.

---

## Slide 15 — R: Predicted outcomes and evaluation plan

### Predicted outcomes (hypotheses, not measured results)

- Patients should be able to share relevant records without relying solely on
  paper copies or uncontrolled file transfer.
- Resource- and time-limited consent should reduce unnecessary access compared
  with broad, indefinite grants.
- A structured laboratory workflow should make request and result states more
  traceable across participating roles.
- FHIR mappings and synchronization should reduce bespoke integration work
  when connecting compatible systems.
- Off-chain documents plus selected integrity/provenance events should support
  auditability without placing clinical file contents on a ledger.
- A stateless API, PostgreSQL, bounded queries, and asynchronous outbox workers
  provide a path to scale, subject to deployment testing.

### Evaluation measures to collect

| Evaluation question | Measure |
|---|---|
| Does access control block prohibited access? | Allowed/denied cases by role, patient, organization, scope, expiry, and revocation |
| Does FHIR exchange work? | Resource create/read/update, validation, reference correctness, and sync recovery |
| Is the workflow reliable? | Completion rate, transition errors, retries, and duplicate/idempotency behavior |
| Is the system responsive under load? | Throughput, p50/p95/p99 latency, error rate, CPU/memory, at stated concurrency |
| What does Fabric add or cost? | Matched ledger-off/on runs; submit latency and commit-confirmation latency |
| Is the interface usable? | Task completion, errors, time-on-task, and participant feedback in an approved study |

Run all tests on isolated infrastructure with synthetic data. Publish the
revision, configuration, hardware, workload, and method with each result.

---

## Slide 16 — Conclusion and next steps

### Conclusion

HealthHarbor demonstrates a practical prototype direction for combining
patient-controlled consent, healthcare registry workflows, clinical
coordination, FHIR-aligned data exchange, and auditable provenance. Its central
design principle is that **interoperability must be paired with explicit,
server-enforced authorization**.

### Prioritized next steps

1. Complete a repeatable live HAPI R4 workflow test, including validation,
   references, retry, and reconciliation.
2. Verify Keycloak login/session lifecycle and role mapping in an isolated
   realm.
3. Deploy an isolated Fabric test network and independently confirm transaction
   commits and payload privacy.
4. Expand browser acceptance to cover mobile layouts, keyboard-only use,
   screen readers, accessibility preferences, and all major workflows.
5. Test PostgreSQL migrations, concurrency, backup/restore, and readiness using
   a disposable deployment.
6. Conduct controlled ZAP and k6 evaluations; report metrics, not estimates.
7. Plan usability and clinical workflow research with appropriate institutional
   review before involving real users or patient data.

**Closing statement:** The prototype establishes a testable foundation. Its
next research contribution should be rigorous interoperability, security, and
performance evidence.

---

## Slide 17 — References

1. Agbo, C. C., Mahmoud, Q. H., & Eklund, J. M. (2019). “Blockchain Technology
   in Healthcare: A Systematic Review.” *Healthcare*, 7(2), 56.
   <https://doi.org/10.3390/healthcare7020056>
2. Marien, S. et al. (2017). “Electronic tools to support medication
   reconciliation: a systematic review.” *Journal of the American Medical
   Informatics Association*, 24(1), 227–240.
   <https://doi.org/10.1093/jamia/ocw068>
3. HL7 International. *FHIR Release 4 (v4.0.1): Overview*.
   <https://hl7.org/fhir/R4/overview.html>
4. HL7 International. *FHIR Release 4: Consent Resource*.
   <https://hl7.org/fhir/R4/consent.html>
5. Hyperledger Foundation. *Hyperledger Fabric: Introduction*.
   <https://hyperledger-fabric.readthedocs.io/en/latest/whatis.html>

### Project evidence sources

- `abstract.md` — project motivation and initial research framing.
- `prompt.md` — product vision, requirements, and implementation direction.
- `README.md` — current workflow, configuration, and implementation
  boundaries.
- `RESEARCH_EVALUATION.md` — objective-to-evidence mapping and remaining
  external validation.
- `TESTING_REPORT.md`, `PROJECT_STATUS.md`, and `IMPLEMENTATION_STATUS.md` —
  test history, results, and verification limits.

---

## Optional short oral summary (30–45 seconds)

HealthHarbor is a research prototype for patient-controlled healthcare
information exchange. The problem is that records and workflows are divided
among providers, laboratories, and hospitals, while access needs to remain
private and accountable. The project extends an existing React and FastAPI
application with a provider and organization registry, scoped and expiring
consent, protected clinical files, laboratory workflows, FHIR resource
mappings, audit records, and optional Keycloak and Hyperledger Fabric
integrations. Synthetic end-to-end workflows and backend tests demonstrate
important local behavior. Live integrations, current-stack performance,
production security, and clinical benefit remain to be tested, so those are
the main next steps rather than claimed results.
