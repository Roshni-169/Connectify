"""
Simple Markdown -> DOCX converter for the Connectify Black Book.
Creates `black_book_report.docx` from `black_book_report.md` in the repo root.
This is a lightweight converter that maps headings, lists and code blocks.
"""
from docx import Document
from docx.shared import Pt
from docx.oxml.ns import qn
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MD_PATH = os.path.join(ROOT, 'black_book_report.md')
OUT_PATH = os.path.join(ROOT, 'black_book_report.docx')

def add_code_paragraph(doc, text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.name = 'Courier New'
    r = run._element.rPr
    r.rFonts.set(qn('w:eastAsia'), 'Courier New')
    run.font.size = Pt(9)


def convert():
    doc = Document()
    with open(MD_PATH, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    in_code = False
    list_mode = None  # 'bullet' or 'number'

    for raw in lines:
        line = raw.rstrip('\n')
        if line.strip().startswith('```'):
            in_code = not in_code
            if in_code:
                # start code block marker, optionally language follows
                code_accum = []
            else:
                # write code block
                for cl in code_accum:
                    add_code_paragraph(doc, cl)
                del code_accum
            continue

        if in_code:
            code_accum.append(line)
            continue

        # headings
        if line.startswith('#'):
            hashes, _, rest = line.partition(' ')
            level = max(1, min(4, len(hashes)))
            doc.add_heading(rest.strip(), level=level)
            continue

        # unordered list
        if line.lstrip().startswith('- ') or line.lstrip().startswith('* '):
            text = line.lstrip()[2:]
            p = doc.add_paragraph(text, style='List Bullet')
            continue

        # numbered list simple detection
        import re
        m = re.match(r"^\s*\d+\.\s+(.*)", line)
        if m:
            p = doc.add_paragraph(m.group(1), style='List Number')
            continue

        # horizontal rule
        if set(line.strip()) <= set('-_') and len(line.strip()) >= 3:
            doc.add_page_break()
            continue

        # regular paragraph (skip empty lines)
        if line.strip() == '':
            # add an empty paragraph for spacing
            doc.add_paragraph('')
            continue

        # code fence closing handled above - otherwise plain paragraph
        doc.add_paragraph(line)

    doc.save(OUT_PATH)
    print('Saved', OUT_PATH)

if __name__ == '__main__':
    convert()
