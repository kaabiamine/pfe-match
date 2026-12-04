import json
import os
import re
import unicodedata

import boto3
from botocore.exceptions import ClientError

KB_ID = os.environ["KB_ID"]
MODEL_ID = os.environ["MODEL_ID"]
GUARDRAIL_ID = os.environ.get("GUARDRAIL_ID", "")
GUARDRAIL_VERSION = os.environ.get("GUARDRAIL_VERSION", "DRAFT")

MIN_CV_CHARS = 200      # shorter = not a real CV
MAX_IMAGE_BYTES = 3_500_000   # Lambda payload limit is 6 MB (base64 adds ~33 %)
IMAGE_FORMATS = {"png", "jpeg"}
MAX_CV_CHARS = 12000    # longer CVs are cut (cost control)
NUM_RESULTS = 15        # chunks retrieved from the Knowledge Base
TOP_N = 5

bedrock = boto3.client("bedrock-runtime")
kb = boto3.client("bedrock-agent-runtime")

HEADERS = {"Content-Type": "application/json"}

PROFILE_PROMPT = """Tu analyses le CV d'un étudiant tunisien qui cherche un PFE.
Réponds UNIQUEMENT avec un objet JSON valide, sans texte autour :
{
  "competences": ["toutes les technologies, outils et notions cités, y compris dans les projets et stages"],
  "domaines": ["..."],
  "niveau": "licence | master | ingénieur | non précisé",
  "requete": "une phrase de recherche (30 mots max) décrivant les sujets de PFE idéaux"
}
N'invente rien qui ne soit pas dans le CV."""

MATCH_PROMPT = """Tu es l'assistant de PFE Match. Tu reçois le profil d'un étudiant et des
extraits de catalogues de PFE, chacun avec son fichier source.

Règles :
- Utilise UNIQUEMENT les extraits fournis. N'invente jamais un sujet, une entreprise,
  une technologie ou un contact.
- Donne une adresse e-mail ou un lien seulement s'il figure mot pour mot dans le MÊME
  extrait que le sujet. Sinon écris "Non précisé dans le catalogue".
- Si l'entreprise n'est pas écrite dans l'extrait, déduis-la du nom du fichier source
  (format "PFE Book - 2027 - <Entreprise>.pdf").
- Choisis au maximum {top_n} sujets, les plus pertinents pour le profil. Varie les
  entreprises si possible. Si aucun sujet ne correspond, renvoie une liste vide.
- competences_demandees : copie-les depuis l'extrait du sujet, JAMAIS depuis le profil.
- match_score : de 0 à 100, selon le recouvrement réel entre le profil et le sujet.
- Réponds en français.

Réponds UNIQUEMENT avec un objet JSON valide, sans texte autour :
{{
  "sujets": [
    {{
      "titre": "...",
      "entreprise": "...",
      "match_score": 0,
      "pourquoi": "une phrase",
      "competences_demandees": ["..."],
      "comment_postuler": "... ou Non précisé dans le catalogue",
      "source": "nom du fichier source"
    }}
  ]
}}"""

OCR_PROMPT = """Cette image est un CV. Recopie tout son texte, fidèlement, en texte brut,
dans l'ordre de lecture. N'ajoute rien, ne résume pas, ne commente pas.
Si l'image n'est pas un CV ou ne contient pas de texte lisible, réponds uniquement : AUCUN_TEXTE"""

LETTER_PROMPT = """Tu rédiges une lettre de motivation courte (200 mots max), en français,
pour une candidature à un sujet de PFE. Appuie-toi UNIQUEMENT sur le CV et le sujet
fournis. N'invente aucune expérience. Laisse [Nom] et [Coordonnées] comme
emplacements à compléter. Réponds uniquement avec le texte de la lettre."""


class GuardrailBlocked(Exception):
    pass


class BadRequest(Exception):
    pass


def respond(status, body):
    return {"statusCode": status, "headers": HEADERS,
            "body": json.dumps(body, ensure_ascii=False)}


def read_body(event):
    """Accepts API Gateway events (body = JSON string) and direct console tests."""
    if "body" not in event:
        return event
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        import base64
        body = base64.b64decode(body).decode("utf-8")
    return json.loads(body)


def ask_nova(system_prompt, user_text, max_tokens, image=None):
    content = [{"text": user_text}]
    if image:
        content.insert(0, {"image": image})
    kwargs = {
        "modelId": MODEL_ID,
        "system": [{"text": system_prompt}],
        "messages": [{"role": "user", "content": content}],
        "inferenceConfig": {"temperature": 0, "maxTokens": max_tokens},
    }
    if GUARDRAIL_ID:
        kwargs["guardrailConfig"] = {"guardrailIdentifier": GUARDRAIL_ID,
                                     "guardrailVersion": GUARDRAIL_VERSION}
    response = bedrock.converse(**kwargs)
    if response.get("stopReason") == "guardrail_intervened":
        raise GuardrailBlocked()
    return response["output"]["message"]["content"][0]["text"]


def simplify(text):
    """'Compétences_Demandées' -> 'competences_demandees' (accents and case removed)."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower().strip()


def has_skill(skill, student_skills, cv_text):
    """True if any alternative of a skill ("TensorFlow/PyTorch") is in the CV or the profile."""
    for alternative in re.split(r"/|,| ou ", skill):
        alternative = simplify(alternative)
        if not alternative:
            continue
        if alternative in cv_text:
            return True
        for owned in student_skills:
            if len(owned) >= 2 and re.search(r"\b" + re.escape(owned) + r"\b", alternative):
                return True
    return False


def clean_topic(topic, student_skills, cv_text):
    """Fixes key names and computes missing skills in code (more reliable than the model)."""
    topic = {simplify(key): value for key, value in topic.items()}
    demanded = topic.get("competences_demandees") or []
    owned = [simplify(skill) for skill in student_skills]
    cv = simplify(cv_text)
    topic["competences_manquantes"] = [s for s in demanded if not has_skill(s, owned, cv)]
    return topic


def parse_json(text):
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("Le modèle n'a pas renvoyé de JSON")
    return json.loads(match.group(0))


def search_catalogs(query):
    response = kb.retrieve(
        knowledgeBaseId=KB_ID,
        retrievalQuery={"text": query},
        retrievalConfiguration={"vectorSearchConfiguration": {"numberOfResults": NUM_RESULTS}},
    )
    extracts = []
    for i, result in enumerate(response["retrievalResults"], start=1):
        uri = result.get("location", {}).get("s3Location", {}).get("uri", "")
        source = uri.rsplit("/", 1)[-1] or "inconnu"
        extracts.append(f"[Extrait {i}] Source : {source}\n{result['content']['text']}")
    return extracts


def match(cv_text):
    profile = parse_json(ask_nova(PROFILE_PROMPT, cv_text, 600))
    extracts = search_catalogs(profile.get("requete") or cv_text[:1000])
    if not extracts:
        return {"profil": profile, "sujets": []}

    user_text = ("PROFIL DE L'ÉTUDIANT :\n" + json.dumps(profile, ensure_ascii=False)
                 + "\n\nEXTRAITS DES CATALOGUES :\n\n" + "\n\n".join(extracts))
    result = parse_json(ask_nova(MATCH_PROMPT.format(top_n=TOP_N), user_text, 3000))
    skills = profile.get("competences") or []
    topics = [clean_topic(t, skills, cv_text) for t in result.get("sujets", []) if isinstance(t, dict)]
    topics = sorted(topics, key=lambda t: t.get("match_score", 0), reverse=True)[:TOP_N]
    return {"profil": profile, "sujets": topics}


def read_image(body):
    """CV sent as an image (PNG/JPG photo or scanned PDF page): Nova reads the text."""
    import base64
    fmt = (body.get("image_format") or "").lower().replace("jpg", "jpeg")
    if fmt not in IMAGE_FORMATS:
        raise BadRequest("Format d'image non pris en charge (PNG ou JPG).")
    try:
        data = base64.b64decode(body["cv_image"], validate=True)
    except (ValueError, TypeError):
        raise BadRequest("Image illisible.")
    if len(data) > MAX_IMAGE_BYTES:
        raise BadRequest("Image trop lourde (3,5 Mo maximum).")
    text = ask_nova(OCR_PROMPT, "Transcris ce CV.", 2500,
                    image={"format": fmt, "source": {"bytes": data}}).strip()
    return "" if "AUCUN_TEXTE" in text else text


def letter(cv_text, topic):
    user_text = ("SUJET :\n" + json.dumps(topic, ensure_ascii=False)
                 + "\n\nCV :\n" + cv_text)
    return {"lettre": ask_nova(LETTER_PROMPT, user_text, 800)}


def lambda_handler(event, context):
    try:
        body = read_body(event)
    except (ValueError, UnicodeDecodeError):
        return respond(400, {"error": "Corps de requête invalide (JSON attendu)."})

    try:
        cv_text = (body.get("cv_text") or "").strip()
        if not cv_text and body.get("cv_image"):
            cv_text = read_image(body)
        if len(cv_text) < MIN_CV_CHARS:
            return respond(400, {"error": "Le CV ne contient pas assez de texte lisible "
                                          f"(minimum {MIN_CV_CHARS} caractères)."})
        cv_text = cv_text[:MAX_CV_CHARS]

        if body.get("action") == "letter":
            topic = body.get("topic")
            if not isinstance(topic, dict):
                return respond(400, {"error": "Sujet manquant pour la lettre."})
            return respond(200, letter(cv_text, topic))
        result = match(cv_text)
        result["cv_text"] = cv_text   # lets the page reuse the text for the letter
        return respond(200, result)
    except BadRequest as error:
        return respond(400, {"error": str(error)})
    except GuardrailBlocked:
        return respond(422, {"error": "Contenu refusé par les règles de sécurité."})
    except (ClientError, ValueError) as error:
        print(f"ERROR: {error!r}")
        return respond(502, {"error": "Le service d'IA n'a pas pu répondre. Réessayez."})
