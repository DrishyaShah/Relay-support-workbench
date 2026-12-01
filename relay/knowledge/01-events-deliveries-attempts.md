# Events, deliveries, and attempts

A webhook is a message sent as an HTTP request when something happens in an application. Relay manages sending those messages to subscribed receiving applications. Start with the [Relay overview](https://docs.relay.test/overview) for the product's purpose and a complete example.

## Event, delivery, and attempt

An event is a fact published by a customer, such as `order.paid`. Relay assigns an immutable event ID and records its event type, original occurrence time, acceptance time, schema version, and body. A publish response of HTTP 202 means Relay accepted the event for delivery attempts. It does not mean a receiving application has accepted or processed it.

A delivery connects one event to one subscribed active endpoint. [Publishing one event](https://docs.relay.test/publishing-and-authentication) to three matching endpoints creates three deliveries. Each HTTP send for a delivery is an attempt. Automatic and reviewed manual retries retain the event and delivery IDs and create new attempt IDs.

Relay provides at-least-once delivery attempts. An endpoint that remains unavailable can exhaust its delivery budget; permanent success is not guaranteed. Events can arrive out of order, and the same event can arrive more than once. Receivers should record processed event IDs and [handle duplicate requests](https://docs.relay.test/idempotency-and-deduplication) without repeating a business operation.

A delivery becomes `delivered` when Relay records a response in the HTTP 200–299 range. This is transport acknowledgement. An asynchronous receiver can acknowledge a request before completing its work; Relay cannot infer that an order shipped or an invoice was settled.

## Example

```text
evt_order_17
  -> del_warehouse_17 -> att_17_1 (timeout)
                      -> att_17_2 (204)
  -> del_reporting_17 -> att_reporting_17_1 (200)
```

The warehouse receiver might have processed the first request before its response was lost. Its second request still carries `evt_order_17`, allowing safe duplicate recognition.
