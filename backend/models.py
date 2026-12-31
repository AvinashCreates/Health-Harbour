import uuid
from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, text
from database import Base


def gen_uuid():
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=gen_uuid)
    full_name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)
    role = Column(String, nullable=False, index=True)  # patient | doctor | lab | admin
    identity_subject = Column(String, unique=True, nullable=True, index=True)
    fhir_resource_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class FHIRResource(Base):
    """Generic store for FHIR resources (Patient, Practitioner, ServiceRequest,
    Specimen, Observation, DiagnosticReport). resource_data holds the actual
    FHIR R4 JSON; the other columns are indexes/ownership metadata used for
    access control and are not themselves part of the FHIR resource."""
    __tablename__ = "fhir_resources"
    id = Column(String, primary_key=True, default=gen_uuid)
    resource_type = Column(String, nullable=False, index=True)
    fhir_id = Column(String, nullable=False, index=True)
    resource_data = Column(JSON, nullable=False)
    owner_id = Column(String, ForeignKey("users.id"), nullable=True)  # the patient this resource is about
    created_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ClinicalFile(Base):
    __tablename__ = "clinical_files"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="ck_clinical_file_size_positive"),
        CheckConstraint("size_bytes <= 10485760", name="ck_clinical_file_size_limit"),
        CheckConstraint(
            "processing_status IN ('RECEIVED', 'QUARANTINED', 'SCANNING', 'CLEAN', 'REJECTED', 'SCAN_FAILED')",
            name="ck_clinical_file_processing_status",
        ),
        CheckConstraint(
            "scan_status IN ('NOT_REQUIRED', 'CLEAN', 'MALICIOUS', 'UNSUPPORTED', 'UNAVAILABLE', 'TIMEOUT')",
            name="ck_clinical_file_scan_status",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    uploaded_by_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    service_request_id = Column(String, ForeignKey("fhir_resources.id"), nullable=True, index=True)
    filename = Column(String, nullable=False)
    storage_key = Column(String, nullable=False, unique=True)
    media_type = Column(String, nullable=False)
    category = Column(String, nullable=False, default="clinical-record")
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String, nullable=False)
    source_organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=True, index=True)
    custodian_organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=True, index=True)
    processing_status = Column(String(24), nullable=False, default="CLEAN", server_default=text("'CLEAN'"), index=True)
    scan_status = Column(String(24), nullable=False, default="NOT_REQUIRED", server_default=text("'NOT_REQUIRED'"), index=True)
    scan_detail = Column(String(500), nullable=True)
    encryption_version = Column(String(16), nullable=True)
    encryption_key_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    deleted_at = Column(DateTime, nullable=True)


class Consent(Base):
    __tablename__ = "consents"
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False)
    grantee_id = Column(String, ForeignKey("users.id"), nullable=False)
    organization_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    resource_types = Column(JSON, nullable=False)  # list[str]
    purpose = Column(String, nullable=False, default="TREATMENT", server_default=text("'TREATMENT'"))
    granted_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "practitioner_id", name="uq_org_practitioner"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    organization_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    practitioner_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class LaboratoryWorkflow(Base):
    __tablename__ = "laboratory_workflows"
    __table_args__ = (
        CheckConstraint(
            "status IN ('REQUESTED', 'ACCEPTED', 'ASSIGNED', 'SPECIMEN_REGISTERED', "
            "'PROCESSING', 'RESULTS_SUBMITTED', 'FINALIZED', 'PHYSICIAN_REVIEWED')",
            name="ck_laboratory_workflow_status",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    service_request_id = Column(String, ForeignKey("fhir_resources.id"), nullable=False, unique=True, index=True)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    physician_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    laboratory_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    technician_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    reviewer_id = Column(String, ForeignKey("users.id"), nullable=True)
    specimen_fhir_id = Column(String, nullable=True)
    report_fhir_id = Column(String, nullable=True)
    status = Column(String, nullable=False, default="REQUESTED", index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class WorkflowTransition(Base):
    __tablename__ = "workflow_transitions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    workflow_id = Column(String, ForeignKey("laboratory_workflows.id"), nullable=False, index=True)
    actor_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    from_status = Column(String, nullable=False)
    to_status = Column(String, nullable=False)
    note = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class LaboratoryMembership(Base):
    __tablename__ = "laboratory_memberships"
    __table_args__ = (
        UniqueConstraint("laboratory_id", "technician_id", name="uq_laboratory_technician"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    laboratory_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    technician_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint("actor_id", "idempotency_key", name="uq_actor_idempotency_key"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    actor_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    idempotency_key = Column(String, nullable=False)
    request_fingerprint = Column(String, nullable=False)
    service_request_id = Column(String, ForeignKey("fhir_resources.id"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class LoginRateLimit(Base):
    __tablename__ = "login_rate_limits"
    key_hash = Column(String, primary_key=True)
    failure_count = Column(Integer, nullable=False)
    window_started_at = Column(DateTime, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class IdentityQRCode(Base):
    __tablename__ = "identity_qr_codes"
    id = Column(String, primary_key=True, default=gen_uuid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)
    revoked_at = Column(DateTime, nullable=True)


class LedgerOutbox(Base):
    __tablename__ = "ledger_outbox"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'COMMITTED', 'FAILED')",
            name="ck_ledger_outbox_status",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    event_type = Column(String, nullable=False, index=True)
    event_payload = Column(JSON, nullable=False)
    payload_hash = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="PENDING", index=True)
    transaction_id = Column(String, nullable=True, index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    last_error = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    committed_at = Column(DateTime, nullable=True)


class FHIRSyncOutbox(Base):
    __tablename__ = "fhir_sync_outbox"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'SYNCED', 'FAILED', 'PERMANENT_FAILED')",
            name="ck_fhir_sync_status",
        ),
        UniqueConstraint("resource_type", "resource_id", name="uq_fhir_sync_resource"),
        Index("ix_fhir_sync_status_next_attempt", "status", "next_attempt_at"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    resource_type = Column(String(64), nullable=False, index=True)
    resource_id = Column(String, nullable=False, index=True)
    resource_payload = Column(JSON, nullable=False)
    payload_hash = Column(String(64), nullable=False, index=True)
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    last_error = Column(String(500), nullable=True)
    last_error_category = Column(String(64), nullable=True)
    last_synced_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)


class AuditLog(Base):
    """Append-only, hash-chained event log. Each row's curr_hash commits to
    the previous row's hash plus this row's content, so altering any past
    row breaks the chain from that point forward -- the tamper-evidence
    property real blockchains provide, demonstrated here without a
    multi-peer distributed ledger. See services/audit_logger.py."""
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True, autoincrement=True)
    actor_id = Column(String, ForeignKey("users.id"), nullable=True)
    event_type = Column(String, nullable=False)
    event_payload = Column(JSON, nullable=False)
    prev_hash = Column(String, nullable=False)
    curr_hash = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class HealthcareOrganization(Base):
    __tablename__ = "healthcare_organizations"
    __table_args__ = (
        Index("ix_healthcare_organization_location", "latitude", "longitude"),
        CheckConstraint(
            "organization_type IN ('HOSPITAL', 'CLINIC', 'DIAGNOSTIC_LABORATORY', 'OTHER')",
            name="ck_healthcare_organization_type",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'UNDER_REVIEW', 'APPROVED', 'REJECTED', 'SUSPENDED')",
            name="ck_healthcare_organization_status",
        ),
        UniqueConstraint(
            "registration_authority",
            "registration_identifier",
            name="uq_healthcare_organization_registration",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    legacy_user_id = Column(String, ForeignKey("users.id"), nullable=True, unique=True)
    legal_name = Column(String(200), nullable=False)
    display_name = Column(String(160), nullable=False)
    organization_type = Column(String(32), nullable=False)
    registration_authority = Column(String(160), nullable=True)
    registration_identifier = Column(String(160), nullable=True)
    address = Column(JSON, nullable=False, default=dict)
    description = Column(String(1200), nullable=True)
    website = Column(String(300), nullable=True)
    services = Column(JSON, nullable=False, default=list)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    contact_email = Column(String(254), nullable=True)
    contact_phone = Column(String(40), nullable=True)
    administrative_contact_name = Column(String(120), nullable=False)
    administrative_contact_email = Column(String(254), nullable=False)
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    fhir_resource_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    reviewed_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    decision_reason = Column(String(1000), nullable=True)


class OrganizationApplication(Base):
    __tablename__ = "organization_applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'UNDER_REVIEW', 'APPROVED', 'REJECTED')",
            name="ck_organization_application_status",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    applicant_user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    submitted_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    reviewed_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    decision_reason = Column(String(1000), nullable=True)
    evidence_references = Column(JSON, nullable=False, default=list)


class OrganizationReviewDecision(Base):
    __tablename__ = "organization_review_decisions"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('UNDER_REVIEW', 'APPROVED', 'REJECTED', 'SUSPENDED', 'REINSTATED')",
            name="ck_organization_review_decision",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    application_id = Column(String, ForeignKey("organization_applications.id"), nullable=True, index=True)
    reviewer_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    decision = Column(String(24), nullable=False)
    reason = Column(String(1000), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class HealthcareProvider(Base):
    __tablename__ = "healthcare_providers"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'UNDER_REVIEW', 'VERIFIED', 'REJECTED', 'SUSPENDED')",
            name="ck_healthcare_provider_status",
        ),
        UniqueConstraint(
            "registration_authority",
            "registration_number",
            name="uq_healthcare_provider_registration",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    account_id = Column(String, ForeignKey("users.id"), nullable=False, unique=True, index=True)
    professional_name = Column(String(160), nullable=False)
    registration_authority = Column(String(160), nullable=True)
    registration_number = Column(String(120), nullable=True)
    qualifications = Column(JSON, nullable=False, default=list)
    specialization = Column(String(120), nullable=True)
    languages_spoken = Column(JSON, nullable=False, default=list)
    services = Column(JSON, nullable=False, default=list)
    availability = Column(JSON, nullable=False, default=list)
    public_profile = Column(String(1000), nullable=True)
    public_contact_email = Column(String(254), nullable=True)
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    fhir_resource_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    reviewed_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    decision_reason = Column(String(1000), nullable=True)


class ProviderApplication(Base):
    __tablename__ = "provider_applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'UNDER_REVIEW', 'VERIFIED', 'REJECTED')",
            name="ck_provider_application_status",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    applicant_user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    submitted_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    reviewed_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    decision_reason = Column(String(1000), nullable=True)
    evidence_references = Column(JSON, nullable=False, default=list)


class ProviderVerification(Base):
    __tablename__ = "provider_verifications"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('UNDER_REVIEW', 'VERIFIED', 'REJECTED', 'SUSPENDED', 'REINSTATED')",
            name="ck_provider_verification_decision",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    application_id = Column(String, ForeignKey("provider_applications.id"), nullable=True, index=True)
    reviewer_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    decision = Column(String(24), nullable=False)
    method = Column(String(40), nullable=False, default="MANUAL_REVIEW")
    source = Column(String(200), nullable=True)
    reason = Column(String(1000), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class OrganizationAffiliation(Base):
    __tablename__ = "organization_affiliations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('INVITED', 'PENDING', 'ACTIVE', 'REJECTED', 'SUSPENDED', 'ENDED')",
            name="ck_organization_affiliation_status",
        ),
        Index(
            "ix_org_affiliation_org_provider_status",
            "organization_id",
            "provider_id",
            "status",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    account_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    organization_role = Column(String(40), nullable=False, default="PROVIDER")
    status = Column(String(24), nullable=False, default="INVITED", index=True)
    invited_by_id = Column(String, ForeignKey("users.id"), nullable=False)
    invitation_message = Column(String(500), nullable=True)
    decision_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    decision_reason = Column(String(1000), nullable=True)
    invited_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    accepted_at = Column(DateTime, nullable=True)
    effective_from = Column(DateTime, nullable=True)
    effective_until = Column(DateTime, nullable=True)
    decided_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class OrganizationRoleAssignment(Base):
    __tablename__ = "organization_role_assignments"
    __table_args__ = (
        CheckConstraint(
            "role IN ('ORGANIZATION_ADMIN', 'ORGANIZATION_STAFF')",
            name="ck_organization_role_assignment_role",
        ),
        Index(
            "ix_org_role_assignment_scope",
            "organization_id",
            "user_id",
            "role",
            "revoked_at",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String(32), nullable=False)
    granted_by_id = Column(String, ForeignKey("users.id"), nullable=False)
    granted_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    revoked_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    revoked_at = Column(DateTime, nullable=True)


class OrganizationAffiliationEvent(Base):
    __tablename__ = "organization_affiliation_events"
    __table_args__ = (
        CheckConstraint(
            "to_status IN ('INVITED', 'PENDING', 'ACTIVE', 'REJECTED', 'SUSPENDED', 'ENDED')",
            name="ck_organization_affiliation_event_status",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    affiliation_id = Column(String, ForeignKey("organization_affiliations.id"), nullable=False, index=True)
    actor_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    from_status = Column(String(24), nullable=True)
    to_status = Column(String(24), nullable=False)
    reason = Column(String(1000), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class CrossHospitalExchangeRequest(Base):
    __tablename__ = "cross_hospital_exchange_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('REQUESTED', 'APPROVED', 'REJECTED', 'REVOKED', 'EXPIRED')",
            name="ck_cross_hospital_exchange_status",
        ),
        Index("ix_cross_exchange_patient_status", "patient_id", "status"),
        Index("ix_cross_exchange_requesting_org_status", "requesting_organization_id", "status"),
        Index("ix_cross_exchange_source_org_status", "source_organization_id", "status"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    requesting_organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    requesting_provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    source_organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    resource_types = Column(JSON, nullable=False, default=list)
    purpose = Column(String(24), nullable=False, default="TREATMENT")
    requested_duration_days = Column(Integer, nullable=False)
    reason = Column(String(1000), nullable=False)
    status = Column(String(24), nullable=False, default="REQUESTED", index=True)
    consent_id = Column(String, ForeignKey("consents.id"), nullable=True, index=True)
    response_reason = Column(String(1000), nullable=True)
    requested_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    responded_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)


class CrossOrganizationDocumentImport(Base):
    __tablename__ = "cross_org_document_imports"
    __table_args__ = (
        CheckConstraint("status IN ('PENDING', 'IMPORTED', 'FAILED')", name="ck_cross_org_document_import_status"),
        UniqueConstraint("exchange_request_id", "source_document_id", name="uq_exchange_document_import"),
        Index("ix_cross_doc_import_receiving_org", "receiving_organization_id", "status"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    exchange_request_id = Column(String, ForeignKey("cross_hospital_exchange_requests.id"), nullable=False, index=True)
    source_document_id = Column(String, ForeignKey("clinical_files.id"), nullable=False, index=True)
    source_organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    receiving_organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    importing_provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    consent_id = Column(String, ForeignKey("consents.id"), nullable=False, index=True)
    checksum = Column(String(64), nullable=False)
    integrity_verified = Column(Boolean, nullable=False, default=False)
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    failure_reason = Column(String(500), nullable=True)
    imported_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class CareConnection(Base):
    __tablename__ = "care_connections"
    __table_args__ = (
        CheckConstraint(
            "status IN ('INITIATED', 'ACCEPTED', 'DECLINED', 'CLOSED')",
            name="ck_care_connection_status",
        ),
        UniqueConstraint(
            "patient_id", "provider_id", "organization_id",
            name="uq_care_connection_patient_provider_org",
        ),
        Index("ix_care_connection_patient_status", "patient_id", "status"),
        Index("ix_care_connection_provider_status", "provider_id", "status"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    status = Column(String(24), nullable=False, default="INITIATED", index=True)
    reason = Column(String(1000), nullable=False)
    provider_response = Column(String(1000), nullable=True)
    initiated_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    responded_at = Column(DateTime, nullable=True)
    closed_at = Column(DateTime, nullable=True)


class Prescription(Base):
    __tablename__ = "prescriptions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'CANCELLED', 'COMPLETED', 'STOPPED')",
            name="ck_prescription_status",
        ),
        Index("ix_prescription_patient_status", "patient_id", "status"),
        Index("ix_prescription_provider_status", "provider_id", "status"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    medication_name = Column(String(200), nullable=False)
    dosage = Column(String(120), nullable=False)
    route = Column(String(80), nullable=True)
    frequency = Column(String(120), nullable=False)
    duration = Column(String(120), nullable=True)
    quantity = Column(String(120), nullable=True)
    instructions = Column(String(1000), nullable=True)
    status = Column(String(24), nullable=False, default="DRAFT", index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class PrescriptionHistory(Base):
    __tablename__ = "prescription_history"
    __table_args__ = (
        CheckConstraint(
            "to_status IN ('DRAFT', 'ACTIVE', 'CANCELLED', 'COMPLETED', 'STOPPED')",
            name="ck_prescription_history_status",
        ),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    prescription_id = Column(String, ForeignKey("prescriptions.id"), nullable=False, index=True)
    actor_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    from_status = Column(String(24), nullable=True)
    to_status = Column(String(24), nullable=False)
    reason = Column(String(1000), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class LaboratoryReportAmendment(Base):
    __tablename__ = "laboratory_report_amendments"
    id = Column(String, primary_key=True, default=gen_uuid)
    report_id = Column(String, ForeignKey("fhir_resources.id"), nullable=False, index=True)
    actor_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    previous_conclusion = Column(String(2000), nullable=True)
    conclusion = Column(String(2000), nullable=False)
    reason = Column(String(1000), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class PhysicianClinicalReview(Base):
    __tablename__ = "physician_clinical_reviews"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'REVIEWED', 'FOLLOW_UP_REQUIRED')",
            name="ck_physician_clinical_review_status",
        ),
        Index("ix_clinical_review_patient_status", "patient_id", "status"),
        Index("ix_clinical_review_provider_status", "provider_id", "status"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    diagnostic_report_id = Column(String, ForeignKey("fhir_resources.id"), nullable=True, index=True)
    service_request_id = Column(String, ForeignKey("fhir_resources.id"), nullable=True, index=True)
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    clinical_note = Column(String(2000), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ProviderRecordRequest(Base):
    __tablename__ = "provider_record_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('REQUESTED', 'APPROVED', 'REJECTED', 'CANCELLED')",
            name="ck_provider_record_request_status",
        ),
        Index("ix_record_request_patient_status", "patient_id", "status"),
        Index("ix_record_request_provider_status", "provider_id", "status"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    resource_types = Column(JSON, nullable=False, default=list)
    purpose = Column(String(24), nullable=False, default="TREATMENT")
    requested_duration_days = Column(Integer, nullable=False)
    reason = Column(String(1000), nullable=False)
    status = Column(String(24), nullable=False, default="REQUESTED", index=True)
    response_reason = Column(String(1000), nullable=True)
    consent_id = Column(String, ForeignKey("consents.id"), nullable=True, index=True)
    requested_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    responded_at = Column(DateTime, nullable=True)


class PatientNotification(Base):
    __tablename__ = "patient_notifications"
    __table_args__ = (
        UniqueConstraint("user_id", "event_key", name="uq_patient_notification_event"),
        Index("ix_patient_notification_user_created", "user_id", "created_at"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    event_key = Column(String(255), nullable=False)
    event_type = Column(String(64), nullable=False)
    title = Column(String(160), nullable=False)
    message = Column(String(1000), nullable=False)
    target_section = Column(String(32), nullable=False, default="overview")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    read_at = Column(DateTime, nullable=True)


class ReferralRequest(Base):
    __tablename__ = "referral_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('REQUESTED', 'APPROVED', 'REJECTED', 'CANCELLED')",
            name="ck_referral_request_status",
        ),
        Index("ix_referral_patient_status", "patient_id", "status"),
        Index("ix_referral_source_status", "source_provider_id", "status"),
        Index("ix_referral_target_status", "target_provider_id", "status"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    source_provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    source_organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    target_provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    target_organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    reason = Column(String(1000), nullable=False)
    resource_types = Column(JSON, nullable=False, default=list)
    duration_days = Column(Integer, nullable=False)
    status = Column(String(24), nullable=False, default="REQUESTED", index=True)
    consent_id = Column(String, ForeignKey("consents.id"), nullable=True, index=True)
    response_reason = Column(String(1000), nullable=True)
    requested_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    responded_at = Column(DateTime, nullable=True)


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('REQUESTED', 'ACCEPTED', 'RESCHEDULE_REQUESTED', 'DECLINED', 'CANCELLED')",
            name="ck_appointment_status",
        ),
        Index("ix_appointment_provider_status_time", "provider_id", "status", "scheduled_at"),
        Index("ix_appointment_patient_status_time", "patient_id", "status", "scheduled_at"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    organization_id = Column(String, ForeignKey("healthcare_organizations.id"), nullable=False, index=True)
    scheduled_at = Column(DateTime, nullable=False)
    proposed_at = Column(DateTime, nullable=True)
    proposed_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    duration_minutes = Column(Integer, nullable=False, default=30)
    reason = Column(String(1000), nullable=False)
    status = Column(String(32), nullable=False, default="REQUESTED", index=True)
    response_reason = Column(String(1000), nullable=True)
    cancelled_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    cancellation_reason = Column(String(1000), nullable=True)
    requested_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    responded_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class MedicationReviewFlag(Base):
    __tablename__ = "medication_review_flags"
    __table_args__ = (
        CheckConstraint(
            "flag_type IN ('POSSIBLE_DUPLICATE', 'OUTDATED', 'OTHER')",
            name="ck_medication_review_flag_type",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'REVIEWED')",
            name="ck_medication_review_flag_status",
        ),
        Index("ix_medication_review_provider_status", "provider_id", "status"),
        Index("ix_medication_review_patient_created", "patient_id", "created_at"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    prescription_id = Column(String, ForeignKey("prescriptions.id"), nullable=False, index=True)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    flag_type = Column(String(32), nullable=False)
    patient_note = Column(String(1000), nullable=True)
    status = Column(String(16), nullable=False, default="OPEN", index=True)
    provider_response = Column(String(1000), nullable=True)
    reviewed_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    reviewed_at = Column(DateTime, nullable=True)


class RecordCorrectionRequest(Base):
    __tablename__ = "record_correction_requests"
    __table_args__ = (
        CheckConstraint(
            "record_type IN ('PRESCRIPTION', 'DIAGNOSTIC_REPORT')",
            name="ck_record_correction_type",
        ),
        CheckConstraint(
            "status IN ('REQUESTED', 'ACCEPTED', 'DECLINED')",
            name="ck_record_correction_status",
        ),
        Index("ix_correction_provider_status", "provider_id", "status"),
        Index("ix_correction_patient_created", "patient_id", "created_at"),
    )
    id = Column(String, primary_key=True, default=gen_uuid)
    patient_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    provider_id = Column(String, ForeignKey("healthcare_providers.id"), nullable=False, index=True)
    record_type = Column(String(32), nullable=False)
    record_id = Column(String, nullable=False, index=True)
    requested_correction = Column(String(2000), nullable=False)
    status = Column(String(16), nullable=False, default="REQUESTED", index=True)
    provider_response = Column(String(2000), nullable=True)
    reviewed_by_id = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    responded_at = Column(DateTime, nullable=True)
