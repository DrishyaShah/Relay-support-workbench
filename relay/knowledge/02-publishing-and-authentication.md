# Publishing events and API authentication

Publish to `POST /v1/events` with a workspace-scoped producer API key and [an `Idempotency-Key`](https://docs.relay.test/idempotency-and-deduplication). The request supplies an event type, an occurrence timestamp, schema version, and data. Relay assigns the event ID after acceptance. Valid accepted requests return HTTP 202 and that ID.

A producer API key authenticates traffic **into Relay**. An endpoint signing secret [authenticates requests **from Relay to a receiver**](https://docs.relay.test/receiver-authentication-failures). They are different credentials. Rotating a producer key does not rotate an endpoint signing secret.

If publishing returns 401 or 403, inspect the producer's key version and workspace permission. A rejected publish creates no event or delivery. Check accepted-publish counts before investigating outbound attempts. Never claim Relay accepted an event when its publish request was rejected.

## Example request

```http
POST /v1/events
Authorization: Bearer <producer-api-key>
Idempotency-Key: checkout-order-17
Content-Type: application/json

{"event_type":"order.paid","occurred_at":"2026-01-15T10:00:00Z","schema_version":"1","data":{"order_id":"order_17"}}
```

Placeholders are not working credentials. Support diagnostics report credential version identifiers and response statuses, never secret values. If several workspaces are involved, verify the authenticated workspace before selecting an endpoint or interpreting its logs.
