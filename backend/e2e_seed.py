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

REGION = "ap-south-1"
SUFFIX = str(int(time.time()))[-8:]
BUCKET = f"dpdp-scout-e2e-{SUFFIX}"
TABLE  = f"dpdp-scout-e2e-users"

# 20 rows of obviously-fake Indian PII
ROWS = [
    {"id": "1",  "full_name": "Rajesh Kumar",       "aadhaar_number": "2345 6789 0123", "pan_number": "ABCDE1234F", "mobile": "9876543210", "email": "rajesh.kumar@mailtest.in",    "address": "12 MG Road, Bengaluru 560001"},
    {"id": "2",  "full_name": "Priya Sharma",        "aadhaar_number": "3456 7890 1234", "pan_number": "BCDEF2345G", "mobile": "8765432109", "email": "priya.sharma@mailtest.in",    "address": "34 Linking Road, Mumbai 400050"},
    {"id": "3",  "full_name": "Amit Patel",          "aadhaar_number": "4567 8901 2345", "pan_number": "CDEFG3456H", "mobile": "7654321098", "email": "amit.patel@mailtest.in",      "address": "56 Park Street, Kolkata 700016"},
    {"id": "4",  "full_name": "Sunita Verma",        "aadhaar_number": "5678 9012 3456", "pan_number": "DEFGH4567I", "mobile": "9543210987", "email": "sunita.verma@mailtest.in",    "address": "78 Anna Salai, Chennai 600002"},
    {"id": "5",  "full_name": "Vikram Singh",        "aadhaar_number": "6789 0123 4567", "pan_number": "EFGHI5678J", "mobile": "9432109876", "email": "vikram.singh@mailtest.in",    "address": "90 Connaught Place, Delhi 110001"},
    {"id": "6",  "full_name": "Meera Nair",          "aadhaar_number": "7890 1234 5678", "pan_number": "FGHIJ6789K", "mobile": "9321098765", "email": "meera.nair@mailtest.in",      "address": "23 Marine Drive, Kochi 682031"},
    {"id": "7",  "full_name": "Arjun Reddy",         "aadhaar_number": "8901 2345 6789", "pan_number": "GHIJK7890L", "mobile": "9210987654", "email": "arjun.reddy@mailtest.in",     "address": "45 Banjara Hills, Hyderabad 500034"},
    {"id": "8",  "full_name": "Kavitha Menon",       "aadhaar_number": "9012 3456 7890", "pan_number": "HIJKL8901M", "mobile": "9109876543", "email": "kavitha.menon@mailtest.in",   "address": "67 Residency Road, Bengaluru 560025"},
    {"id": "9",  "full_name": "Rohit Joshi",         "aadhaar_number": "2109 8765 4321", "pan_number": "IJKLM9012N", "mobile": "8998765432", "email": "rohit.joshi@mailtest.in",     "address": "89 FC Road, Pune 411004"},
    {"id": "10", "full_name": "Deepa Gupta",         "aadhaar_number": "3210 9876 5432", "pan_number": "JKLMN0123O", "mobile": "8887654321", "email": "deepa.gupta@mailtest.in",     "address": "11 Civil Lines, Jaipur 302006"},
    {"id": "11", "full_name": "Sanjay Mishra",       "aadhaar_number": "4321 0987 6543", "pan_number": "KLMNO1234P", "mobile": "8776543210", "email": "sanjay.mishra@mailtest.in",   "address": "22 Hazratganj, Lucknow 226001"},
    {"id": "12", "full_name": "Ananya Das",          "aadhaar_number": "5432 1098 7654", "pan_number": "LMNOP2345Q", "mobile": "8665432109", "email": "ananya.das@mailtest.in",      "address": "33 Salt Lake, Kolkata 700064"},
    {"id": "13", "full_name": "Karthik Raman",       "aadhaar_number": "6543 2109 8765", "pan_number": "MNOPQ3456R", "mobile": "8554321098", "email": "karthik.raman@mailtest.in",   "address": "44 Velachery, Chennai 600042"},
    {"id": "14", "full_name": "Pooja Agarwal",       "aadhaar_number": "7654 3210 9876", "pan_number": "NOPQR4567S", "mobile": "8443210987", "email": "pooja.agarwal@mailtest.in",   "address": "55 Vastrapur, Ahmedabad 380015"},
    {"id": "15", "full_name": "Rahul Bose",          "aadhaar_number": "8765 4321 0987", "pan_number": "OPQRS5678T", "mobile": "8332109876", "email": "rahul.bose@mailtest.in",      "address": "66 Sector 17, Chandigarh 160017"},
    {"id": "16", "full_name": "Lakshmi Iyer",        "aadhaar_number": "9876 5432 1098", "pan_number": "PQRST6789U", "mobile": "8221098765", "email": "lakshmi.iyer@mailtest.in",    "address": "77 Koregaon Park, Pune 411001"},
    {"id": "17", "full_name": "Manoj Tiwari",        "aadhaar_number": "2987 6543 2109", "pan_number": "QRSTU7890V", "mobile": "9810987654", "email": "manoj.tiwari@mailtest.in",    "address": "88 Indiranagar, Bengaluru 560038"},
    {"id": "18", "full_name": "Nisha Pillai",        "aadhaar_number": "3098 7654 3210", "pan_number": "RSTUV8901W", "mobile": "9709876543", "email": "nisha.pillai@mailtest.in",    "address": "99 Panjim, Goa 403001"},
    {"id": "19", "full_name": "Gaurav Saxena",       "aadhaar_number": "4209 8765 4321", "pan_number": "STUVW9012X", "mobile": "9608765432", "email": "gaurav.saxena@mailtest.in",   "address": "111 Karol Bagh, Delhi 110005"},
    {"id": "20", "full_name": "Divya Krishnamurthy", "aadhaar_number": "5320 9876 5432", "pan_number": "TUVWX0123Y", "mobile": "9507654321", "email": "divya.km@mailtest.in",        "address": "222 Jubilee Hills, Hyderabad 500033"},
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
