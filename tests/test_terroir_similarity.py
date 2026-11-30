from math import isclose
from copy import deepcopy

from tealots.hammer_register.service import snapshot
from tealots.valuation_request.service import parse
from tealots.terroir_similarity.service import fuse,ranked_channel,retrieve
from tealots.settings import case_records,source_records


def test_rank_fusion_is_scale_invariant():
    # TRAP-50
    channels={'text':{'x':1.5,'y':12},'domain':{'y':.1,'x':.99,'z':.4}}
    altered={**channels,'text':{key:300*value for key,value in channels['text'].items()}}
    assert fuse(channels)==fuse(altered)


def test_matches_hand_computed_fusion_reference():
    channels={'a':{'x':12,'y':3},'b':{'x':1,'y':3,'z':2}}
    actual,_,_=fuse(channels,{'a':2,'b':1},constant=2)
    reference={'x':(2+__import__('math').exp(-1))/3,'y':(2*__import__('math').exp(-.5)+1)/3,'z':__import__('math').exp(-.5)/3}
    assert all(isclose(expected,actual[key],rel_tol=1e-12) for key,expected in reference.items())


def test_channel_ignores_invalid_scores():
    assert ranked_channel({'a':float('nan'),'b':0,'c':1,'d':2,'e':2})=={'d':1,'e':1,'c':3}


def test_session_uses_historical_index():
    # TRAP-42
    request=parse(case_records()[0]['request']); events=source_records()
    proposed=deepcopy(events)
    for event in proposed:
        if event.get('future_fixture'):
            event['index_text']=' '.join([request.text]*20)
    assert retrieve(request,snapshot(events,request.as_of))==retrieve(request,snapshot(proposed,request.as_of))


def test_recall_evidence_addresses_existing_rows():
    request=parse(case_records()[0]['request'])
    view=snapshot(source_records(),request.as_of)
    recalled=retrieve(request,view)
    assert any('domain' in item.channel_ranks for item in recalled.results)
    assert 'L-11' in [item.key for item in recalled.results]
    assert set(item.key for item in recalled.results)<={row.key for row in view.rows}


def test_empty_snapshot_has_no_recall():
    request=parse(case_records()[0]['request'])
    recall=retrieve(request,snapshot([],request.as_of))
    assert recall.scanned==0
    assert recall.results==()
