import json
from datetime import date, datetime, time, timedelta
from html import escape
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from deps import require_roles
from services import audit_logger, fhir_builder
from services.consent_access import consent_is_active
from services.notifications import create_expiry_reminders, notify_user

router = APIRouter(prefix="/api/v1/patient", tags=["patient experience"])


def _date(value: datetime | None) -> str:
    return value.isoformat() if value else ""


def _timeline_event(event_type: str, created_at: datetime, title: str, details: str, status: str | None = None) -> dict:
    return {
        "event_type": event_type,
        "occurred_at": _date(created_at),
        "title": title,
        "details": details,
        "status": status,
    }


@router.get("/timeline")
def patient_timeline(
    event_type: str | None = Query(default=None, min_length=1, max_length=32),
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="Start date must not be after end date")

    events = []
    resources = db.query(models.FHIRResource).filter(
        models.FHIRResource.owner_id == current_user.id,
        models.FHIRResource.resource_type.in_(("ServiceRequest", "Specimen", "Observation", "DiagnosticReport")),
    ).all()
    for resource in resources:
        payload = resource.resource_data or {}
        if resource.resource_type == "ServiceRequest":
            workflow = db.query(models.LaboratoryWorkflow).filter(
                models.LaboratoryWorkflow.service_request_id == resource.id,
            ).first()
            title = payload.get("code", {}).get("text") or "Laboratory order"
            events.append(_timeline_event(
                "LAB_ORDER", resource.created_at, title,
                "Laboratory request created.",
                workflow.status if workflow else payload.get("status"),
            ))
        elif resource.resource_type == "DiagnosticReport":
            events.append(_timeline_event(
                "REPORT", resource.updated_at or resource.created_at,
                payload.get("code", {}).get("text") or "Diagnostic report",
                payload.get("conclusion") or "A diagnostic report is available.",
                payload.get("status"),
            ))
        elif resource.resource_type == "Observation":
            value = payload.get("valueQuantity", {})
            result = " ".join(str(part) for part in (value.get("value"), value.get("unit")) if part)
            events.append(_timeline_event(
                "OBSERVATION", resource.created_at,
                payload.get("code", {}).get("text") or "Test observation",
                result or "A laboratory observation was recorded.",
                payload.get("status"),
            ))
        elif resource.resource_type == "Specimen":
            events.append(_timeline_event(
                "SPECIMEN", resource.created_at,
                payload.get("type", {}).get("text") or "Specimen registered",
                "A specimen was registered for a laboratory order.",
                payload.get("status"),
            ))

    for prescription in db.query(models.Prescription).filter(
        models.Prescription.patient_id == current_user.id,
    ).all():
        events.append(_timeline_event(
            "PRESCRIPTION", prescription.updated_at or prescription.created_at,
            prescription.medication_name,
            " · ".join(part for part in (prescription.dosage, prescription.frequency, prescription.duration) if part),
            prescription.status,
        ))

    for review in db.query(models.PhysicianClinicalReview).filter(
        models.PhysicianClinicalReview.patient_id == current_user.id,
    ).all():
        provider = db.query(models.HealthcareProvider).filter(
            models.HealthcareProvider.id == review.provider_id,
        ).first()
        events.append(_timeline_event(
            "CARE_REVIEW", review.reviewed_at or review.created_at,
            "Clinical review",
            f"{provider.professional_name if provider else 'A care provider'}: {review.clinical_note or 'review recorded'}",
            review.status,
        ))

    for referral in db.query(models.ReferralRequest).filter(
        models.ReferralRequest.patient_id == current_user.id,
    ).all():
        target = db.query(models.HealthcareProvider).filter(
            models.HealthcareProvider.id == referral.target_provider_id,
        ).first()
        events.append(_timeline_event(
            "REFERRAL", referral.responded_at or referral.requested_at,
            "Care referral",
            f"Referral to {target.professional_name if target else 'another provider'}: {referral.reason}",
            referral.status,
        ))

    for connection in db.query(models.CareConnection).filter(
        models.CareConnection.patient_id == current_user.id,
    ).all():
        provider = db.query(models.HealthcareProvider).filter(
            models.HealthcareProvider.id == connection.provider_id,
        ).first()
        events.append(_timeline_event(
            "CARE_CONNECTION", connection.responded_at or connection.initiated_at,
            "Care connection",
            f"{provider.professional_name if provider else 'Provider'} · {connection.reason}",
            connection.status,
        ))

    for file_record in db.query(models.ClinicalFile).filter(
        models.ClinicalFile.patient_id == current_user.id,
        models.ClinicalFile.deleted_at.is_(None),
    ).all():
        events.append(_timeline_event(
            "DOCUMENT", file_record.created_at, file_record.filename,
            f"{file_record.category.replace('-', ' ').title()} added to your record.",
            file_record.processing_status,
        ))

    if event_type:
        events = [event for event in events if event["event_type"] == event_type.upper()]
    if start_date:
        start = datetime.combine(start_date, time.min)
        events = [event for event in events if datetime.fromisoformat(event["occurred_at"]) >= start]
    if end_date:
        end = datetime.combine(end_date + timedelta(days=1), time.min)
        events = [event for event in events if datetime.fromisoformat(event["occurred_at"]) < end]

    events.sort(key=lambda event: event["occurred_at"], reverse=True)
    return events[:limit]


def _patient_export_resources(db: Session, patient: models.User) -> list[dict]:
    resources = db.query(models.FHIRResource).filter(
        models.FHIRResource.owner_id == patient.id,
    ).order_by(models.FHIRResource.created_at.asc()).all()
    result = [dict(resource.resource_data) for resource in resources]
    seen = {(item.get("resourceType"), item.get("id")) for item in result}
    prescription_ids = {
        row[0] for row in db.query(models.Prescription.id).filter(
            models.Prescription.patient_id == patient.id,
        ).all()
    }

    queued = db.query(models.FHIRSyncOutbox).filter(
        models.FHIRSyncOutbox.resource_type == "MedicationRequest",
        models.FHIRSyncOutbox.status != "PERMANENT_FAILED",
        models.FHIRSyncOutbox.resource_id.in_(prescription_ids),
    ).all() if prescription_ids else []
    for event in queued:
        payload = dict(event.resource_payload)
        if (
            payload.get("resourceType") == "MedicationRequest"
            and payload.get("id") == event.resource_id
            and event.resource_id in prescription_ids
        ):
            key = (payload.get("resourceType"), payload.get("id"))
            if key not in seen:
                result.append(payload)
                seen.add(key)

    for consent in db.query(models.Consent).filter(models.Consent.patient_id == patient.id).all():
        doctor = db.query(models.User).filter(models.User.id == consent.grantee_id).first()
        if doctor is None:
            continue
        resource = fhir_builder.build_consent(
            consent.id,
            patient.fhir_resource_id or patient.id,
            doctor.fhir_resource_id or doctor.id,
            consent.resource_types,
            consent.granted_at,
            consent.expires_at,
            organization_ref=consent.organization_id,
            active=consent_is_active(db, consent),
            purpose=consent.purpose,
        )
        key = (resource["resourceType"], resource["id"])
        if key not in seen:
            result.append(resource)
            seen.add(key)
    return result


@router.get("/me/export/fhir")
def export_patient_fhir(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    resources = _patient_export_resources(db, current_user)
    patient_resource = db.query(models.FHIRResource).filter(
        models.FHIRResource.resource_type == "Patient",
        models.FHIRResource.owner_id == current_user.id,
    ).first()
    patient_payload = dict(patient_resource.resource_data) if patient_resource else fhir_builder.build_patient(current_user)
    if not any(item.get("resourceType") == "Patient" for item in resources):
        resources.insert(0, patient_payload)
    bundle = {
        "resourceType": "Bundle",
        "type": "collection",
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "entry": [
            {"fullUrl": f"urn:uuid:{resource.get('id')}", "resource": resource}
            for resource in resources
        ],
    }
    audit_logger.log_event(db, current_user.id, "PATIENT_DATA_EXPORTED", {
        "format": "FHIR",
        "resource_count": len(resources),
    })
    return Response(
        content=json.dumps(bundle, ensure_ascii=False, default=str),
        media_type="application/fhir+json",
        headers={"Content-Disposition": 'attachment; filename="healthharbor-records.fhir.json"'},
    )


@router.get("/me/export/pdf")
def export_patient_pdf(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    timeline = patient_timeline(
        event_type=None, start_date=None, end_date=None, limit=200,
        db=db, current_user=current_user,
    )
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=letter, rightMargin=0.65 * inch, leftMargin=0.65 * inch,
        topMargin=0.65 * inch, bottomMargin=0.65 * inch,
        title="HealthHarbor Patient Record Summary",
        author="HealthHarbor",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("ReportTitle", parent=styles["Title"], alignment=TA_CENTER, textColor=colors.HexColor("#285575"))
    body = [
        Paragraph("HealthHarbor Patient Record Summary", title_style),
        Spacer(1, 8),
        Paragraph(f"Prepared for {escape(current_user.full_name)} on {datetime.utcnow():%Y-%m-%d %H:%M} UTC", styles["Normal"]),
        Paragraph("This export is a record summary, not medical advice. Confirm clinical details with your healthcare provider.", styles["Italic"]),
        Spacer(1, 14),
    ]
    rows = [["Date", "Category", "Record", "Status"]]
    for event in timeline:
        when = datetime.fromisoformat(event["occurred_at"]).strftime("%Y-%m-%d %H:%M")
        rows.append([
            when,
            escape(event["event_type"].replace("_", " ").title()),
            Paragraph(escape(f"{event['title']} — {event['details']}"), styles["BodyText"]),
            escape(event.get("status") or "—"),
        ])
    if len(rows) == 1:
        body.append(Paragraph("No timeline records are available yet.", styles["Normal"]))
    else:
        table = Table(rows, repeatRows=1, colWidths=[1.0 * inch, 1.0 * inch, 4.1 * inch, .9 * inch])
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8f1f7")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#285575")),
            ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#dfe7ec")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        body.append(table)
    document.build(body)
    audit_logger.log_event(db, current_user.id, "PATIENT_DATA_EXPORTED", {
        "format": "PDF",
        "record_count": len(timeline),
    })
    return Response(
        content=buffer.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="healthharbor-record-summary.pdf"'},
    )


@router.get("/notifications")
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    create_expiry_reminders(db, current_user.id)
    query = db.query(models.PatientNotification).filter(
        models.PatientNotification.user_id == current_user.id,
    )
    if unread_only:
        query = query.filter(models.PatientNotification.read_at.is_(None))
    notifications = query.order_by(
        models.PatientNotification.created_at.desc(),
    ).limit(limit).all()
    db.commit()
    unread_count = db.query(models.PatientNotification).filter(
        models.PatientNotification.user_id == current_user.id,
        models.PatientNotification.read_at.is_(None),
    ).count()
    return {
        "unread_count": unread_count,
        "notifications": [schemas.NotificationOut.model_validate(item).model_dump(mode="json") for item in notifications],
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("patient")),
):
    notification = db.query(models.PatientNotification).filter(
        models.PatientNotification.id == notification_id,
        models.PatientNotification.user_id == current_user.id,
    ).first()
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if notification.read_at is None:
        notification.read_at = datetime.utcnow()
        db.commit()
    return schemas.NotificationOut.model_validate(notification)
