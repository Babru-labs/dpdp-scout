import type { Connection, ConnectionDetail, ScanComplete, ScanListItem } from "./api";

export const DEMO_SCAN: ScanComplete = {
  scan_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5e",
  status: "complete",
  started_at: "2026-04-25T08:42:10.000Z",
  completed_at: "2026-04-25T08:42:18.400Z",
  duration_seconds: 8.4,
  compliance_score: {
    score: 77,
    grade: "B",
    summary:
      "3 compliance gaps identified across 2 data stores. Encryption controls are absent on S3 and DynamoDB. Aadhaar-specific data protections are required under the DPDP Act and UIDAI regulations — immediate remediation recommended before your next audit.",
  },
  summary: {
    data_stores_scanned: 2,
    findings_count: 12,
    gaps_count: 3,
    critical_gaps: 0,
    high_gaps: 2,
  },
  findings: [
    { store: "dpdp-scout-smoke2-yj2t7jb3/users/pii_data.csv", store_type: "s3",       field: "aadhaar_number", entity_type: "IND_AADHAAR",    sensitivity: "HIGH",   confidence: 1.00, evidence: {} },
    { store: "dpdp-scout-smoke2-yj2t7jb3/users/pii_data.csv", store_type: "s3",       field: "pan_number",     entity_type: "IND_PAN",        sensitivity: "HIGH",   confidence: 1.00, evidence: {} },
    { store: "dpdp-scout-smoke2-yj2t7jb3/users/pii_data.csv", store_type: "s3",       field: "mobile",         entity_type: "IND_PHONE",      sensitivity: "MEDIUM", confidence: 1.00, evidence: {} },
    { store: "dpdp-scout-smoke2-yj2t7jb3/users/pii_data.csv", store_type: "s3",       field: "full_name",      entity_type: "PERSON",         sensitivity: "MEDIUM", confidence: 0.50, evidence: {} },
    { store: "dpdp-scout-smoke2-yj2t7jb3/users/pii_data.csv", store_type: "s3",       field: "email",          entity_type: "EMAIL_ADDRESS",  sensitivity: "MEDIUM", confidence: 1.00, evidence: {} },
    { store: "dpdp-scout-smoke2-yj2t7jb3/users/pii_data.csv", store_type: "s3",       field: "address",        entity_type: "LOCATION",       sensitivity: "LOW",    confidence: 0.85, evidence: {} },
    { store: "dpdp-scout-smoke2-users",    store_type: "dynamodb",  field: "aadhaar_number", entity_type: "IND_AADHAAR",    sensitivity: "HIGH",   confidence: 1.00, evidence: {} },
    { store: "dpdp-scout-smoke2-users",    store_type: "dynamodb",  field: "pan_number",     entity_type: "IND_PAN",        sensitivity: "HIGH",   confidence: 1.00, evidence: {} },
    { store: "dpdp-scout-smoke2-users",    store_type: "dynamodb",  field: "mobile",         entity_type: "IND_PHONE",      sensitivity: "MEDIUM", confidence: 1.00, evidence: {} },
    { store: "dpdp-scout-smoke2-users",    store_type: "dynamodb",  field: "full_name",      entity_type: "PERSON",         sensitivity: "MEDIUM", confidence: 0.50, evidence: {} },
    { store: "dpdp-scout-smoke2-users",    store_type: "dynamodb",  field: "user_id",        entity_type: "PERSON",         sensitivity: "LOW",    confidence: 0.85, evidence: {} },
    { store: "dpdp-scout-smoke2-users",    store_type: "dynamodb",  field: "email",          entity_type: "EMAIL_ADDRESS",  sensitivity: "MEDIUM", confidence: 1.00, evidence: {} },
  ],
  gaps: [
    {
      rule_id: "DPDP-AADHAAR-01",
      title: "Aadhaar numbers stored without enhanced protections",
      description:
        "Aadhaar identification numbers were detected in 2 data stores. The DPDP Act and UIDAI regulations mandate additional safeguards for Aadhaar data beyond standard PII protections, including access logging, purpose limitation, and mandatory anonymisation after use.",
      dpdp_citation: "DPDP Act §8(1)  ·  UIDAI Regulations §9",
      severity: "high",
      affected_resources: [
        "s3://dpdp-scout-smoke2-yj2t7jb3/users/pii_data.csv",
        "dynamodb://dpdp-scout-smoke2-users",
      ],
      remediation:
        "1. Implement field-level encryption for Aadhaar columns using AWS KMS.\n2. Enable AWS CloudTrail to log all access to tables and objects containing Aadhaar data.\n3. Evaluate whether Aadhaar storage is necessary or can be replaced with a tokenised reference.\n4. Establish a documented data retention and anonymisation policy aligned with UIDAI guidelines.",
    },
    {
      rule_id: "DPDP-008-4-A",
      title: "Personal data stored without encryption at rest",
      description:
        "2 data stores containing personal data lack server-side encryption. The DPDP Act mandates reasonable security safeguards for personal data, which regulators have consistently interpreted to include encryption at rest for any data containing sensitive personal identifiers.",
      dpdp_citation: "DPDP Act §8(4)",
      severity: "high",
      affected_resources: [
        "s3://dpdp-scout-smoke2-yj2t7jb3",
        "dynamodb://dpdp-scout-smoke2-users",
      ],
      remediation:
        "1. Enable S3 default bucket encryption using SSE-KMS (customer-managed keys preferred for sensitive data).\n2. Enable DynamoDB encryption at rest via AWS KMS.\n3. Enforce encryption via AWS Config managed rule s3-bucket-server-side-encryption-enabled.\n4. Document the encryption configuration in your DPDP compliance register.",
    },
    {
      rule_id: "DPDP-006-01",
      title: "Personal data in untagged stores — purpose limitation risk",
      description:
        "Data stores containing personal data carry no purpose tags or classification labels. Without documented purpose metadata, demonstrating DPDP compliance with purpose limitation and data minimisation principles is difficult during regulatory audits.",
      dpdp_citation: "DPDP Act §6(1)",
      severity: "medium",
      affected_resources: [
        "s3://dpdp-scout-smoke2-yj2t7jb3",
        "dynamodb://dpdp-scout-smoke2-users",
      ],
      remediation:
        "1. Tag all data stores with: DataClassification=PII, DataPurpose=<use-case>, DataOwner=<team>, RetentionDays=<number>.\n2. Implement mandatory tagging via AWS Config rules to enforce compliance on new resources.\n3. Document the lawful basis and specific purpose for each PII category stored in your data processing register.",
    },
  ],
  errors: [],
};

export const DEMO_CONNECTION_DETAIL: ConnectionDetail = {
  connection_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5a",
  name: "Prod — ap-south-1",
  external_id: "abc123def456ghi789jkl012mno345pqr678stu9",
  region: "ap-south-1",
  role_arn: "arn:aws:iam::123456789012:role/DPDPScoutScanner",
  status: "verified",
  verified_at: "2026-04-24T12:00:00.000Z",
  last_scanned_at: "2026-04-25T08:42:10.000Z",
  created_at: "2026-04-20T10:00:00.000Z",
  launch_stack_url: null,
  scans: [
    {
      scan_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5e",
      status: "complete",
      started_at: "2026-04-25T08:42:10.000Z",
      compliance_score: 77,
      compliance_grade: "B",
      findings_count: 12,
      gaps_count: 3,
      duration_seconds: 8.4,
    },
    {
      scan_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5f",
      status: "complete",
      started_at: "2026-04-24T14:15:00.000Z",
      compliance_score: 91,
      compliance_grade: "A",
      findings_count: 4,
      gaps_count: 1,
      duration_seconds: 11.2,
    },
  ],
};

export const DEMO_CONNECTION_LIST: Connection[] = [
  {
    connection_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5a",
    name: "Prod — ap-south-1",
    external_id: "abc123def456ghi789jkl012mno345pqr678stu9",
    region: "ap-south-1",
    status: "verified",
    verified_at: "2026-04-24T12:00:00.000Z",
    last_scanned_at: "2026-04-25T08:42:10.000Z",
    launch_stack_url: null,
  },
  {
    connection_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5b",
    name: "Staging — ap-south-1",
    external_id: "xyz789abc012def345ghi678jkl901mno234pqr5",
    region: "ap-south-1",
    status: "verified",
    verified_at: "2026-04-23T09:00:00.000Z",
    last_scanned_at: "2026-04-24T14:15:00.000Z",
    launch_stack_url: null,
  },
  {
    connection_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5c",
    name: "Dev — us-east-1",
    external_id: "mno345pqr678stu901vwx234yza567bcd890efg1",
    region: "us-east-1",
    status: "pending",
    verified_at: null,
    last_scanned_at: null,
    launch_stack_url: null,
  },
  {
    connection_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5d",
    name: "Legacy — ap-south-1",
    external_id: "pqr678stu901vwx234yza567bcd890efg123hij4",
    region: "ap-south-1",
    status: "failed",
    verified_at: null,
    last_scanned_at: null,
    launch_stack_url: null,
  },
];

export const DEMO_SCAN_LIST: ScanListItem[] = [
  {
    scan_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5e",
    status: "complete",
    started_at: "2026-04-25T08:42:10.000Z",
    connection_name: "Prod — ap-south-1",
    compliance_score: 77,
    compliance_grade: "B",
    findings_count: 12,
    gaps_count: 3,
    duration_seconds: 8.4,
  },
  {
    scan_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b5f",
    status: "complete",
    started_at: "2026-04-24T14:15:00.000Z",
    connection_name: "Staging — ap-south-1",
    compliance_score: 91,
    compliance_grade: "A",
    findings_count: 4,
    gaps_count: 1,
    duration_seconds: 11.2,
  },
  {
    scan_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b60",
    status: "running",
    started_at: "2026-04-25T09:01:30.000Z",
    connection_name: "Dev — us-east-1",
    compliance_score: null,
    compliance_grade: null,
    findings_count: 0,
    gaps_count: 0,
    duration_seconds: null,
  },
  {
    scan_id: "019dc3cc-f62f-7b26-82b4-77eb62e28b61",
    status: "failed",
    started_at: "2026-04-23T22:05:45.000Z",
    connection_name: "Legacy — ap-south-1",
    compliance_score: null,
    compliance_grade: null,
    findings_count: 0,
    gaps_count: 0,
    duration_seconds: null,
  },
];
