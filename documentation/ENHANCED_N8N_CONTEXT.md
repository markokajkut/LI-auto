# Enhanced n8n Webhook Context

## Overview

The n8n webhook payload now includes **complete target profile information** to provide rich context for AI response generation. This allows the AI to generate more personalized, relevant responses based on the target's background, role, and interests.

---

## Why Include Profile Context?

### Problem (Before)

**Limited Context:**
```json
{
  "target_profile": {
    "id": 123,
    "url": "https://www.linkedin.com/in/john-doe"
  },
  "new_messages": [...]
}
```

**Result:** AI had minimal context, leading to generic responses:
- ❌ "Thanks for reaching out!"
- ❌ "I'd love to chat."
- ❌ Generic, impersonal responses

### Solution (Now)

**Rich Context:**
```json
{
  "target_profile": {
    "id": 123,
    "url": "https://www.linkedin.com/in/john-doe",
    "name": "John",
    "lastname": "Doe",
    "title": "Software Engineer at TechCorp",
    "location": "San Francisco Bay Area",
    "about": "Passionate about building scalable systems...",
    "connected": true
  },
  "new_messages": [...]
}
```

**Result:** AI generates personalized, context-aware responses:
- ✅ "Given your experience with scalable systems at TechCorp, I think you'd find our approach interesting."
- ✅ "I noticed you're based in the Bay Area - I'll be there next week if you'd like to meet in person."
- ✅ Specific, relevant, personalized responses

---

## Complete Webhook Payload

### Full Payload Structure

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
    "about": "Passionate about building scalable distributed systems and mentoring junior developers. 10+ years of experience in cloud architecture and microservices. Currently leading the infrastructure team at TechCorp.",
    "connected": true,
    "connection_pending": false
  },
  
  "outreach_profile_id": 1,
  "user_id": 5,
  
  "new_messages": [
    {
      "sender": "John Doe",
      "content": "Thanks for reaching out! I'm interested in learning more. When would be a good time to chat?",
      "timestamp": "2025-10-24T12:00:00Z"
    }
  ],
  
  "callback": {
    "task_name": "send_ai_response",
    "description": "Call this Celery task to send AI response back to target"
  }
}
```

### Field Descriptions

| Field | Type | Description | Use Case for AI |
|-------|------|-------------|-----------------|
| `target_profile.name` | string | First name | Personalize greeting |
| `target_profile.lastname` | string | Last name | Formal address |
| `target_profile.title` | string | Current job title | Reference their role/expertise |
| `target_profile.location` | string | Geographic location | Suggest in-person meetings, timezone awareness |
| `target_profile.about` | string | Profile bio/summary | Understand interests, experience, values |
| `target_profile.connected` | boolean | Connection status | Adjust communication style |
| `user_id` | int | User ID | **Required for callback to `send_ai_response` task** |

---

## Why `user_id` is Needed

### The Callback Flow

```
1. Target responds → incoming_message_watcher detects
   ↓
2. Watcher triggers n8n webhook with user_id
   ↓
3. n8n generates AI response
   ↓
4. n8n calls send_ai_response(
     target_profile_id,
     target_url,
     outreach_profile_id,
     user_id,  ← NEEDED HERE
     ai_message
   )
   ↓
5. Task needs user_id for:
   - Authorization/ownership verification
   - Action logging (who sent this message)
   - Database relationships
```

**Without `user_id`:** The `send_ai_response` task couldn't properly log actions or verify ownership.

**With `user_id`:** Complete audit trail and proper authorization.

---

## Using Context in n8n

### Step 1: Extract Context (Code Node)

```javascript
const target = $input.item.json.target_profile;

// Build rich context string
const targetContext = `
Name: ${target.name} ${target.lastname}
Title: ${target.title || 'N/A'}
Location: ${target.location || 'N/A'}
About: ${target.about || 'N/A'}
Connection Status: ${target.connected ? 'Connected' : 'Not Connected'}
`.trim();

return {
  latestMessage: $input.item.json.new_messages[0].content,
  targetName: target.name,
  targetFullName: `${target.name} ${target.lastname}`,
  targetTitle: target.title,
  targetLocation: target.location,
  targetAbout: target.about,
  targetContext,  // Full formatted context
  targetProfileUrl: target.url,
  targetProfileId: target.id,
  outreachProfileId: $input.item.json.outreach_profile_id,
  userId: $input.item.json.user_id  // Pass through for callback
};
```

### Step 2: Generate AI Response with Context

**OpenAI Example:**
```yaml
System Message: |
  You are a professional business development representative.
  Your goal is to build rapport and schedule a meeting.
  
  TARGET PROFILE CONTEXT:
  {{ $json.targetContext }}
  
  INSTRUCTIONS:
  - Reference their background naturally (title, company, interests)
  - If they're in the same location, mention potential in-person meeting
  - Match their communication style (professional, casual, technical)
  - Be specific about next steps (meeting times, agenda)
  - Keep response to 2-3 sentences

User Message: {{ $json.latestMessage }}
```

**Example AI Response:**

**Without Context:**
> "Thanks for your interest! I'd love to chat. Are you available sometime next week?"

**With Context:**
> "Thanks, John! Given your experience leading infrastructure teams at TechCorp, I think you'll find our approach to distributed systems particularly interesting. I'm actually based in SF too - would Tuesday or Thursday afternoon work for a coffee chat?"

---

## Real-World Examples

### Example 1: Technical Background

**Target Profile:**
```json
{
  "name": "Sarah",
  "title": "Machine Learning Engineer at DataCorp",
  "about": "PhD in Computer Science. Specialized in NLP and computer vision. Published 12 papers on transformer architectures."
}
```

**Target's Message:**
> "Interesting approach. Tell me more about the technical details."

**AI Response (with context):**
> "Absolutely, Sarah. Given your expertise in transformer architectures, you'll appreciate that our system uses a novel attention mechanism that reduces inference latency by 40%. I have a technical deep-dive deck ready - would Thursday at 2pm work for a 30-minute video call?"

---

### Example 2: Location-Based

**Target Profile:**
```json
{
  "name": "Mike",
  "title": "VP of Sales at SalesTech",
  "location": "Austin, Texas"
}
```

**Target's Message:**
> "This sounds interesting. How do we proceed?"

**AI Response (with context):**
> "Great to hear, Mike! I'm actually in Austin as well. Would you prefer a quick coffee meeting downtown, or should we start with a 15-minute call? I'm flexible Tuesday-Thursday next week."

---

### Example 3: Connection Status

**Target Profile:**
```json
{
  "name": "Lisa",
  "connected": false,
  "connection_pending": true
}
```

**Target's Message:**
> "Thanks for the connection request. What's this about?"

**AI Response (aware of connection status):**
> "Thanks for accepting, Lisa! I came across your profile while researching leaders in FinTech automation. I'd love to share how we're helping similar companies reduce manual processes by 60%. Do you have 15 minutes this week for a brief intro call?"

---

## Benefits Summary

### 1. **Personalization**

✅ Reference specific details (role, company, interests)  
✅ Show genuine understanding of their background  
✅ Build rapport faster  

### 2. **Relevance**

✅ Tailor messaging to their industry/expertise  
✅ Use appropriate technical depth  
✅ Suggest relevant solutions  

### 3. **Context-Aware Suggestions**

✅ In-person meetings for same location  
✅ Timezone-appropriate scheduling  
✅ Role-appropriate value propositions  

### 4. **Higher Engagement**

✅ More responses (personalized = more compelling)  
✅ Faster progression to meetings  
✅ Better relationship building  

---

## Data Privacy Considerations

### What's Included

✅ **Public profile data** (name, title, about, location)  
✅ **Connection status** (connected/pending)  
✅ **User/outreach IDs** (internal references)  

### What's NOT Included

❌ Email addresses  
❌ Phone numbers  
❌ Private messages from other conversations  
❌ Any non-public information  

### Compliance

- All data is from LinkedIn's public profiles
- No PII beyond what the target has chosen to share publicly
- Webhook should use HTTPS
- Consider adding webhook authentication (API key)

---

## Testing the Enhanced Payload

### Manual Test

```bash
# Trigger a test webhook with full context
curl -X POST https://your-n8n.com/webhook/linkedin-chat \
  -H "Content-Type: application/json" \
  -d '{
    "event": "incoming_message_detected",
    "target_profile": {
      "id": 123,
      "url": "https://www.linkedin.com/in/test-user",
      "name": "Test",
      "lastname": "User",
      "title": "Software Engineer at TestCorp",
      "location": "San Francisco",
      "about": "Passionate about AI and automation",
      "connected": true
    },
    "outreach_profile_id": 1,
    "user_id": 5,
    "new_messages": [{
      "content": "Tell me more!",
      "timestamp": "2025-10-24T12:00:00Z"
    }],
    "callback": {
      "task_name": "send_ai_response"
    }
  }'
```

### Verify in n8n

1. Check webhook execution
2. Verify `target_profile` fields are accessible
3. Check AI prompt includes context
4. Review generated response for personalization
5. Confirm callback includes `user_id`

---

## Summary

✅ **Enhanced Payload:** Now includes complete profile information  
✅ **Rich Context:** AI can generate personalized responses  
✅ **user_id Included:** Required for callback to `send_ai_response`  
✅ **Better Results:** More engaging, relevant conversations  
✅ **Privacy Safe:** Only public LinkedIn data  

**Result:** AI responses are now context-aware, personalized, and much more effective! 🎯🤖

