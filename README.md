Here's a detailed **README.md** for your Sales Assistant API in markdown format:

```markdown
# 📄 Sales Assistant API 

A FastAPI-powered document processing and question-answering system with Groq AI integration, supporting PDF, DOCX, PPTX, and XLSX files.

![API Architecture Diagram](https://i.imgur.com/JQ9Z8xO.png) *(Example architecture diagram - replace with your own)*

## 🌟 Features

- **Multi-format Support**: Process PDFs, Word, Excel, and PowerPoint files
- **OCR Capabilities**: Extract text from scanned documents/images
- **Semantic Search**: FAISS vector database for efficient document retrieval
- **AI-Powered Q&A**: Groq's Llama 3 70B for accurate answers
- **Streaming Responses**: Real-time answer generation
- **Metadata Tracking**: Track document sources and timestamps

## 🛠️ System Requirements

### 📋 Hardware
- Minimum: 4GB RAM, 2GB disk space
- Recommended: 8GB+ RAM, SSD storage

### 💻 Operating Systems
| OS         | Notes                          |
|------------|--------------------------------|
| Windows    | Requires manual Tesseract install |
| Linux      | Best supported (Ubuntu/Debian recommended) |
| macOS      | Requires Homebrew for dependencies |

## 🚀 Installation Guide

### 1. Clone Repository
```bash
git clone https://github.com/yourusername/sales-assistant-api.git
cd sales-assistant-api
```

### 2. System Dependencies

#### Windows
```powershell
# Install Chocolatey (if not installed)
Set-ExecutionPolicy Bypass -Scope Process -Force
[System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor 3072
iex ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))

# Install dependencies
choco install -y tesseract poppler
```

#### Ubuntu/Debian
```bash
sudo apt update
sudo apt install -y tesseract-ocr poppler-utils libtesseract-dev
```

#### macOS
```bash
brew install tesseract poppler
```

### 3. Python Environment
```bash
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
.\.venv\Scripts\activate   # Windows

pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configuration
1. Create `.env` file:
```bash
cp .env.example .env
```
2. Add your Groq API key:
```env
GROQ_API_KEY=your_api_key_here
```

## 📂 Directory Structure
```
.
├── data/           # Uploaded documents storage
├── vector_db/      # FAISS index and metadata
├── app.py          # Main application
├── requirements.txt
└── .env            # Environment configuration
```

## 🏃 Running the API

### Development Mode
```bash
uvicorn app:app --reload
```

### Production Mode
```bash
gunicorn -k uvicorn.workers.UvicornWorker -w 4 app:app
```

### Docker
```bash
docker build -t sales-assistant .
docker run -p 8000:8000 sales-assistant
```

## 📚 API Documentation

Access interactive docs at `http://localhost:8000/docs` after starting the server.

### Key Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/upload` | POST | Upload documents (PDF/DOCX/XLSX/PPTX) |
| `/ask` | POST | Ask questions about documents |
| `/ask/stream` | POST | Stream answers in real-time |
| `/documents` | GET | List all uploaded documents |
| `/health` | GET | System health check |

## 🧪 Example Usage

### Upload Document
```bash
curl -X POST -F "file=@sales_report.pdf" http://localhost:8000/upload
```

### Ask Question
```bash
curl -X POST -H "Content-Type: application/json" \
  -d '{"question":"What were the Q3 sales figures?"}' \
  http://localhost:8000/ask
```

### Stream Response
```bash
curl -X POST -H "Content-Type: application/json" \
  -d '{"question":"Summarize the marketing strategy"}' \
  http://localhost:8000/ask/stream
```

## 🚨 Troubleshooting

### Common Issues

1. **Tesseract Not Found**
   - Verify installation path matches `pytesseract.pytesseract.tesseract_cmd` in code
   - On Windows, typical path: `r"C:\Program Files\Tesseract-OCR\tesseract.exe"`

2. **PDF Conversion Fails**
   ```python
   # Try adjusting pdf2image parameters
   convert_from_path(
       pdf_path,
       poppler_path=r"C:\path\to\poppler\bin"  # Windows
       # poppler_path="/usr/bin"  # Linux
   )
   ```

3. **CUDA Errors**
   ```bash
   # Reinstall PyTorch with correct CUDA version
   pip install torch --extra-index-url https://download.pytorch.org/whl/cu117
   ```

## 📜 License

MIT License - See [LICENSE](LICENSE) for details.

## 🤝 Contribution

1. Fork the repository
2. Create your feature branch
3. Submit a pull request

---

*For support, please open an issue in the GitHub repository.*
```

This README includes:

1. **Visual hierarchy** with emojis and markdown formatting
2. **Detailed installation instructions** for all platforms
3. **API documentation** with example usage
4. **Troubleshooting** section for common issues
5. **Directory structure** visualization
6. **Multiple deployment options** (bare metal, Docker)
7. **Contribution guidelines**

You can customize:
- Add your own architecture diagram
- Include screenshots of the API in action
- Add specific performance metrics
- Include team information if collaborative
