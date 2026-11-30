from collections import Counter

from .contracts import ComparableDecision, Eligibility
from .rules import screen, collection_requirements


def assess(request,view,recall):
    by_key={transaction.key:transaction for transaction in view.rows}
    admitted=[]
    rejected=[]
    seen=set()
    for comparable in recall.results:
        if comparable.key in seen:
            raise ValueError(f'重复候选 {comparable.key}')
        entry=by_key.get(comparable.key)
        if entry is None:
            raise ValueError(f'候选未出现在查询时刻快照 {comparable.key}')
        seen.add(entry.key)
        source=entry.business_row()
        evidence=dict(comparable.evidence)
        reasons=tuple(dict.fromkeys(screen(source,request.comparable_profile,evidence)))
        if reasons:
            evidence['review_requirements']=collection_requirements(source,request.comparable_profile,evidence)
        outcome=ComparableDecision(entry.key,entry.title,entry.revision,entry.group,reasons,comparable.relevance,source,evidence)
        if outcome.allowed:
            admitted.append(outcome)
        else:
            rejected.append(outcome)
    return Eligibility(tuple(admitted),tuple(rejected))


def rejection_summary(result):
    tally=Counter(label for comparability in result.rejected for label in comparability.reasons)
    primary=Counter(comparability.reasons[0] for comparability in result.rejected)
    return {'candidate_count':result.considered,'passed_count':len(result.admitted),
            'rejected_count':len(result.rejected),'first_cause':dict(primary.most_common()),
            'all_causes':dict(tally.most_common())}


def compatible_ids(result):
    return tuple(comparability.key for comparability in result.admitted)


REVIEW_DIMENSIONS = {'交易效力': ['成交不在回溯窗', '无真实落槌金额', '关联买方'], '标的可比': ['产区品种或工艺有差异', '等级不可比', '成交规模不可比']}


def review_matrix(batch):
    groups={}
    dimensions={reason:dimension for dimension,reasons in REVIEW_DIMENSIONS.items() for reason in reasons}
    for outcome in batch.rejected:
        if not outcome.reasons:
            continue
        for reason in outcome.reasons:
            category=dimensions.get(reason,'需人工复核')
            record=groups.setdefault(category,{'records':set(),'reasons':set(),'critical':[]})
            record['records'].add(outcome.key)
            record['reasons'].add(reason)
            if reason==outcome.reasons[0]:
                record['critical'].append(outcome.key)
    return [{'domain':name,'candidate_ids':sorted(evidence['records']),'reasons':sorted(evidence['reasons']),
             'primary_count':len(evidence['critical']),
             'related_count':len(evidence['records']),
             'needs_joint_review':len(evidence['reasons'])>1,
             'all_records_blocked':len(evidence['critical'])==len(evidence['records']),
             'first_blocked_ids':sorted(evidence['critical'])} for name,evidence in sorted(groups.items())]
