# Public API: developer guide

The full list of fields is at `/api/v1/docs` on your installation, under `/public`.

## Keys

The business owner creates a key under **Integrations**, choosing what it may do:

| Scope | Allows |
|---|---|
| `catalog:read` | Products, prices and availability |
| `orders:write` | Placing and following orders |
| `orders:read` | Following orders only |

Send it on every request as `Authorization: Bearer <key>`. A **test** key places orders that reserve no stock and
take no money. The number of requests a minute is limited (setting `api.requests_per_minute`, 120 by default);
past it the answer is `429`.

## Read the catalogue

```sh
curl -H "Authorization: Bearer $KEY" "https://pos.example.com/api/v1/public/products?limit=100&offset=0"
```

## Place an order

```sh
curl -X POST https://pos.example.com/api/v1/public/orders \
  -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: web-order-1042" \
  -d '{"channel_id": "<channel id from the owner>", "external_id": "1042", "fulfilment": "collect",
       "customer": {"name": "Ada", "phone": "0700000000"},
       "lines": [{"sku": "LAMP", "quantity": "2"}]}'
```

`fulfilment` is `collect`, `ship` or `delivery`; the last two need an `address`, and a shipped order must already be
paid (`"paid": true`, with your `payment_reference`). `external_id` is your own order number: sending the same order
again returns the first one, and a different order under the same number is refused (`order_conflict`).

**Retrying.** Networks drop replies. Send the same `Idempotency-Key` with the same body and you get the first
answer again, without a second order. The same key with a different body is refused (`idempotency_mismatch`).

## Follow an order

```sh
curl -H "Authorization: Bearer $KEY" https://pos.example.com/api/v1/public/orders/<id>
```

## Webhooks

Add an address under **Integrations**. Events: `order.created`, `order.status`, `sale.completed`. Each request has
`X-Event`, `X-Delivery` (the same on a retry, so use it to ignore repeats) and
`X-Signature: t=<time>,v1=<signature>`, where the signature is HMAC-SHA256 of `<time>.<body>` with your signing
secret:

```python
import hashlib, hmac

def genuine(secret: str, header: str, body: bytes) -> bool:
    stamp, given = (part.split("=", 1)[1] for part in header.split(","))
    wanted = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(wanted, given)
```

Answer with a 2xx within 10 seconds. Failures are retried after 1, 5, 30, 120 and 720 minutes, then listed under
**Integrations > Not delivered**. After five failures in a row, deliveries to that address pause for five minutes.

## Errors

```json
{"error": {"code": "validation_error", "message": "Some fields are invalid", "details": {"fields": []}}}
```

Act on `code`; `message` is for people.
