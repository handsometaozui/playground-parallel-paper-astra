"""Synthetic example + controlled mutations. Creates a new directory. No official cases."""
from pathlib import Path
import json,os,subprocess,sys,copy,re
from collections import Counter
from quality import active,compare

def compare_checks():
    """Paired local probes, with correct and mutated translations of the same sentence."""
    rules={'flux':{'to':'通量','ban':['流量']},'detector A':{'to':'甲'},'detector B':{'to':'乙'}}
    cases=[
      ('term','Flux was measured.','测量了通量。','测量了流量。'),
      ('unit','It was 9 mW.','该值为 9 mW。','该值为 9 W。'),
      ('amount','It was 9 mW.','该值为 9 mW。','该值为 8 mW。'),
      ('formula','We used $x_i^2$.','使用 $x_i^2$。','使用 $x_j^2$。'),
      ('citation','See [3].','参见 [3]。','参见 [4]。'),
      ('reference','See Figure 2.','见图 2。','见表 2。'),
      ('multiplicity','From 3 to 3.','从 3 到 3。','从 3 开始。'),
      ('binding','Detector A: 4 mW, detector B: 9 mW.','甲：4 mW，乙：9 mW。','乙：4 mW，甲：9 mW。'),
      ('negation','Flux did not increase.','通量未增加。','通量增加。'),
      ('semantic','The wall is opaque.','墙不透光。','墙是透明的。')]
    def classify(src,tgt):
        numbers=lambda t:Counter(re.findall(r'\d+(?:\.\d+)?',t))
        hits=active(rules,src,'P1.1',src)
        hard,review=compare(src,tgt,hits,rules,'zh')
        specific=any('term/value sequence' in x or 'polarity change' in x or 'order changed' in x for x in review)
        return [numbers(src)!=numbers(tgt),bool(hard),bool(hard or specific)]
    for i in [2,3]:
        flagged=[classify(c[1],c[i]) for c in cases]
        print('correct' if i==2 else 'mutated','numeric | hard | hard + focused alerts',list(map(sum,zip(*flagged))))
        print('missed/clean',[c[0] for c,f in zip(cases,flagged) if not f[2]])

def run(base,*args,data=None,code=0):
    p=subprocess.run([sys.executable,str(Path(__file__).with_name('translate.py')),'--base',str(base),*args],
        input=json.dumps(data,ensure_ascii=False) if isinstance(data,dict) else data,
        text=True,encoding='utf8',capture_output=True,env=dict(os.environ,PYTHONUTF8='1'))
    assert p.returncode==code,(args,p.returncode,p.stdout,p.stderr)
    return p.stdout

def get(base,name):
    return json.loads((base/'output'/name).read_text(encoding='utf8'))

def create(base,text,contract):
    d=base/'input'
    base.mkdir(parents=True,exist_ok=False)
    d.mkdir()
    (d/'case.json').write_text(json.dumps(dict(case_id='sample-only',output_contract=contract)),encoding='utf8')
    (d/'paper.md').write_text(text,encoding='utf8')

def demo(base):
    create(base,r"""# Surface flux
Detector A measured 4 mW, whereas detector B measured 9 mW [3].
The flux did not increase below 5 °C. This may reflect drift.
Figure 2: Flux at $t_0$ and $t_1$ [4, 5].
The magnetic flux was recorded separately.
""",['case_id','answer','aligned','glossary','status','changes','uncertainty','evidence'])
    run(base,'init')
    assert get(base,'result.json')['status']=='partial'
    terms={'flux':dict(to='通量',when={'magnetic':'磁通量'},ban=['流量'],why='热流与磁学语境分开'),
           'detector A':'探测器甲','detector B':'探测器乙'}
    run(base,'put',data={'terms':terms,'change':'建立术语表'})
    batch=run(base,'next','--mask')
    assert '⟦1⟧' in batch and '磁通量' in batch
    good={'P1':'# 表面通量','P2':'探测器甲测得 4 mW，而探测器乙测得 9 mW [3]。',
          'P3':['低于 5 °C 时，通量未增加。','这可能反映了漂移。'],
          'P4':'图 2：在 $t_0$ 与 $t_1$ 时的通量 [4, 5]。','P5':'另行记录了磁通量。'}
    notes={'P2':'甲为 4 mW，乙为 9 mW，对比和引文在原句。',
           'P3.1':'否定仅针对低于 5 °C 时的增加。','P3.2':'这回指未增加的现象，保留可能性。'}
    bad=copy.deepcopy(good)
    bad.pop('P5')
    bad['P1']='# 表面流量'
    bad['P2']='探测器乙测得 4 mW，而探测器甲测得 9 mW [3]。'
    bad['P3']=['低于 6 W 时，通量增加。','这可能反映了漂移。']
    bad['P4']='图 3：在 $t_0$ 与 $t_2$ 时的通量 [5]。'
    custom={'answer':'@translation','aligned':'@paragraphs'}
    run(base,'put',data={'translations':bad,'fields':custom,'change':'示例故意加入错误','status':'success'})
    a=get(base,'audit.json')
    assert a['status']=='partial'
    cases={'term':'P1.1 term','forbidden':'banned 流量','missing':'P5.1 missing','value/unit':'lost number 5°C',
           'citation':'lost citation','formula':'lost formula','label':'lost label','group':'term/value sequence',
           'negation':'possible polarity change'}
    found=[name for name,m in cases.items() if any(m in item for item in a['errors']+a['pending_review'])]
    print('Injected faults detected',found)
    assert set(found)==set(cases),a
    run(base,'check',code=1)
    stage={'translations':good,'reviews':notes,'change':'逐句对照校正','status':'success'}
    run(base,'put',data=stage)
    run(base,'check')
    before=get(base,'result.json')
    assert len(before['aligned'])==5 and before['case_id']=='sample-only'
    assert before['status']=='success' and before['answer'].count('通量')==4
    run(base,'put',data={'terms':{'flux':dict(terms['flux'],to='热通量')},'backfill':True,'change':'明确热学语境'})
    post=get(base,'result.json')
    assert post['answer'].count('热通量')==3 and '磁通量' in post['answer'] and '磁热通量' not in post['answer']
    assert len(post['changes'][-1]['edits'])==3
    assert any('P3.1' in msg for msg in get(base,'audit.json')['pending_review'])
    run(base,'put',data={'reviews':notes,'status':'success','change':'复核回填后的测量对象和条件'})
    run(base,'check')
    assert get(base,'result.json')['status']=='success'
    print('PASS glossary backfill across title, body and caption; context exception retained')
    out=base/'output/result.json'
    saved=out.read_bytes()
    run(base,'put',data='{"translations":{"P1":"a","P1":"b"}}',code=1)
    run(base,'put',data={'translations':{'P3':'missing a sentence'}},code=1)
    assert saved==out.read_bytes()
    print('PASS duplicate keys and sentence count mismatch rejected before writing')
    print('Example outputs:',base/'output')

if __name__=='__main__':
    compare_checks()
    demo(Path(sys.argv[1]))
