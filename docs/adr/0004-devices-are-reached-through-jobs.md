# 4. Devices are reached through queued jobs

**Status:** accepted.

**Decision.** The application never talks to a printer or drawer directly. It records a job for a device; one
function delivers it and reports success or an error, which can be retried.

**Why.** Browsers cannot reach most hardware, and the models are not yet chosen. A driver or local print agent can
replace delivery without changing anything else.

**Cost.** Until then nothing physical happens. See [DEVICES.md](../DEVICES.md).
