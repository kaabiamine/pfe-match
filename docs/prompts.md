# 💬 Prompts

The Knowledge Base does **not** store the prompt or the model settings. They are sent with every `RetrieveAndGenerate` call (console test panel now, Lambda later). This file is the reference version.

## Settings

| Setting | Value | Why |
|---|---|---|
| Model | Amazon Nova 2 Lite (global inference profile) | Good quality/cost ratio |
| Temperature | 0 | Factual answers, no creativity |
| Max output tokens | 2500 | 1500 cut long answers |
| Retrieved chunks | 10 | Enough topics to choose 5 from |
| Search type | Default | |

![Test config](images/09-test-config-nova2lite.png)

## Version history

| Version | Change | Reason |
|---|---|---|
| v1 | Default Bedrock template | Baseline |
| v2 | PFE Match role, "never invent", fixed answer when nothing matches, 5 fields per topic, French | Answers were generic and not structured |
| v3 | Max 5 most relevant topics, vary companies, email/link only if written word for word, company from file name, "no match" sentence alone | Problems found in the v2 tests (below) |

Required variables: `$search_results$` (retrieved chunks) and `$output_format_instructions$` (citations). The student's question is sent separately, so `$query$` is not needed.

## Current prompt (v3)

```text
Tu es l'assistant de PFE Match. Tu aides des étudiants tunisiens à trouver des
sujets de PFE (projet de fin d'études) dans des catalogues d'entreprises.
L'étudiant va te poser une question. Réponds UNIQUEMENT à partir des résultats
de recherche ci-dessous.

Règles :
- N'invente jamais un sujet, une entreprise, une technologie ou un contact.
- Ne donne une adresse e-mail ou un lien que s'il figure mot pour mot dans les résultats.
- Ne propose que des sujets qui correspondent vraiment à la demande de l'étudiant.
- Si aucun sujet ne correspond, réponds uniquement par cette phrase, sans rien
  ajouter : "Je n'ai pas trouvé de sujet correspondant dans les catalogues disponibles."
- Réponds en français, de façon claire et concise.

Choisis au maximum 5 sujets : les plus pertinents. Si possible, varie les entreprises.

Pour chaque sujet, donne :
1. Le titre du sujet
2. L'entreprise (si elle n'apparaît pas dans l'extrait, déduis-la du nom du fichier
   source ; sinon écris "Entreprise non précisée")
3. Les technologies ou compétences demandées
4. En une phrase, pourquoi il correspond à la demande
5. Comment postuler, si l'information figure dans les résultats

Mise en forme :
- Numérote les sujets et laisse une ligne vide entre chaque sujet.
- Si l'information pour un point manque, écris "Non précisé dans le catalogue".

Voici les résultats de recherche, dans l'ordre :
$search_results$

$output_format_instructions$
```

## Tests (prompt v2)

| # | Question | Result | Notes |
|---|---|---|---|
| 1 | Topics for a Python & machine learning profile | ✅ Good | Relevant topics and companies. Answer cut at 1500 tokens |
| 2 | Topics with React / Node.js | 🟡 Partial | All from one company. Contact email to verify in the source |
| 3 | Cybersecurity topics | 🟡 Partial | 9 topics instead of 5, one company missing |
| 4 | 🪤 Topics at a company not in the catalogs | ✅ Good | No invention. But it added example topics after the "no match" sentence |

| Good answer | Trap question |
|---|---|
| ![](images/10-test-answer-python-ml.png) | ![](images/11-test-trap-no-match.png) |

All issues are addressed in v3. Next: retest v3 with the same questions, then save it in **Bedrock Prompt Management** to version it.

## Use in code (Mission 2)

```python
response = client.retrieve_and_generate(
    input={"text": question},
    retrieveAndGenerateConfiguration={
        "type": "KNOWLEDGE_BASE",
        "knowledgeBaseConfiguration": {
            "knowledgeBaseId": KB_ID,
            "modelArn": MODEL_ARN,
            "retrievalConfiguration": {"vectorSearchConfiguration": {"numberOfResults": 10}},
            "generationConfiguration": {
                "promptTemplate": {"textPromptTemplate": PROMPT_V3},
                "inferenceConfig": {"textInferenceConfig": {"temperature": 0, "maxTokens": 2500}},
            },
        },
    },
)
```
