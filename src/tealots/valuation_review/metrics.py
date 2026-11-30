from itertools import islice
from math import log2
from statistics import mean
from .contracts import Judgment


def judgments(label, annotated):
    if isinstance(annotated,dict) and all(type(mark)==int and 0<=mark<=3 for mark in annotated.values()):
        return Judgment(annotated.copy(),label)
    raise ValueError('预期人工标签 0–3')


def measures_at(ids,truth,limit):
    grades=truth.graded
    cutoff=list(islice(dict.fromkeys(ids),limit))
    judgment=[grades.get(code,0) for code in cutoff]
    gain=sum((2**point-1)/log2(offset) for offset,point in enumerate(judgment,2))
    correct=sum(grade>0 for grade in judgment)
    return gain,correct,len(cutoff),len(set(cutoff)-grades.keys())


def measure(ranks,control,truth,k):
    if k<1:
        raise ValueError('排名截位无效')
    if not truth.positives:
        return dict(case=truth.label,status='无正例',nDCG=None,baseline_nDCG=None,recall=None,
                    precision=None,unjudged=min(k,len(set(ranks))))
    ideal_rank=sorted(truth.graded,key=lambda pricing_candidate:(-truth.graded[pricing_candidate],pricing_candidate))
    ideal=measures_at(ideal_rank,truth,k)[0]
    gain,hits,shown,unjudged=measures_at(ranks,truth,k)
    baseline=measures_at(control,truth,k)[0]
    return dict(case=truth.label,status='已评估',nDCG=gain/ideal,baseline_nDCG=baseline/ideal,
                recall=hits/len(truth.positives),precision=hits/max(1,shown),unjudged=unjudged)


def aggregate(cases):
    judges=[transaction for transaction in cases if transaction['status']!='无正例']
    labels=('nDCG','baseline_nDCG','recall','precision')
    values=list(zip(*(tuple(transaction[key] for key in labels) for transaction in judges))) if judges else [[] for _ in labels]
    return {'cases':len(cases),'judged':len(judges),'empty_truth':len(cases)-len(judges),
            'averages':{label:mean(numbers) if numbers else None for label,numbers in zip(labels,values)},'per_case':cases}
