import zipfile, csv, json, os, time, re
t0=time.time(); base=os.path.expanduser('~/workspace/trade-project')
issuers={r['cik']:r for r in csv.DictReader(open(base+'/data/pipeline/issuers.csv',encoding='utf-8'))}
zpath=base+'/data/pipeline/raw/companyfacts_2026-12-25.zip'
out=base+'/data/pipeline/facts'; os.makedirs(out,exist_ok=True)
found=set(); total_entries=0; bytes_written=0
with zipfile.ZipFile(zpath) as z:
    names=z.namelist(); total_entries=len(names)
    print('zip entries',total_entries, names[:3])
    for name in names:
        m=re.search(r'CIK(\d{10})\.json$',name)
        if not m: continue
        cik=m.group(1)
        if cik not in issuers: continue
        data=z.read(name)
        with open(f'{out}/CIK{cik}.json','wb') as fh: fh.write(data)
        found.add(cik); bytes_written+=len(data)
missing=sorted(set(issuers)-found)
with open(base+'/data/pipeline/facts_missing.csv','w',newline='',encoding='utf-8') as fh:
    w=csv.writer(fh); w.writerow(['cik','company_name','issuer_type','listing_types','listings','reason_code'])
    for cik in missing:
        i=issuers[cik]; w.writerow([cik,i['company_name'],i['issuer_type'],i['listing_types'],i['listings'],'keine_companyfacts_im_bulkarchiv'])
rep={'archive_bytes':os.path.getsize(zpath),'zip_entries':total_entries,'issuers_total':len(issuers),
 'issuers_with_facts':len(found),'coverage_pct':round(100*len(found)/len(issuers),2),
 'missing':len(missing),'facts_bytes_uncompressed':bytes_written,'runtime_s':round(time.time()-t0,1)}
json.dump(rep,open(base+'/data/pipeline/step2_report.json','w'),indent=1)
print(json.dumps(rep,indent=1))
