import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main


class HealthEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def tearDown(self):
        self.client.close()

    def test_liveness_never_requires_external_integrations(self):
        with patch.dict(os.environ, {
            "FHIR_MODE": "hapi",
            "DOCUMENT_SCAN_REQUIRED": "true",
            "FABRIC_ENABLED": "true",
        }, clear=False):
            response = self.client.get("/health/live")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "alive")

    def test_readiness_reports_database_and_optional_component_state_without_secrets(self):
        with patch.dict(os.environ, {
            "FHIR_MODE": "local",
            "DOCUMENT_SCAN_REQUIRED": "false",
            "DOCUMENT_ENCRYPTION_REQUIRED": "false",
            "FABRIC_ENABLED": "false",
        }, clear=False):
            response = self.client.get("/health/ready")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["components"]["database"])
        self.assertTrue(body["components"]["database_schema"])
        self.assertNotIn("secret", str(body).lower())

    def test_readiness_rejects_a_reachable_database_with_missing_schema(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = sessionmaker(bind=engine)

        def temporary_database():
            with session_factory() as db:
                yield db

        with patch.dict(main.app.dependency_overrides, {main.get_db: temporary_database}):
            with patch.dict(os.environ, {
                "FHIR_MODE": "local",
                "DOCUMENT_SCAN_REQUIRED": "false",
                "DOCUMENT_ENCRYPTION_REQUIRED": "false",
                "FABRIC_ENABLED": "false",
            }, clear=False):
                missing_schema = self.client.get("/health/ready")
                main.Base.metadata.create_all(bind=engine)
                initialized_schema = self.client.get("/health/ready")

        engine.dispose()
        self.assertEqual(missing_schema.status_code, 503)
        self.assertTrue(missing_schema.json()["components"]["database"])
        self.assertFalse(missing_schema.json()["components"]["database_schema"])
        self.assertEqual(initialized_schema.status_code, 200)
        self.assertTrue(initialized_schema.json()["components"]["database_schema"])


if __name__ == "__main__":
    unittest.main()
