import streamlit as st
import requests
import json
import pandas as pd
from datetime import datetime
import time
from typing import Dict, List, Optional
import plotly.express as px
import plotly.graph_objects as go

# Configuration
API_BASE_URL = "http://localhost:8000"

# Page configuration
st.set_page_config(
    page_title="Sales Assistant Tester",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .metric-card {
        background-color: #f0f2f6;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #ff6b6b;
    }
    .success-box {
        background-color: #d4edda;
        border: 1px solid #c3e6cb;
        border-radius: 0.25rem;
        padding: 0.75rem;
        margin: 1rem 0;
    }
    .error-box {
        background-color: #f8d7da;
        border: 1px solid #f5c6cb;
        border-radius: 0.25rem;
        padding: 0.75rem;
        margin: 1rem 0;
    }
    .chunk-card {
        background-color: #ffffff;
        border: 1px solid #dee2e6;
        border-radius: 0.5rem;
        padding: 1rem;
        margin: 0.5rem 0;
        box-shadow: 0 2px 4px rgba(0,0,0,0.1);
    }
</style>
""", unsafe_allow_html=True)

def make_request(method: str, endpoint: str, **kwargs) -> Dict:
    """Make API request with error handling"""
    try:
        url = f"{API_BASE_URL}{endpoint}"
        response = requests.request(method, url, timeout=120, **kwargs)
        
        if response.status_code == 200:
            return {"success": True, "data": response.json()}
        else:
            try:
                error_data = response.json()
                return {"success": False, "error": error_data.get("error", f"HTTP {response.status_code}")}
            except:
                return {"success": False, "error": f"HTTP {response.status_code}: {response.text}"}
    except requests.exceptions.ConnectionError:
        return {"success": False, "error": "Connection failed. Is the API server running?"}
    except requests.exceptions.Timeout:
        return {"success": False, "error": "Request timed out"}
    except Exception as e:
        return {"success": False, "error": str(e)}

def get_health_status() -> Dict:
    """Get API health status"""
    return make_request("GET", "/health")

def get_documents() -> Dict:
    """Get list of documents"""
    return make_request("GET", "/documents")

def upload_file(file) -> Dict:
    """Upload a file"""
    files = {"file": (file.name, file.getvalue(), "application/pdf")}
    return make_request("POST", "/upload", files=files)

def ask_question(question: str) -> Dict:
    """Ask a question"""
    data = {"question": question}
    return make_request("POST", "/ask", json=data)

def clear_all_data() -> Dict:
    """Clear all data"""
    return make_request("POST", "/clear")

def delete_document(filename: str) -> Dict:
    """Delete a document"""
    return make_request("DELETE", f"/documents/{filename}")

def display_vectordb_status():
    """Display VectorDB status"""
    st.subheader("🗄️ VectorDB Status")
    
    health_result = get_health_status()
    docs_result = get_documents()
    
    if health_result["success"] and docs_result["success"]:
        health_data = health_result["data"]
        docs_data = docs_result["data"]
        
        # Create metrics columns
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric(
                label="📊 Status",
                value=health_data["status"].upper(),
                delta="Online" if health_data["status"] == "healthy" else "Offline"
            )
        
        with col2:
            st.metric(
                label="📚 Documents",
                value=health_data["total_documents"],
                delta=f"{len(docs_data['documents'])} files"
            )
        
        with col3:
            st.metric(
                label="🧩 Total Chunks",
                value=health_data["total_chunks"],
                delta=docs_data["total_chunks"]
            )
        
        with col4:
            st.metric(
                label="🔧 Device",
                value=health_data["device"].upper(),
                delta=health_data["embedding_model"].split("/")[-1]
            )
        
        # Document details
        if docs_data["documents"]:
            st.subheader("📄 Document Details")
            
            # Create DataFrame for documents
            doc_df = pd.DataFrame(docs_data["documents"])
            doc_df["upload_time"] = pd.to_datetime(doc_df["upload_time"])
            doc_df["upload_date"] = doc_df["upload_time"].dt.strftime("%Y-%m-%d %H:%M")
            
            # Display table
            st.dataframe(
                doc_df[["filename", "chunk_count", "upload_date"]],
                use_container_width=True,
                hide_index=True
            )
            
            # Visualization
            if len(doc_df) > 1:
                fig = px.bar(
                    doc_df, 
                    x="filename", 
                    y="chunk_count",
                    title="Chunks per Document",
                    color="chunk_count",
                    color_continuous_scale="viridis"
                )
                fig.update_layout(xaxis_tickangle=-45)
                st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No documents uploaded yet.")
    
    else:
        st.error("❌ Failed to get VectorDB status")
        if not health_result["success"]:
            st.error(f"Health check failed: {health_result['error']}")
        if not docs_result["success"]:
            st.error(f"Documents check failed: {docs_result['error']}")

def semantic_chunk_search():
    """Semantic chunk search interface"""
    st.subheader("🔍 Semantic Chunk Search")
    
    # Check if we have documents
    docs_result = get_documents()
    if not docs_result["success"] or not docs_result["data"]["documents"]:
        st.warning("No documents available for search. Please upload some PDFs first.")
        return
    
    # Search interface
    search_query = st.text_input(
        "Enter your search query:",
        placeholder="e.g., What are the main features of the product?",
        help="This will search through all document chunks using semantic similarity"
    )
    
    col1, col2 = st.columns([3, 1])
    with col1:
        search_button = st.button("🔍 Search Chunks", type="primary")
    with col2:
        show_sources = st.checkbox("Show Sources", value=True)
    
    if search_button and search_query:
        with st.spinner("Searching through document chunks..."):
            result = ask_question(search_query)
        
        if result["success"]:
            data = result["data"]
            
            # Display results
            st.success(f"✅ Found {data['chunks_used']} relevant chunks")
            
            # Answer
            st.subheader("📝 Answer")
            st.markdown(f"**Question:** {data['question']}")
            st.markdown("**Answer:**")
            st.markdown(data["answer"])
            
            # Sources
            if show_sources and data["sources"]:
                st.subheader("📚 Sources")
                source_cols = st.columns(min(len(data["sources"]), 3))
                for i, source in enumerate(data["sources"]):
                    with source_cols[i % 3]:
                        st.info(f"📄 {source}")
            
            # Metadata
            with st.expander("🔧 Search Metadata"):
                metadata_df = pd.DataFrame([{
                    "Metric": "Chunks Used",
                    "Value": data["chunks_used"]
                }, {
                    "Metric": "Sources Found", 
                    "Value": len(data["sources"])
                }, {
                    "Metric": "Query Length",
                    "Value": f"{len(search_query)} characters"
                }])
                st.dataframe(metadata_df, hide_index=True)
        
        else:
            st.error(f"❌ Search failed: {result['error']}")

def main():
    """Main Streamlit app"""
    st.title("🤖 Sales Assistant API Tester")
    st.markdown("Test and monitor your Sales Assistant API with real-time status and semantic search")
    
    # Sidebar
    with st.sidebar:
        st.header("🛠️ Controls")
        
        # API Status
        if st.button("🔄 Refresh Status"):
            st.rerun()
        
        st.divider()
        
        # File Upload
        st.subheader("📤 Upload PDF")
        uploaded_file = st.file_uploader(
            "Choose a PDF file",
            type="pdf",
            help="Upload a PDF document to add to the knowledge base"
        )
        
        if uploaded_file and st.button("Upload File", type="primary"):
            with st.spinner("Uploading and processing..."):
                result = upload_file(uploaded_file)
            
            if result["success"]:
                st.success(f"✅ {result['data']['message']}")
                st.info(f"Added {result['data']['chunks_added']} chunks")
                time.sleep(1)
                st.rerun()
            else:
                st.error(f"❌ Upload failed: {result['error']}")
        
        st.divider()
        
        # Document Management
        st.subheader("🗂️ Document Management")
        docs_result = get_documents()
        
        if docs_result["success"] and docs_result["data"]["documents"]:
            doc_names = [doc["filename"] for doc in docs_result["data"]["documents"]]
            selected_doc = st.selectbox("Select document to delete:", doc_names)
            
            if st.button("🗑️ Delete Document", type="secondary"):
                if st.session_state.get("confirm_delete") != selected_doc:
                    st.session_state.confirm_delete = selected_doc
                    st.warning("Click again to confirm deletion")
                else:
                    result = delete_document(selected_doc)
                    if result["success"]:
                        st.success(f"✅ Deleted {selected_doc}")
                        del st.session_state.confirm_delete
                        time.sleep(1)
                        st.rerun()
                    else:
                        st.error(f"❌ Delete failed: {result['error']}")
        
        # Clear all data
        st.divider()
        if st.button("🧹 Clear All Data", type="secondary"):
            if st.session_state.get("confirm_clear") != True:
                st.session_state.confirm_clear = True
                st.warning("⚠️ This will delete ALL data! Click again to confirm.")
            else:
                result = clear_all_data()
                if result["success"]:
                    st.success("✅ All data cleared")
                    del st.session_state.confirm_clear
                    time.sleep(1)
                    st.rerun()
                else:
                    st.error(f"❌ Clear failed: {result['error']}")
    
    # Main content tabs
    tab1, tab2, tab3 = st.tabs(["📊 VectorDB Status", "🔍 Semantic Search", "💬 Q&A Chat"])
    
    with tab1:
        display_vectordb_status()
    
    with tab2:
        semantic_chunk_search()
    
    with tab3:
        st.subheader("💬 Interactive Q&A")
        
        # Chat interface
        if "chat_history" not in st.session_state:
            st.session_state.chat_history = []
        
        # Display chat history
        for chat in st.session_state.chat_history:
            with st.chat_message("user"):
                st.write(chat["question"])
            with st.chat_message("assistant"):
                st.write(chat["answer"])
                if chat.get("sources"):
                    st.caption(f"Sources: {', '.join(chat['sources'])}")
        
        # New question input
        question = st.chat_input("Ask a question about your documents...")
        
        if question:
            # Add user message
            with st.chat_message("user"):
                st.write(question)
            
            # Get AI response
            with st.chat_message("assistant"):
                with st.spinner("Thinking..."):
                    result = ask_question(question)
                
                if result["success"]:
                    data = result["data"]
                    st.write(data["answer"])
                    if data["sources"]:
                        st.caption(f"Sources: {', '.join(data['sources'])}")
                    
                    # Add to chat history
                    st.session_state.chat_history.append({
                        "question": question,
                        "answer": data["answer"],
                        "sources": data["sources"]
                    })
                else:
                    st.error(f"❌ Failed to get answer: {result['error']}")
        
        # Clear chat history
        if st.button("🧹 Clear Chat History"):
            st.session_state.chat_history = []
            st.rerun()
    
    # Footer
    st.divider()
    st.markdown(
        "🚀 **Sales Assistant API Tester** | "
        f"API: {API_BASE_URL} | "
        f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    )

if __name__ == "__main__":
    main()