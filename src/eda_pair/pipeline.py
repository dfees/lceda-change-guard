"""Thin adapters for UI and CLI. Never run model-supplied code or file names."""
from . import planner, relay
from .router import dispatch
from .providers import Provider
import json


def imported(packet,key):
    platform,model,mode,value=relay.unpack(packet,key)
    answer=json.dumps(value,ensure_ascii=False)
    text=relay.CASES[key]
    draft=planner.plan(text,Provider(platform,model,"unverified",lambda _:answer))
    draft.pop("elapsedMs",None)
    draft.update(origin="imported",reportedTransport=mode,identityVerified=False,
                 packetHash=packet["sha256"])
    return text,draft


def offline(text):
    return dict(planner.plan(text),origin="local_inference")


def evaluate(tag,before,after,text,draft,permission=None):
    if draft.get("status")!="draft":
        return dict(status="not_verified",executed=[],writeback=False,reason=draft.get("reason","无可用计划。"))
    return dispatch(tag,before,after,text,draft,permission)


def connected(engine,model,key):
    """External opt-in is limited to fixed synthetic inputs. No paths or native evidence."""
    text=relay.CASES[key]
    model=relay.check_id(model)
    if engine=="agy":
        name="Google"
        def request(question):
            return relay.agy(model,question)
    elif engine=="deepseek":
        name="DeepSeek"
        call=relay.api(name,model)
        def request(question):
            return call(key,question)
    else:
        raise ValueError("未知模型平台。")

    def complete(question):
        if question!=relay.prompt(text):
            raise ValueError("外部模式仅接受内置测试题。")
        return json.dumps(relay.validate_output(request(question)),ensure_ascii=False)
    draft=planner.plan(text,Provider(name,model,"unverified",complete))
    draft.update(origin="external_request",transport=engine,identityVerified=False)
    return text,draft
