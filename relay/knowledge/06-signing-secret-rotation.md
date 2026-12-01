# Rotating endpoint signing secrets

## What does routine rotation mean?

A signing secret is the secret value Relay uses to sign an endpoint's requests, which the receiver uses to check their authenticity. Rotation means replacing that value with a new one. Routine signing-secret rotation is a planned replacement with a transition period for updating the receiver. Routine describes the rotation process; it is not a separate kind of signing secret.

The customer who manages the endpoint starts a routine rotation when their receiver team is ready. Relay keeps the current endpoint signing secret active until the customer initiates a rotation or the secret is revoked. See [what a signing secret does](https://docs.relay.test/verifying-signatures) for the purpose and verification details.

## Routine overlap

Routine signing-secret rotation has a 24-hour overlap. At rotation start, Relay signs each request with the old and new secrets and includes both signatures. A receiver can [verify either](https://docs.relay.test/verifying-signatures) while its deployment is updated. At the exact end of the overlap, the old key retires and Relay signs only with the new key.

During the overlap, deploy the new secret to the receiver and confirm that it can verify a signature made with the new secret before the old one retires. You can automate the receiver update through your deployment or secrets manager.

For example, if your team starts a rotation at `2026-01-14T10:00:00Z`, Relay retires the old key at `2026-01-15T10:00:00Z`. If a receiver still trusts only the old secret after that point, its verification can fail. Compare attempt times with rotation history, then ask the customer to confirm the receiver's deployed version. Timing alone is a hypothesis, not proof of its configuration.

## Emergency revocation

Emergency revocation is different: the revoked key stops being valid immediately, with no overlap. Never restore a retired or revoked key to make a retry work. Guide the customer to install the current valid secret in its own environment.

## Retrying after a change

A manual retry signs the original event body with the secrets valid for the new attempt and uses a fresh timestamp. Updating the producer API key does not fix a [receiver signing-secret mismatch](https://docs.relay.test/receiver-authentication-failures). Support diagnostics show version IDs, activation, retirement, and revocation times; they cannot reveal or install a secret.
