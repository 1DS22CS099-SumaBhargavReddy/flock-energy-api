from pydantic import BaseModel
from typing import List, Optional

class LoginPayload(BaseModel):
    email: str
    password: str

class LoginResponse(BaseModel):
    status: str
    message: str

class MeterItem(BaseModel):
    meter_id: str
    serial_number: str
    make: str
    phase_type: str
    status: str
    dt_code: str

class MeterListResponse(BaseModel):
    meters: List[MeterItem]
    total: int
    page: int
    page_size: int

class LocationDetails(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None

class HierarchyDetails(BaseModel):
    zone: Optional[str] = None
    circle: Optional[str] = None
    division: Optional[str] = None
    subdivision: Optional[str] = None
    substation: Optional[str] = None
    feeder: Optional[str] = None
    dt: Optional[str] = None

class MeterDetailResponse(BaseModel):
    meter_id: str
    serial_number: str
    make: str
    phase_type: str
    status: str
    installation_type: Optional[str] = None
    location: LocationDetails
    hierarchy: HierarchyDetails

class ConsumptionRecord(BaseModel):
    timestamp: str
    kwh: Optional[float] = None
    kvah: Optional[float] = None
    voltage_r: Optional[int] = None

class HierarchyMetersNode(BaseModel):
    meter_id: str
    serial_number: str
    make: str
    phase_type: str
    status: str

class DTNode(BaseModel):
    code: str
    name: str
    capacity_kva: Optional[int] = None
    meters: List[HierarchyMetersNode] = []

class FeederNode(BaseModel):
    code: str
    name: str
    dts: List[DTNode] = []

class SubstationNode(BaseModel):
    code: str
    name: str
    feeders: List[FeederNode] = []

class SubdivisionNode(BaseModel):
    code: str
    name: str
    substations: List[SubstationNode] = []

class DivisionNode(BaseModel):
    code: str
    name: str
    subdivisions: List[SubdivisionNode] = []

class CircleNode(BaseModel):
    code: str
    name: str
    divisions: List[DivisionNode] = []

class ZoneNode(BaseModel):
    code: str
    name: str
    circles: List[CircleNode] = []
