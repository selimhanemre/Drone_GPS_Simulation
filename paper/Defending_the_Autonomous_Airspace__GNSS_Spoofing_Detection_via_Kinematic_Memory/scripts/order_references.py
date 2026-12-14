#!/usr/bin/env python3
"""Keep the manual bibliography in first-citation order, without BibTeX."""
import re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def expand(path: Path) -> str:
    text=path.read_text()
    def follow(m):
        name=m.group(1)
        if name=='references_manual' or name.startswith('figure_sources/'):
            return ''
        target=ROOT/(name+'.tex')
        return expand(target) if target.exists() else ''
    return re.sub(r'\\input\{([^}]+)\}',follow,text)

text=expand(ROOT/'Example_2027.tex')
order=[]
for group in re.findall(r'\\cite\{([^}]+)\}',text):
    for key in group.split(','):
        key=key.strip()
        if key not in order: order.append(key)
p=ROOT/'references_manual.tex'
parts=re.split(r'(?=\\bibitem\{)',p.read_text())
entries={re.match(r'\\bibitem\{([^}]+)\}',part).group(1):part.strip() for part in parts if part.startswith('\\bibitem')}
missing=set(order)-entries.keys()
if missing: raise RuntimeError(f'Missing references: {missing}')
unused=set(entries)-set(order)
if unused: raise RuntimeError(f'Uncited references: {unused}')
p.write_text('% Manual numbered references, ordered by first citation.\n\n'+'\n\n'.join(entries[k] for k in order)+'\n')
print(f'Validated and ordered {len(order)} references.')
