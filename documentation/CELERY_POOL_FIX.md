# Celery Pool Configuration for Playwright

## Problem

Playwright Sync API doesn't work with:
1. **Asyncio event loops**
2. **Gevent greenlets** (default Celery pool)

Errors you might see:
- `"It looks like you are using Playwright Sync API inside the asyncio loop"`
- `"Cannot switch to a different thread"`
- `"cannot switch to a different thread (which happens to have exited)"`

## Solution: Use Solo or Threads Pool

### Option 1: Solo Pool (Simplest, Recommended for Development)

**Single worker, no concurrency issues:**

```bash
# Stop current Celery worker
pkill -f "celery.*worker"

# Start with solo pool
celery -A app.celery_app worker --pool=solo --loglevel=INFO

# Start Beat separately
celery -A app.celery_app beat --loglevel=INFO
```

**Pros:**
- ✅ No concurrency issues
- ✅ Simple to debug
- ✅ Works with Playwright sync

**Cons:**
- ❌ Only 1 task at a time
- ❌ Not suitable for high load

### Option 2: Threads Pool (Better Performance)

**Multiple workers with thread-based concurrency:**

```bash
# Stop current Celery worker
pkill -f "celery.*worker"

# Start with threads pool (4 concurrent tasks)
celery -A app.celery_app worker --pool=threads --concurrency=4 --loglevel=INFO

# Start Beat separately
celery -A app.celery_app beat --loglevel=INFO
```

**Pros:**
- ✅ Multiple concurrent tasks
- ✅ Works with Playwright sync
- ✅ Better resource usage

**Cons:**
- ⚠️ Thread overhead
- ⚠️ Not as efficient as gevent for I/O

### Option 3: Prefork Pool (Default, but needs modification)

**Process-based (doesn't work out of the box):**

```bash
celery -A app.celery_app worker --pool=prefork --concurrency=4 --loglevel=INFO
```

**Note:** Works with Playwright, but:
- Each worker process needs its own browser instance
- Higher memory usage
- Requires process-safe session management

## Docker Compose Configuration

Update `/home/ubuntu/Documents/linkedin-api/docker-compose.dev.yml`:

```yaml
services:
  celery:
    build:
      context: .
      dockerfile: Dockerfile.dev
    container_name: celery
    command: celery -A app.celery_app worker --pool=threads --concurrency=4 --loglevel=INFO
    depends_on:
      - redis
      - postgres
    env_file:
      - .env
    networks:
      - backend

  celery-beat:
    build:
      context: .
      dockerfile: Dockerfile.dev
    container_name: celery-beat
    command: celery -A app.celery_app beat --loglevel=INFO
    depends_on:
      - redis
      - postgres
      - celery
    env_file:
      - .env
    volumes:
      - celery-beat-data:/tmp
    networks:
      - backend
```

## Environment-Specific Recommendations

### Development
```bash
# Use solo pool for simplicity
celery -A app.celery_app worker --pool=solo --loglevel=INFO
```

### Testing
```bash
# Use threads pool for realistic testing
celery -A app.celery_app worker --pool=threads --concurrency=2 --loglevel=INFO
```

### Production
```bash
# Use threads pool with higher concurrency
celery -A app.celery_app worker --pool=threads --concurrency=8 --loglevel=INFO

# Or multiple solo workers behind supervisor
# Worker 1
celery -A app.celery_app worker --pool=solo --loglevel=INFO -n worker1@%h
# Worker 2
celery -A app.celery_app worker --pool=solo --loglevel=INFO -n worker2@%h
```

## Current Setup Script

Create `/home/ubuntu/Documents/linkedin-api/start_celery.sh`:

```bash
#!/bin/bash

# Start Celery Worker with threads pool
celery -A app.celery_app worker --pool=threads --concurrency=4 --loglevel=INFO &
WORKER_PID=$!

# Start Celery Beat
celery -A app.celery_app beat --loglevel=INFO &
BEAT_PID=$!

echo "Celery Worker PID: $WORKER_PID"
echo "Celery Beat PID: $BEAT_PID"

# Wait for both processes
wait
```

Make executable:
```bash
chmod +x start_celery.sh
./start_celery.sh
```

## Verify Configuration

```bash
# Check running Celery processes
ps aux | grep celery

# Should show:
# celery -A app.celery_app worker --pool=threads ...
```

## Troubleshooting

### Still Getting Async Loop Errors?

Check Celery pool:
```python
# In Python shell
from celery import current_app
print(current_app.pool)  # Should be 'threads' or 'solo'
```

### Greenlet Errors?

You're still using gevent/eventlet. Stop and restart with explicit pool:
```bash
pkill -f celery
celery -A app.celery_app worker --pool=solo --loglevel=INFO
```

### Performance Issues with Solo?

Switch to threads:
```bash
celery -A app.celery_app worker --pool=threads --concurrency=4 --loglevel=INFO
```

## Summary

**Quick Fix (Now):**
```bash
# Terminal 1
celery -A app.celery_app worker --pool=solo --loglevel=INFO

# Terminal 2  
celery -A app.celery_app beat --loglevel=INFO
```

**Production Fix:**
```bash
celery -A app.celery_app worker --pool=threads --concurrency=4 --loglevel=INFO
```

This ensures Playwright Sync API works correctly with Celery! 🎉

