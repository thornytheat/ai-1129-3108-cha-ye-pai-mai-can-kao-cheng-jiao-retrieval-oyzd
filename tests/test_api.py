from fastapi.testclient import TestClient

from tealots.api import app
from tealots.settings import case_records

client=TestClient(app)


def test_openapi_document_exposes_business_domains():
    routes=client.get('/openapi.json').json()['paths']
    assert {'/api/v1/valuation_request', '/api/v1/hammer_register', '/api/v1/terroir_similarity', '/api/v1/comparable_gate', '/api/v1/weighted_estimate', '/api/v1/valuation_review'}<=routes.keys()
    assert client.get('/docs').status_code==200


def test_case_and_post_serve_same_receipt():
    sample=client.get('/api/v1/cases/primary/result')
    actual=client.post('/api/v1/search',json=case_records()[0]['request'])
    assert sample.status_code==actual.status_code==200
    assert sample.json()==actual.json()
    assert sample.json()['results']


def test_typed_error_is_http_422():
    payload=case_records()[0]['request'].copy(); payload['criteria']={}
    response=client.post('/api/v1/search',json=payload)
    assert response.status_code==422
    assert response.json()['code']=='REQUEST_INVALID'
    assert set(response.json()['fields'])=={'cultivar', 'grade', 'grams', 'lookback', 'process', 'region'}


def test_unknown_case_returns_404():
    response=client.get('/api/v1/cases/unknown/result')
    assert response.status_code==404


def test_evaluate_keeps_empty_truth_count():
    response=client.get('/api/v1/evaluate?cutoff=2')
    assert response.status_code==200
    assert response.json()['cases']==3
    assert response.json()['empty_truth']==1


def test_scenario_plan_and_issue_round_trip():
    sample=client.get('/api/v1/scenario_issue/sample').json()
    planned=client.post('/api/v1/scenario_issue/plan',json=sample)
    assert planned.status_code==200
    body=planned.json()
    assert body['status']=='需核实'
    answer={'field':body['question']['field'],'value':body['question']['options'][0]}
    issued=client.post('/api/v1/scenario_issue',json={**sample,'answer':answer})
    assert issued.status_code==200
    assert issued.json()['status']=='已签发'


def test_scenario_wrong_field_is_422():
    sample=client.get('/api/v1/scenario_issue/sample').json()
    planned=client.post('/api/v1/scenario_issue/plan',json=sample).json()
    wrong='grams' if planned['question']['field']=='grade' else 'grade'
    response=client.post('/api/v1/scenario_issue',json={**sample,'answer':{'field':wrong,'value':2}})
    assert response.status_code==422
    assert response.json()['code']=='ANSWER_FIELD'
