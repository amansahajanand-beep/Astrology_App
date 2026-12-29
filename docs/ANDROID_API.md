# Android integration guide

The Vedic AI backend is a plain REST + WebSocket API. The web app is just one client of it; an Android app calls
the **same endpoints** with the same rules. Nothing browser-specific is required.

* Machine-readable spec (43 user-facing routes, staff `/admin/*` excluded): [`openapi-mobile.json`](openapi-mobile.json).
  Feed it to OpenAPI Generator / Swagger Codegen (`kotlin` + `retrofit2`) for typed models.
  Regenerate after API changes: `python scripts_cli.py export-openapi` (from `backend/`).
* Live, browsable spec while developing: `http://<host>:8000/docs` (disabled in production).

## 1. Base URL

| Where the app runs | Base URL |
|---|---|
| Android emulator -> your PC | `http://10.0.2.2:8000/api/v1` |
| Real phone on the same Wi-Fi | `http://<PC-LAN-IP>:8000/api/v1` (start the server with `--host 0.0.0.0`) |
| Production | `https://api.yourdomain.com/api/v1` (HTTPS/WSS only) |

Plain `http://` needs a debug-only `network_security_config.xml` allowing cleartext to `10.0.2.2` / your LAN IP.
Never ship cleartext. Put the base URL in `BuildConfig`, one value per build type.

CORS does not apply to native apps. The chat WebSocket only rejects a handshake that carries a *browser* `Origin`
header that is not allowed; OkHttp sends none, so it connects normally.

## 2. Conventions

* JSON in/out. The Android app sends **`X-Device-Id` and `X-Device-Secret` headers on every request** (no tokens, no login; see section 3). Public routes need no headers.
* IDs are UUID strings. Timestamps are ISO-8601 UTC. Money is **integer paise** (`100 paise = Rs 1`).
* Errors: `{"detail": "human readable message"}`. Validation errors (`422`) have `detail` as a **list** of
  `{loc, msg, type}`. Branch on the status code, show `detail` when it is a string.

| Status | Meaning in this API |
|---|---|
| 401 | Missing or wrong `X-Device-Id` / `X-Device-Secret` (or the account was deleted). Nothing expires, so a 401 means the headers are not being sent or the secret is wrong. |
| 402 | Not enough wallet balance to start a consultation -> send the user to recharge. |
| 409 | Conflict: an active consultation already exists, previous message still being answered, consultation ended, already rated/flagged, astrologer unavailable. |
| 422 | Validation failed. |
| 429 | Rate limited -> back off. Limits: `/auth/device` 60/h per IP. |

## 3. Identity: the device (no login, no tokens)

The Android app has no accounts and handles **no tokens**. The device is the identity: every request carries two
fixed headers, and nothing expires or needs refreshing.

```
X-Device-Id:     <stable per-install id>
X-Device-Secret: <secret the server issued once>
```

### Why there is a `device_secret`
A device id on its own is not safe as a credential: it leaks (logs, screenshots, backups, rooted phones) and an
account holds money. So the server issues a random **`device_secret` once**; the app keeps it in the Keystore and sends it
with the id. The user never sees or types it. Without the secret, a known device id cannot be used.

### First launch: register once with `POST /auth/device` (public)
```json
{
  "device_id": "<stable per-install id, 8-128 chars [A-Za-z0-9._:-]>",
  "accepted_terms": true,            // after your one-time consent screen
  "accepted_ai_disclosure": true,
  "full_name": "optional", "referral_code": "optional", "platform": "android", "app_version": "1.0.0"
}
```
Response: `{user_id, is_new, device_secret, access_token, refresh_token, ...}`. **Save `device_secret`** and ignore the tokens
(they exist for the web app). From then on use the two headers above. This call creates the account and grants **10 welcome tokens and 1 free minute**. Read them from `GET /wallet` -> `tokens` (and `tokens_per_reply`, default 10).

| Situation | Result |
|---|---|
| Unknown device id, consent flags true | Account created, `device_secret` returned (once). |
| Unknown device id, flags missing | `422`. |
| Known device id, no secret | `401` `device_secret_required` (see "Reinstall" below). |
| Known device id + correct secret | `200`, `is_new: false`, no secret in the body (the app already has it). |

Rate limit: 60 calls/hour per IP. You only call it once per install.

### Startup logic
```
launch
  |- device_secret stored? -> go (just send the headers on every call)
  |- no -> show the one-time consent screen (terms/privacy + "astrologers are AI, astrology is perspective not certainty")
          then POST /auth/device, store device_secret, go
```

### Kotlin
```kotlin
class DeviceIdentity(private val ctx: Context, private val prefs: SharedPreferences /* EncryptedSharedPreferences */) {
    // Stable per app-signing-key + user on this device (Android 8+). Survives app reinstall, not a factory reset.
    val deviceId: String get() = "android-" + Settings.Secure.getString(ctx.contentResolver, Settings.Secure.ANDROID_ID)
    var deviceSecret: String?
        get() = prefs.getString("device_secret", null)
        set(v) = prefs.edit().putString("device_secret", v).apply()
}

// Attach the identity to every API call. This replaces any Authorization/token code.
class DeviceInterceptor(private val id: DeviceIdentity) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val b = chain.request().newBuilder().header("X-Device-Id", id.deviceId)
        id.deviceSecret?.let { b.header("X-Device-Secret", it) }
        return chain.proceed(b.build())
    }
}
// val client = OkHttpClient.Builder().addInterceptor(DeviceInterceptor(identity)).build()

suspend fun registerIfNeeded(api: AuthApi, id: DeviceIdentity) {
    if (id.deviceSecret != null) return
    val out = api.device(DeviceAuthIn(deviceId = id.deviceId, platform = "android", appVersion = BuildConfig.VERSION_NAME,
        acceptedTerms = true, acceptedAiDisclosure = true))     // call this only after the consent screen
    id.deviceSecret = out.deviceSecret
}
```

### Things you must plan for
* **Reinstall / new phone / cleared app data.** If the Keystore secret is lost but the device id is the same
  (ANDROID_ID survives a reinstall), `/auth/device` returns `401 device_secret_required` and the old account (and any
  wallet balance) cannot be reached from that install. This is the price of not allowing a bare device id to log in.
  If you want recovery, add an optional "link email/phone" step (the web `register` endpoints already exist) or Google
  Block Store / Auto Backup for the secret. Android's Auto Backup can restore the secret if you keep it in a backup-eligible file.
* **Money is tied to the device account.** Tell users that clearing data or changing phones loses access.
* **Free trial per device.** One free grant per device id; deleting the account frees the id, so a deleted device can start a
  new account. Add Play Integrity checks later if trial farming becomes a problem.
* **Delete account** (`POST /users/me/delete`): guests send `{"device_secret": "...", "confirm": "DELETE"}` instead of a password.
  It is blocked while the wallet still holds money or a consultation is active.
* Email/phone + password endpoints (`/auth/register`, `/auth/login`...) still exist for the web app; the Android app does not use them.

## 4. Endpoints

All under the base URL. Auth required unless marked public.

**Account & privacy**
* `GET /users/me` - profile. `GET|POST /users/me/consents` (`{purpose, granted}`).
* `GET /users/me/export` - download all my data. `POST /users/me/delete` (`{device_secret, confirm: "DELETE"}` for guest/device accounts) - erase account.

**Birth profiles** (the user can have several; a Kundali belongs to one)
* `GET /birth-profiles`, `GET|PUT|DELETE /birth-profiles/{id}`.
* `POST /birth-profiles` body:
  `name`, `gender?` (`male|female|other`), `date_of_birth` (`YYYY-MM-DD`), `time_of_birth` (`HH:MM:SS`, **local** time at birth place),
  `time_accuracy` (`exact|approx|unknown`), `place_name`, `latitude`, `longitude`, `timezone` (IANA, e.g. `Asia/Kolkata`),
  `ambiguous_time_fold?` (0/1 - the server replies with a message containing `ambiguous_time_fold` when the clock time happened twice on a DST-change day), `is_default`.
* Place search: the web app calls Open-Meteo's free geocoder (`geocoding-api.open-meteo.com/v1/search?name=...`)
  which returns `latitude`, `longitude` and `timezone`. Use the same, or Google Places, then pass the result in.

**Kundali** (`profile_id` = birth profile id)
* `GET /kundali/{profile_id}` -> `{chart, warnings[], ...}`. `chart` has `ascendant`, `planets{Sun..Ketu}` (sign, degree, house, nakshatra, dignity, retrograde),
  `houses[]`, and `divisional{D1, D2, D3, D4, D7, D9, D10, D12, D16, D20, D24, D27, D30, D40, D45, D60}` each as `{ascendant:{sign,sign_index}, planets:{name:{sign,sign_index,house}}}`.
  Draw North/South Indian charts yourself from `sign_index` / `house` (see the web `KundaliChart.tsx`).
* **Other charts:** every `divisional.Dn` has the same shape, so one chart view draws them all. Suggested grouping: *Main charts* = D1, D9, D10, D2; *Other charts* = D3 siblings, D4 property, D7 children, D12 parents, D16 vehicles/comforts, D20 spiritual, D24 education, D27 strengths, D30 misfortunes, D40 maternal, D45 paternal, D60 past karma. The Moon chart (Chandra Lagna) and Sun chart (Surya Lagna) are D1 with the houses counted from the Moon or Sun sign: `house = (planet.sign_index - moon.sign_index + 12) % 12 + 1`.
* **Ashtakavarga:** `GET /kundali/{id}/ashtakavarga` (also inside `chart.ashtakavarga`) -> `{signs[], lagna_sign_index, bav{planet:[12 by sign]}, sav[12 by sign], bav_totals, sav_total (337), bav_by_house, sav_by_house, prastara{planet:{contributor:[12 flags]}}}`. Index 0 = Aries for the by-sign arrays; the by-house arrays start at the 1st house from the Lagna.
* `GET /kundali/{id}/dasha?level=1..3&current_only=true|false`
* `GET /kundali/{id}/yogas` -> `{yogas[], doshas[]}`; each `{name, present, rule, details{}, note, meaning}`.
* `GET /kundali/{id}/transits?at=<ISO>`

**Horoscope**
* `GET /horoscope/daily?profile_id=...&on=YYYY-MM-DD?`
* `GET /horoscope/panchang?latitude=&longitude=&timezone=&on=` - **public**.

**Matching & reports (paid)**
* `POST /matching` `{groom_profile_id, bride_profile_id}`.
* `GET /reports/catalog` (public). `POST /reports` `{type: "kundali"|"matching"|"transit", profile_id, partner_profile_id?, idempotency_key}`
  (idempotency_key: 8-64 chars `[A-Za-z0-9_-]`, generate a UUID per purchase attempt - retrying with the same key never double-charges).
  `GET /reports`, `GET /reports/{id}`.

**Astrologers** (all AI personas) - `GET /astrologers?specialization=&language=` (public), `GET /astrologers/{slug}`.

**Wallet & payments** - see section 6. `GET /wallet` -> `{balance_paise, balance_inr, free_seconds, tokens, tokens_per_reply}`; `GET /wallet/transactions`; `GET /payments`.

**Consultations (chat)** - see section 5. `GET /consultations?page=&size=`, `GET /consultations/{id}` (with all messages and summary),
`POST /consultations`, `POST /consultations/{id}/end`, `POST /consultations/{id}/rating` `{stars 1-5, comment?}`,
`POST /consultations/{id}/messages/{seq}/flag` `{reason, comment?}` (report an AI reply).

## 5. Chat

Every astrologer is an **AI persona**; the UI must keep saying so. Billing is per minute at the astrologer's
`price_per_minute_paise`, drawn first from the free pool, then the wallet. Welcome/purchased **tokens** are spent first, 10 per reply (see "Welcome tokens").

### Flow
1. `GET /astrologers` -> user picks one. User picks (or creates) a birth profile.
2. `POST /consultations` `{astrologer_slug, birth_profile_id}` -> `201` with `id`, `seconds_left`, `balance_paise`, `free_seconds`.
   `402` = recharge needed; `409` = an active consultation exists (resume or end it).
3. Open the WebSocket (below) and chat. **The clock only starts after the first delivered reply**, and time spent waiting for the AI is never billed.
4. End with a `{"type":"end"}` frame or `POST /consultations/{id}/end`. Then offer the rating screen.
5. `GET /consultations/{id}` re-loads the transcript (use it on app restart or after a dropped connection).

### WebSocket `wss://<host>/api/v1/chat/ws/{consultation_id}`
All frames are JSON text.

Client -> server
```json
{"type":"auth","device_id":"<id>","device_secret":"<secret>"}   // MUST be the first frame, within 10 s
{"type":"message","text":"Will my career improve?","client_msg_id":"<uuid>"}
{"type":"end"}
```
Server -> client

| `type` | Payload | UI action |
|---|---|---|
| `ready` | `status, seconds_left, charged_paise, balance_paise, free_seconds` | Enable input |
| `ack` | `message_id` | Mark the user's bubble as sent |
| `meta` | `tier, model, intents, knowledge_used` | Ignore (diagnostics) |
| `delta` | `text` | Append to the astrologer bubble (stream) |
| `turn_done` | `status, billable, seconds_left, ...` | Reply finished; `status != "ok"` means the answer failed (not billed) |
| `tick` | `seconds_left, charged_paise, balance_paise, free_seconds` (every ~5 s) | Update the timer. **The server value is authoritative**; the client timer is display only |
| `low_balance` | `seconds_left` | Prompt to recharge |
| `ended` | `reason, ...` | Close the chat, show summary/rating |
| `error` | `message`, optional `status` | Show; e.g. `status 409` = previous message still being answered |

Close code `4401` = wrong device id/secret, `4403` = origin rejected. If the socket drops,
billing continues server-side until the idle timeout, so reconnect quickly and re-`auth`. Send one message at a time
(wait for `turn_done`). Reuse `client_msg_id` when retrying the same message.

### Alternative: HTTP streaming
`POST /consultations/{id}/messages` `{text, client_msg_id?}` returns `text/event-stream` with the same events
(`data: {...}\n\n`). Useful if you prefer not to hold a socket; you lose the live `tick`s (poll `GET /consultations/{id}`).

### Kotlin (OkHttp)
```kotlin
val req = Request.Builder().url("wss://api.example.com/api/v1/chat/ws/$consultationId").build()
val ws = client.newWebSocket(req, object : WebSocketListener() {
    override fun onOpen(ws: WebSocket, r: Response) {
        ws.send(JSONObject().put("type", "auth").put("device_id", identity.deviceId).put("device_secret", identity.deviceSecret).toString())
    }
    override fun onMessage(ws: WebSocket, text: String) {
        val ev = JSONObject(text)
        when (ev.getString("type")) {
            "delta" -> appendToBubble(ev.getString("text"))
            "tick", "ready" -> showTimer(ev.getInt("seconds_left"), ev.getInt("balance_paise"))
            "low_balance" -> promptRecharge()
            "ended" -> finishChat(ev.optString("reason"))
            "error" -> showError(ev.optString("message"))
        }
    }
    override fun onClosing(ws: WebSocket, code: Int, reason: String) { if (code == 4401) showError("Device not recognised") }
})
fun send(text: String) = ws.send(JSONObject(mapOf("type" to "message", "text" to text,
        "client_msg_id" to UUID.randomUUID().toString())).toString())
```

## 6. Wallet recharge (Razorpay)
1. `POST /payments/orders` `{amount_paise}` -> `{order_id, amount_paise, currency, key_id, payment_id}`.
2. Open Razorpay Checkout with the Razorpay **Android SDK** using `key_id` and `order_id`.
3. On success the SDK returns `razorpay_payment_id`, `razorpay_order_id`, `razorpay_signature`; send them to
   `POST /payments/verify`. Response `{status, outcome}`; `outcome: "pending"` means the webhook will credit within moments - refresh `GET /wallet`.
4. Never credit the balance on the client; the server's `GET /wallet` is the source of truth.

> **Google Play policy:** selling digital services (AI chat time/reports) inside an Android app may require Google Play Billing
> rather than an external gateway. Check Play's Payments policy for your category before publishing.

## 7. Release checklist for the app
* HTTPS/WSS only in release builds; pin the host if you can.
* Show the AI disclosure and "perspective, not certainty" wording on the first-launch consent screen and in chat (the first `/auth/device` call requires the two `accepted_*` flags).
* Handle 401 (headers missing/wrong), 402, 409 and 429 as above.
* Do not log the device secret, birth details or chat content.
* Not provided by the backend today: push notifications (FCM) and social/Google sign-in. Play Billing purchases are verified server-side (see "Buying tokens").


## Welcome tokens

* A new device gets **10 tokens and 1 free minute** (`DEVICE_FREE_TOKENS`, `DEVICE_FREE_TRIAL_SECONDS`). Every delivered AI reply costs **10 tokens** (`tokens_per_reply`), so the first reply is free.
* The free minute (and any wallet money) is used first; tokens pay for replies once that can no longer cover a chat. While a reply is paid by tokens the per-minute clock does **not** run. Chat events (`ready`, `turn_done`, `tick`, ...) and `GET /consultations/{id}` carry the current `tokens`.
* When tokens are below 10 and the wallet has no money or free seconds, sending a message fails with HTTP **402** ("Your free tokens are used up..."). Show the recharge screen.
* Ledger rows from `GET /wallet/transactions` include `tokens_delta` and `tokens_after`.
* Tunables in `backend/.env`: `DEVICE_FREE_TOKENS`, `TOKENS_PER_REPLY` (10), `DEVICE_FREE_TRIAL_SECONDS` (default 60).

## Buying tokens (Google Play in-app purchase)

Tokens are sold as **consumable** Play products. Create these product ids in Play Console (or change `PLAY_TOKEN_PACKS` in `backend/.env`):
`pack1` -> 150 tokens, `pack2` -> 500, `pack3` -> 850, `pack4` -> 1800, `pack5` -> 3800. The server decides the amount from the product id; the app cannot choose it.

1. `GET /payments/play/packs` -> `[{product_id, tokens}]`. Show these in your store screen (use Play's own price strings).
2. Launch the Play Billing purchase flow for the `product_id`.
3. On success send `POST /payments/play/verify` with `{"product_id": "pack1", "purchase_token": "<Purchase.purchaseToken>"}` (the two identity headers as usual).
   Response: `{"status": "credited" | "already_credited" | "pending", "tokens_added", "tokens", "tokens_per_reply"}`. Update the UI from `tokens`.
4. Do **not** consume/acknowledge the purchase in the app; the server consumes it after crediting. If the call fails (network), keep the purchase and retry later - retries never double-credit. Re-check unconsumed purchases (`queryPurchasesAsync`) on app start and send them again.
* `pending` = Play has not completed the payment yet; call again later. `402` = the purchase was cancelled. `409` = that purchase was already redeemed by another account. `404` = unknown product. `503` = Google Play unreachable or not configured, retry.

Server setup (once): in Play Console create a service account with access to the app (permissions *View financial data* and *Manage orders and subscriptions*), download its JSON key, and set in `backend/.env`:
`GOOGLE_PLAY_PACKAGE_NAME=com.your.app` and `GOOGLE_PLAY_SERVICE_ACCOUNT_JSON=C:\path\to\key.json`. Keep that file out of git.

### What a new Android user gets, in order
1. **First: the free minute** (`free_seconds: 60`). The timer runs and the chat ends when it hits zero.
2. **Then: the 10 welcome tokens.** In a new chat, one reply costs 10 tokens and no timer runs.
3. **After that** `POST /consultations` or a message returns **402**. The user buys a token pack (section "Buying tokens") and chats again, 10 tokens per reply.

## Subscriptions (Google Play)

Each billing period of a subscription adds coins (tokens) to the wallet. Create these as **subscription** products in Play Console (or edit `PLAY_SUBSCRIPTIONS` in `backend/.env`):

| product_id | First period | Each renewal | Period |
|---|---|---|---|
| `weekly_plan` | 150 tokens (3-day intro, Rs 5) | 850 tokens (Rs 699) | 7 days |
| `monthly` | 1700 tokens | 1700 tokens | 30 days |
| `yearly` | 4500 tokens | 4500 tokens | 365 days |

* `GET /payments/play/subscriptions` -> `[{product_id, first_period_tokens, renewal_tokens, period_days}]`.
* After the Play purchase, call `POST /payments/play/subscription/verify` with `{"product_id": "weekly_plan", "purchase_token": "<token>", "order_id": "<Purchase.orderId>"}`
  (`tokens` is only read in trust mode). Response: `{status: credited | already_credited | pending, tokens_added, tokens, active, expires_at, auto_renewing, subscription_status}`.
* **Renewals:** call the same endpoint again on every app start and whenever Play reports a renewed purchase (`queryPurchasesAsync`), with the current purchase token and its `orderId`
  (renewals have an order id ending `..0`, `..1`, ...). Each Play order credits once, so repeating the call is harmless.
* `GET /payments/play/subscription` -> `{active, product_id, subscription_status, auto_renewing, expires_at}` to show the user's plan.
* Errors: `404` unknown product, `402` subscription not active (expired/on hold), `409` belongs to another account, `503` Google Play unreachable or not configured.
* Today renewals are picked up when the app calls the endpoint. For credit the moment Play renews (even if the app is closed) a Play real-time notification (Pub/Sub) webhook is needed; it is not built yet.
* Tokens from subscriptions and packs are the same coins: 10 per reply.

### Acknowledging purchases (required by Google)
Google refunds any purchase that is not **acknowledged within 3 days**, and the Play Store shows "Confirm plan" until then.
* The server acknowledges the subscription itself after crediting, but **only when `GOOGLE_PLAY_SERVICE_ACCOUNT_JSON` is configured** (it logs a warning when it is not).
* Until the service account is set up, the app must call `billingClient.acknowledgePurchase(...)` for the subscription right after `POST /payments/play/subscriptions/verify` returns 200 (skip it if `purchase.isAcknowledged` is already true).
* For one-time token packs the server consumes the purchase (which also acknowledges it), or the app calls `consumeAsync` when the server has no Google credentials.

## Reinstall / cleared app data (recovering the account)
The `device_secret` lives in the app's private storage, so uninstalling the app (or clearing its data) deletes it while the device id
(`ANDROID_ID`-based) stays the same. The server cannot hand the old secret out again.
* **`DEVICE_ALLOW_RECLAIM=true` (server setting):** `POST /auth/device` with a known device id and **no secret** re-claims the account:
  the response is `200`, `is_new: false`, the same `user_id` (coins and history kept) and a **new `device_secret`** (the old one stops working). Save it like the first one.
* **`false` (default):** that call returns `401 device_secret_required` and the old account cannot be reached after a reinstall.
* Trade-off: with re-claim on, anyone who learns a device id can take over that account. Keep the id out of logs and screens, and add Play Integrity before charging real money.
* The app should call `/auth/device` whenever it has **no saved secret**, with the same stable `device_id` as before. Do not generate a new random id on each install, or the user starts over with a new account.
