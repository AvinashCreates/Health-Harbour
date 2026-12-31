import os
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import models
from database import get_db
from deps import get_current_user
from services.fhir_server import FHIRIntegrationError, check_r4_server
from services.registry import require_verified_provider


router = APIRouter(prefix="/api/v1/operations", tags=["operations"])
OPEN_WORKFLOW_STATUSES = (
    "REQUESTED",
    "ACCEPTED",
    "ASSIGNED",
    "SPECIMEN_REGISTERED",
    "PROCESSING",
    "RESULTS_SUBMITTED",
)
FHIR_SYNC_STATUSES = ("PENDING", "SYNCED", "FAILED", "PERMANENT_FAILED")


def _organization_scope(db: Session, current_user: models.User) -> tuple[set[str] | None, set[str] | None]:
    if current_user.role == "admin":
        return None, None

    organization_ids = {
        row[0] for row in db.query(models.OrganizationRoleAssignment.organization_id).join(
            models.HealthcareOrganization,
            models.HealthcareOrganization.id == models.OrganizationRoleAssignment.organization_id,
        ).filter(
            models.OrganizationRoleAssignment.user_id == current_user.id,
            models.OrganizationRoleAssignment.revoked_at.is_(None),
            models.HealthcareOrganization.status == "APPROVED",
        ).all()
    }
    provider_ids: set[str] = set()
    if current_user.role == "doctor":
        provider = require_verified_provider(db, current_user)
        provider_rows = db.query(models.OrganizationAffiliation.organization_id).filter(
            models.OrganizationAffiliation.provider_id == provider.id,
            models.OrganizationAffiliation.status == "ACTIVE",
            or_(
                models.OrganizationAffiliation.effective_from.is_(None),
                models.OrganizationAffiliation.effective_from <= datetime.utcnow(),
            ),
            or_(
                models.OrganizationAffiliation.effective_until.is_(None),
                models.OrganizationAffiliation.effective_until > datetime.utcnow(),
            ),
        ).join(
            models.HealthcareOrganization,
            models.HealthcareOrganization.id == models.OrganizationAffiliation.organization_id,
        ).filter(
            models.HealthcareOrganization.status == "APPROVED",
        ).all()
        organization_ids.update(row[0] for row in provider_rows)
        provider_ids.add(provider.id)
    elif current_user.role in {"lab", "lab_supervisor"}:
        organization_ids.update(
            row[0] for row in db.query(models.HealthcareOrganization.id).filter(
                models.HealthcareOrganization.legacy_user_id == current_user.id,
                models.HealthcareOrganization.status == "APPROVED",
            ).all()
        )
    if not organization_ids:
        raise HTTPException(status_code=403, detail="No participating organization is available for operations reporting")
    return organization_ids, provider_ids


def _related_sync_ids(
    db: Session,
    organization_ids: set[str],
    provider_ids: set[str],
    workflows: list[models.LaboratoryWorkflow],
) -> set[str]:
    related = set()
    related.update(workflow.service_request_id for workflow in workflows)
    related.update(
        value for workflow in workflows
        for value in (workflow.specimen_fhir_id, workflow.report_fhir_id)
        if value
    )
    organization_rows = db.query(models.HealthcareOrganization).filter(
        models.HealthcareOrganization.id.in_(organization_ids),
    ).all()
    related.update(
        value for organization in organization_rows
        for value in (organization.id, organization.fhir_resource_id)
        if value
    )
    provider_rows = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.id.in_(provider_ids),
    ).all() if provider_ids else []
    related.update(
        value for provider in provider_rows
        for value in (provider.id, provider.fhir_resource_id)
        if value
    )
    prescription_ids = db.query(models.Prescription.id).filter(
        models.Prescription.organization_id.in_(organization_ids),
    ).all()
    related.update(row[0] for row in prescription_ids)
    return related


def _service_health(db: Session) -> dict:
    try:
        db.execute(text("SELECT 1"))
        database_state = "healthy"
    except SQLAlchemyError:
        database_state = "unhealthy"

    fhir_mode = os.getenv("FHIR_MODE", "local").strip().lower()
    if fhir_mode == "hapi":
        try:
            check_r4_server()
            fhir_state = "healthy"
        except FHIRIntegrationError:
            fhir_state = "degraded"
    else:
        fhir_state = "local"

    encryption_required = os.getenv("DOCUMENT_ENCRYPTION_REQUIRED", "false").strip().lower() == "true"
    encryption_state = (
        "configured" if os.getenv("DOCUMENT_ENCRYPTION_KEY", "").strip() else "misconfigured"
    ) if encryption_required else "not_required"
    return {
        "database": database_state,
        "fhir": fhir_state,
        "encryption": encryption_state,
        "fabric": "enabled" if os.getenv("FABRIC_ENABLED", "false").strip().lower() == "true" else "disabled",
    }


@router.get("/dashboard")
def operations_dashboard(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if current_user.role not in {"admin", "doctor", "lab", "lab_supervisor"}:
        raise HTTPException(status_code=403, detail="Operations reporting is not available for this role")

    organization_ids, own_provider_ids = _organization_scope(db, current_user)
    workflows_query = db.query(models.LaboratoryWorkflow)
    related_provider_ids = set(own_provider_ids or ())
    if organization_ids is not None:
        organization_rows = db.query(models.HealthcareOrganization).filter(
            models.HealthcareOrganization.id.in_(organization_ids),
        ).all()
        laboratory_ids = {row.legacy_user_id for row in organization_rows if row.legacy_user_id}
        now = datetime.utcnow()
        related_provider_ids.update(
            row[0] for row in db.query(models.OrganizationAffiliation.provider_id).filter(
                models.OrganizationAffiliation.organization_id.in_(organization_ids),
                models.OrganizationAffiliation.status == "ACTIVE",
                or_(
                    models.OrganizationAffiliation.effective_from.is_(None),
                    models.OrganizationAffiliation.effective_from <= now,
                ),
                or_(
                    models.OrganizationAffiliation.effective_until.is_(None),
                    models.OrganizationAffiliation.effective_until > now,
                ),
            ).all()
        )
        provider_accounts = {
            row[0] for row in db.query(models.HealthcareProvider.account_id).filter(
                models.HealthcareProvider.id.in_(related_provider_ids),
            ).all()
        } if related_provider_ids else set()
        filters = []
        if laboratory_ids:
            filters.append(models.LaboratoryWorkflow.laboratory_id.in_(laboratory_ids))
        if provider_accounts:
            filters.append(models.LaboratoryWorkflow.physician_id.in_(provider_accounts))
        workflows_query = workflows_query.filter(or_(*filters)) if filters else workflows_query.filter(False)
    workflows = workflows_query.all()
    workflow_counts = {status: 0 for status in (
        "REQUESTED", "ACCEPTED", "ASSIGNED", "SPECIMEN_REGISTERED",
        "PROCESSING", "RESULTS_SUBMITTED", "FINALIZED", "PHYSICIAN_REVIEWED",
    )}
    for status, count in workflows_query.with_entities(
        models.LaboratoryWorkflow.status,
        func.count(models.LaboratoryWorkflow.id),
    ).group_by(models.LaboratoryWorkflow.status).all():
        workflow_counts[status] = count
    now = datetime.utcnow()
    stuck_before = now - timedelta(hours=24)
    stuck_rows = [
        workflow for workflow in workflows
        if workflow.status in OPEN_WORKFLOW_STATUSES and workflow.updated_at < stuck_before
    ]

    sync_query = db.query(models.FHIRSyncOutbox)
    if organization_ids is not None:
        related_ids = _related_sync_ids(db, organization_ids, related_provider_ids, workflows)
        sync_query = sync_query.filter(
            models.FHIRSyncOutbox.resource_id.in_(related_ids),
        ) if related_ids else sync_query.filter(False)
    sync_counts = {status: 0 for status in FHIR_SYNC_STATUSES}
    for status, count in sync_query.with_entities(
        models.FHIRSyncOutbox.status,
        func.count(models.FHIRSyncOutbox.id),
    ).group_by(models.FHIRSyncOutbox.status).all():
        sync_counts[status] = count
    failure_categories = {}
    for category, count in sync_query.filter(
        models.FHIRSyncOutbox.status.in_(("FAILED", "PERMANENT_FAILED")),
    ).with_entities(
        models.FHIRSyncOutbox.last_error_category,
        func.count(models.FHIRSyncOutbox.id),
    ).group_by(models.FHIRSyncOutbox.last_error_category).all():
        failure_categories[category or "uncategorized"] = count
    recent_failures = sync_query.filter(
        models.FHIRSyncOutbox.status.in_(("FAILED", "PERMANENT_FAILED")),
    ).order_by(models.FHIRSyncOutbox.updated_at.desc()).limit(20).all()

    return {
        "scope": "platform" if organization_ids is None else "participating_organizations",
        "organization_count": None if organization_ids is None else len(organization_ids),
        "observed_at": datetime.utcnow(),
        "workflow_counts": workflow_counts,
        "stuck_workflow_count": len(stuck_rows),
        "stuck_workflows": [{
            "workflow_id": workflow.id,
            "status": workflow.status,
            "age_hours": round((now - workflow.updated_at).total_seconds() / 3600, 1),
        } for workflow in stuck_rows[:20]],
        "stuck_threshold_hours": 24,
        "fhir_sync_counts": sync_counts,
        "fhir_failure_categories": failure_categories,
        "recent_fhir_failures": [{
            "resource_type": event.resource_type,
            "status": event.status,
            "attempt_count": event.attempt_count,
            "error_category": event.last_error_category,
            "updated_at": event.updated_at,
        } for event in recent_failures],
        "service_health": _service_health(db),
    }
