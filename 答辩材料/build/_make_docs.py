import sys, os, re, shutil
sys.stdout.reconfigure(encoding='utf-8')
BASE = r'C:/Users/17700/Downloads/研一上软工课设/答辩材料'
PDF_SRC = r'C:/Users/17700/.dsh/office-kit/outputs/session-7dc5c8130df15fffab171e35/77833715-c9cf-4877-a725-32d41121cafd/系统演示答辩-建筑规范检索与合规辅助系统.pdf'

from docx import Document
from docx.shared import Pt, RGBColor as RGB

files = [
    ('01-需求分析文档.md', '需求分析文档.docx'),
    ('02-系统设计文档.md', '系统设计文档.docx'),
    ('03-系统实现与测试文档.md', '系统实现与测试文档.docx'),
    ('04-用户使用手册.md', '用户使用手册.docx'),
]

def add_md(doc, line):
    line = line.rstrip()
    if not line.strip():
        return
    if line.strip().startswith('```'):
        return
    if line.startswith('|'):
        cells = [c.strip() for c in line.strip('|').split('|')]
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run('  |  '.join(cells))
        r.font.size = Pt(9)
        r.font.name = '微软雅黑'
        return
    m = re.match(r'^(#{1,4})\s+(.*)$', line)
    if m:
        level = len(m.group(1))
        doc.add_heading(m.group(2).strip(), level=min(level, 4))
        return
    if line.startswith('>'):
        p = doc.add_paragraph()
        r = p.add_run(line.lstrip('> '))
        r.font.size = Pt(9.5)
        r.font.color.rgb = RGB(0x5B,0x6B,0x7B)
        r.italic = True
        return
    m2 = re.match(r'^(\d+\.|[-*])\s+(.*)$', line)
    if m2:
        p = doc.add_paragraph(style='List Number' if m2.group(1)[0].isdigit() else 'List Bullet')
        p.add_run(m2.group(2)).font.size = Pt(10.5)
        return
    if line.strip() == '---':
        return
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run(line)
    r.font.size = Pt(10.5)
    r.font.name = '微软雅黑'
    if line.startswith('一句话') or '核心' in line[:6]:
        r.bold = True
        r.font.color.rgb = RGB(0x0E,0x6B,0x8A)

for src, dst in files:
    path = os.path.join(BASE, src)
    if not os.path.exists(path):
        print('MISSING', src)
        continue
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Pt(72); sec.bottom_margin = Pt(72)
    sec.left_margin = Pt(72); sec.right_margin = Pt(72)
    doc.styles['Normal'].font.name = '微软雅黑'
    doc.styles['Normal'].font.size = Pt(10.5)
    with open(path, encoding='utf-8') as f:
        for line in f:
            add_md(doc, line)
    out = os.path.join(BASE, dst)
    doc.save(out)
    print('DOCX', dst, os.path.getsize(out))