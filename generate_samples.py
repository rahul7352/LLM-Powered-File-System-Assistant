"""Create sample resumes (TXT, DOCX, PDF) in ./resumes for testing."""
from pathlib import Path


def make_pdf(path: Path, lines: list[str]) -> None:
    """Write a minimal single-page text PDF (no extra dependencies)."""
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = "BT /F1 12 Tf 72 720 Td 16 TL " + " T* ".join(f"({esc(l)}) Tj" for l in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = "%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    path.write_bytes(out.encode("latin-1"))


def make_docx(path: Path, lines: list[str]) -> None:
    from docx import Document

    doc = Document()
    doc.add_heading(lines[0], level=1)
    for line in lines[1:]:
        doc.add_paragraph(line)
    doc.save(str(path))


RESUMES = {
    "john_doe.pdf": ["John Doe", "Data Engineer, 5 years of experience",
                     "Skills: Python, SQL, Airflow, AWS", "Built ETL pipelines in Python processing 2M rows daily."],
    "jane_smith.docx": ["Jane Smith", "Backend Developer, 7 years of experience",
                        "Skills: Java, Spring Boot, Kafka, PostgreSQL", "Led a team of 4 building payment microservices."],
    "alex_lee.txt": ["Alex Lee", "ML Engineer, 3 years of experience",
                     "Skills: python, PyTorch, scikit-learn, Docker", "Deployed recommendation models serving 50k users."],
    "priya_nair.pdf": ["Priya Nair", "Frontend Developer, 4 years of experience",
                       "Skills: JavaScript, React, TypeScript, CSS", "Rebuilt a dashboard that cut load time by 40 percent."],
    "sam_wilson.txt": ["Sam Wilson", "DevOps Engineer, 6 years of experience",
                       "Skills: Kubernetes, Terraform, Bash, Azure", "Automated deployments for 30 services."],
}

if __name__ == "__main__":
    folder = Path(__file__).parent / "resumes"
    folder.mkdir(exist_ok=True)
    for name, lines in RESUMES.items():
        p = folder / name
        if p.suffix == ".pdf":
            make_pdf(p, lines)
        elif p.suffix == ".docx":
            make_docx(p, lines)
        else:
            p.write_text("\n".join(lines), encoding="utf-8")
    print(f"Created {len(RESUMES)} sample resumes in {folder}")
