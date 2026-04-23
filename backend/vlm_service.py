"""
VLM Service - Gọi Ollama Vision Language Model để phân tích ảnh vi phạm giao thông.
Sử dụng model llama3.2-vision hoặc tương đương qua Ollama REST API.
"""

import base64
import httpx
import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ============================================
# Prompt chuyên biệt cho phân tích vi phạm GT
# ============================================
TRAFFIC_ANALYSIS_PROMPT = """Bạn là chuyên gia phân tích vi phạm giao thông đường bộ Việt Nam.
Hãy phân tích hình ảnh này một cách chi tiết và trả lời bằng JSON với các trường sau:

{
  "phuong_tien": {
    "loai": "ô tô / xe máy / xe tải / xe buýt / xe đạp / khác",
    "mau_sac": "màu xe",
    "bien_so": "biển số nếu đọc được, hoặc 'không rõ'",
    "mo_ta": "mô tả ngắn về phương tiện"
  },
  "vi_pham": {
    "co_vi_pham": true/false,
    "loai_vi_pham": ["danh sách các lỗi vi phạm phát hiện được"],
    "mo_ta_chi_tiet": "mô tả chi tiết tình huống vi phạm",
    "muc_do": "nhẹ / trung bình / nghiêm trọng / rất nghiêm trọng"
  },
  "boi_canh": {
    "dia_diem": "mô tả vị trí/đường phố nếu nhận diện được",
    "thoi_gian": "ban ngày / ban đêm / hoàng hôn",
    "dieu_kien": "trời nắng / mưa / sương mù / bình thường",
    "co_den_tin_hieu": true/false,
    "co_vach_ke_duong": true/false
  },
  "do_tin_cay": "cao / trung bình / thấp - đánh giá độ tin cậy của phân tích"
}

Các loại vi phạm phổ biến cần chú ý:
- Vượt đèn đỏ
- Đi ngược chiều
- Không đội mũ bảo hiểm (xe máy)
- Đi sai làn đường
- Dừng/đỗ xe sai quy định
- Chở quá số người quy định
- Vượt quá tốc độ
- Không thắt dây an toàn (ô tô)
- Sử dụng điện thoại khi lái xe
- Đi xe trên vỉa hè
- Không có gương chiếu hậu
- Chở hàng cồng kềnh

CHỈ trả lời bằng JSON, không thêm text khác."""


GENERAL_IMAGE_PROMPT = """Bạn là trợ lý AI phân tích hình ảnh giao thông.
Hãy mô tả chi tiết những gì bạn thấy trong hình ảnh này, tập trung vào:
1. Các phương tiện giao thông
2. Biển báo, đèn tín hiệu
3. Tình trạng giao thông
4. Bất kỳ vi phạm giao thông nào (nếu có)
5. Biển số xe (nếu đọc được)

Trả lời bằng tiếng Việt."""


class VisionAnalyzer:
    """Service gọi Ollama VLM API để phân tích ảnh giao thông."""

    def __init__(self, ollama_base_url: str = "http://localhost:11434", model: str = "llama3.2-vision"):
        self.base_url = ollama_base_url.rstrip("/")
        self.model = model
        self.timeout = httpx.Timeout(120.0, connect=30.0)  # VLM cần thời gian dài
        logger.info(f"VisionAnalyzer initialized: model={model}, url={self.base_url}")

    def encode_image_to_base64(self, image_bytes: bytes) -> str:
        """Encode ảnh sang base64 string cho Ollama API."""
        return base64.b64encode(image_bytes).decode("utf-8")

    def encode_image_file(self, image_path: str) -> str:
        """Đọc file ảnh và encode sang base64."""
        with open(image_path, "rb") as f:
            return self.encode_image_to_base64(f.read())

    async def analyze_traffic_image(self, image_bytes: bytes) -> dict:
        """
        Phân tích ảnh vi phạm giao thông bằng VLM.
        
        Args:
            image_bytes: Raw bytes của ảnh
            
        Returns:
            dict với kết quả phân tích JSON
        """
        image_b64 = self.encode_image_to_base64(image_bytes)

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": TRAFFIC_ANALYSIS_PROMPT,
                    "images": [image_b64]
                }
            ],
            "stream": False,
            "options": {
                "temperature": 0.1,  # Giảm randomness cho kết quả chính xác
                "num_predict": 2048
            }
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json=payload
                )
                response.raise_for_status()

            result = response.json()
            content = result.get("message", {}).get("content", "")

            # Parse JSON từ response
            parsed = self._extract_json(content)
            return {
                "status": "success",
                "analysis": parsed,
                "raw_response": content,
                "model": self.model
            }

        except httpx.TimeoutException:
            logger.error("VLM request timeout")
            return {
                "status": "error",
                "error": "Timeout - Model đang xử lý quá lâu. Hãy thử lại.",
                "model": self.model
            }
        except httpx.ConnectError:
            logger.error(f"Cannot connect to Ollama at {self.base_url}")
            return {
                "status": "error",
                "error": f"Không thể kết nối Ollama tại {self.base_url}. Hãy chắc chắn Ollama đang chạy.",
                "model": self.model
            }
        except Exception as e:
            logger.error(f"VLM analysis error: {e}")
            return {
                "status": "error",
                "error": str(e),
                "model": self.model
            }

    async def describe_image(self, image_bytes: bytes) -> dict:
        """Mô tả tổng quát hình ảnh giao thông (không yêu cầu JSON)."""
        image_b64 = self.encode_image_to_base64(image_bytes)

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": GENERAL_IMAGE_PROMPT,
                    "images": [image_b64]
                }
            ],
            "stream": False,
            "options": {
                "temperature": 0.3,
                "num_predict": 1024
            }
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json=payload
                )
                response.raise_for_status()

            result = response.json()
            content = result.get("message", {}).get("content", "")

            return {
                "status": "success",
                "description": content,
                "model": self.model
            }
        except Exception as e:
            logger.error(f"Image description error: {e}")
            return {"status": "error", "error": str(e)}

    async def answer_question_with_image(self, image_bytes: bytes, question: str) -> dict:
        """Trả lời câu hỏi cụ thể về hình ảnh."""
        image_b64 = self.encode_image_to_base64(image_bytes)

        prompt = f"""Hãy trả lời câu hỏi sau về hình ảnh giao thông này bằng tiếng Việt:

Câu hỏi: {question}

Trả lời chi tiết và chính xác."""

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [image_b64]
                }
            ],
            "stream": False,
            "options": {
                "temperature": 0.2,
                "num_predict": 1024
            }
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json=payload
                )
                response.raise_for_status()

            result = response.json()
            content = result.get("message", {}).get("content", "")

            return {
                "status": "success",
                "answer": content,
                "model": self.model
            }
        except Exception as e:
            logger.error(f"QA error: {e}")
            return {"status": "error", "error": str(e)}

    async def check_model_available(self) -> bool:
        """Kiểm tra model VLM có sẵn trên Ollama không."""
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(10.0)) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                if response.status_code == 200:
                    models = response.json().get("models", [])
                    model_names = [m.get("name", "") for m in models]
                    # Kiểm tra cả tên đầy đủ và tên ngắn
                    return any(self.model in name for name in model_names)
            return False
        except Exception:
            return False

    def _extract_json(self, text: str) -> dict:
        """Trích xuất JSON từ response text của VLM."""
        # Thử parse trực tiếp
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Tìm JSON block trong markdown code fence
        import re
        json_pattern = r'```(?:json)?\s*\n?([\s\S]*?)\n?```'
        matches = re.findall(json_pattern, text)
        for match in matches:
            try:
                return json.loads(match.strip())
            except json.JSONDecodeError:
                continue

        # Tìm JSON bằng cách tìm { ... }
        brace_start = text.find('{')
        brace_end = text.rfind('}')
        if brace_start != -1 and brace_end != -1:
            try:
                return json.loads(text[brace_start:brace_end + 1])
            except json.JSONDecodeError:
                pass

        # Fallback: trả về raw text trong dict
        return {"raw_text": text, "parse_error": "Không thể parse JSON từ VLM response"}
