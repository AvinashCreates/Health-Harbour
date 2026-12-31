import hashlib
import io
import secrets
from datetime import datetime, timedelta

import qrcode
from fastapi import APIRouter, Depends, HTTPException, status
from qrcode.image.svg import SvgPathImage
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from deps import get_current_user
from services import audit_logger
from services.registry import provider_is_eligible

router = APIRouter(prefix="/api/v1/identity-qr", tags=["identity QR"])
QR_LIFETIME = timedelta(minutes=10)


def _organization_profile(db: Session, user: models.User) -> list[dict[str, str]]:
    if user.role in {"lab", "lab_supervisor"}:
        organizations = db.query(models.HealthcareOrganization).filter(
            models.HealthcareOrganization.legacy_user_id == user.id,
            models.HealthcareOrganization.status == "APPROVED",
        ).all()
    elif user.role == "lab_technician":
        organizations = db.query(models.HealthcareOrganization).join(
            models.LaboratoryMembership,
            models.LaboratoryMembership.laboratory_id == models.HealthcareOrganization.legacy_user_id,
        ).filter(
            models.LaboratoryMembership.technician_id == user.id,
            models.HealthcareOrganization.status == "APPROVED",
        ).all()
    else:
        organizations = []

    return [{"id": organization.id, "name": organization.display_name} for organization in organizations]


def _identity_profile(db: Session, user: models.User) -> dict | None:
    profile = {
        "id": user.id,
        "full_name": user.full_name,
        "role": user.role,
        "provider_id": None,
        "specialization": None,
        "organizations": [],
    }
    if user.role == "patient":
        return profile
    if user.role == "doctor":
        provider = db.query(models.HealthcareProvider).filter(
            models.HealthcareProvider.account_id == user.id,
            models.HealthcareProvider.status == "VERIFIED",
        ).first()
        if provider is None or not provider_is_eligible(db, user.id):
            return None
        profile["full_name"] = provider.professional_name
        now = datetime.utcnow()
        rows = db.query(
            models.OrganizationAffiliation,
            models.HealthcareOrganization,
        ).join(
            models.HealthcareOrganization,
            models.HealthcareOrganization.id == models.OrganizationAffiliation.organization_id,
        ).filter(
            models.OrganizationAffiliation.provider_id == provider.id,
            models.OrganizationAffiliation.status == "ACTIVE",
            models.HealthcareOrganization.status == "APPROVED",
            (models.OrganizationAffiliation.effective_from.is_(None))
            | (models.OrganizationAffiliation.effective_from <= now),
            (models.OrganizationAffiliation.effective_until.is_(None))
            | (models.OrganizationAffiliation.effective_until > now),
        ).all()
        profile["provider_id"] = provider.id
        profile["specialization"] = provider.specialization
        profile["organizations"] = [
            {"id": organization.id, "name": organization.display_name}
            for _, organization in rows
        ]
        return profile
    if user.role in {"lab", "lab_supervisor", "lab_technician"}:
        profile["organizations"] = _organization_profile(db, user)
        return profile if profile["organizations"] else None
    return None


def _qr_svg(token: str) -> str:
    code = qrcode.QRCode(box_size=8, border=4)
    code.add_data(token)
    code.make(fit=True)
    image = code.make_image(image_factory=SvgPathImage)
    buffer = io.BytesIO()
    image.save(buffer)
    return buffer.getvalue().decode("utf-8")


@router.post(
    "",
    response_model=schemas.IdentityQRCodeOut,
    status_code=status.HTTP_201_CREATED,
)
def create_identity_qr(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if _identity_profile(db, current_user) is None:
        raise HTTPException(
            status_code=403,
            detail="An active patient, verified provider, or approved laboratory membership is required",
        )

    now = datetime.utcnow()
    db.query(models.IdentityQRCode).filter(
        models.IdentityQRCode.user_id == current_user.id,
        models.IdentityQRCode.revoked_at.is_(None),
        models.IdentityQRCode.expires_at > now,
    ).update(
        {models.IdentityQRCode.revoked_at: now},
        synchronize_session=False,
    )

    token = secrets.token_urlsafe(32)
    code = models.IdentityQRCode(
        user_id=current_user.id,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        created_at=now,
        expires_at=now + QR_LIFETIME,
    )
    svg = _qr_svg(token)
    db.add(code)
    db.commit()
    db.refresh(code)
    audit_logger.log_event(db, current_user.id, "IDENTITY_QR_CREATED", {
        "qr_code_id": code.id,
        "expires_at": code.expires_at.isoformat(),
    })
    return {
        "id": code.id,
        "token": token,
        "qr_svg": svg,
        "expires_at": code.expires_at,
    }


@router.delete("/{qr_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_identity_qr(
    qr_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    code = db.query(models.IdentityQRCode).filter(
        models.IdentityQRCode.id == qr_id,
        models.IdentityQRCode.user_id == current_user.id,
        models.IdentityQRCode.revoked_at.is_(None),
    ).with_for_update().first()
    if code is None:
        raise HTTPException(status_code=404, detail="Identity QR code not found")
    code.revoked_at = datetime.utcnow()
    db.commit()
    audit_logger.log_event(db, current_user.id, "IDENTITY_QR_REVOKED", {
        "qr_code_id": code.id,
    })


@router.post("/resolve", response_model=schemas.IdentityQRResolvedOut)
def resolve_identity_qr(
    payload: schemas.IdentityQRResolve,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    token_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
    code = db.query(models.IdentityQRCode).filter(
        models.IdentityQRCode.token_hash == token_hash,
        models.IdentityQRCode.revoked_at.is_(None),
        models.IdentityQRCode.expires_at > datetime.utcnow(),
    ).first()
    if code is None:
        raise HTTPException(status_code=404, detail="Identity QR code is invalid, expired, or revoked")
    target = db.query(models.User).filter(models.User.id == code.user_id).first()
    profile = _identity_profile(db, target) if target else None
    if profile is None:
        raise HTTPException(status_code=404, detail="Identity QR profile is no longer available")

    audit_logger.log_event(db, current_user.id, "IDENTITY_QR_RESOLVED", {
        "qr_code_id": code.id,
        "target_role": profile["role"],
    })
    return {**profile, "expires_at": code.expires_at}
