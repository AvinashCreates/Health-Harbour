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
from services import audit_logger


class ClinicalWorkflowTests(unittest.TestCase):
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
            self.patient = self._user(db, "Synthetic Patient", "patient", "patient@example.com")
            self.doctor = self._user(db, "Synthetic Doctor", "doctor", "doctor@example.com")
            self.other_doctor = self._user(db, "Synthetic Other Doctor", "doctor", "other@example.com")
            self.lab = self._user(db, "Synthetic Lab", "lab", "lab@example.com")
            self.technician = self._user(db, "Synthetic Technician", "lab_technician", "tech@example.com")
            self.admin = self._user(db, "Synthetic Admin", "admin", "admin@example.com")
            organization = models.HealthcareOrganization(
                legal_name="Synthetic Hospital", display_name="Synthetic Hospital",
                organization_type="HOSPITAL", administrative_contact_name="Admin",
                administrative_contact_email="hospital@example.test", status="APPROVED",
                legacy_user_id=self.lab.id,
            )
            db.add(organization)
            db.flush()
            provider = models.HealthcareProvider(
                account_id=self.doctor.id,
                professional_name="Synthetic Doctor",
                registration_authority="Synthetic Council",
                registration_number="SYN-1",
                qualifications=["Synthetic MD"],
                status="VERIFIED",
            )
            db.add(provider)
            db.flush()
            db.add(models.OrganizationAffiliation(
                organization_id=organization.id,
                provider_id=provider.id,
                account_id=self.doctor.id,
                organization_role="PROVIDER",
                status="ACTIVE",
                invited_by_id=self.admin.id,
                effective_from=datetime.utcnow(),
            ))
            other_provider = models.HealthcareProvider(
                account_id=self.other_doctor.id,
                professional_name="Synthetic Other Doctor",
                registration_authority="Synthetic Council",
                registration_number="SYN-2",
                qualifications=["Synthetic MD"],
                status="VERIFIED",
            )
            db.add(other_provider)
            db.flush()
            db.add(models.OrganizationAffiliation(
                organization_id=organization.id,
                provider_id=other_provider.id,
                account_id=self.other_doctor.id,
                organization_role="PROVIDER",
                status="ACTIVE",
                invited_by_id=self.admin.id,
                effective_from=datetime.utcnow(),
            ))
            db.add(models.LaboratoryMembership(
                laboratory_id=self.lab.id,
                technician_id=self.technician.id,
                created_by=self.admin.id,
            ))
            db.add(models.Consent(
                patient_id=self.patient.id,
                grantee_id=self.doctor.id,
                organization_id=organization.id,
                resource_types=["Patient", "MedicationRequest", "DiagnosticReport", "ServiceRequest", "Observation", "Specimen", "Document"],
                purpose="TREATMENT",
                granted_at=datetime.utcnow(),
                expires_at=datetime.utcnow() + timedelta(days=30),
            ))
            db.commit()
            self.organization_id = organization.id
            self.provider_id = provider.id
            self.other_provider_id = other_provider.id

        def override_get_db():
            session = self.session_factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[database.get_db] = override_get_db
        self.client = TestClient(app)
        self.headers = {
            "patient": self._headers(self.patient.id),
            "doctor": self._headers(self.doctor.id),
            "other": self._headers(self.other_doctor.id),
            "lab": self._headers(self.lab.id),
            "technician": self._headers(self.technician.id),
            "admin": self._headers(self.admin.id),
        }

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.pop(database.get_db, None)
        self.engine.dispose()
        self.environment.stop()
        self.temp_dir.cleanup()

    @staticmethod
    def _user(db, name, role, email):
        user = models.User(full_name=name, email=email, hashed_password="unused", role=role)
        db.add(user)
        db.flush()
        return user

    @staticmethod
    def _headers(user_id):
        return {"Authorization": f"Bearer {create_access_token({'sub': user_id, 'role': 'ignored'})}"}

    def test_prescription_creation_transition_and_cross_patient_denial(self):
        created = self.client.post("/api/v1/prescriptions", headers=self.headers["doctor"], json={
            "patient_id": self.patient.id,
            "organization_id": self.organization_id,
            "medication_name": "Synthetic Example Medication",
            "dosage": "1 synthetic unit",
            "route": "oral",
            "frequency": "once daily",
            "duration": "7 days",
            "quantity": "7 units",
            "instructions": "Synthetic test instruction only",
            "activate": True,
        })
        self.assertEqual(created.status_code, 201, created.text)
        prescription = created.json()
        self.assertEqual(prescription["status"], "ACTIVE")

        transitioned = self.client.post(
            f"/api/v1/prescriptions/{prescription['id']}/transition",
            headers=self.headers["doctor"],
            json={"status": "STOPPED", "reason": "Synthetic clinical stop reason"},
        )
        self.assertEqual(transitioned.status_code, 200, transitioned.text)
        self.assertEqual(transitioned.json()["status"], "STOPPED")

        other = self.client.post("/api/v1/prescriptions", headers=self.headers["other"], json={
            "patient_id": self.patient.id,
            "organization_id": self.organization_id,
            "medication_name": "Synthetic Unauthorized Medication",
            "dosage": "1 unit",
            "frequency": "once",
            "activate": True,
        })
        self.assertIn(other.status_code, {403, 404})

        cross_patient = self.client.get("/api/v1/prescriptions/me/patient", headers=self.headers["doctor"])
        self.assertEqual(cross_patient.status_code, 403)

    def test_accessible_patients_accept_active_registry_affiliations(self):
        response = self.client.get("/fhir/patients/accessible", headers=self.headers["doctor"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([patient["id"] for patient in response.json()], [self.patient.id])
        self.assertIn("MedicationRequest", response.json()[0]["resource_types"])

    def test_patient_medication_history_requires_patient_scope_and_records_reads(self):
        prescription = self.client.post("/api/v1/prescriptions", headers=self.headers["doctor"], json={
            "patient_id": self.patient.id,
            "organization_id": self.organization_id,
            "medication_name": "Synthetic Current Medication",
            "dosage": "1 synthetic unit",
            "frequency": "once daily",
            "activate": True,
        })
        self.assertEqual(prescription.status_code, 201, prescription.text)
        with self.session_factory() as db:
            db.add(models.Prescription(
                patient_id=self.patient.id,
                provider_id=self.other_provider_id,
                organization_id=self.organization_id,
                medication_name="Synthetic Prior Medication",
                dosage="2 synthetic units",
                frequency="twice daily",
                status="COMPLETED",
            ))
            db.commit()

        denied_before_consent = self.client.get(
            f"/api/v1/prescriptions/patients/{self.patient.id}",
            headers=self.headers["other"],
        )
        self.assertEqual(denied_before_consent.status_code, 403, denied_before_consent.text)
        grant = self.client.post(
            "/consent/grant",
            headers=self.headers["patient"],
            json={
                "doctor_email": "other@example.com",
                "duration_days": 30,
                "resource_types": ["Patient", "MedicationRequest"],
            },
        )
        self.assertEqual(grant.status_code, 200, grant.text)
        self.assertIn("MedicationRequest", grant.json()["resource_types"])

        history = self.client.get(
            f"/api/v1/prescriptions/patients/{self.patient.id}",
            headers=self.headers["other"],
        )
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(
            {item["medication_name"] for item in history.json()},
            {"Synthetic Current Medication", "Synthetic Prior Medication"},
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/prescriptions/patients/{self.patient.id}",
                headers=self.headers["patient"],
            ).status_code,
            403,
        )

        revoked = self.client.post(
            f"/consent/revoke/{grant.json()['id']}",
            headers=self.headers["patient"],
        )
        self.assertEqual(revoked.status_code, 200, revoked.text)
        denied_after_revoke = self.client.get(
            f"/api/v1/prescriptions/patients/{self.patient.id}",
            headers=self.headers["other"],
        )
        self.assertEqual(denied_after_revoke.status_code, 403, denied_after_revoke.text)

    def test_complete_clinical_journey_across_existing_workflows(self):
        order = self.client.post(
            "/fhir/ServiceRequest",
            headers={**self.headers["doctor"], "Idempotency-Key": "m10-acceptance-order-1"},
            json={
                "patient_email": self.patient.email,
                "lab_email": self.lab.email,
                "test_code": "24323-8",
                "test_display": "Synthetic comprehensive metabolic panel",
                "note": "Synthetic acceptance journey",
            },
        )
        self.assertEqual(order.status_code, 200, order.text)
        service_request_id = order.json()["id"]

        accepted = self.client.post(
            f"/fhir/ServiceRequest/{service_request_id}/accept",
            headers=self.headers["lab"],
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)

        assigned = self.client.post(
            f"/fhir/ServiceRequest/{service_request_id}/assign",
            headers=self.headers["lab"],
            json={"technician_email": self.technician.email},
        )
        self.assertEqual(assigned.status_code, 200, assigned.text)

        specimen = self.client.post(
            f"/fhir/ServiceRequest/{service_request_id}/specimen",
            headers=self.headers["technician"],
            json={"type_code": "122555007", "type_display": "Venous blood specimen"},
        )
        self.assertEqual(specimen.status_code, 200, specimen.text)

        processing = self.client.post(
            f"/fhir/ServiceRequest/{service_request_id}/processing",
            headers=self.headers["technician"],
        )
        self.assertEqual(processing.status_code, 200, processing.text)

        results = self.client.post(
            "/fhir/DiagnosticReport",
            headers=self.headers["technician"],
            json={
                "service_request_id": service_request_id,
                "observations": [{
                    "code": "2345-7",
                    "display": "Synthetic glucose",
                    "value": 101.5,
                    "unit": "mg/dL",
                }],
                "conclusion": "Synthetic preliminary result",
            },
        )
        self.assertEqual(results.status_code, 200, results.text)
        report_id = results.json()["id"]

        finalized = self.client.post(
            f"/fhir/ServiceRequest/{service_request_id}/finalize",
            headers=self.headers["lab"],
        )
        self.assertEqual(finalized.status_code, 200, finalized.text)

        review = self.client.post("/api/v1/clinical-reviews", headers=self.headers["doctor"], json={
            "patient_id": self.patient.id,
            "organization_id": self.organization_id,
            "diagnostic_report_id": report_id,
            "service_request_id": service_request_id,
            "status": "REVIEWED",
            "clinical_note": "Synthetic physician review",
        })
        self.assertEqual(review.status_code, 201, review.text)

        prescription = self.client.post("/api/v1/prescriptions", headers=self.headers["doctor"], json={
            "patient_id": self.patient.id,
            "organization_id": self.organization_id,
            "medication_name": "Synthetic Acceptance Medication",
            "dosage": "1 synthetic unit",
            "route": "oral",
            "frequency": "once daily",
            "duration": "7 days",
            "quantity": "7 units",
            "instructions": "Synthetic test instructions",
            "activate": True,
        })
        self.assertEqual(prescription.status_code, 201, prescription.text)

        patient_history = self.client.get("/api/v1/prescriptions/me/patient", headers=self.headers["patient"])
        self.assertEqual(patient_history.status_code, 200)
        self.assertEqual(len(patient_history.json()), 1)

        patient_orders = self.client.get("/fhir/ServiceRequest", headers=self.headers["patient"])
        self.assertEqual(patient_orders.status_code, 200)
        self.assertEqual(len(patient_orders.json()), 1)

        patient_reports = self.client.get("/fhir/DiagnosticReport", headers=self.headers["patient"])
        self.assertEqual(patient_reports.status_code, 200)
        self.assertEqual(len(patient_reports.json()), 1)

        with self.session_factory() as db:
            self.assertGreaterEqual(db.query(models.FHIRSyncOutbox).count(), 5)
            self.assertGreaterEqual(db.query(models.AuditLog).count(), 10)

    def test_finalized_report_amendment_preserves_history_and_rejects_unauthorized_users(self):
        with self.session_factory() as db:
            report = models.FHIRResource(
                resource_type="DiagnosticReport",
                fhir_id="synthetic-amended-report",
                resource_data={
                    "resourceType": "DiagnosticReport",
                    "id": "synthetic-amended-report",
                    "status": "final",
                    "conclusion": "Original synthetic conclusion",
                },
                owner_id=self.patient.id,
                created_by=self.lab.id,
            )
            db.add(report)
            db.flush()
            order = models.FHIRResource(
                resource_type="ServiceRequest",
                fhir_id="synthetic-amended-order",
                resource_data={"resourceType": "ServiceRequest", "id": "synthetic-amended-order", "status": "active"},
                owner_id=self.patient.id,
                created_by=self.doctor.id,
            )
            db.add(order)
            db.flush()
            workflow = models.LaboratoryWorkflow(
                service_request_id=order.id,
                patient_id=self.patient.id,
                physician_id=self.doctor.id,
                laboratory_id=self.lab.id,
                status="FINALIZED",
                report_fhir_id=report.fhir_id,
            )
            db.add(workflow)
            db.commit()

        amended = self.client.post(
            "/fhir/DiagnosticReport/synthetic-amended-report/amend",
            headers=self.headers["lab"],
            json={"conclusion": "Amended synthetic conclusion", "reason": "Synthetic correction required"},
        )
        self.assertEqual(amended.status_code, 200, amended.text)
        self.assertEqual(amended.json()["resource"]["status"], "amended")

        unauthorized = self.client.post(
            "/fhir/DiagnosticReport/synthetic-amended-report/amend",
            headers=self.headers["doctor"],
            json={"conclusion": "Unauthorized conclusion", "reason": "Unauthorized attempt"},
        )
        self.assertIn(unauthorized.status_code, {403, 404})

        with self.session_factory() as db:
            amendment = db.query(models.LaboratoryReportAmendment).one()
            self.assertEqual(amendment.previous_conclusion, "Original synthetic conclusion")
            self.assertEqual(amendment.conclusion, "Amended synthetic conclusion")

    def test_physician_clinical_review_requires_consent_and_links_resources(self):
        report = models.FHIRResource(
            resource_type="DiagnosticReport",
            fhir_id="synthetic-report-1",
            resource_data={"resourceType": "DiagnosticReport", "id": "synthetic-report-1", "status": "final"},
            owner_id=self.patient.id,
            created_by=self.admin.id,
        )
        with self.session_factory() as db:
            db.add(report)
            db.commit()

        created = self.client.post("/api/v1/clinical-reviews", headers=self.headers["doctor"], json={
            "patient_id": self.patient.id,
            "organization_id": self.organization_id,
            "diagnostic_report_id": report.fhir_id,
            "status": "FOLLOW_UP_REQUIRED",
            "clinical_note": "Synthetic follow-up note",
        })
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual(created.json()["status"], "FOLLOW_UP_REQUIRED")

        wrong_patient = self.client.post("/api/v1/clinical-reviews", headers=self.headers["other"], json={
            "patient_id": self.patient.id,
            "organization_id": self.organization_id,
            "diagnostic_report_id": report.fhir_id,
            "status": "REVIEWED",
            "clinical_note": "Unauthorized synthetic review",
        })
        self.assertIn(wrong_patient.status_code, {403, 404})

    def test_patient_timeline_filter_and_fhir_pdf_exports(self):
        with self.session_factory() as db:
            report = models.FHIRResource(
                resource_type="DiagnosticReport",
                fhir_id="timeline-report",
                resource_data={
                    "resourceType": "DiagnosticReport",
                    "id": "timeline-report",
                    "status": "final",
                    "conclusion": "Synthetic timeline result",
                },
                owner_id=self.patient.id,
                created_by=self.lab.id,
            )
            prescription = models.Prescription(
                patient_id=self.patient.id,
                provider_id=self.provider_id,
                organization_id=self.organization_id,
                medication_name="Synthetic timeline medication",
                dosage="1 unit",
                frequency="daily",
                status="ACTIVE",
            )
            db.add_all([report, prescription])
            db.flush()
            db.add(models.FHIRSyncOutbox(
                resource_type="MedicationRequest",
                resource_id=prescription.id,
                resource_payload={
                    "resourceType": "MedicationRequest",
                    "id": prescription.id,
                    "status": "active",
                    "intent": "order",
                },
                payload_hash="a" * 64,
                status="PENDING",
                attempt_count=0,
                next_attempt_at=datetime.utcnow(),
            ))
            db.commit()

        timeline = self.client.get("/api/v1/patient/timeline?event_type=REPORT", headers=self.headers["patient"])
        self.assertEqual(timeline.status_code, 200, timeline.text)
        self.assertEqual(len(timeline.json()), 1)
        self.assertEqual(timeline.json()[0]["title"], "Diagnostic report")
        self.assertEqual(
            self.client.get("/api/v1/patient/timeline", headers=self.headers["doctor"]).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/v1/patient/timeline?start_date=2035-01-01&end_date=2020-01-01", headers=self.headers["patient"]).status_code,
            422,
        )

        fhir_export = self.client.get("/api/v1/patient/me/export/fhir", headers=self.headers["patient"])
        self.assertEqual(fhir_export.status_code, 200, fhir_export.text)
        self.assertEqual(fhir_export.json()["resourceType"], "Bundle")
        exported_types = {entry["resource"]["resourceType"] for entry in fhir_export.json()["entry"]}
        self.assertTrue({"Patient", "DiagnosticReport", "MedicationRequest"}.issubset(exported_types))

        pdf_export = self.client.get("/api/v1/patient/me/export/pdf", headers=self.headers["patient"])
        self.assertEqual(pdf_export.status_code, 200)
        self.assertEqual(pdf_export.headers["content-type"], "application/pdf")
        self.assertTrue(pdf_export.content.startswith(b"%PDF-"))
        denied = self.client.get("/api/v1/patient/me/export/fhir", headers=self.headers["doctor"])
        self.assertEqual(denied.status_code, 403)

    def test_record_access_creates_patient_notification_and_read_is_scoped(self):
        with self.session_factory() as db:
            audit_logger.log_event(db, self.doctor.id, "DATA_ACCESSED", {
                "patient_id": self.patient.id,
                "resource_type": "DiagnosticReport",
                "purpose": "Synthetic testing",
            })
            audit_logger.log_event(db, self.doctor.id, "MEDICATION_HISTORY_ACCESSED", {
                "patient_id": self.patient.id,
                "resource_type": "MedicationRequest",
            })
        notifications = self.client.get("/api/v1/patient/notifications", headers=self.headers["patient"])
        self.assertEqual(notifications.status_code, 200, notifications.text)
        self.assertEqual(notifications.json()["unread_count"], 2)
        self.assertEqual(
            {item["event_type"] for item in notifications.json()["notifications"]},
            {"RECORD_ACCESSED"},
        )
        self.assertTrue(any(
            "MedicationRequest" in item["message"]
            for item in notifications.json()["notifications"]
        ))
        notification = notifications.json()["notifications"][0]
        self.assertEqual(notification["event_type"], "RECORD_ACCESSED")

        marked = self.client.post(
            f"/api/v1/patient/notifications/{notification['id']}/read",
            headers=self.headers["patient"],
        )
        self.assertEqual(marked.status_code, 200, marked.text)
        self.assertIsNotNone(marked.json()["read_at"])
        self.assertEqual(
            self.client.post(
                f"/api/v1/patient/notifications/{notification['id']}/read",
                headers=self.headers["doctor"],
            ).status_code,
            403,
        )

    def test_referral_requires_patient_approval_before_access_is_created(self):
        request = self.client.post("/api/v1/referrals", headers=self.headers["doctor"], json={
            "patient_id": self.patient.id,
            "source_organization_id": self.organization_id,
            "target_provider_id": self.other_provider_id,
            "target_organization_id": self.organization_id,
            "reason": "Synthetic referral for specialist review",
            "resource_types": ["DiagnosticReport", "Document"],
            "duration_days": 7,
        })
        self.assertEqual(request.status_code, 201, request.text)
        referral = request.json()
        self.assertEqual(referral["status"], "REQUESTED")
        self.assertEqual(
            self.client.get("/api/v1/referrals/me/provider/received", headers=self.headers["other"]).json(),
            [],
        )
        with self.session_factory() as db:
            self.assertFalse(any(
                item.grantee_id == self.other_doctor.id and item.patient_id == self.patient.id
                for item in db.query(models.Consent).all()
            ))

        patient_requests = self.client.get("/api/v1/referrals/me/patient", headers=self.headers["patient"])
        self.assertEqual(patient_requests.status_code, 200, patient_requests.text)
        self.assertEqual(patient_requests.json()[0]["id"], referral["id"])

        rejected = self.client.post(
            f"/api/v1/referrals/{referral['id']}/decision",
            headers=self.headers["patient"],
            json={"decision": "REJECTED", "response_reason": "Synthetic patient declined"},
        )
        self.assertEqual(rejected.status_code, 200, rejected.text)
        self.assertEqual(rejected.json()["status"], "REJECTED")
        with self.session_factory() as db:
            self.assertIsNone(db.query(models.Consent).filter(
                models.Consent.patient_id == self.patient.id,
                models.Consent.grantee_id == self.other_doctor.id,
            ).first())

        no_consent = self.client.post("/api/v1/referrals", headers=self.headers["other"], json={
            "patient_id": self.patient.id,
            "source_organization_id": self.organization_id,
            "target_provider_id": self.provider_id,
            "target_organization_id": self.organization_id,
            "reason": "Synthetic referral without patient permission",
            "resource_types": ["DiagnosticReport"],
            "duration_days": 7,
        })
        self.assertEqual(no_consent.status_code, 403)

        request = self.client.post("/api/v1/referrals", headers=self.headers["doctor"], json={
            "patient_id": self.patient.id,
            "source_organization_id": self.organization_id,
            "target_provider_id": self.other_provider_id,
            "target_organization_id": self.organization_id,
            "reason": "Synthetic referral for specialist review",
            "resource_types": ["DiagnosticReport", "Document"],
            "duration_days": 7,
        })
        self.assertEqual(request.status_code, 201, request.text)
        referral = request.json()
        decided = self.client.post(
            f"/api/v1/referrals/{referral['id']}/decision",
            headers=self.headers["patient"],
            json={"decision": "APPROVED", "response_reason": "Synthetic patient approval"},
        )
        self.assertEqual(decided.status_code, 200, decided.text)
        self.assertEqual(decided.json()["status"], "APPROVED")
        received = self.client.get("/api/v1/referrals/me/provider/received", headers=self.headers["other"])
        self.assertEqual(received.status_code, 200, received.text)
        self.assertEqual(received.json()[0]["id"], referral["id"])
        with self.session_factory() as db:
            consent = db.query(models.Consent).filter(
                models.Consent.patient_id == self.patient.id,
                models.Consent.grantee_id == self.other_doctor.id,
            ).one()
            self.assertEqual(consent.resource_types, ["DiagnosticReport", "Document"])
            self.assertEqual((consent.expires_at - consent.granted_at).days, 7)
            self.assertIsNotNone(db.query(models.FHIRSyncOutbox).filter(
                models.FHIRSyncOutbox.resource_type == "Consent",
                models.FHIRSyncOutbox.resource_id == consent.id,
            ).first())

    def test_expiring_consent_reminder_is_created_once(self):
        with self.session_factory() as db:
            consent = db.query(models.Consent).filter(
                models.Consent.patient_id == self.patient.id,
                models.Consent.grantee_id == self.doctor.id,
            ).one()
            consent.expires_at = datetime.utcnow() + timedelta(days=3)
            db.commit()

        for _ in range(2):
            reminders = self.client.get("/api/v1/patient/notifications", headers=self.headers["patient"])
            self.assertEqual(reminders.status_code, 200, reminders.text)
            matching = [
                item for item in reminders.json()["notifications"]
                if item["event_type"] == "CONSENT_EXPIRING"
            ]
            self.assertEqual(len(matching), 1)
        with self.session_factory() as db:
            reminder_count = db.query(models.PatientNotification).filter(
                models.PatientNotification.user_id == self.patient.id,
                models.PatientNotification.event_type == "CONSENT_EXPIRING",
            ).count()
        self.assertEqual(reminder_count, 1)

    def test_appointment_coordination_requires_connection_and_both_participants(self):
        requested_time = datetime.utcnow() + timedelta(days=5)
        payload = {
            "provider_id": self.provider_id,
            "organization_id": self.organization_id,
            "scheduled_at": requested_time.isoformat(),
            "duration_minutes": 30,
            "reason": "Follow-up visit",
        }
        response = self.client.post("/api/v1/appointments", json=payload, headers=self.headers["patient"])
        self.assertEqual(response.status_code, 403, response.text)

        with self.session_factory() as db:
            db.add(models.CareConnection(
                patient_id=self.patient.id,
                provider_id=self.provider_id,
                organization_id=self.organization_id,
                status="ACCEPTED",
                reason="Synthetic test connection",
            ))
            db.commit()

        response = self.client.post("/api/v1/appointments", json=payload, headers=self.headers["patient"])
        self.assertEqual(response.status_code, 201, response.text)
        appointment_id = response.json()["id"]
        self.assertEqual(response.json()["status"], "REQUESTED")
        self.assertEqual(self.client.get(
            "/api/v1/appointments/me/provider",
            headers=self.headers["other"],
        ).json(), [])

        decision = self.client.post(
            f"/api/v1/appointments/{appointment_id}/decision",
            json={"decision": "ACCEPTED"},
            headers=self.headers["doctor"],
        )
        self.assertEqual(decision.status_code, 200, decision.text)
        new_time = datetime.utcnow() + timedelta(days=8)
        proposal = self.client.post(
            f"/api/v1/appointments/{appointment_id}/reschedule",
            json={"scheduled_at": new_time.isoformat()},
            headers=self.headers["patient"],
        )
        self.assertEqual(proposal.status_code, 200, proposal.text)
        self.assertEqual(proposal.json()["status"], "RESCHEDULE_REQUESTED")
        accepted = self.client.post(
            f"/api/v1/appointments/{appointment_id}/reschedule-decision",
            json={"decision": "ACCEPTED"},
            headers=self.headers["doctor"],
        )
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertEqual(accepted.json()["status"], "ACCEPTED")

        cancelled = self.client.post(
            f"/api/v1/appointments/{appointment_id}/cancel",
            json={"reason": "Patient is no longer available"},
            headers=self.headers["patient"],
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.text)
        self.assertEqual(cancelled.json()["status"], "CANCELLED")

    def test_medication_review_and_correction_requests_preserve_prescription(self):
        with self.session_factory() as db:
            prescription = models.Prescription(
                patient_id=self.patient.id,
                provider_id=self.provider_id,
                organization_id=self.organization_id,
                medication_name="Synthetic medicine",
                dosage="10 mg",
                route="oral",
                frequency="daily",
                status="ACTIVE",
            )
            db.add(prescription)
            db.commit()
            prescription_id = prescription.id

        flag = self.client.post(
            f"/api/v1/medication-review/prescriptions/{prescription_id}/flags",
            json={"flag_type": "POSSIBLE_DUPLICATE", "patient_note": "I may have another entry for this."},
            headers=self.headers["patient"],
        )
        self.assertEqual(flag.status_code, 201, flag.text)
        flag_id = flag.json()["id"]
        self.assertEqual(flag.json()["medication_name"], "Synthetic medicine")
        self.assertEqual(self.client.get(
            "/api/v1/medication-review/me/provider",
            headers=self.headers["doctor"],
        ).json()[0]["id"], flag_id)

        reviewed = self.client.post(
            f"/api/v1/medication-review/{flag_id}/response",
            json={"response": "Reviewed with the patient; no change made."},
            headers=self.headers["doctor"],
        )
        self.assertEqual(reviewed.status_code, 200, reviewed.text)
        self.assertEqual(reviewed.json()["status"], "REVIEWED")

        correction = self.client.post(
            "/api/v1/record-corrections",
            json={
                "record_type": "PRESCRIPTION",
                "record_id": prescription_id,
                "requested_correction": "The listed frequency may be inaccurate.",
            },
            headers=self.headers["patient"],
        )
        self.assertEqual(correction.status_code, 201, correction.text)
        request_id = correction.json()["id"]
        provider_requests = self.client.get(
            "/api/v1/record-corrections/me/provider",
            headers=self.headers["doctor"],
        )
        self.assertEqual(provider_requests.status_code, 200, provider_requests.text)
        self.assertEqual(provider_requests.json()[0]["id"], request_id)
        response = self.client.post(
            f"/api/v1/record-corrections/{request_id}/response",
            json={"decision": "ACCEPTED", "response": "Acknowledged. Any change will be separately documented."},
            headers=self.headers["doctor"],
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "ACCEPTED")

        with self.session_factory() as db:
            stored = db.query(models.Prescription).filter(
                models.Prescription.id == prescription_id,
            ).one()
            self.assertEqual(stored.frequency, "daily")
            self.assertEqual(stored.status, "ACTIVE")

    def test_provider_correction_requests_are_hidden_without_active_consent(self):
        with self.session_factory() as db:
            prescription = models.Prescription(
                patient_id=self.patient.id,
                provider_id=self.provider_id,
                organization_id=self.organization_id,
                medication_name="Consent-scoped medicine",
                dosage="5 mg",
                frequency="daily",
                status="ACTIVE",
            )
            db.add(prescription)
            db.flush()
            request = models.RecordCorrectionRequest(
                patient_id=self.patient.id,
                provider_id=self.provider_id,
                record_type="PRESCRIPTION",
                record_id=prescription.id,
                requested_correction="The dosage on the record may be outdated.",
                status="REQUESTED",
            )
            db.add(request)
            consent = db.query(models.Consent).filter(
                models.Consent.patient_id == self.patient.id,
                models.Consent.grantee_id == self.doctor.id,
            ).one()
            consent.revoked_at = datetime.utcnow()
            db.commit()
            request_id = request.id

        rows = self.client.get(
            "/api/v1/record-corrections/me/provider",
            headers=self.headers["doctor"],
        )
        self.assertEqual(rows.status_code, 200, rows.text)
        self.assertEqual(rows.json(), [])
        response = self.client.post(
            f"/api/v1/record-corrections/{request_id}/response",
            json={"decision": "ACCEPTED", "response": "Reviewed."},
            headers=self.headers["doctor"],
        )
        self.assertEqual(response.status_code, 403, response.text)

    def test_directory_profiles_and_operations_metrics_are_scoped(self):
        directory_update = self.client.put(
            "/api/v1/providers/me/directory-profile",
            json={
                "languages_spoken": ["English", "Hindi"],
                "services": ["Primary care"],
                "availability": ["Weekday mornings"],
                "public_profile": "Synthetic provider profile",
                "public_contact_email": "doctor@example.com",
            },
            headers=self.headers["doctor"],
        )
        self.assertEqual(directory_update.status_code, 200, directory_update.text)
        self.assertEqual(directory_update.json()["languages_spoken"], ["English", "Hindi"])
        providers = self.client.post(
            "/api/v1/providers/search",
            json={},
            headers=self.headers["patient"],
        )
        self.assertEqual(providers.status_code, 200, providers.text)
        listed_provider = next(item for item in providers.json() if item["id"] == self.provider_id)
        self.assertEqual(listed_provider["services"], ["Primary care"])

        with self.session_factory() as db:
            resource = models.FHIRResource(
                resource_type="ServiceRequest",
                fhir_id="operations-test-request",
                resource_data={"resourceType": "ServiceRequest", "id": "operations-test-request"},
                owner_id=self.patient.id,
                created_by=self.doctor.id,
            )
            db.add(resource)
            db.flush()
            workflow = models.LaboratoryWorkflow(
                service_request_id=resource.id,
                patient_id=self.patient.id,
                physician_id=self.doctor.id,
                laboratory_id=self.lab.id,
                status="PROCESSING",
                updated_at=datetime.utcnow() - timedelta(days=2),
            )
            db.add(workflow)
            db.add(models.FHIRSyncOutbox(
                resource_type="ServiceRequest",
                resource_id=resource.id,
                resource_payload={"resourceType": "ServiceRequest"},
                payload_hash="a" * 64,
                status="FAILED",
                attempt_count=3,
                last_error="sensitive transport detail",
                last_error_category="TIMEOUT",
            ))
            outside_lab = self._user(db, "Synthetic Outside Lab", "lab", "outside-lab@example.com")
            outside_doctor = self._user(db, "Synthetic Outside Doctor", "doctor", "outside-doctor@example.com")
            outside_organization = models.HealthcareOrganization(
                legal_name="Outside Synthetic Hospital",
                display_name="Outside Synthetic Hospital",
                organization_type="HOSPITAL",
                administrative_contact_name="Outside Admin",
                administrative_contact_email="outside@example.test",
                status="APPROVED",
                legacy_user_id=outside_lab.id,
            )
            db.add(outside_organization)
            db.flush()
            outside_resource = models.FHIRResource(
                resource_type="ServiceRequest",
                fhir_id="outside-operations-test-request",
                resource_data={"resourceType": "ServiceRequest", "id": "outside-operations-test-request"},
                owner_id=self.patient.id,
                created_by=outside_doctor.id,
            )
            db.add(outside_resource)
            db.flush()
            db.add(models.LaboratoryWorkflow(
                service_request_id=outside_resource.id,
                patient_id=self.patient.id,
                physician_id=outside_doctor.id,
                laboratory_id=outside_lab.id,
                status="PROCESSING",
                updated_at=datetime.utcnow() - timedelta(days=2),
            ))
            db.add(models.FHIRSyncOutbox(
                resource_type="ServiceRequest",
                resource_id=outside_resource.id,
                resource_payload={"resourceType": "ServiceRequest"},
                payload_hash="b" * 64,
                status="FAILED",
                attempt_count=5,
                last_error_category="UNAVAILABLE",
            ))
            db.commit()

        dashboard = self.client.get("/api/v1/operations/dashboard", headers=self.headers["doctor"])
        self.assertEqual(dashboard.status_code, 200, dashboard.text)
        body = dashboard.json()
        self.assertEqual(body["scope"], "participating_organizations")
        self.assertEqual(body["stuck_workflow_count"], 1)
        self.assertEqual(body["fhir_sync_counts"]["FAILED"], 1)
        self.assertEqual(body["recent_fhir_failures"][0]["error_category"], "TIMEOUT")
        self.assertNotIn("last_error", body["recent_fhir_failures"][0])
        self.assertNotIn(self.patient.id, str(body))

        forbidden = self.client.get("/api/v1/operations/dashboard", headers=self.headers["patient"])
        self.assertEqual(forbidden.status_code, 403, forbidden.text)
        global_dashboard = self.client.get("/api/v1/operations/dashboard", headers=self.headers["admin"])
        self.assertEqual(global_dashboard.status_code, 200, global_dashboard.text)
        self.assertEqual(global_dashboard.json()["scope"], "platform")
        self.assertEqual(global_dashboard.json()["stuck_workflow_count"], 2)
        self.assertEqual(global_dashboard.json()["fhir_sync_counts"]["FAILED"], 2)


if __name__ == "__main__":
    unittest.main()
