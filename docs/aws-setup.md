# ☁️ AWS setup (Mission 1: data + Knowledge Base)

Region: **us-east-1**.
The account ID is written `<account-id>` in this documentation.

## Architecture

![Architecture](architecture.png)

> Source: [`architecture.drawio`](architecture.drawio) (open it with [draw.io](https://app.diagrams.net)).

Mission 1 covers the **ingestion** part: S3 → Bedrock Knowledge Base → Titan Embeddings V2 → S3 Vectors.

## 1. Account security
- Root user protected with **MFA**, then used only for billing.
- Daily work with an **IAM user** (`amine-admin`) with MFA.
- **AWS Budgets** alert to avoid surprise costs.

## 2. S3 bucket: `pfe-match-catalogs`
- 79 PDFs uploaded (517.5 MB), no folder structure.
- **Block all public access: enabled.** Only Bedrock reads the bucket, through its service role.

| Upload | Public access blocked |
|---|---|
| ![](images/02-s3-upload-79-files.png) | ![](images/03-s3-block-public-access.png) |

## 3. Knowledge Base: `pfe-match-kb`

| Setting | Value | Why |
|---|---|---|
| Data source | Amazon S3 (`pfe-match`) | Catalogs are PDFs in S3 |
| Parser | Bedrock default parser | Text PDFs only, free |
| Chunking | **Semantic**: buffer 1, max 500 tokens, threshold 95 % | One chunk ≈ one PFE topic, not a cut in the middle of a topic |
| Embeddings | **Titan Text Embeddings V2**, 1024 dims, float | Multilingual (French), cheap |
| Vector store | **Amazon S3 Vectors** (quick create) | A few cents per month. OpenSearch Serverless costs ~$700/month minimum |
| Service role | Created by Bedrock (least privilege) | No manual keys |
| Deletion policy | DELETE | Removing a PDF from S3 removes it from the KB at the next sync |

⚠️ The embedding model, vector store and chunking strategy **cannot be changed** after creation.

| Embeddings | Semantic chunking | S3 Vectors |
|---|---|---|
| ![](images/04-kb-embeddings-titan-v2.png) | ![](images/05-kb-semantic-chunking.png) | ![](images/06-kb-s3-vectors.png) |

![KB created](images/07-kb-created.png)

## 4. Sync (ingestion)

| Sync | Scanned | Added | Modified | Failed |
|---|---|---|---|---|
| 1st | 79 | 71 | 0 | 8 |
| 2nd | 79 | 0 | 7 | 1 |

![Sync history](images/08-kb-sync-history.png)

**Problem:** 8 documents failed on the first sync.
**Diagnosis** with the AWS CLI (CloudShell):

```bash
aws bedrock-agent list-knowledge-base-documents \
  --knowledge-base-id <kb-id> --data-source-id <data-source-id> \
  --query "documentDetails[?status!='INDEXED'].[identifier.s3.uri,status,statusReason]" \
  --output table
```

The reason was `The server encountered an internal error`: a temporary error on the AWS side (semantic chunking sends many embedding calls at once), not a problem with the files.
**Fix:** a second sync. Syncs are **incremental**, so only the failed files were processed again. 7 of 8 were indexed.

> Each time a PDF is added, changed or deleted in S3, the data source must be synced again.

## Next missions
- **Mission 2:** Lambda (Python, boto3) calling `RetrieveAndGenerate` with the prompt in [`prompts.md`](prompts.md).
- **Mission 3:** API Gateway (CORS, throttling, quota) + static page on S3 + CloudFront.
- **Mission 4:** Guardrails, tests with students, demo.
