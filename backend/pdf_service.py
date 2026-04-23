"""
PDF Service - Trích xuất ảnh và text từ file PDF.
Sử dụng PyMuPDF (fitz) để xử lý PDF chứa bằng chứng vi phạm giao thông.
"""

import fitz  # PyMuPDF
import io
import logging
from typing import Optional
from PIL import Image

logger = logging.getLogger(__name__)


class PDFProcessor:
    """Xử lý file PDF: trích xuất ảnh, text, và chuyển page thành ảnh."""

    def __init__(self):
        logger.info("PDFProcessor initialized")

    def extract_images_from_pdf(self, pdf_bytes: bytes) -> list[dict]:
        """
        Trích xuất tất cả ảnh nhúng trong PDF.
        
        Returns:
            List[dict] với: page_number, image_bytes, width, height, format
        """
        images = []
        try:
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                image_list = page.get_images(full=True)
                
                for img_index, img_info in enumerate(image_list):
                    xref = img_info[0]
                    try:
                        base_image = doc.extract_image(xref)
                        image_bytes = base_image["image"]
                        image_ext = base_image["ext"]
                        width = base_image["width"]
                        height = base_image["height"]
                        
                        # Chỉ lấy ảnh có kích thước đáng kể (> 100x100)
                        if width > 100 and height > 100:
                            images.append({
                                "page_number": page_num + 1,
                                "image_index": img_index + 1,
                                "image_bytes": image_bytes,
                                "width": width,
                                "height": height,
                                "format": image_ext,
                                "size_kb": len(image_bytes) / 1024
                            })
                    except Exception as e:
                        logger.warning(f"Cannot extract image {img_index} from page {page_num}: {e}")
                        continue
            
            doc.close()
            logger.info(f"Extracted {len(images)} images from PDF ({len(doc)} pages)")
            
        except Exception as e:
            logger.error(f"PDF image extraction error: {e}")
            
        return images

    def render_pages_as_images(self, pdf_bytes: bytes, dpi: int = 200) -> list[dict]:
        """
        Chuyển đổi mỗi trang PDF thành ảnh (screenshot toàn trang).
        Hữu ích khi PDF chứa ảnh chụp vi phạm dạng scan/print.
        
        Args:
            pdf_bytes: Raw bytes của file PDF
            dpi: Độ phân giải (default 200 DPI, đủ cho OCR)
            
        Returns:
            List[dict] với: page_number, image_bytes, width, height
        """
        page_images = []
        try:
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            zoom = dpi / 72  # 72 DPI là mặc định của PDF
            matrix = fitz.Matrix(zoom, zoom)
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                pix = page.get_pixmap(matrix=matrix)
                
                # Chuyển thành PNG bytes
                img_bytes = pix.tobytes("png")
                
                page_images.append({
                    "page_number": page_num + 1,
                    "image_bytes": img_bytes,
                    "width": pix.width,
                    "height": pix.height,
                    "format": "png"
                })
            
            doc.close()
            logger.info(f"Rendered {len(page_images)} pages as images at {dpi} DPI")
            
        except Exception as e:
            logger.error(f"PDF page rendering error: {e}")
            
        return page_images

    def extract_text_from_pdf(self, pdf_bytes: bytes) -> list[dict]:
        """
        Trích xuất text từ PDF (nếu PDF có text layer).
        
        Returns:
            List[dict] với: page_number, text
        """
        pages = []
        try:
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                text = page.get_text("text")
                
                if text.strip():
                    pages.append({
                        "page_number": page_num + 1,
                        "text": text.strip()
                    })
            
            doc.close()
            
        except Exception as e:
            logger.error(f"PDF text extraction error: {e}")
            
        return pages

    def get_pdf_info(self, pdf_bytes: bytes) -> dict:
        """Lấy thông tin tổng quan về file PDF."""
        try:
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            
            info = {
                "total_pages": len(doc),
                "metadata": doc.metadata,
                "has_images": False,
                "total_images": 0,
                "has_text": False,
            }
            
            total_images = 0
            for page_num in range(len(doc)):
                page = doc[page_num]
                images = page.get_images(full=True)
                total_images += len(images)
                
                if page.get_text("text").strip():
                    info["has_text"] = True
            
            info["total_images"] = total_images
            info["has_images"] = total_images > 0
            
            doc.close()
            return info
            
        except Exception as e:
            logger.error(f"PDF info extraction error: {e}")
            return {"error": str(e)}
