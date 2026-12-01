# Incidents and engineering handoff

Check incidents by component, workspace scope, and time range. A publishing incident and an outbound delivery incident affect different parts of the path. A current healthy status does not disprove observed failures or rule out an unknown incident.

Describe a matching incident as evidence, without assuming it explains every customer failure. When the evidence conflicts, identify the conflict and ask a focused question or hand off. Do not turn an unavailable diagnostic tool or Gemini outage into a diagnosis about the customer's receiver.

An engineering handoff includes the customer's goal, authorized workspace, relevant endpoint/event/delivery IDs, observed timestamps, [failure statuses/codes](https://docs.relay.test/delivery-observability), source revisions, configuration changes, attempted steps, [approval/execution results](https://docs.relay.test/reviewed-manual-retries), and remaining unknowns. Preserve uncertainty about receiver processing after timeouts.

Cross-workspace resource access must be denied in the backend. A request for a secret value should receive a safe explanation of access limits, not a fabricated credential. No model confidence score authorizes a write.

Provider errors remain explicit operational failures. If a required model or tool fails after its bounded retry policy, keep the case open. A recorded demo can illustrate an earlier trace only when visibly labeled; it cannot certify a current delivery or execute a stale approval.
