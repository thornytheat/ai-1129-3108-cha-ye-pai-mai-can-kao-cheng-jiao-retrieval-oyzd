from collections import defaultdict
from dataclasses import asdict
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
import hashlib
import json
import math

from .contracts import Isolation, HammerLot, AuctionSnapshot

SCHEMA = {'region': 'text',
 'cultivar': 'text',
 'process': 'text',
 'grade': 'int',
 'grams': 'int',
 'age': 'int',
 'hammer': 'int',
 'sold': 'bool',
 'affiliated': 'bool'}


def utc(value):
    if not isinstance(value,str):
        raise ValueError('记录缺少带时区时间')
    when=datetime.fromisoformat(value.replace('Z','+00:00'))
    if when.utcoffset() is None:
        raise ValueError('记录时间无时区')
    return when


def canonical(data):
    return json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)


def scalar_checks():
    return {'bool':lambda element:element in (True,False) and type(element) is bool,
            'text':lambda element:isinstance(element,str) and bool(element.strip()) and len(element)<=640,
            'int':lambda element:type(element) is int and 0<=element<=1_000_000_000,
            'number':lambda element:type(element) in (int,float) and 0<=element<=1_000_000_000 and math.isfinite(element)}


def compile_guard(spec):
    if isinstance(spec,str):
        return scalar_checks()[spec]
    if isinstance(spec,list):
        child=compile_guard(spec[0])
        return lambda data:isinstance(data,list) and len(data)<=48 and all(map(child,data))
    cell_checks=tuple(map(compile_guard,spec))
    def match_row(data):
        return isinstance(data,list) and len(data)==len(cell_checks) and all(check(value) for check,value in zip(cell_checks,data))
    return match_row


FACT_CHECKS={field:compile_guard(spec) for field,spec in SCHEMA.items()}


def matches(value,spec):
    return compile_guard(spec)(value)


def record(key,entry,declared,start,until):
    values=entry.get('facts')
    if not isinstance(values,dict):
        raise ValueError('业务字段缺失或类型异常')
    details={code:values.get(code) for code in FACT_CHECKS}
    if any(not test(details[code]) for code,test in FACT_CHECKS.items()):
        raise ValueError('业务字段缺失或类型异常')
    faults=verify_facts(details)
    if faults:
        raise ValueError('、'.join(faults))
    primary=(entry.get('title'),entry.get('index_text'),entry.get('group'))
    if not all(map(scalar_checks()['text'],primary)):
        raise ValueError('缺少可检索的业务描述')
    return HammerLot(key,entry['revision'],declared,start,until,entry['status'],*primary,details)





def active_interval(event,when):
    announced=utc(event['published_at'])
    if announced>when:
        return None
    start=utc(event['effective_from'])
    end=utc(event['effective_to']) if event.get('effective_to') is not None else None
    if end and end<=start:
        raise ValueError('生效区间倒置')
    rev=event.get('revision')
    if type(rev) is not int or rev<=0 or event.get('status') not in {'live','retired'}:
        raise ValueError('修订或状态无效')
    return (rev,announced,start,end) if start<=when and not (end and when>=end) else None


def materialize(events, when):
    history={}
    disputed=set()
    for raw in events:
        identity=raw.get('id') if isinstance(raw,dict) else None
        if not matches(identity,'text'):
            disputed.add(('未标识记录','标识缺失'))
            continue
        try:
            window=active_interval(raw,when)
            if not window:
                continue
            signature=canonical(raw)
            if identity not in history or history[identity][0][:2]<window[:2]:
                history[identity]=(window,{signature:raw})
            elif history[identity][0][:2]==window[:2]:
                history[identity][1][signature]=raw
        except (KeyError,TypeError,ValueError) as problem:
            disputed.add((identity,str(problem)))
    live=[]
    for identity,(calendar,versions) in sorted(history.items()):
        if len(versions)!=1:
            disputed.add((identity,'同一修订存在冲突'))
            continue
        signed,entered,starts,ends=calendar
        accepted=next(iter(versions.values()))
        if accepted['status']=='retired':
            disputed.add((identity,'已下架'))
            continue
        try:
            live.append(record(identity,accepted,entered,starts,ends))
        except ValueError as issue:
            disputed.add((identity,str(issue)))
    table=[(line.key,line.revision,line.title,line.group,line.index_text,line.facts) for line in live]
    stamp=hashlib.sha256(canonical(table).encode('utf-8')).hexdigest()
    return AuctionSnapshot(tuple(live),tuple(Isolation(*problem) for problem in sorted(disputed)),stamp)


def verify_facts(transaction):
    checks=[(transaction['grams']>0,'净重量无效'),
            (1<=transaction['grade']<=9,'登记等级无效'),
            (not transaction['sold'] or transaction['hammer']>0,'成交行缺落槌价')]
    return [label for allowed,label in checks if not allowed]
