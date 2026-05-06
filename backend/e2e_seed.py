"""
Seeds fake Indian PII data into S3 and DynamoDB for the final e2e smoke test.
Prints the bucket name and table name so the caller can use them.
"""
import boto3
import csv
import io
import json
import sys
import time

from app.classifiers.validators import generate_valid_aadhaar

REGION = "ap-south-1"
SUFFIX = str(int(time.time()))[-8:]
BUCKET = f"dpdp-scout-e2e-{SUFFIX}"
TABLE  = f"dpdp-scout-e2e-users"

# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------
# IMPORTANT: All values here MUST satisfy their respective recognizers'
# validators (Verhoeff for Aadhaar, GSTIN base-36 checksum, PAN 4th-letter
# entity code, etc.). Otherwise the recognizers correctly drop the matches
# and competing recognizers claim them — see the May 2026 AWS smoke test
# that surfaced this by misclassifying invalid Aadhaars as IND_HFR_ID.
#
# How to add rows:
#   - Aadhaar: append an 11-digit prefix to AADHAAR_PREFIXES below; the
#     Verhoeff check digit is appended automatically. First digit must be 2-9.
#   - PAN: 5 letters + 4 digits + 1 letter, with the 4th letter restricted
#     to PFCHATBLJG (entity-type codes per income-tax spec). 'P' = Person —
#     use that for individual rows.
#   - Mobile: 10 digits, first digit 6-9 (Indian mobile prefix).

# 20 distinct 11-digit Aadhaar prefixes; check digit appended at module load.
AADHAAR_PREFIXES = [
    "23456789012", "34567890123", "45678901234", "56789012345", "67890123456",
    "78901234567", "89012345678", "90123456780", "21098765432", "32109876543",
    "43210987654", "54321098765", "65432109876", "76543210987", "87654321098",
    "98765432109", "29876543210", "30987654321", "42098765432", "53209876543",
]
AADHAARS = [generate_valid_aadhaar(p) for p in AADHAAR_PREFIXES]


def _spaced_aadhaar(a: str) -> str:
    """Render a 12-digit Aadhaar in the canonical XXXX XXXX XXXX format."""
    return f"{a[:4]} {a[4:8]} {a[8:]}"


# 20 PANs — 5 letters + 4 digits + 1 letter, 4th char = 'P' (Person, the
# only entity code that makes sense for individual users).
PANS = [
    "ABCPE1234F", "BCDPF2345G", "CDEPG3456H", "DEFPH4567I", "EFGPI5678J",
    "FGHPJ6789K", "GHIPK7890L", "HIJPL8901M", "IJKPM9012N", "JKLPN0123O",
    "KLMPO1234P", "LMNPP2345Q", "MNOPQ3456R", "NOPPR4567S", "OPQPS5678T",
    "PQRPT6789U", "QRSPU7890V", "RSTPV8901W", "STUPW9012X", "TUVPX0123Y",
]

# 20 Indian mobile numbers (10 digits, leading 6-9).
MOBILES = [
    "9876543210", "8765432109", "7654321098", "9543210987", "9432109876",
    "9321098765", "9210987654", "9109876543", "8998765432", "8887654321",
    "8776543210", "8665432109", "8554321098", "8443210987", "8332109876",
    "8221098765", "9810987654", "9709876543", "9608765432", "9507654321",
]

NAMES = [
    "Rajesh Kumar", "Priya Sharma", "Amit Patel", "Sunita Verma", "Vikram Singh",
    "Meera Nair", "Arjun Reddy", "Kavitha Menon", "Rohit Joshi", "Deepa Gupta",
    "Sanjay Mishra", "Ananya Das", "Karthik Raman", "Pooja Agarwal", "Rahul Bose",
    "Lakshmi Iyer", "Manoj Tiwari", "Nisha Pillai", "Gaurav Saxena", "Divya Krishnamurthy",
]

EMAILS = [
    "rajesh.kumar@mailtest.in", "priya.sharma@mailtest.in", "amit.patel@mailtest.in",
    "sunita.verma@mailtest.in", "vikram.singh@mailtest.in", "meera.nair@mailtest.in",
    "arjun.reddy@mailtest.in", "kavitha.menon@mailtest.in", "rohit.joshi@mailtest.in",
    "deepa.gupta@mailtest.in", "sanjay.mishra@mailtest.in", "ananya.das@mailtest.in",
    "karthik.raman@mailtest.in", "pooja.agarwal@mailtest.in", "rahul.bose@mailtest.in",
    "lakshmi.iyer@mailtest.in", "manoj.tiwari@mailtest.in", "nisha.pillai@mailtest.in",
    "gaurav.saxena@mailtest.in", "divya.km@mailtest.in",
]

ADDRESSES = [
    "12 MG Road, Bengaluru 560001", "34 Linking Road, Mumbai 400050",
    "56 Park Street, Kolkata 700016", "78 Anna Salai, Chennai 600002",
    "90 Connaught Place, Delhi 110001", "23 Marine Drive, Kochi 682031",
    "45 Banjara Hills, Hyderabad 500034", "67 Residency Road, Bengaluru 560025",
    "89 FC Road, Pune 411004", "11 Civil Lines, Jaipur 302006",
    "22 Hazratganj, Lucknow 226001", "33 Salt Lake, Kolkata 700064",
    "44 Velachery, Chennai 600042", "55 Vastrapur, Ahmedabad 380015",
    "66 Sector 17, Chandigarh 160017", "77 Koregaon Park, Pune 411001",
    "88 Indiranagar, Bengaluru 560038", "99 Panjim, Goa 403001",
    "111 Karol Bagh, Delhi 110005", "222 Jubilee Hills, Hyderabad 500033",
]

ROWS = [
    {
        "id": str(i + 1),
        "full_name": NAMES[i],
        "aadhaar_number": _spaced_aadhaar(AADHAARS[i]),
        "pan_number": PANS[i],
        "mobile": MOBILES[i],
        "email": EMAILS[i],
        "address": ADDRESSES[i],
    }
    for i in range(20)
]

def seed_s3():
    s3 = boto3.client("s3", region_name=REGION)
    s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
    # Block public access
    s3.put_public_access_block(Bucket=BUCKET, PublicAccessBlockConfiguration={
        "BlockPublicAcls": True, "IgnorePublicAcls": True,
        "BlockPublicPolicy": True, "RestrictPublicBuckets": True,
    })
    # Write CSV
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=ROWS[0].keys())
    writer.writeheader()
    writer.writerows(ROWS)
    s3.put_object(Bucket=BUCKET, Key="users/pii_data.csv", Body=buf.getvalue().encode())
    print(f"S3: s3://{BUCKET}/users/pii_data.csv ({len(ROWS)} rows)", flush=True)

def seed_dynamodb():
    ddb = boto3.client("dynamodb", region_name=REGION)
    # Create table
    try:
        ddb.create_table(
            TableName=TABLE,
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            BillingMode="PAY_PER_REQUEST",
        )
        waiter = ddb.get_waiter("table_exists")
        waiter.wait(TableName=TABLE)
    except ddb.exceptions.ResourceInUseException:
        print(f"DynamoDB: table {TABLE} already exists, reusing", flush=True)
    # Put items
    res = boto3.resource("dynamodb", region_name=REGION)
    table = res.Table(TABLE)
    with table.batch_writer() as batch:
        for row in ROWS:
            batch.put_item(Item=row)
    print(f"DynamoDB: {TABLE} ({len(ROWS)} items)", flush=True)

if __name__ == "__main__":
    print(f"Seeding test data...", flush=True)
    seed_s3()
    seed_dynamodb()
    # Output JSON for the caller
    result = {"bucket": BUCKET, "table": TABLE}
    print(f"SEED_RESULT:{json.dumps(result)}", flush=True)
