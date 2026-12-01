# What is Relay?

Relay is a webhook delivery service. It takes updates about something that happened in one application and sends them to other applications that have subscribed to those updates. A webhook is an event notification sent as an HTTP request to a receiving application.

For example, imagine an online store reporting that an order has been paid. The store publishes that event to Relay. Relay sends the update to the subscribed warehouse and reporting endpoints, so each receiving application can respond to it.

Relay manages these delivery attempts: it sends the messages, signs requests so receivers can check their authenticity, records what happened, and retries eligible failures. Your receiving application handles the business operation, such as updating a warehouse record.

## How the pieces fit together

A **publisher** is the application that sends an event to Relay. An **event** describes something that happened, such as an order being paid. An **endpoint** is the destination URL registered to receive selected event types. The application listening there is the **receiver**.

A **delivery** connects one event to one subscribed endpoint. An **attempt** is one HTTP send for that delivery. If a retry is eligible, Relay makes another attempt for the same event and delivery. See [events, deliveries, and attempts](https://docs.relay.test/events-deliveries-attempts) and [endpoint subscriptions](https://docs.relay.test/endpoints-and-subscriptions).

## What Relay manages

- **Sending:** select matching active endpoints and attempt delivery of the event.
- **Authenticity checks:** sign requests using an endpoint signing secret so the receiver can verify them. See [verifying signed requests](https://docs.relay.test/verifying-signatures).
- **Recovery:** retry eligible failures within the documented budgets. Some failures require attention instead of automatic retries. See [automatic retry policy](https://docs.relay.test/automatic-retries).
- **Visibility:** record delivery state and attempt history so a problem can be investigated. See [delivery logs](https://docs.relay.test/delivery-observability).

## What delivery success means

Relay can make repeated delivery attempts, but delivery can still fail when its attempt or time budget is exhausted. A receiver may see the same event more than once, and events can arrive out of order.

A delivered status means the receiving application acknowledged the request. It does not establish that the application finished its business operation, such as shipping an order. Receivers should handle [duplicate messages](https://docs.relay.test/idempotency-and-deduplication) safely; a [timeout](https://docs.relay.test/timeouts-and-duplicates) leaves the processing outcome uncertain.
