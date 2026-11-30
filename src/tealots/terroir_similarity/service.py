from collections import Counter
from math import exp,isfinite
from .contracts import TerroirNeighbor, RecallResult
from .matching import lexical, signal

WEIGHTS={'text': 5, 'domain': 5}
CONSTANT=12


def ranked_channel(scores):
    population=Counter(value for value in scores.values() if 0<value and isfinite(value))
    places={}; index=1
    for tier in sorted(population,reverse=True):
        places[tier]=index
        index+=population[tier]
    valid={key:places[value] for key,value in scores.items() if value in places}
    return dict(sorted(valid.items(),key=lambda pair:(pair[1],pair[0])))


def fuse(sources, weights=None, constant=CONSTANT):
    preference=WEIGHTS if weights is None else weights
    spread=max(1,constant)
    mass=sum(preference.values())
    if constant<0 or not isfinite(mass) or mass<=0 or any(factor<0 for factor in preference.values()):
        raise ValueError('融合权重超界')
    scores=Counter(); receipts={}; boards={}
    for lane,ratings in sources.items():
        if preference.get(lane,0)==0:
            continue
        board=ranked_channel(ratings)
        boards[lane]=board
        for key,position in board.items():
            scores[key]+=preference[lane]*exp(-(position-1)/spread)/mass
            receipts.setdefault(key,{})[lane]=position
    return dict(scores),receipts,boards


def retrieve(request,view):
    captured=list(map(lambda pricing_candidate:pricing_candidate.business_row(),view.rows))
    scored=tuple((record['id'],*signal(record,request.comparable_profile,captured)) for record in captured)
    channels={'text':lexical(request,view.rows),'domain':{key:rating for key,rating,_ in scored}}
    focus={key:info for key,_,info in scored}
    rate,stages,lanes=fuse(channels)
    keys=sorted(rate,key=lambda ref:(-rate[ref],ref))
    bundle=tuple(TerroirNeighbor(ref,rate[ref],stages[ref],{lane:channels[lane][ref] for lane in stages[ref]},focus[ref]) for ref in keys)
    return RecallResult(bundle,{lane:tuple(v) for lane,v in lanes.items()},len(captured))
