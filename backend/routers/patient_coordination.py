from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from deps import require_roles
from services import audit_logger
from services.consent_access import has_active_consent
from services.notifications import notify_user
from services.registry import provider_has_active_affiliation, require_verified_provider


appointments_router = APIRouter(prefix="/api/v1/appointments", tags=["appointment coordination"])
medication_router = APIRouter(prefix="/api/v1/medication-review", tags=["medication reconciliation"])
corrections_router = APIRouter(prefix="/api/v1/record-corrections", tags=["record correction requests"])


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _future_appointment(value: datetime) -> datetime:
    scheduled_at = _utc_naive(value)
    now = datetime.utcnow()
    if scheduled_at <= now:
        raise HTTPException(status_code=422, detail="Appointment time must be in the future")
    if scheduled_at > now + timedelta(days=365):
        raise HTTPException(status_code=422, detail="Appointment time must be within the next year")
    return scheduled_at


def _appointment_out(db: Session, appointment: models.Appointment) -> dict:
    patient = db.query(models.User).filter(models.User.id == appointment.patient_id).first()
    provider = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.id == appointment.provider_id,
    ).first()
    organization = db.query(models.HealthcareOrganization).filter(
        models.HealthcareOrganization.id == appointment.organization_id,
    ).first()
    return {
        "id": appointment.id,
        "patient_id": appointment.patient_id,
        "patient_name": patient.full_name if patient else "Patient",
        "provider_id": appointment.provider_id,
        "provider_name": provider.professional_name if provider else "Provider",
        "organization_id": appointment.organization_id,
        "organization_name": organization.display_name if organization else "Organization",
        "scheduled_at": appointment.scheduled_at,
        "proposed_at": appointment.proposed_at,
        "proposed_by_id": appointment.proposed_by_id,
        "duration_minutes": appointment.duration_minutes,
        "reason": appointment.reason,
        "status": appointment.status,
        "response_reason": appointment.response_reason,
        "cancellation_reason": appointment.cancellation_reason,
        "requested_at": appointment.requested_at,
        "responded_at": appointment.responded_at,
    }


def _appointment_provider(db: Session, appointment: models.Appointment, current_user: models.User):
    provider = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.id == appointment.provider_id,
        models.HealthcareProvider.account_id == current_user.id,
        models.HealthcareProvider.status == "VERIFIED",
    ).first()
    if provider is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    return provider


def _appointment_patient(db: Session, appointment: models.Appointment, current_user: models.User):
    if appointment.patient_id != current_user.id:
        raise HTTPException(status_code=404, detail="Appointment not found")


@appointments_router.post("", response_model=schemas.AppointmentOut, status_code=201)
def request_appointment(
    payload: schemas.AppointmentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    provider = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.id == payload.provider_id,
        models.HealthcareProvider.status == "VERIFIED",
    ).first()
    organization = db.query(models.HealthcareOrganization).filter(
        models.HealthcareOrganization.id == payload.organization_id,
        models.HealthcareOrganization.status == "APPROVED",
    ).first()
    if provider is None or organization is None or not provider_has_active_affiliation(
        db, payload.provider_id, payload.organization_id,
    ):
        raise HTTPException(status_code=422, detail="Choose a verified provider with an active organization affiliation")
    connection = db.query(models.CareConnection.id).filter(
        models.CareConnection.patient_id == current_user.id,
        models.CareConnection.provider_id == provider.id,
        models.CareConnection.organization_id == organization.id,
        models.CareConnection.status == "ACCEPTED",
    ).first()
    if connection is None:
        raise HTTPException(status_code=403, detail="An accepted care connection is required to request an appointment")

    appointment = models.Appointment(
        patient_id=current_user.id,
        provider_id=provider.id,
        organization_id=organization.id,
        scheduled_at=_future_appointment(payload.scheduled_at),
        duration_minutes=payload.duration_minutes,
        reason=payload.reason,
        status="REQUESTED",
    )
    db.add(appointment)
    db.flush()
    audit_logger.log_event(db, current_user.id, "APPOINTMENT_REQUESTED", {
        "appointment_id": appointment.id,
        "provider_id": provider.id,
        "organization_id": organization.id,
    })
    notify_user(
        db, provider.account_id, f"appointment:{appointment.id}:requested",
        "APPOINTMENT_REQUEST", "A patient requested an appointment",
        f"Review the appointment request for {appointment.scheduled_at:%Y-%m-%d %H:%M} UTC.",
        "appointments",
    )
    return _appointment_out(db, appointment)


@appointments_router.get("/me/patient", response_model=list[schemas.AppointmentOut])
def patient_appointments(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    rows = db.query(models.Appointment).filter(
        models.Appointment.patient_id == current_user.id,
    ).order_by(models.Appointment.scheduled_at.desc()).offset(offset).limit(limit).all()
    return [_appointment_out(db, item) for item in rows]


@appointments_router.get("/me/provider", response_model=list[schemas.AppointmentOut])
def provider_appointments(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("doctor")),
):
    provider = require_verified_provider(db, current_user)
    rows = db.query(models.Appointment).filter(
        models.Appointment.provider_id == provider.id,
    ).order_by(models.Appointment.scheduled_at.asc()).offset(offset).limit(limit).all()
    return [_appointment_out(db, item) for item in rows]


@appointments_router.post("/{appointment_id}/decision", response_model=schemas.AppointmentOut)
def decide_appointment(
    appointment_id: str,
    payload: schemas.AppointmentDecision,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("doctor")),
):
    appointment = db.query(models.Appointment).filter(
        models.Appointment.id == appointment_id,
    ).with_for_update().first()
    if appointment is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    _appointment_provider(db, appointment, current_user)
    if appointment.status != "REQUESTED":
        raise HTTPException(status_code=409, detail="This appointment request is no longer awaiting a response")
    appointment.status = payload.decision
    appointment.response_reason = payload.response_reason
    appointment.responded_at = datetime.utcnow()
    notify_user(
        db, appointment.patient_id, f"appointment:{appointment.id}:decision",
        "APPOINTMENT_UPDATE", "Your appointment request was updated",
        "Your provider accepted the requested appointment." if payload.decision == "ACCEPTED"
        else "Your provider declined the requested appointment.",
        "appointments",
    )
    audit_logger.log_event(db, current_user.id, f"APPOINTMENT_{payload.decision}", {
        "appointment_id": appointment.id,
        "patient_id": appointment.patient_id,
        "provider_id": appointment.provider_id,
    })
    return _appointment_out(db, appointment)


@appointments_router.post("/{appointment_id}/reschedule", response_model=schemas.AppointmentOut)
def propose_reschedule(
    appointment_id: str,
    payload: schemas.AppointmentReschedule,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient", "doctor")),
):
    appointment = db.query(models.Appointment).filter(
        models.Appointment.id == appointment_id,
    ).with_for_update().first()
    if appointment is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if current_user.role == "patient":
        _appointment_patient(db, appointment, current_user)
    else:
        _appointment_provider(db, appointment, current_user)
    if appointment.status != "ACCEPTED":
        raise HTTPException(status_code=409, detail="Only accepted appointments can be rescheduled")
    proposed_at = _future_appointment(payload.scheduled_at)
    if proposed_at == appointment.scheduled_at:
        raise HTTPException(status_code=422, detail="Choose a different appointment time")
    appointment.proposed_at = proposed_at
    appointment.proposed_by_id = current_user.id
    appointment.status = "RESCHEDULE_REQUESTED"
    appointment.updated_at = datetime.utcnow()
    recipient_id = appointment.patient_id if current_user.role == "doctor" else (
        db.query(models.HealthcareProvider.account_id).filter(
            models.HealthcareProvider.id == appointment.provider_id,
        ).scalar()
    )
    notify_user(
        db, recipient_id, f"appointment:{appointment.id}:reschedule:{proposed_at.isoformat()}",
        "APPOINTMENT_UPDATE", "A new appointment time was proposed",
        f"Review the proposed appointment time: {proposed_at:%Y-%m-%d %H:%M} UTC.",
        "appointments",
    )
    audit_logger.log_event(db, current_user.id, "APPOINTMENT_RESCHEDULE_REQUESTED", {
        "appointment_id": appointment.id,
        "patient_id": appointment.patient_id,
        "provider_id": appointment.provider_id,
    })
    return _appointment_out(db, appointment)


@appointments_router.post("/{appointment_id}/reschedule-decision", response_model=schemas.AppointmentOut)
def decide_reschedule(
    appointment_id: str,
    payload: schemas.AppointmentRescheduleDecision,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient", "doctor")),
):
    appointment = db.query(models.Appointment).filter(
        models.Appointment.id == appointment_id,
    ).with_for_update().first()
    if appointment is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if current_user.role == "patient":
        _appointment_patient(db, appointment, current_user)
    else:
        _appointment_provider(db, appointment, current_user)
    if appointment.status != "RESCHEDULE_REQUESTED" or appointment.proposed_by_id == current_user.id:
        raise HTTPException(status_code=409, detail="There is no reschedule proposal from the other participant")
    if payload.decision == "ACCEPTED":
        appointment.scheduled_at = appointment.proposed_at
    appointment.proposed_at = None
    appointment.proposed_by_id = None
    appointment.status = "ACCEPTED"
    appointment.response_reason = payload.response_reason
    appointment.responded_at = datetime.utcnow()
    appointment.updated_at = appointment.responded_at
    recipient_id = appointment.patient_id if current_user.role == "doctor" else (
        db.query(models.HealthcareProvider.account_id).filter(
            models.HealthcareProvider.id == appointment.provider_id,
        ).scalar()
    )
    notify_user(
        db, recipient_id, f"appointment:{appointment.id}:reschedule-decision:{appointment.responded_at.isoformat()}",
        "APPOINTMENT_UPDATE", "The appointment proposal was answered",
        "The proposed time was accepted." if payload.decision == "ACCEPTED"
        else "The proposed time was declined; the previously agreed time remains.",
        "appointments",
    )
    audit_logger.log_event(db, current_user.id, "APPOINTMENT_RESCHEDULE_DECIDED", {
        "appointment_id": appointment.id,
        "patient_id": appointment.patient_id,
        "provider_id": appointment.provider_id,
        "decision": payload.decision,
    })
    return _appointment_out(db, appointment)


@appointments_router.post("/{appointment_id}/cancel", response_model=schemas.AppointmentOut)
def cancel_appointment(
    appointment_id: str,
    payload: schemas.AppointmentCancellation,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient", "doctor")),
):
    appointment = db.query(models.Appointment).filter(
        models.Appointment.id == appointment_id,
    ).with_for_update().first()
    if appointment is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if current_user.role == "patient":
        _appointment_patient(db, appointment, current_user)
    else:
        _appointment_provider(db, appointment, current_user)
    if appointment.status not in {"REQUESTED", "ACCEPTED", "RESCHEDULE_REQUESTED"}:
        raise HTTPException(status_code=409, detail="This appointment can no longer be cancelled")
    appointment.status = "CANCELLED"
    appointment.cancelled_by_id = current_user.id
    appointment.cancellation_reason = payload.reason
    appointment.proposed_at = None
    appointment.proposed_by_id = None
    appointment.updated_at = datetime.utcnow()
    recipient_id = appointment.patient_id if current_user.role == "doctor" else (
        db.query(models.HealthcareProvider.account_id).filter(
            models.HealthcareProvider.id == appointment.provider_id,
        ).scalar()
    )
    actor_label = "provider" if current_user.role == "doctor" else "patient"
    notify_user(
        db, recipient_id, f"appointment:{appointment.id}:cancelled",
        "APPOINTMENT_UPDATE", "An appointment was cancelled",
        f"The {actor_label} cancelled the appointment. Contact the clinic if another time is needed.",
        "appointments",
    )
    audit_logger.log_event(db, current_user.id, "APPOINTMENT_CANCELLED", {
        "appointment_id": appointment.id,
        "patient_id": appointment.patient_id,
        "provider_id": appointment.provider_id,
    })
    return _appointment_out(db, appointment)


def _medication_flag_out(db: Session, flag: models.MedicationReviewFlag) -> dict:
    prescription = db.query(models.Prescription).filter(
        models.Prescription.id == flag.prescription_id,
    ).first()
    patient = db.query(models.User).filter(models.User.id == flag.patient_id).first()
    return {
        "id": flag.id,
        "prescription_id": flag.prescription_id,
        "patient_id": flag.patient_id,
        "patient_name": patient.full_name if patient else "Patient",
        "provider_id": flag.provider_id,
        "medication_name": prescription.medication_name if prescription else "Medication",
        "dosage": prescription.dosage if prescription else "",
        "status": flag.status,
        "flag_type": flag.flag_type,
        "patient_note": flag.patient_note,
        "provider_response": flag.provider_response,
        "created_at": flag.created_at,
        "reviewed_at": flag.reviewed_at,
    }


@medication_router.post(
    "/prescriptions/{prescription_id}/flags",
    response_model=schemas.MedicationReviewFlagOut,
    status_code=201,
)
def create_medication_review_flag(
    prescription_id: str,
    payload: schemas.MedicationReviewFlagCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    prescription = db.query(models.Prescription).filter(
        models.Prescription.id == prescription_id,
        models.Prescription.patient_id == current_user.id,
    ).first()
    if prescription is None:
        raise HTTPException(status_code=404, detail="Medication record not found")
    flag = models.MedicationReviewFlag(
        prescription_id=prescription.id,
        patient_id=current_user.id,
        provider_id=prescription.provider_id,
        flag_type=payload.flag_type,
        patient_note=payload.patient_note,
        status="OPEN",
    )
    db.add(flag)
    db.flush()
    audit_logger.log_event(db, current_user.id, "MEDICATION_REVIEW_REQUESTED", {
        "flag_id": flag.id,
        "patient_id": current_user.id,
        "provider_id": prescription.provider_id,
        "prescription_id": prescription.id,
        "flag_type": flag.flag_type,
    })
    provider_account_id = db.query(models.HealthcareProvider.account_id).filter(
        models.HealthcareProvider.id == prescription.provider_id,
    ).scalar()
    notify_user(
        db, provider_account_id, f"medication-review:{flag.id}:requested",
        "MEDICATION_REVIEW_REQUEST", "A patient asked about a medication entry",
        "Review the medication question in your medication reconciliation workspace.",
        "medications",
    )
    return _medication_flag_out(db, flag)


@medication_router.get("/me/patient", response_model=list[schemas.MedicationReviewFlagOut])
def patient_medication_flags(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    flags = db.query(models.MedicationReviewFlag).filter(
        models.MedicationReviewFlag.patient_id == current_user.id,
    ).order_by(models.MedicationReviewFlag.created_at.desc()).limit(limit).all()
    return [_medication_flag_out(db, flag) for flag in flags]


@medication_router.get("/me/provider", response_model=list[schemas.MedicationReviewFlagOut])
def provider_medication_flags(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("doctor")),
):
    provider = require_verified_provider(db, current_user)
    flags = db.query(models.MedicationReviewFlag).filter(
        models.MedicationReviewFlag.provider_id == provider.id,
        models.MedicationReviewFlag.status == "OPEN",
    ).order_by(models.MedicationReviewFlag.created_at.asc()).limit(limit).all()
    return [
        _medication_flag_out(db, flag) for flag in flags
        if has_active_consent(db, flag.patient_id, current_user.id, "MedicationRequest")
    ]


@medication_router.post("/{flag_id}/response", response_model=schemas.MedicationReviewFlagOut)
def respond_to_medication_flag(
    flag_id: str,
    payload: schemas.MedicationReviewResponse,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("doctor")),
):
    provider = require_verified_provider(db, current_user)
    flag = db.query(models.MedicationReviewFlag).filter(
        models.MedicationReviewFlag.id == flag_id,
        models.MedicationReviewFlag.provider_id == provider.id,
    ).with_for_update().first()
    if flag is None:
        raise HTTPException(status_code=404, detail="Medication review request not found")
    if flag.status != "OPEN":
        raise HTTPException(status_code=409, detail="This medication entry was already reviewed")
    if not has_active_consent(db, flag.patient_id, current_user.id, "MedicationRequest"):
        raise HTTPException(status_code=403, detail="Active medication-record consent is required to respond")
    flag.status = "REVIEWED"
    flag.provider_response = payload.response
    flag.reviewed_by_id = current_user.id
    flag.reviewed_at = datetime.utcnow()
    notify_user(
        db, flag.patient_id, f"medication-review:{flag.id}:reviewed",
        "MEDICATION_REVIEW_UPDATE", "A clinician reviewed your medication question",
        "Your clinician responded to the medication entry you flagged. Review the response in Medications.",
        "medications",
    )
    audit_logger.log_event(db, current_user.id, "MEDICATION_REVIEW_COMPLETED", {
        "flag_id": flag.id,
        "patient_id": flag.patient_id,
        "prescription_id": flag.prescription_id,
    })
    return _medication_flag_out(db, flag)


def _correction_out(db: Session, request: models.RecordCorrectionRequest) -> dict:
    patient = db.query(models.User).filter(models.User.id == request.patient_id).first()
    provider = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.id == request.provider_id,
    ).first()
    if request.record_type == "PRESCRIPTION":
        record = db.query(models.Prescription).filter(
            models.Prescription.id == request.record_id,
        ).first()
        title = record.medication_name if record else "Medication record"
    else:
        record = db.query(models.FHIRResource).filter(
            models.FHIRResource.resource_type == "DiagnosticReport",
            or_(
                models.FHIRResource.id == request.record_id,
                models.FHIRResource.fhir_id == request.record_id,
            ),
        ).first()
        payload = record.resource_data if record else {}
        title = payload.get("code", {}).get("text") or "Diagnostic report"
    return {
        "id": request.id,
        "patient_id": request.patient_id,
        "patient_name": patient.full_name if patient else "Patient",
        "provider_id": request.provider_id,
        "provider_name": provider.professional_name if provider else "Provider",
        "record_type": request.record_type,
        "record_id": request.record_id,
        "record_title": title,
        "requested_correction": request.requested_correction,
        "status": request.status,
        "provider_response": request.provider_response,
        "created_at": request.created_at,
        "responded_at": request.responded_at,
    }


def _correction_record(db: Session, patient_id: str, record_type: str, record_id: str):
    if record_type == "PRESCRIPTION":
        prescription = db.query(models.Prescription).filter(
            models.Prescription.id == record_id,
            models.Prescription.patient_id == patient_id,
        ).first()
        if prescription is None:
            raise HTTPException(status_code=404, detail="Medication record not found")
        return prescription, prescription.provider_id
    report = db.query(models.FHIRResource).filter(
        models.FHIRResource.resource_type == "DiagnosticReport",
        models.FHIRResource.owner_id == patient_id,
        or_(models.FHIRResource.id == record_id, models.FHIRResource.fhir_id == record_id),
    ).first()
    if report is None:
        raise HTTPException(status_code=404, detail="Diagnostic report not found")
    workflow = db.query(models.LaboratoryWorkflow).filter(
        models.LaboratoryWorkflow.report_fhir_id == report.fhir_id,
    ).first()
    account_id = workflow.physician_id if workflow else report.created_by
    provider = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.account_id == account_id,
    ).first() if account_id else None
    if provider is None:
        raise HTTPException(status_code=409, detail="No responsible provider is available to review this correction request")
    return report, provider.id


@corrections_router.post("", response_model=schemas.RecordCorrectionOut, status_code=201)
def create_record_correction(
    payload: schemas.RecordCorrectionCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    _, provider_id = _correction_record(
        db, current_user.id, payload.record_type, payload.record_id,
    )
    duplicate = db.query(models.RecordCorrectionRequest.id).filter(
        models.RecordCorrectionRequest.patient_id == current_user.id,
        models.RecordCorrectionRequest.record_type == payload.record_type,
        models.RecordCorrectionRequest.record_id == payload.record_id,
        models.RecordCorrectionRequest.status == "REQUESTED",
    ).first()
    if duplicate:
        raise HTTPException(status_code=409, detail="A correction request is already awaiting provider review")
    request = models.RecordCorrectionRequest(
        patient_id=current_user.id,
        provider_id=provider_id,
        record_type=payload.record_type,
        record_id=payload.record_id,
        requested_correction=payload.requested_correction,
        status="REQUESTED",
    )
    db.add(request)
    db.flush()
    audit_logger.log_event(db, current_user.id, "RECORD_CORRECTION_REQUESTED", {
        "correction_request_id": request.id,
        "patient_id": current_user.id,
        "provider_id": provider_id,
        "record_type": payload.record_type,
    })
    provider = db.query(models.HealthcareProvider).filter(
        models.HealthcareProvider.id == provider_id,
    ).first()
    if provider is not None:
        notify_user(
            db, provider.account_id, f"record-correction:{request.id}:requested",
            "CORRECTION_REQUEST", "A patient requested a record correction",
            "Review the patient's correction request without changing the original clinical record.",
            "corrections",
        )
    return _correction_out(db, request)


@corrections_router.get("/me/patient", response_model=list[schemas.RecordCorrectionOut])
def patient_record_corrections(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    rows = db.query(models.RecordCorrectionRequest).filter(
        models.RecordCorrectionRequest.patient_id == current_user.id,
    ).order_by(models.RecordCorrectionRequest.created_at.desc()).limit(limit).all()
    return [_correction_out(db, request) for request in rows]


@corrections_router.get("/me/provider", response_model=list[schemas.RecordCorrectionOut])
def provider_record_corrections(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("doctor")),
):
    provider = require_verified_provider(db, current_user)
    rows = db.query(models.RecordCorrectionRequest).filter(
        models.RecordCorrectionRequest.provider_id == provider.id,
        models.RecordCorrectionRequest.status == "REQUESTED",
    ).order_by(models.RecordCorrectionRequest.created_at.asc()).limit(limit).all()
    return [
        _correction_out(db, request) for request in rows
        if has_active_consent(
            db,
            request.patient_id,
            current_user.id,
            "MedicationRequest" if request.record_type == "PRESCRIPTION" else "DiagnosticReport",
        )
    ]


@corrections_router.post("/{request_id}/response", response_model=schemas.RecordCorrectionOut)
def respond_to_record_correction(
    request_id: str,
    payload: schemas.RecordCorrectionResponse,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("doctor")),
):
    provider = require_verified_provider(db, current_user)
    request = db.query(models.RecordCorrectionRequest).filter(
        models.RecordCorrectionRequest.id == request_id,
        models.RecordCorrectionRequest.provider_id == provider.id,
    ).with_for_update().first()
    if request is None:
        raise HTTPException(status_code=404, detail="Correction request not found")
    if request.status != "REQUESTED":
        raise HTTPException(status_code=409, detail="This correction request was already answered")
    resource_type = "MedicationRequest" if request.record_type == "PRESCRIPTION" else "DiagnosticReport"
    if not has_active_consent(db, request.patient_id, current_user.id, resource_type):
        raise HTTPException(status_code=403, detail=f"Patient consent for {resource_type} access is required")
    request.status = payload.decision
    request.provider_response = payload.response
    request.reviewed_by_id = current_user.id
    request.responded_at = datetime.utcnow()
    notify_user(
        db, request.patient_id, f"record-correction:{request.id}:responded",
        "CORRECTION_REQUEST_UPDATE", "A provider responded to your correction request",
        "Review the provider's response in Record corrections. The original record remains unchanged.",
        "corrections",
    )
    audit_logger.log_event(db, current_user.id, "RECORD_CORRECTION_RESPONDED", {
        "correction_request_id": request.id,
        "patient_id": request.patient_id,
        "record_type": request.record_type,
        "decision": payload.decision,
    })
    return _correction_out(db, request)
