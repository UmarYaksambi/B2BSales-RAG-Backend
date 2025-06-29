// Configuration
const CONFIG = {
    VEXA_API_KEY: '22eQLuhB464BmSRRD3NDc9wnjwg9IRrAiWVxmVSW',
    GROQ_API_KEY: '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',
    VEXA_BASE_URL: 'https://gateway.dev.vexa.ai',
    FASTAPI_URL: 'http://localhost:8000',
    GROQ_MODEL: 'llama3-70b-8192',
    MEETING_PLATFORM: 'google_meet',
    MEETING_ID: null,
    POLL_INTERVAL: 3000,
    QUESTION_INTERVAL: 30000
};

// State
let meetingActive = false;
let isDemoMode = false;
let transcriptData = [];
let processedTranscripts = new Set();
let contextData = '';
let uploadedPDFs = [];
let pdfContent = '';
let transcriptInterval, questionInterval;
let lastSpeaker = null;
let lastMessageElement = null;
let lastQuestionTime = 0;
let currentQuestion = null;
let currentAnswer = null;

// DOM Elements
const startBtn = document.getElementById('startBtn');
const stopBtn = document.getElementById('stopBtn');
const testApiBtn = document.getElementById('testApiBtn');
const demoBtn = document.getElementById('demoBtn');
const extractBtn = document.getElementById('extractBtn');
const meetingStatus = document.getElementById('meetingStatus');
const meetingLinkInput = document.getElementById('meetingLinkInput');
const transcriptContainer = document.getElementById('transcriptContainer');
const contextContent = document.getElementById('contextContent');
const suggestedQuestions = document.getElementById('suggestedQuestions');
const manualChatMessages = document.getElementById('manualChatMessages');
const autoQaTop = document.getElementById('autoQaTop');
const autoQaBottom = document.getElementById('autoQaBottom');
const followupQuestions = document.getElementById('followupQuestions');
const manualChatInput = document.getElementById('manualChatInput');
const manualChatSend = document.getElementById('manualChatSend');
const pdfInput = document.getElementById('pdfInput');
const pdfStatus = document.getElementById('pdfStatus');
const participantsList = document.getElementById('participantsList');
const meetingSummary = document.getElementById('meetingSummary');
const actionItems = document.getElementById('actionItems');
const downloadReportBtn = document.getElementById('downloadReportBtn');
const sidebar = document.getElementById('sidebar');

// Event Listeners
startBtn.addEventListener('click', startMeeting);
stopBtn.addEventListener('click', stopMeeting);
testApiBtn.addEventListener('click', testApiConnection);
demoBtn.addEventListener('click', startDemoMode);
extractBtn.addEventListener('click', extractMeetingId);
manualChatSend.addEventListener('click', sendManualQuestion);
manualChatInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') sendManualQuestion();
});
meetingLinkInput.addEventListener('keypress', (e) => {
    if (e.key === 'Enter') extractMeetingId();
});
pdfInput.addEventListener('change', handlePDFUpload);
downloadReportBtn.addEventListener('click', downloadMeetingReport);

// Initialize
document.addEventListener('DOMContentLoaded', function() {
    if (typeof pdfjsLib !== 'undefined') {
        pdfjsLib.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';
        console.log('PDF.js initialized successfully');
    } else {
        console.error('PDF.js failed to load');
    }
});

// Demo Mode
function startDemoMode() {
    alert('🎭 Starting Demo Mode!\n\nThis will simulate a meeting with fake transcript data.');
    
    meetingActive = true;
    isDemoMode = true;
    startBtn.disabled = true;
    demoBtn.disabled = true;
    stopBtn.disabled = false;
    updateStatus('Demo Meeting Active', 'active');
    
    // Clear transcript
    transcriptContainer.innerHTML = '';
    transcriptData = [];
    processedTranscripts.clear();
    lastSpeaker = null;
    lastMessageElement = null;
    
    // Demo transcript data
    const demoMessages = [
        { speaker: 'John', text: 'Good morning everyone, thanks for joining our product strategy meeting.', time: 1 },
        { speaker: 'John', text: 'Today we will discuss our AI roadmap and market positioning.', time: 2 },
        { speaker: 'Sarah', text: 'Hi John! I have the latest market analysis ready to share.', time: 3 },
        { speaker: 'Mike', text: 'Great! I also prepared the technical feasibility report for the new AI features.', time: 4 },
        { speaker: 'John', text: 'Perfect. Sarah, could you start with the market insights?', time: 5 },
        { speaker: 'John', text: 'What are customers asking for exactly?', time: 6 },
        { speaker: 'Sarah', text: 'Based on our surveys, 85% of customers want better AI-powered automation.', time: 7 },
        { speaker: 'Sarah', text: 'They specifically mentioned wanting smart meeting assistants.', time: 8 },
        { speaker: 'Mike', text: 'That aligns with our technical roadmap.', time: 9 },
        { speaker: 'Mike', text: 'We can implement conversational AI using GROQ and transcription via Vexa.ai.', time: 10 },
        { speaker: 'John', text: 'How long would the development timeline be for a minimum viable product?', time: 11 },
        { speaker: 'Mike', text: 'I estimate 3-4 months for core features: transcript capture, context summarization, and Q&A capabilities.', time: 12 },
        { speaker: 'Sarah', text: 'What about the pricing strategy?', time: 13 },
        { speaker: 'Sarah', text: 'How should we position this against competitors?', time: 14 },
        { speaker: 'John', text: 'Good question. Let me research what similar AI meeting tools are charging in the market.', time: 15 }
    ];
    
    // Simulate real-time transcript
    let messageIndex = 0;
    const demoInterval = setInterval(() => {
        if (messageIndex >= demoMessages.length) {
            clearInterval(demoInterval);
            generateQuestionsFromContext();
            questionInterval = setInterval(generateQuestionsFromContext, CONFIG.QUESTION_INTERVAL);
            return;
        }
        
        const msg = demoMessages[messageIndex];
        const segment = {
            speaker: msg.speaker,
            text: msg.text,
            start_time: Date.now() / 1000 - (15 - msg.time)
        };
        
        addTranscriptMessage(segment);
        transcriptData.push(segment);
        
        // Check for questions
        if (isQuestion(segment.text)) {
            handleQuestionDetection(segment.speaker, segment.text);
        }
        
        messageIndex++;
        
        // Update context after a few messages
        if (messageIndex % 3 === 0) {
            updateContext();
        }
    }, 1500);
    
    console.log('Demo mode started');
}

// Test API Connection
async function testApiConnection() {
    try {
        testApiBtn.disabled = true;
        testApiBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Testing...';
        updateStatus('Testing API...', 'connecting');

        const testVexa = fetch(`${CONFIG.VEXA_BASE_URL}/bots`, {
            method: 'GET',
            headers: {
                'X-API-Key': CONFIG.VEXA_API_KEY
            }
        });

        const testFastAPI = fetch(`${CONFIG.FASTAPI_URL}/health`);

        const [vexaResponse, fastapiResponse] = await Promise.all([testVexa, testFastAPI]);

        let messages = [];
        
        if (vexaResponse.ok) {
            messages.push('✅ Vexa.ai API Connected');
        } else {
            const errorText = await vexaResponse.text();
            messages.push(`❌ Vexa.ai Error: ${vexaResponse.status} - ${errorText}`);
        }

        if (fastapiResponse.ok) {
            const data = await fastapiResponse.json();
            messages.push(`✅ FastAPI Connected (${data.embedding_model})`);
        } else {
            const errorText = await fastapiResponse.text();
            messages.push(`❌ FastAPI Error: ${fastapiResponse.status} - ${errorText}`);
        }

        alert(messages.join('\n\n'));
        updateStatus('API Tests Complete', messages.includes('❌') ? 'inactive' : 'active');
    } catch (error) {
        console.error('Test API Error:', error);
        alert(`❌ API Test Error: ${error.message}`);
        updateStatus('Network Error', 'inactive');
    } finally {
        testApiBtn.disabled = false;
        testApiBtn.innerHTML = '<i class="fas fa-flask"></i> Test API';
    }
}

// Extract Meeting ID
function extractMeetingId() {
    const url = meetingLinkInput.value.trim();
    if (!url) {
        alert('Please enter a Google Meet link');
        return;
    }

    const match = url.match(/https?:\/\/meet\.google\.com\/([a-z]{3}-[a-z]{4}-[a-z]{3})/i);
    if (match && match[1]) {
        CONFIG.MEETING_ID = match[1];
        startBtn.disabled = false;
        updateStatus(`Ready to join: ${CONFIG.MEETING_ID}`, 'inactive');
        extractBtn.innerHTML = '<i class="fas fa-check"></i> Ready';
        extractBtn.disabled = true;
        console.log('Meeting ID extracted:', CONFIG.MEETING_ID);
    } else {
        alert('Invalid Google Meet URL. Please use format: https://meet.google.com/abc-def-ghi');
    }
}

// Start Meeting
async function startMeeting() {
    if (!CONFIG.MEETING_ID) {
        alert('Please extract meeting ID first');
        return;
    }
    try {
        startBtn.disabled = true;
        updateStatus('Connecting...', 'connecting');

        const response = await fetch(`${CONFIG.VEXA_BASE_URL}/bots`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-API-Key': CONFIG.VEXA_API_KEY
            },
            body: JSON.stringify({
                platform: CONFIG.MEETING_PLATFORM,
                native_meeting_id: CONFIG.MEETING_ID,
                bot_name: 'SpikedAI Bot'
            })
        });

        if (!response.ok) {
            throw new Error('Failed to start meeting');
        }

        meetingActive = true;
        isDemoMode = false;
        startBtn.disabled = true;
        demoBtn.disabled = true;
        stopBtn.disabled = false;
        updateStatus('Meeting Active', 'active');

        transcriptContainer.innerHTML = '';
        transcriptData = [];
        processedTranscripts.clear();
        lastSpeaker = null;
        lastMessageElement = null;

        transcriptInterval = setInterval(fetchTranscript, CONFIG.POLL_INTERVAL);
        questionInterval = setInterval(generateQuestionsFromContext, CONFIG.QUESTION_INTERVAL);

        console.log('Meeting started successfully');
    } catch (error) {
        console.error('Error starting meeting:', error);
        alert('Failed to start meeting: ' + error.message);
        startBtn.disabled = false;
        updateStatus('Connection Failed', 'inactive');
    }
}

// Stop Meeting
async function stopMeeting() {
    try {
        updateStatus('Ending...', 'connecting');

        if (CONFIG.MEETING_ID && !isDemoMode) {
            const response = await fetch(`${CONFIG.VEXA_BASE_URL}/bots/${CONFIG.MEETING_PLATFORM}/${CONFIG.MEETING_ID}`, {
                method: 'DELETE',
                headers: {
                    'X-API-Key': CONFIG.VEXA_API_KEY
                }
            });

            if (!response.ok) {
                throw new Error('Failed to stop meeting');
            }
        }

        meetingActive = false;
        isDemoMode = false;
        startBtn.disabled = false;
        demoBtn.disabled = false;
        stopBtn.disabled = true;
        updateStatus('Meeting Ended', 'inactive');

        clearInterval(transcriptInterval);
        clearInterval(questionInterval);

        console.log('Meeting stopped successfully');
    } catch (error) {
        console.error('Error stopping meeting:', error);
        alert('Failed to stop meeting: ' + error.message);
    }
}

// Update Status
function updateStatus(text, type) {
    meetingStatus.innerHTML = `<i class="fas fa-circle"></i> <span>${text}</span>`;
    meetingStatus.className = `status ${type}`;
}

// Fetch Transcript
async function fetchTranscript() {
    if (!meetingActive) return;

    try {
        const response = await fetch(`${CONFIG.VEXA_BASE_URL}/transcripts/${CONFIG.MEETING_PLATFORM}/${CONFIG.MEETING_ID}`, {
            headers: {
                'X-API-Key': CONFIG.VEXA_API_KEY
            }
        });

        if (!response.ok) {
            const errorText = await response.text();
            console.error('Transcript fetch error:', errorText);
            return;
        }

        const data = await response.json();
        const segments = Array.isArray(data) ? data : (data.segments || []);

        const newSegments = segments.filter(segment => {
            if (!segment.text || !segment.text.trim()) return false;
            
            const segmentId = `${segment.speaker}-${segment.text.trim()}-${Math.floor(segment.start_time || 0)}`;
            
            if (processedTranscripts.has(segmentId)) return false;
            
            const text = segment.text.trim();
            if (text.length < 3) return false;
            
            const fillerPhrases = ['thank you', 'okay', 'yeah', 'yes', 'no', 'hello', 'hi'];
            if (fillerPhrases.includes(text.toLowerCase()) && 
                transcriptData.some(t => t.text && t.text.toLowerCase() === text.toLowerCase())) {
                return false;
            }
            
            processedTranscripts.add(segmentId);
            return true;
        });

        if (newSegments.length > 0) {
            console.log('Processing', newSegments.length, 'new segments');
        }
        
        newSegments.forEach(segment => {
            addTranscriptMessage(segment);
            transcriptData.push(segment);

            if (isQuestion(segment.text)) {
                handleQuestionDetection(segment.speaker, segment.text);
            }
        });

        if (newSegments.length > 0) {
            updateContext();
        }
    } catch (error) {
        console.error('Error fetching transcript:', error);
    }
}

// Add Transcript Message
function addTranscriptMessage(segment) {
    const timestamp = segment.start_time ? new Date(segment.start_time * 1000) : new Date();
    const timeStr = timestamp.toLocaleTimeString();
    const speaker = segment.speaker || 'Unknown';

    if (lastSpeaker === speaker && lastMessageElement) {
        const existingText = lastMessageElement.querySelector('.message-text');
        if (existingText.textContent !== segment.text) {
            existingText.textContent = segment.text;
            
            const timeElement = lastMessageElement.querySelector('.message-time');
            timeElement.textContent = timeStr;
            
            transcriptContainer.scrollTop = transcriptContainer.scrollHeight;
        }
    } else {
        const messageDiv = document.createElement('div');
        messageDiv.className = 'message';

        messageDiv.innerHTML = `
            <div class="message-header">
                <div class="speaker-icon">${speaker.charAt(0).toUpperCase()}</div>
                <span class="speaker-name">${speaker}</span>
                <span class="message-time">${timeStr}</span>
            </div>
            <div class="message-text">${segment.text}</div>
        `;

        transcriptContainer.appendChild(messageDiv);
        lastMessageElement = messageDiv;
        lastSpeaker = speaker;
        
        transcriptContainer.scrollTop = transcriptContainer.scrollHeight;
    }
}

// Check if text is a question
function isQuestion(text) {
    if (!text || text.trim().length < 5) return false;
    
    const questionWords = ['what', 'when', 'who', 'where', 'why', 'how', 'which', 'can', 'could', 'would', 'will', 'is', 'are', 'do', 'does', 'did', 'should', 'shall', 'may', 'might'];
    const firstWord = text.trim().toLowerCase().split(' ')[0].replace(/[^a-z]/g, '');
    
    return questionWords.includes(firstWord) || text.trim().endsWith('?');
}

// Handle Question Detection
function handleQuestionDetection(speaker, text) {
    const now = Date.now();
    if (now - lastQuestionTime < 10000) return;
    
    lastQuestionTime = now;
    askAutoQuestion(text, speaker);
}

// Update Context
async function updateContext() {
    if (transcriptData.length === 0) return;

    try {
        const recentMessages = transcriptData.slice(-10)
            .map(msg => `${msg.speaker || 'Unknown'}: ${msg.text}`)
            .join('\n');

        contextData = recentMessages;
        contextContent.textContent = recentMessages;

        generateInsights();
    } catch (error) {
        console.error('Error updating context:', error);
    }
}

// Generate Questions from Context
async function generateQuestionsFromContext() {
    if (!meetingActive || !contextData) return;

    try {
        const response = await fetch(`${CONFIG.FASTAPI_URL}/generate_questions`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                context: contextData,
                num_questions: 4
            })
        });

        if (!response.ok) {
            throw new Error('Failed to generate questions');
        }

        const data = await response.json();
        displaySuggestedQuestions(data.questions, data.golden_question);
    } catch (error) {
        console.error('Error generating questions:', error);
    }
}

// Display Suggested Questions
function displaySuggestedQuestions(questions, goldenQuestion = null) {
    suggestedQuestions.innerHTML = '';
    
    if (goldenQuestion) {
        const goldenDiv = document.createElement('div');
        goldenDiv.className = 'question-item golden-question';
        goldenDiv.textContent = goldenQuestion;
        goldenDiv.onclick = () => askManualQuestion(goldenQuestion);
        suggestedQuestions.appendChild(goldenDiv);
    }
    
    questions.forEach(question => {
        const questionDiv = document.createElement('div');
        questionDiv.className = 'question-item';
        questionDiv.textContent = question;
        questionDiv.onclick = () => askManualQuestion(question);
        suggestedQuestions.appendChild(questionDiv);
    });
}

// Send Manual Question
function sendManualQuestion() {
    const question = manualChatInput.value.trim();
    if (!question) return;

    manualChatInput.value = '';
    askManualQuestion(question);
}

// Ask Manual Question
async function askManualQuestion(question) {
    addChatMessage(question, 'question', manualChatMessages);

    const loadingDiv = addChatMessage('Thinking...', 'answer', manualChatMessages, true);

    try {
        const answer = await processQuestion(question);
        updateChatMessage(loadingDiv, answer);
        
        currentQuestion = question;
        currentAnswer = answer;
        
        generateFollowUpQuestions(question, answer);
    } catch (error) {
        console.error('Error answering manual question:', error);
        updateChatMessage(loadingDiv, 'Sorry, I encountered an error while processing your question.');
    }
}

// Ask Auto-Detected Question
async function askAutoQuestion(question, speaker = 'Unknown') {
    addChatMessage(`🎤 ${speaker}: "${question}"`, 'question', autoQaTop);

    const loadingDiv = addChatMessage('Analyzing...', 'answer', autoQaTop, true);

    try {
        const answer = await processQuestion(question);
        updateChatMessage(loadingDiv, answer);
        
        currentQuestion = question;
        currentAnswer = answer;
        
        generateFollowUpQuestions(question, answer);
    } catch (error) {
        console.error('Error answering auto question:', error);
        updateChatMessage(loadingDiv, 'Sorry, I encountered an error while processing this question.');
    }
}

// Process Question
async function processQuestion(question) {
    try {
        const response = await fetch(`${CONFIG.FASTAPI_URL}/ask`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                question: question,
                context: contextData
            })
        });

        if (!response.ok) {
            throw new Error('Failed to get answer');
        }

        const data = await response.json();
        return data.answer;
    } catch (error) {
        console.error('Error processing question:', error);
        throw error;
    }
}

// Generate Follow-up Questions
async function generateFollowUpQuestions(question, answer) {
    if (!question || !answer) return;

    try {
        const response = await fetch(`${CONFIG.FASTAPI_URL}/generate_followups`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                question: question,
                answer: answer,
                num_followups: 3
            })
        });

        if (!response.ok) {
            throw new Error('Failed to generate follow-ups');
        }

        const data = await response.json();
        displayFollowUpQuestions(data.followups);
    } catch (error) {
        console.error('Error generating follow-ups:', error);
    }
}

// Display Follow-up Questions
function displayFollowUpQuestions(followups) {
    followupQuestions.innerHTML = '';
    
    followups.forEach(question => {
        const questionDiv = document.createElement('div');
        questionDiv.className = 'question-item';
        questionDiv.textContent = question;
        questionDiv.onclick = () => {
            askManualQuestion(question);
            document.querySelector('.section:nth-child(3) .section-content').scrollIntoView({ behavior: 'smooth' });
        };
        followupQuestions.appendChild(questionDiv);
    });
}

// Generate Insights
async function generateInsights() {
    if (!meetingActive || transcriptData.length < 5) return;

    try {
        const transcriptText = transcriptData.map(t => `${t.speaker}: ${t.text}`).join('\n');
        
        const response = await fetch(`${CONFIG.FASTAPI_URL}/generate_insights`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                transcript: transcriptText
            })
        });

        if (!response.ok) {
            throw new Error('Failed to generate insights');
        }

        const data = await response.json();
        updateInsights(data);
    } catch (error) {
        console.error('Error generating insights:', error);
    }
}

// Update Insights
function updateInsights(insights) {
    participantsList.innerHTML = '';
    insights.participants.forEach(participant => {
        const sentiment = insights.sentiments[participant] || 'neutral';
        const expectation = insights.expectations[participant] || 'Not specified';
        
        const participantDiv = document.createElement('div');
        participantDiv.className = 'participant-item';
        participantDiv.innerHTML = `
            <div class="participant-avatar">${participant.charAt(0).toUpperCase()}</div>
            <div class="participant-details">
                <div class="participant-name">${participant}</div>
                <div class="participant-sentiment sentiment-${sentiment}">
                    <i class="fas fa-${getSentimentIcon(sentiment)}"></i>
                    ${sentiment} • ${expectation}
                </div>
            </div>
        `;
        participantsList.appendChild(participantDiv);
    });

    meetingSummary.textContent = insights.meeting_summary;

    actionItems.innerHTML = '';
    insights.action_items.forEach(item => {
        const itemDiv = document.createElement('div');
        itemDiv.className = 'action-item';
        itemDiv.textContent = item;
        actionItems.appendChild(itemDiv);
    });
}

// Get Sentiment Icon
function getSentimentIcon(sentiment) {
    switch (sentiment.toLowerCase()) {
        case 'positive': return 'smile';
        case 'negative': return 'frown';
        default: return 'meh';
    }
}

// Download Meeting Report
async function downloadMeetingReport() {
    if (!meetingActive || transcriptData.length === 0) {
        alert('No meeting data available to generate report');
        return;
    }

    try {
        const transcriptText = transcriptData.map(t => `${t.speaker}: ${t.text}`).join('\n');

        // Request insights from AI
        const insightsResponse = await fetch(`${CONFIG.FASTAPI_URL}/generate_insights`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ transcript: transcriptText })
        });

        if (!insightsResponse.ok) throw new Error('Failed to generate insights');

        const insights = await insightsResponse.json();

        // Prepare report data for /generate_report
        const reportData = {
            title: "Meeting Summary Report",
            date: new Date().toLocaleDateString(),
            participants: insights.participants.map(name => ({
                name,
                sentiment: insights.sentiments[name] || "neutral",
                expectation: insights.expectations[name] || "Not specified"
            })),
            summary: insights.meeting_summary,
            actionItems: insights.action_items || [],
            qa: insights.qa || []  // optional: if QA is part of insights
        };

        // Call PDF generation endpoint
        const reportResponse = await fetch(`${CONFIG.FASTAPI_URL}/generate_report`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(reportData)
        });

        if (!reportResponse.ok) throw new Error('Failed to generate PDF report');

        const blob = await reportResponse.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `meeting_report_${new Date().toISOString().split('T')[0]}.pdf`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);

    } catch (error) {
        console.error('Error generating report:', error);
        alert('Failed to generate meeting report: ' + error.message);
    }
}


// Handle PDF Upload
async function handlePDFUpload(event) {
    const files = Array.from(event.target.files);
    if (files.length === 0) return;

    uploadedPDFs = files;
    pdfStatus.className = 'pdf-status processing';
    pdfStatus.innerHTML = `<div class="loading-text"><div class="loading"></div>Processing ${files.length} PDF(s)...</div>`;

    try {
        let allContent = '';
        
        for (const file of files) {
            const formData = new FormData();
            formData.append('file', file);
            
            const response = await fetch(`${CONFIG.FASTAPI_URL}/upload`, {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                throw new Error(`Failed to upload ${file.name}`);
            }

            const data = await response.json();
            console.log(`Uploaded ${file.name}:`, data);
        }
        
        pdfStatus.className = 'pdf-status success';
        pdfStatus.innerHTML = `✅ ${files.length} PDF(s) uploaded successfully`;
        
    } catch (error) {
        console.error('Error uploading PDFs:', error);
        pdfStatus.className = 'pdf-status error';
        pdfStatus.innerHTML = `❌ Error uploading PDFs: ${error.message}`;
    }
}

// Add Chat Message
function addChatMessage(message, type, container, isLoading = false) {
    const messageDiv = document.createElement('div');
    messageDiv.className = `chat-message chat-${type}`;
    
    if (isLoading) {
        messageDiv.innerHTML = `<div class="loading-text"><div class="loading"></div>${message}</div>`;
    } else {
        messageDiv.textContent = message;
    }

    container.appendChild(messageDiv);
    container.scrollTop = container.scrollHeight;
    return messageDiv;
}

// Update Chat Message
function updateChatMessage(messageDiv, newContent) {
    messageDiv.innerHTML = newContent;
    messageDiv.parentElement.scrollTop = messageDiv.parentElement.scrollHeight;
}

console.log('AI Meeting Assistant initialized');