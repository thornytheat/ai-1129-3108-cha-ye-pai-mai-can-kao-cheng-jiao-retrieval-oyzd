from copy import deepcopy
import random

import pytest

from tealots.flow import run_search
from tealots.scenario_issue import issue, plan
from tealots.scenario_issue.contracts import ScenarioIssueError
from tealots.settings import case_records, source_records

# 三套原样条件：S1 基准、S2 放大批量、S3 提高等级。
# 三套各自截位后只有 L-31 同时出现；核实等级或批量都能把最不利可签数从 1 提到 2。
SCENARIOS = [
    {'grade': 2, 'grams': 2500, 'lookback': 45},
    {'grade': 2, 'grams': 4000, 'lookback': 45},
    {'grade': 3, 'grams': 2500, 'lookback': 45},
]


def payload(scenarios, **overrides):
    base = case_records()[0]['request']
    body = {'text': base['text'], 'as_of': base['as_of'], 'top_k': base['top_k'],
            'criteria': deepcopy(base['criteria']), 'scenarios': scenarios}
    body.update(overrides)
    return body


def standalone(criteria):
    base = case_records()[0]['request']
    return run_search({**base, 'criteria': criteria}, source_records()).receipt()


def scenario_ids(receipt, scenario_id):
    return next(entry['signed'] for entry in receipt['scenarios'] if entry['scenario_id'] == scenario_id)


def all_scenarios(receipt):
    return [entry for entry in receipt['scenarios'] if entry['tenable']]


def test_signed_ids_are_common_to_every_tenable_scenario():
    receipt = plan(payload(SCENARIOS), source_records())
    signatures = [set(entry['signed']) for entry in all_scenarios(receipt)]
    assert {row['id'] for row in receipt['signed']} == set.intersection(*signatures)


def test_each_scenario_matches_standalone_search():
    receipt = plan(payload(SCENARIOS), source_records())
    for entry in all_scenarios(receipt):
        assert entry['signed'] == [row['id'] for row in standalone(entry['criteria'])['results']]


def test_ranked_rows_carry_per_scenario_ranks():
    receipt = plan(payload(SCENARIOS), source_records())
    for row in receipt['signed']:
        assert row['worst_rank'] == max(row['ranks'].values())
        assert set(row['ranks']) == {entry['scenario_id'] for entry in all_scenarios(receipt)}


def test_composed_combination_is_not_searched():
    receipt = plan(payload([{'grams': 2500}, {'grams': 4000}]), source_records())
    assert {entry['criteria']['grams'] for entry in receipt['scenarios']} == {2500, 4000}


def test_question_maximises_worst_case_signed():
    receipt = plan(payload(SCENARIOS), source_records())
    question = receipt['question']
    counts = question['option_counts']
    assert question['field'] in {'grade', 'grams', 'lookback'}
    assert question['worst_case_signed'] == min(counts.values())
    assert question['worst_case_signed'] == 2
    assert question['baseline_signed'] == 1


def test_only_one_item_is_asked_and_ties_follow_fixed_order():
    receipt = plan(payload(SCENARIOS), source_records())
    # 等级与批量的最不利可签数并列，按固定字段次序取等级。
    assert receipt['question']['field'] == 'grade'


def test_no_question_when_signable_set_already_maximal():
    receipt = plan(payload([{'grade': 2}, {'grams': 4000}]), source_records())
    # 4000 克时 L-11 不再进截位，核实也无法提高最不利可签数。
    assert receipt['status'] == '可直接签发'
    assert receipt['question'] is None
    assert [row['id'] for row in receipt['signed']] == ['L-31', 'L-41']


def test_answer_keeps_only_matching_explanations():
    receipt = issue(payload(SCENARIOS, answer={'field': 'grade', 'value': 2}), source_records())
    assert receipt['status'] == '已签发'
    assert receipt['remaining_scenarios'] == ['S1', 'S2']
    assert [row['id'] for row in receipt['signed']] == ['L-31', 'L-41']


def test_answer_can_keep_narrow_single_scenario():
    receipt = issue(payload(SCENARIOS, answer={'field': 'grade', 'value': 3}), source_records())
    assert receipt['remaining_scenarios'] == ['S3']
    assert [row['id'] for row in receipt['signed']] == ['L-11', 'L-31']


def test_unmatched_answer_is_returned():
    receipt = issue(payload(SCENARIOS, answer={'field': 'grade', 'value': 7}), source_records())
    assert receipt['status'] == '退回'
    assert receipt['signed'] == []
    assert receipt['remaining_scenarios'] == []
    assert receipt['reason'] == '答复对不上任何一套条件'


def test_answer_on_wrong_field_is_an_error():
    with pytest.raises(ScenarioIssueError) as error:
        issue(payload(SCENARIOS, answer={'field': 'grams', 'value': 2500}), source_records())
    assert error.value.code == 'ANSWER_FIELD'


def test_answer_required_once_question_asked():
    with pytest.raises(ScenarioIssueError) as error:
        issue(payload(SCENARIOS), source_records())
    assert error.value.code == 'ANSWER_REQUIRED'


def test_untanble_scenarios_are_excluded_not_signed():
    receipt = plan(payload([*SCENARIOS, {'grade': 0}]), source_records())
    assert len(receipt['excluded_scenarios']) == 1
    excluded = receipt['excluded_scenarios'][0]
    assert excluded not in receipt['remaining_scenarios']
    assert scenario_ids(receipt, excluded) == []


def test_all_scenarios_untanble_issues_nothing():
    receipt = plan(payload([{'grade': 0}, {'grams': 0}]), source_records())
    assert receipt['status'] == '无可用场景'
    assert receipt['question'] is None
    assert receipt['signed'] == []


def test_single_scenario_matches_anchor_criteria():
    receipt = plan(payload([{'grade': 2, 'grams': 2500, 'lookback': 45}]), source_records())
    expected = standalone(case_records()[0]['request']['criteria'])['results']
    assert [row['id'] for row in receipt['signed']] == [row['id'] for row in expected]


def test_duplicate_scenarios_collapse_with_count():
    receipt = plan(payload([{'grams': 2500}, {'grams': 2500}, {'grams': 2500}]), source_records())
    assert len(receipt['scenarios']) == 1
    assert receipt['scenarios'][0]['occurrences'] == 3


def test_reordering_scenarios_and_ledger_is_reproducible():
    records = source_records()
    scenarios = [*SCENARIOS, {'grade': 3, 'lookback': 7}]
    reference = plan(payload(scenarios), records)
    assert reference['question'] is not None
    for seed in range(6):
        shuffled = list(scenarios)
        ledger = list(records)
        random.Random(seed).shuffle(shuffled)
        random.Random(seed + 1).shuffle(ledger)
        assert plan(payload(shuffled), ledger) == reference
        for value in (1, 2, 3):
            answer = {'field': reference['question']['field'], 'value': value}
            assert issue(payload(shuffled, answer=answer), ledger) == issue(payload(scenarios, answer=answer), records)


def test_plan_and_issue_agree_on_question():
    body = payload(SCENARIOS)
    planned = plan(body, source_records())
    issued = issue({**body, 'answer': {'field': planned['question']['field'], 'value': 2}}, source_records())
    assert issued['question'] == planned['question']


def test_scenario_cannot_override_region():
    with pytest.raises(ScenarioIssueError) as error:
        plan(payload([{'region': '钱塘'}]), source_records())
    assert error.value.code == 'APPLICATION_INVALID'


def test_scenario_list_must_be_non_empty():
    with pytest.raises(ScenarioIssueError) as error:
        plan(payload([]), source_records())
    assert error.value.code == 'APPLICATION_INVALID'


def test_answering_never_signs_fewer_than_baseline():
    receipt = plan(payload(SCENARIOS), source_records())
    baseline = {row['id'] for row in receipt['signed']}
    for value in receipt['question']['options']:
        issued = issue(payload(SCENARIOS, answer={'field': receipt['question']['field'], 'value': value}), source_records())
        assert baseline <= {row['id'] for row in issued['signed']}


def test_scenario_with_no_admitted_trade_blocks_signing():
    # 500 克没有任何成交过准入；它与另一套没有共同可签，仍要如实签发空集。
    receipt = plan(payload([{'grams': 500}, {'grams': 2500}]), source_records())
    empty = next(entry for entry in receipt['scenarios'] if entry['criteria']['grams'] == 500)
    assert empty['counts']['admitted'] == 0
    assert empty['signed'] == []
    assert receipt['signed'] == []
