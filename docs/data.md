# 📚 Data: PFE catalogs

## Source
89 public PFE books (2026–2027 catalogs) from Tunisian companies, collected from a shared Drive (~400 MB).
The PDFs are **not** stored in this repository (see `.gitignore`).

## Quality check
Before uploading anything, every PDF is checked by [`scripts/pfe_check.py`](../scripts/pfe_check.py):

| Check | Rule | Result |
|---|---|---|
| Readable text | < 100 characters per page on the first 5 pages → scanned image | `A_ECARTER` |
| Duplicates | same MD5 hash | `DOUBLON` |
| Size | > 50 MB | `A_VERIFIER` |

```bash
pip install pypdf
python scripts/pfe_check.py "path/to/catalogs"
# → pfe_check_report.csv + summary
```

![Script summary](images/01-pfe-check-summary.png)

## Funnel

| Step | Files |
|---|---|
| Downloaded | 89 |
| Set aside (8 scans, 1 duplicate, 1 > 50 MB) | −10 |
| Uploaded to S3 (2,048 pages, 517.5 MB) | 79 |
| **Indexed in the Knowledge Base** | **78** |

## Known limitations
- **8 scanned catalogs** are excluded: the default parser only reads text. Possible fix later: OCR (Amazon Textract) or a foundation-model parser.
- **1 catalog** still fails to index after two syncs. To investigate later.
- The company name is not always written inside each topic. The prompt falls back on the file name (`PFE Book - 2027 - <Company>.pdf`).
