# Producer idempotency and receiver deduplication

Relay retains publish idempotency keys for 24 hours, scoped to the authenticated workspace. The same unexpired key with an identical request body returns the original event ID. Reusing it with a different body returns HTTP 409 and creates no second event. After the 24-hour retention expires, reusing that key can create a new event.

This protects retried publish requests. It does not prevent repeated delivery attempts for an accepted event. Receiving applications must separately deduplicate by Relay event ID. Record that ID atomically with the business operation or use an equivalent durable idempotency mechanism.

Keep receiver deduplication records for at least [Relay's seven-day replay window](https://docs.relay.test/retention-and-replay). Event IDs remain stable on retries, while the attempt ID, attempt timestamp, and signatures change. Event ordering is not guaranteed, so an occurrence timestamp alone is not a deduplication key or a reliable ordering sequence.

[A timeout does not prove that the receiver did nothing.](https://docs.relay.test/timeouts-and-duplicates) When a delivery is retried, the receiver can acknowledge a previously processed event without performing the operation again. Delivery acknowledgement still does not prove completion of the customer's business process.
