# Metrics and tracing
id: observability
effective: 2026-01-01

## Missing metrics from one zone [gap]
If metrics vanish from only one zone, inspect collector scrape failures and check its remote-write queue. Restart one collector only after recording the last successful scrape timestamp.

## Missing trace spans [trace]
If traces contain only ingress spans, compare the propagated traceparent header across the service boundary. Restore header forwarding before raising the sampling rate.

## Repeated pages for one incident [alerts]
When identical alerts page multiple teams, inspect grouping keys and the shared incident label. Apply a scoped silence only after confirming that the original page is acknowledged.
