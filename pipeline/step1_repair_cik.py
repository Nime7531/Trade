import json, csv, re, collections, os
base=os.path.expanduser('~/workspace/trade-project')
d=json.load(open('/tmp/company_tickers_exchange.json')); fields=d['fields']
tick={}
for row in d['data']:
    rec=dict(zip(fields,row)); tick.setdefault(rec['ticker'].upper(),[]).append(rec)
def tokens(s): return set(re.findall(r'[A-Z]{3,}',s.upper()))-{'INC','CORP','LTD','LLC','THE','COMMON','STOCK','SHARES','CLASS','COMPANY','HOLDINGS','GROUP'}
rows=list(csv.DictReader(open(base+'/data/pipeline/listings.csv',encoding='utf-8')))
repaired=0; rejected=[]
for r in rows:
    if r['cik'] or r['security_type'] in ('etf','etn','structured_product','structured_unit'): continue
    cands=tick.get(r['ticker'].upper().replace('.','-')) or tick.get(r['ticker'].upper()) or []
    ok=[c for c in cands if tokens(r['company_name']) & tokens(c['name'])]
    if len(ok)==1:
        r['cik']=str(ok[0]['cik']).zfill(10); r['cik_match_method']='sec_ticker_repair_name_verified'; r['reason_code_no_cik']=''
        repaired+=1
    elif cands: rejected.append((r['exchange'],r['ticker'],r['company_name'],[c['name'] for c in cands]))
with open(base+'/data/pipeline/listings.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.DictWriter(fh,fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
print('repaired',repaired,'rejected_name_mismatch',len(rejected)); print(rejected[:10])
# issuers neu aus listings + alte issuers-Metadaten
old={r['cik']:r for r in csv.DictReader(open(base+'/data/pipeline/issuers.csv',encoding='utf-8'))}
iss={}
for r in rows:
    if not r['cik']: continue
    i=iss.setdefault(r['cik'],{'listings':[],'types':set(),'name':r['company_name'],'sector':r['sector'],'sic':r['sic']})
    i['listings'].append(f"{r['exchange']}:{r['ticker']}"); i['types'].add(r['security_type'])
with open(base+'/data/pipeline/issuers.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.writer(fh); w.writerow(['cik','company_name','issuer_type','listing_types','n_listings','listings','sector','sic','hq_city','hq_state','hq_country','state_of_incorporation','fiscal_year_end','correction_note'])
    for cik in sorted(iss):
        i=iss[cik]; o=old.get(cik,{})
        itype='operativ' if i['types'] & {'stammaktie','adr'} else ('fonds_bdc_cef' if i['types'] & {'cef_bdc','etf'} else 'sonstig')
        w.writerow([cik,o.get('company_name') or i['name'],itype,'|'.join(sorted(i['types'])),len(i['listings']),'|'.join(i['listings']),o.get('sector') or i['sector'],o.get('sic') or i['sic'],o.get('hq_city',''),o.get('hq_state',''),o.get('hq_country',''),o.get('state_of_incorporation',''),o.get('fiscal_year_end',''),''])
by=collections.Counter(); cikby=collections.Counter()
for r in rows:
    by[r['security_type']]+=1
    if r['cik']: cikby[r['security_type']]+=1
rep={'listings_total':len(rows),'issuers_with_cik':len(iss),'listings_with_cik':sum(cikby.values()),'repaired':repaired,
 'by_type':{t:{'listings':by[t],'with_cik':cikby[t],'cik_pct':round(100*cikby[t]/by[t],1)} for t in by},
 'no_cik_remaining':collections.Counter(r['reason_code_no_cik'] for r in rows if not r['cik'])}
json.dump(rep,open(base+'/data/pipeline/step1_report.json','w'),indent=1,ensure_ascii=False,default=dict)
print(json.dumps(rep,indent=1,ensure_ascii=False,default=dict))
