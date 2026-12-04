"""
PFE Match - controle qualite des PFE books (PDF).

Usage :
    pip install pypdf
    python pfe_check.py "C:\\chemin\\vers\\le\\dossier\\des\\pdf"

Resultat :
    - pfe_check_report.csv  : une ligne par fichier
    - un resume affiche dans le terminal
"""

import csv
import hashlib
import re
import sys
from pathlib import Path

from pypdf import PdfReader

MIN_CHARS_PER_PAGE = 100   # en dessous : probablement un scan (pas de texte lisible)
MAX_SIZE_MB = 50           # limite de taille par fichier pour la Knowledge Base
YEAR_PATTERN = re.compile(r"20(1[5-9]|2[0-9])")


def file_hash(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def guess_year(name: str, text: str) -> str:
    years = YEAR_PATTERN.findall(name) or YEAR_PATTERN.findall(text[:3000])
    return max(("20" + y for y in years), default="")


def check_pdf(path: Path) -> dict:
    row = {
        "fichier": path.name,
        "taille_mo": round(path.stat().st_size / (1024 * 1024), 2),
        "pages": "",
        "caracteres_par_page": "",
        "annee_probable": "",
        "statut": "",
        "remarque": "",
        "hash": file_hash(path),
    }
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                pass
        pages = len(reader.pages)
        sample = reader.pages[: min(pages, 5)]
        text = "".join((p.extract_text() or "") for p in sample)
        chars_per_page = len(text.strip()) // max(len(sample), 1)
        row.update(
            pages=pages,
            caracteres_par_page=chars_per_page,
            annee_probable=guess_year(path.name, text),
        )
        if chars_per_page < MIN_CHARS_PER_PAGE:
            row.update(statut="A_ECARTER", remarque="peu ou pas de texte (scan ?)")
        elif row["taille_mo"] > MAX_SIZE_MB:
            row.update(statut="A_VERIFIER", remarque=f"plus de {MAX_SIZE_MB} Mo")
        else:
            row.update(statut="OK")
    except Exception as exc:
        row.update(statut="A_ECARTER", remarque=f"illisible : {type(exc).__name__}")
    return row


def main() -> None:
    if len(sys.argv) != 2:
        print('Usage : python pfe_check.py "chemin\\du\\dossier"')
        sys.exit(1)

    folder = Path(sys.argv[1])
    pdfs = sorted(p for p in folder.rglob("*") if p.suffix.lower() == ".pdf")
    if not pdfs:
        print("Aucun PDF trouve dans ce dossier.")
        sys.exit(1)

    rows, seen = [], {}
    for i, pdf in enumerate(pdfs, 1):
        print(f"[{i}/{len(pdfs)}] {pdf.name}")
        row = check_pdf(pdf)
        if row["hash"] in seen:
            row.update(statut="DOUBLON", remarque=f"identique a {seen[row['hash']]}")
        else:
            seen[row["hash"]] = pdf.name
        rows.append(row)

    out = Path("pfe_check_report.csv")
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)

    counts = {}
    for r in rows:
        counts[r["statut"]] = counts.get(r["statut"], 0) + 1
    total_pages = sum(r["pages"] for r in rows if isinstance(r["pages"], int) and r["statut"] == "OK")

    print("\n===== RESUME =====")
    print(f"Fichiers analyses : {len(rows)}")
    for statut, n in sorted(counts.items()):
        print(f"  {statut:<11} : {n}")
    print(f"Pages dans les fichiers OK : {total_pages}")
    print(f"Rapport ecrit dans : {out.resolve()}")


if __name__ == "__main__":
    main()
