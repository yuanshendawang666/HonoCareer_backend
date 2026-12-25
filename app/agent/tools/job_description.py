"""职位描述（JD）关键信息提取工具：仅从用户显式提交的文本中抽取关键词与要求条目。"""
import re
from app.agent.tracing import traceable

@traceable(run_type='retriever',name='tool.job_description.retrieve')
def retrieve(text):
    """从用户提供的 JD 文本中提取去重后的中英文技术关键词及分行要求列表。"""
    terms=re.findall(r'[A-Za-z][A-Za-z0-9+#.-]{1,30}|[\u4e00-\u9fff]{2,12}',text)
    return {'source':'user_supplied_jd','keywords':list(dict.fromkeys(terms))[:30],
            'requirements':[x.strip() for x in re.split(r'[\n；;]',text) if x.strip()][:20]}
