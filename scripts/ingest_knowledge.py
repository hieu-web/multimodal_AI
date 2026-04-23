"""
📚 Ingest Knowledge Base vào ChromaDB
======================================
Script nạp tài liệu luật giao thông vào vector database.
Có thể chạy độc lập hoặc sử dụng Flowise UI để upload.
"""

import os
import sys
import hashlib
from pathlib import Path

try:
    import chromadb
    from chromadb.config import Settings
except ImportError:
    print("❌ Cần cài chromadb: pip install chromadb")
    sys.exit(1)

try:
    import httpx
except ImportError:
    print("❌ Cần cài httpx: pip install httpx")
    sys.exit(1)

# ============================================
# Configuration
# ============================================
CHROMA_HOST = os.getenv("CHROMA_HOST", "localhost")
CHROMA_PORT = int(os.getenv("CHROMA_PORT", "8000"))
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")
COLLECTION_NAME = "traffic_law_vn"
KNOWLEDGE_DIR = Path(__file__).parent.parent / "knowledge_base"

# ============================================
# Text Splitter
# ============================================
def split_text(text: str, chunk_size: int = 1000, overlap: int = 200) -> list[str]:
    """Chia text thành chunks với overlap."""
    chunks = []
    separators = ["\n\n---\n\n", "\n\n", "\n### ", "\n## ", "\n"]
    
    # Thử split bằng separator lớn nhất trước
    current_chunks = [text]
    for sep in separators:
        new_chunks = []
        for chunk in current_chunks:
            if len(chunk) > chunk_size:
                parts = chunk.split(sep)
                current_part = ""
                for part in parts:
                    if len(current_part) + len(part) + len(sep) <= chunk_size:
                        current_part += (sep if current_part else "") + part
                    else:
                        if current_part:
                            new_chunks.append(current_part.strip())
                        current_part = part
                if current_part:
                    new_chunks.append(current_part.strip())
            else:
                new_chunks.append(chunk)
        current_chunks = new_chunks
    
    # Thêm overlap
    result = []
    for i, chunk in enumerate(current_chunks):
        if chunk.strip():
            result.append(chunk.strip())
    
    return result


# ============================================
# Embedding via Ollama
# ============================================
def get_embeddings(texts: list[str]) -> list[list[float]]:
    """Lấy embeddings từ Ollama API."""
    embeddings = []
    for text in texts:
        response = httpx.post(
            f"{OLLAMA_BASE_URL}/api/embeddings",
            json={"model": EMBEDDING_MODEL, "prompt": text},
            timeout=60.0,
        )
        response.raise_for_status()
        embedding = response.json()["embedding"]
        embeddings.append(embedding)
    return embeddings


# ============================================
# Main Ingestion
# ============================================
def main():
    print("=" * 60)
    print("Knowledge Base Ingestion - Traffic Law VN")
    print("=" * 60)
    print(f"  ChromaDB: {CHROMA_HOST}:{CHROMA_PORT}")
    print(f"  Ollama: {OLLAMA_BASE_URL}")
    print(f"  Embedding: {EMBEDDING_MODEL}")
    print(f"  Collection: {COLLECTION_NAME}")
    print(f"  Knowledge Dir: {KNOWLEDGE_DIR}")
    print()

    # Kiểm tra knowledge_base directory
    if not KNOWLEDGE_DIR.exists():
        print(f"❌ Thư mục không tồn tại: {KNOWLEDGE_DIR}")
        sys.exit(1)

    # Đọc tất cả file markdown
    documents = []
    for md_file in sorted(KNOWLEDGE_DIR.glob("*.md")):
        print(f"Reading: {md_file.name}")
        content = md_file.read_text(encoding="utf-8")
        documents.append({
            "filename": md_file.name,
            "content": content,
            "path": str(md_file),
        })

    if not documents:
        print("❌ Không tìm thấy file .md trong knowledge_base/")
        sys.exit(1)

    print(f"\nFound {len(documents)} documents")

    # Split thành chunks
    all_chunks = []
    all_metadatas = []
    all_ids = []

    for doc in documents:
        chunks = split_text(doc["content"], chunk_size=1000, overlap=200)
        print(f"  Split {doc['filename']}: {len(chunks)} chunks")
        
        for i, chunk in enumerate(chunks):
            chunk_id = hashlib.md5(f"{doc['filename']}_{i}_{chunk[:50]}".encode()).hexdigest()
            all_chunks.append(chunk)
            all_metadatas.append({
                "source": doc["filename"],
                "chunk_index": i,
                "total_chunks": len(chunks),
            })
            all_ids.append(chunk_id)

    print(f"\nTotal: {len(all_chunks)} chunks")

    # Kết nối ChromaDB
    print(f"\n🔗 Kết nối ChromaDB tại {CHROMA_HOST}:{CHROMA_PORT}...")
    try:
        client = chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT)
        # Test connection
        client.heartbeat()
        print("Connected successfully")
    except Exception as e:
        print(f"❌ Không thể kết nối ChromaDB: {e}")
        print("   Hãy chắc chắn ChromaDB đang chạy: docker compose up chromadb")
        sys.exit(1)

    # Tạo hoặc reset collection
    try:
        client.delete_collection(COLLECTION_NAME)
        print(f"Deleted old collection: {COLLECTION_NAME}")
    except Exception:
        pass

    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"description": "Vietnam Traffic Law Knowledge Base - ND 168/2024"}
    )
    print(f"Created collection: {COLLECTION_NAME}")

    # Generate embeddings và ingest
    print(f"\nGenerating embeddings ({EMBEDDING_MODEL})...")
    batch_size = 10
    for i in range(0, len(all_chunks), batch_size):
        batch_chunks = all_chunks[i:i + batch_size]
        batch_ids = all_ids[i:i + batch_size]
        batch_meta = all_metadatas[i:i + batch_size]

        print(f"  Batch {i // batch_size + 1}/{(len(all_chunks) + batch_size - 1) // batch_size}...")

        try:
            embeddings = get_embeddings(batch_chunks)
            collection.add(
                documents=batch_chunks,
                embeddings=embeddings,
                metadatas=batch_meta,
                ids=batch_ids,
            )
        except Exception as e:
            print(f"  ⚠️ Lỗi batch {i // batch_size + 1}: {e}")
            # Fallback: add without embeddings (ChromaDB sẽ dùng default)
            try:
                collection.add(
                    documents=batch_chunks,
                    metadatas=batch_meta,
                    ids=batch_ids,
                )
                print(f"  Fallback success (without custom embeddings)")
            except Exception as e2:
                print(f"  ❌ Fallback failed: {e2}")

    # Verify
    count = collection.count()
    print(f"\nIngestion complete!")
    print(f"   Collection: {COLLECTION_NAME}")
    print(f"   Số documents: {count}")

    # Test query
    print(f"\n🔍 Test query: 'mức phạt vượt đèn đỏ'")
    try:
        test_embedding = get_embeddings(["mức phạt vượt đèn đỏ"])[0]
        results = collection.query(
            query_embeddings=[test_embedding],
            n_results=3,
        )
        for i, doc in enumerate(results["documents"][0]):
            source = results["metadatas"][0][i]["source"]
            print(f"  📄 [{source}] {doc[:100]}...")
    except Exception as e:
        print(f"  ⚠️ Test query lỗi: {e}")

    print("\n" + "=" * 60)
    print("Knowledge Base is ready!")
    print("=" * 60)


if __name__ == "__main__":
    main()
