"""Advisory only. Compare endpoint equivalence classes without merging board scopes."""
from collections import Counter,defaultdict

def endpoints(nets):
    result={}
    if not nets:raise ValueError('没有网络证据')
    for name,pins in nets.items():
        if not name or not pins:raise ValueError('空网名或空端点')
        for p in pins:
            if not isinstance(p,tuple) or len(p)!=2 or not all(isinstance(s,str) and s.strip() for s in p) or p in result:
                raise ValueError('端点不唯一或缺失')
            result[p]=name
    return result

def pair_count(n):return n*(n-1)//2

def explain(left,right):
    a,b=endpoints(left),endpoints(right)
    common=a.keys() & b.keys()
    if not common:raise ValueError('没有共同端点')
    cross=Counter((a[p],b[p]) for p in common)
    old=Counter(a.values())
    new=Counter(b.values())
    fwd,rev=defaultdict(set),defaultdict(set)
    for x,y in cross:
        fwd[x].add(y)
        rev[y].add(x)
    identical=sum(map(pair_count,cross.values()))
    kept_before=Counter(a[p] for p in common)
    kept_after=Counter(b[p] for p in common)
    changed=[]
    for p in sorted(a.keys() | b.keys()):
        x,y=a.get(p),b.get(p)
        if x==y and old[x]==new[y]==cross[x,y]:continue
        unchanged=cross[x,y]
        changed.append(dict(ref=p[0],pin=p[1],before=x,after=y,
                         lostPeers=(old[x]-unchanged if y else old[x]-1) if x else 0,
                         gainedPeers=(new[y]-unchanged if x else new[y]-1) if y else 0))
    return dict(scope='schematic_connected_endpoints_only',policyDecision=None,physicalConnectivity='not_verified',
        renames=[(x,y) for x,y in sorted(cross) if x!=y and cross[x,y]==old[x]==new[y]],
        splits=[(x,sorted(v)) for x,v in sorted(fwd.items()) if len(v)>1],
        merges=[(y,sorted(v)) for y,v in sorted(rev.items()) if len(v)>1],
        newlyInExport=len(b.keys()-a.keys()),noLongerInExport=len(a.keys()-b.keys()),
        commonEndpoints=len(common),lostCommonPairs=sum(map(pair_count,kept_before.values()))-identical,
        gainedCommonPairs=sum(map(pair_count,kept_after.values()))-identical,
        affected=changed)

def from_indexes(l,r):
    if l[0]!=r[0]:raise ValueError('板卡或图页未绑定')
    def mapped(idx):
        pages=idx[0][3]
        views=[]
        for page in pages:
            rows=idx[3]['netlist',page,'connections']
            mapping={row['name']:sorted((p['designator'],str(p['number'])) for p in row['connections']) for row in rows}
            if len(mapping)!=len(rows):raise ValueError('同名网络')
            views.append(mapping)
        if not views or any(v!=views[0] for v in views[1:]):raise ValueError('各页导出网络未一致，停止推断')
        return views[0]
    result=explain(mapped(l),mapped(r))
    for p in result['affected']:
        for role,idx in [('beforePage',l),('afterPage',r)]:
            p[role]=idx[0][3].get(idx[3].get(('component',p['ref'],'page')))
    return result
