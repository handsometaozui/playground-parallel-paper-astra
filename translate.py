"""Parallel Paper 1.0 — incremental bilingual evidence and terminology management."""
import argparse,sys,re,json,io,csv
from pathlib import Path
from collections import Counter,defaultdict
from source import index,strings,norm,digest,render,run
from contract import load,save,dump,spec,expand,schema_issues
from quality import sentences,masked,restore,active,compare,pattern,risks

def require(ok,why):
    if not ok:raise ValueError(why)

def ids(expr,known):
    if isinstance(expr,list):expr=','.join(expr)
    keys=list(known)
    chosen=set()
    for part in expr.split(','):
        first,sep,last=part.strip().partition('-')
        require(first in known and (not sep or last in known),'unknown ID '+part)
        if sep:
            i=keys.index(first); j=keys.index(last)
            require(i<=j,'reversed range '+part)
            chosen.update(keys[i:j+1])
        else:chosen.add(first)
    return [k for k in keys if k in chosen]

def build_index(docs,rows,joins,auto):
    pars={}
    for i,r in enumerate(rows,1):
        r['file']=docs[int(r['doc'][1:])-1]['file']
        k='P'+str(i)
        pars[k]=dict(id=k,kind=r['kind'],section=r['section'],source=r['text'],anchors=[r])
    def join(group,manual):
        keep=pars[group[0]]
        for k in group[1:]:
            p=pars[k]
            require(p['anchors'][0]['doc']==keep['anchors'][0]['doc'],'cross-document join')
            sep='' if keep['source'].endswith(('-','‐')) or re.search('[一-鿿]$',keep['source']) and re.match('[一-鿿]',p['source']) else ' '
            keep['source']+=sep+p['source']
            keep['anchors']+=p['anchors']
            keep['join']='manual' if manual else 'auto'
            del pars[k]
    for group in joins:
        join(ids(group,pars),True)
    prev=None
    if auto:
        for k,p in list(pars.items()):
            if p['kind'] in ('layout','margin'):continue
            if prev:
                last=prev['anchors'][-1]
                r=p['anchors'][0]
                if (last['doc']==r['doc'] and last['sid']==r['sid'] and prev['kind']==p['kind']=='body'
                    and not prev.get('join')=='manual' and not p.get('join')
                    and not re.search(r'[.!?。！？:：;；|]$',prev['source'])
                    and (r.get('part',1)>1 or (r['mode'] in ('poppler','pymupdf') and
                        len(prev['source'])>90 and re.match('[a-z]',p['source']) and len(p['source'])>25))
                    and len(prev['source'])+len(p['source'])<4500):
                    join([prev['id'],k],False)
                    continue
            prev=p
    for p in pars.values():
        if p['kind']=='layout':p['section']='PDF layout p'+str(p['anchors'][0].get('page','?'))
        p['sentences']=[dict(id=p['id']+'.'+str(i),start=a,end=b,source=t)
                        for i,(a,b,t) in enumerate(sentences(p['source']),1)]
    return pars

def initialise(args):
    case=load(inp/'case.json',{})
    require(not statefile.exists() or args.reset,'Existing project. Use next or explicitly init --reset')
    require(isinstance(case,dict),'case.json must be an object')
    contract=case.get('output_contract',{})
    cid=case.get('case_id',case.get('id'))
    files=sorted(p for p in inp.rglob('*') if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(inp.resolve())
                 and p not in (inp/'case.json',inp/'task.md'))
    if args.files:
        files=[p for p in files if p.relative_to(inp).as_posix() in args.files]
        require(len(files)==len(set(args.files)),'check --files against input paths')
    print('case',cid,'contract',dump(contract),'selected files',[str(p.relative_to(inp)) for p in files])
    save(out/'result.json',{**spec(contract),'case_id':cid,'status':'partial','reason':'Reading input'})
    docs,rows=index(inp,work,files,args.ocr)
    for name in args.inline:
        require(name in case,'unknown case field '+name)
        did='D'+str(len(docs)+1)
        start=len(rows)
        for r in strings(case[name],'$.'+name):
            rows.append(dict(r,id=did+'.'+str(len(rows)+1),doc=did,kind='body',section=name,sid=did))
        docs.append(dict(id=did,file='case.json',field=name,sha256=digest(inp/'case.json'),blocks=len(rows)-start,warnings=[]))
    pars=build_index(docs,rows,args.join,not args.separate)
    scope=[k for k,p in pars.items() if p['kind'] not in ('margin','layout')]
    s=dict(case_id=cid,contract=contract,docs=docs,to=args.to,terms={},scope=scope,scope_reason='all primary blocks',
           entries={},checks={},fields={},changes=[],limits=[],status='partial',reason='Translation pending')
    save(work/'paragraphs.json',pars)
    save(work/'fields.json',spec(contract))
    save(work/'map.txt','\n'.join(line(p,0) for p in pars.values())+'\n')
    save(statefile,s)
    report(s,pars,True)
    for d in docs:print(d['id'],d['file'],d['blocks'],d['warnings'][:5])
    for p in [p for p in pars.values() if p['kind'] in ('heading','caption') or p.get('join')][:50]:print(line(p,100))
    print('Candidate terms:',terms_from(pars)[:20])
    print('Full inventory',work/'map.txt')

def terms_from(pars):
    phrases=Counter()
    for p in pars.values():
        if p['kind'] in ('layout','margin'):continue
        t=p['source']
        phrases.update(re.findall(r'\b[A-Z][A-Z\d-]{1,}\b|\b\w+(?:-\w+)+\b',t))
        words=re.findall(r'[A-Za-z]+',t.lower())
        phrases.update(a+' '+b for a,b in zip(words,words[1:]) if min(len(a),len(b))>=4 and
                       a not in ('that','this','were','from','with','which','have','these','than','their','also','more'))
    return phrases.most_common(100)

def line(p,limit):
    pos=','.join(str(a.get('page',a['location'])) for a in p['anchors'])
    return f"{p['id']} {p['anchors'][0]['doc']}:{pos} {p['kind']} {p.get('join','')} {p['section']} | "+p['source'][:limit or None]

def view(s,pars,args):
    if args.cmd=='page':
        path=inp/next(d['file'] for d in s['docs'] if d['id']==args.doc)
        require(args.n>0 and path.suffix.lower()=='.pdf','need PDF and page')
        if args.layout:print(run(['pdftotext','-layout','-f',str(args.n),'-l',str(args.n),str(path),'-']).decode('utf8','replace'))
        else:print(render(path,args.n,work/f'{args.doc}-{args.n}'))
        return
    keys=ids(args.ids,pars) if args.ids else list(pars)
    if args.cmd=='list':
        keys=[k for k in keys if (not args.search or re.search(args.search,line(pars[k],0),re.I)) and
              (not args.page or any(a.get('page') in args.page for a in pars[k]['anchors']))]
        for k in keys[args.start:args.start+args.limit]:
            print('+' if k in s['scope'] else '-',line(pars[k],args.width))
        print(len(keys),'matches')
        return
    all_units=[(k,u) for k in s['scope'] for u in pars[k]['sentences']]
    allowed=set(keys)
    todo=[i for i,(k,u) in enumerate(all_units) if k in allowed and (args.ids or not s['entries'].get(u['id']))]
    if not todo:
        print('No more pending sentences. Run check.')
        return
    print('context only')
    for k,u in all_units[max(0,todo[0]-2):todo[0]]:
        print(u['id'],u['source'][-190:],s['entries'].get(u['id'],'')[-150:])
    before=''; shown=0; size=0
    for i in todo[:args.limit]:
        k,u=all_units[i]
        if size>=args.chars:break
        p=pars[k]
        if k!=before:
            print('##',k,p['section'],p['kind'],p.get('join',''))
            before=k
        hits=active(s['terms'],u['source'],u['id'],u['source']+' '+p['section'])
        text=u['source']
        fmt,slots=masked(text,s['to'])
        print(u['id'],fmt if args.mask else text)
        if args.mask and slots:print('restore',slots)
        if hits:print('terms',', '.join(h['source']+'→'+h['target'] for h in hits))
        if risks(text):print('review',risks(text))
        if u['id'] in s['entries']:print('draft',s['entries'][u['id']])
        size+=len(text); shown+=1
    print(shown,'shown of',len(todo))
    if todo[shown-1]+1<len(all_units):
        print('following context only:',all_units[todo[shown-1]+1][1]['source'][:200])

def apply_patch(s,pars,b):
    allowed={'scope','scope_reason','exclude','terms','translations','reviews','fields','limits','status','reason','change','backfill','clear'}
    require(isinstance(b,dict) and set(b)<=allowed,'unknown patch key, use '+str(sorted(allowed)))
    units={u['id']:(u,p) for p in pars.values() for u in p['sentences']}
    if 'scope' in b or 'exclude' in b:
        scope=ids(b['scope'],pars) if 'scope' in b else s['scope']
        exclude=set(ids(b['exclude'],pars)) if b.get('exclude') else set()
        s['scope']=[k for k in scope if k not in exclude]
        require(b.get('scope_reason'),'provide scope_reason')
        s['scope_reason']=b['scope_reason']
    changed=[]; edits=[]; applied=[]
    def assign(key,value,how):
        require(key in units and isinstance(value,str),'unknown sentence or non-string '+key)
        require(units[key][1]['id'] in s['scope'],'outside scope '+key)
        text=restore(value.strip(),units[key][0]['source'],s['to'])
        old=s['entries'].get(key,'')
        if old!=text:
            s['entries'][key]=text
            s['checks'].pop(key,None)
            if old:edits.append(dict(id=key,before=old,after=text,via=how))
            else:applied.append(key)
    for key in b.get('clear',[]):assign(key,'','clear')
    for src,r in b.get('terms',{}).items():
        require(src and isinstance(src,str),'empty term')
        rule={'to':r} if isinstance(r,str) else r
        old=s['terms'].get(src)
        if rule is None:s['terms'].pop(src,None)
        else:
            require(isinstance(rule,dict) and isinstance(rule.get('to'),str) and rule['to'],'need to for '+src)
            require(isinstance(rule.get('ban',[]),list) and all(isinstance(x,str) and x for x in rule.get('ban',[])),'bad ban')
            for f in ('when','exceptions'):
                require(isinstance(rule.get(f,{}),dict) and all(isinstance(x,str) and x for x in rule.get(f,{}).values()),'bad '+f)
            require(set(rule.get('exceptions',{}))<=set(units),'unknown exception id')
            s['terms'][src]=rule
        if old!=rule:changed.append(dict(term=src,before=old,after=rule))
    if changed:
        for key,text in list(s['entries'].items()):
            u,p=units[key]
            if p['id'] not in s['scope']:continue
            context=u['source']+' '+p['section']
            hits=active(s['terms'],u['source'],key,context)
            for ch in changed:
                src=ch['term']
                if not pattern(src).search(u['source']):continue
                s['checks'].pop(key,None)
                if not b.get('backfill') or not ch['before']:continue
                old=active({src:ch['before']},u['source'],key,context)
                new=next((h for h in hits if h['source']==src),None)
                if not old or not new or old[0]['target']==new['target']:continue
                rx=pattern(old[0]['target'],True)
                current=s['entries'][key]
                if len(rx.findall(current))==new['count'] and not pattern(new['target']).search(current):
                    assign(key,rx.sub(lambda _:new['target'],current),'glossary '+src)
    for key,value in b.get('translations',{}).items():
        if key in pars:
            us=pars[key]['sentences']
            if isinstance(value,str):value=[value]
            require(isinstance(value,list) and len(us)==len(value),key+' requires '+str(len(us))+' sentences')
            for u,v in zip(us,value):assign(u['id'],v,'translation')
        else:assign(key,value,'translation')
    for key,detail in b.get('reviews',{}).items():
        group=[u['id'] for u in pars[key]['sentences']] if key in pars else [key]
        for name in group:
            require(name in units and s['entries'].get(name),'review requires translation '+name)
            record={'note':detail} if isinstance(detail,str) else detail
            require(isinstance(record,dict) and isinstance(record.get('note'),str) and len(record['note'].strip())>=4,'explain review '+name)
            s['checks'][name]=record
    if 'limits' in b:
        require(isinstance(b['limits'],list) and all(isinstance(x,str) for x in b['limits']),'limits array')
        s['limits']=b['limits']
    s['fields'].update(b.get('fields',{}))
    s['status']=b.get('status','partial')
    require(s['status'] in ('success','partial','unable','refused'),'bad status')
    s['reason']=b.get('reason','' if s['status']=='success' else 'Work in progress')
    s['changes'].append(dict(revision=len(s['changes'])+1,change=b.get('change',''),new=applied,edits=edits,
                             glossary=changed,reviewed=list(b.get('reviews',{})),scope=b.get('scope'),excluded=b.get('exclude'),
                             fields=list(b.get('fields',{})),requested_status=s['status']))

def evaluate(s,pars):
    errors=[]; pending=[]; warnings=[]; pairs=[]; seen={}; usage=defaultdict(list)
    total=done=0
    if not s['scope']:errors.append('No selected source')
    for d in s['docs']:
        path=inp/d['file']
        if not path.exists() or d.get('sha256')!=digest(path):errors.append(d['file']+' changed or missing')
        if d.get('error') or not d['blocks']:warnings.append(d['file']+' unreadable')
        if any('sparse' in w or 'damage' in w for w in d['warnings']):warnings.append(d['file']+' inspect sparse or damaged pages')
    if warnings and not s['limits']:pending.append('Describe input limitations or verification in limits')
    for k in s['scope']:
        p=pars[k]; units=[]
        for u in p['sentences']:
            key=u['id']; text=u['source']; dst=s['entries'].get(key,''); total+=1
            rec=s['checks'].get(key,{})
            hits=active(s['terms'],text,key,text+' '+p['section'])
            for h in hits:usage[h['source']].append(key)
            err,flags=compare(text,dst,hits,s['terms'],s['to'])
            if dst:
                done+=1
                if len(dst)>13 and dst in seen and seen[dst][1]!=text:flags.append('same translation as '+seen[dst][0])
                seen[dst]=(key,text)
                if p.get('join'):flags.append('check continuity of joined blocks')
                if any(a['mode']=='ocr' for a in p['anchors']):flags.append('check original scan')
            if err:errors.append(key+' '+', '.join(err))
            if flags and not rec:pending.append(key+' '+', '.join(flags))
            if rec.get('uncertain'):pending.append(key+' '+rec['note'])
            units.append(dict(u,translation=dst,terms=hits,errors=err,review_flags=flags,review=rec))
        sep='' if s['to']=='zh' else ' '
        pairs.append(dict(p,sentences=units,translation=sep.join(u['translation'] or '⟪'+u['id']+' untranslated⟫' for u in units)))
    glossary=[dict(source=k,**v,used_in=usage[k]) for k,v in s['terms'].items()]
    selected=set(s['scope'])
    audit=dict(total=total,translated=done,paragraphs=len(pairs),errors=errors,pending_review=pending,
               excluded_paragraphs=[k for k in pars if k not in selected],scope_reason=s['scope_reason'],
               warnings=warnings,unused_terms=[g['source'] for g in glossary if not g['used_in']])
    return pairs,glossary,audit

def report(s,pars,write):
    pairs,glossary,audit=evaluate(s,pars)
    errors=audit['errors']; pending=audit['pending_review']
    evidence=[dict(id=p['id'],section=p['section'],source=p['source'],anchors=p['anchors'],
                   sentences=[dict(id=u['id'],start=u['start'],end=u['end']) for u in p['sentences']]) for p in pairs]
    translation='\n\n'.join(p['translation'] for p in pairs)
    status=s['status']
    if (errors or pending) and status=='success':status='partial'
    limits=s['limits']+pending+[e for e in errors if ' missing' not in e]
    data=dict(translation=translation,paragraphs=pairs,bilingual=pairs,glossary=glossary,evidence=evidence,sources=s['docs'],
              uncertainty=limits,changes=s['changes'],scope=s['scope'],scope_reason=s['scope_reason'])
    data['main_result']=dict(translation=translation,paragraphs=pairs,glossary=glossary)
    lib=dict(data,translated_text=translation,bilingual_pairs=pairs,segments=pairs,term_table=glossary,qa=audit.copy(),
             result=data['main_result'],change_log=s['changes'],**{p['id']:p for p in pairs})
    fields=spec(s['contract'])
    fields.update({k:lib[k] for k in fields if k in lib})
    fields.update(expand(s['fields'],lib))
    default=dict(main_result=data['main_result'],evidence=evidence,sources=s['docs'],uncertainty=limits,changes=s['changes'],
                 artifacts=['bilingual.md','parallel.json','translation.txt','glossary.tsv','audit.json'])
    result={**default,**fields,'case_id':s['case_id']}
    result['status']=s['fields'].get('status',status) if s['status']==status else status
    if status!='success' and result['status'] in ('success','成功'):result['status']=status
    result['reason']=s['fields'].get('reason',s['reason'])
    if s['status']!=status:result['reason']=' | '.join((errors+pending)[:4])
    schema=s['contract']
    if isinstance(schema,dict) and 'properties' in schema and schema.get('additionalProperties') is False:
        result={k:v for k,v in result.items() if k in schema['properties'] or k=='case_id'}
    if not write:
        result=load(out/'result.json',{})
        if load(work/'snapshot.json')!=result:audit['warnings'].append('manual result changes: compare to parallel.json')
        if load(out/'parallel.json',{}).get('paragraphs')!=pairs:errors.append('parallel.json differs from source or state')
        for f in ['bilingual.md','translation.txt','glossary.tsv','audit.json']:
            if not (out/f).exists():errors.append('missing '+f)
    for k in spec(schema):
        if k not in result or result[k] is None:errors.append('unfilled field '+k)
    if s['case_id'] is None or result.get('case_id')!=s['case_id']:errors.append('case_id missing or changed')
    if isinstance(schema,dict) and 'properties' in schema:errors.extend(schema_issues(result,schema))
    if errors and status=='success':
        status='partial'
        if 'status' in result:result['status']=status
        if 'reason' in result:result['reason']=' | '.join(errors[:3])
    audit['status']=status
    audit['result_keys']=list(result)
    if write:
        save(out/'parallel.json',{k:v for k,v in data.items() if k not in ('main_result','bilingual','evidence')}|
             dict(case_id=s['case_id'],status=status,reason=result.get('reason',s['reason']),target=s['to']))
        save(out/'translation.txt',translation+'\n')
        md=[f"# {s['case_id']} · {status}",s['scope_reason']]
        for p in pairs:
            loc=' / '.join(f"{a['file']} "+('p.'+str(a['page'])+' ' if a.get('page') else '')+a['location'] for a in p['anchors'])
            md.append(f"## {p['id']} · {p['section']}\n\n{loc}")
            for u in p['sentences']:
                md.append(f"**{u['id']}** {u['source']}\n\n→ "+(u['translation'] or '⟪untranslated⟫'))
                if u['terms']:md.append(' · '.join(h['source']+' → '+h['target'] for h in u['terms']))
                if u['review']:md.append(('? ' if u['review'].get('uncertain') else '复核 · ')+u['review']['note'])
                if u['errors']:md.append('⚠ '+', '.join(u['errors']))
        md+=['## Review']+limits
        save(out/'bilingual.md','\n\n'.join(md)+'\n')
        t=io.StringIO()
        w=csv.writer(t,delimiter='\t',lineterminator='\n')
        w.writerow('source target reason ban context exceptions used_in'.split())
        for g in glossary:
            cols=[g['source'],g['to'],g.get('why',''),', '.join(g.get('ban',[])),json.dumps(g.get('when',{}),ensure_ascii=False),
                  json.dumps(g.get('exceptions',{}),ensure_ascii=False),','.join(g['used_in'])]
            w.writerow([("'"+v if v.lstrip().startswith(('=','+','-','@')) else v) for v in cols])
        save(out/'glossary.tsv',t.getvalue())
        save(out/'audit.json',audit)
        save(out/'result.json',result)
        save(work/'snapshot.json',result)
    print('status',status,'paragraphs',len(pairs),'translated',audit['translated'],'/',audit['total'],
          'errors',len(errors),'pending',len(pending),'unused terms',audit['unused_terms'][:8])
    print('\n'.join(errors[:5]+pending[:7]+audit['warnings'][:5]))
    return audit

def unique(items):
    obj={}
    for k,v in items:
        require(k not in obj,'duplicate key '+k)
        obj[k]=v
    return obj

def main():
    global inp,out,work,statefile
    cli=argparse.ArgumentParser()
    cli.add_argument('--base',type=Path)
    cmd=cli.add_subparsers(dest='cmd',required=True)
    q=cmd.add_parser('init')
    q.add_argument('--to',default='zh')
    q.add_argument('--reset',action='store_true')
    q.add_argument('--files',nargs='+')
    q.add_argument('--inline',nargs='+',default=[])
    q.add_argument('--join',action='append',default=[])
    q.add_argument('--separate',action='store_true')
    q.add_argument('--ocr',type=int,default=3)
    for name in ['list','next']:
        q=cmd.add_parser(name)
        q.add_argument('--ids')
        q.add_argument('--limit',type=int,default=24)
        if name=='list':
            q.add_argument('search',nargs='?')
            q.add_argument('--page',nargs='+',type=int)
            q.add_argument('--start',type=int,default=0)
            q.add_argument('--width',type=int,default=120)
        else:
            q.add_argument('--chars',type=int,default=4600)
            q.add_argument('--mask',action='store_true')
    q=cmd.add_parser('page')
    q.add_argument('doc');q.add_argument('n',type=int)
    q.add_argument('--layout',action='store_true')
    q=cmd.add_parser('put')
    q.add_argument('file',nargs='?',default='-')
    cmd.add_parser('check')
    args=cli.parse_args()
    inp,work,out=[args.base/d if args.base else Path('/input' if d=='input' else '/app/'+d) for d in ('input','work','output')]
    for d in work,out:d.mkdir(exist_ok=True,parents=True)
    statefile=work/'state.json'
    if args.cmd=='init':return initialise(args)
    s=load(statefile)
    require(s,'run init first')
    pars=load(work/'paragraphs.json')
    if args.cmd=='put':
        raw=sys.stdin.buffer.read() if args.file=='-' else Path(args.file).read_bytes()
        batch=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique)
        apply_patch(s,pars,batch)
        report(s,pars,True)
        save(statefile,s)
        save(work/f"batch-{len(s['changes']):03}.json",batch)
    elif args.cmd=='check':
        a=report(s,pars,False)
        if a['errors'] or a['pending_review']:sys.exit(1)
    else:view(s,pars,args)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8')
    try:main()
    except (ValueError,TypeError,KeyError,AttributeError,OSError,re.error,StopIteration) as e:
        sys.exit(f'{type(e).__name__}: {e}')
