// Backend API Configuration for Sales Assistant
// Base URL: https://sales-assistant-service-822359826336.asia-south1.run.app

const API_CONFIG = {
    // Base configuration
    BASE_URL: 'https://sales-assistant-service-822359826336.asia-south1.run.app',
    
    // API Endpoints mapping
    ENDPOINTS: {
        // 1. Health Check
        HEALTH_CHECK: {
            url: '/',
            method: 'GET',
            description: 'Returns service status',
            headers: {},
            body: null,
            expectedResponse: {
                status: 'Sales Assistant API is online and running.'
            }
        },

        // 2. Upload Document
        UPLOAD_DOCUMENT: {
            url: '/upload',
            method: 'POST',
            description: 'Uploads a document to GCS and indexes it into FAISS',
            headers: {
                // Content-Type will be set automatically for FormData
            },
            body: 'FormData with file field',
            acceptedFormats: ['.pdf', '.docx', '.pptx', '.xlsx', '.xls'],
            expectedResponse: {
                message: 'File uploaded and processed successfully',
                filename: 'demo.pdf',
                chunks_added: 14,
                total_chunks: 42
            },
            notes: 'Duplicate filenames are not allowed. To re-upload, first delete it.'
        },

        // 3. Ask a Question
        ASK_QUESTION: {
            url: '/ask',
            method: 'POST',
            description: 'Searches documents and queries the LLM for an answer',
            headers: {
                'Content-Type': 'application/json'
            },
            body: {
                question: 'What is HealthAssist and how does it help hospitals?'
            },
            expectedResponse: {
                answer: 'HealthAssist helps reduce readmissions by 24%...',
                question: 'What is HealthAssist and how does it help hospitals?',
                sources: ['demo.pdf'],
                follow_up_questions: [
                    'How does HealthAssist integrate with EHR systems?',
                    'Which departments benefit most?'
                ]
            }
        },

        // 4. Refresh Index
        REFRESH_INDEX: {
            url: '/refresh',
            method: 'POST',
            description: 'Scans GCS documents/ folder and indexes any files that are not already indexed',
            headers: {},
            body: null,
            expectedResponse: {
                message: 'Indexed 2 new document(s).'
            }
        },

        // 5. List Documents
        LIST_DOCUMENTS: {
            url: '/documents',
            method: 'GET',
            description: 'Lists all uploaded documents and their chunk IDs',
            headers: {},
            body: null,
            expectedResponse: [
                {
                    filename: 'demo.pdf',
                    chunk_ids: [0, 1, 2],
                    total_chunks: 3
                },
                {
                    filename: 'sales_pitch.pptx',
                    chunk_ids: [3, 4, 5],
                    total_chunks: 3
                }
            ]
        },

        // 6. Delete Document
        DELETE_DOCUMENT: {
            url: '/documents/{filename}',
            method: 'DELETE',
            description: 'Deletes a specific document and its associated embeddings',
            headers: {},
            body: null,
            urlParams: {
                filename: 'The name of the file to delete (URL encoded)'
            },
            expectedResponse: {
                message: "Document 'demo.pdf' and its associated data have been successfully deleted."
            }
        },

        // 7. Delete All
        DELETE_ALL: {
            url: '/reset',
            method: 'DELETE',
            description: 'Deletes all documents and resets the FAISS index + metadata',
            headers: {},
            body: null,
            expectedResponse: {
                message: 'All documents and vector DB deleted.',
                deleted_files: ['documents/demo.pdf', 'documents/sales_pitch.pptx']
            }
        }
    },

    // LLM Response Behavior
    LLM_BEHAVIOR: {
        includes: [
            'A detailed answer',
            'MEDDPICC if relevant to HealthAssist',
            'BANT analysis',
            'Follow-up questions (if answerable from context)'
        ]
    },

    // System Information
    SYSTEM_INFO: {
        vectorStorage: 'All vector data is stored in memory on startup for fast retrieval',
        persistence: 'Backed by Google Cloud Storage for document + vector persistence'
    }
};

// Helper class for API calls
class BackendAPIClient {
    constructor(baseUrl = API_CONFIG.BASE_URL) {
        this.baseUrl = baseUrl;
    }

    // Generic API call method
    async makeRequest(endpoint, options = {}) {
        const url = `${this.baseUrl}${endpoint.url}`;
        
        const requestOptions = {
            method: endpoint.method,
            headers: {
                ...endpoint.headers,
                ...options.headers
            }
        };

        if (endpoint.body && options.body) {
            if (endpoint.headers['Content-Type'] === 'application/json') {
                requestOptions.body = JSON.stringify(options.body);
            } else {
                requestOptions.body = options.body;
            }
        }

        try {
            const response = await fetch(url, requestOptions);
            
            if (!response.ok) {
                const errorText = await response.text();
                throw new Error(`HTTP ${response.status}: ${errorText}`);
            }

            // Handle different response types
            const contentType = response.headers.get('content-type');
            if (contentType && contentType.includes('application/json')) {
                return await response.json();
            } else {
                return await response.text();
            }
        } catch (error) {
            console.error(`API call failed for ${endpoint.url}:`, error);
            throw error;
        }
    }

    // 1. Health Check
    async healthCheck() {
        return this.makeRequest(API_CONFIG.ENDPOINTS.HEALTH_CHECK);
    }

    // 2. Upload Document
    async uploadDocument(file) {
        const formData = new FormData();
        formData.append('file', file);
        
        return this.makeRequest(API_CONFIG.ENDPOINTS.UPLOAD_DOCUMENT, {
            body: formData
        });
    }

    // 3. Ask Question
    async askQuestion(question) {
        return this.makeRequest(API_CONFIG.ENDPOINTS.ASK_QUESTION, {
            body: { question }
        });
    }

    // 4. Refresh Index
    async refreshIndex() {
        return this.makeRequest(API_CONFIG.ENDPOINTS.REFRESH_INDEX);
    }

    // 5. List Documents
    async listDocuments() {
        return this.makeRequest(API_CONFIG.ENDPOINTS.LIST_DOCUMENTS);
    }

    // 6. Delete Document
    async deleteDocument(filename) {
        const endpoint = {
            ...API_CONFIG.ENDPOINTS.DELETE_DOCUMENT,
            url: API_CONFIG.ENDPOINTS.DELETE_DOCUMENT.url.replace('{filename}', encodeURIComponent(filename))
        };
        return this.makeRequest(endpoint);
    }

    // 7. Delete All Documents
    async deleteAllDocuments() {
        return this.makeRequest(API_CONFIG.ENDPOINTS.DELETE_ALL);
    }

    // Utility method to test all endpoints
    async testAllEndpoints() {
        const results = {};
        
        try {
            // Test health check
            results.healthCheck = await this.healthCheck();
            console.log('✅ Health Check:', results.healthCheck);
        } catch (error) {
            results.healthCheck = { error: error.message };
            console.error('❌ Health Check failed:', error.message);
        }

        try {
            // Test list documents
            results.listDocuments = await this.listDocuments();
            console.log('✅ List Documents:', results.listDocuments);
        } catch (error) {
            results.listDocuments = { error: error.message };
            console.error('❌ List Documents failed:', error.message);
        }

        return results;
    }
}

// Usage Examples
const USAGE_EXAMPLES = {
    // Initialize client
    initializeClient: `
        const apiClient = new BackendAPIClient();
        // or with custom base URL
        const apiClient = new BackendAPIClient('https://your-custom-url.com');
    `,

    // Health check
    healthCheck: `
        try {
            const status = await apiClient.healthCheck();
            console.log('Backend status:', status);
        } catch (error) {
            console.error('Backend is down:', error.message);
        }
    `,

    // Upload document
    uploadDocument: `
        const fileInput = document.getElementById('fileInput');
        const file = fileInput.files[0];
        
        try {
            const result = await apiClient.uploadDocument(file);
            console.log('Upload successful:', result);
        } catch (error) {
            console.error('Upload failed:', error.message);
        }
    `,

    // Ask question
    askQuestion: `
        try {
            const result = await apiClient.askQuestion('What is HealthAssist?');
            console.log('Answer:', result.answer);
            console.log('Sources:', result.sources);
            console.log('Follow-up questions:', result.follow_up_questions);
        } catch (error) {
            console.error('Question failed:', error.message);
        }
    `,

    // List documents
    listDocuments: `
        try {
            const documents = await apiClient.listDocuments();
            documents.forEach(doc => {
                console.log(\`\${doc.filename}: \${doc.total_chunks} chunks\`);
            });
        } catch (error) {
            console.error('Failed to list documents:', error.message);
        }
    `,

    // Delete document
    deleteDocument: `
        try {
            const result = await apiClient.deleteDocument('demo.pdf');
            console.log('Delete successful:', result.message);
        } catch (error) {
            console.error('Delete failed:', error.message);
        }
    `,

    // Refresh index
    refreshIndex: `
        try {
            const result = await apiClient.refreshIndex();
            console.log('Refresh result:', result.message);
        } catch (error) {
            console.error('Refresh failed:', error.message);
        }
    `,

    // Delete all documents
    deleteAll: `
        if (confirm('Are you sure you want to delete all documents?')) {
            try {
                const result = await apiClient.deleteAllDocuments();
                console.log('All documents deleted:', result);
            } catch (error) {
                console.error('Delete all failed:', error.message);
            }
        }
    `
};

// Export for use in other files
if (typeof module !== 'undefined' && module.exports) {
    module.exports = { API_CONFIG, BackendAPIClient, USAGE_EXAMPLES };
}

// For browser usage
if (typeof window !== 'undefined') {
    window.API_CONFIG = API_CONFIG;
    window.BackendAPIClient = BackendAPIClient;
    window.USAGE_EXAMPLES = USAGE_EXAMPLES;
}