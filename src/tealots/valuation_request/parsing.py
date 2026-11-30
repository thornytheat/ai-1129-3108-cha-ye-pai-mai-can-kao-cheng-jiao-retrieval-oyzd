from datetime import datetime, timezone
import re
import unicodedata

from .contracts import Span

TOKENS = re.compile(r'[\u3400-\u9fff]|(?:(?![\u3400-\u9fff])[^\W\d_])+|\d+', flags=re.UNICODE)
CJK = re.compile(r'[\u3400-\u9fff]')
MAX_TEXT = 640


def fragments(text):
    cluster_boundaries=[i for i,point in enumerate(text) if i==0 or unicodedata.category(point)[0]!='M']
    cluster_boundaries.append(len(text))
    ranges=list(zip(cluster_boundaries,cluster_boundaries[1:]))
    transforms=[unicodedata.normalize('NFKC',text[a:b]).casefold() for a,b in ranges]
    coordinates=[pair for pair,spelling in zip(ranges,transforms) for _ in spelling]
    return ''.join(transforms),coordinates


def tokenize(raw):
    flat,origin=fragments(raw)
    tokens=[]
    cursor=0
    while cursor<len(flat):
        symbol=flat[cursor]
        if CJK.fullmatch(symbol):
            tokens.append(Span(symbol,*origin[cursor]))
            after=cursor+1
            if after<len(flat) and CJK.fullmatch(flat[after]):
                tokens.append(Span(flat[cursor:after+1],origin[cursor][0],origin[after][1]))
            cursor+=1
        elif symbol.isalpha() or symbol.isdecimal():
            stop=cursor+1
            while stop<len(flat):
                next_symbol=flat[stop]
                if CJK.fullmatch(next_symbol) or not (next_symbol.isalpha() if symbol.isalpha() else next_symbol.isdecimal()):
                    break
                stop+=1
            tokens.append(Span(flat[cursor:stop],origin[cursor][0],origin[stop-1][1]))
            cursor=stop
        else:
            cursor+=1
    return tuple(tokens)


def instant(value):
    if not isinstance(value,str) or 'T' not in value:
        raise ValueError('需要带时区的 ISO 8601 时间')
    parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed.utcoffset() is None:
        raise ValueError('时间必须含时区')
    return parsed.astimezone(timezone.utc)


def typed(value, kind):
    if kind=='text' and isinstance(value,str) and value.strip() and len(value)<=MAX_TEXT:
        return unicodedata.normalize('NFKC',value).strip()
    if kind=='int' and type(value) is int and 0<=value<=1_000_000_000:
        return value
    if kind=='bool' and type(value) is bool:
        return value
    if kind=='tags' and isinstance(value,list) and len(value)<=30:
        if all(isinstance(tag,str) and 0<len(tag.strip())<=80 for tag in value):
            return tuple(dict.fromkeys(unicodedata.normalize('NFKC',tag).strip() for tag in value))
    raise ValueError({'text':'应为非空文本','int':'应为非负整数','bool':'应为布尔值','tags':'应为短文本列表'}[kind])
