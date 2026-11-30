from collections import namedtuple

from .valuation_request.service import parse,describe_request
from .hammer_register.service import snapshot,snapshot_receipt
from .terroir_similarity.service import retrieve
from .comparable_gate.service import assess,review_matrix
from .weighted_estimate.service import select,text_baseline,shortlist_tradeoffs
from .valuation_review.service import trace,evaluate_results
from .scenario_issue.service import issue as issue_scenarios,plan as plan_scenarios
from .settings import case_records,scenario_record,source_records


class SearchPipeline(namedtuple('SearchPipeline','request view recall eligibility selection')):
    __slots__=()

    def receipt(self):
        query,view,found,gated,picked=self
        audit=trace(query,view,found,gated,picked)
        rows=picked.as_receipt()
        return dict(rows,audit=audit,rejections=list(map(lambda mark:mark.as_receipt(),gated.rejected)),
                    baseline=text_baseline(gated,found,query.top_k),review_by_dimension=review_matrix(gated),tradeoffs=shortlist_tradeoffs(picked))

    def stage(self,step):
        if step=='request':
            return describe_request(self.request)
        if step=='snapshot':
            return snapshot_receipt(self.view)
        pieces={'recall':self.recall,'eligibility':self.eligibility,'ranking':self.selection}
        return self.receipt() if step=='audit' else pieces[step].as_receipt()


def run_search(payload, records):
    query=parse(payload)
    catalog=snapshot(records,query.as_of)
    candidates=retrieve(query,catalog)
    decisions=assess(query,catalog,candidates)
    return SearchPipeline(query,catalog,candidates,decisions,select(query,decisions))


def replay(examples,catalog,cutoff=5):
    if not 1<=cutoff<=30:
        raise ValueError('评估截位为 1 到 30')
    if len(examples)>60:
        raise ValueError('每次至多核验 60 单')
    outputs={example['key']:run_search(dict(example['request'],top_k=cutoff),catalog).receipt() for example in examples}
    shapes={code:receipt['audit']['counts'] for code,receipt in outputs.items()}
    metric=evaluate_results(outputs,examples,cutoff)
    return dict(metric,cutoff=cutoff,funnel_by_case=shapes)


def sample_case(wanted):
    entries=case_records()
    try:
        return next(record for record in entries if record['key']==wanted)
    except StopIteration:
        raise KeyError(wanted) from None


def sample_run(wanted):
    preset=sample_case(wanted)
    return run_search(preset['request'],source_records())


def scenario_plan(payload,records):
    return plan_scenarios(payload,records)


def scenario_issue(payload,records):
    return issue_scenarios(payload,records)


def sample_scenario():
    return scenario_record()
