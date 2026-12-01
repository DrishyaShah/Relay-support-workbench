# Automatic retry policy

Relay permits at most 8 automatic attempts, including the first, within 24 hours of the first attempt. HTTP 408, 429, any HTTP 500–599 response, and transport failures are retryable while budgets remain. HTTP 401/403 needs attention; other HTTP 400–499 responses fail without automatic retry. Redirects are not followed.

The base delays before attempts 2–8 are:

| Next attempt | Base delay |
| --- | --- |
| 2 | 60 seconds |
| 3 | 300 seconds |
| 4 | 900 seconds |
| 5 | 3,600 seconds |
| 6 | 10,800 seconds |
| 7 | 21,600 seconds |
| 8 | 43,200 seconds |

Delays are measured from the previous attempt's completion. Apply the larger of the base delay and an [eligible capped Retry-After value](https://docs.relay.test/throttling-and-retry-after), then add deterministic jitter from 0–10%, rounded up to whole seconds. The seed, delivery ID, and completed automatic attempt number determine the jitter, making sandbox resets reproducible.

Never schedule an automatic attempt at or after the 24-hour deadline. The backend returns the authoritative `next_attempt_at`; the assistant should read it rather than inventing a timestamp. When no automatic attempt remains eligible, mark the delivery failed. A [reviewed manual retry](https://docs.relay.test/reviewed-manual-retries) is a separate budget and does not restart this schedule.
