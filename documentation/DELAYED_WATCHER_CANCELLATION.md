# Delayed Watcher Cancellation

## Overview

Message watchers are **not cancelled immediately** when a campaign completes. Instead, they continue monitoring for responses during the `delay_timestamp` period of the last campaign step. This gives targets time to respond within the expected timeframe.

---

## The Problem (Before)

**Old Behavior:**
```
Campaign: 3 steps
├─ Step 1: Send connection (delay: 1 day)
├─ Step 2: Send message (delay: 2 days)
└─ Step 3: Send followup (delay: 3 days)

Timeline:
T+0: Step 1 executes
T+1d: Step 2 executes (start watcher)
T+3d: Step 3 executes ← LAST STEP
T+3d: Watcher cancelled IMMEDIATELY ❌

Problem: Target might respond on day 4 or 5 (within the 3-day window),
but watcher was already cancelled!
```

**Result:** Missed responses that came within the expected timeframe.

---

## The Solution (Now)

**New Behavior:**
```
Campaign: 3 steps
├─ Step 1: Send connection (delay: 1 day)
├─ Step 2: Send message (delay: 2 days)
└─ Step 3: Send followup (delay: 3 days)

Timeline:
T+0: Step 1 executes
T+1d: Step 2 executes (start watcher)
T+3d: Step 3 executes ← LAST STEP
T+3d: Schedule watcher cancellation for T+6d ✅
T+6d: Watcher cancelled (if no response)

Benefit: Target can respond anytime before T+6d,
and the watcher will still detect it!
```

**Result:** Watchers remain active for the full expected response window.

---

## How It Works

### 1. Last Step Completes

When the last campaign step executes:

```python
# In execute_campaign_step()
if step_number == campaign_history.number_of_steps:
    # Get delay from last step
    watcher_cancel_delay = delay_seconds  # e.g., 3 days = 259200 seconds
    
    # Schedule cancellation AFTER the delay period
    cancel_watchers_task.apply_async(
        args=[target_profile_id, outreach_profile_id, campaign_history_id],
        countdown=watcher_cancel_delay  # Wait 3 days
    )
    
    # Mark campaign as completed immediately
    campaign_history.status = "completed"
```

### 2. Watcher Cancellation Task

The `cancel_watchers_task` executes after the delay period:

```python
@celery_app.task(name="cancel_watchers_task")
def cancel_watchers_task(self, target_profile_id, outreach_profile_id, campaign_history_id):
    # Check if target responded during the delay period
    campaign_history = get_campaign_history_by_id(db, campaign_history_id)
    
    if campaign_history.status == "paused":
        # Target responded! Watchers already cancelled by incoming_message_watcher
        return {"status": "skipped", "reason": "target_responded"}
    
    # No response - cancel watchers now
    _cancel_message_watchers_for_target(db, target_profile_id, outreach_profile_id)
    return {"status": "success", "watchers_cancelled": True}
```

### 3. Target Responds (Happy Path)

If target responds during the delay period:

```python
# In incoming_message_watcher()
if new_message_detected:
    # Pause ALL campaigns for this target
    pause_all_campaigns_for_target(db, target_profile_id)
    # This changes campaign_history.status to "paused"
    
    # Cancel scheduled tasks
    cancel_scheduled_tasks_for_campaign(db, campaign_history_id)
    
    # Trigger n8n webhook
    trigger_n8n_webhook(...)
```

When `cancel_watchers_task` executes later:
- It sees `campaign_history.status == "paused"`
- It knows target responded
- It skips cancellation (already done by watcher)

---

## Complete Timeline Example

### Scenario 1: Target Responds Within Delay Period ✅

```
Campaign: Last step has delay_timestamp of 2 days

T+0d: Step 3 (last step) executes
  └─ Message sent ✅
  └─ Watcher continues monitoring ✅
  └─ cancel_watchers_task scheduled for T+2d ⏰

T+1d: Target responds! 🎉
  └─ incoming_message_watcher detects message ✅
  └─ Campaign paused ✅
  └─ Watcher cancelled immediately ✅
  └─ n8n webhook triggered ✅

T+2d: cancel_watchers_task executes ⏰
  └─ Checks campaign status: "paused" ✅
  └─ Skips cancellation (already done) ✅
  └─ Returns: {"status": "skipped", "reason": "target_responded"}
```

**Result:** Target's response was detected! AI conversation begins.

---

### Scenario 2: No Response Within Delay Period ❌

```
Campaign: Last step has delay_timestamp of 2 days

T+0d: Step 3 (last step) executes
  └─ Message sent ✅
  └─ Watcher continues monitoring ✅
  └─ cancel_watchers_task scheduled for T+2d ⏰

T+1d: (silence... no response)

T+2d: cancel_watchers_task executes ⏰
  └─ Checks campaign status: "completed" ✅
  └─ No response received ❌
  └─ Cancels watchers ✅
  └─ Returns: {"status": "success", "watchers_cancelled": true}
```

**Result:** Campaign completed without response. Clean shutdown.

---

### Scenario 3: Target Responds AFTER Delay Period (Edge Case)

```
Campaign: Last step has delay_timestamp of 2 days

T+0d: Step 3 (last step) executes
T+2d: cancel_watchers_task executes
  └─ Cancels watcher ✅
T+3d: Target responds 📩
  └─ But watcher is already cancelled ❌
  └─ Message not detected ❌
```

**Result:** Response came too late (outside expected window). This is acceptable - we gave target 2 days to respond.

---

## Configuration

### Setting Delay Periods

When creating campaign templates:

```json
{
  "name": "3-Step Outreach",
  "steps": [
    {
      "step_number": 1,
      "action": "send_connection",
      "delay_timestamp": "1d"  // Wait 1 day before next step
    },
    {
      "step_number": 2,
      "action": "send_message",
      "message_template": "Hi {{name}}...",
      "delay_timestamp": "2d"  // Wait 2 days before next step
    },
    {
      "step_number": 3,
      "action": "send_message",
      "message_template": "Following up...",
      "delay_timestamp": "3d"  // ← Watcher stays active for 3 MORE days
    }
  ]
}
```

**Total Response Window:** 6 days (1d + 2d + 3d)  
**Watcher Active Until:** Day 6

---

## Benefits

### 1. **Realistic Response Times**

Targets don't always respond immediately. This gives them the full expected window.

```
Before: Watcher cancelled at T+3d
After:  Watcher cancelled at T+6d
Benefit: 3 extra days to catch responses! 📈
```

### 2. **Respects Campaign Intent**

If you set a 3-day delay, you're saying "I expect a response within 3 days." The watcher now honors that.

### 3. **No Manual Intervention**

Everything is automatic:
- ✅ Watcher stays active for full period
- ✅ Cancels itself if no response
- ✅ Target response still cancels immediately

### 4. **Resource Efficient**

Watchers don't run forever - they still get cancelled, just at the right time.

---

## Database Tracking

### scheduled_campaign_tasks Table

**Watcher Task:**
```sql
INSERT INTO scheduled_campaign_tasks (
  target_profile_id,
  task_name,
  celery_task_id,
  status,
  scheduled_at,
  details
) VALUES (
  123,
  'incoming_message_watcher',
  'abc-def-123',
  'scheduled',
  '2025-10-24 12:00:00',
  '{"outreach_profile_id": 1, "watcher_type": "incoming_message"}'
);
```

**Cancellation Task:**
```sql
INSERT INTO scheduled_campaign_tasks (
  target_profile_id,
  task_name,
  celery_task_id,
  status,
  scheduled_at,
  details
) VALUES (
  123,
  'cancel_watchers_task',
  'xyz-789-456',
  'scheduled',
  '2025-10-27 12:00:00',  -- 3 days later
  '{"campaign_history_id": 456, "delay_seconds": 259200}'
);
```

---

## Monitoring

### Check Active Watchers

```sql
SELECT 
    sct.id,
    sct.task_name,
    tlp.profile_url,
    sct.scheduled_at,
    sct.status,
    EXTRACT(EPOCH FROM (sct.scheduled_at - NOW())) / 3600 AS hours_until_execution
FROM scheduled_campaign_tasks sct
JOIN target_linkedin_profiles tlp ON sct.target_profile_id = tlp.id
WHERE sct.task_name IN ('incoming_message_watcher', 'cancel_watchers_task')
  AND sct.status IN ('scheduled', 'executing')
ORDER BY sct.scheduled_at;
```

### Check Cancelled Watchers

```sql
SELECT 
    sct.details->>'cancelled_reason' AS reason,
    COUNT(*) AS count
FROM scheduled_campaign_tasks sct
WHERE sct.task_name = 'incoming_message_watcher'
  AND sct.status = 'cancelled'
GROUP BY sct.details->>'cancelled_reason';
```

Expected results:
- `"Campaign completed without response within delay period"` - Normal timeouts
- `"Target responded - campaign paused"` - Successful responses

---

## Edge Cases

### Multiple Outreach Profiles to Same Target

```
Scenario:
- Outreach Profile A → Target (last step: delay 2d)
- Outreach Profile B → Target (last step: delay 5d)

T+0d: Both campaigns running
T+2d: Profile A's cancel_watchers_task executes
  └─ Cancels ONLY Profile A's watcher ✅
  └─ Profile B's watcher STILL RUNNING ✅
T+5d: Profile B's cancel_watchers_task executes
  └─ Cancels Profile B's watcher ✅
```

**Result:** Each campaign manages its own watchers independently.

---

### Target Responds Multiple Times

```
T+0d: Last step executes
T+1d: Target sends message #1
  └─ Watcher detects, pauses campaign, triggers n8n
T+1d: n8n sends AI response
T+2d: Target sends message #2
  └─ Watcher detects again (still running)
  └─ Triggers n8n again
T+3d: cancel_watchers_task executes
  └─ Checks status: "paused"
  └─ Skips (conversation is active)
```

**Result:** Watcher keeps running during active conversation until manually stopped or campaign changes.

---

## Troubleshooting

### Watcher Cancelled Too Early

**Symptom:** Watchers being cancelled before delay period elapses

**Check:**
```sql
SELECT 
    ch.id AS campaign_id,
    cst.step_number,
    cst.delay_timestamp,
    ch.finished_at,
    sct.scheduled_at AS watcher_cancel_scheduled,
    EXTRACT(EPOCH FROM (sct.scheduled_at - ch.finished_at)) / 3600 AS delay_hours
FROM campaign_history ch
JOIN campaign_step_templates cst ON ch.campaign_template_id = cst.campaign_template_id
  AND cst.step_number = ch.number_of_steps
JOIN scheduled_campaign_tasks sct ON sct.details->>'campaign_history_id' = ch.id::text
WHERE sct.task_name = 'cancel_watchers_task'
ORDER BY ch.finished_at DESC
LIMIT 10;
```

**Expected:** `delay_hours` should match the `delay_timestamp` of the last step.

---

### Watcher Not Being Cancelled

**Symptom:** Watchers running indefinitely after campaign completes

**Check:**
```sql
SELECT * FROM scheduled_campaign_tasks
WHERE task_name = 'cancel_watchers_task'
  AND status IN ('scheduled', 'failed')
ORDER BY scheduled_at DESC;
```

**Possible causes:**
- `cancel_watchers_task` failed to execute
- Celery worker not processing scheduled tasks
- Database connection issue

**Fix:**
```bash
# Check Celery logs
tail -f celery.log | grep "cancel_watchers_task"

# Manually trigger cancellation
python -c "
from app.tasks.campaign_scheduler import cancel_watchers_task
cancel_watchers_task.delay(target_profile_id, outreach_profile_id, campaign_history_id)
"
```

---

## Summary

✅ **Delayed Cancellation**
- Watchers stay active for the full `delay_timestamp` period
- Gives targets realistic time to respond

✅ **Smart Detection**
- If target responds, watcher cancelled immediately
- If no response, watcher cancelled after delay

✅ **Resource Efficient**
- Watchers don't run forever
- Clean shutdown after appropriate window

✅ **Multi-Campaign Safe**
- Each outreach profile's watchers managed independently
- No interference between campaigns

**Result:** A more intelligent, target-friendly campaign system! 🎯

