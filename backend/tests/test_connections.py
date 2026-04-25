"""
AWSConnection endpoint tests.

STS calls are mocked via unittest.mock — no real AWS credentials needed.
"""
import uuid
from unittest.mock import MagicMock, patch

import pytest
import uuid6
from botocore.exceptions import ClientError

_VALID_ROLE_ARN = "arn:aws:iam::123456789012:role/DPDPScoutScanner"
_VALID_ROLE_ARN_2 = "arn:aws:iam::123456789012:role/DPDPScoutScanner2"


# ---------------------------------------------------------------------------
# POST /api/connections
# ---------------------------------------------------------------------------
class TestCreateConnection:
    async def test_creates_db_record_and_returns_fields(self, client):
        response = await client.post(
            "/api/connections",
            json={"role_arn": _VALID_ROLE_ARN, "region": "ap-south-1"},
        )
        assert response.status_code == 201
        data = response.json()
        assert uuid.UUID(data["connection_id"])  # valid UUID
        assert data["role_arn"] == _VALID_ROLE_ARN
        assert data["region"] == "ap-south-1"
        assert "external_id" in data
        assert data["cloudformation_url"].startswith("/api/connections/")
        assert "launch_stack_url" in data  # null when env var absent, field must exist

    async def test_launch_stack_url_when_s3_configured(self, client, monkeypatch):
        monkeypatch.setenv(
            "DPDP_SCOUT_CFN_TEMPLATE_S3_URL",
            "https://s3.amazonaws.com/dpdp-scout-public/cfn-scanner-role.yaml",
        )
        response = await client.post(
            "/api/connections",
            json={"role_arn": _VALID_ROLE_ARN, "region": "ap-south-1"},
        )
        data = response.json()
        url = data["launch_stack_url"]
        assert url is not None
        assert "console.aws.amazon.com/cloudformation" in url
        assert "region=ap-south-1" in url
        assert "param_ExternalId=" + data["external_id"] in url
        assert "templateURL=" in url
        assert "stackName=dpdp-scout-connection" in url

    async def test_launch_stack_url_null_without_s3_env(self, client, monkeypatch):
        monkeypatch.delenv("DPDP_SCOUT_CFN_TEMPLATE_S3_URL", raising=False)
        response = await client.post("/api/connections", json={"role_arn": _VALID_ROLE_ARN})
        assert response.json()["launch_stack_url"] is None

    async def test_invalid_role_arn_rejected(self, client):
        for bad_arn in [
            "not-a-valid-arn",
            "arn:aws:iam::123:role/short-account-id",   # account not 12 digits
            "arn:aws:s3:::my-bucket",                    # wrong service
            "arn:aws:iam::123456789012:user/not-a-role", # wrong resource type
        ]:
            response = await client.post(
                "/api/connections", json={"role_arn": bad_arn}
            )
            assert response.status_code == 422, f"Expected 422 for: {bad_arn}"

    async def test_external_ids_are_unique_per_connection(self, client):
        r1 = await client.post("/api/connections", json={"role_arn": _VALID_ROLE_ARN})
        r2 = await client.post("/api/connections", json={"role_arn": _VALID_ROLE_ARN_2})
        assert r1.json()["external_id"] != r2.json()["external_id"]

    async def test_external_id_is_cryptographically_random(self, client):
        response = await client.post(
            "/api/connections", json={"role_arn": _VALID_ROLE_ARN}
        )
        ext_id = response.json()["external_id"]
        # secrets.token_urlsafe(32) -> 43 URL-safe base64 chars
        assert len(ext_id) == 43
        url_safe_chars = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
        assert all(c in url_safe_chars for c in ext_id)

    async def test_default_region_is_ap_south_1(self, client):
        response = await client.post("/api/connections", json={"role_arn": _VALID_ROLE_ARN})
        assert response.json()["region"] == "ap-south-1"


# ---------------------------------------------------------------------------
# GET /api/connections
# ---------------------------------------------------------------------------
class TestListConnections:
    async def test_empty_list(self, client):
        response = await client.get("/api/connections")
        assert response.status_code == 200
        assert response.json() == []

    async def test_returns_created_connections(self, client):
        await client.post("/api/connections", json={"role_arn": _VALID_ROLE_ARN})
        await client.post("/api/connections", json={"role_arn": _VALID_ROLE_ARN_2})
        response = await client.get("/api/connections")
        assert response.status_code == 200
        assert len(response.json()) == 2

    async def test_lists_connection_fields(self, client):
        await client.post(
            "/api/connections", json={"role_arn": _VALID_ROLE_ARN, "region": "us-east-1"}
        )
        items = (await client.get("/api/connections")).json()
        assert items[0]["role_arn"] == _VALID_ROLE_ARN
        assert items[0]["region"] == "us-east-1"
        assert items[0]["last_scanned_at"] is None
        assert "launch_stack_url" in items[0]


# ---------------------------------------------------------------------------
# GET /api/connections/{id}/verify
# ---------------------------------------------------------------------------
class TestVerifyConnection:
    async def test_verify_success(self, client):
        create_resp = await client.post(
            "/api/connections", json={"role_arn": _VALID_ROLE_ARN}
        )
        connection_id = create_resp.json()["connection_id"]
        ext_id = create_resp.json()["external_id"]

        mock_assumed = {
            "Credentials": {
                "AccessKeyId": "ASIAIOSFODNN7EXAMPLE",
                "SecretAccessKey": "wJalrXUtnFEMI",
                "SessionToken": "AQoXnyc4lcK4w",
            }
        }
        mock_identity = {
            "Account": "123456789012",
            "Arn": f"arn:aws:sts::123456789012:assumed-role/DPDPScoutScanner/dpdp-scout-verify",
            "UserId": "AROAIOSFODNN7EXAMPLE:dpdp-scout-verify",
        }

        with patch("app.scanners.aws_scanner.boto3") as mock_boto:
            mock_sts1, mock_sts2 = MagicMock(), MagicMock()
            mock_boto.client.side_effect = [mock_sts1, mock_sts2]
            mock_sts1.assume_role.return_value = mock_assumed
            mock_sts2.get_caller_identity.return_value = mock_identity

            response = await client.get(f"/api/connections/{connection_id}/verify")

        assert response.status_code == 200
        data = response.json()
        assert data["verified"] is True
        assert data["account_id"] == "123456789012"
        assert "assumed_role_arn" in data

        # Confirm AssumeRole was called with the right ExternalId
        mock_sts1.assume_role.assert_called_once()
        call_kwargs = mock_sts1.assume_role.call_args.kwargs
        assert call_kwargs["ExternalId"] == ext_id
        assert call_kwargs["RoleArn"] == _VALID_ROLE_ARN
        assert call_kwargs["DurationSeconds"] == 900

    async def test_verify_failed_assumption_returns_400(self, client):
        create_resp = await client.post(
            "/api/connections", json={"role_arn": _VALID_ROLE_ARN}
        )
        connection_id = create_resp.json()["connection_id"]

        with patch("app.scanners.aws_scanner.boto3") as mock_boto:
            mock_sts = MagicMock()
            mock_boto.client.return_value = mock_sts
            mock_sts.assume_role.side_effect = ClientError(
                {"Error": {"Code": "AccessDenied", "Message": "Not authorized to assume role"}},
                "AssumeRole",
            )

            response = await client.get(f"/api/connections/{connection_id}/verify")

        assert response.status_code == 400
        assert "Not authorized" in response.json()["detail"]

    async def test_verify_unknown_connection_returns_404(self, client):
        response = await client.get(f"/api/connections/{uuid6.uuid7()}/verify")
        assert response.status_code == 404

    async def test_verify_invalid_id_returns_400(self, client):
        response = await client.get("/api/connections/not-a-uuid/verify")
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# GET /api/connections/{id}/cloudformation
# ---------------------------------------------------------------------------
class TestCloudFormationTemplate:
    async def _create_and_fetch(self, client):
        create_resp = await client.post("/api/connections", json={"role_arn": _VALID_ROLE_ARN})
        assert create_resp.status_code == 201
        connection_id = create_resp.json()["connection_id"]
        ext_id = create_resp.json()["external_id"]
        response = await client.get(f"/api/connections/{connection_id}/cloudformation")
        assert response.status_code == 200
        return response, connection_id, ext_id

    async def test_content_type_is_yaml(self, client):
        response, _, _ = await self._create_and_fetch(client)
        assert "yaml" in response.headers["content-type"]

    async def test_content_disposition_triggers_download(self, client):
        response, connection_id, _ = await self._create_and_fetch(client)
        disposition = response.headers["content-disposition"]
        assert disposition.startswith("attachment")
        assert f"dpdp-scout-connection-{connection_id}.yaml" in disposition

    async def test_template_contains_external_id_as_default(self, client):
        response, _, ext_id = await self._create_and_fetch(client)
        assert ext_id in response.text

    async def test_template_contains_role_resource_and_assumerole(self, client):
        response, _, _ = await self._create_and_fetch(client)
        assert "DPDPScoutScannerRole" in response.text
        assert "sts:AssumeRole" in response.text

    async def test_template_has_tags(self, client):
        response, _, _ = await self._create_and_fetch(client)
        assert "ManagedBy" in response.text
        assert "DPDPScout" in response.text
        assert "CreatedBy" in response.text
        assert "CloudFormation" in response.text

    async def test_template_has_outputs_section(self, client):
        response, _, _ = await self._create_and_fetch(client)
        assert "Outputs:" in response.text
        assert "RoleArn" in response.text

    async def test_template_no_placeholder_leakage(self, client):
        response, _, _ = await self._create_and_fetch(client)
        assert "DPDP_SCOUT_EXTERNAL_ID" not in response.text
        assert "DPDP_SCOUT_ACCOUNT_ID" not in response.text
        assert "ACCOUNT_ID_NOT_CONFIGURED" not in response.text

    async def test_template_contains_account_id(self, client):
        """The trust policy must embed the real account ID, not a placeholder (BUG-001)."""
        from app.api.main import app as fastapi_app
        fastapi_app.state.aws_account_id = "999888777666"
        try:
            response, _, _ = await self._create_and_fetch(client)
            assert "999888777666" in response.text
        finally:
            fastapi_app.state.aws_account_id = "123456789012"  # restore test default

    async def test_cloudformation_unknown_connection_returns_404(self, client):
        response = await client.get(f"/api/connections/{uuid6.uuid7()}/cloudformation")
        assert response.status_code == 404
