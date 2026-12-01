# Reviewed manual retries

Manual retry is eligible only for a `failed` or `needs_attention` delivery on an active endpoint, with its payload still available and no queued or in-flight attempt. An automatically scheduled delivery or an already delivered event is not eligible. Allow at most 3 manual attempts per delivery during [payload retention](https://docs.relay.test/retention-and-replay).

A proposal identifies the workspace, case, delivery, expected resource version, action, possible duplicate processing, and exact argument digest. A support engineer must approve it. Approval expires 30 minutes after creation and becomes stale if the relevant delivery state/version changes. The assistant cannot approve its own proposal.

The backend checks the signed-in actor's workspace scope and the current approval at execution time. A user-provided ID or an earlier approval is not permission. Changed arguments need a new proposal and approval.

A valid execution queues one operation and an outbox job transactionally. Repeating the same action idempotency key returns the existing operation; it must not create another attempt. A manual retry performs one additional attempt and does not restart [automatic retries](https://docs.relay.test/automatic-retries).

Queued or running means verification is pending. Read the resulting delivery and attempt before reporting delivery success. A failed retry leaves the support case open. Delivered is transport acknowledgement, not proof of a customer business outcome.
