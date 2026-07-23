import httpx
import hmac
import hashlib
import time
import json
import logging
from typing import List, Dict, Any, Optional
from app.config import settings

logger = logging.getLogger("urja_client")
logging.basicConfig(level=logging.INFO)

def parse_sveltekit_devalue(payload: str) -> Optional[Dict[str, Any]]:
    """
    Parses SvelteKit's serialized devalue JSON format returned by __data.json endpoints.
    Resolves indexed string and object references into a clean python dictionary.
    """
    try:
        parsed = json.loads(payload)
        nodes = parsed.get("nodes", [])
        page_node = None
        
        # Look for the data node containing 'hierarchy' or 'detail'
        for node in nodes:
            if node and node.get("type") == "data" and "data" in node:
                data_list = node["data"]
                if len(data_list) > 0 and isinstance(data_list[0], dict) and ("hierarchy" in data_list[0] or "detail" in data_list[0]):
                    page_node = node
                    break
        
        if not page_node:
            # Fallback to index 2 (typical page data node in SvelteKit)
            if len(nodes) > 2 and nodes[2] and "data" in nodes[2]:
                page_node = nodes[2]
            else:
                return None
                
        data_list = page_node["data"]
        if not data_list or not isinstance(data_list, list):
            return None
            
        root_map = data_list[0]
        if not isinstance(root_map, dict):
            return None
        
        resolved_refs = {}

        def resolve(val: Any) -> Any:
            if isinstance(val, int):
                # Avoid infinite recursion by caching resolved refs
                if val in resolved_refs:
                    return resolved_refs[val]
                
                if 0 <= val < len(data_list):
                    ref = data_list[val]
                    # Put temporary placeholder to prevent infinite loops
                    resolved_refs[val] = f"<resolving {val}>"
                    
                    if isinstance(ref, dict):
                        res = {k: resolve(v) for k, v in ref.items()}
                        resolved_refs[val] = res
                        return res
                    elif isinstance(ref, list):
                        res = [resolve(item) for item in ref]
                        resolved_refs[val] = res
                        return res
                    else:
                        resolved_refs[val] = ref
                        return ref
                return val
            elif isinstance(val, dict):
                return {k: resolve(v) for k, v in val.items()}
            elif isinstance(val, list):
                return [resolve(item) for item in val]
            else:
                return val
                
        result = {}
        for key, val_idx in root_map.items():
            result[key] = resolve(val_idx)
            
        return result
    except Exception as e:
        logger.error(f"Error parsing SvelteKit devalue payload: {e}")
        return None


class UrjaPortalClient:
    def __init__(self, base_url: str = settings.URJA_BASE_URL):
        self.base_url = base_url.rstrip("/")
        # Persistent httpx Client to store session cookies
        self.client = httpx.Client(
            follow_redirects=True, 
            timeout=30.0,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
        )
        self.is_logged_in = False

    def login(self, email: str = settings.URJA_USERNAME, password: str = settings.URJA_PASSWORD) -> bool:
        """
        Performs authentication against the legacy Urja Portal.
        Stores session cookies in the persistent HTTP client.
        """
        login_url = f"{self.base_url}/login"
        payload = {
            "email": email,
            "password": password
        }
        headers = {
            "Origin": self.base_url,
            "Referer": login_url,
        }
        
        try:
            logger.info(f"Attempting login to legacy portal for user: {email}")
            # Reset client cookies before trying login
            self.client.cookies.clear()
            
            response = self.client.post(login_url, data=payload, headers=headers)
            
            # SvelteKit standard auth might redirect to /meters (response JSON contains redirect info)
            if response.status_code == 200:
                body = response.text
                if "redirect" in body and "/meters" in body:
                    self.is_logged_in = True
                    logger.info("Successfully authenticated with legacy portal.")
                    return True
            
            # Check if session cookie __Secure-better-auth.session_token exists
            if "__Secure-better-auth.session_token" in self.client.cookies:
                self.is_logged_in = True
                logger.info("Successfully authenticated (found session cookie).")
                return True
                
            logger.error(f"Login failed: status={response.status_code}, response={response.text}")
            self.is_logged_in = False
            return False
        except Exception as e:
            logger.error(f"Exception during login: {e}")
            self.is_logged_in = False
            return False

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        """
        Helper method that wraps HTTP calls with automatic session re-authentication.
        If the session expires or is invalid, it re-logs in and retries once.
        """
        url = f"{self.base_url}/{path.lstrip('/')}"
        
        # Inject standard Origin/Referer headers to satisfy SvelteKit CSRF checks
        headers = kwargs.get("headers", {})
        if "Origin" not in headers:
            headers["Origin"] = self.base_url
        if "Referer" not in headers:
            headers["Referer"] = f"{self.base_url}/"
        kwargs["headers"] = headers

        # Auto-login if we haven't logged in yet
        if not self.is_logged_in:
            success = self.login()
            if not success:
                raise Exception("Failed to establish session with legacy portal.")

        try:
            response = self.client.request(method, url, **kwargs)
            
            # Check if we were redirected to /login, which indicates an expired session
            is_redirected_to_login = (
                response.history and 
                any("/login" in str(r.url) for r in response.history)
            ) or "/login" in str(response.url)
            
            # Or if it's a 401 Unauthorized or SvelteKit session error
            is_session_expired = (
                response.status_code == 401 or 
                is_redirected_to_login or 
                (response.status_code == 200 and "type\":\"redirect\"" in response.text and "/login" in response.text)
            )

            if is_session_expired:
                logger.info("Session expired or unauthorized. Re-authenticating...")
                success = self.login()
                if not success:
                    raise Exception("Failed to re-authenticate with legacy portal.")
                
                # Retry the request with the new session cookies
                logger.info("Retrying request with new session cookies...")
                response = self.client.request(method, url, **kwargs)
                
            return response
        except Exception as e:
            logger.error(f"Error during client request to {url}: {e}")
            raise

    def get_signing_secret(self) -> str:
        """
        Fetches the signing secret used for HMAC-SHA256 authentication of export endpoints.
        """
        response = self._request("GET", "/portal/keys")
        if response.status_code == 200:
            return response.json()["data"]["signingSecret"]
        raise Exception(f"Failed to fetch signing secret: status={response.status_code}")

    def get_meters_list_live(self, q: str = "", page: int = 1) -> Dict[str, Any]:
        """
        Queries the live portal meters search endpoint.
        """
        path = f"/portal/meters/search?q={q}&page={page}"
        response = self._request("GET", path)
        if response.status_code == 200:
            return response.json()
        raise Exception(f"Failed to fetch meters list from legacy portal: status={response.status_code}")

    def get_meter_details_live(self, meter_id: str) -> Dict[str, Any]:
        """
        Fetches nameplate and location path (hierarchy) details from the __data.json endpoint.
        """
        path = f"/meters/{meter_id}/__data.json"
        response = self._request("GET", path)
        if response.status_code == 200:
            parsed = parse_sveltekit_devalue(response.text)
            if parsed:
                return parsed
            raise Exception("Failed to parse SvelteKit devalue data from detail page.")
        raise Exception(f"Failed to fetch meter details from legacy portal: status={response.status_code}")

    def get_meter_geo_live(self, meter_id: str) -> Dict[str, Any]:
        """
        Queries the coordinates of a meter.
        """
        path = f"/portal/meters/{meter_id}/geo"
        response = self._request("GET", path)
        if response.status_code == 200:
            return response.json().get("data", {})
        raise Exception(f"Failed to fetch meter geo coordinates: status={response.status_code}")

    def get_meter_energy_live(self, meter_id: str) -> List[Dict[str, Any]]:
        """
        Retrieves the raw consumption history of a meter.
        """
        path = f"/portal/meters/{meter_id}/energy"
        response = self._request("GET", path)
        if response.status_code == 200:
            return response.json().get("data", [])
        raise Exception(f"Failed to fetch meter energy consumption: status={response.status_code}")

    def get_all_meters_export(self) -> List[Dict[str, Any]]:
        """
        Fetches the complete database of meters with hierarchy and geo information using the signed export endpoint.
        """
        secret = self.get_signing_secret()
        method = "GET"
        path = "/portal/export"
        query = "page=1"
        timestamp = str(int(time.time()))
        
        # Message format: f"{method}\n{path}\n{query}\n{timestamp}"
        message = f"{method}\n{path}\n{query}\n{timestamp}"
        signature = hmac.new(
            secret.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        
        headers = {
            "x-timestamp": timestamp,
            "x-signature": signature
        }
        
        response = self._request("GET", f"{path}?{query}", headers=headers)
        if response.status_code == 200:
            return response.json().get("data", [])
        raise Exception(f"Failed to fetch meters export: status={response.status_code}")
