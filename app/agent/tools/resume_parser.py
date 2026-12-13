"""Validate model suggestions against the same redacted pages sent for extraction."""
import asyncio
import json
import re

from pydantic import ValidationError

from app.api.contracts import ParsedContent
from app.parsers.resume import local_fields
from app.parsers.resume_text import read_pages
from app.services.common import ServiceError

CONTACT = re.compile(r'[\w.+-]+@[\w.-]+\.\w+|(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)')
LIMITS = dict(education=20, projects=30, skills=100, certificates=50, internships=20,
              workExperience=20, campusExperience=20, volunteerExperience=20,
              awards=20, competitions=20)


def _verified(field, candidate, pages):
    if field in ('education', 'projects'):
        if not isinstance(candidate, dict):
            return
        candidate = candidate.copy()
        quote = candidate.pop('quote', None)
        if not isinstance(quote, str):
            return
        values = [v for value in candidate.values()
                  for v in (value if isinstance(value, list) else [value])]
        if any(not isinstance(v, str) or v not in quote for v in values):
            return
    else:
        quote = candidate
    if not isinstance(quote, str) or not quote.strip() or len(quote) > 1500 or '[已隐藏]' in quote:
        return
    page = next((n for n, text in enumerate(pages, 1) if quote in text), None)
    if page:
        try:
            item = ParsedContent.model_validate({field: [candidate]}).model_dump()[field][0]
        except ValidationError:
            return
        return item, {'page': page, 'text': quote}


def merge_verified(local, proposed, pages, warnings):
    evidence = {}
    rejected = False
    for field, limit in LIMITS.items():
        items = proposed.get(field, [])
        if not isinstance(items, list):
            rejected = True
            continue
        accepted = []
        for candidate in items[:limit]:
            verified = _verified(field, candidate, pages)
            if not verified:
                rejected = True
                continue
            item, source = verified
            if item not in accepted:
                evidence[f'{field}.{len(accepted)}'] = source
                accepted.append(item)
        if accepted:
            local[field] = accepted
    if rejected:
        warnings.append('部分模型字段格式错误或缺少原文依据，已忽略')
    if not evidence:
        warnings.append('没有可验证的模型结果，已使用本地规则')
    local['evidence'] = evidence


async def parse_resume(data, filename, provider, settings):
    pages, warnings = await asyncio.to_thread(read_pages, data, filename)
    local = local_fields('\n'.join(pages))
    if settings.resume_ai_enabled and provider.name != 'demo':
        clean = []
        remaining = 20000
        for page in pages:
            text = CONTACT.sub('[已隐藏]', page)
            clean.append(text[:remaining])
            remaining -= len(clean[-1])
        if sum(map(len, pages)) > 20000:
            warnings.append('云端仅提取前 2 万字符，请检查其余内容')
        try:
            async with asyncio.timeout(min(25, settings.llm_timeout)):
                proposed = await provider.structure_resume(json.dumps(clean, ensure_ascii=False))
            if not isinstance(proposed, dict):
                raise ValueError('Invalid resume structure')
        except (ServiceError, TimeoutError, ValueError):
            warnings.append('云端解析不可用，已使用本地规则')
        else:
            merge_verified(local, proposed, clean, warnings)
    else:
        warnings.append('使用本地规则提取，请补充未识别的经历')
    local['warnings'] = warnings + ['请核对学校、项目、时间及技能后确认']
    return ParsedContent.model_validate(local).model_dump()
