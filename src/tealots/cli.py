from argparse import ArgumentParser
from enum import Enum
from pathlib import Path
import json
import sys

from .flow import replay,run_search,sample_case,sample_scenario,scenario_issue,scenario_plan
from .scenario_issue.contracts import ScenarioIssueError
from .settings import TITLE,case_records,read_json,source_records
from .valuation_request.contracts import RequestError

Phase=Enum('Phase',{token:token for token in ('request','snapshot','recall','eligibility','ranking','audit')},type=str)


def cli_parser():
    common=ArgumentParser(add_help=False)
    common.add_argument('--ledger',type=Path)
    phases=ArgumentParser(add_help=False)
    phases.add_argument('--stage',choices=[member.value for member in Phase],default='audit')
    root=ArgumentParser(prog='tealots',description=TITLE)
    routes=root.add_subparsers(dest='mode',required=True)
    routes.add_parser('cases')
    sample=routes.add_parser('search',parents=[common,phases]); sample.add_argument('case',nargs='?',default='primary')
    request=routes.add_parser('inspect',parents=[common,phases]); request.add_argument('request',type=Path)
    metric=routes.add_parser('evaluate',parents=[common]); metric.add_argument('--cutoff',type=int,default=5)
    scenario=routes.add_parser('scenario',parents=[common]); scenario.add_argument('application',type=Path,nargs='?')
    scenario.add_argument('--answer',type=Path,help='对唯一问项的答复 JSON，形如 {"field":"grams","value":2500}')
    return root


def compile_report(options):
    match options.mode:
        case 'cases':
            return [{field:case[field] for field in ('request','key','label')} for case in case_records()]
        case 'evaluate':
            dataset=source_records(options.ledger)
            return replay(case_records(),dataset,options.cutoff)
        case 'inspect':
            lookup=read_json(options.request)
        case 'search':
            lookup=sample_case(options.case)['request']
        case 'scenario':
            lookup=read_json(options.application) if options.application else sample_scenario()
            dataset=source_records(options.ledger)
            if options.answer is None:
                return scenario_plan(lookup,dataset)
            answer=read_json(options.answer)
            return scenario_issue({**lookup,'answer':answer},dataset)
    stage=Phase(options.stage)
    business=run_search(lookup,source_records(options.ledger))
    return business.stage(stage.value)


def main(argv=None):
    options=cli_parser().parse_args(argv)
    output=sys.stdout
    try:
        data=compile_report(options)
    except RequestError as rejected:
        data={'fields':rejected.errors,'code':'REQUEST_INVALID'}
        output=sys.stderr
    except ScenarioIssueError as rejected:
        data={'fields':rejected.fields,'code':rejected.code}
        output=sys.stderr
    except (ValueError,KeyError,OSError) as rejected:
        data={'reason':str(rejected),'code':'OPERATION_FAILED'}
        output=sys.stderr
    output.write(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    return 2 if output is sys.stderr else 0


if __name__=='__main__':
    sys.exit(main())
