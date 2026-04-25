"""
AWS Scanner.

Discovers and samples AWS data stores: S3, RDS, DynamoDB.
Uses assumed-role access so the customer keeps control.

IMPORTANT security notes:
- Always use customer's cross-account IAM role (read-only)
- Never log actual sample values; log only classification results
- Respect AWS API rate limits with exponential backoff
- Scan ONE region at a time to cap blast radius on errors
"""
import logging
from typing import List, Optional

import boto3
from botocore.exceptions import ClientError, NoCredentialsError
from tenacity import retry, stop_after_attempt, wait_exponential

from app.scanners.base import BaseScanner, DataStore, DataStoreType, Field
from app.scanners.structured_sampler import extract_columns

logger = logging.getLogger(__name__)


def verify_role_assumption(role_arn: str, external_id: str) -> dict:
    """AssumeRole + GetCallerIdentity to confirm the role is reachable.

    Returns account_id and assumed_role_arn on success.
    Raises botocore.exceptions.ClientError on failure (caller handles HTTP mapping).
    Assumed credentials are used transiently and never logged.
    """
    sts = boto3.client("sts")
    assumed = sts.assume_role(
        RoleArn=role_arn,
        RoleSessionName="dpdp-scout-verify",
        ExternalId=external_id,
        DurationSeconds=900,
    )
    c = assumed["Credentials"]
    assumed_sts = boto3.client(
        "sts",
        aws_access_key_id=c["AccessKeyId"],
        aws_secret_access_key=c["SecretAccessKey"],
        aws_session_token=c["SessionToken"],
    )
    identity = assumed_sts.get_caller_identity()
    return {
        "account_id": identity["Account"],
        "assumed_role_arn": identity["Arn"],
        "verified": True,
    }


class AWSCredentials:
    """Wraps the credentials needed to scan a customer's AWS account.
    
    In production this comes from an AssumeRole call against a role
    the customer created for you (with external-ID for confused-deputy
    protection).
    """
    def __init__(
        self,
        access_key_id: str,
        secret_access_key: str,
        session_token: Optional[str] = None,
        region: str = "ap-south-1",  # Mumbai default for Indian customers
    ):
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key
        self.session_token = session_token
        self.region = region

    def to_session(self) -> boto3.Session:
        return boto3.Session(
            aws_access_key_id=self.access_key_id,
            aws_secret_access_key=self.secret_access_key,
            aws_session_token=self.session_token,
            region_name=self.region,
        )


class AWSScanner(BaseScanner):
    """Scans an AWS account for data stores containing personal data."""

    def __init__(self, credentials: AWSCredentials):
        self.credentials = credentials
        self.session = credentials.to_session()

    @classmethod
    def from_connection(cls, role_arn: str, external_id: str, region: str) -> "AWSScanner":
        """Assume a customer's cross-account role and return a ready scanner.

        Credentials are short-lived (15 min) and NEVER logged.
        """
        sts = boto3.client("sts")
        assumed = sts.assume_role(
            RoleArn=role_arn,
            RoleSessionName="dpdp-scout-scan",
            ExternalId=external_id,
            DurationSeconds=900,  # 15 minutes — shortest AWS allows
        )
        c = assumed["Credentials"]
        return cls(credentials=AWSCredentials(
            access_key_id=c["AccessKeyId"],
            secret_access_key=c["SecretAccessKey"],
            session_token=c["SessionToken"],
            region=region,
        ))

    # -----------------------------------------------------------------
    # Discovery: list all data stores
    # -----------------------------------------------------------------
    def list_data_stores(self) -> List[DataStore]:
        stores = []
        stores.extend(self._list_s3_buckets())
        stores.extend(self._list_rds_instances())
        stores.extend(self._list_dynamodb_tables())
        logger.info(f"Discovered {len(stores)} data stores in AWS account")
        return stores

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _list_s3_buckets(self) -> List[DataStore]:
        """S3 is global — list_buckets returns all buckets the role can see."""
        s3 = self.session.client("s3")
        try:
            response = s3.list_buckets()
        except ClientError as e:
            logger.error(f"Failed to list S3 buckets: {e}")
            return []

        stores = []
        for bucket in response.get("Buckets", []):
            name = bucket["Name"]
            # Enrich with encryption + public access state
            encrypted = self._s3_is_encrypted(s3, name)
            public = self._s3_is_public(s3, name)
            region = self._s3_region(s3, name)

            stores.append(
                DataStore(
                    store_type=DataStoreType.S3_BUCKET,
                    identifier=f"arn:aws:s3:::{name}",
                    display_name=name,
                    region=region,
                    is_encrypted=encrypted,
                    is_publicly_accessible=public,
                    metadata={"creation_date": str(bucket.get("CreationDate"))},
                )
            )
        return stores

    def _s3_is_encrypted(self, s3_client, bucket: str) -> Optional[bool]:
        try:
            s3_client.get_bucket_encryption(Bucket=bucket)
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ServerSideEncryptionConfigurationNotFoundError":
                return False
            return None  # permission denied or other

    def _s3_is_public(self, s3_client, bucket: str) -> Optional[bool]:
        try:
            result = s3_client.get_public_access_block(Bucket=bucket)
            cfg = result["PublicAccessBlockConfiguration"]
            # If any of the four block settings is False, bucket may be public
            all_blocked = all([
                cfg.get("BlockPublicAcls", False),
                cfg.get("IgnorePublicAcls", False),
                cfg.get("BlockPublicPolicy", False),
                cfg.get("RestrictPublicBuckets", False),
            ])
            return not all_blocked
        except ClientError:
            return None

    def _s3_region(self, s3_client, bucket: str) -> Optional[str]:
        try:
            response = s3_client.get_bucket_location(Bucket=bucket)
            # AWS returns None for us-east-1 (historical quirk)
            return response.get("LocationConstraint") or "us-east-1"
        except ClientError:
            return None

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _list_rds_instances(self) -> List[DataStore]:
        rds = self.session.client("rds")
        try:
            response = rds.describe_db_instances()
        except ClientError as e:
            logger.error(f"Failed to list RDS instances: {e}")
            return []

        stores = []
        for db in response.get("DBInstances", []):
            stores.append(
                DataStore(
                    store_type=DataStoreType.RDS_INSTANCE,
                    identifier=db["DBInstanceArn"],
                    display_name=db["DBInstanceIdentifier"],
                    region=self.credentials.region,
                    is_encrypted=db.get("StorageEncrypted"),
                    is_publicly_accessible=db.get("PubliclyAccessible"),
                    metadata={
                        "engine": db.get("Engine"),
                        "engine_version": db.get("EngineVersion"),
                        "endpoint": db.get("Endpoint", {}).get("Address"),
                        "port": db.get("Endpoint", {}).get("Port"),
                        "db_name": db.get("DBName"),
                    },
                )
            )
        return stores

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _list_dynamodb_tables(self) -> List[DataStore]:
        ddb = self.session.client("dynamodb")
        try:
            table_names = []
            paginator = ddb.get_paginator("list_tables")
            for page in paginator.paginate():
                table_names.extend(page.get("TableNames", []))
        except ClientError as e:
            logger.error(f"Failed to list DynamoDB tables: {e}")
            return []

        stores = []
        for name in table_names:
            try:
                desc = ddb.describe_table(TableName=name)["Table"]
            except ClientError:
                continue
            stores.append(
                DataStore(
                    store_type=DataStoreType.DYNAMODB_TABLE,
                    identifier=desc["TableArn"],
                    display_name=name,
                    region=self.credentials.region,
                    is_encrypted=bool(desc.get("SSEDescription")),
                    metadata={
                        "item_count": desc.get("ItemCount"),
                        "size_bytes": desc.get("TableSizeBytes"),
                    },
                )
            )
        return stores

    # -----------------------------------------------------------------
    # Sampling: get field names + sample values from a store
    # -----------------------------------------------------------------
    def sample_fields(self, store: DataStore, sample_size: int = 100) -> List[Field]:
        if store.store_type == DataStoreType.DYNAMODB_TABLE:
            return self._sample_dynamodb(store, sample_size)
        elif store.store_type == DataStoreType.S3_BUCKET:
            return self._sample_s3(store, sample_size)
        elif store.store_type == DataStoreType.RDS_INSTANCE:
            # RDS requires separate DB connection — handled by a different
            # connector (see db_connector.py). This scanner returns an empty
            # list, signaling that the orchestrator should hand off to the
            # DB connector using credentials the customer provides separately.
            logger.info(f"RDS sampling requires DB credentials: {store.display_name}")
            return []
        return []

    def _sample_dynamodb(self, store: DataStore, sample_size: int) -> List[Field]:
        ddb = self.session.client("dynamodb")
        try:
            response = ddb.scan(
                TableName=store.display_name,
                Limit=sample_size,
            )
        except ClientError as e:
            logger.error(f"DynamoDB scan failed for {store.display_name}: {e}")
            return []

        # DynamoDB is schemaless; collect all keys seen + sample values per key
        fields_map: dict[str, list] = {}
        for item in response.get("Items", []):
            for key, value in item.items():
                # DynamoDB returns typed values like {"S": "hello"}
                actual = self._ddb_value(value)
                if actual is not None:
                    fields_map.setdefault(key, []).append(str(actual))

        return [
            Field(name=name, sample_values=values[:sample_size])
            for name, values in fields_map.items()
        ]

    def _ddb_value(self, typed_val: dict):
        """Unwrap DynamoDB typed value to plain Python."""
        if "S" in typed_val: return typed_val["S"]
        if "N" in typed_val: return typed_val["N"]
        if "BOOL" in typed_val: return typed_val["BOOL"]
        return None

    def _sample_s3(self, store: DataStore, sample_size: int) -> List[Field]:
        """Sample structured files in an S3 bucket as per-column Fields.

        Reads the first 8 KB of each object and delegates parsing to
        extract_columns(), which handles CSV, TSV, NDJSON, and JSON-array
        formats.  Unsupported formats fall back to raw lines.
        Binary-only formats (Parquet, Avro, images) are skipped.
        """
        s3 = self.session.client("s3")
        bucket = store.display_name

        try:
            response = s3.list_objects_v2(Bucket=bucket, MaxKeys=50)
        except ClientError as e:
            logger.error(f"S3 list failed for {bucket}: {e}")
            return []

        _BINARY_EXTS = (".parquet", ".avro", ".orc", ".png", ".jpg", ".jpeg",
                        ".gif", ".pdf", ".zip", ".gz", ".tar")

        fields = []
        for obj in response.get("Contents", [])[:10]:  # sample up to 10 objects
            key = obj["Key"]
            if key.lower().endswith(_BINARY_EXTS):
                continue
            try:
                body = s3.get_object(Bucket=bucket, Key=key, Range="bytes=0-8191")
                content = body["Body"].read()
                object_fields = extract_columns(content, key, sample_size=sample_size)
                fields.extend(object_fields)
            except ClientError:
                continue
        return fields
