"""
🚦 Traffic Violation AI - Gradio Frontend
==========================================
Giao diện người dùng đẹp kết nối với Backend API.
Cho phép upload ảnh/PDF và chat hỏi đáp.
"""

import os
import json
import httpx
import gradio as gr
from datetime import datetime

# ============================================
# Configuration
# ============================================
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8080")
TIMEOUT = httpx.Timeout(180.0, connect=30.0)

# ============================================
# API Client Functions
# ============================================

def analyze_image(image, include_ocr=True, include_vlm=True):
    """Gửi ảnh đến Backend API để phân tích vi phạm."""
    if image is None:
        return "⚠️ Vui lòng upload ảnh!", "", "{}"

    try:
        # Gradio trả về filepath khi type="filepath"
        with open(image, "rb") as f:
            files = {"file": (os.path.basename(image), f, "image/jpeg")}
            params = {
                "include_ocr": str(include_ocr).lower(),
                "include_vlm": str(include_vlm).lower(),
            }

            with httpx.Client(timeout=TIMEOUT) as client:
                response = client.post(
                    f"{BACKEND_URL}/analyze-image",
                    files=files,
                    params=params,
                )
                response.raise_for_status()

        result = response.json()

        # Format summary
        summary = result.get("combined_summary", "Không có kết quả")

        # Format VLM details
        vlm_details = ""
        vlm_data = result.get("vlm_analysis", {})
        if vlm_data and vlm_data.get("status") == "success":
            analysis = vlm_data.get("analysis", {})
            if isinstance(analysis, dict):
                vlm_details = json.dumps(analysis, ensure_ascii=False, indent=2)
            else:
                vlm_details = str(analysis)

        # Format OCR details
        ocr_details = ""
        ocr_data = result.get("ocr_results", {})
        if ocr_data:
            plates = ocr_data.get("license_plates", [])
            if plates:
                ocr_details += "🔢 **Biển số phát hiện:**\n"
                for p in plates:
                    ocr_details += f"  - `{p['plate_number']}` (độ tin cậy: {p['confidence']:.2%})\n"
            all_text = ocr_data.get("all_text_detected", "")
            if all_text:
                ocr_details += f"\n📝 **Text trong ảnh:**\n```\n{all_text}\n```"

        return summary, ocr_details, json.dumps(result, ensure_ascii=False, indent=2)

    except httpx.ConnectError:
        return "❌ Không thể kết nối Backend API. Hãy kiểm tra server đang chạy.", "", "{}"
    except Exception as e:
        return f"❌ Lỗi: {str(e)}", "", "{}"


def analyze_pdf(pdf_file, max_pages=5):
    """Gửi PDF đến Backend API để phân tích."""
    if pdf_file is None:
        return "⚠️ Vui lòng upload file PDF!", "{}"

    try:
        with open(pdf_file, "rb") as f:
            files = {"file": (os.path.basename(pdf_file), f, "application/pdf")}
            params = {"max_pages": max_pages}

            with httpx.Client(timeout=TIMEOUT) as client:
                response = client.post(
                    f"{BACKEND_URL}/analyze-pdf",
                    files=files,
                    params=params,
                )
                response.raise_for_status()

        result = response.json()

        # Format summary
        summaries = []
        summaries.append(f"📄 **PDF Info:** {result.get('pdf_info', {}).get('total_pages', '?')} trang")
        summaries.append(f"📊 **Ảnh phân tích:** {result.get('total_analyzed', 0)}")

        for page in result.get("page_analyses", []):
            summaries.append(f"\n--- Trang {page['page_number']} ---")
            vlm = page.get("vlm_analysis", {})
            if vlm.get("status") == "success":
                analysis = vlm.get("analysis", {})
                vi_pham = analysis.get("vi_pham", {})
                if vi_pham.get("co_vi_pham"):
                    loi = ", ".join(vi_pham.get("loai_vi_pham", []))
                    summaries.append(f"⚠️ Vi phạm: {loi}")
                    summaries.append(f"📝 {vi_pham.get('mo_ta_chi_tiet', '')}")
                else:
                    summaries.append("✅ Không phát hiện vi phạm")

            plates = page.get("license_plates", [])
            if plates:
                plates_str = ", ".join([p["plate_number"] for p in plates])
                summaries.append(f"🔢 Biển số: {plates_str}")

        return "\n".join(summaries), json.dumps(result, ensure_ascii=False, indent=2)

    except httpx.ConnectError:
        return "❌ Không thể kết nối Backend API.", "{}"
    except Exception as e:
        return f"❌ Lỗi: {str(e)}", "{}"


def ask_question(image, question):
    """Hỏi đáp về hình ảnh giao thông."""
    if image is None:
        return "⚠️ Vui lòng upload ảnh trước!"
    if not question.strip():
        return "⚠️ Vui lòng nhập câu hỏi!"

    try:
        with open(image, "rb") as f:
            files = {"file": (os.path.basename(image), f, "image/jpeg")}
            data = {"question": question}

            with httpx.Client(timeout=TIMEOUT) as client:
                response = client.post(
                    f"{BACKEND_URL}/ask-about-image",
                    files=files,
                    data=data,
                )
                response.raise_for_status()

        result = response.json()
        answer = result.get("answer", "Không có câu trả lời")

        # Thêm thông tin biển số nếu có
        plates = result.get("license_plates")
        if plates:
            plates_str = ", ".join([p["plate_number"] for p in plates])
            answer += f"\n\n🔢 **Biển số phát hiện (OCR):** {plates_str}"

        return answer

    except httpx.ConnectError:
        return "❌ Không thể kết nối Backend API."
    except Exception as e:
        return f"❌ Lỗi: {str(e)}"


def check_health():
    """Kiểm tra trạng thái các service."""
    try:
        with httpx.Client(timeout=httpx.Timeout(10.0)) as client:
            response = client.get(f"{BACKEND_URL}/health")
            response.raise_for_status()
        result = response.json()
        services = result.get("services", {})

        status_lines = [f"🕐 **Timestamp:** {result.get('timestamp', 'N/A')}"]
        for name, info in services.items():
            icon = "✅" if info.get("status") == "ready" else "⚠️"
            status_lines.append(f"{icon} **{name.upper()}:** {info.get('status', 'unknown')}")
            if "model" in info:
                status_lines.append(f"   Model: `{info['model']}`")

        return "\n".join(status_lines)
    except Exception as e:
        return f"❌ Backend offline: {str(e)}"


# ============================================
# Gradio UI
# ============================================

CUSTOM_CSS = """
.gradio-container {
    max-width: 1400px !important;
    margin: 0 auto;
}
.header-banner {
    background: linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%);
    border-radius: 16px;
    padding: 24px 32px;
    margin-bottom: 16px;
    color: white;
    text-align: center;
}
.header-banner h1 {
    font-size: 2rem;
    margin-bottom: 8px;
    background: linear-gradient(90deg, #43e97b 0%, #38f9d7 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}
.header-banner p {
    color: #b0b0b0;
    font-size: 1rem;
}
.status-box {
    background: #1a1a2e;
    border: 1px solid #333;
    border-radius: 12px;
    padding: 16px;
    color: #e0e0e0;
}
"""

with gr.Blocks(
    theme=gr.themes.Soft(
        primary_hue=gr.themes.colors.emerald,
        secondary_hue=gr.themes.colors.blue,
        neutral_hue=gr.themes.colors.slate,
    ),
    css=CUSTOM_CSS,
    title="🚦 Traffic Violation AI"
) as demo:

    # Header
    gr.HTML("""
    <div class="header-banner">
        <h1>🚦 Hệ thống Phân tích Vi phạm Giao thông AI</h1>
        <p>Multimodal AI sử dụng LLM, RAG và Vision-Language Models | Nghị định 168/2024</p>
    </div>
    """)

    with gr.Tabs():
        # ======== Tab 1: Phân tích Ảnh ========
        with gr.TabItem("📸 Phân tích Ảnh Vi phạm", id="image-tab"):
            with gr.Row():
                with gr.Column(scale=2):
                    img_input = gr.Image(
                        label="Upload ảnh vi phạm giao thông",
                        type="filepath",
                        height=400,
                    )
                    with gr.Row():
                        ocr_toggle = gr.Checkbox(value=True, label="🔢 OCR Biển số")
                        vlm_toggle = gr.Checkbox(value=True, label="🧠 VLM Phân tích")
                    analyze_btn = gr.Button(
                        "🔍 PHÂN TÍCH VI PHẠM",
                        variant="primary",
                        size="lg",
                    )

                with gr.Column(scale=3):
                    summary_output = gr.Markdown(
                        label="📋 Kết quả phân tích",
                        value="*Upload ảnh và nhấn Phân tích để bắt đầu...*",
                    )
                    ocr_output = gr.Markdown(label="🔢 Chi tiết OCR")

            with gr.Accordion("📊 Raw JSON Response", open=False):
                json_output = gr.Code(label="JSON", language="json", lines=15)

            analyze_btn.click(
                fn=analyze_image,
                inputs=[img_input, ocr_toggle, vlm_toggle],
                outputs=[summary_output, ocr_output, json_output],
            )

        # ======== Tab 2: Phân tích PDF ========
        with gr.TabItem("📄 Phân tích PDF", id="pdf-tab"):
            with gr.Row():
                with gr.Column(scale=2):
                    pdf_input = gr.File(
                        label="Upload PDF bằng chứng vi phạm",
                        file_types=[".pdf"],
                    )
                    max_pages_slider = gr.Slider(
                        minimum=1, maximum=10, value=5, step=1,
                        label="Số trang tối đa phân tích",
                    )
                    pdf_btn = gr.Button(
                        "📄 PHÂN TÍCH PDF",
                        variant="primary",
                        size="lg",
                    )

                with gr.Column(scale=3):
                    pdf_summary = gr.Markdown(
                        label="📋 Kết quả phân tích PDF",
                        value="*Upload PDF để bắt đầu...*",
                    )

            with gr.Accordion("📊 Raw JSON", open=False):
                pdf_json = gr.Code(label="JSON", language="json", lines=15)

            pdf_btn.click(
                fn=analyze_pdf,
                inputs=[pdf_input, max_pages_slider],
                outputs=[pdf_summary, pdf_json],
            )

        # ======== Tab 3: Hỏi đáp ========
        with gr.TabItem("💬 Hỏi đáp về Ảnh", id="qa-tab"):
            with gr.Row():
                with gr.Column(scale=2):
                    qa_image = gr.Image(
                        label="Upload ảnh giao thông",
                        type="filepath",
                        height=350,
                    )

                with gr.Column(scale=3):
                    qa_question = gr.Textbox(
                        label="Câu hỏi của bạn",
                        placeholder="VD: Xe này phạm luật gì? / Biển số xe là gì? / Có bao nhiêu xe trong ảnh?",
                        lines=2,
                    )
                    qa_btn = gr.Button("💬 HỎI", variant="primary")
                    qa_answer = gr.Markdown(
                        label="🤖 Câu trả lời",
                        value="*Upload ảnh, nhập câu hỏi và nhấn Hỏi...*",
                    )

            # Quick question buttons
            gr.Markdown("**💡 Câu hỏi gợi ý:**")
            with gr.Row():
                q1 = gr.Button("Xe này phạm luật gì?", size="sm")
                q2 = gr.Button("Biển số xe là gì?", size="sm")
                q3 = gr.Button("Mức phạt cho lỗi này?", size="sm")
                q4 = gr.Button("Mô tả tình huống giao thông", size="sm")

            qa_btn.click(fn=ask_question, inputs=[qa_image, qa_question], outputs=[qa_answer])
            q1.click(fn=lambda img: ask_question(img, "Xe này phạm luật gì?"), inputs=[qa_image], outputs=[qa_answer])
            q2.click(fn=lambda img: ask_question(img, "Biển số xe là gì?"), inputs=[qa_image], outputs=[qa_answer])
            q3.click(fn=lambda img: ask_question(img, "Mức phạt cho lỗi vi phạm trong ảnh này là bao nhiêu theo Nghị định 168/2024?"), inputs=[qa_image], outputs=[qa_answer])
            q4.click(fn=lambda img: ask_question(img, "Mô tả chi tiết tình huống giao thông trong ảnh này"), inputs=[qa_image], outputs=[qa_answer])

        # ======== Tab 4: Trạng thái hệ thống ========
        with gr.TabItem("⚙️ Trạng thái Hệ thống", id="status-tab"):
            health_btn = gr.Button("🔄 Kiểm tra trạng thái", variant="secondary")
            health_output = gr.Markdown(value="*Nhấn nút để kiểm tra...*")
            health_btn.click(fn=check_health, outputs=[health_output])

            gr.Markdown("""
            ### 📖 Hướng dẫn nhanh
            
            1. **Phân tích ảnh:** Upload ảnh vi phạm → Nhấn "Phân tích" → Xem kết quả
            2. **Phân tích PDF:** Upload PDF → Chọn số trang → Nhấn "Phân tích PDF"
            3. **Hỏi đáp:** Upload ảnh → Nhập câu hỏi → Nhấn "Hỏi"
            
            ### 🔧 Yêu cầu hệ thống
            - Ollama đang chạy với model `llama3.2-vision`
            - Backend API đang chạy tại port 8080
            - ChromaDB đang chạy tại port 8000
            """)

    # Footer
    gr.HTML("""
    <div style="text-align: center; padding: 16px; color: #888; font-size: 0.85rem;">
        🚦 Traffic Violation AI System | Powered by Ollama + PaddleOCR + Flowise<br/>
        Nghị định 168/2024/NĐ-CP | © 2025
    </div>
    """)


if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860, share=False)
