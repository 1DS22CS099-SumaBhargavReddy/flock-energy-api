import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_login_endpoint():
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "operator@urja.local", "password": "urja-ops-2026"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"

def test_get_meters():
    response = client.get("/api/v1/meters?page=1&page_size=10")
    assert response.status_code == 200
    data = response.json()
    assert "meters" in data
    assert len(data["meters"]) == 10
    assert data["total"] == 403

def test_get_meter_detail():
    response = client.get("/api/v1/meters/J100001")
    assert response.status_code == 200
    data = response.json()
    assert data["meter_id"] == "J100001"
    assert "serial_number" in data
    assert "hierarchy" in data
    assert "location" in data

def test_get_meter_consumption():
    response = client.get("/api/v1/meters/J100001/consumption")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    if len(data) > 0:
        assert "timestamp" in data[0]

def test_get_hierarchy():
    response = client.get("/api/v1/hierarchy")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) > 0
    assert "code" in data[0]
    assert "circles" in data[0]
