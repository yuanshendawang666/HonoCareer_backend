import re

from app.api.contracts import ParsedContent


def local_fields(text):
    skills=[x for x in ['Python','Java','JavaScript','TypeScript','SQL','SQLite','MySQL','Redis','Docker','Git','FastAPI','Spring','Vue','React','C++','ArkTS','Linux'] if re.search(r'(?<![a-zA-Z0-9_])'+re.escape(x)+r'(?![a-zA-Z0-9_])',text,re.I)]
    education=[]; projects=[]; certificates=[]
    labels = {'实习经历':'internships', '工作经历':'workExperience', '校园经历':'campusExperience',
              '志愿经历':'volunteerExperience', '获奖经历':'awards', '竞赛经历':'competitions'}
    extra = {field: [] for field in labels.values()}
    for line in text.splitlines():
        line=line.strip()
        if not line: continue
        parts = re.split(r'[:：]', line, maxsplit=1)
        if len(parts) == 2 and parts[0] in labels and parts[1].strip():
            entries = extra[labels[parts[0]]]
            if len(entries) < 20:
                entries.append(parts[1].strip()[:120])
        school=re.search(r'([\u4e00-\u9fff]{2,18}(?:大学|学院))',line)
        if school and not any(x['school']==school.group(1) for x in education):
            education.append({'school':school.group(1)})
        if re.match(r'^(?:项目名称|项目)[:：]',line):
            name=re.split('[:：]',line,maxsplit=1)[1].strip()[:120]
            if name: projects.append({'name':name})
        for cert in ['英语四级','英语六级','CET-4','CET-6','普通话二级甲等']:
            if cert in line and cert not in certificates: certificates.append(cert)
    return ParsedContent(**extra, education=education[:20], projects=projects[:30],
                         skills=skills, certificates=certificates).model_dump()
