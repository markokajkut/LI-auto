# n8n Integration Guide

This guide explains how to integrate n8n with the LinkedIn API to create an autonomous AI-powered chat system.

## Overview

When a target profile responds to your outreach, the system:
1. Detects the incoming message via `incoming_message_watcher`
2. Pauses the campaign
3. Triggers an n8n webhook with message details
4. n8n generates an AI response
5. n8n sends the response directly via LinkedIn API
6. The message watcher continues monitoring for the next response

## Webhook Payload

When `incoming_message_watcher` detects a new incoming message, it sends this payload to your n8n webhook:

```json
{
  "event": "incoming_message_detected",
  "timestamp": "2025-10-24T12:00:01Z",
  "target_profile": {
    "id": 123,
    "url": "https://www.linkedin.com/in/john-doe",
    "name": "John",
    "lastname": "Doe",
    "title": "Software Engineer at TechCorp",
    "location": "San Francisco Bay Area",
    "about": "Passionate about building scalable systems and mentoring junior developers. 10+ years of experience in cloud architecture.",
    "connected": true,
    "connection_pending": false
  },
  "outreach_profile_id": 1,
  "user_id": 5,
  "new_messages": [
    {
      "sender": "John Doe",
      "content": "Thanks for reaching out! When can we chat?",
      "timestamp": "2025-10-24T12:00:00Z"
    }
  ],
  "chat_history": [
    {
      "sender": "You",
      "content": "Hi John, I noticed your work at TechCorp and was impressed by your cloud architecture experience.",
      "timestamp": "2025-10-23T10:00:00Z",
      "type": "sent"
    },
    {
      "sender": "John Doe",
      "content": "Thanks for reaching out! When can we chat?",
      "timestamp": "2025-10-24T12:00:00Z",
      "type": "received"
    }
  ],
  "callback": {
    "task_name": "send_ai_response",
    "description": "Call this Celery task to send AI response back to target"
  }
}
```

**Key Fields:**

- **`target_profile`**: Complete profile information for AI context
  - `name`, `lastname`: Target's name
  - `title`: Current job title
  - `location`: Geographic location
  - `about`: Profile summary/bio
  - `connected`: Connection status
  
- **`new_messages`**: Only the newly detected incoming messages
  - Used to identify what triggered the webhook
  
- **`chat_history`**: Complete conversation history (all messages)
  - Provides full context for AI response generation
  - Includes both sent and received messages
  - Shows conversation flow and previous topics
  
- **`user_id`**: Required for n8n to call `send_ai_response` task back

- **`callback`**: Tells n8n which Celery task to trigger with the AI response

## n8n Workflow Setup

### Step 1: Webhook Trigger

Create a webhook trigger node:

```yaml
Node Type: Webhook
Method: POST
Path: /webhook/linkedin-chat
Authentication: Header Auth (optional)
  - Name: X-API-Key
  - Value: your_secret_key
```

### Step 2: Extract Context

Use a Code node to extract relevant information:

```javascript
// Extract the latest message and target context
const latestMessage = $input.item.json.new_messages[0].content;
const target = $input.item.json.target_profile;
const chatHistory = $input.item.json.chat_history;

// Build rich context for AI
const targetContext = `
Name: ${target.name} ${target.lastname}
Title: ${target.title || 'N/A'}
Location: ${target.location || 'N/A'}
About: ${target.about || 'N/A'}
Connection Status: ${target.connected ? 'Connected' : 'Not Connected'}
`.trim();

// Format chat history for AI context
const formattedHistory = chatHistory.map(msg => {
  const sender = msg.type === 'sent' ? 'You' : target.name;
  const timestamp = msg.timestamp ? new Date(msg.timestamp).toLocaleString() : '';
  return `${sender} (${timestamp}): ${msg.content}`;
}).join('\n');

return {
  latestMessage,
  targetName: target.name,
  targetFullName: `${target.name} ${target.lastname}`,
  targetTitle: target.title,
  targetLocation: target.location,
  targetAbout: target.about,
  targetContext,  // Full context for AI prompt
  chatHistory: formattedHistory,  // Formatted conversation history
  targetProfileUrl: target.url,
  targetProfileId: target.id,
  outreachProfileId: $input.item.json.outreach_profile_id,
  userId: $input.item.json.user_id
};
```

### Step 3: Generate AI Response

Use an OpenAI or Anthropic node:

**OpenAI (ChatGPT) Example:**
```yaml
Node Type: OpenAI Chat Model
Model: gpt-4
System Message: |
  You are a professional reaching out for business collaboration.
  Your goal is to be helpful, authentic, and schedule a meeting.
  Keep responses concise (2-3 sentences).
  
  TARGET PROFILE CONTEXT:
  {{ $json.targetContext }}
  
  CONVERSATION HISTORY:
  {{ $json.chatHistory }}
  
  INSTRUCTIONS:
  - Reference their background naturally if relevant
  - Continue the conversation flow naturally
  - Be specific about meeting times/options
  - Match their communication style (formal/casual)
  - Show genuine interest in their work
  - Don't repeat information already discussed

User Message: {{ $json.latestMessage }}
```

**Claude Example:**
```yaml
Node Type: Anthropic Claude
Model: claude-3-sonnet-20240229
System: |
  You are a professional reaching out for business collaboration.
  
  TARGET PROFILE:
  {{ $json.targetContext }}
  
  CONVERSATION HISTORY:
  {{ $json.chatHistory }}
  
  Your goal is to be helpful, build rapport, and move toward scheduling a meeting.
  
Prompt: |
  They responded: "{{ $json.latestMessage }}"
  
  Write a professional, personalized reply (2-3 sentences) that:
  - Acknowledges their message
  - Shows you understand their background
  - Continues the conversation naturally
  - Proposes specific next steps or meeting times
  - Avoids repeating previous topics
```

### Step 4: Send Response via Celery Task

Use an HTTP Request node to trigger the `send_ai_response` Celery task:

```yaml
Node Type: HTTP Request
Method: POST
URL: http://YOUR_CELERY_FLOWER_URL/api/task/send/send_ai_response
# OR use your own endpoint that triggers the task

Authentication: Basic Auth (if using Flower)

Headers:
  Content-Type: application/json

Body (JSON):
{
  "args": [
    {{ $json.target_profile.id }},
    "{{ $json.target_profile.url }}",
    {{ $json.outreach_profile_id }},
    {{ $json.user_id }},
    "{{ $json.aiResponse }}"
  ]
}
```

**Alternative: Python Script to Trigger Task**

If you prefer, create a simple Python endpoint that n8n can call:

```python
# app/api/tasks.py
from fastapi import APIRouter
from pydantic import BaseModel
from app.tasks.campaign_watchers import send_ai_response

router = APIRouter()

class SendAIResponseRequest(BaseModel):
    target_profile_id: int
    target_url: str
    outreach_profile_id: int
    user_id: int
    ai_message: str

@router.post("/tasks/send-ai-response")
async def trigger_send_ai_response(request: SendAIResponseRequest):
    """Trigger the send_ai_response Celery task."""
    task = send_ai_response.delay(
        request.target_profile_id,
        request.target_url,
        request.outreach_profile_id,
        request.user_id,
        request.ai_message
    )
    return {"status": "queued", "task_id": task.id}
```

Then n8n calls:
```yaml
URL: https://your-api.com/tasks/send-ai-response
Body:
{
  "target_profile_id": {{ $json.target_profile.id }},
  "target_url": "{{ $json.target_profile.url }}",
  "outreach_profile_id": {{ $json.outreach_profile_id }},
  "user_id": {{ $json.user_id }},
  "ai_message": "{{ $json.aiResponse }}"
}
```

### Step 5: Error Handling (Optional)

Add an error handler to log failures:

```yaml
Node Type: HTTP Request
Method: POST
URL: https://your-logging-service.com/log
Body:
{
  "event": "ai_response_failed",
  "error": "{{ $json.error }}",
  "target": "{{ $json.targetProfileUrl }}"
}
```

## Complete n8n Workflow JSON

```json
{
  "name": "LinkedIn AI Auto-Reply",
  "nodes": [
    {
      "name": "Webhook",
      "type": "n8n-nodes-base.webhook",
      "position": [250, 300],
      "parameters": {
        "path": "linkedin-chat",
        "responseMode": "lastNode",
        "options": {}
      }
    },
    {
      "name": "Extract Context",
      "type": "n8n-nodes-base.code",
      "position": [450, 300],
      "parameters": {
        "jsCode": "// See Step 2 code above"
      }
    },
    {
      "name": "Generate AI Response",
      "type": "@n8n/n8n-nodes-langchain.openAi",
      "position": [650, 300],
      "parameters": {
        "model": "gpt-4",
        "messages": {
          "values": [
            {
              "role": "system",
              "content": "=You are a professional...\nTarget: {{ $json.targetName }}\nHistory:\n{{ $json.formattedHistory }}"
            },
            {
              "role": "user",
              "content": "={{ $json.latestMessage }}"
            }
          ]
        }
      },
      "credentials": {
        "openAiApi": "OpenAI Account"
      }
    },
    {
      "name": "Send via LinkedIn",
      "type": "n8n-nodes-base.httpRequest",
      "position": [850, 300],
      "parameters": {
        "url": "https://your-api.com/profiles/outreach/send-message",
        "method": "POST",
        "authentication": "genericCredentialType",
        "genericAuthType": "httpHeaderAuth",
        "sendHeaders": true,
        "headerParameters": {
          "parameters": [
            {
              "name": "Content-Type",
              "value": "application/json"
            }
          ]
        },
        "sendBody": true,
        "bodyParameters": {
          "parameters": [
            {
              "name": "outreach_profile_id",
              "value": "={{ $('Extract Context').item.json.outreachProfileId }}"
            },
            {
              "name": "target_profile_url",
              "value": "={{ $('Extract Context').item.json.targetProfileUrl }}"
            },
            {
              "name": "message",
              "value": "={{ $json.message.content }}"
            }
          ]
        }
      },
      "credentials": {
        "httpHeaderAuth": "LinkedIn API Auth"
      }
    }
  ],
  "connections": {
    "Webhook": {
      "main": [[{ "node": "Extract Context", "type": "main", "index": 0 }]]
    },
    "Extract Context": {
      "main": [[{ "node": "Generate AI Response", "type": "main", "index": 0 }]]
    },
    "Generate AI Response": {
      "main": [[{ "node": "Send via LinkedIn", "type": "main", "index": 0 }]]
    }
  }
}
```

## Celery Tasks Used by n8n

### send_ai_response (Recommended)

**Task Name:** `send_ai_response`

**Description:** Celery task that sends the AI-generated response to the target profile.

**Arguments:**
1. `target_profile_id` (int): ID of the target profile
2. `target_url` (str): LinkedIn URL of the target
3. `outreach_profile_id` (int): ID of the outreach profile
4. `user_id` (int): ID of the user
5. `ai_message` (str): The AI-generated message to send

**What It Does:**
1. ✅ Sends the message via LinkedIn
2. ✅ Fetches updated chat history
3. ✅ Stores all messages in `ChatHistory` table
4. ✅ Returns task status

**Example Call (via Flower API):**
```bash
curl -X POST http://localhost:5555/api/task/send/send_ai_response \
  -H "Content-Type: application/json" \
  -d '{
    "args": [
      123,
      "https://www.linkedin.com/in/john-doe",
      1,
      5,
      "That sounds great! I am available Tuesday or Thursday afternoon."
    ]
  }'
```

**Response:**
```json
{
  "status": "success",
  "message_sent": true,
  "chat_history_updated": true
}
```

---

## Alternative: API Endpoint Wrapper

If you prefer using an API endpoint instead of calling Celery directly, create a simple wrapper:

### POST /tasks/send-ai-response

**Request:**
```json
{
  "target_profile_id": 123,
  "target_url": "https://www.linkedin.com/in/john-doe",
  "outreach_profile_id": 1,
  "user_id": 5,
  "ai_message": "That sounds great! Tuesday afternoon works for me."
}
```

**Response:**
```json
{
  "status": "queued",
  "task_id": "abc-123-def-456"
}
```

**Implementation:**
```python
# app/api/tasks.py
from fastapi import APIRouter
from pydantic import BaseModel
from app.tasks.campaign_watchers import send_ai_response

router = APIRouter()

class SendAIResponseRequest(BaseModel):
    target_profile_id: int
    target_url: str
    outreach_profile_id: int
    user_id: int
    ai_message: str

@router.post("/tasks/send-ai-response")
async def trigger_send_ai_response(request: SendAIResponseRequest):
    """Queue the send_ai_response Celery task."""
    task = send_ai_response.delay(
        request.target_profile_id,
        request.target_url,
        request.outreach_profile_id,
        request.user_id,
        request.ai_message
    )
    return {"status": "queued", "task_id": task.id}
```

## Environment Configuration

### Your API Settings

```bash
# In your .env or settings
N8N_WEBHOOK_URL=https://your-n8n.com/webhook/linkedin-chat
N8N_WEBHOOK_SECRET=your_secret_key  # For authentication
```

### n8n Settings

Store these as credentials in n8n:
- **LinkedIn API Base URL:** `https://your-api.com`
- **JWT Token:** Your API authentication token
- **OpenAI API Key:** For AI generation

## Testing the Integration

### 1. Test the Webhook

```bash
# Manually trigger webhook to test n8n workflow
curl -X POST https://your-n8n.com/webhook/linkedin-chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: your_secret_key" \
  -d '{
    "event": "incoming_message_detected",
    "target_profile": {
      "id": 123,
      "url": "https://www.linkedin.com/in/test-user",
      "name": "Test",
      "lastname": "User"
    },
    "outreach_profile_id": 1,
    "new_messages": [{
      "content": "Thanks for reaching out!",
      "timestamp": "2025-10-24T12:00:00Z",
      "type": "received"
    }]
  }'
```

### 2. Monitor Logs

Check your application logs for:
```
👀 Started incoming message watcher for https://linkedin.com/in/test-user
📩 New incoming message detected from https://linkedin.com/in/test-user
🔔 Triggering n8n webhook...
✅ n8n webhook triggered successfully
```

### 3. Check n8n Execution

In n8n UI:
- Go to "Executions"
- Find the latest execution
- Verify each node executed successfully
- Check the final HTTP request to your API

## Advanced: Conversation Memory

To maintain context across multiple messages, you can:

1. **Store conversation state in n8n:**
```javascript
// In n8n Code node
const conversationId = `${$json.userId}_${$json.targetProfileId}`;
// Store in n8n's built-in storage or external DB
```

2. **Query your API for full history:**
```yaml
Node Type: HTTP Request
URL: https://your-api.com/chats/history
Parameters:
  outreach_profile_id: {{ $json.outreachProfileId }}
  target_profile_id: {{ $json.targetProfile.id }}
```

3. **Use AI with long-term memory:**
   - OpenAI Assistants API (with threads)
   - LangChain with memory stores
   - Vector database for semantic search

## Troubleshooting

### Webhook Not Triggering

1. Check n8n webhook URL in your settings:
```python
# app/settings.py
N8N_WEBHOOK_URL = "https://your-n8n.com/webhook/linkedin-chat"
```

2. Verify network connectivity:
```bash
curl https://your-n8n.com/webhook/linkedin-chat
```

3. Check watcher logs:
```bash
# In your application
grep "Triggering n8n webhook" celery.log
```

### AI Response Not Sending

1. Check authentication token in n8n
2. Verify API endpoint is correct
3. Check rate limits on your API
4. Review n8n execution logs

### Message Not Detected

1. Verify `ChatHistory` baseline was stored after sending message
2. Check watcher is running:
```sql
SELECT * FROM scheduled_campaign_tasks 
WHERE task_name = 'incoming_message_watcher' 
AND status = 'scheduled';
```

3. Confirm watcher interval:
```python
# Default: 5 minutes
CELERY_WORKER_CHECK_INTERVAL = 300
```

## Security Best Practices

1. **Use HTTPS** for n8n webhook
2. **Authenticate webhook calls** with API key or HMAC signature
3. **Validate webhook payload** before processing
4. **Rate limit** your n8n webhook endpoint
5. **Store credentials securely** in n8n
6. **Use environment variables** for sensitive data
7. **Log all interactions** for audit trail

## Summary

✅ **Incoming message detected** → Watcher triggers n8n webhook  
✅ **n8n generates AI response** → Using OpenAI/Claude  
✅ **n8n sends message** → Via your existing API endpoint  
✅ **Watcher continues monitoring** → Autonomous conversation loop  

This creates a fully autonomous AI-powered conversation system! 🤖💬

