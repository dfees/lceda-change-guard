"""Bounded schematic paths. Edges express membership, never signal direction or failure."""
from collections import defaultdict, deque
from .native import require
from .review import boards
from .checklist import side
from .effects import GROUND, RAIL, numeric

MAX_PEERS=24
MAX_SERIES=2
MAX_PATHS=96
MAX_SEEDS=64


def label(node):
    return node["ref"]+"."+node["pin"]


class Graph:
    def __init__(self,index):
        ident,parts,bom,facts,nets,_=index
        self.ident=ident
        self.nodes={}
        self.groups=defaultdict(list)
        self.refs=defaultdict(list)
        self.identity={}
        self.bridges={}
        self.parts=parts
        self.allpins={}
        self.unusable=set()
        for ref,part in parts.items():
            pins=part["pins"]["items"]
            numbers=[str(p["number"]) for p in pins]
            require(len(numbers)==len(set(numbers)),"引脚重号，停止追踪。")
            self.allpins[ref]=numbers
            page=facts["component",part["designator"],"page"]
            for pin,n in zip(pins,numbers):
                key=ref,n
                self.identity[key]=(page,part["id"],part["uniqueId"],pin["id"])
                if key not in nets:
                    continue
                require(nets[key] and key not in self.nodes,"网络或端点不唯一。")
                self.nodes[key]=dict(ref=ref,pin=n,name=pin.get("name"),net=nets[key],page=ident[3][page])
                if pin.get("noConnect") is True:
                    self.unusable.add(nets[key])
                self.refs[ref].append(key)
                self.groups[nets[key]].append(key)
            if ref.startswith("R") and len(pins)==len(self.refs[ref])==2 and numeric(ref,parts,bom):
                a,b=self.refs[ref]
                if self.nodes[a]["net"]!=self.nodes[b]["net"] and all(
                        p.get("noConnect") is False for p in pins):
                    self.bridges[a],self.bridges[b]=b,a
        require(set(nets)==set(self.nodes),"网表存在无对应端点。")
        for keys in self.groups.values():
            keys.sort()

    def boundary(self,net):
        if net in self.unusable:
            return "引脚未连接标志与网表冲突"
        if GROUND.fullmatch(net) or RAIL.fullmatch(net):
            return "疑似电源或地网"
        if len(self.groups[net])>MAX_PEERS:
            return "共享端点过多"
        return ""

    def walk(self,start):
        if start not in self.nodes:
            return dict(status="not_exported" if start in self.identity else "absent",paths=[],stops=[])
        seed=self.nodes[start]
        out=dict(status="observed",seed=seed,paths=[],stops=[])
        queue=deque([(start,[seed])])
        seen={seed["net"]}
        while queue:
            key,trail=queue.popleft()
            net=self.nodes[key]["net"]
            peers=self.groups[net]
            why=self.boundary(net)
            if why:
                out["stops"].append(dict(net=net,count=len(peers),reason=why))
                if net in self.unusable:
                    out["status"]="not_verified"
                continue
            depth=len(trail)//2
            for peer in peers:
                if peer==key or peer[0]==start[0]:
                    continue
                if len(out["paths"])>=MAX_PATHS:
                    out["stops"].append(dict(net=net,count=len(peers),reason="达到路径上限"))
                    return out
                path=trail+[self.nodes[peer]]
                out["paths"].append(dict(depth=depth,nodes=path,
                    crossPage=len({self.identity[n["ref"],n["pin"]][0] for n in path})>1))
                if peer not in self.bridges:
                    continue
                remote=self.bridges[peer]
                dest=self.nodes[remote]["net"]
                if dest in seen:
                    continue
                seen.add(dest)
                if depth>=MAX_SERIES:
                    out["stops"].append(dict(net=dest,count=len(self.groups[dest]),reason="达到两级电阻上限"))
                    continue
                queue.append((remote,path+[self.nodes[remote]]))
        return out


def keyset(graph,key):
    if key not in graph.nodes:
        return set()
    return set(graph.groups[graph.nodes[key]["net"]])-{key}


def compare_pin(left,right,key):
    x,y=[g.walk(key) for g in (left,right)]
    row=dict(pin=key[1],before=x,after=y,delta="unverified",lost=[],gained=[],rebound=[])
    if "not_verified" in (x["status"],y["status"]) or "not_exported" in (x["status"],y["status"]):
        return row
    if key in left.identity and key in right.identity and left.identity[key]!=right.identity[key]:
        row["delta"]="identity_changed"
        return row
    if "absent" in (x["status"],y["status"]):
        if key[0] in left.parts and key[0] in right.parts:
            return row
        row["delta"]="added" if x["status"]=="absent" else "removed"
        return row
    a,b=keyset(left,key),keyset(right,key)
    rebound=sorted(k for k in a&b if left.identity[k]!=right.identity[k])
    row.update(lost=[label(left.nodes[k]) for k in sorted(a-b)],
               gained=[label(right.nodes[k]) for k in sorted(b-a)],
               rebound=[label(right.nodes[k]) for k in rebound])
    rename=x["seed"]["net"]!=y["seed"]["net"]
    row["delta"]="members" if a!=b else "rebound" if rebound else "rename" if rename else "stable"
    return row


def trace_group(left,right,ref,changes):
    require(left.ident==right.ident,"板卡或图页身份不一致。")
    require(all(r["board"]==left.ident[0] and r["ref"]==ref for r in changes),"差异对象不匹配。")
    all_pins=any(r["area"]=="component" and r["field"] in ("value","designator","pins","footprint",
                     "includeInPcb","dnp","uniqueId","type") for r in changes)
    explicit={str(r["pin"]) for r in changes if r["area"]=="netlist" and r.get("pin")}
    if not (all_pins or explicit):
        return dict(status="no_seed",pins=[],omitted=0)
    pins=set(left.allpins.get(ref,[]))|set(right.allpins.get(ref,[])) if all_pins else set()
    ordered=sorted(explicit)+sorted(pins-explicit)
    result=[compare_pin(left,right,(ref,pin)) for pin in ordered[:MAX_SEEDS]]
    return dict(status="scoped" if result else "not_verified",pins=result,
                omitted=max(0,len(ordered)-MAX_SEEDS))


def trace_all(report,models,groups):
    a,b=map(boards,models)
    require(a.keys()==b.keys(),"不能确认板卡集合。")
    indexes={}
    traces={}
    for group in groups:
        name,ref=group["board"],group["ref"]
        if name not in indexes:
            indexes[name]=(Graph(side(models[0],a[name])),Graph(side(models[1],b[name])))
        rows=[report["changes"][i] for i in group["rows"]]
        traces[name,ref]=trace_group(*indexes[name],ref,rows)
    return traces


def traced_refs(traces):
    refs=set()
    for (board,_),group in traces.items():
        for pin in group["pins"]:
            for role in ("before","after"):
                for path in pin[role]["paths"]:
                    refs.update((board,n["ref"]) for n in path["nodes"])
    return refs

LABELS={"added":"新增器件端点","removed":"移除器件端点","unverified":"未验证",
        "identity_changed":"身份变化，不能直接比较","members":"同网成员变化",
        "rebound":"同名端点身份变化","rename":"成员不变，仅网名变化","stable":"连接成员未变"}
LIMITS="按同板导出网表追踪。虚线表示最多两级标称电阻的候选路径，未推断方向、器件内部或实际故障。"


def delta_text(row):
    head=f"{row['pin']} 脚　"+LABELS[row["delta"]]
    names=[row[role].get("seed",{}).get("net","—") for role in ("before","after")]
    head+="　"+" → ".join(names)
    for k,title in (("lost","失去"),("gained","新增"),("rebound","身份变化")):
        values=row[k]
        if values:
            head+=f"　{title} "+"、".join(values[:6])+(f" 等 {len(values)} 个" if len(values)>6 else "")
    return head


def boundaries(item):
    result=[]
    if item["status"]=="absent":
        result.append("此版本无对应端点")
    if item["status"]=="not_exported":
        result.append("未在网表导出，连接未验证")
    for s in item["stops"]:
        result.append(f"{s['net']}（{s['count']} 个端点）· {s['reason']}，停止展开")
    if not result and not item["paths"]:
        result.append("未发现其他可展开的同网端点")
    return "。".join(result)


def name_text(node):
    alias=node.get("name")
    return label(node)+(" ("+str(alias)+")" if alias and str(alias)!=node["pin"] else "")


def route_kind(path):
    depth=path["depth"]
    return ("直接同网" if not depth else f"经 {depth} 级电阻")+(" · 跨页" if path["crossPage"] else "")


def connection_text(nodes):
    # No arrow direction. A resistor separates two distinct nets.
    return " ".join(((" ─ "+node["net"]+" ─ " if i%2 else " ┄ ") if i else "")+
                    name_text(node) for i,node in enumerate(nodes))
