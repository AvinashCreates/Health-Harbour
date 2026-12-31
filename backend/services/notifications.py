from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models


def notify_user(
    db: Session,
    user_id: str,
    event_key: str,
    event_type: str,
    title: str,
    message: str,
    target_section: str = "overview",
) -> models.PatientNotification:
    existing = db.query(models.PatientNotification).filter(
        models.PatientNotification.user_id == user_id,
        models.PatientNotification.event_key == event_key,
    ).first()
    if existing:
        return existing

    notification = models.PatientNotification(
        user_id=user_id,
        event_key=event_key,
        event_type=event_type,
        title=title,
        message=message,
        target_section=target_section,
    )
    try:
        with db.begin_nested():
            db.add(notification)
            db.flush()
    except IntegrityError:
        existing = db.query(models.PatientNotification).filter(
            models.PatientNotification.user_id == user_id,
            models.PatientNotification.event_key == event_key,
        ).first()
        if existing is None:
            raise
        return existing
    return notification


def notify_for_audit_event(
    db: Session,
    actor_id: str | None,
    event_type: str,
    payload: dict,
    event_key: str,
) -> None:
    patient_id = payload.get("patient_id")
    if not isinstance(patient_id, str):
        if event_type == "LAB_WORKFLOW_TRANSITION":
            workflow = db.query(models.LaboratoryWorkflow).filter(
                models.LaboratoryWorkflow.id == payload.get("workflow_id"),
            ).first()
            patient_id = workflow.patient_id if workflow else None
    if not isinstance(patient_id, str):
        return

    actor = db.query(models.User).filter(models.User.id == actor_id).first() if actor_id else None
    actor_name = actor.full_name if actor else "A care team member"
    if event_type in {"DATA_ACCESSED", "MEDICATION_HISTORY_ACCESSED"} and actor_id != patient_id:
        resource_type = str(payload.get("resource_type") or "health record")
        purpose = str(payload.get("purpose") or "treatment")
        notify_user(
            db, patient_id, f"{event_key}:access", "RECORD_ACCESSED",
            "Your health record was accessed",
            f"{actor_name} accessed {resource_type} for {purpose}.",
            "timeline",
        )
    elif event_type == "DIAGNOSTIC_REPORT_FINALIZED":
        notify_user(
            db, patient_id, f"{event_key}:report", "REPORT_AVAILABLE",
            "A diagnostic report is ready",
            f"{actor_name} finalized a report. Open your timeline to review it.",
            "timeline",
        )
    elif event_type == "LAB_WORKFLOW_TRANSITION":
        status = str(payload.get("to_status") or "updated").replace("_", " ").lower()
        notify_user(
            db, patient_id, f"{event_key}:lab", "LAB_STATUS_CHANGED",
            "Your laboratory order was updated",
            f"{actor_name} moved a laboratory order to {status}.",
            "timeline",
        )
    elif event_type in {"RECORD_ACCESS_REQUESTED", "CROSS_HOSPITAL_EXCHANGE_REQUESTED"}:
        request_label = "hospital record request" if event_type == "CROSS_HOSPITAL_EXCHANGE_REQUESTED" else "record-access request"
        notify_user(
            db, patient_id, f"{event_key}:request", "ACCESS_REQUEST",
            "A record-access request needs your review",
            f"{actor_name} submitted a {request_label}. Review it before access is granted.",
            "sharing",
        )


def create_expiry_reminders(db: Session, user_id: str) -> None:
    now = datetime.utcnow()
    expiring = db.query(models.Consent).filter(
        models.Consent.patient_id == user_id,
        models.Consent.revoked_at.is_(None),
        models.Consent.expires_at > now,
        models.Consent.expires_at <= now + timedelta(days=7),
    ).all()
    for consent in expiring:
        notify_user(
            db, user_id, f"consent-expiring:{consent.id}", "CONSENT_EXPIRING",
            "A sharing permission expires soon",
            f"One of your provider permissions expires on {consent.expires_at:%b %d, %Y}. Review it in Sharing & access.",
            "sharing",
        )
