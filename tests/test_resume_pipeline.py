import asyncio
from io import BytesIO
import json
import time
import uuid

from docx import Document
import httpx
from PIL import Image
import pytest

from app.agent.tools.resume_parser import parse_resume
from app.llm.deepseek import DeepSeekProvider
from app.parsers import ocr, resume_text
from app.services.common import ServiceError
from tests.conftest import events, send, session


def word(text):
    doc = Document()
    doc.add_paragraph(text)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize('status', [200, 503])
def test_cloud_evidence_and_fallback(settings, status):
    settings.resume_ai_enabled = True
    settings.deepseek_api_key = 'test'
    quote = '校园地图 使用 Redis 降低延迟40%'
    data = word(quote + '\n13800138000 test@example.com')

    def respond(request):
        body = json.loads(request.content)
        source = body['messages'][1]['content']
        assert '13800138000' not in source and 'test@example.com' not in source
        result = {'projects': [
            {'name':'校园地图','techStack':['Redis'],'achievements':['降低延迟40%'],'quote':quote},
            {'name':'校园地图','achievements':['降低延迟80%'],'quote':quote}],
            'skills':['Redis','Java']}
        return httpx.Response(status,json={'choices':[{'message':{'content':json.dumps(result)}}]})

    async def run():
        provider = DeepSeekProvider(settings, httpx.MockTransport(respond))
        try:
            return await parse_resume(data, 'a.docx', provider, settings)
        finally:
            await provider.close()

    result = asyncio.run(run())
    assert result['skills'] == ['Redis']
    if status == 200:
        assert len(result['projects']) == 1
        assert result['projects'][0]['achievements'] == ['降低延迟40%']
        assert result['evidence']['projects.0'] == {'page':1, 'text':quote}
    else:
        assert not result['projects'] and '本地规则' in result['warnings'][0]


def test_partial_pdf_and_ocr_failure(monkeypatch):
    monkeypatch.setattr(resume_text, '_pdf', lambda data: (['Python', ''], [1]))
    def read(data, indices):
        assert indices == [1]
        return ['Redis']
    monkeypatch.setattr(ocr, 'recognize', read)
    assert resume_text.read_pages(b'', 'x.pdf')[0] == ['Python','Redis']
    def fail(*args):
        raise TimeoutError()
    monkeypatch.setattr(ocr, 'recognize', fail)
    pages, warnings = resume_text.read_pages(b'', 'x.pdf')
    assert pages[0] == 'Python' and '超时' in warnings[0]
    with pytest.raises(ServiceError):
        resume_text.read_pages(b'', 'x.png')


def test_image_to_personalized_question(client, auth, monkeypatch):
    def upload(data):
        return client.post('/api/v1/resumes', headers={**auth,'Idempotency-Key':uuid.uuid4().hex},
                           files={'file':('test.png',data)})
    assert upload(b'not png').status_code == 415
    buf = BytesIO()
    Image.new('RGB',(100,100)).save(buf,'PNG')
    monkeypatch.setattr(ocr, 'recognize', lambda data, pages:['项目：校园地图\n实习经历：开发地图'])
    resume = upload(buf.getvalue()).json()['data']
    assert resume['mimeType'] == 'image/png'
    path = '/api/v1/resumes/' + resume['resumeId']
    client.post(path+'/parse',headers=auth)
    for _ in range(100):
        parsed = client.get(path+'/parse',headers=auth).json()['data']
        if parsed['status'] == 'review_required':
            break
        time.sleep(.02)
    assert parsed['internships'] == ['开发地图']
    assert client.post(path+'/confirm',headers=auth).status_code == 200
    sid = session(client,auth,resumeId=resume['resumeId'])['sessionId']
    for _ in range(2):
        response = send(client,auth,sid)
        stream = events(client,auth,sid,response['responseId'])
    assert '校园地图' in str(stream)
