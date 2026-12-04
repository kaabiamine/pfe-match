"""Counts the PFE topics in every indexed catalog and publishes stats.json for the website.

Run once in AWS CloudShell (and again each time catalogs are added):
    pip3 install --user pypdf
    python3 count_topics.py

Cost: about 1 to 1.5 million input tokens with Nova 2 Lite (well under 1 USD).
"""
import io
import json
import re
import time
import unicodedata
from datetime import date

import boto3
from botocore.config import Config
from pypdf import PdfReader

REGION = "us-east-1"
CATALOG_BUCKET = "pfe-match-catalogs"
WEB_BUCKET = "pfe-match-web-kaabi"
DISTRIBUTION_ID = "E1U3QE094RZMH4"
KB_ID = "KKQPLNQLQ4"
DATA_SOURCE_ID = "ZF2CSIMNIB"
LAMBDA_NAME = "pfe-match-api"
CHUNK_CHARS = 60_000     # text sent to the model per call

config = Config(region_name=REGION, retries={"max_attempts": 8, "mode": "adaptive"})
s3 = boto3.client("s3", config=config)
bedrock = boto3.client("bedrock-runtime", config=config)
agent = boto3.client("bedrock-agent", config=config)
lambda_client = boto3.client("lambda", config=config)

PROMPT = """Voici un extrait d'un catalogue de PFE (stages de fin d'études) publié par une entreprise.
Liste le titre de CHAQUE sujet de PFE proposé dans cet extrait.
Un sujet = une offre de stage précise, avec un titre. Ignore la présentation de l'entreprise,
les valeurs, les témoignages, les contacts et les sommaires.
Réponds UNIQUEMENT avec un objet JSON : {"titres": ["...", "..."]}
S'il n'y a aucun sujet dans l'extrait : {"titres": []}"""


def simplify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def indexed_catalogs():
    """Only the catalogs the Knowledge Base really indexed (what students can search)."""
    keys, token = [], None
    while True:
        kwargs = {"knowledgeBaseId": KB_ID, "dataSourceId": DATA_SOURCE_ID, "maxResults": 100}
        if token:
            kwargs["nextToken"] = token
        page = agent.list_knowledge_base_documents(**kwargs)
        for doc in page["documentDetails"]:
            if doc["status"] == "INDEXED":
                uri = doc["identifier"]["s3"]["uri"]
                keys.append(uri.split(f"s3://{CATALOG_BUCKET}/", 1)[1])
        token = page.get("nextToken")
        if not token:
            return sorted(keys)


def pdf_chunks(key):
    body = s3.get_object(Bucket=CATALOG_BUCKET, Key=key)["Body"].read()
    pages = [(p.extract_text() or "") for p in PdfReader(io.BytesIO(body)).pages]
    chunks, current = [], ""
    for text in pages:
        if len(current) + len(text) > CHUNK_CHARS and current:
            chunks.append(current)
            current = ""
        current += text + "\n"
    if current.strip():
        chunks.append(current)
    return chunks


def titles_in(chunk, model_id, usage):
    response = bedrock.converse(
        modelId=model_id,
        system=[{"text": PROMPT}],
        messages=[{"role": "user", "content": [{"text": chunk}]}],
        inferenceConfig={"temperature": 0, "maxTokens": 4000},
    )
    usage["input"] += response["usage"]["inputTokens"]
    usage["output"] += response["usage"]["outputTokens"]
    text = response["output"]["message"]["content"][0]["text"]
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return []
    try:
        return [t for t in json.loads(match.group(0)).get("titres", []) if isinstance(t, str) and t.strip()]
    except json.JSONDecodeError:
        return []


def main():
    model_id = lambda_client.get_function_configuration(FunctionName=LAMBDA_NAME)["Environment"]["Variables"]["MODEL_ID"]
    keys = indexed_catalogs()
    print(f"{len(keys)} catalogues indexés. Comptage en cours…\n")

    usage = {"input": 0, "output": 0}
    details = []
    for n, key in enumerate(keys, start=1):
        unique = {}
        try:
            for chunk in pdf_chunks(key):
                for title in titles_in(chunk, model_id, usage):
                    unique.setdefault(simplify(title), title.strip())
        except Exception as error:  # one bad catalog must not stop the whole count
            print(f"[{n}/{len(keys)}] {key}: ERREUR {error!r}")
            continue
        details.append({"catalogue": key, "sujets": len(unique)})
        print(f"[{n}/{len(keys)}] {len(unique):>3} sujets  {key}")
        time.sleep(0.2)

    total = sum(d["sujets"] for d in details)
    stats = {
        "total_sujets": total,
        "catalogues": len(details),
        "date": date.today().isoformat(),
        "methode": "Titres de sujets extraits par Amazon Nova 2 Lite, dédoublonnés par catalogue",
        "details": details,
    }
    s3.put_object(Bucket=WEB_BUCKET, Key="stats.json", Body=json.dumps(stats, ensure_ascii=False, indent=2).encode(),
                  ContentType="application/json; charset=utf-8", CacheControl="max-age=300")
    boto3.client("cloudfront").create_invalidation(
        DistributionId=DISTRIBUTION_ID,
        InvalidationBatch={"Paths": {"Quantity": 1, "Items": ["/stats.json"]}, "CallerReference": str(time.time())})

    print(f"\nTOTAL : {total} sujets dans {len(details)} catalogues")
    print(f"Tokens : {usage['input']:,} en entrée, {usage['output']:,} en sortie")
    print(f"stats.json publié sur s3://{WEB_BUCKET}/stats.json")


if __name__ == "__main__":
    main()
