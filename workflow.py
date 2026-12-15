from demo import *
from lxml import html
from functools import lru_cache
import onnxruntime as ort
from tokenizers import Tokenizer

def filing():
    doc=html.parse(str(ROOT/'main.html'),html.HTMLParser(no_network=True,encoding='utf-8',huge_tree=True))
    for n,t in enumerate(doc.xpath('//table'),1):
        context=' '.join(' '.join(t.xpath('preceding::text()[position()<9]')).split())
        if 'June 30, 2026' not in context or 'dollars in thousands' not in context: continue
        rows=t.xpath('.//tr')
        for j,tr in enumerate(rows):
            cells=lambda row:[' '.join(c.text_content().split()) for c in row.xpath('./td')]
            a=cells(tr)
            if not a or a[0]!='RA Outdoors LLC': continue
            b=cells(rows[j+1])
            if b[3]!='Secured Debt' or b[5]!='4/8/2021':raise ValueError('Review row selection')
            date=lambda x:pd.to_datetime(x,format='%m/%d/%Y').date().isoformat()
            rec={'ID':'SEC18A','Book':'Public filing','Fund':'Main Street Capital Corporation','Source':SEC,
                 'Reference':f'main.html | printed p.18 | table {n}, rows {j+1} and {j+2} | investment {date(b[5])}',
                 'Unit':'Units',F[0]:a[0],F[1]:b[3],F[2]:int(b[12].replace(',',''))*1000,
                 F[3]:int(b[16].replace(',',''))*1000,F[4]:'USD',F[5]:date(b[11]),F[6]:float(b[7].strip('%')),
                 F[8]:pd.Timestamp(re.search('June 30, 2026',context)[0]).date().isoformat()}
            loc=['borrower cell 1','cell 4','cell 13 x 1000','cell 17 x 1000','US filing, dollars in thousands','cell 12','cell 8','','schedule heading']
            for k,l in zip(F,loc):
                if l:rec[k+' locator']=rec['Reference']+' | '+l
            return pd.DataFrame([rec])
    raise ValueError('No supported loan found')

@lru_cache
def encoder():
    tok=Tokenizer.from_file(str(ROOT/'tokenizer.json'))
    if not hasattr(tok,"encode_batch"): tok=tok.compile()
    from urllib.request import urlopen
    with urlopen('https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/main/onnx/model.onnx',timeout=60) as response:
        weights=response.read()
    if hashlib.sha256(weights).hexdigest()!='6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452':raise ValueError('Check model files')
    return tok,ort.InferenceSession(weights,providers=['CPUExecutionProvider'])

def suggestions(headers):
    try:tok,model=encoder()
    except Exception:return pd.DataFrame([[h,'Review only',0.,'AI unavailable'] for h in headers],columns=['Header','Suggestion','Similarity','Control'])
    safe=[str(h)[:100] for h in headers]
    batch=tok.encode_batch(safe+F)
    args={k:np.array([list(getattr(v,a)) + [0]*(max(len(z.ids) for z in batch)-len(v.ids)) for v in batch],dtype=np.int64) for k,a in
          [('input_ids','ids'),('attention_mask','attention_mask'),('token_type_ids','type_ids')]}
    vectors=model.run(None,args)[0]
    mask=args['attention_mask'][:,:,None]
    means=(vectors*mask).sum(1)/mask.sum(1)
    means/=np.maximum(np.linalg.norm(means,axis=1,keepdims=True),1e-9)
    out=[]
    for h,v in zip(safe,means):
        scores=means[-len(F):]@v
        flag=bool(re.search('ignore|approve|instruction|including interest|total investment value',h,re.I))
        out.append([h,'Review only' if flag else F[scores.argmax()],round(float(scores.max()),3),'Never auto-apply'])
    return pd.DataFrame(out,columns=['Header','Suggestion','Similarity','Control'])

def evaluate(a,folder):
    folder=Path(folder);folder.mkdir(exist_ok=True)
    rows,fields=run(a)
    for r in rows:
        for k in F:
            loc=r['Original'].get(k+' locator')
            if loc:fields.loc[(fields.ID==r['ID'])&(fields.Field==k),'Location']=loc
    result=export(rows,fields,folder)
    return result,fields

def check():
    a=extract(ROOT/'simulated.csv')
    src=filing()
    assert int(src[F[2]].iloc[0])==1510000 and int(src[F[3]].iloc[0])==1258000
    assert float(src[F[6]].iloc[0])==10.58 and src[F[5]].iloc[0]=='2027-06-30'
    combo=pd.concat([a,src],ignore_index=True).fillna('')
    tests(combo)
    b=a.iloc[[1]].copy()
    b[F[11]]='[[20,10000000,0]]'
    assert run(b)[0][0]['Charge'] is None
    print('PASS | Source reconciliation and impossible maturity blocked')
    return combo

if __name__=='__main__':
    print(evaluate(check(),'results')[0][['ID','Status','Charge']])

