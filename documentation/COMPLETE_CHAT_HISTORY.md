# Complete Chat History in n8n Webhook

## Overview

The n8n webhook payload now includes **complete chat history** along with target profile information, providing the AI with full conversation context for generating highly relevant and contextual responses.

---

## What Changed

### Enhanced Webhook Payload

**Before (Limited Context):**
```json
{
  "target_profile": {...},
  "new_messages": [...]
}
```

**After (Complete Context):**
```json
{
  "target_profile": {...},
  "new_messages": [...],      // Only new messages
  "chat_history": [...]       // Complete conversation history
}
```

### Key Addition: `chat_history` Field

The webhook now includes a `chat_history` array containing **all messages** in the conversation:

```json
{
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
    },
    {
      "sender": "You",
      "content": "I'd love to discuss how our distributed systems approach could benefit TechCorp's infrastructure.",
      "timestamp": "2025-10-24T12:05:00Z",
      "type": "sent"
    }
  ]
}
```

---

## Benefits of Complete Chat History

### 1. **Conversation Continuity**

**Without Chat History:**
```
AI Prompt: "They said: 'Thanks for reaching out!'"
AI Response: "Great! Would you like to schedule a call?"
```
❌ Generic, doesn't reference previous conversation

**With Chat History:**
```
AI Prompt: "
Previous conversation:
You: 'Hi John, I noticed your work at TechCorp...'
John: 'Thanks for reaching out! When can we chat?'
You: 'I'd love to discuss how our distributed systems approach...'

They just said: 'That sounds interesting!'
"
AI Response: "Perfect! Given your infrastructure focus at TechCorp, I think you'll find our approach particularly relevant. How about Tuesday at 2pm for a 30-minute call?"
```
✅ References previous topics, shows conversation flow

### 2. **Context-Aware Responses**

**Example Scenario:**
```
Conversation History:
1. You: "Hi Sarah, I saw your ML work at DataCorp..."
2. Sarah: "Thanks! What specifically interests you?"
3. You: "Your transformer architecture papers caught my attention..."
4. Sarah: "Interesting! Tell me more about your approach."

Latest Message:
Sarah: "This sounds promising. When can we discuss the technical details?"
```

**AI Response (with history):**
> "Absolutely, Sarah! Given your expertise in transformer architectures, I'd love to show you how our attention mechanism reduces inference latency by 40%. I have a technical deep-dive ready - would Thursday at 2pm work for a 45-minute technical discussion?"

**Without history, AI might:**
> "Great! Let's schedule a call to discuss."

### 3. **Avoid Repetition**

**With Chat History:**
- AI knows what topics were already discussed
- Avoids repeating information
- Builds on previous conversation points
- Maintains natural flow

**Without Chat History:**
- May repeat previously mentioned points
- Loses conversation context
- Feels disconnected

---

## Complete Webhook Payload

### Full Structure

```json
{
  "event": "incoming_message_detected",
  "timestamp": "2025-10-24T12:00:01Z",
  
  "target_profile": {
    "id": 123,
    "url": "https://www.linkedin.com/in/john-doe",
    "name": "John",
    "lastname": "Doe",
    "title": "Senior Software Engineer at TechCorp",
    "location": "San Francisco Bay Area",
    "about": "Passionate about building scalable distributed systems...",
    "connected": true,
    "connection_pending": false
  },
  
  "outreach_profile_id": 1,
  "user_id": 5,
  
  "new_messages": [
    {
      "sender": "John Doe",
      "content": "That sounds interesting! When can we discuss the technical details?",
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
      "content": "Thanks for reaching out! What specifically interests you about our infrastructure?",
      "timestamp": "2025-10-23T15:30:00Z",
      "type": "received"
    },
    {
      "sender": "You",
      "content": "I'd love to discuss how our distributed systems approach could benefit TechCorp's infrastructure, especially your microservices architecture.",
      "timestamp": "2025-10-23T16:00:00Z",
      "type": "sent"
    },
    {
      "sender": "John Doe",
      "content": "That sounds interesting! When can we discuss the technical details?",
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

### Field Descriptions

| Field | Description | Use Case |
|-------|-------------|----------|
| `new_messages` | Only the newly detected messages | Identify what triggered the webhook |
| `chat_history` | Complete conversation (all messages) | Provide full context for AI |
| `target_profile` | Profile information | Personalize responses |
| `user_id` | User ID | Required for callback task |

---

## n8n Implementation

### Step 1: Extract Context (Code Node)

```javascript
// Extract all context
const latestMessage = $input.item.json.new_messages[0].content;
const target = $input.item.json.target_profile;
const chatHistory = $input.item.json.chat_history;

// Build target context
const targetContext = `
Name: ${target.name} ${target.lastname}
Title: ${target.title || 'N/A'}
Location: ${target.location || 'N/A'}
About: ${target.about || 'N/A'}
Connection Status: ${target.connected ? 'Connected' : 'Not Connected'}
`.trim();

// Format chat history for AI
const formattedHistory = chatHistory.map(msg => {
  const sender = msg.type === 'sent' ? 'You' : target.name;
  const timestamp = msg.timestamp ? new Date(msg.timestamp).toLocaleString() : '';
  return `${sender} (${timestamp}): ${msg.content}`;
}).join('\n');

return {
  latestMessage,
  targetContext,
  chatHistory: formattedHistory,
  targetProfileUrl: target.url,
  targetProfileId: target.id,
  outreachProfileId: $input.item.json.outreach_profile_id,
  userId: $input.item.json.user_id
};
```

### Step 2: AI Prompt with Full Context

**OpenAI Example:**
```yaml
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
  - Match their communication style
  - Show genuine interest in their work
  - Don't repeat information already discussed
  - Build on previous conversation points

User Message: {{ $json.latestMessage }}
```

---

## Real-World Examples

### Example 1: Technical Discussion

**Chat History:**
```
You: "Hi Sarah, I saw your ML work at DataCorp and your transformer papers..."
Sarah: "Thanks! What specifically interests you?"
You: "Your attention mechanism research caught my attention..."
Sarah: "Interesting! Tell me more about your approach."
```

**Latest Message:**
> "This sounds promising. When can we discuss the technical details?"

**AI Response (with history):**
> "Absolutely, Sarah! Given your expertise in transformer architectures, I'd love to show you how our attention mechanism reduces inference latency by 40%. I have a technical deep-dive ready - would Thursday at 2pm work for a 45-minute technical discussion?"

**Without history:**
> "Great! Let's schedule a call to discuss."

### Example 2: Location-Based Meeting

**Chat History:**
```
You: "Hi Mike, I noticed your sales leadership at SalesTech..."
Mike: "Thanks! What's this about?"
You: "I'd love to discuss how we're helping similar companies reduce manual processes..."
Mike: "Sounds interesting. How do we proceed?"
```

**Latest Message:**
> "This sounds promising. When can we discuss the technical details?"

**AI Response (with history + location):**
> "Perfect, Mike! Since you're in Austin too, would you prefer a quick coffee meeting downtown, or should we start with a 15-minute call? I'm flexible Tuesday-Thursday next week."

**Without history:**
> "Great! Let's schedule a call."

### Example 3: Avoiding Repetition

**Chat History:**
```
You: "Hi Lisa, I came across your FinTech automation work..."
Lisa: "Thanks for the connection. What's this about?"
You: "I'd love to share how we're helping similar companies reduce manual processes by 60%..."
Lisa: "That's impressive! Tell me more about the automation approach."
```

**Latest Message:**
> "When can we discuss implementation details?"

**AI Response (with history):**
> "Excellent, Lisa! I'd love to show you our automation framework and discuss how it could integrate with your current FinTech processes. How about Wednesday at 3pm for a 30-minute demo call?"

**Without history (might repeat):**
> "Great! I'd love to discuss our automation approach that reduces manual processes by 60%..."

---

## Benefits Summary

### 1. **Conversation Continuity**
✅ AI maintains conversation flow  
✅ References previous topics  
✅ Builds on established context  

### 2. **Contextual Relevance**
✅ Responses match conversation stage  
✅ Appropriate technical depth  
✅ Relevant next steps  

### 3. **Personalization**
✅ References specific details mentioned  
✅ Matches communication style  
✅ Shows genuine engagement  

### 4. **Efficiency**
✅ Avoids repeating information  
✅ Moves conversation forward  
✅ Reduces back-and-forth  

---

## Implementation Details

### Code Changes

**File:** `app/tasks/campaign_watchers.py`

**Changes:**
1. ✅ Pass `all_messages` to `_trigger_n8n_webhook()`
2. ✅ Updated function signature to accept `chat_history`
3. ✅ Include `chat_history` in webhook payload
4. ✅ Format messages with sender, content, timestamp, type

**Function Signature:**
```python
def _trigger_n8n_webhook(
    webhook_url: str,
    target_url: str,
    target_profile_id: int,
    outreach_profile_id: int,
    user_id: int,
    new_messages: List[Dict],
    chat_history: List[Dict],  # ← NEW: Complete conversation
    target_profile = None
):
```

### Payload Structure

```python
payload = {
    "event": "incoming_message_detected",
    "target_profile": target_data,
    "outreach_profile_id": outreach_profile_id,
    "user_id": user_id,
    "new_messages": [...],  # Only new messages
    "chat_history": [       # ← NEW: All messages
        {
            "sender": msg.get("sender"),
            "content": msg.get("content"),
            "timestamp": msg.get("timestamp").isoformat(),
            "type": msg.get("type")  # "sent" or "received"
        }
        for msg in chat_history
    ],
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "callback": {...}
}
```

---

## Testing

### Manual Test

```bash
curl -X POST https://your-n8n.com/webhook/linkedin-chat \
  -H "Content-Type: application/json" \
  -d '{
    "event": "incoming_message_detected",
    "target_profile": {
      "name": "John",
      "title": "Software Engineer"
    },
    "new_messages": [{
      "content": "When can we discuss details?"
    }],
    "chat_history": [
      {
        "sender": "You",
        "content": "Hi John, I saw your work...",
        "timestamp": "2025-10-23T10:00:00Z",
        "type": "sent"
      },
      {
        "sender": "John",
        "content": "Thanks! Tell me more.",
        "timestamp": "2025-10-23T15:00:00Z",
        "type": "received"
      }
    ],
    "user_id": 5
  }'
```

### Verification Steps

1. ✅ Check webhook receives `chat_history`
2. ✅ Verify AI prompt includes conversation context
3. ✅ Review generated response for continuity
4. ✅ Confirm no repetition of previous topics
5. ✅ Test callback with `user_id`

---

## Privacy & Security

### Data Included

✅ **Public conversation data** (messages sent/received)  
✅ **Public profile information**  
✅ **Internal IDs** (user_id, profile_id)  

### Data NOT Included

❌ Private messages from other conversations  
❌ Email addresses or phone numbers  
❌ Any non-public information  

### Security Considerations

- Webhook should use HTTPS
- Consider adding API key authentication
- Monitor webhook payload size (chat history can be large)
- Implement rate limiting if needed

---

## Performance Considerations

### Payload Size

**Typical Sizes:**
- Short conversation (5 messages): ~2KB
- Medium conversation (20 messages): ~8KB  
- Long conversation (50+ messages): ~20KB+

**Optimization Options:**
- Limit chat history to last N messages
- Compress payload if needed
- Use pagination for very long conversations

### Example Size Limits

```python
# Optional: Limit chat history length
MAX_CHAT_HISTORY = 50  # Last 50 messages

if len(chat_history) > MAX_CHAT_HISTORY:
    chat_history = chat_history[-MAX_CHAT_HISTORY:]
```

---

## Summary

✅ **Complete Context:** Webhook now includes full conversation history  
✅ **Better AI Responses:** AI can generate contextually relevant responses  
✅ **Conversation Continuity:** Maintains natural conversation flow  
✅ **Avoids Repetition:** AI knows what was already discussed  
✅ **Enhanced Personalization:** References specific conversation points  

**Result:** AI responses are now highly contextual, personalized, and maintain natural conversation flow! 🎯🤖💬

