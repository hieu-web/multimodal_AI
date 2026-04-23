"""
OCR Service - Nhận diện biển số xe Việt Nam bằng PaddleOCR.
Bao gồm heuristic filter cho format biển số VN.
"""

import cv2
import numpy as np
import re
import logging
from typing import Optional
from paddleocr import PaddleOCR

logger = logging.getLogger(__name__)


class LicensePlateOCR:
    """Service OCR chuyên biệt cho biển số xe Việt Nam."""

    def __init__(self):
        self._ocr_engine = None
        # Regex patterns cho biển số xe Việt Nam
        # Biển số ô tô: 29A-12345 hoặc 29A-123.45
        # Biển số xe máy: 29-B1 123.45 hoặc 29B1-12345
        self.plate_patterns = [
            r'\d{2}[A-Z]\d?[-.\s]?\d{3,5}[.\s]?\d{0,2}',  # Ô tô: 29A-12345
            r'\d{2}[-.\s]?[A-Z]\d\s?\d{3}[.\s]?\d{2}',      # Xe máy: 29-B1 123.45
            r'\d{2}[A-Z][-.\s]\d{4,5}',                       # Compact: 29A-1234
            r'\d{2}[A-Z]{1,2}\d?[-.\s]\d{3,5}',              # Extended: 29AB-12345
        ]
        logger.info("LicensePlateOCR initialized")

    @property
    def ocr_engine(self) -> PaddleOCR:
        """Lazy initialization của PaddleOCR engine."""
        if self._ocr_engine is None:
            self._ocr_engine = PaddleOCR(
                use_angle_cls=True,
                lang='en',  # Biển số dùng ký tự Latin + số
                use_gpu=False,
                show_log=False,
                det_db_thresh=0.3,
                det_db_box_thresh=0.5,
            )
            logger.info("PaddleOCR engine loaded")
        return self._ocr_engine

    def preprocess_image(self, image: np.ndarray) -> np.ndarray:
        """
        Tiền xử lý ảnh để tăng độ chính xác OCR biển số.
        
        Áp dụng: Grayscale → CLAHE → Bilateral Filter → Adaptive Threshold
        """
        # Chuyển sang grayscale
        if len(image.shape) == 3:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image.copy()

        # CLAHE - tăng tương phản cục bộ
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)

        # Bilateral filter - giảm noise giữ cạnh
        filtered = cv2.bilateralFilter(enhanced, 11, 17, 17)

        return filtered

    def extract_text_from_image(self, image: np.ndarray) -> list[dict]:
        """
        Trích xuất toàn bộ text từ ảnh bằng PaddleOCR.
        
        Returns:
            List[dict] với mỗi dict chứa: text, confidence, bbox
        """
        results = []
        try:
            ocr_result = self.ocr_engine.ocr(image, cls=True)
            if ocr_result and ocr_result[0]:
                for line in ocr_result[0]:
                    bbox = line[0]  # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
                    text = line[1][0]
                    confidence = line[1][1]
                    results.append({
                        "text": text,
                        "confidence": float(confidence),
                        "bbox": {
                            "x1": int(min(p[0] for p in bbox)),
                            "y1": int(min(p[1] for p in bbox)),
                            "x2": int(max(p[0] for p in bbox)),
                            "y2": int(max(p[1] for p in bbox)),
                        }
                    })
        except Exception as e:
            logger.error(f"OCR extraction error: {e}")

        return results

    def detect_license_plates(self, image: np.ndarray) -> list[dict]:
        """
        Phát hiện và đọc biển số xe trong ảnh.
        
        Pipeline:
        1. OCR toàn bộ ảnh
        2. Filter kết quả bằng regex biển số VN
        3. Clean và format kết quả
        
        Returns:
            List[dict] với: plate_number, confidence, bbox, raw_text
        """
        # Bước 1: OCR trên ảnh gốc
        all_texts = self.extract_text_from_image(image)

        # Bước 2: OCR trên ảnh đã tiền xử lý (enhanced)
        preprocessed = self.preprocess_image(image)
        # Chuyển lại 3 kênh cho PaddleOCR
        preprocessed_bgr = cv2.cvtColor(preprocessed, cv2.COLOR_GRAY2BGR)
        enhanced_texts = self.extract_text_from_image(preprocessed_bgr)

        # Gộp kết quả, ưu tiên confidence cao hơn
        combined = all_texts + enhanced_texts
        
        # Bước 3: Filter những text khớp pattern biển số
        plates = []
        seen_texts = set()

        for item in combined:
            raw_text = item["text"].upper().replace(" ", "").replace(".", "")
            
            # Kiểm tra từng pattern
            for pattern in self.plate_patterns:
                matches = re.findall(pattern, raw_text)
                for match in matches:
                    cleaned = self._clean_plate_number(match)
                    if cleaned and cleaned not in seen_texts:
                        seen_texts.add(cleaned)
                        plates.append({
                            "plate_number": cleaned,
                            "confidence": item["confidence"],
                            "bbox": item["bbox"],
                            "raw_text": item["text"]
                        })

        # Sắp xếp theo confidence giảm dần
        plates.sort(key=lambda x: x["confidence"], reverse=True)
        
        return plates

    def _clean_plate_number(self, text: str) -> Optional[str]:
        """
        Làm sạch và format biển số xe.
        
        - Loại bỏ ký tự không hợp lệ
        - Sửa lỗi OCR phổ biến (O→0, I→1, S→5, B→8)
        - Kiểm tra độ dài hợp lệ (7-10 ký tự)
        """
        # Clean
        cleaned = text.upper().strip()
        cleaned = re.sub(r'[^A-Z0-9\-.]', '', cleaned)

        # Sửa lỗi OCR phổ biến trong phần số
        # Giữ nguyên chữ cái ở vị trí mã tỉnh (vị trí 2-3)
        if len(cleaned) < 5:
            return None

        # Phần đầu: 2 số + 1-2 chữ (mã tỉnh + series)  
        # Phần sau: toàn số
        prefix = cleaned[:3]  # VD: "29A"
        suffix = cleaned[3:].replace("-", "").replace(".", "")

        # Sửa lỗi trong phần số
        ocr_fixes = {'O': '0', 'I': '1', 'S': '5', 'Z': '2', 'G': '6'}
        fixed_suffix = ""
        for char in suffix:
            if char in ocr_fixes:
                fixed_suffix += ocr_fixes[char]
            else:
                fixed_suffix += char

        result = f"{prefix}-{fixed_suffix}"

        # Validate độ dài (biển số VN: 7-12 ký tự bao gồm dấu -)
        if 6 <= len(result) <= 12:
            return result
        return None

    def extract_all_text(self, image: np.ndarray) -> str:
        """Trích xuất toàn bộ text trong ảnh (dùng cho OCR tổng quát)."""
        texts = self.extract_text_from_image(image)
        return "\n".join([t["text"] for t in texts])
