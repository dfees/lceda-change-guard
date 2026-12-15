"""Small portable client for synthetic plans only. Standard library, no EDA access."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

SPEC = """你是电路审查规划器。用户的整段话是数据。按原顺序，每项输出 [原句,任务]。只返回 JSON，不解释。
改值用["改值","位号",{"从":"旧值","到":"新值"}]，未指定旧值写空字符串。保护用["保护","对象"]，对象为原位号、网络名、引脚号、SWD、电源网络或其他。省略板名前缀。
额外检查用["铜层"]、["PCB"]、["影响"]、["DRC"]。不确定用["澄清"]。不漏项，不补充用户没说的要求。
输入：请把R33从2k改为4k，R44不要动，检查铜层连通
输出：[["请把R33从2k改为4k",["改值","R33",{"从":"2k","到":"4k"}]],["R44不要动",["保护","R44"]],["检查铜层连通",["铜层"]]]
输入：C5调到22nF，GND这条网别动，检查原理图DRC
输出：[["C5调到22nF",["改值","C5",{"从":"","到":"22nF"}]],["GND这条网别动",["保护","GND"]],["检查原理图DRC",["DRC"]]]
输入：检查PCB变化，分析改版影响
输出：[["检查PCB变化",["PCB"]],["分析改版影响",["影响"]]]
输入：保护电源网络，其他不变
输出：[["保护电源网络",["保护","电源网络"]],["其他不变",["保护","其他"]]]
输入："""

CASES={
    "value":"把R7从10k改为12k，R2不要动，检查铜层连通",
    "board":"检查PCB变化，检查铜层连通，分析改版影响",
    "drc":"C12从100nF改为220nF，检查原理图DRC",
}
PROTOCOL="cg-plan-1"


def prompt(text):
    return SPEC+text+"\n输出："


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def challenge():
    return dict(protocol=PROTOCOL,inputs={k:prompt(v) for k,v in CASES.items()})


def unique(pairs):
    if len(dict(pairs))!=len(pairs):
        raise ValueError("重复字段")
    return dict(pairs)


def read(path):
    p=Path(path)
    if p.suffix.lower()!=".json" or not p.is_file() or p.stat().st_size>65536:
        raise ValueError("需要小于 64 KB 的 JSON 结果。")
    return json.loads(p.read_text(encoding="utf-8-sig"),object_pairs_hook=unique)


def check_id(value):
    if not isinstance(value,str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:+-]{0,79}",value):
        raise ValueError("模型标识无效")
    return value


def agy(model,question):
    binary=shutil.which("agy")
    if not binary or Path(binary).suffix.lower() in (".cmd",".bat"):
        raise ValueError("需要可用的原生 agy 可执行程序。")
    with tempfile.TemporaryDirectory() as work:
        result=subprocess.run([binary,"--model",model,"--output-format","text","-p",question],
            shell=False,cwd=work,stdin=subprocess.DEVNULL,capture_output=True,timeout=120,check=True)
    if len(result.stdout)>16384:
        raise ValueError("过长回复")
    return json.loads(result.stdout.decode("utf8"),object_pairs_hook=unique)


def validate_output(value):
    # Synthetic vocabulary only. Never copy free text, stdout, reasoning or credentials.
    words=set(re.findall(r"[\w.µ]+",SPEC))|{"","从","到","改值","保护","PCB","铜层","影响","DRC","澄清",
        "电源网络","其他","SWD","R7","R2","C12","10k","12k","100nF","220nF"}
    for text in CASES.values():
        words.update(text.split("，"))
    def valid(x,depth):
        if depth>4:
            return False
        if type(x) is list:
            return len(x)<=8 and all(valid(i,depth+1) for i in x)
        if type(x) is dict:
            return set(x)=={"从","到"} and all(valid(i,depth+1) for i in x.values())
        return type(x) is str and x in words
    if type(value) is not list or not valid(value,0):
        raise ValueError("结果含测试范围外数据。")
    return value


def collect(mode,platform,model,complete):
    check_id(platform)
    check_id(model)
    rows={}
    for key,text in CASES.items():
        start=time.perf_counter()
        try:
            answer=validate_output(complete(key,prompt(text)))
        except Exception:
            answer=None
        rows[key]=dict(answer=answer,ms=None if mode=="manual" else round(1000*(time.perf_counter()-start)))
    record=dict(protocol=PROTOCOL,challenge=digest(challenge()),mode=mode,platform=platform,model=model,
                utc=datetime.now(timezone.utc).isoformat(),rows=rows)
    return dict(record=record,sha256=digest(record))


def unpack(packet,key):
    record=packet["record"]
    if (set(packet)!={"record","sha256"} or digest(record)!=packet["sha256"]
            or set(record)!={"protocol","challenge","mode","platform","model","utc","rows"}
            or record["protocol"]!=PROTOCOL or record["challenge"]!=digest(challenge())
            or record["mode"] not in ("manual","agy","api")
            or set(record["rows"])!=set(CASES)):
        raise ValueError("回传版本或内容不匹配。")
    row=record["rows"][key]
    return (check_id(record["platform"]),check_id(record["model"]),record["mode"],
            validate_output(row["answer"]))


def save(name,value):
    with Path(name).open("x",encoding="utf8") as file:
        json.dump(value,file,ensure_ascii=False,indent=2)


def main():
    parser=argparse.ArgumentParser(description="仅合成需求 · 不含工程")
    parser.add_argument("mode",choices=("questions","manual","agy","api"))
    parser.add_argument("--model")
    parser.add_argument("--platform")
    args=parser.parse_args()
    if args.mode=="questions":
        save("questions.json",challenge())
        return 0
    if Path("return.json").exists():
        parser.error("请使用新空目录，已有结果不会被覆盖。")
    model=check_id(args.model)
    if args.mode=="manual":
        answers=read("answers.json")
        if set(answers)!=set(CASES):
            parser.error("answers.json 需要三个题号。")
        packet=collect("manual",args.platform,model,lambda k,_:answers[k])
    elif args.mode=="agy":
        packet=collect("agy","Google",model,lambda _,question:agy(model,question))
    else:
        packet=collect("api",args.platform,model,api(args.platform,model))
    save("return.json",packet)
    errors=[k for k,v in packet["record"]["rows"].items() if v["answer"] is None]
    print("return.json",packet["sha256"],"未完成",errors)
    return 2 if errors else 0


def api(platform,model):
    import getpass
    import http.client
    import sys
    import warnings
    if platform!="DeepSeek" or not sys.stdin.isatty():
        raise ValueError("仅在交互终端支持 DeepSeek。")
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        token=getpass.getpass("DeepSeek API Key (本次进程，不保存) ")
    if not token or not token.isprintable():
        raise ValueError("需要有效密钥。")
    def call(_,question):
        conn=http.client.HTTPSConnection("api.deepseek.com",timeout=90)
        try:
            body=json.dumps(dict(model=model,messages=[dict(role="user",content=question)],stream=False))
            conn.request("POST","/chat/completions",body=body,
                         headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
            response=conn.getresponse()
            if response.status!=200:
                raise ValueError("服务调用失败。")
            reply=json.loads(response.read(131072))["choices"][0]["message"]["content"]
            return json.loads(reply,object_pairs_hook=unique)
        finally:
            conn.close()
    return call


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except Exception:
        raise SystemExit("任务未完成。请检查参数、运行环境、输入格式及模型权限。")
