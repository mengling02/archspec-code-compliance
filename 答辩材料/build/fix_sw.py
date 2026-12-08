p = r'C:/Users/17700/Downloads/研一上软工课设/答辩材料/build_demo_ppt.py'
s = open(p, encoding='utf-8').read()
old = 'BLANK = prs.slide_layouts[6]'
new = old + chr(10) + 'SW = prs.slide_width'
if 'SW = prs.slide_width' not in s:
    s = s.replace(old, new, 1)
    open(p, 'w', encoding='utf-8').write(s)
    print('added SW')