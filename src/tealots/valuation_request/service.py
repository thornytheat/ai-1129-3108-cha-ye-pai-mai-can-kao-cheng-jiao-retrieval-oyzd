from dataclasses import dataclass
from .contracts import RequestError,ValuationRequest
from .parsing import tokenize,typed,instant,fragments,MAX_TEXT

FIELD_RULES={'region': ('text', '产区'),
 'cultivar': ('text', '品种'),
 'process': ('text', '工艺'),
 'grade': ('int', '等级'),
 'grams': ('int', '批量克数'),
 'lookback': ('int', '回看天数')}
BUSINESS_LIMITS={'grade': (1, 9), 'grams': (1, 1000000), 'lookback': (1, 365)}


@dataclass(frozen=True)
class Field:
    kind: str
    title: str
    limits: tuple | None

    def clean(self,pricing_candidate):
        value=typed(pricing_candidate,self.kind)
        if not self.limits:
            return value
        minimum,maximum=self.limits
        if value<minimum or value>maximum:
            raise ValueError(f'{self.title}不在 {minimum}–{maximum} 范围内')
        return value


FORM={code:Field(*rule,BUSINESS_LIMITS.get(code)) for code,rule in FIELD_RULES.items()}


def parse(body):
    if not isinstance(body,dict):
        raise RequestError(dict(request='查询单必须为对象'))
    invalid={}
    raw=body.get('text','')
    k=body.get('top_k',8)
    if not isinstance(raw,str) or len(raw)>MAX_TEXT:
        invalid['text']='关键词字数超限'
    if type(k) is not int or k<1 or k>30:
        invalid['top_k']='应为 1 至 30 的整数'
    try:
        timestamp=instant(body.get('as_of'))
    except ValueError as problem:
        invalid['as_of']=str(problem)
    supplied=body.get('criteria')
    if not isinstance(supplied,dict):
        raise RequestError({**invalid,'criteria':'查询表单缺失'})
    answers={}
    invalid.update({name:'未知业务条件' for name in sorted(supplied.keys()-FORM.keys())})
    for name,field in FORM.items():
        try:
            if name not in supplied:
                raise ValueError('缺少'+field.title)
            answers[name]=field.clean(supplied[name])
        except ValueError as issue:
            invalid[name]=str(issue)
    if invalid:
        raise RequestError(invalid)
    verify_business_fields(answers)
    return ValuationRequest(raw,timestamp,answers,tokenize(raw),k)


def describe_request(order):
    return {'text':order.text,'criteria':order.comparable_profile,'as_of':order.as_of.isoformat(),'top_k':order.top_k,
            'terms':[dict(term=pricing_candidate.term,offset=[pricing_candidate.start,pricing_candidate.end],excerpt=pricing_candidate.excerpt(order.text)) for pricing_candidate in order.terms]}

def verify_business_fields(business):
    invalid={}
    if not business['region'].strip() or not business['process'].strip():
        invalid['region']='产区和工艺必须完整登记'
    if invalid:
        raise RequestError(invalid)
