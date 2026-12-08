p = r'C:/Users/17700/Downloads/研一上软工课设/答辩材料/build_demo_ppt_head.py'
s = open(p, encoding='utf-8').read()
old = 'BLANK = prs.slide_layouts[6]def add_text'
new = 'BLANK = prs.slide_layouts[6]\n\ndef add_text'
if old in s:
    s = s.replace(old, new)
    open(p, 'w', encoding='utf-8').write(s)
    print('fixed')
else:
    print('pattern not found; head tail:', repr(s[-120:]))
