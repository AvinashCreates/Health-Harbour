from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from deps import require_roles
from services import audit_logger, fhir_builder
from services.consent_access import has_active_consent
from services.fhir_sync import queue_fhir_resource
from services.notifications import notify_user
from services.registry import provider_has_active_affiliation, require_verified_provider

router = APIRouter(prefix="/api/v1/referrals", tags=["patient referrals"])


def _referral_out(db: Session, referral: models.ReferralRequest) -> dict:
    patient = db.query(models.User).filter(models.User.id == referral.patient_id).first()
    source = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.id == referral.source_provider_id,
    ).first()
    target = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.id == referral.target_provider_id,
    ).first()
    source_org = db.query(models.HealthcareOrganization).filter(
        models.HealthcareOrganization.id == referral.source_organization_id,
    ).first()
    target_org = db.query(models.HealthcareOrganization).filter(
        models.HealthcareOrganization.id == referral.target_organization_id,
    ).first()
    return {
        "id": referral.id,
        "patient_id": referral.patient_id,
        "patient_name": patient.full_name if patient else "Patient",
        "source_provider_id": referral.source_provider_id,
        "source_provider_name": source.professional_name if source else "Provider",
        "source_organization_id": referral.source_organization_id,
        "source_organization_name": source_org.display_name if source_org else "Organization",
        "target_provider_id": referral.target_provider_id,
        "target_provider_name": target.professional_name if target else "Provider",
        "target_organization_id": referral.target_organization_id,
        "target_organization_name": target_org.display_name if target_org else "Organization",
        "reason": referral.reason,
        "resource_types": referral.resource_types or [],
        "duration_days": referral.duration_days,
        "status": referral.status,
        "consent_id": referral.consent_id,
        "response_reason": referral.response_reason,
        "requested_at": referral.requested_at,
        "responded_at": referral.responded_at,
    }


def _active_target(db: Session, provider_id: str, organization_id: str):
    provider = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.id == provider_id,
        models.HealthcareProvider.status == "VERIFIED",
    ).first()
    organization = db.query(models.HealthcareOrganization).filter(
        models.HealthcareOrganization.id == organization_id,
        models.HealthcareOrganization.status == "APPROVED",
    ).first()
    if provider is None or organization is None or not provider_has_active_affiliation(db, provider_id, organization_id):
        raise HTTPException(status_code=422, detail="The referred provider must be verified and actively affiliated with an approved organization")
    return provider, organization


@router.post("", response_model=schemas.ReferralOut, status_code=201)
def create_referral(
    payload: schemas.ReferralCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("doctor")),
):
    source_provider = require_verified_provider(db, current_user, payload.source_organization_id)
    patient = db.query(models.User).filter(
        models.User.id == payload.patient_id,
        models.User.role == "patient",
    ).first()
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    if not has_active_consent(db, patient.id, current_user.id, "Patient"):
        raise HTTPException(status_code=403, detail="Active patient consent is required to create a referral")
    target_provider, target_organization = _active_target(
        db, payload.target_provider_id, payload.target_organization_id,
    )
    if target_provider.id == source_provider.id:
        raise HTTPException(status_code=422, detail="Choose a different provider for the referral")

    source_affiliation = db.query(models.OrganizationAffiliation).filter(
        models.OrganizationAffiliation.provider_id == source_provider.id,
        models.OrganizationAffiliation.organization_id == payload.source_organization_id,
        models.OrganizationAffiliation.status == "ACTIVE",
        models.OrganizationAffiliation.effective_from.is_(None)
        | (models.OrganizationAffiliation.effective_from <= datetime.utcnow()),
        models.OrganizationAffiliation.effective_until.is_(None)
        | (models.OrganizationAffiliation.effective_until > datetime.utcnow()),
    ).first()
    if source_affiliation is None:
        raise HTTPException(status_code=403, detail="An active source organization affiliation is required")

    referral = models.ReferralRequest(
        patient_id=patient.id,
        source_provider_id=source_provider.id,
        source_organization_id=source_affiliation.organization_id,
        target_provider_id=target_provider.id,
        target_organization_id=target_organization.id,
        reason=payload.reason,
        resource_types=payload.resource_types,
        duration_days=payload.duration_days,
        status="REQUESTED",
    )
    db.add(referral)
    db.flush()
    notify_user(
        db, patient.id, f"referral:{referral.id}:requested", "REFERRAL_REQUEST",
        "A provider recommended a care referral",
        f"{source_provider.professional_name} recommended a referral to {target_provider.professional_name}. Review the requested record access before approving.",
        "referrals",
    )
    audit_logger.log_event(db, current_user.id, "REFERRAL_REQUESTED", {
        "patient_id": patient.id,
        "referral_id": referral.id,
        "target_provider_id": target_provider.id,
        "target_organization_id": target_organization.id,
    })
    return _referral_out(db, referral)


@router.get("/me/patient", response_model=list[schemas.ReferralOut])
def patient_referrals(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    rows = db.query(models.ReferralRequest).filter(
        models.ReferralRequest.patient_id == current_user.id,
    ).order_by(models.ReferralRequest.requested_at.desc()).offset(offset).limit(limit).all()
    return [_referral_out(db, row) for row in rows]


@router.get("/me/provider", response_model=list[schemas.ReferralOut])
def provider_referrals(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("doctor")),
):
    provider = require_verified_provider(db, current_user)
    rows = db.query(models.ReferralRequest).filter(
        models.ReferralRequest.source_provider_id == provider.id,
    ).order_by(models.ReferralRequest.requested_at.desc()).offset(offset).limit(limit).all()
    return [_referral_out(db, row) for row in rows]


@router.post("/{referral_id}/decision", response_model=schemas.ReferralOut)
def decide_referral(
    referral_id: str,
    payload: schemas.ReferralDecision,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    referral = db.query(models.ReferralRequest).filter(
        models.ReferralRequest.id == referral_id,
        models.ReferralRequest.patient_id == current_user.id,
    ).with_for_update().first()
    if referral is None:
        raise HTTPException(status_code=404, detail="Referral not found")
    if referral.status != "REQUESTED":
        raise HTTPException(status_code=409, detail="This referral has already been answered")

    referral.responded_at = datetime.utcnow()
    referral.response_reason = payload.response_reason
    if payload.decision == "APPROVED":
        target, organization = _active_target(
            db, referral.target_provider_id, referral.target_organization_id,
        )
        target_user = db.query(models.User).filter(
            models.User.id == target.account_id,
            models.User.role == "doctor",
        ).first()
        if target_user is None:
            raise HTTPException(status_code=409, detail="The referred provider account is unavailable")
        consent = models.Consent(
            patient_id=current_user.id,
            grantee_id=target_user.id,
            organization_id=organization.id,
            resource_types=referral.resource_types,
            purpose="TREATMENT",
            granted_at=referral.responded_at,
            expires_at=referral.responded_at + timedelta(days=referral.duration_days),
        )
        db.add(consent)
        db.flush()
        fhir_consent = fhir_builder.build_consent(
            consent.id,
            current_user.fhir_resource_id or current_user.id,
            target_user.fhir_resource_id or target_user.id,
            consent.resource_types,
            consent.granted_at,
            consent.expires_at,
            organization_ref=organization.fhir_resource_id or organization.id,
            purpose=consent.purpose,
        )
        queue_fhir_resource(db, "Consent", consent.id, fhir_consent)
        referral.consent_id = consent.id
        referral.status = "APPROVED"
    else:
        referral.status = "REJECTED"

    audit_logger.log_event(db, current_user.id, f"REFERRAL_{referral.status}", {
        "patient_id": current_user.id,
        "referral_id": referral.id,
        "consent_id": referral.consent_id,
        "target_provider_id": referral.target_provider_id,
    })
    return _referral_out(db, referral)


@router.get("/me/provider/received", response_model=list[schemas.ReferralOut])
def received_provider_referrals(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("doctor")),
):
    provider = require_verified_provider(db, current_user)
    rows = db.query(models.ReferralRequest).filter(
        models.ReferralRequest.target_provider_id == provider.id,
        models.ReferralRequest.status == "APPROVED",
    ).order_by(models.ReferralRequest.responded_at.desc()).offset(offset).limit(limit).all()
    return [_referral_out(db, row) for row in rows]
