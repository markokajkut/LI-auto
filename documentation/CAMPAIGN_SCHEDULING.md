# Campaign Scheduling System

## Overview

The campaign system uses **Celery Beat** to schedule campaign steps at specific times based on `delay_timestamp` values, rather than using sleep/wait mechanisms. This approach provides:

- **Better scalability** - No blocked workers waiting
- **Reliability** - Tasks survive worker restarts
- **Visibility** - All scheduled tasks are tracked in database
- **Control** - Easy cancellation of pending tasks

## Architecture

```
API Request
    ↓
run_campaign_with_scheduling (orchestrator)
    ↓
Calculate: execution_time = datetime.now() + delay_timestamp
    ↓
Schedule: execute_campaign_step.apply_async(eta=execution_time)
    ↓
Store task ID in database
    ↓
[Celery Beat triggers at scheduled time]
    ↓
execute_campaign_step (worker executes action)
```

## How It Works

### 1. Campaign Template with Delays

```json
{
  "name": "Sales Outreach",
  "steps": [
    {
      "step_number": 1,
      "action": "send_connection",
      "delay_timestamp": "0:00:00"  // Execute immediately
    },
    {
      "step_number": 2,
      "action": "send_message",
      "delay_timestamp": "2d"  // 2 days after step 1
    },
    {
      "step_number": 3,
      "action": "send_message",
      "delay_timestamp": "3d"  // 3 days after step 2 (5 days total)
    }
  ]
}
```

### 2. Scheduling Logic

When campaign runs:

```python
cumulative_delay = 0

for step in steps:
    # Accumulate delays
    cumulative_delay += step.delay_timestamp  # in seconds
    
    # Calculate exact execution time
    execution_time = datetime.now() + timedelta(seconds=cumulative_delay)
    
    # Schedule task to run at that time
    task = execute_campaign_step.apply_async(
        args=[...],
        eta=execution_time  # 🔑 Key: ETA (estimated time of arrival)
    )
    
    # Store task ID for tracking/cancellation
    save_scheduled_task(task.id, execution_time)
```

**Example Timeline:**
- Step 1: Execute now (`2025-01-15 10:00:00`)
- Step 2: Execute at `2025-01-17 10:00:00` (2 days later)
- Step 3: Execute at `2025-01-20 10:00:00` (3 days after step 2)

### 3. Task Execution

At the scheduled time, Celery Beat triggers `execute_campaign_step`:

```python
@celery_app.task
def execute_campaign_step(target_url, step, variables, ...):
    # Update status to "executing"
    update_task_status("executing")
    
    # Execute action (send_connection, send_message, etc.)
    result = perform_action(step.action)
    
    # Update status based on result
    update_task_status("executed" if result.success else "failed")
    
    return result
```

## Database Schema

### New Table: `scheduled_campaign_tasks`

```sql
CREATE TABLE scheduled_campaign_tasks (
    id SERIAL PRIMARY KEY,
    campaign_history_id INTEGER REFERENCES campaign_history(id),
    target_profile_id INTEGER REFERENCES target_profiles(id),
    step_number INTEGER NOT NULL,
    celery_task_id VARCHAR UNIQUE NOT NULL,  -- UUID from Celery
    task_name VARCHAR NOT NULL,
    scheduled_at TIMESTAMP WITH TIME ZONE NOT NULL,
    status VARCHAR NOT NULL DEFAULT 'scheduled',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    executed_at TIMESTAMP WITH TIME ZONE,
    details JSONB
);

CREATE INDEX idx_scheduled_tasks_status ON scheduled_campaign_tasks(status);
CREATE INDEX idx_scheduled_tasks_celery_id ON scheduled_campaign_tasks(celery_task_id);
```

**Status values:**
- `scheduled` - Task is pending execution
- `executing` - Task is currently running
- `executed` - Task completed successfully
- `failed` - Task failed
- `cancelled` - Task was manually cancelled

## API Examples

### 1. Run Campaign (Schedules All Steps)

```python
POST /campaigns/run
{
    "campaign_template_id": 1,
    "outreach_profile_id": 1,
    "target_profiles": [
        {
            "url": "https://linkedin.com/in/jane-smith",
            "variables": {"name": "Jane", "company": "TechCorp"}
        }
    ]
}

# Response:
{
    "status": "success",
    "message": "Scheduled 3 campaign step tasks",
    "scheduled_tasks": [
        {
            "target_url": "https://linkedin.com/in/jane-smith",
            "step_number": 1,
            "action": "send_connection",
            "scheduled_at": "2025-01-15T10:00:00Z",
            "celery_task_id": "a1b2c3d4-..."
        },
        {
            "target_url": "https://linkedin.com/in/jane-smith",
            "step_number": 2,
            "action": "send_message",
            "scheduled_at": "2025-01-17T10:00:00Z",
            "celery_task_id": "e5f6g7h8-..."
        }
    ]
}
```

### 2. View Scheduled Tasks

```python
GET /campaigns/scheduled-tasks/{campaign_history_id}

# Response:
{
    "campaign_history_id": 123,
    "scheduled_tasks": [
        {
            "id": 1,
            "step_number": 2,
            "task_name": "execute_campaign_step",
            "scheduled_at": "2025-01-17T10:00:00Z",
            "status": "scheduled",
            "celery_task_id": "e5f6g7h8-..."
        },
        {
            "id": 2,
            "step_number": 3,
            "scheduled_at": "2025-01-20T10:00:00Z",
            "status": "scheduled",
            "celery_task_id": "i9j0k1l2-..."
        }
    ]
}
```

### 3. Cancel Campaign (Revokes Pending Tasks)

```python
POST /campaigns/cancel/{campaign_history_id}

# Response:
{
    "status": "success",
    "message": "Cancelled 2 pending tasks"
}
```

## CRUD Functions

### Scheduling Functions

```python
# Create scheduled task record
from app.crud_sync import create_scheduled_campaign_task

create_scheduled_campaign_task(
    db=db,
    campaign_history_id=123,
    target_profile_id=456,
    step_number=2,
    celery_task_id="a1b2c3d4-...",
    task_name="execute_campaign_step",
    scheduled_at=datetime(2025, 1, 17, 10, 0, 0),
    details={"action": "send_message"}
)
```

```python
# Get all scheduled tasks for campaign
from app.crud_sync import get_scheduled_tasks_for_campaign

tasks = get_scheduled_tasks_for_campaign(db, campaign_history_id=123)
```

```python
# Update task status
from app.crud_sync import update_scheduled_task_status

update_scheduled_task_status(
    db,
    celery_task_id="a1b2c3d4-...",
    status="executed",
    executed_at=datetime.now(timezone.utc)
)
```

```python
# Cancel all pending tasks for campaign
from app.crud_sync import cancel_scheduled_tasks_for_campaign

cancelled_count = cancel_scheduled_tasks_for_campaign(db, campaign_history_id=123)
# Returns: 2 (number of tasks cancelled)
```

## Docker Compose Setup

### Services Required

```yaml
services:
  # Regular Celery worker
  celery:
    command: celery -A app.celery_app worker --loglevel=INFO
    
  # NEW: Celery Beat scheduler
  celery-beat:
    command: celery -A app.celery_app beat --loglevel=INFO
    volumes:
      - celery-beat-data:/tmp  # Stores schedule database
      
  # Flower for monitoring
  flower:
    command: celery -A app.celery_app flower --port=5555
    ports:
      - "5555:5555"
```

### Start Services

```bash
# Development
docker-compose -f docker-compose.dev.yml up --build

# Check services
docker-compose ps

# View Beat logs
docker-compose logs -f celery-beat

# View Worker logs
docker-compose logs -f celery
```

## Monitoring

### Flower Dashboard

Access at http://localhost:5555

- **Tasks**: View all scheduled and executed tasks
- **Workers**: Monitor worker health
- **Broker**: Redis connection status
- **Queue**: Pending task count

### Database Queries

```sql
-- View all scheduled tasks
SELECT * FROM scheduled_campaign_tasks 
WHERE status = 'scheduled' 
ORDER BY scheduled_at;

-- View tasks for specific campaign
SELECT * FROM scheduled_campaign_tasks 
WHERE campaign_history_id = 123;

-- Count tasks by status
SELECT status, COUNT(*) 
FROM scheduled_campaign_tasks 
GROUP BY status;

-- Find overdue tasks
SELECT * FROM scheduled_campaign_tasks 
WHERE status = 'scheduled' 
AND scheduled_at < NOW();
```

## Advantages Over Sleep/Wait Approach

| Aspect | Old (Sleep) | New (Scheduled) |
|--------|-------------|-----------------|
| **Worker Blocking** | ❌ Worker blocked during sleep | ✅ Worker free immediately |
| **Scalability** | ❌ Limited by worker count | ✅ Unlimited campaigns |
| **Reliability** | ❌ Lost on worker restart | ✅ Survives restarts |
| **Cancellation** | ❌ Hard to cancel mid-sleep | ✅ Easy revocation |
| **Monitoring** | ❌ No visibility | ✅ Full tracking in DB |
| **Precision** | ❌ Drift accumulation | ✅ Exact timestamps |

## Common Patterns

### Pattern 1: Immediate + Delayed Follow-ups

```python
steps = [
    {
        "step_number": 1,
        "action": "send_connection",
        "delay_timestamp": "0:00:00"  # Now
    },
    {
        "step_number": 2,
        "action": "send_message",
        "delay_timestamp": "2d"  # After 2 days
    }
]
```

**Timeline:**
- T+0: Connection sent
- T+2d: Message sent

### Pattern 2: Gradual Warm-up

```python
steps = [
    {
        "step_number": 1,
        "action": "send_connection",
        "delay_timestamp": "0:00:00"
    },
    {
        "step_number": 2,
        "action": "send_message",
        "delay_timestamp": "1d"
    },
    {
        "step_number": 3,
        "action": "send_message",
        "delay_timestamp": "2d"
    },
    {
        "step_number": 4,
        "action": "send_message",
        "delay_timestamp": "4d"
    }
]
```

**Timeline:**
- T+0: Connection sent
- T+1d: First message
- T+3d: Second message (1d + 2d)
- T+7d: Third message (1d + 2d + 4d)

### Pattern 3: Business Hours Only

```python
# Future enhancement: Schedule only during business hours
def calculate_business_hours_eta(base_time, delay_seconds):
    """Skip weekends and nights"""
    # Implementation here
    pass
```

## Troubleshooting

### Issue: Tasks not executing at scheduled time

**Check:**
1. Is Celery Beat running? `docker-compose ps celery-beat`
2. Check Beat logs: `docker-compose logs celery-beat`
3. Verify Redis connection
4. Check task in Flower dashboard

### Issue: Duplicate task execution

**Cause:** Multiple Beat instances running

**Solution:**
```bash
# Stop all services
docker-compose down

# Remove Beat schedule file
docker volume rm linkedin-api_celery-beat-data

# Restart
docker-compose up
```

### Issue: Tasks stuck in "scheduled" status

**Check:**
1. Worker logs: `docker-compose logs celery`
2. Task errors in Flower
3. Database connection issues

**Fix:**
```python
# Manually trigger stuck task
from celery import current_app
current_app.send_task('execute_campaign_step', args=[...])
```

## Future Enhancements

1. **Retry Logic**: Automatic retry for failed steps
2. **Conditional Execution**: Skip steps based on target response
3. **A/B Testing**: Different message variants
4. **Smart Scheduling**: ML-based optimal send times
5. **Rate Limiting**: Respect LinkedIn limits per account
6. **Timezone Support**: Schedule based on target's timezone

## Migration Guide

### From Old System to New

1. **Database Migration**:
   ```bash
   alembic revision -m "Add scheduled_campaign_tasks table"
   alembic upgrade head
   ```

2. **Update Docker Compose**:
   ```bash
   # Add celery-beat service
   # Add celery-beat-data volume
   ```

3. **Update Imports**:
   ```python
   # Old
   from app.tasks.campaign_tasks import run_campaign_task
   
   # New
   from app.tasks.campaign_scheduler import run_campaign_with_scheduling
   ```

4. **Restart Services**:
   ```bash
   docker-compose down
   docker-compose up --build
   ```

## Summary

The new scheduling system provides a robust, scalable solution for running multi-step LinkedIn campaigns. By leveraging Celery Beat's ETA feature, tasks are scheduled at precise times without blocking workers, while full database tracking enables monitoring and cancellation.

**Key Benefits:**
- ✅ **Zero worker blocking**
- ✅ **Precise timing**
- ✅ **Full visibility**
- ✅ **Easy cancellation**
- ✅ **Production-ready**

