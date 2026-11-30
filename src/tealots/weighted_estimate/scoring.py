from math import exp


def utility(transaction,request,context):
    weight=context['lot_similarity']*exp(-transaction['age']/max(1,request['lookback']))
    adjusted=transaction['hammer']*1000/max(1,transaction['grams'])/(1.12**(request['grade']-transaction['grade']))
    return weight,{'grade_adjusted_per_kg':round(adjusted,2),'comparable_weight':weight}


def postprocess(ranked, request):
    prices=sorted((v.evidence['grade_adjusted_per_kg'],v.evidence['comparable_weight']) for v in ranked)
    total=sum(weight for _,weight in prices)
    def quantile(target):
        weighted=0.0
        for price,confidence in prices:
            weighted+=confidence
            if weighted>=total*target:
                return price
        return None
    low,median,high=(quantile(level) for level in (.25,.5,.75))
    scale=request['grams']/1000
    return {'comparables':len(prices),'estimate_per_kg':median,'middle_half_per_kg':[low,high],
            'lot_estimate_yuan':round(median*scale,2) if median is not None else None,
            'needs_additional_trade_evidence':len(prices)<3}
