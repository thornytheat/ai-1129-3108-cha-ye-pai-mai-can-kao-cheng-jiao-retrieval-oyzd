from ..valuation_request.service import tokenize
from collections import Counter
from math import exp
from math import log1p
from statistics import fmean


def lexical(request, records):
    terms=request.distinct_terms
    if not terms or not records:
        return {}
    bags={transaction.key:Counter(word.term for word in tokenize(transaction.index_text)) for transaction in records}
    titles={transaction.key:Counter(word.term for word in tokenize(transaction.title)) for transaction in records}
    mean=fmean(sum(vector.values()) for vector in bags.values()) or 1
    frequencies=Counter(word for vector in bags.values() for word in vector.keys()&terms)
    total=len(bags)
    scores={}
    for key,vector in bags.items():
        length_penalty=1.1*(.28+.72*sum(vector.values())/mean)
        contribution=0.0
        for word in sorted(terms):
            n=frequencies[word]
            presence=vector[word]+.6*titles[key][word]
            if not presence:
                continue
            idf=log1p((total-n+.5)/(n+.5))
            contribution+=idf*(2.1*presence)/(presence+length_penalty)
        if contribution>0:
            scores[key]=contribution
    return scores


def compare(transaction,request):
    volume_gap=abs(log1p(transaction['grams'])-log1p(request['grams']))
    grade_gap=abs(transaction['grade']-request['grade'])
    name_hits=sum(transaction[axis]==request[axis] for axis in ('region','cultivar','process'))
    return name_hits,grade_gap,volume_gap


def signal(transaction,request,world):
    material,grade_gap,volume_gap=compare(transaction,request)
    match=(material/3)*exp(-.55*grade_gap-.75*volume_gap)
    return match,{'material_matches':material,'grade_gap':grade_gap,'relative_size_gap':volume_gap,'lot_similarity':match}
