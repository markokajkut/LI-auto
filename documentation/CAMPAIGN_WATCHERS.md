# Campaign Watcher Tasks

## Overview

Campaign watchers are periodic Celery Beat tasks that monitor campaign progress and target interactions. They run every 5 minutes to check for specific conditions and trigger appropriate actions.

## Watcher Types

### 1. Connection Watcher 🔍

**Purpose**: Monitor pending connection requests until target accepts or timeout occurs.

**Trigger**: Automatically started after `send_connection` action completes.

**Check Interval**: Every 5 minutes

**Behavior**:
1. First checks database for `connected` status (fast)
2. If not connected in DB, fetches fresh data from LinkedIn
3. If connected:
   - Updates database
   - Unschedules watcher
   - Triggers next campaign step immediately
4. If still pending:
   - Reschedules for next check (5 min later)
5. If timeout reached:
   - Marks as timeout
   - Logs action
   - Stops checking

**Timeout**: Default 1 hour (configurable)

### 2. Incoming Message Watcher 📬

**Purpose**: Monitor chat for new incoming messages from target. When detected, pause campaign and trigger autonomous AI chat.

**Trigger**: Automatically started after `send_message` action completes.

**Check Interval**: Every 5 minutes

**Behavior**:
1. Fetches all messages from chat using `get_all_messages_from_chat()`
2. Compares with database `ChatHistory` records
3. If new incoming message detected:
   - Saves new messages to database
   - **Pauses all active campaigns for this target**
   - **Cancels all scheduled campaign tasks**
   - **Triggers n8n webhook** (if configured)
   - Unschedules watcher
4. If no new messages:
   - Reschedules for next check (5 min later)

**Stops When**: New incoming message detected or campaign completed

---

## Architecture

```
Campaign Step Execution
    ↓
send_connection ──→ Start connection_watcher ──→ [Every 5 min]
    ↓                                               ├─ Check DB
    ↓                                               ├─ Check LinkedIn
send_message ──→ Start incoming_message_watcher ─→ └─ If connected → Next step
    ↓                                               [Every 5 min]
    ↓                                               ├─ Fetch messages
    ↓                                               ├─ Compare with DB
    ↓                                               └─ If new → Pause + Webhook
```

---

## Connection Watcher Details

### Function Signature

```python
@celery_app.task(name="app.tasks.campaign_watchers.connection_watcher", bind=True)
def connection_watcher(
    self,
    target_profile_id: int,
    target_url: str,
    outreach_profile_id: int,
    campaign_history_id: int,
    next_step_number: int,
    max_wait_seconds: int = 3600  # 1 hour default
)
```

### Parameters

- `target_profile_id` - Target profile database ID
- `target_url` - LinkedIn profile URL
- `outreach_profile_id` - Outreach profile ID
- `campaign_history_id` - Campaign history ID for tracking
- `next_step_number` - Which step to trigger after connection
- `max_wait_seconds` - Maximum wait time (default: 3600s = 1 hour)

### Example Usage

```python
from app.tasks.campaign_watchers import connection_watcher

# Start watching after connection request sent
watcher_task = connection_watcher.apply_async(
    args=[
        target_profile_id=123,
        target_url="https://linkedin.com/in/jane-smith",
        outreach_profile_id=1,
        campaign_history_id=456,
        next_step_number=2,
        max_wait_seconds=3600
    ],
    countdown=300  # Start first check in 5 minutes
)

print(f"Watcher started: {watcher_task.id}")
```

### States

| State | Description |
|-------|-------------|
| `pending` | Still waiting for connection |
| `connected` | Connection accepted (from DB or LinkedIn) |
| `timeout` | Max wait time exceeded |
| `error` | Error occurred during check |

### Response Examples

**Connection Found in Database:**
```json
{
    "status": "connected",
    "source": "database"
}
```

**Connection Found on LinkedIn:**
```json
{
    "status": "connected",
    "source": "linkedin"
}
```

**Still Pending:**
```json
{
    "status": "pending",
    "rescheduled": true
}
```

**Timeout Reached:**
```json
{
    "status": "timeout",
    "elapsed_seconds": 3645
}
```

---

## Incoming Message Watcher Details

### Function Signature

```python
@celery_app.task(name="app.tasks.campaign_watchers.incoming_message_watcher", bind=True)
def incoming_message_watcher(
    self,
    target_profile_id: int,
    target_url: str,
    outreach_profile_id: int,
    campaign_history_id: int,
    user_id: int,
    n8n_webhook_url: Optional[str] = None
)
```

### Parameters

- `target_profile_id` - Target profile database ID
- `target_url` - LinkedIn profile URL
- `outreach_profile_id` - Outreach profile ID
- `campaign_history_id` - Campaign history ID
- `user_id` - User ID
- `n8n_webhook_url` - Webhook URL for n8n (optional, from env)

### Example Usage

```python
from app.tasks.campaign_watchers import incoming_message_watcher

# Start watching after message sent
watcher_task = incoming_message_watcher.apply_async(
    args=[
        target_profile_id=123,
        target_url="https://linkedin.com/in/jane-smith",
        outreach_profile_id=1,
        campaign_history_id=456,
        user_id=789,
        n8n_webhook_url="https://n8n.example.com/webhook/linkedin-chat"
    ],
    countdown=300  # Start first check in 5 minutes
)
```

### Behavior Flow

```mermaid
graph TD
    A[Watcher Triggered] --> B[Fetch Messages from LinkedIn]
    B --> C{Messages Fetched?}
    C -->|No| D[Reschedule 5 min]
    C -->|Yes| E[Compare with DB ChatHistory]
    E --> F{New Incoming Message?}
    F -->|No| D
    F -->|Yes| G[Save to Database]
    G --> H[Pause All Campaigns for Target]
    H --> I[Cancel Scheduled Tasks]
    I --> J{Webhook Configured?}
    J -->|Yes| K[Trigger n8n Webhook]
    J -->|No| L[Skip Webhook]
    K --> M[Unschedule Watcher]
    L --> M
```

### Response Examples

**New Message Detected:**
```json
{
    "status": "message_detected",
    "new_messages": 2,
    "campaigns_paused": 1,
    "webhook_triggered": true
}
```

**No New Messages:**
```json
{
    "status": "no_new_messages",
    "rescheduled": true
}
```

**Error:**
```json
{
    "status": "error",
    "error": "LinkedIn service unavailable",
    "rescheduled": true
}
```

---

## n8n Webhook Integration

### Configuration

Add to `.env`:
```env
N8N_WEBHOOK_URL=https://your-n8n-instance.com/webhook/linkedin-chat
```

### Webhook Payload

When incoming message detected, sends:

```json
{
    "event": "incoming_message_detected",
    "target_profile": {
        "id": 123,
        "url": "https://linkedin.com/in/jane-smith"
    },
    "outreach_profile_id": 1,
    "new_messages": [
        {
            "sender": "Jane Smith",
            "content": "Thanks for reaching out! I'd love to learn more.",
            "timestamp": "2025-01-15T14:30:00Z"
        }
    ],
    "timestamp": "2025-01-15T14:35:00Z"
}
```

### n8n Workflow Example

```javascript
// n8n HTTP node receives webhook
if (body.event === "incoming_message_detected") {
    // Extract data
    const targetUrl = body.target_profile.url;
    const messages = body.new_messages;
    
    // Generate AI response
    const aiResponse = await generateResponse(messages);
    
    // Send via LinkedIn API
    await sendLinkedInMessage(targetUrl, aiResponse);
}
```

---

## Database Actions

### Actions Logged by Watchers

**Connection Watcher:**
- `connection_accepted` (success) - When connection is accepted
- `connection_watcher` (timeout) - When max wait time exceeded

**Incoming Message Watcher:**
- `incoming_message_detected` (success) - When new message found

### Query Examples

```sql
-- View all connection watcher actions
SELECT * FROM actions 
WHERE action_type = 'connection_accepted' 
ORDER BY created_at DESC;

-- View all incoming message detections
SELECT * FROM actions 
WHERE action_type = 'incoming_message_detected' 
ORDER BY created_at DESC;

-- View paused campaigns
SELECT * FROM campaign_history 
WHERE status = 'paused' 
AND details->>'pause_reason' = 'Target responded';
```

---

## Configuration

### Settings (`app/settings.py`)

```python
# Celery worker check interval (5 minutes)
CELERY_WORKER_CHECK_INTERVAL = 300

# n8n webhook URL (optional)
N8N_WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL")
```

### Environment Variables

```env
# Required
CELERY_WORKER_CHECK_INTERVAL=300

# Optional (for autonomous chat)
N8N_WEBHOOK_URL=https://your-n8n.com/webhook/linkedin
```

---

## Monitoring

### Flower Dashboard

View active watchers at http://localhost:5555

**Filter by task name:**
- `app.tasks.campaign_watchers.connection_watcher`
- `app.tasks.campaign_watchers.incoming_message_watcher`

### Database Queries

```sql
-- View all scheduled watcher tasks
SELECT * FROM scheduled_campaign_tasks 
WHERE task_name IN ('connection_watcher', 'incoming_message_watcher')
ORDER BY scheduled_at DESC;

-- View active watchers
SELECT * FROM scheduled_campaign_tasks 
WHERE task_name LIKE '%watcher%' 
AND status = 'scheduled';

-- Count watchers by status
SELECT task_name, status, COUNT(*) 
FROM scheduled_campaign_tasks 
WHERE task_name LIKE '%watcher%'
GROUP BY task_name, status;
```

### Logs

```bash
# View watcher logs
docker-compose logs -f celery | grep watcher

# View connection watcher only
docker-compose logs -f celery | grep "Connection watcher"

# View incoming message watcher only
docker-compose logs -f celery | grep "Incoming message watcher"
```

---

## Common Scenarios

### Scenario 1: Connection Accepted Quickly

```
T+0:00  - Connection request sent
T+0:00  - connection_watcher scheduled (first check in 5 min)
T+0:02  - Target accepts on LinkedIn
T+5:00  - Watcher checks, finds connected=True
T+5:00  - Next step triggered immediately
T+5:00  - Watcher unscheduled
```

### Scenario 2: Connection Never Accepted

```
T+0:00  - Connection request sent
T+0:00  - connection_watcher scheduled (timeout: 1 hour)
T+5:00  - Check 1: Not connected, reschedule
T+10:00 - Check 2: Not connected, reschedule
...
T+60:00 - Check 12: Timeout reached, stop checking
```

### Scenario 3: Target Responds Mid-Campaign

```
T+0:00  - Message 1 sent
T+0:00  - incoming_message_watcher scheduled
T+2d    - Message 2 scheduled
T+5d    - Message 3 scheduled
T+1d    - Target responds!
T+1d    - Watcher detects new message
T+1d    - All campaigns paused
T+1d    - Messages 2 & 3 cancelled
T+1d    - n8n webhook triggered
T+1d    - AI takes over conversation
```

---

## Troubleshooting

### Issue: Watcher Not Starting

**Symptoms**: No watcher task created after connection/message sent

**Check**:
1. Celery Beat is running: `docker-compose ps celery-beat`
2. Task is registered: Check Flower or logs
3. Countdown parameter is correct (300 seconds = 5 minutes)

**Fix**:
```bash
docker-compose restart celery-beat
docker-compose logs -f celery-beat
```

### Issue: Watcher Running Forever

**Symptoms**: Watcher keeps rescheduling indefinitely

**Possible Causes**:
1. Connection accepted but not detected
2. LinkedIn profile data fetch failing
3. Database not updating

**Fix**:
```python
# Manually check target profile
with SyncSessionLocal() as db:
    profile = get_target_profile_by_url(db, "https://linkedin.com/in/...")
    print(f"Connected: {profile.connected}")

# Manually unschedule watcher
with SyncSessionLocal() as db:
    update_scheduled_task_status(db, "task_id_here", "cancelled")
```

### Issue: Incoming Messages Not Detected

**Symptoms**: Target responds but watcher doesn't detect it

**Check**:
1. Message watcher is running: Check scheduled_campaign_tasks
2. LinkedIn service can fetch messages
3. ChatHistory comparison logic

**Debug**:
```python
# Manually test message fetching
session_manager = LinkedInSessionManager()
service = session_manager.get_service(outreach_profile_id)
messages = service.get_all_messages_from_chat(target_url)
print(f"Found {len(messages)} messages")
```

### Issue: n8n Webhook Not Triggered

**Symptoms**: Message detected but webhook not called

**Check**:
1. `N8N_WEBHOOK_URL` is set in environment
2. Webhook URL is accessible
3. Network connectivity

**Test**:
```bash
# Test webhook manually
curl -X POST https://your-n8n.com/webhook/linkedin \
  -H "Content-Type: application/json" \
  -d '{"event":"test","message":"Hello"}'
```

---

## Performance Considerations

### Resource Usage

**Connection Watcher:**
- **Database Queries**: 1 per check (lightweight)
- **LinkedIn Requests**: 1 per check (only if not in DB)
- **Memory**: Minimal (~1MB per watcher)

**Incoming Message Watcher:**
- **Database Queries**: 2-3 per check (fetch + compare)
- **LinkedIn Requests**: 1 per check (fetch all messages)
- **Memory**: Moderate (~5-10MB per watcher, depends on message count)

### Scaling

**For 100 concurrent campaigns:**
- Connection watchers: ~100 tasks × 5 min intervals = manageable
- Message watchers: ~100 tasks × 5 min intervals = manageable
- Total checks per hour: ~2,400 (20 per minute average)

**Optimization:**
- Batch process multiple watchers
- Increase check interval for less critical campaigns
- Use Redis caching for profile data

---

## Future Enhancements

1. **Smart Intervals** - Adjust check frequency based on urgency
2. **Batch Checking** - Check multiple profiles in one LinkedIn request
3. **Priority Queue** - Check hot leads more frequently
4. **ML Prediction** - Predict optimal check times
5. **Webhook Retries** - Automatic retry for failed webhook calls
6. **Multi-channel** - Support Email, Twitter, etc.

---

## Summary

Campaign watchers provide intelligent monitoring of LinkedIn interactions:

- **🔍 Connection Watcher** - Detects when targets accept connections → Triggers next step
- **📬 Message Watcher** - Detects incoming messages → Pauses campaign + Triggers AI

**Key Benefits:**
- ✅ Automatic progress detection
- ✅ Intelligent campaign flow
- ✅ Seamless AI handoff
- ✅ No manual intervention needed
- ✅ Full audit trail

**Production Ready**: These watchers are designed for 24/7 operation with error handling, retry logic, and comprehensive logging.

