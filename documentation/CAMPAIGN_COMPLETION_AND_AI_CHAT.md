# Campaign Completion & AI Chat Integration

This document explains how campaigns are completed, how message watchers are managed, and how AI-powered chat responses work.

## Table of Contents
1. [Campaign Completion Flow](#campaign-completion-flow)
2. [Message Watcher Cancellation](#message-watcher-cancellation)
3. [AI Chat Response Flow](#ai-chat-response-flow)
4. [API Endpoints](#api-endpoints)

---

## Campaign Completion Flow

### When Does a Campaign Complete?

A campaign completes when the **last step** is executed successfully.

### Completion Logic

```python
# In execute_campaign_step()
if campaign_history and step_number == campaign_history.number_of_steps:
    logger.info(f"🏁 Last step completed for campaign {campaign_history_id}")
    
    # 1. Cancel all active message watchers for this target
    _cancel_message_watchers_for_target(db, target_profile_id, outreach_profile_id)
    
    # 2. Mark campaign as completed
    campaign_history.status = "completed"
    campaign_history.finished_at = datetime.now(timezone.utc)
    db.commit()
```

### Example Timeline

```
Campaign: 3-step outreach
├─ Step 1: Send connection (T+1min) ✅
├─ Step 2: Send message (T+3min) ✅
│   └─ Start incoming_message_watcher
├─ Step 3: Send followup (T+6min) ✅  ← LAST STEP
    └─ Campaign completes
        ├─ Cancel all message watchers ✅
        └─ Mark campaign as completed ✅
```

---

##  Message Watcher Cancellation

### Why Cancel Watchers?

When a campaign completes without receiving a response from the target:
- ✅ **Save resources** - Stop unnecessary polling
- ✅ **Clean up** - Remove pending Celery tasks
- ✅ **Data hygiene** - Mark tasks as cancelled in database

### Cancellation Process

```python
def _cancel_message_watchers_for_target(db, target_profile_id, outreach_profile_id):
    # Find all active watchers
    active_watchers = db.query(models.ScheduledCampaignTask).filter(
        models.ScheduledCampaignTask.target_profile_id == target_profile_id,
        models.ScheduledCampaignTask.task_name == "incoming_message_watcher",
        models.ScheduledCampaignTask.status.in_(["scheduled", "executing"])
    ).all()
    
    for watcher in active_watchers:
        # Revoke Celery task
        celery_app.control.revoke(watcher.celery_task_id, terminate=True)
        
        # Update database
        watcher.status = "cancelled"
        watcher.details["cancelled_reason"] = "Campaign completed without response"
```

### Database Updates

**scheduled_campaign_tasks table:**
```sql
UPDATE scheduled_campaign_tasks
SET status = 'cancelled',
    details = jsonb_set(details, '{cancelled_reason}', '"Campaign completed without response"'),
    details = jsonb_set(details, '{cancelled_at}', '"2025-10-24T12:00:00Z"')
WHERE target_profile_id = 123
  AND task_name = 'incoming_message_watcher'
  AND status IN ('scheduled', 'executing');
```

---

## AI Chat Response Flow

### Complete Flow Diagram

```
┌─────────────────────────────────────────────────────────────┐
│ 1. Target sends message to LinkedIn                         │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ 2. incoming_message_watcher detects new message             │
│    - Compares with ChatHistory                              │
│    - Finds new incoming message                             │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ 3. Watcher takes actions:                                    │
│    - Pauses all active campaigns for target                 │
│    - Cancels scheduled campaign tasks                       │
│    - Updates ChatHistory with new messages                  │
│    - Unschedules itself                                     │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ 4. Triggers n8n webhook                                      │
│    POST https://n8n.example.com/webhook/linkedin-chat       │
│    {                                                         │
│      "event": "incoming_message_detected",                  │
│      "target_profile": {                                    │
│        "id": 123,                                           │
│        "url": "https://linkedin.com/in/john-doe"           │
│      },                                                     │
│      "outreach_profile_id": 1,                              │
│      "new_messages": [...]                                  │
│    }                                                        │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ 5. n8n processes message                                     │
│    - Calls AI (ChatGPT, Claude, etc.)                       │
│    - Generates appropriate response                         │
│    - Personalizes based on context                          │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ 6. n8n calls your send-message endpoint                      │
│    POST /profiles/outreach/send-message                     │
│    {                                                         │
│      "outreach_profile_id": 1,                              │
│      "target_profile_url": "...",                           │
│      "message": "AI generated response"                     │
│    }                                                        │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ 7. Your API sends message via LinkedIn                       │
│    - Uses LinkedInService.send_message()                    │
│    - Sends AI response to target                            │
│    - Fetches updated chat history                           │
│    - Stores in ChatHistory table                            │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ 8. Watcher continues monitoring (already running)            │
│    - No need to restart - it's already scheduled            │
│    - Monitors for next target response                      │
│    - Cycle continues automatically...                       │
└─────────────────────────────────────────────────────────────┘
```

### Detailed Steps

#### Step 2-3: Message Detection
```python
# incoming_message_watcher detects new message
if actual_incoming:
    # Pause campaigns
    paused_campaigns = pause_all_campaigns_for_target(db, target_profile_id)
    
    # Cancel scheduled tasks
    for campaign in paused_campaigns:
        cancel_scheduled_tasks_for_campaign(db, campaign.id)
    
    # Update chat history
    db.bulk_save_objects(chat_records)
    
    # Unschedule self
    update_scheduled_task_status(db, celery_task_id, "executed")
```

#### Step 4: n8n Webhook Payload
```json
{
  "event": "incoming_message_detected",
  "target_profile": {
    "id": 123,
    "url": "https://www.linkedin.com/in/john-doe"
  },
  "outreach_profile_id": 1,
  "new_messages": [
    {
      "sender": "John Doe",
      "content": "Thanks for reaching out! When can we chat?",
      "timestamp": "2025-10-24T12:00:00Z"
    }
  ],
  "timestamp": "2025-10-24T12:00:01Z"
}
```

#### Step 6-8: AI Response

n8n calls your existing send-message endpoint:

```python
# POST /profiles/outreach/send-message
@router.post("/send-message")
async def send_message_to_target(request: SendMessageRequest):
    # 1. Send message via LinkedIn
    linkedin_service.send_message(target_url, message)
    
    # 2. Fetch updated chat history (done automatically in your endpoint)
    all_messages = linkedin_service.get_all_messages_from_chat(target_url)
    
    # 3. Update ChatHistory in database
    db.bulk_save_objects(chat_records)
    
    # Note: The watcher continues running - no need to restart it!
```

---

## n8n Integration

### How n8n Sends AI Responses

After n8n generates an AI response, it calls your **existing** send-message endpoint:

**Endpoint:** `POST /profiles/outreach/send-message`

**Authentication:** Required (JWT token)

**Request Body:**
```json
{
  "outreach_profile_id": 1,
  "target_profile_url": "https://www.linkedin.com/in/john-doe",
  "message": "That sounds great! I'm available Tuesday or Thursday afternoon. Which works better for you?"
}
```

**Response:**
```json
{
  "status": "success",
  "message": "Message sent successfully"
}
```

**Note:** After sending a message, the system automatically:
1. ✅ Fetches updated chat history from LinkedIn
2. ✅ Stores it in `ChatHistory` table
3. ✅ The existing `incoming_message_watcher` continues monitoring

See **[N8N_INTEGRATION.md](./N8N_INTEGRATION.md)** for complete n8n workflow setup.

---

## Use Cases

### Use Case 1: Campaign Completes Without Response

```
Timeline:
- T+0min: Campaign starts
- T+1min: Send connection
- T+3min: Send message (start watcher)
- T+6min: Send followup
- T+6min: Campaign completes ← NO RESPONSE RECEIVED
  └─ Cancel watchers ✅
  └─ Mark campaign complete ✅
```

**Result:** Clean completion, no lingering watchers

---

### Use Case 2: Target Responds During Campaign

```
Timeline:
- T+0min: Campaign starts
- T+1min: Send connection
- T+3min: Send message (start watcher)
- T+7min: Target responds ← INCOMING MESSAGE!
  └─ Pause campaign ✅
  └─ Cancel remaining steps ✅
  └─ Trigger n8n webhook ✅
- T+7min: n8n generates AI response
- T+7min: n8n calls /profiles/outreach/send-message
  └─ Send AI message ✅
  └─ Update ChatHistory ✅
- T+12min: Watcher detects next response (still running)
  └─ Cycle continues...
```

**Result:** Seamless AI-powered conversation

---

### Use Case 3: Multiple Back-and-Forth Messages

```
Timeline:
- T+0min: Target sends message
- T+0min: Watcher detects → n8n → AI response sent
- T+5min: Target responds again
- T+5min: Watcher detects → n8n → AI response sent
- T+10min: Target responds again
- T+10min: Watcher detects → n8n → AI response sent
... (watcher continues running indefinitely)
```

**Result:** Autonomous conversation handling

---

## Configuration

### Environment Variables

```bash
# n8n webhook URL
N8N_WEBHOOK_URL=https://n8n.example.com/webhook/linkedin-chat

# Watcher check interval (seconds)
CELERY_WORKER_CHECK_INTERVAL=300  # 5 minutes
```

### n8n Workflow Setup

1. **Webhook Trigger**
   - URL: `https://n8n.example.com/webhook/linkedin-chat`
   - Method: POST
   - Authentication: Optional (API key)

2. **AI Processing Node**
   - Service: OpenAI, Claude, or custom
   - Input: `{{ $json["new_messages"][0]["content"] }}`
   - System prompt: Configure persona/context

3. **HTTP Request Node**
   - URL: `https://your-api.com/send-ai-response`
   - Method: POST
   - Headers: `Authorization: Bearer YOUR_JWT_TOKEN`
   - Body:
     ```json
     {
       "target_profile_url": "{{ $json['target_profile']['url'] }}",
       "outreach_profile_id": "{{ $json['outreach_profile_id'] }}",
       "message": "{{ $json['ai_response'] }}",
       "restart_watcher": true
     }
     ```

---

## Monitoring & Debugging

### Check Active Watchers

```sql
SELECT 
    sct.id,
    sct.target_profile_id,
    tlp.profile_url,
    sct.celery_task_id,
    sct.status,
    sct.scheduled_at,
    sct.details
FROM scheduled_campaign_tasks sct
JOIN target_linkedin_profiles tlp ON sct.target_profile_id = tlp.id
WHERE sct.task_name = 'incoming_message_watcher'
  AND sct.status IN ('scheduled', 'executing')
ORDER BY sct.scheduled_at DESC;
```

### Check Campaign Completion

```sql
SELECT 
    ch.id,
    ch.runtime_id,
    ch.status,
    ch.number_of_steps,
    ch.finished_on_step_number,
    ch.finished_at,
    tlp.profile_url AS target
FROM campaign_history ch
JOIN target_linkedin_profiles tlp ON ch.target_profile_id = tlp.id
WHERE ch.status = 'completed'
ORDER BY ch.finished_at DESC
LIMIT 10;
```

### Check Cancelled Watchers

```sql
SELECT 
    sct.*,
    sct.details->>'cancelled_reason' AS reason,
    sct.details->>'cancelled_at' AS cancelled_at
FROM scheduled_campaign_tasks sct
WHERE sct.task_name = 'incoming_message_watcher'
  AND sct.status = 'cancelled'
ORDER BY (sct.details->>'cancelled_at')::timestamp DESC
LIMIT 10;
```

---

## Summary

✅ **Campaign Completion:**
- Automatically detects last step
- Cancels lingering message watchers
- Marks campaign as completed

✅ **Message Detection:**
- Watcher monitors for incoming messages
- Pauses campaigns when target responds
- Triggers n8n webhook for AI processing

✅ **AI Response:**
- n8n generates contextual response
- API endpoint sends message via LinkedIn
- Restarts watcher for continued monitoring

✅ **Autonomous Chat:**
- Handles unlimited back-and-forth
- AI-powered responses
- Clean resource management

**Result:** Fully autonomous LinkedIn outreach and conversation system! 🚀

