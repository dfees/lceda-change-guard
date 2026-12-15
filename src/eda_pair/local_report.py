"""Self-contained local HTML report. All user-derived text is escaped."""
from html import escape
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import json
from .native import c, require
from .environment import ROOT
from .module_risk import NOTE
from .fault_review import section
from .trace_report import TRACE_STYLE, block
from .dossier import placement, map_points, pin_text
from .locator import lookup

DECISION={"blocked":"拦截","allowed":"许可通过","not_verified":"未验证"}
STYLE="""
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#192e49;font:15px/1.65 'Microsoft YaHei UI',sans-serif;overflow-wrap:anywhere}
main{max-width:1080px;padding:24px;margin:auto}header,section,article{border:1px solid #dce5ef;border-radius:14px;padding:22px;margin-bottom:16px;background:white}
header{background:#152c4b;color:#fff}h1,h2,h3,p{margin:0 0 8px}h1{font-size:27px}h2{font-size:20px}h3{font-size:16px}
strong{color:#2358b1}.bad{color:#aa312f}.muted{color:#506481}small{font-size:13px}header small{color:#c3d6f1}
.twins{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}figure{padding:10px;background:#f6f9fc;margin:8px 0;border-radius:8px}
svg{display:block;width:100%;background:#fff;margin:6px 0}figcaption{font-size:13px;color:#465b76}
aside{padding:12px 16px;background:#eff5ff;border-left:3px solid #346dc4;margin:12px 0}
table{width:100%;border-collapse:collapse;text-align:left}td,th{border-bottom:1px solid #dee5ee;padding:7px;vertical-align:top}
@media(max-width:670px){.twins{grid-template-columns:1fr}main{padding:9px}header,article,section{padding:14px}}
@media print{body{background:white}main{padding:0}figure,aside,tr{break-inside:avoid}h2,h3{break-after:avoid}header{color:#192e49;background:white}header small{color:#506481}}
"""
def e(value):
    return escape(str(value) if value is not None else "—",quote=True)


def svg(body):
    return '<svg viewBox="0 0 440 185" role="img">'+body+'</svg>'


def pcb_svg(points,p,red):
    dots,(x,y)=map_points(points,p,440,185,16)
    color="#b53139" if red else "#2358b1"
    return svg(''.join(f'<circle cx="{a}" cy="{b}" r="2" fill="#8095ae"/>' for a,b in dots)+
               f'<circle cx="{x}" cy="{y}" r="9" stroke="{color}" stroke-width="2.5" fill="none"/>'
               f'<circle cx="{x}" cy="{y}" r="3" fill="{color}"/>')


def sch_svg(bundle,g,role):
    if not bundle["sheets"]:
        return "图页证据不足"
    row=dict(board=g["board"],ref=g["ref"],field="value")
    found=lookup(bundle["sheets"],row,role)
    if not found:
        return "此侧未找到唯一原理图位置"
    sheet,(x,y)=found
    out=[]
    def convert(p):
        return round(220+2*(p[0]-x),2),round(92-2*(p[1]-y),2)
    def draw(seq,color):
        pts=[convert(p) for p in seq]
        if len(pts)<2 or max(a for a,b in pts)<0 or min(a for a,b in pts)>440 or max(b for a,b in pts)<0 or min(b for a,b in pts)>185:
            return
        coords=" ".join(f"{a},{b}" for a,b in pts)
        out.append(f'<polyline points="{coords}" stroke="{color}" stroke-width="1.5" fill="none"/>')
    for line in sheet["wires"]:
        draw(line,"#3e967f")
    selected="#b53139" if g["outside"] else "#2358b1"
    for ref,part in sheet["parts"].items():
        color=selected if ref==g["ref"] else "#647f9b"
        for seq in part["strokes"]:
            draw(seq,color)
        for center,radius in part["circles"]:
            a,b=convert(center)
            if -20<a<460 and -20<b<205:
                out.append(f'<circle cx="{a}" cy="{b}" r="{radius*2}" stroke="{color}" fill="none"/>')
        for pin in part["pins"].values():
            a,b=convert(pin["point"])
            if 0<a<440 and 0<b<185:
                out.append(f'<circle cx="{a}" cy="{b}" r="2" fill="{color}"/>')
    out.append(f'<circle cx="220" cy="92" r="18" stroke="{selected}" stroke-width="2.5" fill="none"/>')
    return svg("".join(out))+"<figcaption>"+e(sheet["name"])+" · 原理图简图，圆圈为器件锚点</figcaption>"


def figure(bundle,g,role):
    points,mark=placement(bundle,g,role)
    side="改前" if role=="before" else "改后"
    body=f"<div><h3>{side}</h3><figure>{sch_svg(bundle,g,role)}</figure>"
    if mark["status"]!="located":
        return body+"<figure>PCB 未定位 · "+e(mark["reason"])+"</figure></div>"
    body+="<figure>"+pcb_svg(points,mark["point"],g["outside"])
    x,y=mark["point"]
    body+=f"<figcaption>PCB 器件分布 · 原始坐标 ({x:g}, {y:g}) · 俯视投影</figcaption></figure>"
    body+="<small>脚号　原理图网名 / PCB 焊盘网名</small>"
    for p in mark["pins"]:
        cls="bad" if p["status"]=="different_label" else "muted"
        body+=f'<div class="{cls}">'+e(pin_text(p))+'</div>'
    if mark["padStatus"]=="not_verified":
        body+="<div>焊盘网名未核全</div>"
    return body+"</div>"


def risk_table(items):
    lines=['<section><h2>排查顺序与功能模块</h2><p>'+e(NOTE)+'</p>',
           '<table><tr><th>排查顺序</th><th>板卡与位号</th><th>候选模块</th><th>建议先查</th></tr>']
    for i,r in enumerate(items):
        title=(r["level"]+" " if r["level"]!="NA" else "")+r["priority"]
        cls="bad" if r["level"]=="P1" else "muted"
        lines.append(f'<tr><td class="{cls}"><b>{e(title)}</b></td><td><a href="#obj-{i}">'+
                     e(r["board"])+' / '+e(r["ref"])+'</a></td><td>'+e(r["module"])+'</td><td>'+e(r["action"])+'</td></tr>')
    return "".join(lines)+"</table></section>"


def render(bundle,stamp):
    r=bundle["report"]
    rule=r["permission"]
    drc=[]
    for checks in r["drc"]:
        n=sum(x["status"]=="violation" for x in checks)
        drc.append(f"{n}/{len(checks)} 页有违规" if checks else "未验证")
    top='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    top+='<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
    top+='<title>Change Guard · 本机复核</title><style>'+STYLE+TRACE_STYLE+'</style><body><main>'
    out=[top,'<header><small>CHANGE GUARD　/　原理图审查　/　仅限本机</small>',
         f'<h1>{DECISION[r["decision"]]}　·　{e(rule["ref"])}　{e(rule["before"])} → {e(rule["after"])}</h1>',
         f'<p>许可板卡　{e(rule.get("board") or "单一匹配板")}　｜　{e(r["reason"])}</p>',
         f'<small>历史取证复核　{e(r["run"])}　·　报告生成 {e(stamp)}　·　工程未写回</small></header>',
         '<section><h2>审查范围</h2><p>原理图原生 DRC　改前 '+drc[0]+'　·　改后 '+drc[1]+'</p>',
         '<p>复核时未重跑 DRC。以下 PCB 仅供位置与焊盘网名对照，不判定布线、铜皮导通或整板合格。电路提示基于标称值与网表，未经仿真或实测。</p></section>']
    if "requirements" in bundle:
        from .requirements import describe
        from .workspace import repairs
        data=bundle["requirements"]
        out[1]=out[1].replace("原理图审查","综合复核")
        out[2]=out[2].replace("<h1>","<h1>原单项许可 · ")
        out.append("<section><h2>多项需求验收</h2>")
        out.extend("<p>"+e(line)+"</p>" for line in describe(data))
        out.append("<small>预览指纹 "+e(data["token"])+"</small></section>")
        out.append("<section><h2>原单项许可 · 人工修复建议</h2>")
        tips=repairs(r)
        if not tips:
            out.append("<p>没有原单项越界字段建议。请另核对多项要求与 DRC。</p>")
        for row,tip in tips:
            loc=" / ".join([row["board"],row["ref"],str(row.get("pin") or ""),row["field"]])
            out.append("<p>"+e(loc)+"　"+e(tip)+"</p>")
        out.append("</section>")
    if bundle.get("pcbComparison"):
        from .pcb_review import describe
        lines=describe(bundle["pcbComparison"])
        out.append("<section><h2>"+e(lines[0])+"</h2>"+"".join("<p>"+e(v)+"</p>" for v in lines[1:])+"</section>")
    risks=bundle.get("risks",[])
    if risks:
        out.append(risk_table(risks))
    if bundle["effects"]:
        out.append("<section><h2>需要复核的电路影响</h2>")
        for n in bundle["effects"]:
            out.append("<aside><b>"+e(n["board"])+"　·　"+e("、".join(n["refs"]))+"</b><p>观察　"+e(n["fact"])+
                       "</p><p>推断　"+e(n["interpretation"])+"</p><strong>建议　"+e(n["check"])+"</strong></aside>")
        out.append("</section>")
    for i,g in enumerate(bundle["objects"]):
        title='<span class="bad">存在越界</span>' if g["outside"] else "已观测"
        out.append(f'<article id="obj-{i}"><h2>{e(g["board"])}　/　{e(g["ref"])}　·　{title}</h2>')
        if risks:
            v=risks[i]
            require((v["board"],v["ref"])==(g["board"],g["ref"]),"模块对象不一致。")
            out.append("<aside><b>"+e(v["priority"])+"　·　"+e(v["module"])+"</b><p>"+e("".join(v["reasons"]))+"</p>")
            if v["basis"]:
                out.append("<p>推断依据　"+e("、".join(v["basis"]))+"</p>")
            out.extend("<div>· "+e(f)+"</div>" for f in v["facts"])
            out.append("<strong>先查　"+e(v["action"])+"</strong></aside>")
        for hint in g["hints"]:
            out.append("<p>"+e(hint)+"</p>")
        if bundle.get("impacts"):
            out.append(section(bundle["impacts"][i]))
        out.append(block(bundle.get("traces",{}).get((g["board"],g["ref"]))))
        out.append('<div class="twins">'+''.join(figure(bundle,g,role) for role in ("before","after"))+'</div>')
        out.append('<table><tr><th>关键差异</th><th>改前</th><th>改后</th></tr>')
        shown=0
        for i in g["rows"]:
            row=r["changes"][i]
            if row["field"] not in ("value","网络","Supplier Part","Comment","designator","Footprint","Manufacturer Part") and not row["field"].startswith("目标未达"):
                continue
            if row["before"] in ("",None) and row["after"] in ("",None):
                continue
            key=row["field"] if not row.get("pin") else str(row["pin"])+" 脚网络"
            shown+=1
            out.append("<tr>"+"".join("<td>"+e(x)+"</td>" for x in (key,row["before"],row["after"]))+"</tr>")
        out.append(f'</table><small>列出 {shown} / {len(g["rows"])} 条字段差异。完整明细见本地桌面记录。</small></article>')
    out.append('<small>仅供本地复核，含工程标识和图形。记录指纹 '+e(bundle["sourceHash"])+'</small></main></body></html>')
    return "".join(out)


def export(bundle):
    folder=ROOT/"reports"
    folder.mkdir(exist_ok=True)
    c.refuse_link(folder)
    require(folder.resolve()==folder,"报告目录不安全。")
    tag=bundle["report"]["run"]
    require(len(tag)==12 and all(i in "0123456789abcdef" for i in tag),"记录号异常。")
    stamp=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    text=render(bundle,stamp)
    file=folder/f"review-{tag}-{uuid4().hex[:8]}.html"
    with file.open("x",encoding="utf-8",newline="\n") as out:
        out.write(text)
    return dict(name=file.name,sha256=c.sha256(file),generated=stamp)
