import re, json, sys
txt = open(sys.argv[1], encoding='utf-8').read().splitlines()
item_re = re.compile(r'^(?P<name>.+?)\s+(?P<price>\d[\d,]*(?:\.\d+)?)\s+L\.E\.\s+(?P<days>\d+)\s+Days?\s*(?P<notes>.*)$')
hdr_re = re.compile(r'^(?P<cat>.+?)\s+Price Result date Collection notes\s*$')
cat=None; out=[]; skipped=[]
for ln in txt:
    s=ln.strip()
    if not s or s.startswith('Printed In') or s.startswith('Current Page'): continue
    m=hdr_re.match(s)
    if m: cat=m.group('cat').strip(); continue
    m=item_re.match(s)
    if m:
        name=m.group('name').strip()
        trunc = name.count('(')>name.count(')') or name.endswith(('&','-','/',','))
        out.append({"name":name,"category":cat,"price":float(m.group('price').replace(',','')),
                    "result_days":int(m.group('days')),"collection":m.group('notes').strip(),
                    "name_cut_in_pdf":trunc})
    else:
        m2=re.match(r'^(?P<name>.*[A-Za-z].*?)\s+(?P<price>\d{2,}(?:\.\d+)?)\s+(?P<days>\d+)\s+(?P<notes>.*)$', s)
        if m2 and cat:
            name=m2.group('name').strip()
            out.append({"name":name,"category":cat,"price":float(m2.group('price')),"result_days":int(m2.group('days')),"collection":m2.group('notes').strip(),"name_cut_in_pdf":False})
        else: skipped.append(s)
json.dump({"source":"orange price list 6-12-2026 (PDF printed 06-Dec-2026)","currency":"EGP","tests":out},
          open(sys.argv[2],'w',encoding='utf-8'),ensure_ascii=False,indent=1)
print(len(out),"tests;",len({t['category'] for t in out}),"categories;",sum(t['name_cut_in_pdf'] for t in out),"cut names")
print("skipped:",len(skipped)); print("\n".join(skipped[:40]))
