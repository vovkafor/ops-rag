# Notification delivery
id: notifications
effective: 2026-01-01

## Email bounce surge [bounce]
If permanent email bounces exceed two percent, pause the campaign and isolate the destination domain with the most failures. Keep transactional mail enabled.

## Push delivery paused [push]
If push tokens are accepted but deliveries drop, check the regional provider status and the per-platform credentials expiry. Route only the affected platform to its backup provider.

## SMS delivery receipts lag [sms]
When SMS receipts lag, compare submission time with carrier acknowledgement time. Hold retries while carrier acknowledgements are still arriving.
