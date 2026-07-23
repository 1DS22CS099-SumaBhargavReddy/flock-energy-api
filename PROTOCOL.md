# Protocol Discovery Document: Urja Meter Ops Portal

This document reverse-engineers and documents the under-the-hood behavior of the legacy **Urja Meter Ops** portal (`https://urja-ops.flockenergy.tech`).

---

## 1. Authentication & Session Management

The legacy portal is a modern SvelteKit application which manages sessions via HTTP cookies and uses built-in CSRF protection.

### Login Flow
- **URL**: `POST https://urja-ops.flockenergy.tech/login`
- **Content-Type**: `application/x-www-form-urlencoded`
- **Request Form Fields**:
  - `email`: User email (e.g. `operator@urja.local`)
  - `password`: User password (e.g. `urja-ops-2026`)

### CSRF Protection & Headers Bypass
SvelteKit forms checking prevents cross-site POST form submissions. To bypass the CSRF protection when calling this API programmatically, the request **MUST** contain the following headers:
- `Origin: https://urja-ops.flockenergy.tech`
- `Referer: https://urja-ops.flockenergy.tech/login`

### Established Session Token
Upon successful authentication, the server responds with a `303 See Other` redirect (or a JSON redirect descriptor `{"type":"redirect","status":303,"location":"/meters"}`) and sets the HTTP-Only cookie:
- `__Secure-better-auth.session_token`

This cookie must be stored and attached to all subsequent request headers as cookie data to maintain the session.

---

## 2. Discovered Endpoints (Internal Portal API)

We discovered the following internal endpoints exposed by the SvelteKit backend under the `/portal` prefix:

### 2.1 Meters Search/Listing
- **URL**: `GET /portal/meters/search?q={query}&page={page}`
- **Response Format**: JSON
- **Query Params**:
  - `q`: Search query string for meter ID, serial number, make, or DT code (optional).
  - `page`: Page number (default is `1`).
- **Behavior**: Page size is hardcoded on the server to `20` items. Setting different size parameters has no effect.
- **Example JSON Response**:
  ```json
  {
    "data": [
      {
        "meterId": "J100001",
        "serialNo": "GE84132",
        "make": "L&T",
        "phaseType": "single",
        "installStatus": "Installed",
        "dtCode": "DT-002"
      }
    ],
    "total": 403
  }
  ```

### 2.2 Distribution Transformers (DT) Listing
- **URL**: `GET /portal/dts?page={page}`
- **Response Format**: JSON
- **Example JSON Response**:
  ```json
  {
    "data": [
      {
        "code": "DT-002",
        "name": "Mansarovar DT 2",
        "feederCode": "F-002",
        "capacityKva": 63
      }
    ],
    "total": 40
  }
  ```

### 2.3 Meter Coordinates (Geo)
- **URL**: `GET /portal/meters/{meter_id}/geo`
- **Response Format**: JSON
- **Example JSON Response**:
  ```json
  {
    "data": {
      "latitude": "26.822136543835608",
      "longitude": "75.90718190602279"
    }
  }
  ```

### 2.4 Meter Energy Consumption
- **URL**: `GET /portal/meters/{meter_id}/energy`
- **Response Format**: JSON
- **Example JSON Response**:
  ```json
  {
    "data": [
      {
        "timestamp": "23/06/2026 23:30",
        "kwh": "42594.05",
        "kvah": "46001.58",
        "voltR": "231"
      }
    ]
  }
  ```

---

## 3. Cryptographic Signature Scheme (Export Endpoint)

The portal has a secure export endpoint `/portal/export` which returns the complete list of 403 meters along with all their resolved coordinates and hierarchy data in a single request. 

To prevent unauthorized access, this endpoint requires HMAC-SHA256 request signing:

### 3.1 Fetching the Signing Secret
The secret is fetched dynamically from:
- **URL**: `GET /portal/keys`
- **Response Format**: JSON containing `{"data": {"signingSecret": "..."}}`.

### 3.2 Constructing the Signature
1. **Timestamp**: Unix epoch timestamp in seconds as a string (e.g. `1784803298`).
2. **Path**: `/portal/export`
3. **Query Parameter**: `page=1`
4. **HTTP Method**: `GET`
5. **Message String**: The components are concatenated with newline characters `\n`:
   ```
   GET\n/portal/export\npage=1\n1784803298
   ```
6. **Signature Generation**: The Message String is signed using HMAC-SHA256 with the `signingSecret` as key, and formatted as a hex string:
   ```python
   import hmac, hashlib
   signature = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()
   ```

### 3.3 Executing the Request
The client must send the request to `GET /portal/export?page=1` with the following HTTP headers:
- `x-timestamp`: The epoch timestamp string used in signature.
- `x-signature`: The computed HMAC-SHA256 hex signature.

---

## 4. SvelteKit `devalue` Deserialization Format

When loading a page directly, SvelteKit requests page data in a JSON format under the `__data.json` extension (e.g., `/meters/{id}/__data.json`).
This payload is serialized using SvelteKit's `devalue` protocol to compress duplicate objects and string references.

### Payload Structure
A sample `__data.json` response:
```json
{
  "type": "data",
  "nodes": [
    null,
    { "type": "data", "data": [ ...user info... ] },
    {
      "type": "data",
      "data": [
        { "meterId": 1, "detail": 2, "hierarchy": 21 },
        "J100001",
        { "data": 3 },
        [ 4, 6, 9 ],
        { "parameterName": 5, "parameterValue": 1 },
        "Meter ID",
        ...
      ]
    }
  ]
}
```

### Reference Resolution Algorithm
1. The first element in the page node's `data` array is a dictionary mapping root-level keys (e.g., `meterId`, `detail`, `hierarchy`) to indices.
2. If a value is an integer `x` (where `0 <= x < len(data)`), it references the value at `data[x]`.
3. If `data[x]` is a dictionary or list, we recursively resolve its indices.
4. Strings, booleans, and nulls are represented directly or reference their index inside the flat array.
