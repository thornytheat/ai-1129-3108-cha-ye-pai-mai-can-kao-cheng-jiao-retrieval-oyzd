from collections import defaultdict,Counter
from dataclasses import replace
from heapq import heapify,heappop,heappush
from math import isfinite
from .contracts import ComparisonLot,Selection
from .scoring import utility,postprocess

BUSINESS_MIX=0.83
REPEAT_COST=0.045


def queues(rules,context):
    streams=defaultdict(list)
    for comparability in rules.admitted:
        benefit,deductions=utility(comparability.business_row,context,comparability.evidence)
        if not isfinite(benefit) or not 0<=benefit<=1+1e-10:
            raise ValueError('业务得分无效')
        prop=comparability.relevance
        score=BUSINESS_MIX*benefit+(1-BUSINESS_MIX)*prop
        option=ComparisonLot(comparability.key,comparability.title,comparability.group,comparability.revision,score,prop,benefit,dict(comparability.evidence,**deductions))
        streams[comparability.group].append(option)
    return {name:iter(sorted(options,key=lambda x:(-x.score,-x.utility,x.key))) for name,options in streams.items()}


def select(request,business):
    by_group=queues(business,request.comparable_profile)
    recent=Counter()
    def entry(option):
        discount=(1-REPEAT_COST)**recent[option.group]
        return (-option.score*discount,-option.utility,option.key,option)
    next_in_group=[entry(next(values)) for values in by_group.values()]
    heapify(next_in_group)
    recommendations=[]
    while next_in_group:
        value,_,ref,choice=heappop(next_in_group)
        annotations={**choice.evidence,'same_source_before':recent[choice.group]}
        recommendations.append(replace(choice,score=-value,evidence=annotations))
        recent[choice.group]+=1
        next_choice=next(by_group[choice.group],None)
        if next_choice:
            heappush(next_in_group,entry(next_choice))
    cut=request.top_k
    lineup=tuple(recommendations[:cut])
    return Selection(lineup,tuple(recommendations[cut:]),postprocess(lineup,request.comparable_profile))


def text_baseline(guard,signals,limit):
    allow={entry.key for entry in guard.admitted}
    baseline=[]
    for comparable in signals.channels.get('text',()):
        if comparable in allow:
            baseline.append(comparable)
        if len(baseline)>=limit:
            break
    return baseline

TRADEOFF_FIELDS = (('grade_adjusted_per_kg', 'adjusted_price_per_kg'),
 ('comparable_weight', 'comparable_strength'))


def shortlist_tradeoffs(selection):
    cards=[]
    offering=selection.ordered
    for idea in offering:
        entry={'candidate':idea.key,'group':idea.group}
        for key, label in TRADEOFF_FIELDS:
            entry[label]=idea.evidence[key]
        entry['rank_score']=round(idea.score,6)
        entry['business_weight']=round(idea.utility,6)
        cards.append(entry)
    if not offering:
        return {'leading':None,'score_margin':None,'review_options':[]}
    lead,*remaining=offering
    margin=max(0,lead.score-remaining[0].score) if remaining else None
    return {'leading':lead.key,'score_margin':round(margin,6) if margin is not None else None,
            'review_options':cards,'fallback_sources':sorted({pricing_candidate.group for pricing_candidate in remaining if pricing_candidate.group!=lead.group})}
