import csv, glob, collections, json, time, os
t0=time.time()
base=os.path.expanduser('~/workspace/trade-project')
files=[f for f in sorted(glob.glob(base+'/data/universe_enriched/universum_*.csv')) if 'xetra' not in f]
rows=[]
for f in files:
    for r in csv.DictReader(open(f,encoding='utf-8')):
        rows.append(r)
print('US listings',len(rows))
by_type=collections.Counter(); cik_by_type=collections.Counter(); reason=collections.Counter()
issuers={}
for r in rows:
    t=r['security_type'] or 'unbekannt'; by_type[t]+=1
    cik=(r.get('cik') or '').strip().zfill(10) if (r.get('cik') or '').strip() else ''
    if cik:
        cik_by_type[t]+=1
        iss=issuers.setdefault(cik, {'cik':cik,'company_name':r['company_name'],'sector':r.get('sector',''),'sic':r.get('sic',''),
            'hq_city':r.get('hq_city',''),'hq_state':r.get('hq_state',''),'hq_country':r.get('hq_country',''),
            'state_of_incorporation':r.get('state_of_incorporation',''),'fiscal_year_end':r.get('fiscal_year_end',''),
            'listings':[],'types':set()})
        iss['listings'].append(f"{r['exchange']}:{r['ticker']}")
        iss['types'].add(t)
        for k in ('sector','sic','hq_city','hq_country'):
            if not iss[k] and r.get(k): iss[k]=r[k]
    else:
        # Grundcode
        if t in ('etf','etn','structured_product','structured_unit'): rc='kein_sec_emittent_fonds_produkt'
        elif r.get('cik_match_method')=='unmatched_non_us': rc='cik_match_fehler_unmatched_non_us_us_boerse'
        else: rc='kein_cik_match'
        reason[(t,rc)]+=1
        r['_reason']=rc
# listings.csv mit Grundcode je Eintrag
with open(base+'/data/pipeline/listings.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.writer(fh); w.writerow(['exchange','ticker','company_name','security_type','cik','cik_match_method','reason_code_no_cik','sector','sic'])
    for r in rows:
        cik=(r.get('cik') or '').strip()
        w.writerow([r['exchange'],r['ticker'],r['company_name'],r['security_type'],cik.zfill(10) if cik else '',r.get('cik_match_method',''),r.get('_reason',''),r.get('sector',''),r.get('sic','')])
# issuers.csv
with open(base+'/data/pipeline/issuers.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.writer(fh); w.writerow(['cik','company_name','issuer_type','listing_types','n_listings','listings','sector','sic','hq_city','hq_state','hq_country','state_of_incorporation','fiscal_year_end','correction_note'])
    for cik in sorted(issuers):
        i=issuers[cik]
        # Emittententyp: operativ wenn stammaktie/adr vorhanden
        types=i['types']
        itype='operativ' if types & {'stammaktie','adr'} else ('fonds_bdc_cef' if types & {'cef_bdc','etf'} else 'sonstig')
        w.writerow([cik,i['company_name'],itype,'|'.join(sorted(types)),len(i['listings']),'|'.join(i['listings']),i['sector'],i['sic'],i['hq_city'],i['hq_state'],i['hq_country'],i['state_of_incorporation'],i['fiscal_year_end'],''])
# Korrekturlisten-Platzhalter
corr=base+'/data/pipeline/corrections.csv'
if not os.path.exists(corr):
    with open(corr,'w',newline='',encoding='utf-8') as fh:
        w=csv.writer(fh); w.writerow(['cik_or_ticker','field','corrected_value','reason','date'])
report={'listings_total':len(rows),'issuers_with_cik':len(issuers),
 'listings_with_cik':sum(cik_by_type.values()),
 'by_type':{t:{'listings':by_type[t],'with_cik':cik_by_type[t],'cik_pct':round(100*cik_by_type[t]/by_type[t],1)} for t in by_type},
 'no_cik_reasons':{f"{t}|{rc}":n for (t,rc),n in sorted(reason.items())},
 'runtime_s':round(time.time()-t0,2)}
json.dump(report,open(base+'/data/pipeline/step1_report.json','w'),indent=1,ensure_ascii=False)
print(json.dumps(report,indent=1,ensure_ascii=False))
