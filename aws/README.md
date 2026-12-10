# Solar AI Assistant — AWS storage layer

Serverless storage tier for Solar AI Assistant, defined as infrastructure
as code with AWS SAM (`template.yaml`) and implemented in Python 3.12
Lambda handlers (`src/handlers/`). The ML/agent service (FastAPI +
LangGraph + PyTorch, see [`../README.md`](../README.md)) stays where it
is; this stack gives it durable cloud storage:

- **Panel images** upload straight from the client to a private S3
  bucket via short-lived presigned URLs — image bytes never pass
  through Lambda or API Gateway.
- **Inspection records** (label, confidence, severity, status, report)
  persist in DynamoDB, queryable by review status, newest first.

> **Status: code + tests complete, not yet deployed.** Everything here
> is verified locally with moto-mocked AWS (22 tests) and structural
> template validation. Deployment needs an AWS account — steps below.
> No claim of a live AWS deployment is made until `sam deploy` has run
> against a real account.

## Architecture

```mermaid
flowchart LR
    Client["Browser UI / api service"] -->|"POST /uploads/presign"| APIGW["API Gateway<br/>HTTP API"]
    APIGW --> Presign["Lambda: presign<br/>Python 3.12, arm64"]
    APIGW --> Insp["Lambda: inspections<br/>Python 3.12, arm64"]
    Presign -->|"presigned PUT URL<br/>(15 min, 1 key, 1 type)"| Client
    Client -->|"PUT image bytes"| S3[("S3 bucket (private)<br/>panel-images/YYYY/MM/DD/…<br/>AES256, versioning, lifecycle")]
    Insp --> DDB[("DynamoDB PAY_PER_REQUEST<br/>PK inspection_id<br/>GSI status + created_at")]
    Presign -.-> CW["CloudWatch Logs (14d)<br/>+ error / 5xx alarms → SNS"]
    Insp -.-> CW
```

| Piece | Choice | Why |
|---|---|---|
| API | API Gateway **HTTP API** | Cheaper/simpler than REST API; payload format 2.0 |
| Compute | Lambda Python 3.12, arm64, 256 MB | boto3 in runtime; arm64 is cheaper per ms |
| Images | S3 private bucket, presigned PUT | No public access; URL bound to key + content type (+ length when given), 15-min expiry, 10 MB cap enforced in handler |
| Records | DynamoDB on-demand + GSI | No capacity planning; review queue = `status` query, no scan |
| IAM | Per-function least privilege | Presign can only `s3:PutObject` under `panel-images/*`; inspections only Put/Get/Query/Scan on the one table + its index |
| Observability | Explicit log groups (14-day retention), X-Ray tracing, alarms on Lambda errors + API 5xx, optional SNS email | Bounded log cost; failures surface instead of rotting |
| Data safety | S3 versioning + lifecycle expiry (90d default), DynamoDB PITR + SSE | Recoverable deletes; old images don't accumulate forever |

### API

| Route | Body / params | Returns |
|---|---|---|
| `POST /uploads/presign` | `{"content_type": "image/jpeg", "content_length": 204800}` | `{upload_url, image_key, method, headers, expires_in_seconds}` |
| `POST /inspections` | `{inspection_id, label, confidence, severity, status?, image_key?, …}` | `201 {inspection}`; `409` if the id already exists (conditional write) |
| `GET /inspections?status=pending_review&limit=25` | status optional | `{count, status_filter, items}` newest first |
| `GET /inspections/{inspection_id}` | — | `{inspection}` or `404` |

Validation mirrors the api service: labels `clean|dust|crack|hotspot`,
confidence 0–1, severities `LOW|MEDIUM|HIGH|CRITICAL`, statuses
`pending_review|approved|rejected|auto_accepted`. Errors are structured
(`{"error": {"code", "message"}}`); stack traces go to CloudWatch only.

**Auth note:** the template deliberately attaches no authorizer — the
Node gateway is the authenticated entry point in the main stack. Before
exposing this API publicly, add a JWT or Lambda authorizer (or API keys
+ usage plan) and tighten the CORS `*` origins to the real UI origin.

## Integration with the api service

`api/app/aws_storage.py` is the optional, env-gated bridge. With AWS
disabled (default) the api uses SQLite + local disk exactly as before.
After deploying this stack, set on the api service:

```bash
AWS_STORAGE_ENABLED=true
AWS_REGION=ap-south-1
SOLAR_AI_S3_BUCKET=<ImagesBucketName stack output>
SOLAR_AI_DYNAMODB_TABLE=<InspectionsTableName stack output>
```

Each inspection then also uploads its image to S3 and mirrors the record
to DynamoDB (best-effort: an AWS failure is logged, never fails the
inspection; SQLite stays the source of truth). `/health` reports
`"aws_storage": {"mode": "aws", …}` vs `{"mode": "local"}`. Credentials
come from boto3's standard chain (task/instance role, SSO, or local
profile) — never from code or committed env files.

## Deploy

Prerequisites: an AWS account, [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html),
and credentials configured (`aws configure` / SSO) for a principal that
can create Lambda/API Gateway/S3/DynamoDB/IAM/CloudWatch resources.

```bash
cd aws
sam validate --lint          # template check against AWS
sam build
sam deploy --guided          # first time; samconfig.toml has defaults
# subsequent deploys: sam deploy
```

Defaults in `samconfig.toml`: stack `solar-ai-assistant-aws`, region
`ap-south-1` (Mumbai), `CAPABILITY_IAM`, changeset confirmation on.
Parameters: `StageName` (dev|prod), `LogRetentionDays`,
`ImageRetentionDays`, `AlarmEmail` (optional; confirm the SNS
subscription email AWS sends).

Smoke test after deploy (use the `ApiUrl` stack output):

```bash
API=https://<api-id>.execute-api.ap-south-1.amazonaws.com/prod
curl -s -X POST "$API/uploads/presign" -H 'content-type: application/json' \
  -d '{"content_type":"image/jpeg","content_length":4}'
curl -s -X POST "$API/inspections" -H 'content-type: application/json' \
  -d '{"inspection_id":"insp-smoke00001","label":"dust","confidence":0.91,"severity":"LOW"}'
curl -s "$API/inspections?status=pending_review"
```

## Cost / free-tier notes

Everything is pay-per-use with no idle cost: Lambda (1M requests +
400k GB-s free/month, always-free tier), HTTP API (~$1/million
requests), DynamoDB on-demand (25 GB storage free tier; per-request
billing beyond), S3 (5 GB free for 12 months on new accounts, then
~$0.023/GB-month), CloudWatch (3 alarms free; logs 5 GB free). At demo
traffic this stack costs effectively **$0**; the main cost risk is
image storage growth, bounded by the lifecycle expiry rule. Set an AWS
Budget alert on the account anyway — good hygiene, two minutes.

## Teardown

```bash
sam delete --stack-name solar-ai-assistant-aws --region ap-south-1
```

Note: CloudFormation cannot delete a non-empty S3 bucket — empty the
images bucket first (`aws s3 rm s3://<bucket> --recursive`, including
versions if versioning retained any), then re-run `sam delete`.

## Tests (no AWS account needed)

```bash
cd aws
python3 -m venv .venv && .venv/bin/pip install -r tests/requirements.txt requests
.venv/bin/python -m pytest tests/ -q
```

22 tests: handler behaviour against moto-mocked S3/DynamoDB (including
actually PUTting bytes through a presigned URL and reading them back,
conditional-write 409s, GSI list-by-status, validation matrix), the
api-side `aws_storage` mirror + env gating, and structural validation
of `template.yaml` (resources, routes, IAM scoping, bucket/table
safety). Sample invoke events live in `events/` for `sam local invoke`.
