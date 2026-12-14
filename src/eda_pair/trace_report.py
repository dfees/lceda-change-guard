"""Static local diagrams; no scripts, embedded projects or external resources."""
from html import escape
from .net_trace import LIMITS, delta_text, boundaries, route_kind, name_text

TRACE_STYLE="""
.trace{margin:18px 0;padding-top:12px;border-top:1px solid #dfe7ef}
.trace summary{cursor:pointer;padding:9px 10px;background:#eff4fa;color:#233f63;font-weight:600}
.trace details{margin:7px 0}.trace ol{padding:0;list-style:none;margin:0}
.trace li{border:1px solid #dee5ee;padding:10px;border-radius:8px;margin:6px 0;break-inside:avoid}
.trace .rel{font-weight:bold;font-size:13px;color:#0d6478}.trace .via{color:#855200}
.trace .node{display:inline-block;background:#e8f0ff;color:#204d8e;margin:3px 0;padding:2px 6px;border-radius:5px;font-weight:600}
.trace .edge{display:inline-block;color:#205d5b;padding:0 6px}
.trace .bridge{display:inline-block;color:#855200;padding:0 6px}
.trace .col{padding:8px 0}.trace small{display:block;color:#546984}
"""


def diagram(path):
    out=[]
    for i,n in enumerate(path["nodes"]):
        if i%2:
            out.append('<span class="edge">─ '+escape(n["net"])+' ─</span>')
        elif i:
            out.append('<span class="bridge">┄</span>')
        out.append('<span class="node">'+escape(name_text(n))+'</span>')
    return "".join(out)


def block(trace):
    out=['<div class="trace"><h3>网络追踪</h3><small>'+LIMITS+'</small>']
    if not trace or trace["status"]!="scoped":
        note="此项没有实际改值或变更端点，不扩展路径。" if trace and trace["status"]=="no_seed" else "缺少定位依据，未验证。"
        return "".join(out)+f'<p>{note}</p></div>'
    for pin in trace["pins"]:
        out.append('<details open><summary>'+escape(delta_text(pin))+'</summary><div class="twins">')
        for k,title in (("before","改前"),("after","改后")):
            item=pin[k]
            out.append('<div class="col"><b>'+title+'</b>')
            note=boundaries(item)
            if note:
                out.append('<small>'+escape(note)+'</small>')
            out.append('<ol>')
            for path in item["paths"][:16]:
                cls="via" if path["depth"] else "rel"
                pages=list(dict.fromkeys(n['page'] for n in path['nodes']))
                out.append('<li><div class="'+cls+'">'+route_kind(path)+'</div>'+diagram(path)+
                           '<small>图页　'+escape(" / ".join(pages))+'</small></li>')
            out.append('</ol>')
            if len(item["paths"])>16:
                out.append('<small>仅列前 16 条路径，其余见桌面。</small>')
            out.append('</div>')
        out.append('</div></details>')
    if trace["omitted"]:
        out.append('<small>达到追踪引脚上限，部分端点未展开。</small>')
    return "".join(out)+'</div>'
