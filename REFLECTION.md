# Reflection Document: Urja Meter Ops API

This document reflects on the development process, architectural decisions, and key lessons from building the REST API wrapper.

---

## 1. What was the most difficult part of the assignment?
The most challenging aspect was bypassing SvelteKit's built-in security features:
1. **CSRF Form Blockers**: Form submissions on the SvelteKit backend initially returned `403 Forbidden` with the body `"Cross-site POST form submissions are forbidden"`. Identifying that SvelteKit performs strict `Origin` and `Referer` checks on `POST` requests required analyzing the HTTP headers and simulating the exact browser context.
2. **SvelteKit `devalue` Parser**: SvelteKit serializes page loader state using a proprietary compressed reference format inside `__data.json` endpoints. Standard regex HTML scraping is extremely fragile and prone to breaking on layout changes. Implementing a reliable recursive resolver that parses SvelteKit's index referencing format was highly satisfying and vastly more robust.
3. **Signed Export Signature**: Deducing the cryptographic requirements of the `/portal/export` endpoint by tracing the minified Svelte compiled JS bundle (`node4.js` and dynamic chunks) to find the HMAC-SHA256 string concatenation format (`"GET\n/portal/export\npage=1\n{timestamp}"`).

---

## 2. What assumptions did you make during design/implementation?
1. **Session Lifespan**: We assumed that the session token `__Secure-better-auth.session_token` expires periodically. Thus, we implemented automatic re-authentication inside our client's HTTP request handler (`_request`) to automatically catch expiration events and re-establish the session.
2. **Data Consistency**: We assumed that the coordinates (latitude/longitude) and the power network hierarchy of a meter do not change frequently. This led us to cache them rather than making multiple live portal detail page requests, which would degrade performance.
3. **DT Hierarchy Mapping**: We assumed that meters grouped under the same DT share the same Zone, Circle, Division, Subdivision, Substation, and Feeder hierarchy.

---

## 3. What mistakes occurred and how were they resolved?
1. **Wrong Page ID Tracking**: During initial JS reconnaissance, we searched for routes inside `app.js` using double quotes, but they were compiled in minified Svelte chunks using backticks/single quotes. We resolved this by building a broader regex script that scanned all Svelte node bundles (nodes 0 to 7) to extract the routing mapping.
2. **Python Set Indexing**: In our JS chunk analysis script, we attempted to slice a Python `set` object (`set(fetch_calls)[:5]`), which caused a `TypeError`. We quickly caught and fixed it by converting the set into a list (`list(set(fetch_calls))[:5]`).

---

## 4. Architectural Trade-offs: Caching vs. Live Queries
- **Live Queries**: Querying `/portal/meters/search` and `/meters/{id}` directly on every API request would mean that each endpoint takes **1.5 to 3.0 seconds** to complete, since it involves sending multiple requests to the legacy server.
- **In-Memory Cache (Hybrid Approach)**:
  - We implemented an in-memory cache populated from `/portal/export` (which returns all 403 meters in a single API call).
  - This allows `GET /api/v1/meters`, `GET /api/v1/meters/{id}`, and `GET /api/v1/hierarchy` to return in **<5ms**.
  - We still support the `live=True` query parameter on search and detail endpoints to allow downstream users to force a fresh fetch from the legacy portal if needed.
  - Consumption history (`GET /api/v1/meters/{id}/consumption`) is always queried live, as energy stats change continuously.

---

## 5. What are the key improvements for a production setup?
If given more time, we would implement:
1. **Persistent Cache Store**: Replace the in-memory dictionary cache with a Redis instance to persist the cache across server restarts and coordinate caching across multi-process uvicorn workers.
2. **Periodic Background Scheduler**: Use a scheduler like `APScheduler` or Celery Beat to refresh the cache every 30 minutes in a separate thread/process, completely eliminating the cache refresh latency for the client.
3. **Advanced Connection Pooling**: Configure httpx connection pooling limit settings to manage concurrency gracefully under high traffic.
