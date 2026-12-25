# 3. Outside services are simulated behind small interfaces

**Status:** accepted until the client supplies accounts.

**Decision.** Payments, tax, government filing, email, SMS, push, single sign-on, devices, virus scanning and the
language model have stand-ins with one seam each. Production refuses to start with simulated payments or tax, and
government filing refuses to run in production.

**Why.** The system can be built and tried end to end without keys.

**Cost.** None of the real integrations is proven. Each needs building and testing against the provider.
