"""
OCR 文档分析工具

使用阿里云 OCR 和百炼分析图像和 PDF 文档
支持多种文档类型的识别和结构化输出
"""
import os
import base64
import re
import json
from typing import Dict, Any, Optional, List, Tuple
from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime
import httpx
from dotenv import load_dotenv

load_dotenv()


class DocumentType(Enum):
    """文档类型枚举"""
    NOTICE = "通知"
    REPORT = "报告"
    INVOICE = "发票"
    ID_CARD = "身份证"
    CONTRACT = "合同"
    FORM = "表单"
    LETTER = "信函"
    PRESENTATION = "演示文稿"
    UNKNOWN = "未知"


@dataclass
class OCRResult:
    """OCR 分析结果"""
    document_type: str
    summary: str
    key_fields: Dict[str, str]
    raw_text: str
    confidence: Dict[str, float]
    success: bool = True
    error: Optional[str] = None
    processed_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "document_type": self.document_type,
            "summary": self.summary,
            "key_fields": self.key_fields,
            "raw_text": self.raw_text,
            "confidence": self.confidence,
            "success": self.success,
            "error": self.error,
            "processed_at": self.processed_at
        }

    def to_json(self, ensure_ascii: bool = False, indent: int = 2) -> str:
        """转换为 JSON 字符串"""
        return json.dumps(self.to_dict(), ensure_ascii=ensure_ascii, indent=indent)


class OCRAnalyzer:
    """
    OCR 文档分析器

    使用阿里云 OCR API 进行文本提取，
    使用 LLM 进行文档理解和结构化输出

    Attributes:
        api_key (str): 阿里云 API Key
        ocr_url (str): OCR API 地址
        llm_url (str): LLM API 地址
        timeout (float): 请求超时时间
    """

    SUPPORTED_IMAGE_FORMATS = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.tif'}
    SUPPORTED_DOC_FORMATS = {'.pdf'}
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB

    def __init__(
        self,
        api_key: Optional[str] = None,
        timeout: float = 60.0
    ):
        """
        初始化 OCR 分析器

        Args:
            api_key (Optional[str]): 阿里云 API Key，默认从环境变量读取
            timeout (float): 请求超时时间（秒）
        """
        self.api_key = api_key or os.getenv("DASHSCOPE_API_KEY")
        if not self.api_key:
            raise ValueError("未提供 API Key，请设置 DASHSCOPE_API_KEY 环境变量")

        self.ocr_url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
        self.llm_url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
        self.timeout = timeout

        self._client = httpx.Client(timeout=timeout)

    def __del__(self):
        """析构函数，关闭 HTTP 客户端"""
        if hasattr(self, '_client'):
            self._client.close()

    def analyze(
        self,
        file_path: str,
        extract_key_fields: bool = True,
        custom_fields: Optional[List[str]] = None
    ) -> OCRResult:
        """
        分析文档

        Args:
            file_path (str): 文件路径
            extract_key_fields (bool): 是否提取关键字段
            custom_fields (Optional[List[str]]): 自定义提取字段列表

        Returns:
            OCRResult: 分析结果
        """
        try:
            self._validate_file(file_path)

            file_ext = os.path.splitext(file_path)[1].lower()
            mime_type = self._get_mime_type(file_ext)

            with open(file_path, 'rb') as f:
                file_content = base64.b64encode(f.read()).decode('utf-8')

            ocr_text = self._perform_ocr(file_content, mime_type)

            if not ocr_text.strip():
                return OCRResult(
                    document_type=DocumentType.UNKNOWN.value,
                    summary="无法从文档中提取文本",
                    key_fields={},
                    raw_text="",
                    confidence={"summary": 0.0},
                    success=False,
                    error="OCR 未返回任何文本"
                )

            document_type = self._classify_document_type(ocr_text)
            summary = self._generate_summary(ocr_text, document_type)

            key_fields = {}
            if extract_key_fields:
                key_fields = self._extract_key_fields(
                    ocr_text,
                    document_type,
                    custom_fields
                )

            confidence = self._calculate_confidence(ocr_text, key_fields)

            return OCRResult(
                document_type=document_type,
                summary=summary,
                key_fields=key_fields,
                raw_text=ocr_text,
                confidence=confidence,
                success=True
            )

        except FileNotFoundError:
            return OCRResult(
                document_type=DocumentType.UNKNOWN.value,
                summary="",
                key_fields={},
                raw_text="",
                confidence={},
                success=False,
                error=f"文件不存在: {file_path}"
            )
        except ValueError as e:
            return OCRResult(
                document_type=DocumentType.UNKNOWN.value,
                summary="",
                key_fields={},
                raw_text="",
                confidence={},
                success=False,
                error=str(e)
            )
        except Exception as e:
            return OCRResult(
                document_type=DocumentType.UNKNOWN.value,
                summary="",
                key_fields={},
                raw_text="",
                confidence={},
                success=False,
                error=f"分析失败: {str(e)}"
            )

    def analyze_base64(
        self,
        base64_content: str,
        mime_type: str,
        extract_key_fields: bool = True
    ) -> OCRResult:
        """
        分析 Base64 编码的文档

        Args:
            base64_content (str): Base64 编码的文件内容
            mime_type (str): MIME 类型
            extract_key_fields (bool): 是否提取关键字段

        Returns:
            OCRResult: 分析结果
        """
        try:
            ocr_text = self._perform_ocr(base64_content, mime_type)

            if not ocr_text.strip():
                return OCRResult(
                    document_type=DocumentType.UNKNOWN.value,
                    summary="无法从文档中提取文本",
                    key_fields={},
                    raw_text="",
                    confidence={"summary": 0.0},
                    success=False,
                    error="OCR 未返回任何文本"
                )

            document_type = self._classify_document_type(ocr_text)
            summary = self._generate_summary(ocr_text, document_type)

            key_fields = {}
            if extract_key_fields:
                key_fields = self._extract_key_fields(ocr_text, document_type)

            confidence = self._calculate_confidence(ocr_text, key_fields)

            return OCRResult(
                document_type=document_type,
                summary=summary,
                key_fields=key_fields,
                raw_text=ocr_text,
                confidence=confidence,
                success=True
            )

        except Exception as e:
            return OCRResult(
                document_type=DocumentType.UNKNOWN.value,
                summary="",
                key_fields={},
                raw_text="",
                confidence={},
                success=False,
                error=f"分析失败: {str(e)}"
            )

    def _validate_file(self, file_path: str):
        """验证文件"""
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"文件不存在: {file_path}")

        file_ext = os.path.splitext(file_path)[1].lower()
        all_supported = self.SUPPORTED_IMAGE_FORMATS | self.SUPPORTED_DOC_FORMATS

        if file_ext not in all_supported:
            raise ValueError(
                f"不支持的文件格式: {file_ext}。"
                f"支持的格式: {', '.join(sorted(all_supported))}"
            )

        file_size = os.path.getsize(file_path)
        if file_size > self.MAX_FILE_SIZE:
            raise ValueError(
                f"文件过大: {file_size / 1024 / 1024:.2f}MB。"
                f"最大支持: {self.MAX_FILE_SIZE / 1024 / 1024}MB"
            )

    def _get_mime_type(self, file_ext: str) -> str:
        """获取 MIME 类型"""
        mime_map = {
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.png': 'image/png',
            '.bmp': 'image/bmp',
            '.tiff': 'image/tiff',
            '.tif': 'image/tiff',
            '.pdf': 'application/pdf'
        }
        return mime_map.get(file_ext, 'application/octet-stream')

    def _perform_ocr(self, base64_content: str, mime_type: str) -> str:
        """执行 OCR 识别"""
        try:
            response = self._client.post(
                self.ocr_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": "qwen-vl-ocr",
                    "input": {
                        "image": f"data:{mime_type};base64,{base64_content}"
                    }
                }
            )

            if response.status_code == 200:
                result = response.json()
                return result.get("output", {}).get("text", "")
            else:
                raise Exception(f"OCR API 调用失败: {response.status_code} - {response.text}")

        except httpx.TimeoutException:
            raise Exception("OCR API 请求超时")
        except Exception as e:
            raise Exception(f"OCR API 调用异常: {str(e)}")

    def _classify_document_type(self, text: str) -> str:
        """分类文档类型"""
        text_lower = text.lower()

        type_keywords = {
            DocumentType.INVOICE: [
                '发票', '增值税', '价税合计', '发票代码', '发票号码',
                '购买方', '销售方', '税率', '开票日期'
            ],
            DocumentType.ID_CARD: [
                '姓名', '性别', '民族', '出生日期', '住址', '公民身份号码',
                '居民身份证'
            ],
            DocumentType.CONTRACT: [
                '合同', '甲方', '乙方', '签订日期', '合同编号',
                '违约责任', '争议解决', '协议'
            ],
            DocumentType.NOTICE: [
                '通知', '公告', '关于', '特此通知', '兹定于',
                '会议通知', '放假通知'
            ],
            DocumentType.REPORT: [
                '报告', '总结', '汇报', '进展', '季度', '年度',
                '工作总结', '项目报告'
            ],
            DocumentType.FORM: [
                '登记表', '申请表', '表格', '填写', '入职',
                '申请', '姓名', '联系方式'
            ],
            DocumentType.LETTER: [
                '函', '信函', '邀请函', '感谢信', '此致', '敬礼',
                '尊敬的'
            ],
            DocumentType.PRESENTATION: [
                '演示', 'PPT', '幻灯片', '演讲', '汇报材料'
            ]
        }

        scores = {}
        for doc_type, keywords in type_keywords.items():
            score = sum(1 for kw in keywords if kw in text_lower)
            if score > 0:
                scores[doc_type] = score

        if scores:
            best_type = max(scores, key=scores.get)
            if scores[best_type] >= 2:
                return best_type.value

        return DocumentType.UNKNOWN.value

    def _generate_summary(self, text: str, document_type: str) -> str:
        """生成文档摘要"""
        try:
            prompt = f"""请根据以下文档内容，生成一个简短的中文摘要（2-4句话）。

文档类型：{document_type}

文档内容：
{text[:2000]}

要求：
1. 摘要要简洁明了
2. 突出文档的关键信息
3. 如果文档质量较差，请说明

只返回摘要内容，不要其他解释。"""

            response = self._client.post(
                self.llm_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": "qwen-turbo",
                    "messages": [
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.3,
                    "max_tokens": 200
                }
            )

            if response.status_code == 200:
                result = response.json()
                return result.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
            else:
                return self._generate_simple_summary(text, document_type)

        except Exception:
            return self._generate_simple_summary(text, document_type)

    def _generate_simple_summary(self, text: str, document_type: str) -> str:
        """生成简单摘要（LLM 调用失败时的后备方案）"""
        first_lines = text.strip().split('\n')[:5]
        content_preview = ' '.join(first_lines)[:100]

        if document_type != DocumentType.UNKNOWN.value:
            return f"这是一份{document_type}文档。{content_preview}..."
        else:
            return f"文档内容预览：{content_preview}..."

    def _extract_key_fields(
        self,
        text: str,
        document_type: str,
        custom_fields: Optional[List[str]] = None
    ) -> Dict[str, str]:
        """提取关键字段"""
        default_fields = self._get_default_fields(document_type)
        fields_to_extract = custom_fields if custom_fields else default_fields

        try:
            fields_desc = "、".join(fields_to_extract)

            prompt = f"""请从以下文档中提取关键信息。

文档类型：{document_type}

文档内容：
{text[:3000]}

请提取以下字段：{fields_desc}

返回 JSON 格式：
{{
    "字段名1": "值1",
    "字段名2": "值2"
}}

注意：
1. 只返回 JSON，不要其他内容
2. 如果某个字段无法提取，可以跳过
3. 保持原始格式（如日期、金额等）"""

            response = self._client.post(
                self.llm_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": "qwen-turbo",
                    "messages": [
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.1,
                    "max_tokens": 500
                }
            )

            if response.status_code == 200:
                result = response.json()
                content = result.get("choices", [{}])[0].get("message", {}).get("content", "")

                json_match = re.search(r'\{[\s\S]*\}', content)
                if json_match:
                    return json.loads(json_match.group())

            return self._extract_fields_by_regex(text, document_type)

        except Exception:
            return self._extract_fields_by_regex(text, document_type)

    def _get_default_fields(self, document_type: str) -> List[str]:
        """获取文档类型的默认提取字段"""
        field_mapping = {
            DocumentType.INVOICE.value: [
                "发票类型", "发票代码", "发票号码", "开票日期",
                "购买方名称", "销售方名称", "金额", "税额", "价税合计"
            ],
            DocumentType.ID_CARD.value: [
                "姓名", "性别", "民族", "出生日期", "住址", "公民身份号码"
            ],
            DocumentType.CONTRACT.value: [
                "合同名称", "合同编号", "甲方", "乙方", "签订日期",
                "合同金额", "交付时间"
            ],
            DocumentType.NOTICE.value: [
                "标题", "发布单位", "日期", "主要内容", "参会人员", "地点"
            ],
            DocumentType.REPORT.value: [
                "标题", "报告单位", "报告日期", "主要内容", "结论"
            ],
            DocumentType.FORM.value: [
                "表单名称", "姓名", "联系方式", "日期", "主要内容"
            ],
            DocumentType.LETTER.value: [
                "信函类型", "发函单位", "收函单位", "日期", "主要内容"
            ]
        }

        return field_mapping.get(document_type, ["标题", "日期", "主要内容"])

    def _extract_fields_by_regex(self, text: str, document_type: str) -> Dict[str, str]:
        """使用正则表达式提取字段（后备方案）"""
        fields = {}

        patterns = {
            "日期": [
                r'(\d{4}[-年]\d{1,2}[-月]\d{1,2}[日]?)',
                r'(\d{4}/\d{1,2}/\d{1,2})'
            ],
            "金额": [
                r'[金额总计][:：]\s*([\d,\.]+)',
                r'([\d,\.]+)\s*[元]'
            ],
            "电话": [
                r'(电话|联系方式|联系电话)[:：]\s*([\d-]+)',
                r'((?:\d{3,4}-)?\d{7,8})'
            ],
            "身份证号": [
                r'(公民身份号码|身份证号)[:：]\s*(\d{17}[\dXx])'
            ]
        }

        for field_name, pattern_list in patterns.items():
            for pattern in pattern_list:
                match = re.search(pattern, text)
                if match:
                    fields[field_name] = match.group(1) if match.lastindex == 1 else match.group(2)
                    break

        return fields

    def _calculate_confidence(
        self,
        text: str,
        key_fields: Dict[str, str]
    ) -> Dict[str, float]:
        """计算置信度分数"""
        confidence = {}

        text_length = len(text.strip())
        if text_length > 500:
            confidence["summary"] = 0.95
        elif text_length > 200:
            confidence["summary"] = 0.90
        elif text_length > 50:
            confidence["summary"] = 0.80
        else:
            confidence["summary"] = 0.60

        noise_indicators = ['[模糊]', '[无法识别]', '???', '***', '□', '■']
        noise_count = sum(text.count(indicator) for indicator in noise_indicators)
        if noise_count > 5:
            confidence["summary"] *= 0.7
        elif noise_count > 0:
            confidence["summary"] *= 0.9

        for field_name, field_value in key_fields.items():
            if not field_value or field_value == "无法提取":
                confidence[field_name] = 0.3
            elif len(field_value) < 2:
                confidence[field_name] = 0.5
            elif any(indicator in field_value for indicator in noise_indicators):
                confidence[field_name] = 0.6
            else:
                confidence[field_name] = 0.85 + (0.1 * min(len(field_value) / 20, 1))

        return confidence

    def batch_analyze(
        self,
        file_paths: List[str],
        extract_key_fields: bool = True
    ) -> List[OCRResult]:
        """
        批量分析文档

        Args:
            file_paths (List[str]): 文件路径列表
            extract_key_fields (bool): 是否提取关键字段

        Returns:
            List[OCRResult]: 分析结果列表
        """
        results = []
        for file_path in file_paths:
            result = self.analyze(file_path, extract_key_fields)
            results.append(result)
        return results

    def get_supported_formats(self) -> Dict[str, List[str]]:
        """
        获取支持的文件格式

        Returns:
            Dict[str, List[str]]: 支持的格式列表
        """
        return {
            # ?????????????????????????????????
            "image": list(self.SUPPORTED_IMAGE_FORMATS),
            "document": list(self.SUPPORTED_DOC_FORMATS),
            "image_formats": list(self.SUPPORTED_IMAGE_FORMATS),
            "document_formats": list(self.SUPPORTED_DOC_FORMATS),
        }



_SHARED_ANALYZERS: Dict[Tuple[str, float], OCRAnalyzer] = {}


def get_ocr_analyzer(
    api_key: Optional[str] = None,
    timeout: float = 60.0,
) -> OCRAnalyzer:
    """
    ????? OCRAnalyzer ???

    ??? `api_key + timeout` ???????? AgentTeacher ????
    ??????? OCR ????????????????
    """
    resolved_api_key = api_key or os.getenv("DASHSCOPE_API_KEY")
    cache_key = (resolved_api_key or "", float(timeout))

    if cache_key not in _SHARED_ANALYZERS:
        _SHARED_ANALYZERS[cache_key] = OCRAnalyzer(
            api_key=resolved_api_key,
            timeout=timeout,
        )

    return _SHARED_ANALYZERS[cache_key]
