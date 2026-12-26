import json
import urllib.parse
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

import requests
import urllib3

from src import config
from src.hosts.schemas import HostConnection, HostType
from src.logger import logger
from src.middleware.bounded import BoundedAdapter

_VERIFY_SSL: bool = bool(getattr(config, "X_UI_VERIFY_SSL", False))
if not _VERIFY_SSL:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_RESERVED_DOT_EMAILS = frozenset({".", ".."})
_BEARER_USERNAME_MARKERS = frozenset({"bearer", "api_token"})


def uses_token(username: Optional[str]) -> bool:
    """True when the password of this host is an API token."""
    return (username or "").strip().lower() in _BEARER_USERNAME_MARKERS


# By kind of refusal. An endpoint returns these texts, so they never quote x-ui.
SIGN_IN_MESSAGES = {
    "plain_http": "Port {port} expects HTTPS. Turn HTTPS on.",
    "path": "x-ui did not answer at this path. "
    "Check the panel path; it ends with /panel/api.",
    "credentials": "x-ui refused the username or password. "
    "After several wrong tries it also blocks correct ones for a while.",
    "two_factor": "This x-ui asks for a two-factor code. Use an API token instead.",
    "token": "x-ui refused the API token.",
    "no_password": "This host has no password. Enter it first.",
    "unavailable": "x-ui stopped answering during sign-in.",
    "redirect": "The panel redirects to another address. "
    "Enter the final address, port and HTTPS setting here.",
}

# A POST stays a POST and keeps its body; after the others it becomes a GET
KEEPING_REDIRECTS = {307, 308}


class XUIAuthenticationError(RuntimeError):
    """Raised when authenticating or verifying a 3x-ui host fails.

    `kind` is a key of SIGN_IN_MESSAGES."""

    def __init__(self, message: str, kind: str):
        super().__init__(message)
        self.kind = kind


class _PanelSession(requests.Session):
    """Follows a redirect only on the same server: the password goes with it."""

    def get_redirect_target(self, resp: requests.Response) -> Optional[str]:
        try:
            target = super().get_redirect_target(resp)
            if not target or self._origin(resp.url) == self._origin(
                urllib.parse.urljoin(resp.url, target)
            ):
                return target
        except ValueError:
            pass  # an address that cannot be read
        raise XUIAuthenticationError(SIGN_IN_MESSAGES["redirect"], "redirect")

    @staticmethod
    def _origin(url: str) -> Tuple[str, Optional[str], Optional[int]]:
        parts = urllib.parse.urlsplit(url)
        default = {"http": 80, "https": 443}.get(parts.scheme)
        return parts.scheme, parts.hostname, parts.port or default


class XUI:
    def __init__(
        self,
        host: HostConnection,
        api_token: Optional[str] = None,
        timeout: Optional[float] = None,
        sign_in_timeout: Optional[float] = None,
    ):
        if host.type is HostType.x_ui_sanaei:
            self.api = MHSANAEI(
                host=host,
                api_token=api_token,
                timeout=timeout,
                sign_in_timeout=sign_in_timeout,
            )
        elif host.type is HostType.x_ui_kafka:
            self.api = FRANZKAFKAYU(host=host)
        else:
            raise ValueError(f"Unsupported host type: {host.type}")

    def close(self) -> None:
        close_fn = getattr(self.api, "close", None)
        if callable(close_fn):
            close_fn()

    def __enter__(self) -> "XUI":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


class MHSANAEI:
    def __init__(
        self,
        host: HostConnection,
        api_token: Optional[str] = None,
        timeout: Optional[float] = None,
        sign_in_timeout: Optional[float] = None,
    ):
        logger.debug("Init Sanaei 3X-UI client")
        self._host: HostConnection = host
        self._verify_ssl: bool = _VERIFY_SSL
        request_timeout = config.X_UI_REQUEST_TIMEOUT if timeout is None else timeout
        self._timeout: float = sign_in_timeout or request_timeout
        self._session = _PanelSession()
        self._session.verify = self._verify_ssl
        self._bounded = timeout is not None
        self.redirects: List[int] = []  # status codes, only for the bounded client
        if self._bounded:
            self._session.max_redirects = 3
            for scheme in ("http://", "https://"):
                self._session.mount(scheme, BoundedAdapter())

        try:
            self._base_api_url = self._generate_base_url(
                api_path=host.api_path, ssl=self._host.master
            )
            self._base_panel_url = self._extract_panel_base_url(self._base_api_url)

            self._api_token = self._resolve_api_token(api_token)
            self._csrf_token: Optional[str] = None

            if self._api_token:
                self._verify_token_auth()
            else:
                self._get_login_cookie()
                self._csrf_token = self._fetch_csrf_token()
            self._login_cookies = self._session.cookies
            self._timeout = request_timeout
        except Exception:
            self._session.close()
            raise

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> "MHSANAEI":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _generate_base_url(self, ssl: bool = False, api_path: str = "") -> str:
        normalized_path = (api_path or "").strip().rstrip("/")
        if normalized_path and not normalized_path.startswith("/"):
            normalized_path = "/" + normalized_path

        base_url = "%s://%s:%s%s" % (
            "https" if ssl else "http",
            self._host.address,
            self._host.port,
            normalized_path,
        )
        return base_url

    @staticmethod
    def _extract_panel_base_url(base_api_url: str) -> str:
        cleaned = base_api_url.rstrip("/")
        if cleaned.endswith("/panel/api"):
            return cleaned[: -len("/panel/api")].rstrip("/")
        return cleaned.replace("/panel/api", "", 1).rstrip("/")

    def _resolve_api_token(self, explicit_token: Optional[str]) -> Optional[str]:
        if explicit_token and explicit_token.strip():
            return explicit_token.strip()

        host_token = getattr(self._host, "api_token", None)
        if host_token and str(host_token).strip():
            return str(host_token).strip()

        password = (self._host.password or "").strip()
        if uses_token(self._host.username) and password:
            return password

        return None

    def _verify_token_auth(self) -> None:
        response = self._session.request(
            method="GET",
            url=f"{self._base_api_url}/server/status",
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self._api_token}",
                # Without it x-ui answers a wrong token with 404, like a wrong path
                "X-Requested-With": "XMLHttpRequest",
            },
            verify=self._verify_ssl,
            timeout=self._timeout,
        )
        self._note_redirects(response)
        kind = self._refusal(response, rejected="token")
        if kind:
            raise self._sign_in_error(kind, response.status_code)
        logger.info(f"Bearer token verified for host {self._host.name}")

    @staticmethod
    def _refusal(response: requests.Response, rejected: str) -> Optional[str]:
        """The kind of error, or None when x-ui accepted the sign-in."""
        if response.status_code >= 500:
            return "unavailable"
        if (
            response.status_code == 400
            and "HTTP request to an HTTPS server" in response.text
        ):
            return "plain_http"
        if response.status_code == 401 and rejected == "token":
            return rejected
        try:
            body = response.json()
        except ValueError:
            return "path"
        if (
            response.status_code == 404
            or not isinstance(body, dict)
            or not isinstance(body.get("success"), bool)
        ):
            return "path"
        if response.status_code == 200 and body["success"]:
            return None
        return rejected

    def _note_redirects(self, response: requests.Response) -> None:
        if self._bounded:
            self.redirects.extend(hop.status_code for hop in response.history)

    def _sign_in_error(self, kind: str, status_code: int) -> XUIAuthenticationError:
        # a password that was sent on really was refused
        password_sent = set(self.redirects) <= KEEPING_REDIRECTS
        if self.redirects and not (
            password_sent and kind in ("credentials", "two_factor")
        ):
            kind = "redirect"
        message = SIGN_IN_MESSAGES[kind].format(port=self._host.port)
        logger.error(
            f"Login failed for host {self._host.name}: {message} (HTTP {status_code})"
        )
        return XUIAuthenticationError(message, kind)

    def _asks_two_factor(self, headers: Dict[str, str]) -> bool:
        try:
            response = self._session.post(
                f"{self._base_panel_url}/getTwoFactorEnable",
                headers=headers,
                verify=self._verify_ssl,
                timeout=self._timeout,
            )
            body = response.json()
            return isinstance(body, dict) and body.get("obj") is True
        except (OSError, ValueError, XUIAuthenticationError):
            return False

    def _fetch_csrf_from_session(self, stage: str) -> Optional[str]:
        csrf_url = f"{self._base_panel_url}/csrf-token"
        try:
            resp = self._session.get(
                csrf_url,
                headers={"Accept": "application/json"},
                verify=self._verify_ssl,
                timeout=self._timeout,
            )
            if resp.status_code == 200:
                body = resp.json()
                if isinstance(body, dict):
                    token = body.get("obj")
                    if isinstance(token, str) and token:
                        logger.debug(f"{stage} CSRF token fetched successfully")
                        return token
        except Exception as exc:
            logger.warning(f"Could not fetch {stage} CSRF token: {type(exc).__name__}")
        return None

    def _get_login_cookie(self):
        pre_csrf = self._fetch_csrf_from_session("Pre-login")

        login_url = f"{self._base_panel_url}/login"
        payload: Dict[str, Any] = {
            "username": self._host.username,
            "password": self._host.password,
        }
        two_factor_code = getattr(self._host, "two_factor_code", None)
        if two_factor_code:
            payload["twoFactorCode"] = str(two_factor_code)

        headers: Dict[str, str] = {"Accept": "application/json"}
        if pre_csrf:
            headers["X-CSRF-Token"] = pre_csrf

        req = self._session.post(
            login_url,
            json=payload,
            headers=headers,
            verify=self._verify_ssl,
            timeout=self._timeout,
        )

        self._note_redirects(req)
        kind = self._refusal(req, rejected="credentials")
        if kind == "credentials" and self._asks_two_factor(headers):
            kind = "two_factor"
        if kind:
            raise self._sign_in_error(kind, req.status_code)

        logger.info(f"Login successful for host {self._host.name}")
        return self._session.cookies

    def _fetch_csrf_token(self) -> Optional[str]:
        return self._fetch_csrf_from_session("Post-login")

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json_body: Any = None,
        timeout: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        timeout = self._timeout if timeout is None else timeout
        url = f"{self._base_api_url}{path}"
        upper_method = method.upper()
        headers: Dict[str, str] = {"Accept": "application/json"}
        if self._api_token:
            headers["Authorization"] = f"Bearer {self._api_token}"
        elif upper_method != "GET":
            if not self._csrf_token:
                self._csrf_token = self._fetch_csrf_token()
            if self._csrf_token:
                headers["X-CSRF-Token"] = self._csrf_token

        response = self._session.request(
            method=upper_method,
            url=url,
            params=params,
            json=json_body,
            headers=headers,
            verify=self._verify_ssl,
            timeout=timeout,
        )

        if (
            response.status_code == 403
            and upper_method != "GET"
            and not self._api_token
        ):
            refreshed_csrf = self._fetch_csrf_token()
            if refreshed_csrf and refreshed_csrf != headers.get("X-CSRF-Token"):
                self._csrf_token = refreshed_csrf
                headers["X-CSRF-Token"] = refreshed_csrf
                response = self._session.request(
                    method=upper_method,
                    url=url,
                    params=params,
                    json=json_body,
                    headers=headers,
                    verify=self._verify_ssl,
                    timeout=timeout,
                )

        self._note_redirects(response)
        if path.startswith("/clients/"):
            path = "/".join(path.split("/")[:3])  # the next part is an email
        logger.debug(f"{upper_method} {path} -> status {response.status_code}")

        if response.status_code != 200:
            logger.warning(
                f"3x-ui {upper_method} {path} returned HTTP {response.status_code}"
            )
            return None

        try:
            data = response.json()
        except ValueError:
            logger.warning(f"Invalid JSON from {upper_method} {path}")
            return None

        if not isinstance(data, dict):
            logger.warning(f"Unexpected JSON shape from {upper_method} {path}")
            return None

        return data

    @staticmethod
    def _encode_path_segment(value: str) -> str:
        return urllib.parse.quote(str(value), safe="")

    @staticmethod
    def _normalize_flow(flow: Optional[Any]) -> Optional[str]:
        if flow is None:
            return None
        if isinstance(flow, Enum):
            return str(flow.value)
        return str(flow)

    @staticmethod
    def _normalize_protocol(protocol: Optional[Any]) -> Optional[str]:
        if protocol is None:
            return None
        if isinstance(protocol, Enum):
            return str(protocol.value).lower()
        return str(protocol).lower()

    @staticmethod
    def _dedupe_emails(emails: List[str]) -> List[str]:
        seen = set()
        result: List[str] = []
        for email in emails:
            if email and email not in seen:
                seen.add(email)
                result.append(email)
        return result

    @staticmethod
    def _log_bulk_skipped(action: str, data: Dict[str, Any]) -> None:
        obj = data.get("obj")
        if isinstance(obj, dict):
            skipped = obj.get("skipped")
            if skipped:
                logger.warning(f"{action} skipped {len(skipped)} item(s)")

    @staticmethod
    def extract_client_uuid(client: Dict[str, Any]) -> Optional[str]:
        """Return the primary credential identifier across 3x-ui protocols."""
        for key in ("id", "uuid", "password", "auth", "secret", "publicKey"):
            val = client.get(key)
            if isinstance(val, str) and val:
                return val
        return None

    @staticmethod
    def get_account_email_prefix(inbound_key: int, email: str) -> str:
        return "%s_%s" % (inbound_key, email)

    @staticmethod
    def get_account_real_email(client_email: str) -> Optional[str]:
        if not client_email or "_" not in client_email:
            return None

        prefix, real_email = client_email.split("_", 1)
        if not prefix.isdigit() or not real_email:
            return None

        return real_email

    def get_status(self) -> Optional[Dict[str, Any]]:
        data = self._request("GET", "/server/status")
        if not data or data.get("success") is not True:
            return None
        obj = data.get("obj")
        return obj if isinstance(obj, dict) else None

    def list_inbounds(
        self, timeout: Optional[float] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """`None` on any failure, `[]` when there are none."""
        return self._get_list("/inbounds/list", timeout)

    def list_options(
        self, timeout: Optional[float] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """One row per inbound, with the address of its node. Fails like the list."""
        return self._get_list("/inbounds/options", timeout)

    def _get_list(
        self, path: str, timeout: Optional[float]
    ) -> Optional[List[Dict[str, Any]]]:
        try:
            data = self._request("GET", path, timeout=timeout)
            if not data or data.get("success") is not True:
                return None
            rows = data.get("obj")
            if rows is None:
                return []
            return rows if isinstance(rows, list) else None
        except Exception as error:
            logger.warning(f"Could not get {path}: {type(error).__name__}")
            return None

    def get_inbound(self, inbound_id: int) -> Optional[Dict[str, Any]]:
        """`None` on any failure."""
        try:
            data = self._request("GET", f"/inbounds/get/{inbound_id}")
            if not data or data.get("success") is not True:
                return None
            obj = data.get("obj")
            return obj if isinstance(obj, dict) else None
        except Exception as error:
            logger.warning(
                f"Could not get inbound {inbound_id}: {type(error).__name__}"
            )
            return None

    @staticmethod
    def clients_in(obj: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Raises ValueError when the settings cannot be read."""
        settings = obj.get("settings")
        if not settings:
            return []

        # 3x-ui v3 returns settings as a nested dict; legacy versions return a JSON string.
        setting_obj = json.loads(settings) if isinstance(settings, str) else settings
        if not isinstance(setting_obj, dict):
            return []

        clients = setting_obj.get("clients")
        return clients if isinstance(clients, list) else []

    def get_client_stat(self, email: str) -> Optional[Dict[str, Any]]:
        if not email or email in _RESERVED_DOT_EMAILS:
            return None
        try:
            encoded_email = self._encode_path_segment(email)
            data = self._request("GET", f"/clients/traffic/{encoded_email}")
            if not data or data.get("success") is not True:
                return None

            obj = data.get("obj")
            if obj is None:
                logger.info("The client does not exist")
                return None
            return obj
        except Exception as error:
            logger.warning(f"get_client_stat failed: {type(error).__name__}")
            return None

    def reset_client_traffic(self, inbound_id: int, email: str) -> bool:
        """Reset traffic counters for `email` (`inbound_id` kept for API compatibility)."""
        if not email or email in _RESERVED_DOT_EMAILS:
            return False
        try:
            encoded_email = self._encode_path_segment(email)
            data = self._request("POST", f"/clients/resetTraffic/{encoded_email}")
            return bool(data and data.get("success") is True)
        except Exception as error:
            logger.warning(f"reset_client_traffic failed: {type(error).__name__}")
            return False

    def bulk_reset_traffic(self, emails: List[str]) -> bool:
        valid_emails = self._dedupe_emails(emails)
        if not valid_emails:
            return True
        try:
            data = self._request(
                "POST",
                "/clients/bulkResetTraffic",
                json_body={"emails": valid_emails},
            )
            return bool(data and data.get("success") is True)
        except Exception as error:
            logger.warning(f"bulk_reset_traffic failed: {type(error).__name__}")
            return False

    def reset_clients_traffic(self, inbound_id: int) -> bool:
        """Reset traffic counters only for clients attached to `inbound_id`."""
        try:
            clients = self.get_inbound_clients(inbound_id)
            if clients is None:
                return False

            emails = [c["email"] for c in clients if c.get("email")]
            if not emails:
                return True

            return self.bulk_reset_traffic(emails)
        except Exception as error:
            logger.warning(f"reset_clients_traffic failed: {type(error).__name__}")
            return False

    def delete_client(
        self,
        inbound_id: int,
        uuid: Optional[str] = None,
        email: Optional[str] = None,
    ) -> bool:
        try:
            client_email = email

            if not client_email:
                if not uuid:
                    logger.warning("delete_client requires either email or uuid")
                    return False

                clients = self.get_inbound_clients(inbound_id)
                if not clients:
                    logger.warning(f"No clients found in inbound {inbound_id}")
                    return False

                for client in clients:
                    if self.extract_client_uuid(client) == uuid:
                        client_email = client.get("email")
                        break

                if not client_email:
                    logger.warning(f"Client not found in inbound {inbound_id}")
                    return False

            if client_email in _RESERVED_DOT_EMAILS:
                data = self._request(
                    "POST", "/clients/del", params={"email": client_email}
                )
            else:
                encoded_email = self._encode_path_segment(client_email)
                data = self._request("POST", f"/clients/del/{encoded_email}")

            if data and data.get("success") is True:
                return True

            logger.warning("delete_client was refused")
            return False
        except Exception as error:
            logger.warning(f"delete_client failed: {type(error).__name__}")
            return False

    def bulk_delete_clients(
        self, emails: List[str], keep_traffic: bool = False
    ) -> bool:
        valid_emails = self._dedupe_emails(emails)
        if not valid_emails:
            return True
        try:
            data = self._request(
                "POST",
                "/clients/bulkDel",
                json_body={"emails": valid_emails, "keepTraffic": keep_traffic},
            )
            if data and data.get("success") is True:
                self._log_bulk_skipped("bulk_delete_clients", data)
                return True
            logger.warning("bulk_delete_clients was refused")
            return False
        except Exception as error:
            logger.warning(f"bulk_delete_clients failed: {type(error).__name__}")
            return False

    @classmethod
    def build_client_entry(
        cls,
        *,
        email: str,
        uuid: str,
        inbound_id: int,
        data_limit: int = 0,
        expire_time: int = 0,
        ip_limit: int = 0,
        flow: Optional[Any] = "",
        enable: bool = True,
        tg_id: int = 0,
        sub_id: Optional[str] = None,
        protocol: Optional[Any] = None,
    ) -> Dict[str, Any]:
        normalized_flow = cls._normalize_flow(flow)
        proto_str = cls._normalize_protocol(protocol)

        client_obj: Dict[str, Any] = {
            "id": uuid,
            "email": email,
            "limitIp": ip_limit,
            "totalGB": data_limit,
            "expiryTime": expire_time,
            "enable": enable,
            "tgId": tg_id,
        }
        if normalized_flow:
            client_obj["flow"] = normalized_flow
        if sub_id:
            client_obj["subId"] = sub_id
        if proto_str in ("trojan", "shadowsocks") and uuid:
            client_obj["password"] = uuid

        return {
            "client": client_obj,
            "inboundIds": [inbound_id],
        }

    @classmethod
    def get_client_payload(
        cls,
        data_limit: int,
        email: str,
        enable: bool,
        expire_time: int,
        inbound_id: int,
        uuid: str,
        ip_limit: int = 0,
        flow: str = "",
        protocol: Optional[Any] = None,
    ) -> str:
        """Build 3x-ui v3 `/clients/add` JSON payload string."""
        entry = cls.build_client_entry(
            email=email,
            uuid=uuid,
            inbound_id=inbound_id,
            data_limit=data_limit,
            expire_time=expire_time,
            ip_limit=ip_limit,
            flow=flow,
            enable=enable,
            protocol=protocol,
        )
        return json.dumps(entry)

    def add_client(
        self,
        inbound_id: int,
        email: str,
        uuid: str,
        data_limit: int = 0,
        expire_time: int = 0,
        ip_limit: int = 0,
        flow: Optional[Any] = "",
        enable: bool = True,
        protocol: Optional[Any] = None,
    ) -> bool:
        try:
            payload = self.build_client_entry(
                email=email,
                uuid=uuid,
                inbound_id=inbound_id,
                data_limit=data_limit,
                expire_time=expire_time,
                ip_limit=ip_limit,
                flow=flow,
                enable=enable,
                protocol=protocol,
            )
            data = self._request("POST", "/clients/add", json_body=payload)
            if data and data.get("success") is True:
                return True

            logger.warning("add_client was refused")
            return False
        except Exception as error:
            logger.warning(f"add_client failed: {type(error).__name__}")
            return False

    def bulk_add_clients(
        self, entries: List[Dict[str, Any]], chunk_size: int = 250
    ) -> bool:
        if not entries:
            return True
        step = max(1, chunk_size)
        all_ok = True
        try:
            for idx in range(0, len(entries), step):
                batch = entries[idx : idx + step]
                data = self._request("POST", "/clients/bulkCreate", json_body=batch)
                if data and data.get("success") is True:
                    self._log_bulk_skipped("bulk_add_clients", data)
                else:
                    logger.warning("bulk_add_clients was refused")
                    all_ok = False
            return all_ok
        except Exception as error:
            logger.warning(f"bulk_add_clients failed: {type(error).__name__}")
            return False

    def update_client(
        self,
        inbound_id: int,
        email: str,
        uuid: Optional[str] = None,
        data_limit: Optional[int] = None,
        ip_limit: Optional[int] = None,
        flow: Optional[Any] = None,
        expire_time: Optional[int] = None,
        enable: Optional[bool] = None,
        tg_id: Optional[int] = None,
        sub_id: Optional[str] = None,
        protocol: Optional[Any] = None,
    ) -> bool:
        """Update an existing client using 3x-ui v3 partial-update semantics.

        Omitted (`None`) fields preserve their stored values on the panel instead
        of overwriting them with zeros or empty strings. (`inbound_id` is retained
        for backward-compatible caller signatures.)
        """
        if not email:
            return False
        try:
            payload: Dict[str, Any] = {"email": email}

            if uuid:
                payload["id"] = uuid
                proto_str = self._normalize_protocol(protocol)
                if proto_str in ("trojan", "shadowsocks"):
                    payload["password"] = uuid

            normalized_flow = self._normalize_flow(flow)
            if normalized_flow is not None:
                payload["flow"] = normalized_flow

            if ip_limit is not None:
                payload["limitIp"] = ip_limit
            if data_limit is not None:
                payload["totalGB"] = data_limit
            if expire_time is not None:
                payload["expiryTime"] = expire_time
            if enable is not None:
                payload["enable"] = enable
            if tg_id is not None:
                payload["tgId"] = tg_id
            if sub_id:
                payload["subId"] = sub_id

            if email in _RESERVED_DOT_EMAILS:
                data = self._request(
                    "POST",
                    "/clients/update",
                    params={"email": email},
                    json_body=payload,
                )
            else:
                encoded_email = self._encode_path_segment(email)
                data = self._request(
                    "POST",
                    f"/clients/update/{encoded_email}",
                    json_body=payload,
                )

            if data and data.get("success") is True:
                return True

            logger.warning("update_client was refused")
            return False
        except Exception as error:
            logger.warning(f"update_client failed: {type(error).__name__}")
            return False

    def bulk_enable_clients(self, emails: List[str]) -> bool:
        valid_emails = self._dedupe_emails(emails)
        if not valid_emails:
            return True
        try:
            data = self._request(
                "POST",
                "/clients/bulkEnable",
                json_body={"emails": valid_emails},
            )
            if data and data.get("success") is True:
                self._log_bulk_skipped("bulk_enable_clients", data)
                return True
            logger.warning("bulk_enable_clients was refused")
            return False
        except Exception as error:
            logger.warning(f"bulk_enable_clients failed: {type(error).__name__}")
            return False

    def bulk_disable_clients(self, emails: List[str]) -> bool:
        valid_emails = self._dedupe_emails(emails)
        if not valid_emails:
            return True
        try:
            data = self._request(
                "POST",
                "/clients/bulkDisable",
                json_body={"emails": valid_emails},
            )
            if data and data.get("success") is True:
                self._log_bulk_skipped("bulk_disable_clients", data)
                return True
            logger.warning("bulk_disable_clients was refused")
            return False
        except Exception as error:
            logger.warning(f"bulk_disable_clients failed: {type(error).__name__}")
            return False

    def bulk_set_flow(self, emails: List[str], flow: Optional[str]) -> bool:
        """x-ui 3.5.0 and newer."""
        valid_emails = self._dedupe_emails(emails)
        if not valid_emails:
            return True
        try:
            data = self._request(
                "POST",
                "/clients/bulkAdjust",
                json_body={
                    "emails": valid_emails,
                    # without a value x-ui would keep the old one
                    "flow": self._normalize_flow(flow) or "none",
                },
            )
            if data and data.get("success") is True:
                self._log_bulk_skipped("bulk_set_flow", data)
                return True
            logger.warning("bulk_set_flow was refused")
            return False
        except Exception as error:
            logger.warning(f"bulk_set_flow failed: {type(error).__name__}")
            return False

    def get_inbound_client_stats(
        self,
        inbound_id: int,
    ) -> Optional[List[Dict[str, Any]]]:
        try:
            logger.debug(
                f"Get client stats from {self._host.name} inbound {inbound_id}"
            )
            obj = self.get_inbound(inbound_id)
            if obj is None:
                return None

            client_stats = obj.get("clientStats")
            return client_stats if isinstance(client_stats, list) else []
        except Exception as error:
            logger.warning(f"get_inbound_client_stats failed: {type(error).__name__}")
            return None

    def remove_inbound_clients(
        self,
        inbound_id: int,
    ) -> bool:
        remote_inbound_clients = self.get_inbound_clients(inbound_id)
        if remote_inbound_clients is None:
            raise RuntimeError(
                f"Failed to fetch clients for inbound {inbound_id} on host '{self._host.name}'"
            )

        logger.info(
            f"Inspecting {len(remote_inbound_clients)} client(s) in inbound {inbound_id}"
        )
        emails_to_delete: List[str] = []
        for client in remote_inbound_clients:
            client_email = client.get("email")
            if not client_email:
                continue

            account_email = self.get_account_real_email(client_email)

            if account_email is None:
                logger.warning("This client is not handled by Elora Panel! Skip!")
                continue

            emails_to_delete.append(client_email)

        if not emails_to_delete:
            logger.info(f"No Elora-managed clients to delete in inbound {inbound_id}")
            return True

        deleted = self.bulk_delete_clients(emails=emails_to_delete, keep_traffic=False)
        if not deleted:
            logger.error(
                f"Error bulk-deleting {len(emails_to_delete)} client(s) in inbound {inbound_id}"
            )
            return False

        logger.info(
            f"Successfully deleted {len(emails_to_delete)} client(s) in inbound {inbound_id}"
        )
        return True

    def get_inbound_clients(
        self,
        inbound_id: int,
    ) -> Optional[List[Dict[str, Any]]]:
        try:
            logger.debug(f"Get clients from {self._host.name} inbound {inbound_id}")

            obj = self.get_inbound(inbound_id)
            if obj is None:
                return None

            return self.clients_in(obj)
        except Exception as error:
            logger.warning(f"get_inbound_clients failed: {type(error).__name__}")
            return None


class FRANZKAFKAYU:
    def __init__(self, host: Optional[HostConnection] = None):
        self._host = host
        logger.info("init Kafka")

    def close(self) -> None:
        pass

    def reset_traffic(self):
        logger.info(f"Traffic reseted {self.__class__}")
