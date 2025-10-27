# send_ai_response Celery Task

## Overview

The `send_ai_response` Celery task is designed to be called by n8n (or any external system) to send AI-generated responses back to target profiles on LinkedIn.

This task handles the complete flow:
1. ✅ Sends the message via LinkedIn
2. ✅ Fetches updated chat history
3. ✅ Stores conversation in database
4. ✅ Returns execution status

---

## Task Signature

```python
@celery_app.task(name="send_ai_response", bind=True)
def send_ai_response(
    self,
    target_profile_id: int,
    target_url: str,
    outreach_profile_id: int,
    user_id: int,
    ai_message: str
)
```

### Parameters

| Parameter | Type | Description |
|-----------|------|-------------|
| `target_profile_id` | int | Database ID of the target LinkedIn profile |
| `target_url` | str | Full LinkedIn URL of the target (e.g., `https://www.linkedin.com/in/john-doe`) |
| `outreach_profile_id` | int | Database ID of the outreach profile to send from |
| `user_id` | int | Database ID of the user who owns the outreach profile |
| `ai_message` | str | The AI-generated message text to send |

### Returns

```python
{
    "status": "success",  # or "failed" or "error"
    "message_sent": True,  # Boolean
    "chat_history_updated": True  # Boolean
}
```

---

## How It Works

### Step-by-Step Execution

```python
# 1. Get LinkedIn service for the outreach profile
session_manager = LinkedInSessionManager()
linkedin_service = session_manager.get_service(outreach_profile_id)

# 2. Send the AI-generated message
message_sent = linkedin_service.send_message(target_url, ai_message)

# 3. Fetch updated chat history from LinkedIn
all_messages = linkedin_service.get_all_messages_from_chat(target_url)

# 4. Store in database (bulk insert)
db.query(ChatHistory).filter(...).delete()  # Clear old history
db.bulk_save_objects(chat_records)  # Insert all messages
db.commit()

# 5. Return status
return {"status": "success", "message_sent": True, ...}
```

---

## Integration with n8n

### Webhook Payload (from your system)

When `incoming_message_watcher` detects a new message, it triggers n8n with:

```json
{
  "event": "incoming_message_detected",
  "target_profile": {
    "id": 123,
    "url": "https://www.linkedin.com/in/john-doe"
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
  "callback": {
    "task_name": "send_ai_response",
    "description": "Call this Celery task to send AI response back to target"
  }
}
```

### n8n Workflow

```
1. Webhook receives incoming message data
   ↓
2. AI generates response (OpenAI/Claude/etc.)
   ↓
3. HTTP Request to trigger send_ai_response
   ↓
4. Task sends message via LinkedIn
   ↓
5. Chat history updated in database
```

---

## Triggering the Task

### Option 1: Via Celery Flower API

If you have Flower running (Celery monitoring tool):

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
  "task-id": "abc-123-def-456",
  "state": "PENDING"
}
```

---

### Option 2: Via Custom API Endpoint (Recommended)

Create a FastAPI endpoint wrapper:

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
    return {
        "status": "queued",
        "task_id": task.id,
        "message": "AI response task queued successfully"
    }
```

**Register the router:**
```python
# app/main.py
from app.api import tasks

app.include_router(tasks.router)
```

**n8n HTTP Request node:**
```yaml
URL: https://your-api.com/tasks/send-ai-response
Method: POST
Headers:
  Content-Type: application/json
Body:
{
  "target_profile_id": {{ $json.target_profile.id }},
  "target_url": "{{ $json.target_profile.url }}",
  "outreach_profile_id": {{ $json.outreach_profile_id }},
  "user_id": {{ $json.user_id }},
  "ai_message": "{{ $json.aiResponse }}"
}
```

---

### Option 3: Direct Python Call

```python
from app.tasks.campaign_watchers import send_ai_response

# Async (queues the task)
task = send_ai_response.delay(
    target_profile_id=123,
    target_url="https://www.linkedin.com/in/john-doe",
    outreach_profile_id=1,
    user_id=5,
    ai_message="That sounds great! Tuesday works for me."
)

print(f"Task queued: {task.id}")
```

---

## Error Handling

### Possible Errors

| Error | Cause | Solution |
|-------|-------|----------|
| `message_send_failed` | LinkedIn service couldn't send message | Check LinkedIn session, verify target is connected |
| `LinkedInServiceNotAvailable` | No active LinkedIn service for outreach profile | Re-login to LinkedIn for that profile |
| `Exception` | Generic error during execution | Check logs for details, verify all parameters |

### Task Return Values

**Success:**
```json
{
  "status": "success",
  "message_sent": true,
  "chat_history_updated": true
}
```

**Failure:**
```json
{
  "status": "failed",
  "reason": "message_send_failed"
}
```

**Error:**
```json
{
  "status": "error",
  "error": "AttributeError: 'NoneType' object has no attribute 'send_message'"
}
```

---

## Database Updates

### ChatHistory Table

After sending a message, the task:

1. **Deletes old chat history:**
```sql
DELETE FROM chat_history 
WHERE target_profile_id = 123 
  AND outreach_profile_id = 1;
```

2. **Bulk inserts all messages:**
```sql
INSERT INTO chat_history (
  outreach_profile_id,
  target_profile_id,
  message_role,
  content,
  message_sent_at
) VALUES 
  (1, 123, 'sent', 'Hi John...', '2025-10-23 10:00:00'),
  (1, 123, 'received', 'Thanks...', '2025-10-24 12:00:00'),
  (1, 123, 'sent', 'That sounds great...', '2025-10-24 12:05:00');
```

This ensures the complete conversation history is always up-to-date.

---

## Monitoring

### Check Task Status

**Via Flower Web UI:**
```
http://localhost:5555/task/{task_id}
```

**Via Python:**
```python
from celery.result import AsyncResult

result = AsyncResult(task_id)
print(result.state)  # PENDING, SUCCESS, FAILURE
print(result.result)  # Task return value
```

### Check Logs

```bash
# Celery worker logs
tail -f celery.log | grep "send_ai_response"

# Filter for specific target
tail -f celery.log | grep "john-doe"
```

### Database Queries

**Check recent AI responses:**
```sql
SELECT 
    ch.outreach_profile_id,
    tlp.profile_url AS target,
    ch.content,
    ch.message_sent_at
FROM chat_history ch
JOIN target_linkedin_profiles tlp ON ch.target_profile_id = tlp.id
WHERE ch.message_role = 'sent'
ORDER BY ch.message_sent_at DESC
LIMIT 10;
```

**Verify conversation baseline:**
```sql
SELECT 
    target_profile_id,
    COUNT(*) AS message_count,
    MAX(message_sent_at) AS last_message
FROM chat_history
WHERE outreach_profile_id = 1
  AND target_profile_id = 123
GROUP BY target_profile_id;
```

---

## Complete Example: n8n to Task

### n8n Workflow Steps

```
┌─────────────────────────────────────────────┐
│ 1. Webhook: Receive incoming message alert  │
└─────────────────────────────────────────────┘
               ↓
┌─────────────────────────────────────────────┐
│ 2. Code: Extract context                    │
│    - Latest message                          │
│    - Target info                             │
│    - Chat history                            │
└─────────────────────────────────────────────┘
               ↓
┌─────────────────────────────────────────────┐
│ 3. OpenAI: Generate AI response             │
│    - System: "You are a professional..."    │
│    - User: Latest message from target       │
└─────────────────────────────────────────────┘
               ↓
┌─────────────────────────────────────────────┐
│ 4. HTTP Request: Trigger send_ai_response   │
│    URL: /tasks/send-ai-response             │
│    Body: {                                   │
│      "target_profile_id": 123,              │
│      "target_url": "...",                   │
│      "ai_message": "AI response text"       │
│    }                                         │
└─────────────────────────────────────────────┘
               ↓
┌─────────────────────────────────────────────┐
│ 5. Task Executes                             │
│    - Send message via LinkedIn               │
│    - Fetch chat history                      │
│    - Store in database                       │
│    - Return success                          │
└─────────────────────────────────────────────┘
               ↓
┌─────────────────────────────────────────────┐
│ 6. Watcher Continues Monitoring              │
│    - Still running in background             │
│    - Will detect next response               │
│    - Cycle repeats...                        │
└─────────────────────────────────────────────┘
```

### Full Payload Example

**n8n → API:**
```json
{
  "target_profile_id": 123,
  "target_url": "https://www.linkedin.com/in/john-doe",
  "outreach_profile_id": 1,
  "user_id": 5,
  "ai_message": "Thanks for your interest, John! I'd love to discuss this further. I'm available Tuesday afternoon or Thursday morning. Which works better for you?"
}
```

**Task Response:**
```json
{
  "status": "queued",
  "task_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479"
}
```

**Task Result (after execution):**
```json
{
  "status": "success",
  "message_sent": true,
  "chat_history_updated": true
}
```

---

## Summary

✅ **Purpose:** Send AI responses from n8n back to LinkedIn targets  
✅ **Trigger:** Called by n8n after AI generates response  
✅ **Actions:**
  - Sends message via LinkedIn
  - Fetches updated chat history
  - Stores in database for watcher baseline
  
✅ **Integration:** Simple HTTP request from n8n  
✅ **Monitoring:** Via Flower, logs, or database queries  

**Result:** Fully autonomous AI-powered conversation system! 🤖💬

