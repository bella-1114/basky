"""Team 4 | Japanese corporate loan credit component, educational prototype."""
from pathlib import Path
import json, hashlib, re, math
from decimal import Decimal as D, ROUND_HALF_UP
from collections import defaultdict
import pandas as pd
import numpy as np

ROOT = Path(__file__).parent
TABLE = ROOT/'fsa_risk_factors.csv'
assert hashlib.sha256(TABLE.read_bytes()).hexdigest() == 'f3d0bcc49ed59be5dd366179dd20564d669ff045c3b9a7cd289e193c4b877922', 'Restore the verified CSV'
RATES = pd.read_csv(TABLE, dtype=str)
RULES = {(r.category,float(r.upper_years)):D(r.percent)/100 for r in RATES.itertuples()}
assert len(RULES)==135
F = 'Borrower Name|Investment Type|Outstanding Principal|Fair Value|Currency|Maturity Date|Interest Rate|Seniority|Reporting Date|Credit Rating and Source|Default Status|Contractual Cash Flow Schedule|Counterparty Group ID|Eligible Collateral and Guarantees|Fund Ownership Percentage|Fund Leverage'.split('|')
WHY = ['Identify obligor','Article 129 class','Balance check only','Economic value candidate, Art. 130','FX basis','Check schedule','Terms check','Art. 4 priority','Measurement date','Art. 4 eligibility','Notice 77 Art. 3','Art. 136 principal and interest','Art. 136 pooling','Arts. 143 to 148 review','Art. 3 allocation','Check gross basis']
CATS=['Extracted from source document','Enriched from verified external data','Calculated from available inputs','Missing or requiring human review','Not applicable']
ALIASES={'Portfolio Company':F[0],'Security Type':F[1],'Principal':F[2],'Total Rate':F[6],'As Of':F[8]}
SEC='https://www.sec.gov/Archives/edgar/data/1396440/000139644026000094/main-20260630.htm'
REF='Notice 74 Arts. 3, 4, 128 to 130, 136, 138, 143 to 148. Notice 77 Arts. 2 and 3.'
def num(x,low=0):
    v=D(str(x))
    if not v.is_finite() or v<low: raise ValueError('Invalid number')
    return v

def band(m):
    if not math.isfinite(float(m)) or m<=0: raise ValueError('Invalid maturity')
    return math.ceil(m) if m<=14 else math.inf

def factor(cat,m):
    return RULES[str(cat),band(m)]

def extract(path,allow_mapping=False):
    """Read first sheet, CSV or a text PDF with a ruled table and one header row."""
    path=Path(path)
    if path.suffix.lower()=='.pdf':
        import pdfplumber
        chunks=[]
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                for j,t in enumerate(page.extract_tables(),1):
                    if len(t)<2: continue
                    headers=[' '.join((c or '').split()) for c in t[0]]
                    if len(set(headers))!=len(headers): continue
                    a=pd.DataFrame(t[1:],columns=headers).fillna('')
                    a['Location']=[f'Page {page.page_number}, table {j}, row {k+2}' for k in range(len(a))]
                    chunks.append(a)
        if not chunks: raise ValueError('No readable ruled table. Supply a reviewed CSV.')
        a=pd.concat(chunks,ignore_index=True)
    else:
        if path.suffix.lower()=='.csv':
            a=pd.read_csv(path,dtype=str,keep_default_na=False)
        elif path.suffix.lower()=='.xlsx':
            a=pd.read_excel(path,dtype=str,keep_default_na=False)
        else: raise ValueError('Use CSV, XLSX or PDF')
        a['Location']=[f'First table, row {i+2}' for i in range(len(a))]
    a=a.rename(columns=ALIASES)
    if a.columns.duplicated().any(): raise ValueError('Conflicting headers')
    if not set(F).intersection(a.columns) and not allow_mapping: raise ValueError('Review headers before mapping')
    a['Input file']=path.name
    return a.fillna('').apply(lambda col:col.astype(str).str.strip())

def flows(raw):
    data=json.loads(raw,parse_float=D)
    if not isinstance(data,list) or not data: raise ValueError('Schedule required')
    rows=[]
    for t,p,i in data:
        t,p,i=map(num,(t,p,i))
        if not t or not p+i or (rows and rows[-1][0]>=t): raise ValueError('Check schedule order')
        rows.append((t,p,i))
    if not sum(p for t,p,i in rows): raise ValueError('Missing principal')
    return rows

def grade(agency,symbol,kind):
    # Notice 77, printed page 2. Require canonical, reviewed symbols.
    if agency not in ['S&P','Fitch',"Moody's",'R&I','JCR','DBRS','AM Best']: raise ValueError('Agency')
    if kind=='short':
        codes={'S&P':{'A-1':2,'A-2':3,'A-3':4,'B':6,'C':7},
               "Moody's":{'P-1':2,'P-2':3,'P-3':4,'NP':6},
               'Fitch':{'F1':2,'F2':3,'F3':4,'B':6,'C':7}}
        return codes[agency][symbol]
    labels='AAA AA A BBB BB B CCC CC C'.split()
    if agency=="Moody's":
        labels='Aaa Aa A Baa Ba B Caa Ca C'.split()
        symbol=re.sub(r'^(Aa|A|Baa|Ba|B|Caa)[123]$',r'\1',symbol)
    elif agency=='AM Best': labels=[x.lower() for x in labels]
    else: symbol=re.sub(r'^(AA|A|BBB|BB|B|CCC)[+-]$',r'\1',symbol)
    return min(7,labels.index(symbol)+1)

def rating(raw,default,seniority,currency):
    if default=='Default': return 'Default',None,'Confirmed default overrides rating'
    r=json.loads(raw)
    if not r['evidence'].strip() or r['checked'] is not True: raise ValueError('Review rating evidence')
    direct={}; subs=defaultdict(dict)
    for x in r['ratings']:
        kind=x['kind']; agency=x['agency']
        if not all(x.get(k) is True for k in ('public','eligible','scope_match','no_insurer_support')):
            raise ValueError('Eligibility not verified')
        g=grade(agency,x['symbol'],kind)
        if kind=='issue': pool=direct
        else:
            if kind=='other':
                if x['currency']!=currency or x['priority'] not in ['equal','senior'] or x['same_obligor'] is not True:
                    raise ValueError('Other issue not eligible')
            elif kind=='issuer':
                if seniority!='Senior' or x['preferred'] is not True: raise ValueError('Priority not verified')
            elif kind!='short': raise ValueError('Unknown rating type')
            pool=subs[kind]
        if agency in pool: raise ValueError('Duplicate rating')
        pool[agency]=g
    def select(pool):
        ordered=sorted(pool.values())
        return str(ordered[min(1,len(ordered)-1)])
    if direct: return select(direct),None,'Issue, second best if multiple'
    if r.get('confirmed_no_issue') is not True: raise ValueError('Unrated not confirmed')
    choice=r.get('choice','Unrated')
    chosen='Unrated' if choice=='Unrated' else select(subs[choice])
    worst=str(max(g for pool in subs.values() for g in pool.values())) if subs else None
    return chosen,worst,'No issue rating. Article 4(4) choice: '+choice

def validate(r):
    audit=[]; valid={}
    for j,k in enumerate(F):
        v=r.get(k,''); reason=''; category=CATS[0]; method='Structured input'
        if r.get('Source')==SEC: method='HTML table extraction with reviewed column map'
        if not v: reason='No value supplied'
        else:
            try:
                if j in [2,3,6,14,15]:
                    n=num(v)
                    if (j in [2,14] and n==0) or (j==14 and n>100) or (j==15 and n<1): raise ValueError()
                if j in [5,8]: pd.to_datetime(v,format='%Y-%m-%d',errors='raise')
                if j==4 and not re.fullmatch('[A-Z]{3}',v): raise ValueError()
                if j==1 and v!='Corporate Loan': reason='Corporate loan classification unconfirmed'
                if j==10 and v not in ['Performing','Default']: raise ValueError()
                if j==11: flows(v)
                if j==9: rating(v,'Performing',r.get(F[7]),r.get(F[4]))
                if j==13 and v!='No mitigation': reason='Mitigation needs specialist review'
                if j==9 and r.get(F[10])=='Default' and v=='N/A': reason='';category=CATS[4]
            except Exception: reason='Invalid or unverified input'
        if j==9 and r.get(F[10])=='Default' and v=='N/A': reason='';category=CATS[4]
        if reason: category=CATS[3]
        elif category!=CATS[4]:
            valid[k]=v
            if r.get(k+' evidence') and r.get('Reviewer'):
                category=CATS[1]; method='Reviewer-attested external evidence'
        audit.append({'ID':r.get('ID',''),'Field':k,'Value':v,'Source':r.get(k+' evidence') or r.get('Source') or r.get('Input file'),
                      'Location':r.get('Reference') or r.get('Location'),'Input row':r.get('Location'),'Method':method,
                      'Category':category,'Validation':'Review' if reason else ('Excluded' if category==CATS[4] else 'Parsed'),
                      'Relevance':WHY[j],'Reason':reason,'Action':('Supply or verify '+k) if reason else 'Retain evidence'})
    return valid,audit

def exposure(r):
    """Only approved economic values. Never infer value from principal."""
    fx=num(r['FX'])
    if not fx or not re.fullmatch('[A-Z]{3}',r['Output currency']): raise ValueError()
    if r['Output currency']==r[F[4]] and fx!=1: raise ValueError()
    if r['Output currency']!=r[F[4]] and not r.get('FX evidence'): raise ValueError()
    share=num(r[F[14]])/100
    if r['Basis']=='Gross fund loan': scale=share
    elif r['Basis']=='Already allocated': scale=D(1)
    else: raise ValueError()
    return num(r[F[3]])*scale*fx,scale*fx

def run(a):
    a=a.fillna('').astype(str)
    for col in F+['ID','Fund','Book','Source','Reviewer','Approval','Basis','Output currency','FX','Group complete','Class approved','Value approved','Unit']:
        if col not in a: a[col]=''
    dup=a.duplicated(['Book','ID',F[8]],keep=False)
    dup |= a.duplicated(['Book','Fund']+F,keep=False)
    reports=[]; fields=[]; pools=defaultdict(list); held=set()
    for r,duplicate in zip(a.to_dict('records'),dup):
        ok,detail=validate(r)
        fields.extend(detail)
        missing=[x['Field'] for x in detail if x['Reason']]
        issues=missing.copy()
        count=len(ok)
        scope=(r['Book'],r[F[8]],r[F[12]])
        classified=F[1] in ok and r['Class approved']=='Yes'
        row={'ID':r['ID'],'Fund':r['Fund'],'Borrower':r[F[0]],'Reporting date':r[F[8]],'Source':r['Source'],
             'Available':count,'Missing or review':len(missing),'Completeness %':round(100*count/(count+len(missing)),2),
             'Readiness':'Calculation Blocked','Status':'Calculation Blocked','Class':'Corporate' if classified else 'Unconfirmed',
             'Category':None,'Maturity years':None,'Adjusted exposure':None,'Currency':r['Output currency'],
             'Factor %':None,'Charge':None,'Alerts':issues,'Steps':[],'Reviewer':r['Reviewer'],'Rule':REF,
             'Factor source':RATES.source.iloc[0],'Original':r}
        reports.append(row)
        if duplicate: issues.append('Duplicate ID or repeated economics. Reconcile both rows.')
        if not all([r['Book'],r['ID'],r['Fund'],r['Source']]): issues.append('Missing identification or evidence')
        if not classified: issues.append('Confirm Article 129 corporate classification')
        if r['Value approved']!='Yes' or r['Unit']!='Units': issues.append('Confirm Art. 130 economic value in units and gross leverage treatment')
        if r['Group complete']!='Yes': issues.append('Confirm full counterparty group population')
        if issues:
            held.add(scope)
            if not duplicate and (not classified or F[13] in missing and r[F[13]]):
                row['Status']=row['Readiness']='Human Review Required'
            continue
        try:
            cat,worst,note=rating(r[F[9]],r[F[10]],r[F[7]],r[F[4]])
            if worst:
                # Article 4(5). Apply before grouping only if comparison is invariant over all bands.
                tests={RULES[worst,b]>RULES['Unrated',b] for k,b in RULES if k=='Unrated'}
                if len(tests)!=1: raise ValueError('Maturity-dependent override needs review')
                if True in tests: cat=worst; note+=' | Mandatory adverse override'
            row['Category']=cat
            value,scale=exposure(r)
            cf=flows(r[F[11]])
            start,end=map(pd.Timestamp,(r[F[8]],r[F[5]]))
            # Screening bound for ACT/360 or longer year denominators.
            if cf[-1][0]*360 > (end-start).days+1:
                raise ValueError('Cash flow exceeds maturity. Check contractual dates.')
            if sum(p for t,p,i in cf)!=num(r[F[2]]): raise ValueError('Principal reconciliation')
            if r[F[10]]!='Default' and pd.Timestamp(r[F[5]])<=pd.Timestamp(r[F[8]]): raise ValueError('Matured loan')
            if r['Approval']!='Approved' or not r['Reviewer']:
                row['Readiness']=row['Status']='Human Review Required'
                issues.append('Obtain reviewer sign-off')
                held.add(scope); continue
            row['Steps']=[note,f"Art. 130: approved value {r[F[3]]} x allocation and FX {scale} = {value}. Gross basis includes leverage. No mitigation."]
            pools[scope+(cat,)].append((row,value,[(t,(p+i)*scale) for t,p,i in cf]))
        except (ValueError,ArithmeticError,KeyError,TypeError) as e:
            issues.append('Check value basis, FX, schedule or rating: '+str(e));held.add(scope)
    for key,items in pools.items():
        if key[:3] in held or key[:2]+('',) in held or len({x[0]['Currency'] for x in items})!=1:
            for row,_,_ in items: row['Alerts'].append('Incomplete group or inconsistent currency')
            continue
        total=sum(c for _,_,cf in items for t,c in cf)
        weighted=sum(t*c for _,_,cf in items for t,c in cf)
        m=weighted/total
        rate=factor(key[-1],m)
        for row,value,_ in items:
            charge=(value*rate).quantize(D('0.01'),rounding=ROUND_HALF_UP)
            row.update({'Readiness':'Ready for Calculation','Status':'Completed','Maturity years':float(m),
                        'Adjusted exposure':float(value),'Factor %':float(rate*100),'Charge':float(charge)})
            row['Steps'] += [f"Art. 136: group {key}, IDs {[x[0]['ID'] for x in items]}, sum(t x CF) / sum(CF) = {weighted} / {total} = {m}",
                             f"Art. 138: category {key[-1]}, upper bound {band(m)}, rate {rate}",
                             f"Art. 128: {value} x {rate} = {charge}"]
            for name in ['Maturity years','Adjusted exposure','Factor %','Charge']:
                fields.append({'ID':row['ID'],'Field':name,'Value':row[name],'Source':row['Factor source'],'Location':str(key),
                               'Category':CATS[2],'Method':'Deterministic','Validation':'Completed','Relevance':REF,
                               'Reason':'','Action':'Review calculation steps'})
    return reports,pd.DataFrame(fields).fillna('')

def sheetbook(path,tabs):
    from openpyxl.styles import PatternFill,Font,Alignment
    from openpyxl.utils import get_column_letter
    with pd.ExcelWriter(path,engine='openpyxl') as writer:
        for name,df in tabs.items():
            df.to_excel(writer,sheet_name=name,index=False)
            ws=writer.sheets[name];ws.freeze_panes='B2';ws.auto_filter.ref=ws.dimensions
            for col in ws.columns:
                ws.column_dimensions[get_column_letter(col[0].column)].width=min(48,max(14,max(len(str(c.value)) for c in col)+3))
                for c in col:
                    if c.data_type=='f': c.data_type='s'
                    if c.row==1:
                        c.fill=PatternFill('solid',fgColor='123852');c.font=Font(color='FFFFFF',bold=True)
                    elif c.row%2==0: c.fill=PatternFill('solid',fgColor='E8F5F3')
                    c.alignment=Alignment(vertical='top',wrap_text=True)
            for i in range(2,ws.max_row+1): ws.row_dimensions[i].height=88 if name!='Factors' else 36

def export(reports,audit,folder='.'):
    base=Path(folder)/'model_output'
    payload={'loans':reports,'field_audit':audit.to_dict('records')}
    base.with_suffix('.json').write_text(json.dumps(payload,indent=2,allow_nan=False),encoding='utf8')
    flat=pd.DataFrame([{k:' | '.join(v) if isinstance(v,list) else v for k,v in r.items() if k!='Original'} for r in reports])
    flat.to_csv(base.with_suffix('.csv'),index=False)
    audit.to_csv(base.with_name('field_audit.csv'),index=False)
    sheetbook(base.with_suffix('.xlsx'),{'Loans':flat,'Field audit':audit,'Original':pd.DataFrame([r['Original'] for r in reports]),'Factors':RATES})
    return flat
