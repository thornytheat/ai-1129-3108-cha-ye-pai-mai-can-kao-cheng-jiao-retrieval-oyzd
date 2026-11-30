from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .flow import replay, run_search, sample_case, sample_run, sample_scenario, scenario_issue, scenario_plan
from .scenario_issue.contracts import ScenarioIssueError
from .settings import TITLE, ROLE, FORM, SCENARIO, case_records, source_records
from .valuation_request.contracts import RequestError
from .valuation_request.service import FIELD_RULES, describe_request, parse


class SearchBody(BaseModel):
    model_config=ConfigDict(extra='forbid')
    text: str=Field(default='',max_length=640)
    as_of: str=Field(description='带时区的业务查询时点')
    comparable_profile: Annotated[dict[str,Any],Field(alias="criteria")]
    top_k: int=Field(default=8,ge=1,le=30,strict=True)


class AnswerBody(BaseModel):
    model_config=ConfigDict(extra='forbid')
    field: str=Field(description='问项字段，如 grade、grams、lookback')
    value: int


class ScenarioBody(SearchBody):
    scenarios: list[dict[str,Any]]=Field(default_factory=list,description='申请单上的多套等级／批量／回溯窗')


class ScenarioIssueBody(ScenarioBody):
    answer: dict[str,Any] | None=Field(default=None,description='对唯一问项的答复，形如 {field, value}')


app=FastAPI(title=TITLE,description=f'{ROLE}依据{FORM}开展检索和候选复核。{SCENARIO}。',version='1.0.0',redoc_url=None)
Stage=Literal['request','snapshot','recall','eligibility','ranking','audit']


@app.exception_handler(RequestError)
async def invalid_query(request:Request,error:RequestError):
    return JSONResponse(status_code=422,content={'code':'REQUEST_INVALID','fields':error.errors})


@app.exception_handler(ScenarioIssueError)
async def invalid_scenario(request:Request,error:ScenarioIssueError):
    return JSONResponse(status_code=422,content={'code':error.code,'fields':error.fields})


@app.get('/healthz')
def ready():
    return {'status':'ok','service':TITLE,'records_loaded':len(source_records())}


@app.get('/api/v1/schema')
def query_schema():
    return {'title':TITLE,'form':FORM,'fields':[{'name':name,'type':kind,'label':label} for name,(kind,label) in FIELD_RULES.items()]}


@app.get('/api/v1/cases')
def cases():
    return [{'key':row['key'],'label':row['label'],'request':row['request']} for row in case_records()]


@app.get('/api/v1/cases/{key}/result')
def case_result(key:str,stage:Stage='audit'):
    try:
        return sample_run(key).stage(stage)
    except KeyError as error:
        raise HTTPException(404,detail='查询样例不存在') from error


@app.post('/api/v1/valuation_request')
def understand(body:SearchBody):
    return describe_request(parse(body.model_dump(by_alias=True)))


@app.post('/api/v1/hammer_register')
def catalog_preview(body:SearchBody):
    from .hammer_register.service import snapshot,snapshot_receipt
    request=parse(body.model_dump(by_alias=True))
    return snapshot_receipt(snapshot(source_records(),request.as_of))


@app.post('/api/v1/terroir_similarity')
def candidates(body:SearchBody):
    return run_search(body.model_dump(by_alias=True),source_records()).stage('recall')


@app.post('/api/v1/comparable_gate')
def eligibility(body:SearchBody):
    return run_search(body.model_dump(by_alias=True),source_records()).stage('eligibility')


@app.post('/api/v1/weighted_estimate')
def ranking(body:SearchBody):
    return run_search(body.model_dump(by_alias=True),source_records()).stage('ranking')


@app.post('/api/v1/valuation_review')
@app.post('/api/v1/search')
def search(body:SearchBody):
    return run_search(body.model_dump(by_alias=True),source_records()).receipt()


@app.get('/api/v1/evaluate')
def evaluate(cutoff:int=Query(5,ge=1,le=30)):
    return replay(case_records(),source_records(),cutoff)


@app.get('/api/v1/scenario_issue/sample')
def scenario_sample():
    return sample_scenario()


@app.post('/api/v1/scenario_issue/plan')
def scenario_plan_route(body:ScenarioBody):
    return scenario_plan(body.model_dump(by_alias=True),source_records())


@app.post('/api/v1/scenario_issue')
def scenario_issue_route(body:ScenarioIssueBody):
    return scenario_issue(body.model_dump(by_alias=True),source_records())
