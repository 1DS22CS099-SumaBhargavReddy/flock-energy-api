import time
import logging
from contextlib import asynccontextmanager
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Query, BackgroundTasks, Depends
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware

from app.client import UrjaPortalClient
from app.config import settings
from app.models import (
    LoginPayload,
    LoginResponse,
    MeterItem,
    MeterListResponse,
    LocationDetails,
    HierarchyDetails,
    MeterDetailResponse,
    ConsumptionRecord,
    ZoneNode,
    CircleNode,
    DivisionNode,
    SubdivisionNode,
    SubstationNode,
    FeederNode,
    DTNode,
    HierarchyMetersNode
)

# Setup logging
logger = logging.getLogger("urja_api")
logging.basicConfig(level=logging.INFO)

# Instantiate the legacy portal client
portal_client = UrjaPortalClient()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Pre-populates the cache asynchronously when the API starts.
    """
    try:
        portal_client.login()
        populate_cache(force=True)
    except Exception as e:
        logger.error(f"Startup cache population failed: {e}")
    yield

app = FastAPI(
    title="Flock Energy - Urja Meter Ops API",
    version="1.0.0",
    description="Clean, modern, and production-ready REST API proxy layer over the legacy Urja smart meter portal.",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

# Enable CORS for convenience
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Instantiate the legacy portal client
portal_client = UrjaPortalClient()

# In-memory cache variables
CACHE_METERS: List[dict] = []
CACHE_HIERARCHY: List[ZoneNode] = []
CACHE_TIMESTAMP: float = 0.0
CACHE_LOADING: bool = False

def build_hierarchy_tree(meters_data: list) -> List[ZoneNode]:
    """
    Constructs a nested network hierarchy tree from flat meter export data.
    """
    tree = {}
    for meter in meters_data:
        h = meter.get("hierarchy", {})
        zone = h.get("zone", {})
        circle = h.get("circle", {})
        division = h.get("division", {})
        subdiv = h.get("subdivision", {})
        substation = h.get("substation", {})
        feeder = h.get("feeder", {})
        dt = h.get("dt", {})
        
        z_code = zone.get("code", "UNKNOWN_ZONE")
        z_name = zone.get("name", "Unknown Zone")
        
        c_code = circle.get("code", "UNKNOWN_CIRCLE")
        c_name = circle.get("name", "Unknown Circle")
        
        d_code = division.get("code", "UNKNOWN_DIVISION")
        d_name = division.get("name", "Unknown Division")
        
        sd_code = subdiv.get("code", "UNKNOWN_SUBDIVISION")
        sd_name = subdiv.get("name", "Unknown Subdivision")
        
        ss_code = substation.get("code", "UNKNOWN_SUBSTATION")
        ss_name = substation.get("name", "Unknown Substation")
        
        f_code = feeder.get("code", "UNKNOWN_FEEDER")
        f_name = feeder.get("name", "Unknown Feeder")
        
        dt_code = dt.get("code", meter.get("dtCode", "UNKNOWN_DT"))
        dt_name = dt.get("name", f"DT {dt_code}")
        
        capacity = meter.get("capacityKva") or dt.get("capacityKva") or dt.get("capacity")
        if capacity is not None:
            capacity = int(capacity)
            
        if z_code not in tree:
            tree[z_code] = {"name": z_name, "circles": {}}
            
        z = tree[z_code]
        if c_code not in z["circles"]:
            z["circles"][c_code] = {"name": c_name, "divisions": {}}
            
        c = z["circles"][c_code]
        if d_code not in c["divisions"]:
            c["divisions"][d_code] = {"name": d_name, "subdivisions": {}}
            
        div = c["divisions"][d_code]
        if sd_code not in div["subdivisions"]:
            div["subdivisions"][sd_code] = {"name": sd_name, "substations": {}}
            
        sd = div["subdivisions"][sd_code]
        if ss_code not in sd["substations"]:
            sd["substations"][ss_code] = {"name": ss_name, "feeders": {}}
            
        ss = sd["substations"][ss_code]
        if f_code not in ss["feeders"]:
            ss["feeders"][f_code] = {"name": f_name, "dts": {}}
            
        feed = ss["feeders"][f_code]
        if dt_code not in feed["dts"]:
            feed["dts"][dt_code] = {
                "name": dt_name,
                "capacity_kva": capacity,
                "meters": []
            }
            
        dt_node = feed["dts"][dt_code]
        dt_node["meters"].append({
            "meter_id": meter["meterId"],
            "serial_number": meter.get("serialNo", ""),
            "make": meter.get("make", ""),
            "phase_type": meter.get("phaseType", ""),
            "status": meter.get("installStatus", "")
        })
        
    res_zones = []
    for z_code, z_val in sorted(tree.items()):
        res_circles = []
        for c_code, c_val in sorted(z_val["circles"].items()):
            res_divisions = []
            for d_code, d_val in sorted(c_val["divisions"].items()):
                res_subdivs = []
                for sd_code, sd_val in sorted(d_val["subdivisions"].items()):
                    res_substations = []
                    for ss_code, ss_val in sorted(sd_val["substations"].items()):
                        res_feeders = []
                        for f_code, f_val in sorted(ss_val["feeders"].items()):
                            res_dts = []
                            for dt_code, dt_val in sorted(f_val["dts"].items()):
                                meters_list = [
                                    HierarchyMetersNode(**m)
                                    for m in sorted(dt_val["meters"], key=lambda x: x["meter_id"])
                                ]
                                res_dts.append(DTNode(
                                    code=dt_code,
                                    name=dt_val["name"],
                                    capacity_kva=dt_val["capacity_kva"],
                                    meters=meters_list
                                ))
                            res_feeders.append(FeederNode(
                                code=f_code,
                                name=f_val["name"],
                                dts=res_dts
                            ))
                        res_substations.append(SubstationNode(
                            code=ss_code,
                            name=ss_val["name"],
                            feeders=res_feeders
                        ))
                    res_subdivs.append(SubdivisionNode(
                        code=sd_code,
                        name=sd_val["name"],
                        substations=res_substations
                    ))
                res_divisions.append(DivisionNode(
                    code=d_code,
                    name=d_val["name"],
                    subdivisions=res_subdivs
                ))
            res_circles.append(CircleNode(
                code=c_code,
                name=c_val["name"],
                divisions=res_divisions
            ))
        res_zones.append(ZoneNode(
            code=z_code,
            name=z_val["name"],
            circles=res_circles
        ))
        
    return res_zones

def populate_cache(force: bool = False):
    """
    Populates or refreshes the local in-memory cache of meters and hierarchy.
    """
    global CACHE_METERS, CACHE_HIERARCHY, CACHE_TIMESTAMP, CACHE_LOADING
    
    if CACHE_LOADING:
        return
        
    now = time.time()
    if not force and CACHE_METERS and (now - CACHE_TIMESTAMP < settings.CACHE_TTL_SECONDS):
        return
        
    CACHE_LOADING = True
    try:
        logger.info("Refreshing Urja API cache via signed portal export...")
        meters_data = portal_client.get_all_meters_export()
        
        CACHE_METERS = meters_data
        CACHE_HIERARCHY = build_hierarchy_tree(meters_data)
        CACHE_TIMESTAMP = now
        logger.info(f"Cache refreshed successfully. Loaded {len(CACHE_METERS)} meters.")
    except Exception as e:
        logger.error(f"Error populating cache: {e}")
        # If cache was previously populated, keep using it (stale fallback)
        if CACHE_METERS:
            logger.warning("Using stale cache as fallback.")
        else:
            logger.error("No cache fallback available.")
    finally:
        CACHE_LOADING = False


@app.get("/", include_in_schema=False)
def root_redirect():
    """
    Redirect root URL to interactive API documentation.
    """
    return RedirectResponse(url="/docs")

@app.post("/api/v1/auth/login", response_model=LoginResponse, tags=["Authentication"])
def api_login(payload: LoginPayload):
    """
    Authenticates custom credentials against the legacy portal.
    Updates the shared client session.
    """
    success = portal_client.login(payload.email, payload.password)
    if success:
        # Force a cache refresh for the new user's session
        populate_cache(force=True)
        return LoginResponse(status="success", message="Authenticated successfully")
    raise HTTPException(status_code=401, detail="Authentication failed against legacy portal")

@app.get("/api/v1/meters", response_model=MeterListResponse, tags=["Meters"])
def get_meters(
    q: Optional[str] = Query(None, description="Search keyword for meter ID, serial number, make, or DT code"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Number of items per page"),
    live: bool = Query(False, description="If True, bypasses cache and queries legacy portal search live (slower)"),
    background_tasks: BackgroundTasks = BackgroundTasks()
):
    """
    Retrieves the list of meters. Supports local cache filtering (fast) and live legacy query (slower).
    """
    if live:
        try:
            logger.info("Executing live search query to legacy portal...")
            live_data = portal_client.get_meters_list_live(q or "", page)
            raw_meters = live_data.get("data", [])
            total = live_data.get("total", len(raw_meters))
            
            # Map camelCase to snake_case
            meters = [
                MeterItem(
                    meter_id=m.get("meterId", ""),
                    serial_number=m.get("serialNo", ""),
                    make=m.get("make", ""),
                    phase_type=m.get("phaseType", ""),
                    status=m.get("installStatus", ""),
                    dt_code=m.get("dtCode", "")
                )
                for m in raw_meters
            ]
            return MeterListResponse(meters=meters, total=total, page=page, page_size=20)
        except Exception as e:
            logger.error(f"Live meters search failed: {e}. Falling back to cache.")
            
    # Default cached search and pagination (blazing fast)
    background_tasks.add_task(populate_cache) # Refresh in background if expired
    populate_cache() # Ensure cache has at least some data
    
    if not CACHE_METERS:
        raise HTTPException(status_code=503, detail="Service unavailable. Cache is empty and legacy portal is unreachable.")
        
    filtered = CACHE_METERS
    if q:
        q_lower = q.lower()
        filtered = [
            m for m in CACHE_METERS
            if q_lower in m.get("meterId", "").lower()
            or q_lower in m.get("serialNo", "").lower()
            or q_lower in m.get("make", "").lower()
            or q_lower in m.get("dtCode", "").lower()
        ]
        
    total = len(filtered)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = filtered[start:end]
    
    meters = [
        MeterItem(
            meter_id=m.get("meterId", ""),
            serial_number=m.get("serialNo", ""),
            make=m.get("make", ""),
            phase_type=m.get("phaseType", ""),
            status=m.get("installStatus", ""),
            dt_code=m.get("dtCode", "")
        )
        for m in page_items
    ]
    
    return MeterListResponse(meters=meters, total=total, page=page, page_size=page_size)

@app.get("/api/v1/meters/{meter_id}", response_model=MeterDetailResponse, tags=["Meters"])
def get_meter_details(
    meter_id: str,
    live: bool = Query(False, description="If True, bypasses cache and queries legacy portal live"),
    background_tasks: BackgroundTasks = BackgroundTasks()
):
    """
    Gets specific meter details including nameplate, location coordinates, and hierarchy.
    """
    if not live:
        # Check cache first
        background_tasks.add_task(populate_cache)
        populate_cache()
        
        cached_meter = next((m for m in CACHE_METERS if m.get("meterId") == meter_id), None)
        if cached_meter:
            # Map cached export structure to response
            geo = cached_meter.get("geo", {})
            h = cached_meter.get("hierarchy", {})
            
            return MeterDetailResponse(
                meter_id=cached_meter["meterId"],
                serial_number=cached_meter.get("serialNo", ""),
                make=cached_meter.get("make", ""),
                phase_type=cached_meter.get("phaseType", ""),
                status=cached_meter.get("installStatus", ""),
                installation_type=cached_meter.get("installType"),
                location=LocationDetails(
                    latitude=float(geo.get("lat")) if geo.get("lat") is not None else None,
                    longitude=float(geo.get("lng")) if geo.get("lng") is not None else None
                ),
                hierarchy=HierarchyDetails(
                    zone=h.get("zone", {}).get("name"),
                    circle=h.get("circle", {}).get("name"),
                    division=h.get("division", {}).get("name"),
                    subdivision=h.get("subdivision", {}).get("name"),
                    substation=h.get("substation", {}).get("name"),
                    feeder=h.get("feeder", {}).get("name"),
                    dt=h.get("dt", {}).get("name")
                )
            )

    # Bypassed cache or cache miss: query live portal
    try:
        logger.info(f"Querying live details for meter: {meter_id}")
        raw_details = portal_client.get_meter_details_live(meter_id)
        raw_geo = portal_client.get_meter_geo_live(meter_id)
        
        # Extract fields from parsed detail format
        details_list = raw_details.get("detail", {}).get("data", [])
        
        serial_number = ""
        make = ""
        phase_type = ""
        status = ""
        installation_type = None
        
        for param in details_list:
            name = param.get("parameterName")
            val = param.get("parameterValue")
            if name == "Serial No":
                serial_number = val
            elif name == "Make":
                make = val
            elif name == "Phase Type":
                phase_type = val
            elif name == "Installation Status":
                status = val
            elif name == "Installation Type":
                installation_type = val

        h = raw_details.get("hierarchy", {})
        
        return MeterDetailResponse(
            meter_id=meter_id,
            serial_number=serial_number,
            make=make,
            phase_type=phase_type,
            status=status,
            installation_type=installation_type,
            location=LocationDetails(
                latitude=float(raw_geo.get("latitude")) if raw_geo.get("latitude") is not None else None,
                longitude=float(raw_geo.get("longitude")) if raw_geo.get("longitude") is not None else None
            ),
            hierarchy=HierarchyDetails(
                zone=h.get("Zone"),
                circle=h.get("Circle"),
                division=h.get("Division"),
                subdivision=h.get("Subdivision"),
                substation=h.get("Sub Station"),
                feeder=h.get("Feeder"),
                dt=h.get("DT")
            )
        )
    except Exception as e:
        logger.error(f"Error fetching live details for meter {meter_id}: {e}")
        raise HTTPException(status_code=404, detail=f"Meter {meter_id} details not found on legacy portal")

@app.get("/api/v1/meters/{meter_id}/consumption", response_model=List[ConsumptionRecord], tags=["Meters"])
def get_meter_consumption(meter_id: str):
    """
    Retrieves the raw energy consumption history (kW, kVA, Volts) for a specific meter.
    This endpoint is always query-live for fresh stats.
    """
    try:
        raw_energy = portal_client.get_meter_energy_live(meter_id)
        records = []
        for record in raw_energy:
            kwh_val = record.get("kwh")
            kvah_val = record.get("kvah")
            volt_val = record.get("voltR")
            
            records.append(
                ConsumptionRecord(
                    timestamp=record.get("timestamp", ""),
                    kwh=float(kwh_val) if kwh_val is not None and str(kwh_val).strip() else None,
                    kvah=float(kvah_val) if kvah_val is not None and str(kvah_val).strip() else None,
                    voltage_r=int(volt_val) if volt_val is not None and str(volt_val).strip() else None
                )
            )
        return records
    except Exception as e:
        logger.error(f"Error fetching consumption for meter {meter_id}: {e}")
        raise HTTPException(status_code=404, detail=f"Consumption history not found for meter {meter_id}")

@app.get("/api/v1/hierarchy", response_model=List[ZoneNode], tags=["Hierarchy"])
def get_hierarchy(
    live: bool = Query(False, description="If True, forces cache reload first before constructing tree"),
    background_tasks: BackgroundTasks = BackgroundTasks()
):
    """
    Retrieves the organized power network tree: Zone -> Circle -> Division -> Subdivision -> Substation -> Feeder -> DT -> Meters.
    """
    if live:
        populate_cache(force=True)
    else:
        background_tasks.add_task(populate_cache)
        populate_cache()
        
    if not CACHE_HIERARCHY:
        raise HTTPException(status_code=503, detail="Service unavailable. Cache is empty and legacy portal is unreachable.")
        
    return CACHE_HIERARCHY
