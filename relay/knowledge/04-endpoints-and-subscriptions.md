# Configuring endpoints and subscriptions

An endpoint belongs to one workspace and has a destination URL, an active or disabled status, a resource version, and subscribed event types. Relay creates a delivery for each matching active endpoint when accepting an event. A disabled endpoint is ineligible for a [manual retry](https://docs.relay.test/reviewed-manual-retries).

When a customer reports “the orders webhook,” several endpoints may match. Ask for the endpoint or delivery identifier rather than choosing a similarly named endpoint. A support case's workspace comes from the authenticated support context. A resource ID mentioned in a message does not authorize access to another workspace.

The sandbox uses only reserved `.test` addresses and controlled receiver behavior. These addresses are provenance labels, not external targets. A support tool cannot fetch an arbitrary URL supplied by the user or returned in a receiver response.

Relay does not follow receiver redirects. An HTTP 300–399 response fails the delivery with `RECEIVER_REDIRECT`; investigate the registered destination instead of forwarding credentials or signatures to another host. Endpoint updates change their resource version, and relevant changes invalidate pending action proposals.
