"""
🚦 Traffic Violation Multimodal AI - FastAPI Backend
====================================================
API chính xử lý ảnh/PDF vi phạm giao thông.
Kết hợp VLM (Ollama) + OCR (PaddleOCR) + RAG (ChromaDB).
"""

import os
import uuid
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from fastapi import FastAPI, File, UploadFile, HTTPException, Form, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from vlm_service import VisionAnalyzer
from ocr_service import LicensePlateOCR
from pdf_service import PDFProcessor

# ============================================
# Logging Configuration
# ============================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("traffic-backend")

# ============================================
# Environment Variables
# ============================================
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
VLM_MODEL = os.getenv("VLM_MODEL", "llama3.2-vision")
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "/app/uploads"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# ============================================
# Initialize Services
# ============================================
vlm_service = VisionAnalyzer(ollama_base_url=OLLAMA_BASE_URL, model=VLM_MODEL)
ocr_service = LicensePlateOCR()
pdf_service = PDFProcessor()

# ============================================
# FastAPI App
# ============================================
app = FastAPI(
    title="🚦 Traffic Violation AI - API",
    description="""
    API phân tích vi phạm giao thông đường bộ Việt Nam.
    
    **Tính năng:**
    - 📸 Phân tích ảnh vi phạm giao thông bằng Vision Language Model
    - 🔍 OCR nhận diện biển số xe Việt Nam
    - 📄 Trích xuất và phân tích PDF bằng chứng vi phạm
    - 💬 Hỏi đáp về hình ảnh giao thông
    """,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS - cho phép Flowise và Frontend kết nối
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================
# Pydantic Models
# ============================================
class AnalysisResponse(BaseModel):
    request_id: str
    status: str
    timestamp: str
    vlm_analysis: Optional[dict] = None
    ocr_results: Optional[dict] = None
    combined_summary: Optional[str] = None
    error: Optional[str] = None


class QuestionRequest(BaseModel):
    question: str


# ============================================
# Helper Functions
# ============================================
def read_image_bytes(file_bytes: bytes) -> np.ndarray:
    """Đọc bytes thành OpenCV image."""
    nparr = np.frombuffer(file_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Không thể đọc file ảnh. Hãy kiểm tra format (JPEG/PNG).")
    return img


def generate_combined_summary(vlm_result: dict, ocr_plates: list) -> str:
    """Tạo tóm tắt kết hợp từ VLM và OCR."""
    summary_parts = []

    # Thông tin từ VLM
    analysis = vlm_result.get("analysis", {})
    if isinstance(analysis, dict) and "vi_pham" in analysis:
        vi_pham = analysis["vi_pham"]
        phuong_tien = analysis.get("phuong_tien", {})

        summary_parts.append(f"📍 **Phương tiện:** {phuong_tien.get('loai', 'N/A')} - {phuong_tien.get('mau_sac', 'N/A')}")

        if vi_pham.get("co_vi_pham"):
            loi = ", ".join(vi_pham.get("loai_vi_pham", []))
            summary_parts.append(f"⚠️ **Vi phạm phát hiện:** {loi}")
            summary_parts.append(f"📝 **Chi tiết:** {vi_pham.get('mo_ta_chi_tiet', 'N/A')}")
            summary_parts.append(f"🔴 **Mức độ:** {vi_pham.get('muc_do', 'N/A')}")
        else:
            summary_parts.append("✅ **Không phát hiện vi phạm giao thông**")

    # Thông tin biển số từ OCR
    if ocr_plates:
        plates_str = ", ".join([p["plate_number"] for p in ocr_plates])
        summary_parts.append(f"🔢 **Biển số xe (OCR):** {plates_str}")

    if not summary_parts:
        summary_parts.append("⚠️ Không thể phân tích hình ảnh. Vui lòng thử lại.")

    return "\n".join(summary_parts)


# ============================================
# API Endpoints
# ============================================

@app.get("/health")
async def health_check():
    """Kiểm tra trạng thái các service."""
    vlm_ok = await vlm_service.check_model_available()
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "services": {
            "vlm": {
                "status": "ready" if vlm_ok else "model_not_found",
                "model": VLM_MODEL,
                "ollama_url": OLLAMA_BASE_URL
            },
            "ocr": {"status": "ready"},
            "pdf": {"status": "ready"}
        }
    }


@app.post("/analyze-image", response_model=AnalysisResponse)
async def analyze_image(
    file: UploadFile = File(..., description="Ảnh vi phạm giao thông (JPEG/PNG)"),
    include_ocr: bool = Query(True, description="Bao gồm OCR biển số xe"),
    include_vlm: bool = Query(True, description="Bao gồm phân tích VLM"),
):
    """
    🔍 Phân tích ảnh vi phạm giao thông.
    
    Pipeline:
    1. OCR → Nhận diện biển số xe (PaddleOCR)
    2. VLM → Phân tích tình huống vi phạm (Ollama Vision)
    3. Kết hợp → Tóm tắt kết quả
    """
    request_id = str(uuid.uuid4())[:8]
    logger.info(f"[{request_id}] Analyzing image: {file.filename}")

    # Validate file type
    allowed_types = ["image/jpeg", "image/png", "image/jpg", "image/webp"]
    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=f"File type '{file.content_type}' không được hỗ trợ. Chỉ chấp nhận: {allowed_types}"
        )

    try:
        file_bytes = await file.read()

        # Lưu file upload
        save_path = UPLOAD_DIR / f"{request_id}_{file.filename}"
        with open(save_path, "wb") as f:
            f.write(file_bytes)

        results = {
            "vlm_analysis": None,
            "ocr_results": None,
        }

        # ---- Step 1: OCR biển số xe ----
        if include_ocr:
            logger.info(f"[{request_id}] Running OCR...")
            img_cv = read_image_bytes(file_bytes)
            plates = ocr_service.detect_license_plates(img_cv)
            all_text = ocr_service.extract_all_text(img_cv)
            results["ocr_results"] = {
                "license_plates": plates,
                "all_text_detected": all_text,
                "plate_count": len(plates)
            }
            logger.info(f"[{request_id}] OCR found {len(plates)} plates")

        # ---- Step 2: VLM phân tích vi phạm ----
        if include_vlm:
            logger.info(f"[{request_id}] Running VLM analysis...")
            vlm_result = await vlm_service.analyze_traffic_image(file_bytes)
            results["vlm_analysis"] = vlm_result
            logger.info(f"[{request_id}] VLM analysis: {vlm_result.get('status')}")

        # ---- Step 3: Tổng hợp ----
        combined_summary = generate_combined_summary(
            results.get("vlm_analysis", {}),
            results.get("ocr_results", {}).get("license_plates", [])
        )

        return AnalysisResponse(
            request_id=request_id,
            status="success",
            timestamp=datetime.now().isoformat(),
            vlm_analysis=results["vlm_analysis"],
            ocr_results=results["ocr_results"],
            combined_summary=combined_summary,
        )

    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"[{request_id}] Error: {e}", exc_info=True)
        return AnalysisResponse(
            request_id=request_id,
            status="error",
            timestamp=datetime.now().isoformat(),
            error=str(e),
        )


@app.post("/analyze-pdf")
async def analyze_pdf(
    file: UploadFile = File(..., description="File PDF bằng chứng vi phạm"),
    max_pages: int = Query(5, description="Số trang tối đa phân tích"),
):
    """
    📄 Phân tích file PDF chứa bằng chứng vi phạm giao thông.
    
    Pipeline:
    1. Trích xuất ảnh nhúng trong PDF
    2. Nếu không có ảnh → Render trang PDF thành ảnh
    3. Phân tích từng ảnh bằng VLM + OCR
    """
    request_id = str(uuid.uuid4())[:8]
    logger.info(f"[{request_id}] Analyzing PDF: {file.filename}")

    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Chỉ chấp nhận file PDF")

    try:
        pdf_bytes = await file.read()

        # Lưu file
        save_path = UPLOAD_DIR / f"{request_id}_{file.filename}"
        with open(save_path, "wb") as f:
            f.write(pdf_bytes)

        # Lấy thông tin PDF
        pdf_info = pdf_service.get_pdf_info(pdf_bytes)
        logger.info(f"[{request_id}] PDF info: {pdf_info}")

        # Trích xuất text (nếu có)
        text_pages = pdf_service.extract_text_from_pdf(pdf_bytes)

        # Trích xuất ảnh
        images = pdf_service.extract_images_from_pdf(pdf_bytes)

        # Nếu không có ảnh nhúng, render trang thành ảnh
        if not images:
            logger.info(f"[{request_id}] No embedded images, rendering pages...")
            page_images = pdf_service.render_pages_as_images(pdf_bytes, dpi=200)
            images = page_images[:max_pages]

        # Phân tích từng ảnh
        page_analyses = []
        for i, img_data in enumerate(images[:max_pages]):
            img_bytes = img_data["image_bytes"]
            logger.info(f"[{request_id}] Analyzing image {i+1}/{min(len(images), max_pages)}")

            # VLM analysis
            vlm_result = await vlm_service.analyze_traffic_image(img_bytes)

            # OCR
            try:
                img_cv = read_image_bytes(img_bytes)
                plates = ocr_service.detect_license_plates(img_cv)
            except Exception:
                plates = []

            page_analyses.append({
                "page_number": img_data.get("page_number", i + 1),
                "image_size": f"{img_data.get('width', 'N/A')}x{img_data.get('height', 'N/A')}",
                "vlm_analysis": vlm_result,
                "license_plates": plates,
            })

        return {
            "request_id": request_id,
            "status": "success",
            "timestamp": datetime.now().isoformat(),
            "pdf_info": {
                "total_pages": pdf_info.get("total_pages"),
                "total_images": pdf_info.get("total_images"),
                "has_text": pdf_info.get("has_text"),
            },
            "extracted_text": text_pages,
            "page_analyses": page_analyses,
            "total_analyzed": len(page_analyses),
        }

    except Exception as e:
        logger.error(f"[{request_id}] PDF analysis error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ask-about-image")
async def ask_about_image(
    file: UploadFile = File(..., description="Ảnh giao thông"),
    question: str = Form(..., description="Câu hỏi về ảnh"),
):
    """
    💬 Hỏi đáp về hình ảnh giao thông.
    
    VD: "Xe này phạm luật gì?", "Biển số xe là gì?", "Có mấy xe trong ảnh?"
    """
    request_id = str(uuid.uuid4())[:8]
    logger.info(f"[{request_id}] Question: {question}")

    try:
        file_bytes = await file.read()
        result = await vlm_service.answer_question_with_image(file_bytes, question)

        # Bổ sung OCR nếu câu hỏi liên quan biển số
        plates = []
        plate_keywords = ["biển số", "biển xe", "plate", "số xe", "biển kiểm soát"]
        if any(kw in question.lower() for kw in plate_keywords):
            img_cv = read_image_bytes(file_bytes)
            plates = ocr_service.detect_license_plates(img_cv)

        return {
            "request_id": request_id,
            "status": "success",
            "question": question,
            "answer": result.get("answer", result.get("description", "")),
            "license_plates": plates if plates else None,
            "model": result.get("model"),
        }

    except Exception as e:
        logger.error(f"[{request_id}] QA error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ocr-only")
async def ocr_only(
    file: UploadFile = File(..., description="Ảnh chứa biển số xe"),
):
    """
    🔢 Chỉ trích xuất biển số xe bằng OCR (không dùng VLM).
    Nhanh hơn, phù hợp khi chỉ cần đọc biển số.
    """
    try:
        file_bytes = await file.read()
        img_cv = read_image_bytes(file_bytes)

        plates = ocr_service.detect_license_plates(img_cv)
        all_text = ocr_service.extract_all_text(img_cv)

        return {
            "status": "success",
            "license_plates": plates,
            "all_text": all_text,
            "plate_count": len(plates),
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# Startup Event
# ============================================
@app.on_event("startup")
async def startup_event():
    """Khởi tạo và kiểm tra services khi server start."""
    logger.info("=" * 60)
    logger.info("🚦 Traffic Violation AI Backend Starting...")
    logger.info(f"   Ollama URL: {OLLAMA_BASE_URL}")
    logger.info(f"   VLM Model: {VLM_MODEL}")
    logger.info(f"   Upload Dir: {UPLOAD_DIR}")
    logger.info("=" * 60)

    # Check VLM availability
    vlm_ok = await vlm_service.check_model_available()
    if vlm_ok:
        logger.info(f"✅ VLM model '{VLM_MODEL}' is ready")
    else:
        logger.warning(f"⚠️ VLM model '{VLM_MODEL}' not found on Ollama!")
        logger.warning(f"   Run: ollama pull {VLM_MODEL}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
