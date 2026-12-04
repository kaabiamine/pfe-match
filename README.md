# 🎓 PFE Match

**An AI assistant that reads the PFE catalogs of Tunisian companies for you, finds the final-year internship topics that fit your CV, and helps you apply.**

### 🌐 [Try it live: d2h6phvyl37vxq.cloudfront.net](https://d2h6phvyl37vxq.cloudfront.net)

> Click **"Essayer avec un CV d'exemple"** to test without a CV. 1,428 PFE topics from 78 company catalogs.

![Architecture](docs/architecture.png)

---

## 🎯 The problem

In Tunisia, every engineering, master's and bachelor's student has to complete a **PFE (Projet de Fin d'Études)**, a final-year internship that is required to graduate. Finding the right topic is harder than it should be:

- **Topics are scattered.** Companies and research labs publish them in **"PFE books"**: PDF catalogs of 20 to 50 pages each, spread across company websites, school websites, job boards and LinkedIn posts.
- **Reading them all takes hours.** A student has to open dozens of PDFs and read every topic to find the few that match their skills.
- **Choosing badly is costly.** Some companies only accept a limited number of topic choices per candidate, so applying to the wrong ones means a lost opportunity.
- **Competition is high.** Popular PFE offers receive many applications per position, so each application needs to be well targeted.

**Who has this problem:** final-year students looking for their PFE, often while also handling their courses and exams.

---

## 💡 What I built

PFE Match is a web application that turns hours of manual searching into a few seconds:

1. 📄 **The student uploads their CV** (PDF, Word, PNG or JPG) on a static web page.
2. 🔍 **The assistant searches every PFE catalog** for topics that match the student's profile, **by meaning, not just keywords** (for example, "React" matches "front-end web development").
3. ⭐ **It returns the 5 best topics**, each with:
   - a **match score**,
   - a short **explanation** of why it fits the student,
   - the **missing skills** to work on before the interview,
   - **how to apply** to that company.
4. ✍️ **It drafts a cover letter** tailored to the chosen topic.

---

## 🔍 Why not just use existing tools?

AI job matching already exists, including on large Tunisian job portals. PFE Match focuses on what they do not cover well:

| | Job portals | PFE Match |
|---|---|---|
| Searches the **PDF catalogs** (PFE books) of companies and labs | ❌ | ✅ |
| Helps **choose strategically** when the number of applications is limited | ❌ | ✅ |
| Explains **why** a topic fits and **which skills are missing** | Rarely | ✅ |
| Drafts a **cover letter** for the specific topic | Rarely | ✅ |

---

## 🏗️ How it works

The architecture is **100% serverless** on AWS.

**① Ingestion (each time a new catalog is added)**
1. The PFE catalogs (PDF) are uploaded to **Amazon S3**.
2. **Amazon Bedrock Knowledge Bases** splits them into chunks, **Amazon Titan Text Embeddings V2** turns each chunk into a vector, and the vectors are stored in **Amazon S3 Vectors**.

**② Request (when a student uploads a CV)**

3. The student opens the site through **Amazon CloudFront**, which serves the static page from **Amazon S3**.
4. The page sends the CV to **Amazon API Gateway** (`POST /match`), which invokes **AWS Lambda**.
5. Lambda queries the **Knowledge Base**, which retrieves the topics closest to the CV by semantic similarity.
6. Lambda sends the topics and the CV to **Amazon Nova 2 Lite**. The model ranks the topics, explains each match and drafts the cover letter.
7. The top 5 topics are returned to the page as JSON.

| Component | Service |
|---|---|
| Web page | HTML / CSS / JavaScript on Amazon S3 + CloudFront |
| API | Amazon API Gateway + AWS Lambda (Python) |
| Semantic search (RAG) | Amazon Bedrock Knowledge Bases |
| Embeddings | Amazon Titan Text Embeddings V2 |
| Vector store | Amazon S3 Vectors |
| Ranking, explanations, cover letter | Amazon Nova 2 Lite |

---

## 🧠 Technical choices

- **RAG instead of fine-tuning.** Catalogs change every year. With RAG, adding a new catalog only requires a sync, sources can be cited, and the cost stays very low. Fine-tuning would need retraining for every update.
- **S3 Vectors instead of OpenSearch Serverless.** For a small number of documents, S3 Vectors costs far less and has no always-on compute.
- **Nova 2 Lite instead of a frontier model.** Matching and explaining topics does not require the most powerful model. Nova 2 Lite offers the best quality/cost ratio for this task.
- **Static page + API instead of a Python UI.** The front end is fully serverless and contains **no AWS credentials**. All the AI logic stays in Lambda.
- **Privacy by design.** The CV is read in the browser and only its text is sent. Nothing is stored. Bedrock Guardrails (masking phone numbers, emails and addresses) is ready in the code and planned.

---

## 🔒 Responsible AI and privacy

- CVs are **processed and not stored** after the analysis.
- **Nothing is stored**: no database, no logs of CV content.
- Answers are **grounded in the catalogs** (RAG), which limits hallucinations.
- PFE Match **recommends; the student decides.**
- Only **publicly published** catalogs are used.

---

## 📁 Documentation

| Mission | Status | Docs |
|---|---|---|
| 1. Data + Knowledge Base | ✅ Done | [Data](docs/data.md) · [AWS setup](docs/aws-setup.md) · [Prompts](docs/prompts.md) |
| 2. Lambda, API and website | ✅ Online | [Mission 2](docs/mission-2.md) |
| Next: tests with students | 🔄 In progress | |

Code: [`lambda/`](lambda) (backend) · [`web/`](web) (website) · [`scripts/`](scripts) (data quality check, topic count).

---

## 📊 Results

**Data, Knowledge Base and backend**

| Metric | Value |
|---|---|
| Catalogs collected | 89 |
| Catalogs uploaded / indexed | 79 (2,048 pages) / 78 |
| PFE topics searchable | 1,428 |
| Time to get the top 5 | 5 to 7 s |
| Test questions (prompt v2) | 2 good, 2 partial, 0 wrong |
| Invented topics in the "no match" test | 0 |

Example (question: *"Quels sujets de PFE conviennent à un profil Python et machine learning ?"*):

![Answer example](docs/images/10-test-answer-python-ml.png)

Details: [prompts.md](docs/prompts.md#tests-prompt-v2).

---

## ⚠️ Limitations

- Only covers the catalogs that have been added to the system.
- Scanned PDFs (images without text) are not supported yet.
- Matching quality depends on how clearly the CV and the topics are written.

---

## 🗺️ Roadmap

- [ ] Alerts when a new catalog matches a student's profile
- [ ] Support for scanned PDFs
- [ ] Arabic and Tunisian Arabic (derja) interface
- [ ] Interview preparation questions for each topic

---

## 👤 Author

**Amine Kaabi** · [GitHub](https://github.com/kaabiamine) · Preparing AWS Certified AI Practitioner
