import json
import uuid

import pytest

from app.parsers.ocr import _reading_order
from tests.conftest import profile


def test_ocr_line_order():
    def box(x, y, width, text):
        return ([(x,y), (x+width,y), (x+width,y+40), (x,y+40)], text, 1)
    assert _reading_order([box(34,14,131,'ython'),box(167,14,106,'Java'),
                           box(18,16,43,'Py'),box(277,11,97,'SQL'),
                           box(20,80,50,'项目：'), box(75,82,100,'校园地图'),
                           box(420,80,40,'备注')]) == 'Python Java SQL\n项目：校园地图\n备注'


@pytest.mark.parametrize('path,table,key', [('resumes','resumes','resumeId'),
                                            ('defense-materials','defense_materials','materialId')])
def test_list_error(client, auth, path, table, key):
    url = '/api/v1/' + path
    item = client.post(url, headers={**auth,'Idempotency-Key':uuid.uuid4().hex},
                       files={'file':('demo.pdf',b'%PDF-test')}).json()['data']
    with client.app.state.db.transaction() as db:
        db.execute(f"UPDATE {table} SET status='failed',error='解析失败' WHERE id=?", (item[key],))
    listed = client.get(url, headers=auth).json()['data']['items'][0]
    assert listed['error'] == '解析失败' and not listed.get('parsedContent')


def test_review_and_import(client, auth):
    pid = profile(client,auth)['profileId']
    item = client.post('/api/v1/resumes', headers={**auth,'Idempotency-Key':uuid.uuid4().hex},
                       files={'file':('demo.pdf',b'%PDF-test')}).json()['data']
    rid = item['resumeId']
    url = '/api/v1/resumes/' + rid
    data = {'skills':['Python'], 'evidence':{'skills.0':{'page':1,'text':'Python'}}}
    with client.app.state.db.transaction() as db:
        db.execute("UPDATE resumes SET status='review_required',parsed_content=? WHERE id=?", (json.dumps(data),rid))
    for skills in [['Python'], []]:
        result = client.patch(url+'/parsed-content', headers=auth, json={'skills':skills}).json()['data']
        assert bool(result['parsedContent']['evidence']) == bool(skills)
    client.post(url+'/confirm',headers=auth)
    imported = client.post(f'/api/v1/profiles/{pid}/resume-import',headers=auth,
                           json={'resumeId':rid,'selectedFields':['skills','projects']}).json()['data']
    assert imported['detail']['skills'] == ['Python','SQL']
    assert imported['detail']['projectExperience']
