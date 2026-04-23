# ============================================
# 🚦 Setup Ollama Models - Traffic Violation AI
# ============================================
# Script tự động cài đặt các model Ollama cần thiết

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  🚦 Traffic Violation AI - Ollama Setup    " -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

# Kiểm tra Ollama đã cài đặt chưa
$ollamaPath = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollamaPath) {
    Write-Host "❌ Ollama chưa được cài đặt!" -ForegroundColor Red
    Write-Host "📥 Tải Ollama tại: https://ollama.com/download" -ForegroundColor Yellow
    Write-Host ""
    $install = Read-Host "Bạn có muốn mở trang download? (y/n)"
    if ($install -eq "y") {
        Start-Process "https://ollama.com/download"
    }
    exit 1
}

Write-Host "✅ Ollama đã được cài đặt" -ForegroundColor Green
Write-Host ""

# Kiểm tra Ollama service đang chạy
try {
    $response = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get -TimeoutSec 5
    Write-Host "✅ Ollama service đang chạy" -ForegroundColor Green
} catch {
    Write-Host "⚠️ Ollama service chưa chạy. Đang khởi động..." -ForegroundColor Yellow
    Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
    Start-Sleep -Seconds 3
    Write-Host "✅ Đã khởi động Ollama service" -ForegroundColor Green
}
Write-Host ""

# Danh sách models cần pull
$models = @(
    @{
        Name = "llama3.2-vision"
        Description = "Vision Language Model - Phân tích ảnh vi phạm"
        Size = "~7.9GB"
        Required = $true
    },
    @{
        Name = "llama3.1:8b"
        Description = "LLM Chat - Hỏi đáp và reasoning"
        Size = "~4.7GB"
        Required = $true
    },
    @{
        Name = "nomic-embed-text"
        Description = "Embedding Model - RAG vector search"
        Size = "~274MB"
        Required = $true
    }
)

Write-Host "📋 Các model cần cài đặt:" -ForegroundColor Cyan
Write-Host "─────────────────────────────────────────" -ForegroundColor DarkGray
foreach ($model in $models) {
    $req = if ($model.Required) { "BẮT BUỘC" } else { "Tùy chọn" }
    Write-Host "  • $($model.Name) ($($model.Size)) - $($model.Description) [$req]"
}
Write-Host ""

# Kiểm tra RAM và disk
$ram = [math]::Round((Get-CimInstance -ClassName Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
$disk = [math]::Round((Get-PSDrive C).Free / 1GB, 1)

Write-Host "💻 Thông tin hệ thống:" -ForegroundColor Cyan
Write-Host "  • RAM: $ram GB"
Write-Host "  • Disk trống (C:): $disk GB"

if ($ram -lt 16) {
    Write-Host "⚠️ RAM < 16GB. VLM có thể chạy chậm hoặc không đủ bộ nhớ." -ForegroundColor Yellow
}
if ($disk -lt 20) {
    Write-Host "⚠️ Disk < 20GB. Có thể không đủ để tải tất cả models." -ForegroundColor Yellow
}
Write-Host ""

# Pull từng model
$confirm = Read-Host "Bắt đầu tải models? (y/n)"
if ($confirm -ne "y") {
    Write-Host "Đã hủy." -ForegroundColor Yellow
    exit 0
}

Write-Host ""
foreach ($model in $models) {
    Write-Host "📥 Đang tải: $($model.Name)..." -ForegroundColor Cyan
    
    # Kiểm tra model đã có chưa
    try {
        $existing = ollama show $model.Name 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-Host "  ✅ Model đã có sẵn, bỏ qua." -ForegroundColor Green
            continue
        }
    } catch {}
    
    # Pull model
    ollama pull $model.Name
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host "  ✅ Tải thành công: $($model.Name)" -ForegroundColor Green
    } else {
        Write-Host "  ❌ Lỗi khi tải: $($model.Name)" -ForegroundColor Red
    }
    Write-Host ""
}

# Verify
Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  📋 Kiểm tra Models đã cài đặt             " -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
ollama list

Write-Host ""
Write-Host "✅ Setup hoàn tất!" -ForegroundColor Green
Write-Host ""
Write-Host "Bước tiếp theo:" -ForegroundColor Yellow
Write-Host "  1. cd vào thư mục dự án" -ForegroundColor Yellow
Write-Host "  2. docker compose up -d" -ForegroundColor Yellow
Write-Host "  3. Truy cập Flowise:  http://localhost:3000" -ForegroundColor Yellow
Write-Host "  4. Truy cập Frontend: http://localhost:7860" -ForegroundColor Yellow
Write-Host "  5. API Docs:          http://localhost:8080/docs" -ForegroundColor Yellow
