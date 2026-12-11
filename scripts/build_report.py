"""Build report/report.pdf from report/report.md: uv run python scripts/build_report.py

No pandoc or weasyprint system libraries on this WSL machine, so the route is
markdown -> HTML (python-markdown) -> PDF with headless Chrome (--print-to-pdf).
Set CHROME to the browser binary if it isn't at the default Windows path.
"""

import os
import subprocess
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "report"
CHROME = os.environ.get("CHROME", "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe")

CSS = """
@page { size: A4; margin: 15mm 16mm 15mm 16mm; }
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 9.8pt; line-height: 1.5;
       color: #1d1f23; }
h1 { font-size: 20pt; margin: 0 0 4px; color: #1a3a6b; }
h2 { font-size: 12.5pt; margin: 18px 0 6px; padding-bottom: 3px;
     border-bottom: 1.5px solid #2c5aa0; color: #1a3a6b; break-after: avoid; }
p { margin: 0 0 7px; }
ul, ol { margin: 4px 0 8px; padding-left: 20px; } li { margin: 0 0 4px; }
table { border-collapse: collapse; width: 100%; margin: 6px 0 10px; font-size: 8.8pt;
        line-height: 1.4; }
tr { break-inside: avoid; } thead { display: table-header-group; }
th, td { border: 1px solid #c9ced6; padding: 4px 6px; vertical-align: top; text-align: left; }
th { background: #eef2f8; }
img { display: block; margin: 8px auto 6px; max-width: 100%; }
.pair { display: flex; gap: 10px; align-items: flex-start; margin-top: 10px;
        break-inside: avoid; }
.pair p { flex: 1; margin: 0; }
.pair img { margin: 0; border: 1px solid #d5d9e0; }
.caption { font-size: 8.6pt; color: #555b66; margin: 4px 0 10px; }
a { color: #2c5aa0; }
"""


def main() -> int:
    md = (REPORT / "report.md").read_text()
    body = markdown.markdown(md, extensions=["tables", "md_in_html"])
    html = REPORT / "report.html"
    html.write_text(
        f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>Drone Security Analyst Agent'
        f"</title><style>{CSS}</style></head><body>{body}</body></html>"
    )
    pdf = REPORT / "report.pdf"
    pdf.unlink(missing_ok=True)

    def win(p: Path) -> str:
        out = subprocess.run(["wslpath", "-w", str(p)], capture_output=True, text=True)
        return out.stdout.strip()

    subprocess.run(
        [CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
         f"--print-to-pdf={win(pdf)}", win(html)],
        capture_output=True, timeout=120, check=False,
    )
    html.unlink()
    if not pdf.exists():
        print("PDF not written", file=sys.stderr)
        return 1
    from pypdf import PdfReader

    print(f"report/report.pdf: {len(PdfReader(pdf).pages)} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
