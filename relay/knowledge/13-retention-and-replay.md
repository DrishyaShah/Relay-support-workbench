# Retention and replay limits

Event payloads are retained for seven days from Relay's `accepted_at` time. At exactly the expiry timestamp, a payload is unavailable for replay. Retention is anchored to acceptance, not the event's original occurrence time; a customer can publish a historical event.

Sanitized attempt logs are retained for 30 days from completion. Log availability does not imply payload availability. A failed delivery whose payload has expired cannot be manually retried even if its attempt history is visible. Explain the retention limitation and hand off when the customer needs another recovery path; do not invent or reconstruct a missing payload.

[Receiver deduplication records](https://docs.relay.test/idempotency-and-deduplication) should cover at least the seven-day replay window. Publish idempotency keys have a separate 24-hour retention period. These are three different concerns: preventing duplicate publishes, limiting retained replay material, and avoiding repeated receiver business effects.

A retry does not extend payload retention. An expired payload, a disabled endpoint, or an active/in-flight delivery [fails eligibility](https://docs.relay.test/reviewed-manual-retries) independently of whether a person previously approved an action.
