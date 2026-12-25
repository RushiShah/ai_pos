# 2. The till records; the server never refuses a sale

**Status:** accepted.

**Decision.** A sale made at the till is stored even when the server disagrees with it (price, tax, permission,
self-checkout rules). It is flagged for review.

**Why.** The goods have left and the money is taken. Refusing the record would only hide what happened.

**Cost.** Rules are enforced on screen and reviewed afterwards, not guaranteed by the server.
