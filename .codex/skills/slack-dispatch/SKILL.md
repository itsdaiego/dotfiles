---
name: slack-dispatch
description: Send Slack messages when the user asks to ping, message, notify, remind, or follow up with a person, bot, channel, or group in Slack. Resolve and use the recipient's actual Slack ID or channel ID before sending.
---

# Slack Dispatch

Use this skill whenever the user asks to send, ping, message, notify, or follow up with someone in Slack.

Before sending a message, resolve the destination and recipient:

- For a channel, find its Slack channel ID. For a person or bot, find their Slack user ID.
- When the user wants a person or bot to act, mention the resolved ID with Slack syntax: `<@USER_ID>`. Do not rely on plain-text names, `@display-name`, or a channel post without a mention.
- If the recipient cannot be resolved confidently, ask the user or state the ambiguity. Do not guess an ID.
- If a channel already has a relevant thread, reply in that thread and retain the real mention when action is required.

After sending, confirm the message contains the intended structured mention and return its Slack permalink. Use a draft only if the user asked for a draft. Keep the message within the user's requested scope and do not make unrelated Slack changes.
