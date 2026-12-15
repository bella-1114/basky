from regulatory_engine import *

def tests(a):
    rows,_=run(a)
    assert [r['Status'] for r in rows]==['Completed','Completed','Calculation Blocked','Completed','Human Review Required','Human Review Required']
    assert rows[0]['Category']=='4' and rows[0]['Charge']==410000
    assert rows[1]['Maturity years']==3.5 and rows[1]['Factor %']==12.3 and rows[1]['Charge']==1230000
    assert rows[3]['Factor %']==35 and rows[3]['Charge']==3500000
    assert rows[-1]['Charge'] is None
    for n in range(1,15):
        assert band(n)==n and band(n+0.00001)==(n+1 if n<14 else math.inf)
    assert factor('Unrated',3)==D('.118') and factor('Unrated',4)==D('.123') and factor('Unrated',4.01)==D('.125')
    b=a.iloc[[1]].copy()
    def one(changes):
        z=b.copy()
        for k,v in changes.items(): z[k]=v
        return run(z)[0][0]
    for k,v in [(F[9],''),(F[3],'-1'),(F[14],'101'),(F[11],'[]'),(F[1],'Equity'),(F[13],'Guarantee'),('FX','0'),('Approval','')]:
        assert one({k:v})['Charge'] is None,k
    assert all(r['Charge'] is None for r in run(pd.concat([b,b]))[0])
    assert one({F[14]:'50',F[15]:'2'})['Charge']==615000
    assert one({F[14]:'50','Basis':'Already allocated'})['Charge']==1230000
    assert one({'Output currency':'JPY','FX':'150','FX evidence':'Simulated FX'})['Charge']==184500000
    c=b.copy();c['ID']='SIM2B';c[F[11]]='[[2,10000000,0]]';c[F[5]]='2028-06-30'
    assert all(x['Maturity years']==2.75 for x in run(pd.concat([b,c]))[0])
    sample=json.loads(a.iloc[0][F[9]])['ratings'][0]
    def mapped(values):
        data=json.loads(b.iloc[0][F[9]]);data['ratings']=values
        return one({F[9]:json.dumps(data)})
    assert mapped([sample,dict(sample,agency='Fitch',symbol='A')])['Category']=='4'
    assert mapped([dict(sample,kind='issuer',preferred=True,symbol='B')])['Category']=='6'
    assert mapped([dict(sample,public=False)])['Charge'] is None
    assert mapped([dict(sample,kind='other',currency='EUR',same_obligor=True,priority='equal')])['Charge'] is None
    print('PASS | Five scenarios, public filing, 14 boundaries, eligibility, missing data, duplicates, FX, ownership and grouping')
