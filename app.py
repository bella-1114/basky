from workflow import F, ROOT, filing, extract, evaluate, suggestions
import streamlit as st
import pandas as pd
import tempfile, hashlib, json, io, zipfile, datetime
from pathlib import Path
from html import escape

st.set_page_config(page_title="Basky 49 · Credit Review",layout="wide")
st.markdown("""<style>
.block-container{max-width:1220px;padding-top:2.5rem}
[data-testid=stMetric]{background:white;border:1px solid #d9e4ed;border-radius:14px;padding:15px}
[data-testid=stMetricValue]{font-size:1.5rem}
.hero{background:linear-gradient(112deg,#09283e,#10485b);color:white;padding:24px 30px;border-radius:16px;margin:8px 0 20px}
.tag{color:#81e5ce;letter-spacing:2px;font-weight:700;font-size:12px}
.hero strong{display:block;font-size:29px;margin:6px 0}
</style>""",unsafe_allow_html=True)
@st.cache_data
def public():
    return filing()
@st.cache_data
def candidates(cols):
    return suggestions(list(cols))
def digest(b):return hashlib.sha256(b).hexdigest()[:16]
with st.sidebar:
    st.markdown('## Basky 49')
    st.caption('PRIVATE ASSET DATA TRANSLATOR')
    st.divider()
    source=st.radio('Data source',['Simulated loans','Public filing','Upload file'])
    st.divider()
    st.markdown('**Japan ESR**  \nCorporate private credit')
    st.caption('Shared demo • Credit risk component only. Use public or simulated records.')
    st.download_button('Download CSV template',(ROOT/'simulated.csv').read_bytes(),'Basky49_template.csv')
    st.caption('The template contains simulated approvals. Remove them before reuse.')
st.caption('BASKY 49    /    ANALYST WORKSPACE    /    CREDIT REVIEW')
st.info("Public demo. Use fictitious records and reviewer aliases only. Never upload confidential information.")
if source=='Public filing':
    df=public()
    key='public'
elif source=='Simulated loans':
    df=extract(ROOT/'simulated.csv')
    key='demo'
else:
    file=st.file_uploader('Upload a loan report',type=['csv','xlsx','pdf','htm','html'])
    st.caption('Use the CSV template, first Excel sheet, a ruled text PDF, or the exact bundled Main Street HTML. Uploaded approvals are cleared.')
    if not file:st.stop()
    if file.size>5000000 and not file.name.lower().endswith((".html",".htm")):st.error("Use a demo file under 5 MB.");st.stop()
    raw=file.getvalue();key=digest(raw);ext=Path(file.name).suffix.lower()
    try:
        if ext in ['.htm','.html']:
            if raw!=(ROOT/'main.html').read_bytes():raise ValueError('Only the bundled filing is supported for HTML.')
            df=public()
        else:
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/('input'+ext);path.write_bytes(raw)
                df=extract(path,allow_mapping=True)
                df['Input file']=file.name
        if df.empty:raise ValueError('No loan rows found.')
    except Exception as exc:
        st.error('Cannot read this file. Check its layout. '+str(exc));st.stop()
    df['Reviewer']='';df['Approval']=''
    known=set(extract(ROOT/'simulated.csv').columns)|set(public().columns)
    unknown=[k for k in df if k not in known and not k.endswith((' evidence',' locator'))]
    if unknown:
        st.subheader('Confirm unfamiliar headers')
        rename={}
        for header in unknown:
            hint=candidates((header,)).iloc[0]
            choice=st.selectbox(f'{header}  •  AI suggests {hint.Suggestion}', ['Skip']+[k for k in F if k not in df],key=key+header)
            if choice!='Skip':rename[header]=choice
        if len(set(rename.values()))!=len(rename):st.error('Choose each target once.');st.stop()
        df=df.rename(columns=rename)
        st.caption('Only explicitly selected mappings are used. Review the source definition before continuing.')
        key+=digest(str(rename).encode())
        df['Reviewed mappings']=json.dumps(rename)
    if 'ID' not in df:df['ID']=''
    for i in df.index:
        if not df.loc[i,'ID']:df.loc[i,'ID']=''
    if (df.ID=='').any() or df.ID.duplicated().any():
        st.error('Provide a distinct ID for each loan before calculation. Preview only.')
        st.dataframe(df);st.stop()
state=st.session_state.setdefault('decisions_'+key,{})
log=st.session_state.setdefault('history_'+key,[])
for i in df.index:
    if df.at[i,'ID'] in state:
        df.loc[i,['Reviewer','Approval']]=state[df.at[i,'ID']]
labels={'SIM1':'Rated','SIM2':'Confirmed unrated','SIM3':'Missing payments','SIM4':'Default','SIM5':'Unknown class','SEC18A':'RA Outdoors LLC'}
sel=st.selectbox('Select loan',df.ID.tolist(),index=1 if key=='demo' else 0,format_func=lambda x:x+'   /   '+labels.get(x,'Uploaded record') if source!='Upload file' else x,key='loan'+key)
idx=df.ID.tolist().index(sel)
def calculate():
    with tempfile.TemporaryDirectory() as tmp:
        summary,audit=evaluate(df,tmp)
        files={p.name:p.read_bytes() for p in Path(tmp).iterdir()}
    return summary,audit,files
summary,audit,files=calculate()
r=summary.iloc[idx];record=df.iloc[idx]
detail=audit[(audit.ID==sel)&audit.Field.isin(F)]
title=escape(str(r.Borrower or 'Unidentified borrower'))
st.markdown(f'<div class="hero"><span class="tag">{source.upper()} &nbsp; / &nbsp; {escape(str(sel))}</span><strong>{title}</strong>{escape(str(r.Fund))} &nbsp; · &nbsp; {escape(str(r["Reporting date"]))}</div>',unsafe_allow_html=True)
a,b,c,d=st.columns(4)
a.metric('Available fields',f'{r.Available} / 16')
b.metric('Applicable coverage',str(r['Completeness %'])+'%')
c.metric('Missing or review',r['Missing or review'])
d.metric('Credit charge',f'{r.Currency} {r.Charge:,.2f}' if pd.notna(r.Charge) else 'Withheld')
st.progress(float(r['Completeness %'])/100)
if r.Status=='Completed':st.success('Completed  |  '+str(r.Reviewer)+'  •  '+str(r.Category))
else:st.warning(r.Status+'  |  '+r.Alerts)
tabs=st.tabs(['Evidence','AI matching','Human review','Calculation','Export'])
with tabs[0]:
    st.subheader('Loan evidence')
    st.caption('Coverage excludes inapplicable fields. Parsed values still require source review.')
    st.dataframe(detail[['Field','Value','Validation','Reason','Action']].astype(str),hide_index=True,use_container_width=True,height=400)
    st.write('Source',r.Source)
    st.write(record.get('Reference') or record.get('Location',''))
    st.dataframe(detail[['Field','Location','Method','Relevance']],hide_index=True)
with tabs[1]:
    st.subheader('Header matching lab')
    st.caption('MiniLM runs on the demo server. Similarity is not a probability. Lab corrections are logged separately from loan values.')
    header=st.text_input('Source header','Remaining loan balance',max_chars=100)
    if header.strip():
        hint=candidates((header,)).iloc[0]
        st.write('Suggested field',hint.Suggestion,' • Similarity',float(hint.Similarity))
        target=st.selectbox('Reviewer mapping',['Needs Review','Reject']+F)
        if st.button('Record mapping'):
            log.append(dict(timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),loan=sel,header=header,suggestion=hint.Suggestion,decision=target))
            st.success('Recorded in the review log.')
with tabs[2]:
    st.subheader('Review decision')
    st.caption('Check evidence and eligibility first. Approval cannot bypass missing or inconsistent inputs. Review logs last for this session. Export before closing.')
    who=st.text_input('Reviewer alias',key=key+sel+'name')
    decision=st.radio('Decision',['Hold','Approved'],horizontal=True)
    if st.button('Save and recalculate',type='primary'):
        if who.strip():
            state[sel]=[who.strip(),decision]
            log.append(dict(timestamp=datetime.datetime.now(datetime.timezone.utc).isoformat(),loan=sel,reviewer=who,decision=decision))
            st.rerun()
        else:st.error('Enter a reviewer name.')
    if log:st.dataframe(pd.DataFrame(log))
with tabs[3]:
    st.subheader('Capital calculation')
    st.write('Economic exposure × applicable risk factor')
    if r.Status=='Completed':
        st.dataframe(summary.iloc[[idx]][['Category','Maturity years','Adjusted exposure','Currency','Factor %','Charge']],hide_index=True)
        for step in r.Steps.split(' | '):st.text(step)
    else:st.info('Resolve the alerts in Evidence before using a charge.')
    st.caption(r.Rule)
    st.link_button('FSA corporate risk factors','https://www.fsa.go.jp/policy/economic_value-based_solvency/14.pdf#page=156')
with tabs[4]:
    st.subheader('Export all loans in this source')
    st.dataframe(summary[['ID','Status','Currency','Charge']],hide_index=True)
    files['reviews.json']=json.dumps(log,indent=2).encode()
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
        for name,content in files.items():z.writestr(name,content)
    st.download_button('Download full report ZIP',stream.getvalue(),'Basky49_reports.zip',type='primary')
    for name,data in files.items():st.download_button(name,data,name)
