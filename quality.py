"""Bilingual sentence checks. No external APIs. Preserve multiplicity, units and context."""
import re
from collections import Counter

FORM=r'(?<!\\)\$\$[\s\S]+?\$\$|(?<!\\)\$[^$\n]+?\$|\\\(.+?\\\)|\\\[.+?\\\]|\\(?:cite\w*|eqref|ref|label)\{[^{}]+\}|\\begin\{(?:equation|align)\*?\}.+?\\end\{(?:equation|align)\*?\}'
CITE=r'\[\s*\d+(?:\s*[,;–−-]\s*\d+)*\s*\]'
LABEL=r'(?:\b(?:fig(?:ure)?s?|tables?|eq(?:uation)?s?|algorithms?)\.?|图|表|公式|式|算法)\s*[(（]?[A-Za-z]?\d+(?:\.\d+)*(?:[a-zA-Z]|\([a-z]\))?[）)]?'
UNIT=r'(?:°[CF]|[μµnumkMGT]?(?:mol|Pa|Hz|eV|J|L|l|K|V|A|W|g|m|s|B|N|M)|h|min|ms|dB|bp|kDa|ppm|rpm|wt%|%|‰)(?:[²³]|\^?[−-]?\d)?(?![a-zA-Z])'
NUM=r'(?:[<>≤≥≈±~]=?\s*)?[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?:\s*'+UNIT+r'(?:/'+UNIT+r')*)?'
TOKEN=re.compile(r'(?P<formula>'+FORM+r')|(?P<citation>'+CITE+r')|(?P<label>(?i:'+LABEL+r'))|(?P<number>'+NUM+r')')
HOLE=re.compile(r'⟦(\d+)⟧')
CUES={
'negation':r'\b(?:no|neither|nor|not|never|without|lack\w*|fail(?:ed|s)? to|unlikely|cannot|insignificant|non[- ]significant)\b|不|未|无|缺乏|并非|没有|难以',
'limit':r'\b(?:only|unless|except|at (?:least|most)|up to|if|provided that|under|fewer|less|more than|within)\b|仅|除非|只|至多|至少|条件|低于|超过|如果|若|以内',
'hedge':r'\b(?:may|might|could|suggest\w*|likely|potentially|appear\w*|approximately|possibly)\b|可能|或许|提示|似乎|约',
'contrast':r'\b(?:although|despite|though|whereas|however|but|yet|instead|rather than|while)\b|虽|然而|但|而非|相比|尽管',
'cause':r'\b(?:lead[s]? to|led to|due to|because|therefore|caus\w+|hence|thus|associated with|correlat\w+)\b|导致|由于|因为|所以|相关|因果|因此',
'referent':r'\b(?:this|these|those|it|they|former|latter|respectively|its|their)\b|该|这些|前者|后者|分别|它们|其',
'direction':r'\b(?:increase\w*|decrease\w*|lower|higher|improv\w*|reduce\w*|exceed\w*|outperform\w*)\b|增加|降低|提高|下降|超过|优于'
}
LABELS={'figure':('图','Figure'),'table':('表','Table'),'equation':('式','Equation'),'algorithm':('算法','Algorithm')}

def sentences(t):
    """Retain punctuation and offsets in the indexed paragraph, skip scientific abbreviations."""
    start=0
    protected=[m.span() for m in re.finditer(FORM,t)]
    for m in re.finditer(r'[。！？!?]+[”’」"]*|[.]+[”’"]*(?=\s|$)',t):
        if any(a<=m.start()<b for a,b in protected):continue
        if m.group().startswith('.') and re.search(r'(?:\b(?:et al|e\.g|i\.e|vs|figs?|eqs?|dr|prof|ref|refs|no|approx|mr|ms|dept|vol|pp)|(?:\b[A-Z]\.)+[A-Z])$',t[:m.start()],re.I):continue
        if re.fullmatch(r'\s*(?:(?:Figure|Fig\.|Table|Equation)\s+)?\d+(?:\.\d+)*',t[start:m.start()],re.I):continue
        if re.search(r'(?:^|[\s,])(?<!°)[A-Z]$',t[:m.start()]) and re.match(r'\s+(?!This\b|These\b|The\b|We\b|It\b)[A-Z][a-z]',t[m.end():]):continue
        if m.end()>start:
            yield start,m.end(),t[start:m.end()]
        start=m.end()
        while start<len(t) and t[start].isspace():start+=1
    if start<len(t):yield start,len(t),t[start:]

def label(t):
    k=re.match(r'[A-Za-z]+|公式|图|表|式|算法',t)[0].lower()
    group='figure' if k.startswith('fig') or k=='图' else 'table' if k.startswith('tab') or k=='表' else 'algorithm' if k.startswith('alg') or k=='算法' else 'equation'
    suffix=t[len(k):].lstrip(' .')
    return group,suffix

def key(m):
    t=m[0]
    if m.lastgroup=='label':
        g,s=label(t)
        return g+':'+re.sub(r'\s+','',s.translate(str.maketrans('（）','()')))
    if m.lastgroup=='formula':return t
    return re.sub(r'\s+','',t).replace('−','-').replace('µ','μ').replace('–','-')

def masked(text,lang):
    parts=[]; slots=[]; end=0
    for m in TOKEN.finditer(text):
        parts.append(text[end:m.start()])
        val=m[0]
        if m.lastgroup=='label' and lang in ('zh','en'):
            g,n=label(val)
            val=LABELS[g][int(lang=='en')]+' '+n
        slots.append(val)
        parts.append('⟦'+str(len(slots))+'⟧')
        end=m.end()
    return ''.join(parts)+text[end:],slots

def restore(text,src,lang):
    _,slots=masked(src,lang)
    return HOLE.sub(lambda m:slots[int(m[1])-1] if 1<=int(m[1])<=len(slots) else m[0],text)

def pattern(term,case=False):
    def edge(c):return c.isascii() and c.isalnum()
    return re.compile((r'(?<![a-zA-Z0-9])' if edge(term[0]) else '')+re.escape(term).replace(r'\ ',r'\s+')
                      +(r'(?![a-zA-Z0-9])' if edge(term[-1]) else ''),0 if case else re.I)

def active(terms,text,sid,context):
    used=[]; matches=[]
    for src,rule in sorted(terms.items(),key=lambda item:-len(item[0])):
        positions=[]
        for m in pattern(src,rule.get('case',False)).finditer(text):
            if any(m.start()<b and m.end()>a for a,b in used):continue
            used.append(m.span())
            positions.append(m.start())
        if not positions:continue
        dst=rule['to']
        reason=rule.get('why','')
        for hint,value in rule.get('when',{}).items():
            if hint.casefold() in context.casefold():
                dst=value; reason='context: '+hint
                break
        if sid in rule.get('exceptions',{}):
            dst=rule['exceptions'][sid]; reason='explicit exception '+sid+' '+reason
        matches.append(dict(source=src,target=dst,count=len(positions),reason=reason,offsets=positions))
    return matches

def risks(text):
    return {k:m[0] for k,p in CUES.items() if (m:=re.search(p,text,re.I))}

def bindings(t,hits,field):
    """Compare the ordered term/value structure even when all amounts were preserved."""
    events=[(m.start(),key(m)) for m in TOKEN.finditer(t) if m.lastgroup=='number']
    if len(events)<2:return []
    for h in hits:
        term=h[field]
        matches=list(pattern(term).finditer(t))
        if len(matches)==1:events.append((matches[0].start(),'term:'+h['source']))
    return [v for _,v in sorted(events)]

def compare(src,dst,hits,terms,lang):
    errors=[]; review=[]
    if not dst.strip():return ['missing'],[]
    if re.search('[⟦⟧]',dst):errors.append('unresolved placeholder')
    if dst==src and len(src)>24 and re.search(r'[a-zA-Z]{4}|[一-鿿]{3}',src):
        review.append('unchanged text')
    if lang=='zh' and len(re.findall('[a-zA-Z]+',src))>5 and not re.search('[一-鿿]',dst):review.append('no Chinese')
    if lang=='en' and re.search('[一-鿿]{3}',dst):review.append('remaining Chinese')
    def tokens(t):
        return [(m.lastgroup,key(m)) for m in TOKEN.finditer(t)]
    a=tokens(src); b=tokens(dst)
    for name,diff in [('lost',Counter(a)-Counter(b)),('extra',Counter(b)-Counter(a))]:
        errors.extend(f'{name} {k} {s} ×{n}' for (k,s),n in diff.items())
    if a!=b and Counter(a)==Counter(b):review.append('order changed: verify value–group and citation mapping')
    left=bindings(src,hits,'source'); right=bindings(dst,hits,'target')
    if left and left!=right and Counter(left)==Counter(right):
        review.append('term/value sequence '+str(left)+' → '+str(right))
    symbols=r'[α-ωΑ-Ω∑∫√∞≈≤≥≠±×→Δ=]'
    if Counter(re.findall(symbols,src))!=Counter(re.findall(symbols,dst)):review.append('operator or Greek symbol changed')
    if len(src)>120 and len(dst)<len(src)*.13:review.append('possible omission')
    for h in hits:
        rule=terms[h['source']]
        count=len(pattern(h['target'],rule.get('target_case',False)).findall(dst))
        if not count:errors.append('term '+h['source']+' → '+h['target'])
        elif count<h['count']:review.append('term count '+h['source'])
        for banned in rule.get('ban',[]):
            if pattern(banned).search(dst):errors.append('banned '+banned)
    r=risks(src)
    if r:review.append('verify '+', '.join(k+'='+v for k,v in r.items()))
    if lang in ('en','zh') and ('negation' in r) != ('negation' in risks(dst)):
        review.append('possible polarity change')
    if sum(k=='number' for k,_ in a)>=2:review.append('bind each value to its object, direction and unit')
    if re.search(r'[=∑√∫≤≥±]|\\[A-Za-z]+',src):review.append('check notation against original')
    return errors,review
