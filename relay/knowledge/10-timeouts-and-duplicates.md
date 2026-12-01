# Timeouts and duplicate deliveries

Each outbound send has a 10-second overall deadline. A receiver can process the event and fail to return its acknowledgement before that deadline. Relay then records `RECEIVER_TIMEOUT`, with no HTTP response status, and may schedule an automatic retry.

From Relay's timeout log alone, the receiver's processing outcome is unknown. Do not tell a customer that the operation did not happen, or that retrying guarantees no duplicate business effect. Use the stable event ID and a [durable receiver deduplication record](https://docs.relay.test/idempotency-and-deduplication).

Retries retain the original event and delivery IDs but create a new attempt, timestamp, and signatures. A receiver that already processed the event can return a successful acknowledgement without processing it again. A manual retry requires the [usual eligibility and approval checks](https://docs.relay.test/reviewed-manual-retries), even when a customer is confident that its receiver is idempotent.

The simulator has a hidden processing ledger for assertions. That ledger is not ordinary production evidence available to the assistant. A delivered status or HTTP 204 confirms transport acknowledgement; a support response must describe that limited verification accurately.
