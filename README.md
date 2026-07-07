# B2B Sales RAG Backend 🚀

> **An intelligent, containerized backend enabling Retrieval-Augmented Generation for B2B sales workflows.**
> This API powers sales copilots by processing documents, automating KYC (Know Your Customer) workflows, and providing contextual search to help sales teams prepare for meetings and close deals faster.
> 
> 

---

## 🌍 Why This Project?

B2B sales teams often struggle with information overload, scattered client data, and time-consuming meeting preparation.

This backend is built to streamline the sales lifecycle by enabling:

* 📶 **Instant contextual search across sales documents**

* 🌐 **Automated KYC (Know Your Customer) data parsing and verification**

* 🧠 **AI-driven meeting goal generation and structuring**

* 🏫 **Containerized, easily deployable microservices architecture**


Whether parsing complex company domains or chatting with a Help Bot, this backend provides the AI muscle for modern sales tooling.

---

## ✨ Core Features

### 🧠 RAG & AI Processing Engine

The core of the backend is built around intelligent document retrieval and processing.

* **Contextual Search & Retrieval**
Dedicated search endpoints (`search.py`) process complex queries against stored business documents (`documents.py`, `processing.py`).


* **Dynamic AI Prompting**
Managed prompt templates (`prompts.py`) and AI orchestration helpers (`ai_helpers.py`) ensure the LLM responses are highly tailored to B2B contexts.


* **Help Bot Integration**
A dedicated conversational endpoint (`help_bot.py`) to guide users through sales workflows and document querying.



---

### 🎯 Meeting Focus & Goals

Meeting preparation shouldn't be chaotic. The `meeting_goals.py` module structures data perfectly for dashboard consumption.

* **Distinct Data Hierarchies**
The API is designed to group seller objectives and client background information into clear, distinct data sections.
* **UI-Ready Payloads**
Returns structured JSON that allows frontends to easily map distinct color-coded sections for clients vs. internal sellers.

---

### 🏢 Automated KYC Pipeline

A fully-featured module for handling sensitive onboarding and verification tasks.

* **Modular KYC Architecture**
Separates routing (`kyc_router.py`), business logic (`kyc_services.py`), models (`kyc_models.py`), and database interactions (`kyc_database.py`) for clean scaling.


* **Custom KYC Prompting**
Uses specialized AI instructions (`kyc_prompts.py`) to accurately extract entity information from standard documents.



---

### ⚙️ Developer Experience & Config

Built to be deployed anywhere, but easy to run locally.

* **Frictionless Local Testing**
Authentication schema dependencies have been temporarily bypassed in the configuration layers (`config.py`, `settings.py`) so developers can test the RAG pipeline immediately without complex auth setups.


* **Container-First**
Ships with a ready-to-use `Dockerfile` and `.dockerignore` for immediate cloud deployment (e.g., Google Cloud Run).



---

## 🛠️ Technical Architecture

This API is structured as a modern Python backend, optimized for AI workloads.

| Layer | Technology | Purpose |
| --- | --- | --- |
| **Framework** | **FastAPI / Python** | Core API & Routing |
| **Deployment** | **Docker** | Containerization |
| **AI (Logic)** | **LLM Integration** | Prompts & AI Helpers |
| **Data Validation** | **Pydantic** | Data Schemas & Models |
| **File I/O** | **Storage Services** | Document Processing |

---

## 🚀 Getting Started

### Prerequisites

* Python **3.10+**
* Docker (optional, for containerized runs)


* Relevant AI Provider API Keys

---

### Installation

1. **Clone the repository**

```bash
git clone https://github.com/YOUR_USERNAME/B2BSales-RAG-Backend.git
cd B2BSales-RAG-Backend

```

2. **Install dependencies**


```bash
pip install -r requirements.txt

```

3. **Environment Configuration**

Ensure your API keys and database URIs are configured (auth checks are currently disabled for local dev).

4. **Run the development server**


```bash
uvicorn main:app --reload

```

5. **Open API Docs in your browser**

```
http://localhost:8000/docs

```

---

## 📂 Project Structure

```bash
B2BSales-RAG-Backend/
├── app.py / main.py       # Application entry points[cite: 1]
├── core/                  # Core configurations[cite: 1]
│   ├── auth.py            # Authentication logic[cite: 1]
│   ├── config.py          # Environment settings[cite: 1]
│   ├── dependencies.py    # FastAPI dependencies[cite: 1]
│   ├── kyc_database.py    # KYC DB connections[cite: 1]
│   └── prompts.py         # Base LLM prompts[cite: 1]
├── models/                # Pydantic schemas[cite: 1]
│   ├── kyc_models.py      # KYC specific types[cite: 1]
│   └── schemas.py         # Global request/response models[cite: 1]
├── routers/               # API Endpoints[cite: 1]
│   ├── documents.py       # File handling[cite: 1]
│   ├── kyc_router.py      # KYC endpoints[cite: 1]
│   ├── meeting_goals.py   # Prep & goals generation[cite: 1]
│   └── search.py          # RAG retrieval endpoints[cite: 1]
├── services/              # Business Logic[cite: 1]
│   ├── ai_helpers.py      # LLM orchestration[cite: 1]
│   ├── processing.py      # Text/Doc processing[cite: 1]
│   └── storage.py         # File persistence[cite: 1]
├── Dockerfile             # Container configuration[cite: 1]
└── requirements.txt       # Python dependencies[cite: 1]

```

---

## 🤝 Contributing

We welcome contributions! Please ensure any new AI helpers or prompt modifications are thoroughly tested.

### How to contribute

1. Fork the repository
2. Create a feature branch
3. Commit your changes
4. Open a Pull Request

---

## 📄 License

Licensed under the **MIT License**.
See `LICENSE` for details.

---
<p align="center">
  <strong>Built with ❤️ to supercharge B2B sales workflows</strong><br><br>
  <a href="https://github.com/UmarYaksambi/B2BSales-RAG-Backend">GitHub</a> •
  <a href="https://buymeacoffee.com/UmarYaksambi">Buy Me Coffee</a>
</p>
