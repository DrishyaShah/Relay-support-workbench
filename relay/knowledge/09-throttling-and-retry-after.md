# Receiver throttling and Retry-After

A receiver returning HTTP 429 can ask Relay to wait using `Retry-After`. Relay also considers this header on HTTP 503. It accepts a nonnegative integer number of seconds or an HTTP date. Invalid or past values contribute zero additional delay.

Cap the header's contribution at 3,600 seconds. Use the larger of that value and the [automatic base delay](https://docs.relay.test/automatic-retries), then add the documented seeded jitter. The header cannot shorten a base delay or extend the 24-hour automatic delivery window. Relay ignores Retry-After on other status codes.

If a delivery is already scheduled, explain the recorded next-attempt time and receiver rate-limit response. Do not propose repeated manual retries while the automatic delivery is active. A manual retry cannot bypass receiver throttling or reset the automatic schedule.

When the receiver keeps throttling until the attempt/time budget is exhausted, the case may need a customer-side capacity change or engineering handoff. Record the receiver response and schedule; do not describe throttling as a secret-rotation failure without evidence.
