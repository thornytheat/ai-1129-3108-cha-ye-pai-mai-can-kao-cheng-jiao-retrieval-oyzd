"""多套申请条件的分别检索与可签参考成交。

对应业务口径：

* 申请单给出的每一套等级／批量／回溯窗都按原样检索，绝不把字段拼成新的组合；
* 每套条件独立召回、独立判准入、独立截位，不混排，以免截位排序失真；
* 只有在一套「还说得通」的条件下都过准入、且都排进截位的成交才可签；
* 只核实一项：系统在仍有歧义的字段里挑一项发问，挑法是使「最不利答复」下可签数最大；
* 答复后只在与答复相符的剩余解释里签发；答复对不上任何一套就退回；
* 场景去重与定序、问项并列取舍都按固定次序，输入换序重跑得到同一签发结果和问项。
"""
from dataclasses import dataclass
from typing import Any

from ..comparable_gate.service import assess
from ..hammer_register.service import snapshot
from ..terroir_similarity.service import retrieve
from ..valuation_request.contracts import RequestError
from ..valuation_request.service import parse
from ..valuation_review.service import trace
from ..weighted_estimate.service import select
from .contracts import ScenarioApplication, ScenarioExecution, ScenarioIssueError, ScenarioSpec

SCENARIO_FIELDS = ('grade', 'grams', 'lookback')
CRITERIA_FIELDS = ('region', 'cultivar', 'process', 'grade', 'grams', 'lookback')
MAX_SCENARIOS = 30
FIELD_TITLES = {'grade': '等级', 'grams': '批量克数', 'lookback': '回看天数'}


def _invalid(fields: dict[str, str]):
    return ScenarioIssueError('APPLICATION_INVALID', fields)


def _identity(criteria):
    return tuple((type(criteria[name]).__name__, criteria[name]) for name in CRITERIA_FIELDS)


def _explain(errors):
    return tuple(sorted(f'{name}：{message}' for name, message in errors.items()))


def parse_application(body) -> ScenarioApplication:
    """校验申请单，并把原样条件展开成去重、定序的场景列表。"""
    if not isinstance(body, dict):
        raise _invalid({'application': '申请单必须为对象'})
    payload = {'text': body.get('text', ''), 'as_of': body.get('as_of'), 'top_k': body.get('top_k', 8),
               'criteria': body.get('criteria')}
    try:
        anchor = parse(payload)
    except RequestError as rejected:
        raise _invalid(dict(rejected.errors)) from None
    raw = body.get('scenarios')
    if raw is None:
        raw = [{}]
    if not isinstance(raw, list) or not raw:
        raise _invalid({'scenarios': '需要给出至少一套条件'})
    if len(raw) > MAX_SCENARIOS:
        raise _invalid({'scenarios': f'一次至多核对 {MAX_SCENARIOS} 套条件'})
    collected: dict[tuple, dict[str, Any]] = {}
    for position, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise _invalid({f'scenarios[{position}]': '每套条件必须为对象'})
        unknown = sorted(set(item) - set(SCENARIO_FIELDS))
        if unknown:
            raise _invalid({f'scenarios[{position}].{name}': '场景只能更改等级、批量或回溯窗' for name in unknown})
        merged = {**anchor.comparable_profile, **item}
        reasons: tuple[str, ...] = ()
        try:
            parse({**payload, 'criteria': merged})
        except RequestError as rejected:
            reasons = _explain(rejected.errors)
        bucket = collected.setdefault(_identity(merged), {'criteria': merged, 'reasons': reasons, 'occurrences': 0})
        bucket['occurrences'] += 1
    ordered = sorted(collected.items(), key=lambda pair: pair[0])
    specs = tuple(ScenarioSpec(f'S{index}', entry['criteria'], entry['reasons'], entry['occurrences'])
                  for index, (_, entry) in enumerate(ordered, 1))
    return ScenarioApplication(anchor.text, anchor.as_of, anchor.top_k, anchor.comparable_profile, specs)


def _execute(spec: ScenarioSpec, application: ScenarioApplication, records) -> ScenarioExecution:
    if not spec.tenable:
        return ScenarioExecution(spec, '条件不成立')
    payload = {'text': application.text, 'as_of': application.as_of.isoformat(), 'top_k': application.top_k,
               'criteria': spec.criteria}
    pipeline = _run(payload, records)
    lineup = pipeline['selection'].ordered
    ranks = {row.key: position for position, row in enumerate(lineup, 1)}
    counts = {'available': len(pipeline['view'].rows), 'recalled': len(pipeline['recall'].results),
              'admitted': len(pipeline['eligibility'].admitted), 'shown': len(lineup),
              'isolated': len(pipeline['view'].isolated)}
    return ScenarioExecution(spec, pipeline['audit']['status'], tuple(ranks), ranks, counts)


def _run(payload, records):
    """与 `flow.run_search` 同一管线，但在此处内联，避免与 flow 互相导入。"""
    query = parse(payload)
    catalog = snapshot(records, query.as_of)
    candidates = retrieve(query, catalog)
    decisions = assess(query, catalog, candidates)
    selection = select(query, decisions)
    return {'view': catalog, 'recall': candidates, 'eligibility': decisions, 'selection': selection,
            'audit': trace(query, catalog, candidates, decisions, selection)}


def _intersection(executions):
    groups = [set(execution.signed) for execution in executions]
    return set.intersection(*groups) if groups else set()


def _signed_rows(identifiers, executions):
    """可签成交按「最差名次、名次和、标识」固定排序，并保留各套下的名次。"""
    rows = []
    for key in identifiers:
        ranks = {execution.spec.scenario_id: execution.ranks[key] for execution in executions}
        rows.append((max(ranks.values()), sum(ranks.values()), key, ranks))
    rows.sort(key=lambda row: (row[0], row[1], row[2]))
    return [{'id': key, 'worst_rank': worst, 'rank_total': total, 'ranks': ranks}
            for worst, total, key, ranks in rows]


def choose_question(executions):
    """在仍有歧义的字段里挑一项发问，使「最不利答复」下的可签数最大。

    任一答复分支的可签集合都是全部场景交集的超集，所以核实只会增加、不会减少签发。
    只要某个字段的核实能让最少那个分支的可签数超过不核实时的可签数，这次核实就值得动用；
    并列时先比所有答复的可签总数，再按固定字段次序取先者，保证同一输入可复现。
    返回值第一项为问项（None 表示无需核实），第二项为未核实时各套共同可签的成交集合。
    """
    tenable = [execution for execution in executions if execution.tenable]
    baseline = _intersection(tenable)
    ranked = []
    for order, field in enumerate(SCENARIO_FIELDS):
        values = sorted({execution.spec.criteria[field] for execution in tenable})
        if len(values) < 2:
            continue
        branches = {value: [execution for execution in tenable if execution.spec.criteria[field] == value]
                    for value in values}
        worst = min(len(_intersection(members)) for members in branches.values())
        total = sum(len(_intersection(members)) for members in branches.values())
        ranked.append((worst, total, -order, field, values, branches))
    if not ranked:
        return None, baseline
    best = max(ranked, key=lambda item: item[:3])
    worst, total, _, field, values, branches = best
    if worst <= len(baseline):
        return None, baseline
    question = {'field': field, 'label': FIELD_TITLES[field], 'options': values,
                'baseline_signed': len(baseline), 'worst_case_signed': worst,
                'option_signed': {str(value): _signed_rows(_intersection(members), members)
                                  for value, members in branches.items()},
                'option_counts': {str(value): len(_intersection(members)) for value, members in branches.items()}}
    return question, baseline


def _receipt(application, executions, question, signed, *, status, reason=None, answer=None, remaining=None):
    return {'status': status, 'reason': reason, 'question': question, 'answer': answer,
            'signed': signed, 'remaining_scenarios': list(remaining or []),
            'scenarios': [execution.as_receipt() for execution in executions],
            'excluded_scenarios': [execution.spec.scenario_id for execution in executions if not execution.tenable],
            'application': {'text': application.text, 'as_of': application.as_of.isoformat(),
                            'top_k': application.top_k, 'criteria': application.criteria}}


def _evaluate(body, records):
    application = parse_application(body)
    executions = [_execute(spec, application, records) for spec in application.specs]
    question, baseline = choose_question(executions)
    tenable = [execution for execution in executions if execution.tenable]
    if not tenable:
        status = '无可用场景'
    elif question is None:
        status = '可直接签发'
    else:
        status = '需核实'
    receipt = _receipt(application, executions, question, _signed_rows(baseline, tenable), status=status,
                       remaining=[execution.spec.scenario_id for execution in tenable])
    return application, executions, question, receipt


def plan(body, records):
    """第一阶段受理单：给出待核实的一项与未核实前的保守可签成交。"""
    return _evaluate(body, records)[3]


def _answered(executions, question, answer):
    tenable = [execution for execution in executions if execution.tenable]
    if question is None:
        if answer is not None:
            raise ScenarioIssueError('ANSWER_UNEXPECTED', {'answer': '当前没有待核实的问项'})
        return tenable
    if not isinstance(answer, dict) or 'field' not in answer or 'value' not in answer:
        raise ScenarioIssueError('ANSWER_REQUIRED', {'answer': '需要按问项回复字段和取值'})
    if answer['field'] != question['field']:
        raise ScenarioIssueError('ANSWER_FIELD', {'answer': f"本次只核实 {question['field']}"})
    value = answer['value']
    if type(value) is not int:
        raise ScenarioIssueError('ANSWER_VALUE', {'answer': f'{question["field"]} 的答复应为非负整数'})
    return [execution for execution in executions
            if execution.tenable and execution.spec.criteria[question['field']] == value]


def issue(body, records):
    """第二阶段签发单：按答复保留剩余解释，只签发剩余解释都认可且进截位的成交。"""
    application, executions, question, _ = _evaluate(body, records)
    tenable = [execution for execution in executions if execution.tenable]
    answer = body.get('answer') if isinstance(body, dict) else None
    remaining = _answered(executions, question, answer)
    if not tenable:
        status, reason = '无可用场景', '没有说得通的条件'
    elif question is not None and not remaining:
        status, reason = '退回', '答复对不上任何一套条件'
    else:
        status, reason = '已签发', None
    signed = _signed_rows(_intersection(remaining), remaining) if remaining else []
    return _receipt(application, executions, question, signed, status=status, reason=reason, answer=answer,
                    remaining=[execution.spec.scenario_id for execution in remaining])


__all__ = ['ScenarioApplication', 'ScenarioExecution', 'ScenarioIssueError', 'ScenarioSpec',
           'choose_question', 'issue', 'parse_application', 'plan']
