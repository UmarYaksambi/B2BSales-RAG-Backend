# B2BSales-RAG-Backend

A high-performance, AI-powered B2B Sales Assistant backend built with FastAPI. This system is designed to empower sales teams by automating client research, providing real-time meeting intelligence, and offering an interactive multi-modal Retrieval-Augmented Generation (RAG) engine for querying company documents and sales collateral.

## 🚀 Key Features

### 1. Multi-Modal RAG Engine
* **Universal Document Support:** Semantic search across PDF, DOCX, XLSX, PPTX, and HTML files. Uses local OCR (Tesseract) as a fallback for image-based PDFs.
* **Web Crawling:** Integrated URL crawling using Trafilatura and BeautifulSoup to instantly index competitor websites or client pages into the vector database.
* **Stateless Vector Store:** Uses an in-memory FAISS index backed by `intfloat/e5-large-v2` embeddings. The index dynamically syncs with Google Cloud Storage (GCS) on startup and shutdown, enabling seamless deployment on stateless container platforms like Google Cloud Run.

### 2. Graph RAG Integration
* **Complex Data Relationships:** Leverages Neo4j for graph-based document retrieval.
* **Advanced Reranking:** Integrates Cohere (`rerank-v3.5`) to intelligently rerank retrieved graph nodes and vector chunks before passing them to the LLM.

### 3. Real-Time Meeting Intelligence
* **Live Transcription & Diarization:** Integrates with external recording bots and processes live audio using OpenAI's Whisper model with noise reduction (SciPy/Noisereduce).
* **MEDPIC Qualification:** Automatically analyzes transcripts in real-time to track sales qualification progress across MEDPIC categories (Metrics, Economic Buyer, Decision Criteria, Decision Process, Identify Pain, Champion).
* **Sentiment & Buying Signals:** Detects critical positive/negative alerts, scores participant engagement, and identifies key buying signals (Pricing, Timeline, Features) using LLM-based linguistic analysis.

### 4. Automated Sales Training
* **Interactive Quizzes:** Dynamically generates multiple-choice quizzes and role-play scenarios based on uploaded product documentation.
* **Semantic Evaluation:** Uses LLMs to evaluate sales representatives' answers against ideal concepts, providing lenient, coaching-style feedback and identifying missed key points.

## 🛠 Tech Stack

* **Framework:** Python 3.11, FastAPI, Uvicorn
* **Database & Auth:** Supabase (PostgreSQL, JWT Authentication via JWKS)
* **Graph Database:** Neo4j
* **Cloud Storage:** Google Cloud Storage (GCS)
* **AI & Machine Learning:**
  * OpenAI (`gpt-4o`, `whisper-1`, `text-embedding-3-small`)
  * Groq (`llama-3.3-70b-versatile` for high-speed inference)
  * HuggingFace Transformers (Local embedding generation)
  * Cohere (Reranking)
* **Vector Store:** FAISS (Facebook AI Similarity Search)
* **Document Processing:** PyMuPDF, python-docx, openpyxl, python-pptx, pytesseract

## 🏗 Architecture & Design Patterns

* **Stateless Containerization:** Designed to run on Google Cloud Run. Heavy local state (like the FAISS index) is automatically serialized, backed up to GCS, and restored during the ASGI lifespan events.
* **Asynchronous Processing:** Heavy tasks such as document chunking, embedding generation, web scraping, and database syncing are offloaded to FastAPI `BackgroundTasks` and `asyncio.to_thread` to prevent event loop blocking.
* **Multi-LLM Strategy:** Routes tasks to the most efficient model. Groq is utilized for high-speed summarization and conversational AI, OpenAI handles complex web-search augmented queries, and local models handle embedding generation to save costs.

## 📁 Project Structure

The codebase is organized using a modular, domain-driven design to ensure scalability and maintainability:

```text
├── main.py                 # Primary entry point: configures FastAPI, CORS, ASGI lifespan, and registers routers
├── core/                   # Application-wide configurations and setup
│   ├── config.py           # Environment variables, constants, and global client initializations
│   ├── auth.py             # JWT authentication and JWKS validation logic via Supabase
│   └── dependencies.py     # FastAPI dependency injections (e.g., auth guards, DB sessions)
├── models/                 # Pydantic data schemas for strict type validation
│   ├── schemas.py          # General request/response models (AskRequest, UploadResponse, etc.)
│   └── kyc_models.py       # Domain-specific schemas for KYC profiling and RAG search
├── routers/                # API Endpoints (Modularized FastAPI Routers)
│   ├── search.py           # Multi-modal RAG search, graph querying, and chat endpoints
│   ├── documents.py        # Document upload, parsing, and deletion endpoints
│   ├── training.py         # Quizzes, role-play generation, and semantic answer evaluation
│   ├── meeting_goals.py    # Real-time meeting intelligence and MEDPIC analysis routes
│   └── ...                 # Other modular route handlers (settings, KYC, help bot)
├── services/               # Core business logic and background processing
│   ├── ai_helpers.py       # Multi-LLM routing, prompt construction, and external API calls
│   ├── processing.py       # Document chunking, local OCR (Tesseract), and embedding generation
│   ├── storage.py          # FAISS vector store logic and state synchronization with Google Cloud Storage
│   └── kyc_services.py     # Automated web-scraping and data synthesis for client research
├── requirements.txt        # Exact Python dependencies and version constraints
├── Dockerfile              # Multi-stage production Docker configuration (compiles C-extensions for OCR)
└── .env                    # Environment variables (not committed to version control)
```

## ⚙️ Local Setup & Installation

1. **Clone the repository**
   ```bash
   git clone [https://github.com/yourusername/B2BSales-RAG-Backend.git](https://github.com/yourusername/B2BSales-RAG-Backend.git)
   cd B2BSales-RAG-Backend
   ```

2. **Create a virtual environment**
   ```bash
   python -3.11 -m venv venv
   source venv/bin/activate  # On Windows use `venv\Scripts\activate`
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Environment Variables**
   Create a `.env` file in the root directory:
   ```env
   APP_ENV=development

   # Database & Storage
   SUPABASE_URL=your_supabase_url
   SUPABASE_KEY=your_supabase_anon_key
   SUPABASE_JWT_SECRET=your_jwt_secret
   GCS_BUCKET_NAME=your_gcs_bucket_name
   NEO4J_URI=your_neo4j_uri
   NEO4J_USER=neo4j
   NEO4J_PASSWORD=your_neo4j_password

   # AI API Keys
   OPENAI_API_KEY=your_openai_key
   GROQ_API_KEY=your_groq_key
   COHERE_API_KEY=your_cohere_key
   HF_TOKEN=your_huggingface_token
   ```

5. **Authenticate with Google Cloud (for GCS access)**
   ```bash
   gcloud auth application-default login
   ```

6. **Run the application**
   ```bash
   uvicorn main:app --reload --port 8000
   ```
   The interactive API documentation will be available at `http://localhost:8000/docs`.

## 🐳 Docker & Cloud Deployment

This project includes a multi-stage `Dockerfile` optimized for production, keeping the final image size minimal while compiling necessary C-extensions for OCR and document processing.

### Docker Build

```bash
docker build -t b2b-sales-backend .
docker run -p 8080:8080 --env-file .env b2b-sales-backend
```

### Google Cloud Run Deployment

```bash
gcloud builds submit --tag us-docker.pkg.dev/your-project/repo/sales-backend
gcloud run deploy sales-backend \
  --image us-docker.pkg.dev/your-project/repo/sales-backend \
  --region us-central1 \
  --execution-environment gen2 \
  --allow-unauthenticated \
  --memory 8Gi \
  --cpu 4 \
  --timeout 600s
```

## 📝 License

[MIT License](https://www.google.com/search?q=LICENSE)
