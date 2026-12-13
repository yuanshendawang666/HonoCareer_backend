"""Preserve page boundaries for verification. DOCX has no stable pagination."""
from io import BytesIO
import re
import subprocess
import zipfile

from docx import Document
from pypdf import PdfReader

from app.parsers import ocr
from app.services.common import ServiceError


def _word(data):
    with zipfile.ZipFile(BytesIO(data)) as archive:
        if sum(x.file_size for x in archive.infolist()) > 30 * 1024 * 1024:
            raise ValueError('Word 解压内容超过 30MB')
        if 'word/document.xml' not in archive.namelist():
            raise ValueError('无效 DOCX')
    lines = []
    for item in Document(BytesIO(data)).iter_inner_content():
        if hasattr(item, 'rows'):
            for row in item.rows:
                lines.append(' | '.join(dict.fromkeys(cell.text for cell in row.cells)))
        else:
            lines.append(item.text)
    return '\n'.join(lines)


def _pdf(data):
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted or len(reader.pages) > 100:
        raise ValueError('不支持加密或超过 100 页的 PDF')
    pages, scans = [], []
    for i, page in enumerate(reader.pages):
        try:
            raw = page.extract_text() or ''
        except Exception:
            raw = ''
        pages.append(raw[:100000])
        compact = re.sub(r'\s+', '', raw)
        if (not compact or '\ufffd' in raw or
                (len(compact) < 100 and len(page.images))):
            scans.append(i)
    return pages, scans


def read_pages(data, filename):
    warnings = []
    suffix = filename.lower().split('.')[-1]
    if suffix == 'docx':
        pages, scans = [_word(data)], []
    elif suffix == 'pdf':
        pages, scans = _pdf(data)
    else:
        pages, scans = [''], [0]
    if scans:
        if len(scans) > ocr.MAX_PAGES:
            warnings.append('仅对前 5 个疑似扫描页执行 OCR，请核对其余页面')
        indices = scans[:ocr.MAX_PAGES]
        try:
            results = ocr.recognize(data, indices if suffix == 'pdf' else None)
            for i, recognized in zip(indices, results):
                if not recognized.strip():
                    warnings.append(f'第 {i+1} 页 OCR 未读到文字，请手动核对')
                elif pages[i].strip() and '\ufffd' not in pages[i]:
                    lines = [line for line in recognized.splitlines() if line not in pages[i]]
                    pages[i] += '\n' + '\n'.join(lines)
                else:
                    pages[i] = recognized
            warnings.append('已使用本地 OCR，请核对数字、专有名词和阅读顺序')
        except (subprocess.SubprocessError, OSError, ValueError):
            warnings.append('OCR 失败或超时，仅保留可读取文字，请手动补充')
    if not any(p.strip() for p in pages):
        raise ServiceError(422, 'PARSE_FAILED', '未能识别简历文字，请手动补充或上传清晰的文字版文件')
    remaining = 100000
    for i, page in enumerate(pages):
        if len(page) > remaining and '简历过长，仅处理前 10 万字符' not in warnings:
            warnings.append('简历过长，仅处理前 10 万字符')
        pages[i] = page[:remaining]
        remaining -= len(pages[i])
    return pages, warnings
