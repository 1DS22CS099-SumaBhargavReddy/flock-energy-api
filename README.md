# Flock Energy - Urja Meter Ops REST API Wrapper

A clean, modern, and production-ready REST API proxy layer built around the legacy **Urja Meter Ops** portal (`https://urja-ops.flockenergy.tech`).

This service automates authentication, session cookies management, and request signing. It normalizes HTML-heavy or complex SvelteKit responses into structured JSON endpoints, and optimizes database retrieval through an intelligent hybrid in-memory caching system.

---

## 🌟 Key Features

1. **FastAPI & Uvicorn**: High-performance asynchronous API framework with automatic Swagger interactive documentation.
2. **Session Persistence & Auto-Login**: Automatically establishes and persists session cookies. Captures expiration (e.g. redirects or 401s) and automatically re-authenticates to maintain a stateless consumer experience.
3. **SvelteKit `devalue` Parser**: Incorporates a custom recursive parser to deserialize SvelteKit's indexed reference format from the portal's `__data.json` endpoints.
4. **HMAC-SHA256 Signed Queries**: Implements request signing for the portal's secure export API.
5. **Hybrid Cache System**:
   - Downloads all 403 meters (coordinates and hierarchy details) in a single signed request on startup.
   - Serves listing, detail, and hierarchy endpoints in **<5ms** directly from memory.
   - Refreshes cache periodically (30 min) in the background.
   - Allows clients to bypass the cache via the `live=True` query parameter.
   - Always fetches consumption details live for fresh metrics.

---

## 🚀 Quick Start

### 1. Prerequisites
- Python 3.10 or higher.
- Git.

### 2. Setup & Installation
```bash
# Clone/Open the directory
cd flock-energy-api

# Create a virtual environment
python -m venv .venv

# Activate the virtual environment
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Running the Server
```bash
uvicorn app.main:app --reload --port 8000
```

Once started, the API serves interactive swagger documentation at:
👉 **[http://localhost:8000/docs](http://localhost:8000/docs)**

---

## ⚙️ Configuration & Environment Variables

You can configure the portal credentials and caching behavior using environment variables:

| Variable | Default Value | Description |
|---|---|---|
| `URJA_BASE_URL` | `https://urja-ops.flockenergy.tech` | Base URL of the legacy portal |
| `URJA_USERNAME` | `operator@urja.local` | Default operator username |
| `URJA_PASSWORD` | `urja-ops-2026` | Default operator password |
| `CACHE_TTL_SECONDS` | `1800` | In-memory cache duration (30 mins) |

---

## 📋 API Endpoints

### 1. Authenticate custom credentials
`POST /api/v1/auth/login`
- **Request Body**:
  ```json
  {
    "email": "operator@urja.local",
    "password": "urja-ops-2026"
  }
  ```
- **Response**:
  ```json
  {
    "status": "success",
    "message": "Authenticated successfully"
  }
  ```
- **Curl Example**:
  ```bash
  curl -X POST "http://localhost:8000/api/v1/auth/login" \
       -H "Content-Type: application/json" \
       -d '{"email": "operator@urja.local", "password": "urja-ops-2026"}'
  ```

### 2. Get Smart Meters List
`GET /api/v1/meters`
- **Parameters**:
  - `q` (optional): Filter by ID, serial, make, or DT code.
  - `page` (optional, default `1`): Page number.
  - `page_size` (optional, default `20`): Page size.
  - `live` (optional, default `false`): If `true`, bypass cache and fetch directly from legacy portal.
- **Response**:
  ```json
  {
    "meters": [
      {
        "meter_id": "J100001",
        "serial_number": "GE84132",
        "make": "L&T",
        "phase_type": "single",
        "status": "Installed",
        "dt_code": "DT-002"
      }
    ],
    "total": 403,
    "page": 1,
    "page_size": 20
  }
  ```
- **Curl Example**:
  ```bash
  curl "http://localhost:8000/api/v1/meters?q=J100001&page=1&page_size=20"
  ```

### 3. Get Meter Details
`GET /api/v1/meters/{meter_id}`
- **Parameters**:
  - `live` (optional, default `false`): If `true`, query legacy details live.
- **Response**:
  ```json
  {
    "meter_id": "J100001",
    "serial_number": "GE84132",
    "make": "L&T",
    "phase_type": "single",
    "status": "Installed",
    "installation_type": "CT Operated",
    "location": {
      "latitude": 26.822136543835608,
      "longitude": 75.90718190602279
    },
    "hierarchy": {
      "zone": "Jaipur Zone 2 (Z-02)",
      "circle": "Circle 2 (C-02)",
      "division": "Division 2 (D-02)",
      "subdivision": "Subdivision 2 (SD-02)",
      "substation": "Substation 2 (SS-02)",
      "feeder": "Feeder 2 (F-002)",
      "dt": "Mansarovar DT 2 (DT-002)"
    }
  }
  ```
- **Curl Example**:
  ```bash
  curl "http://localhost:8000/api/v1/meters/J100001"
  ```

### 4. Get Consumption History
`GET /api/v1/meters/{meter_id}/consumption`
- **Response**:
  ```json
  [
    {
      "timestamp": "23/06/2026 23:30",
      "kwh": 42594.05,
      "kvah": 46001.58,
      "voltage_r": 231
    }
  ]
  ```
- **Curl Example**:
  ```bash
  curl "http://localhost:8000/api/v1/meters/J100001/consumption"
  ```

### 5. Get Network Hierarchy Tree
`GET /api/v1/hierarchy`
- **Parameters**:
  - `live` (optional, default `false`): Force cache refresh before constructing the tree.
- **Response**:
  ```json
  [
    {
      "code": "Z-02",
      "name": "Jaipur Zone 2",
      "circles": [
        {
          "code": "C-02",
          "name": "Circle 2",
          "divisions": [
            {
              "code": "D-02",
              "name": "Division 2",
              "subdivisions": [
                {
                  "code": "SD-02",
                  "name": "Subdivision 2",
                  "substations": [
                    {
                      "code": "SS-02",
                      "name": "Substation 2",
                      "feeders": [
                        {
                          "code": "F-002",
                          "name": "Feeder 2",
                          "dts": [
                            {
                              "code": "DT-002",
                              "name": "Mansarovar DT 2",
                              "capacity_kva": 63,
                              "meters": [
                                {
                                  "meter_id": "J100001",
                                  "serial_number": "GE84132",
                                  "make": "L&T",
                                  "phase_type": "single",
                                  "status": "Installed"
                                }
                              ]
                            }
                          ]
                        }
                      ]
                    }
                  ]
                }
              ]
            }
          ]
        }
      ]
    }
  ]
  ```
- **Curl Example**:
  ```bash
  curl "http://localhost:8000/api/v1/hierarchy"
  ```
