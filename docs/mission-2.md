# 🚀 Mission 2: Lambda, API and website

From the Knowledge Base of [mission 1](aws-setup.md) to a public website:
**CloudFront + S3 → API Gateway → Lambda → Bedrock (Knowledge Base + Nova 2 Lite).**

Live site: **https://d2h6phvyl37vxq.cloudfront.net**

## 1. IAM role of the Lambda (least privilege)

`pfe-match-lambda-role` has two policies:

| Policy | Allows |
|---|---|
| `AWSLambdaBasicExecutionRole` (AWS managed) | Writing logs to CloudWatch |
| `pfe-match-bedrock-access` (inline, [`lambda/iam-policy.json`](../lambda/iam-policy.json)) | Querying **this** Knowledge Base and invoking **Nova 2 Lite only** |

No access keys anywhere: the Lambda gets temporary credentials from its role.
The global inference profile can run the model in any region, so the policy allows the profile and the foundation model in every region.

![IAM role](images/12-iam-lambda-role.png)

## 2. Lambda `pfe-match-api` (Python 3.13)

Code: [`lambda/lambda_function.py`](../lambda/lambda_function.py). Settings are environment variables, not hard-coded:

| Variable | Value |
|---|---|
| `KB_ID` | Knowledge Base ID |
| `MODEL_ID` | ARN of the Nova 2 Lite global inference profile |
| `GUARDRAIL_ID`, `GUARDRAIL_VERSION` | Optional, not set yet. Guardrails is supported by the code and planned |

![Environment variables](images/13-lambda-env-vars.png)

### From v1 to v2: why the pipeline changed

**v1** called `retrieve_and_generate` (retrieval + generation in one call). It worked, but:
- the model never sees the **file name** of a chunk, so 3 topics out of 5 had "company not specified";
- the answer was Markdown text, while the website needs **JSON**.

![v1 test](images/14-lambda-test-v1.png)

**v2** controls each step:

```
CV text ──▶ ① Nova: profile (skills, domains, short search query)
           ──▶ ② KB.retrieve: 15 chunks + source file name of each chunk
                  ──▶ ③ Nova: top 5 topics as JSON
                         ──▶ ④ Code: missing skills = required skills − CV skills
```

| Problem seen in testing | Fix |
|---|---|
| The whole CV as a search query drowns the search | Step ① turns the CV into a short, focused query |
| Company missing | Each chunk is sent with its source file name |
| JSON keys sometimes with accents (`competences_demandées`) | Keys normalized in code |
| Missing skills wrong (empty, or listing skills the student has) | **Computed in code**, not by the model. Alternatives (`TensorFlow/PyTorch`) and the full CV text are checked |
| Required skills copied from the CV instead of the topic | Prompt rule: copy them from the chunk, never from the profile |
| Application link taken from another topic | Prompt rule: e-mail or link only if it is in the **same** chunk |

> Lesson: what can be computed deterministically is computed by code. The model understands and writes; the code counts and compares.

### Other features
- **Cover letter**: `{"action": "letter", "cv_text": ..., "topic": {...}}`.
- **CV as an image** (PNG/JPG photo or scanned PDF page): Nova 2 Lite reads the image, then the normal pipeline runs. Max 3.5 MB.
- **Input checks**: 200 to 12,000 characters of CV text, clear 400 errors, 422 if Guardrails blocks, 502 if Bedrock fails.

### Request and response

```bash
curl -s -X POST "$API/match" -H "Content-Type: application/json" \
  -d '{"cv_text":"Étudiant ingénieur… Python, PyTorch, FastAPI…"}'
```

```json
{
  "profil": {"competences": ["Python", "PyTorch", "FastAPI"], "domaines": ["IA"], "niveau": "ingénieur", "requete": "…"},
  "sujets": [{
    "titre": "Développement d'un modèle OCR et d'extraction intelligente",
    "entreprise": "2N Solution",
    "match_score": 92,
    "pourquoi": "…",
    "competences_demandees": ["Python", "PyTorch", "OpenCV", "PaddleOCR / Tesseract", "FastAPI"],
    "competences_manquantes": ["OpenCV", "PaddleOCR / Tesseract"],
    "comment_postuler": "…",
    "source": "PFE Book - 2027 - 2N Solution.pdf"
  }]
}
```

Average duration: 5 to 7 seconds (two model calls), 92 MB of memory used.

## 3. API Gateway `pfe-match-http-api` (HTTP API)

| Setting | Value | Why |
|---|---|---|
| Route | `POST /match` → Lambda (payload v2.0) | The only entry point |
| Stage | `$default`, auto-deploy | One environment is enough for now |
| Throttling | Rate 1 req/s, burst 2 | Anti-spam: extra requests get `429` before reaching Lambda or Bedrock |
| CORS | Origin = the CloudFront domain only, method `POST`, header `content-type` | Other websites cannot use the API from their visitors' browsers |

HTTP API instead of REST API: simpler and cheaper. The trade-off: no usage plans or daily quotas, so cost control relies on throttling, `maxTokens` and the AWS budget.

| Route | Throttling |
|---|---|
| ![](images/15-api-route-post-match.png) | ![](images/16-api-throttling.png) |

CORS configured with the AWS CLI:

```bash
aws apigatewayv2 update-api --api-id <api-id> \
  --cors-configuration AllowOrigins="https://<distribution>.cloudfront.net",AllowMethods="POST",AllowHeaders="content-type",MaxAge=300
```

## 4. Website: S3 + CloudFront

- Single page: [`web/index.html`](../web/index.html), no framework, no build step.
- The CV is read **in the browser**: PDF with pdf.js, Word with mammoth.js. Only the text is sent. Photos and scanned PDFs are resized to JPEG and read by Nova.
- Bucket `pfe-match-web-kaabi`: **public access blocked**. Only CloudFront can read it, through **Origin Access Control (OAC)** and a bucket policy limited to this distribution.
- CloudFront **free plan** ($0/month), HTTPS, default root object `index.html`, WAF protections included in the plan.
- Model output is HTML-escaped before display (no script injection).

![CloudFront](images/17-cloudfront-free-plan.png)

Updating the site:

```bash
aws s3 cp index.html s3://pfe-match-web-kaabi/index.html
aws cloudfront create-invalidation --distribution-id <distribution-id> --paths "/*"
```

## 5. Number of topics: 1,428

[`scripts/count_topics.py`](../scripts/count_topics.py) runs in CloudShell. For each **indexed** catalog it extracts the text, asks Nova 2 Lite to list the topic titles, removes duplicates, then publishes `stats.json` to the website bucket. The page reads it to show the total.

Result: **1,428 topics in 78 catalogs**, for about 469k input tokens and 28k output tokens.

## Problems solved

| Symptom | Cause | Fix |
|---|---|---|
| `ParamValidationError: modelArn … min length 1` | `MODEL_ID` environment variable empty | Copied the ARN of the inference profile |
| API works with `curl`, `Failed to fetch` in the browser | 1. CORS form not saved: preflight `OPTIONS` without CORS headers. 2. Page opened as `file://` sends `Origin: null` | 1. CORS set with the AWS CLI. 2. Page served over HTTP(S) |
| CloudFront `403 AccessDenied` | Object uploaded as `index (2).html` (Windows renamed the download) | `aws s3 mv` to `index.html` + invalidation. OAC, bucket policy and root object checked with the CLI first |
| A CV PDF gives 0 characters | The PDF is an image (screenshot) | The page now sends it to Nova as an image |

## Next
- End-to-end tests with students, then results in the README.
- Later: Bedrock **Guardrails** to mask personal data (phone, e-mail, address) before it reaches the model. The code already supports it through two environment variables.
