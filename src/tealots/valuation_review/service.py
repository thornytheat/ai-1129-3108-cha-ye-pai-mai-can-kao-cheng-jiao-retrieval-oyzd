from collections import defaultdict
import hashlib
import json
from .contracts import ValuationFunnel
from .metrics import aggregate,judgments,measure


def trace(ticket,catalog,candidates,permit,ranked):
    flow=ValuationFunnel(len(catalog.rows),len(candidates.results),len(permit.admitted),len(ranked.ordered),len(catalog.isolated))
    flow.verify()
    if len(permit.rejected)+len(permit.admitted)!=permit.considered:
        raise ValueError('准入判定数不一致')
    recalled_keys={transaction.key for transaction in candidates.results}
    allowed_keys={transaction.key for transaction in permit.admitted}
    blocked_keys={transaction.key for transaction in permit.rejected}
    if recalled_keys!=allowed_keys|blocked_keys or allowed_keys&blocked_keys:
        raise ValueError('业务待选和筛除记录未完成核对')
    shortlisted=[transaction.key for transaction in ranked.ordered]
    catalogued=shortlisted+[transaction.key for transaction in ranked.alternatives]
    if len(catalogued)!=len(set(catalogued)) or set(catalogued)!=allowed_keys:
        raise ValueError('有效记录展示不守恒')
    rows=defaultdict(list)
    for pricing_candidate in permit.rejected:
        rows[pricing_candidate.reasons[0]].append(pricing_candidate.key)
    signature=(catalog.stamp,ticket.as_of.isoformat(),ticket.text,ticket.comparable_profile,ticket.top_k,shortlisted,sorted(rows))
    digest=hashlib.sha256(json.dumps(signature,ensure_ascii=False,sort_keys=True).encode('utf-8')).hexdigest()[:16]
    board=dict(available=flow.available,recalled=flow.recalled,admitted=flow.admitted,shown=flow.shown,isolated=flow.isolated)
    return {'valuation_sheet_id':digest,'status':flow.status,'counts':board,'first_causes':{cause:len(keys) for cause,keys in rows.items()},
            'not_recalled':flow.available-flow.recalled,'not_shown':len(ranked.alternatives),
            'selection_order':shortlisted,'snapshot_stamp':catalog.stamp}


def evaluate_results(archive,forms,k):
    batch=[]
    for form in forms:
        case_id=form['key']
        answer=archive[case_id]
        accepted=[hit['id'] for hit in answer['results']]
        labels=judgments(form['label'],form['judgments'])
        batch.append(measure(accepted,answer['baseline'],labels,k))
    return aggregate(batch)
