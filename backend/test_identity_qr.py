import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import database
import models
from auth_utils import create_access_token
from main import app


class IdentityQRApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {
            "AUTH_PROVIDER": "local",
            "FHIR_MODE": "local",
            "FABRIC_ENABLED": "false",
            "FILE_STORAGE_PATH": str(Path(self.temp_dir.name) / "files"),
        })
        self.environment.start()
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        models.Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        with self.session_factory() as db:
            self.patient = self._user(db, "Synthetic Patient", "patient")
            self.scanner = self._user(db, "Synthetic Scanner", "patient")
            self.doctor = self._user(db, "Synthetic Doctor", "doctor")
            self.admin = self._user(db, "Synthetic Admin", "admin")
            self.organization = models.HealthcareOrganization(
                legal_name="Synthetic Health Organization",
                display_name="Synthetic Clinic",
                organization_type="CLINIC",
                address={"city": "Example City"},
                administrative_contact_name="Synthetic Admin",
                administrative_contact_email="admin@example.test",
                status="APPROVED",
            )
            db.add(self.organization)
            db.flush()
            self.provider = models.HealthcareProvider(
                account_id=self.doctor.id,
                professional_name="Dr Synthetic Doctor",
                registration_authority="Synthetic Council",
                registration_number="SYN-QR-100",
                qualifications=["Synthetic medical degree"],
                specialization="Family Medicine",
                status="VERIFIED",
            )
            db.add(self.provider)
            db.flush()
            db.add(models.OrganizationAffiliation(
                organization_id=self.organization.id,
                provider_id=self.provider.id,
                account_id=self.doctor.id,
                organization_role="PROVIDER",
                status="ACTIVE",
                invited_by_id=self.admin.id,
            ))
            db.commit()
            self.ids = {
                "patient": self.patient.id,
                "scanner": self.scanner.id,
                "doctor": self.doctor.id,
                "admin": self.admin.id,
                "organization": self.organization.id,
                "provider": self.provider.id,
            }

        def override_get_db():
            session = self.session_factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[database.get_db] = override_get_db
        self.client = TestClient(app)
        self.headers = {
            key: self._headers(user_id)
            for key, user_id in self.ids.items()
            if key in {"patient", "scanner", "doctor", "admin"}
        }

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(database.get_db, None)
        self.engine.dispose()
        self.environment.stop()
        self.temp_dir.cleanup()

    @staticmethod
    def _user(db, name, role):
        user = models.User(
            full_name=name,
            email=f"{name.lower().replace(' ', '.')}@example.test",
            hashed_password="unused",
            role=role,
        )
        db.add(user)
        db.flush()
        return user

    @staticmethod
    def _headers(user_id):
        token = create_access_token({"sub": user_id, "role": "ignored"})
        return {"Authorization": f"Bearer {token}"}

    def test_patient_qr_contains_only_opaque_token_and_resolves_minimal_identity(self):
        created = self.client.post("/api/v1/identity-qr", headers=self.headers["patient"])
        self.assertEqual(created.status_code, 201, created.text)
        qr = created.json()
        self.assertEqual(len(qr["token"]), 43)
        self.assertIn("<svg", qr["qr_svg"])
        self.assertNotIn(qr["token"], qr["qr_svg"])

        with self.session_factory() as db:
            stored = db.query(models.IdentityQRCode).filter(
                models.IdentityQRCode.id == qr["id"],
            ).one()
            self.assertNotEqual(stored.token_hash, qr["token"])
            self.assertEqual(len(stored.token_hash), 64)

        resolved = self.client.post(
            "/api/v1/identity-qr/resolve",
            headers=self.headers["scanner"],
            json={"token": qr["token"]},
        )
        self.assertEqual(resolved.status_code, 200, resolved.text)
        self.assertEqual(resolved.json()["id"], self.ids["patient"])
        self.assertEqual(resolved.json()["full_name"], "Synthetic Patient")
        self.assertEqual(resolved.json()["role"], "patient")
        self.assertNotIn("email", resolved.json())
        self.assertNotIn("fhir_resource_id", resolved.json())

    def test_provider_qr_resolves_verified_affiliation_without_granting_consent(self):
        created = self.client.post("/api/v1/identity-qr", headers=self.headers["doctor"])
        self.assertEqual(created.status_code, 201, created.text)
        resolved = self.client.post(
            "/api/v1/identity-qr/resolve",
            headers=self.headers["patient"],
            json={"token": created.json()["token"]},
        )
        self.assertEqual(resolved.status_code, 200, resolved.text)
        self.assertEqual(resolved.json()["role"], "doctor")
        self.assertEqual(resolved.json()["full_name"], "Dr Synthetic Doctor")
        self.assertEqual(resolved.json()["provider_id"], self.ids["provider"])
        self.assertEqual(resolved.json()["organizations"], [{
            "id": self.ids["organization"],
            "name": "Synthetic Clinic",
        }])
        with self.session_factory() as db:
            self.assertEqual(db.query(models.Consent).count(), 0)

    def test_qr_owner_can_revoke_and_other_users_cannot(self):
        created = self.client.post("/api/v1/identity-qr", headers=self.headers["patient"])
        qr = created.json()
        forbidden = self.client.delete(
            f"/api/v1/identity-qr/{qr['id']}",
            headers=self.headers["scanner"],
        )
        self.assertEqual(forbidden.status_code, 404)

        revoked = self.client.delete(
            f"/api/v1/identity-qr/{qr['id']}",
            headers=self.headers["patient"],
        )
        self.assertEqual(revoked.status_code, 204)
        unresolved = self.client.post(
            "/api/v1/identity-qr/resolve",
            headers=self.headers["scanner"],
            json={"token": qr["token"]},
        )
        self.assertEqual(unresolved.status_code, 404)

    def test_expired_qr_is_rejected_and_ineligible_staff_cannot_create_one(self):
        created = self.client.post("/api/v1/identity-qr", headers=self.headers["patient"])
        qr = created.json()
        with self.session_factory() as db:
            stored = db.query(models.IdentityQRCode).filter(
                models.IdentityQRCode.id == qr["id"],
            ).one()
            stored.expires_at = datetime.utcnow() - timedelta(seconds=1)
            db.commit()
        expired = self.client.post(
            "/api/v1/identity-qr/resolve",
            headers=self.headers["scanner"],
            json={"token": qr["token"]},
        )
        self.assertEqual(expired.status_code, 404)

        unverified_doctor = self._create_unverified_doctor()
        forbidden = self.client.post(
            "/api/v1/identity-qr",
            headers=self._headers(unverified_doctor),
        )
        self.assertEqual(forbidden.status_code, 403)

    def _create_unverified_doctor(self):
        with self.session_factory() as db:
            user = self._user(db, "Unverified Doctor", "doctor")
            db.commit()
            return user.id


if __name__ == "__main__":
    unittest.main()
