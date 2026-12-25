"""答辩材料文本提取模块：支持从 PDF、DOCX、PPTX 二进制内容中安全提取纯文本。"""
from io import BytesIO
import zipfile
from xml.etree import ElementTree
from docx import Document
from pypdf import PdfReader
from app.services.common import ServiceError

def extract_text(content,name):
    """按文件后缀解析 PDF/PPTX/DOCX 并返回截断至 60,000 字符的纯文本，防炸弹包与加密文件。"""
    if name.lower().endswith('.pdf'):
        reader=PdfReader(BytesIO(content))
        if reader.is_encrypted or len(reader.pages)>100: raise ValueError('不支持加密或超过100页的PDF')
        text='\n'.join(p.extract_text() or '' for p in reader.pages)
    else:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            if sum(x.file_size for x in archive.infolist())>30*1024*1024: raise ValueError('解压内容超过30MB')
            if name.lower().endswith('.pptx'):
                slides=sorted((n for n in archive.namelist() if n.startswith('ppt/slides/slide') and n.endswith('.xml')),key=lambda n:int(n.rsplit('slide',1)[1].split('.')[0]))
                text='\n'.join(' '.join(node.text or '' for node in ElementTree.fromstring(archive.read(n)).iter('{http://schemas.openxmlformats.org/drawingml/2006/main}t')) for n in slides)
            else:
                if 'word/document.xml' not in archive.namelist(): raise ValueError('不是有效Word文件')
                doc=Document(BytesIO(content))
                text='\n'.join([p.text for p in doc.paragraphs]+[c.text for t in doc.tables for r in t.rows for c in r.cells])
    if not text.strip(): raise ServiceError(422,'PARSE_FAILED','材料无可提取文本，请上传可复制文本的文件或手动填写')
    return text[:60000]
