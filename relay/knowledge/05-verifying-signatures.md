# Verifying signed webhook requests

## What is a signing secret?

An endpoint signing secret is a secret value known to Relay and the application receiving that endpoint's messages. Relay uses it to create a signature: a check value attached to each request. The receiving application uses its trusted secret to verify the signature, checking that the request is authentic and its body has not been changed.

For example, a warehouse receiving an order update can verify the signature before treating the update as a message from Relay. Signature verification does not establish that the warehouse has finished processing the order.

The signing secret is different from the [producer API key](https://docs.relay.test/publishing-and-authentication) used to publish events into Relay. Changing a producer API key does not update the secret trusted by a receiver.

## Signature format and verification

Relay uses the symmetric Standard Webhooks signature scheme. The headers are `webhook-id`, `webhook-timestamp`, and `webhook-signature`. The timestamp is the current attempt's Unix timestamp in seconds. The event's original occurrence time remains in the original event body.

The signed bytes are the event ID, a period, the attempt timestamp, a period, and the exact original body bytes. Relay computes HMAC-SHA256 using the decoded signing secret, then base64-encodes the digest and prefixes it with `v1,`. A signature header can contain multiple space-separated signatures during [routine rotation](https://docs.relay.test/signing-secret-rotation).

Verify against trusted signing secrets using a constant-time comparison, with an absolute timestamp tolerance of 300 seconds. Accept the boundary at exactly 300 seconds; reject timestamps farther in the past or future. Preserve the raw request body before parsing JSON. Parsing and reserializing can change spaces or byte order and [invalidate a signature](https://docs.relay.test/receiver-authentication-failures) even when the decoded object is unchanged.

The signature scheme version `v1` is not the endpoint's secret version ID. Support tools may expose a key version identifier, but must not return its secret.

A reproducible public test vector is in `relay/fixtures/signing_vectors.json`. Its secrets are synthetic, published for testing, and must never be used in a deployed endpoint. The vector includes the expected signature, exact body text, event ID, and timestamp.

Protocol reference: https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md
