"""
Base scanner abstraction.

All cloud/service scanners implement this interface. Keeps the
rest of the system agnostic to AWS vs GCP vs Azure.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional
from enum import Enum


class DataStoreType(str, Enum):
    S3_BUCKET = "s3_bucket"
    RDS_INSTANCE = "rds_instance"
    RDS_TABLE = "rds_table"
    DYNAMODB_TABLE = "dynamodb_table"
    REDSHIFT_TABLE = "redshift_table"
    # Expand: GCS_BUCKET, BIGQUERY_TABLE, AZURE_BLOB, etc.


@dataclass
class DataStore:
    """Represents a discovered data store (a bucket, a DB, a table, etc.)"""
    store_type: DataStoreType
    identifier: str           # ARN, URI, or other unique ID
    display_name: str
    region: Optional[str] = None
    metadata: dict = field(default_factory=dict)
    # Encryption + access state — critical for DPDP "reasonable safeguards"
    is_encrypted: Optional[bool] = None
    is_publicly_accessible: Optional[bool] = None
    discovered_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class Field:
    """A field/column within a data store."""
    name: str
    data_type: Optional[str] = None
    sample_values: List[str] = field(default_factory=list)
    row_count: Optional[int] = None


@dataclass
class ScanFinding:
    """A single finding: 'column X in store Y contains PII of type Z'."""
    data_store: DataStore
    field_name: str
    entity_type: str              # e.g., "IND_AADHAAR"
    confidence: float
    sensitivity: str              # HIGH / MEDIUM / LOW
    estimated_records: Optional[int] = None
    evidence: dict = field(default_factory=dict)  # why we think this is PII


class BaseScanner(ABC):
    """Every scanner discovers data stores and returns them for classification."""

    @abstractmethod
    def list_data_stores(self) -> List[DataStore]:
        """Enumerate all data stores this scanner can see."""
        raise NotImplementedError

    @abstractmethod
    def sample_fields(self, store: DataStore, sample_size: int = 100) -> List[Field]:
        """Get a sample of fields/columns + sample values from a store."""
        raise NotImplementedError
