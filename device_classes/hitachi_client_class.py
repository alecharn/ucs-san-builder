#!/usr/bin/env python3

"""
This module defines the `HitachiClient` class to interact with Hitachi API.

Author:
    Adrien LECHARNY - January 2026
"""

# Standard library imports
import json
import warnings

# Third-party library imports
import requests
import urllib3

# Local application imports
from base_logger import logger

# Disable SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL")

##############################################################################
#                            HitachiClient class                             #
##############################################################################


class HitachiClient:
    """
    A class to interact with the Hitachi API.
    """

    def __init__(
        self,
        hitachi_ip_address,
        hitachi_username,
        hitachi_password,
        hitachi_port=20961,
        auth_token=None,
    ):
        """
        Initialize the Hitachi client with a minimal configuration.

        Args:
            hitachi_ip_address (str): Hitachi IP address.
            hitachi_username (str): Username for basic auth.
            hitachi_password (str): Password for basic auth.
            hitachi_port (int, optional): Port for the Hitachi API. Defaults to 20961.
            auth_token (str, optional): Pre-existing authentication token. If provided, token generation is skipped.

        Behavior:
            - If auth_token is provided, it will be used directly.
            - Otherwise, obtains an authentication token from the API.
            - Base URL is normalized and '/v1' is appended for all requests.
        """
        logger.info(
            "Initializing Hitachi client with IP address %s:%s.\n",
            hitachi_ip_address,
            hitachi_port,
        )

        # Build URL with custom port
        self.base_url = f"https://{hitachi_ip_address}:{hitachi_port}"
        self.api_base = f"{self.base_url}/v1"
        self.username = hitachi_username
        self.password = hitachi_password
        self.session = requests.Session()
        self.session.verify = False  # Disable SSL verification

        # Track last response details for logging in higher-level methods
        self.last_status_code = None
        self.last_response_json = None

        # Use provided token or obtain one
        if auth_token:
            self.auth_token = auth_token
            logger.info("Using provided authentication token.\n")
        else:
            self.auth_token = self._get_auth_token()

        # Set the X-Auth-Token header for all subsequent requests
        self.session.headers.update({"X-Auth-Token": self.auth_token})

        logger.info(
            "Hitachi client initialized with IP address %s:%s.\n",
            hitachi_ip_address,
            hitachi_port,
        )

    def _get_auth_token(self):
        """
        Obtains an authentication token from the Hitachi API.

        Note: Hitachi API always uses auto-created credentials sysadmin:sysadmin
        for token generation, regardless of the username/password provided during
        client initialization.

        Returns:
            str: The authentication token.
        """
        # Set up the request - use /security/tokens endpoint with Basic auth
        url = f"{self.api_base}/security/tokens"

        # Hitachi API requires the auto-created sysadmin:sysadmin credentials
        token_username = "sysadmin"
        token_password = "sysadmin"

        logger.debug(
            "Requesting authentication token from %s, using default credentials: %s:****\n",
            url,
            token_username,
        )

        try:
            # Use requests built-in Basic auth via the auth parameter
            # This is equivalent to curl -u username:password
            response = self.session.post(
                url,
                auth=(token_username, token_password),
                headers={"Content-Type": "application/json"},
                json={},
            )

            logger.debug("Token request returned status: %s\n", response.status_code)

            if response.status_code != 200:
                logger.error(
                    "Token request failed with status %s: %s\n",
                    response.status_code,
                    response.text if response.text else "No response body",
                )

            response.raise_for_status()

            # Extract token from response headers
            token = response.headers.get("X-Auth-Token")
            if not token:
                logger.error("No X-Auth-Token found in response headers.\n")
                raise RuntimeError(
                    "No X-Auth-Token found in Hitachi authentication response headers"
                )

            logger.debug(
                "Authentication token obtained successfully (token redacted, length=%d).\n",
                len(token),
            )
            return token

        except requests.exceptions.RequestException as e:
            logger.error("Failed to obtain authentication token: %s.\n", e)
            raise RuntimeError(
                f"Failed to obtain Hitachi authentication token: {e}"
            ) from e

    def get(self, endpoint):
        """
        Sends a GET request to the specified endpoint.

        Args:
            endpoint (str): The API endpoint to send the GET request to.

        Returns:
            dict: The JSON response from the API.
        """
        url = f"{self.api_base}/{endpoint.lstrip('/')}"
        logger.debug("Sending GET request to URL: %s.\n", url)
        try:
            response = self.session.get(url)
            response.raise_for_status()
            logger.debug("GET request successful for %s.\n", url)
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error("GET request failed for %s: %s.\n", url, e)
            raise RuntimeError(f"GET request failed for {url}: {e}") from e

    def post(self, endpoint, data):
        """
        Sends a POST request to the specified endpoint with the given data.

        Args:
            endpoint (str): The API endpoint to send the POST request to.
            data (dict): The data to include in the POST request.

        Returns:
            dict: The JSON response from the API. For error responses, includes status_code and error details.
        """
        url = f"{self.api_base}/{endpoint.lstrip('/')}"

        headers = {"Content-Type": "application/json"}

        logger.debug(
            "Sending POST request to URL: %s with request data:\n%s\n",
            url,
            json.dumps(data, indent=2),
        )

        try:
            response = self.session.post(url, headers=headers, data=json.dumps(data))
            self.last_status_code = response.status_code

            try:
                self.last_response_json = response.json()
            except ValueError:
                # In case response is not JSON, store raw text
                self.last_response_json = {"_raw_text": response.text}

            # Check for HTTP errors but don't immediately raise
            if response.status_code >= 400:
                error_msg = f"{response.status_code} {response.reason}"
                if isinstance(self.last_response_json, dict):
                    # NetApp API error response
                    error_msg = self.last_response_json.get("message", error_msg)
                logger.error(
                    "POST request returned error for %s: %s.\n", url, error_msg
                )
                # Return error response instead of raising
                return {
                    "status_code": response.status_code,
                    "error": error_msg,
                    "response": self.last_response_json,
                }

            logger.debug(
                "POST request successful for %s with status %s.\n",
                url,
                self.last_status_code,
            )
            return self.last_response_json

        except requests.exceptions.RequestException as e:
            logger.error("POST request failed for %s: %s.\n", url, e)
            raise RuntimeError(f"Network error posting to {url}: {str(e)}") from e

    def add_server(
        self,
        server_name,
        protocol,
        wwpns_with_user_defined_name,
        os_type,
        description="",
        ip_address="",
    ):
        """
        Creates a server on the Hitachi array.

        Args:
            server_name (str): Name of the server
            protocol (str): Protocol type (e.g., "FIBRE")
            wwpns_with_user_defined_name (list): List of dicts with 'wwpn' and 'wwpnUserDefinedName' keys.
                WWPNs can be provided in colon-separated format and will be converted automatically.
                Example:
                    [
                        {"wwpn": "20:0a:00:25:b5:11:10:01", "wwpnUserDefinedName": "server1_hba1"},
                        {"wwpn": "20:0b:00:25:b5:11:10:01", "wwpnUserDefinedName": "server1_hba2"}
                    ]
            os_type (str): Operating system type (e.g., "VMWARE_EX")
            description (str, optional): Server description. Defaults to "".
            ip_address (str, optional): IP address of the server. Defaults to "".

        Returns:
            dict: The JSON response from the API.
        """
        # Normalize WWPNs by removing colons
        normalized_wwpns = []
        for wwpn_entry in wwpns_with_user_defined_name:
            normalized_entry = wwpn_entry.copy()
            # Remove colons from WWPN
            normalized_entry["wwpn"] = wwpn_entry["wwpn"].replace(":", "")
            normalized_wwpns.append(normalized_entry)

        # Build server data with explicit parameters
        server_data = {
            "serverName": server_name,
            "protocol": protocol,
            "wwpnsWithUserDefinedName": normalized_wwpns,
            "osType": os_type,
            "description": description,
            "ipAddress": ip_address,
        }

        # Wrap in the expected "servers" structure
        payload = {"servers": [server_data]}

        logger.info("Creating server '%s' on Hitachi array.\n", server_name)

        # POST to the compute/servers endpoint (v1 already in api_base)
        response = self.post("compute/servers", payload)

        return response

    def get_job_status(self, job_id):
        """
        Gets the status of an async job.

        Args:
            job_id (str): The job ID to check.

        Returns:
            dict: The job status details.
        """
        logger.info("Checking job status for job ID: %s\n", job_id)
        response = self.get(f"jobs/{job_id}")

        if isinstance(response, dict):
            status = response.get("status", "UNKNOWN")
            logger.info("Job %s status: %s\n", job_id, status)

        return response

    def attach_servers_to_volumes(
        self,
        storage_system_id,
        volumes,
        ports,
        enable_zoning=False,
        enable_lun_unification=True,
        force_overwrite_chap_secret=False,
    ):
        """
        Attaches servers to storage volumes on the Hitachi array.

        Args:
            storage_system_id (str): The storage system ID (e.g., "643706")
            volumes (list): List of dicts with 'volumeId' and 'lun' keys.
                Example:
                    [
                        {"volumeId": 5, "lun": 0},
                        {"volumeId": 6, "lun": 1},
                        {"volumeId": 7, "lun": 2}
                    ]
            ports (list): List of dicts with 'serverId', 'serverWwns', and 'portIds' keys.
                Example:
                    [
                        {
                            "serverId": 9,
                            "serverWwns": ["200A0025B5112002"],
                            "portIds": ["CL1-A"]
                        },
                        {
                            "serverId": 9,
                            "serverWwns": ["200B0025B5112002"],
                            "portIds": ["CL3-A"]
                        }
                    ]
            enable_zoning (bool, optional): Enable zoning. Defaults to False.
            enable_lun_unification (bool, optional): Enable LUN unification. Defaults to True.
            force_overwrite_chap_secret (bool, optional): Force overwrite CHAP secret. Defaults to False.

        Returns:
            dict: The JSON response from the API.
        """
        payload = {
            "storageSystemId": storage_system_id,
            "volumes": volumes,
            "ports": ports,
            "enableZoning": enable_zoning,
            "enableLunUnification": enable_lun_unification,
            "forceOverwriteChapSecret": force_overwrite_chap_secret,
        }

        logger.info(
            "Attaching servers to volumes on storage system %s.\n", storage_system_id
        )

        # POST to the volume-manager/attach endpoint
        response = self.post("volume-manager/attach", payload)

        return response

    def fetch_server_id_from_server_name(self, server_name):
        """
        Fetches the server ID corresponding to a given server name.

        Args:
            server_name (str): The name of the server.

        Returns:
            int: The server ID if found, else None.
        """
        logger.info("Fetching server ID for server name: '%s'.\n", server_name)

        servers_response = self.get("compute/servers")

        for server in servers_response.get("resources", []):
            if server.get("serverName") == server_name:
                server_id = server.get("serverId")
                logger.debug(
                    "Found server ID '%s' for server name '%s'.\n",
                    server_id,
                    server_name,
                )
                return server_id

        logger.warning("Server name '%s' not found.\n", server_name)
        return None

    def create_formatted_ports_list(self, server_name, wwns_ports_map_list):
        """
        Creates a formatted list of ports for server attachment.

        Args:
            server_name (str): Name of the server.
            wwns_ports_map_list (list): List of mappings of WWPNs to port IDs.
                Example:
                    [
                        {
                            "20:0a:00:25:b5:11:20:02": ["CL1-A", "CL3-A"]
                        },
                        {
                            "20:0b:00:25:b5:11:20:02": ["CL1-A", "CL3-A"]
                        }
                    ]

        Returns:
            list: Formatted list of port attachment details. List has format:
                [
                    {
                        "serverId": int,
                        "serverWwns": [str],
                        "portIds": [str]
                    },
                    ...
                ]
        """
        logger.info(
            "Creating formatted port list for server '%s' with input: %s.\n",
            server_name,
            wwns_ports_map_list,
        )

        # Start by fetching serverId based on server_name
        server_id = self.fetch_server_id_from_server_name(server_name)

        formatted_ports = []

        for wwns_ports_map in wwns_ports_map_list:
            for wwpn, port_ids in wwns_ports_map.items():
                # Normalize WWPN by removing colons
                normalized_wwpn = wwpn.replace(":", "")
                port_entry = {
                    "serverId": server_id,
                    "serverWwns": [normalized_wwpn],
                    "portIds": port_ids,
                }
                formatted_ports.append(port_entry)

        logger.debug(
            "Formatted port list for server '%s':\n%s\n",
            server_name,
            json.dumps(formatted_ports, indent=2),
        )

        return formatted_ports

    def fetch_volume_id_from_volume_name(self, storage_system_id, volume_name):
        """
        Fetches the volume ID corresponding to a given volume name.

        Args:
            storage_system_id (str): The storage system ID.
            volume_name (str): The name of the volume (label field in API response).

        Returns:
            int: The volume ID if found, else None.
        """
        logger.info(
            "Fetching volume ID for volume name: '%s' from storage system %s.\n",
            volume_name,
            storage_system_id,
        )

        volumes_response = self.get(f"storage-systems/{storage_system_id}/volumes")

        for volume in volumes_response.get("resources", []):
            if volume.get("label") == volume_name:
                volume_id = volume.get("volumeId")
                logger.debug(
                    "Found volume ID '%s' for volume name '%s'.\n",
                    volume_id,
                    volume_name,
                )
                return volume_id

        logger.warning(
            "Volume name '%s' not found in storage system %s.\n",
            volume_name,
            storage_system_id,
        )
        return None

    def create_formatted_volumes_list(self, storage_system_id, volume_names_lun_list):
        """
        Creates a formatted list of volumes for server attachment.

        Args:
            storage_system_id (str): The storage system ID.
            volume_names_lun_list (list): List of dicts with 'volumeName' and 'lun' keys.
                Example:
                    [
                        {"volumeName": "vol1", "lun": 0},
                        {"volumeName": "vol2", "lun": 1}
                    ]

        Returns:
            list: Formatted list of volume attachment details. List has format:
                [
                    {
                        "volumeId": int,
                        "lun": int
                    },
                    ...
                ]
        """

        logger.info(
            "Creating formatted volume list for storage system %s with input: %s.\n",
            storage_system_id,
            volume_names_lun_list,
        )

        formatted_volumes = []

        for volume_entry in volume_names_lun_list:
            volume_name = volume_entry["volumeName"]
            lun = volume_entry["lun"]

            # Fetch volumeId from volumeName
            volume_id = self.fetch_volume_id_from_volume_name(
                storage_system_id, volume_name
            )

            if volume_id is not None:
                formatted_volumes.append({"volumeId": volume_id, "lun": lun})
            else:
                logger.error(
                    "Volume name '%s' could not be resolved to a volume ID in storage system %s.\n",
                    volume_name,
                    storage_system_id,
                )

        logger.debug(
            "Formatted volume list:\n%s\n",
            json.dumps(formatted_volumes, indent=2),
        )

        return formatted_volumes

    def fetch_all_servers(self):
        """
        Fetches all servers from the Hitachi array.

        Returns:
            servers_list (list): List of all servers. Each server is represented as a dictionary. servers_list has format:
                [
                    {
                        "serverId": int,
                        "serverName": str,
                    },
                    {
                        "serverId": int,
                        "serverName": str,
                    }
                ]
        """

        logger.info("Fetching all servers from Hitachi array.\n")

        servers_response = self.get("compute/servers")

        servers_list = []

        for server in servers_response.get("resources", []):
            server_info = {
                "serverId": server.get("serverId"),
                "serverName": server.get("serverName"),
            }
            servers_list.append(server_info)

        logger.debug(
            "Fetched servers:\n%s\n",
            json.dumps(servers_list, indent=2),
        )

        return servers_list

    # GET https://ipAddress/v1/storage-systems/storageSystemId/storage-ports
    def fetch_all_ports(self, storage_system_id):
        """
        Fetches all storage ports (portals) from the specified storage system.

        Args:
            storage_system_id (str): The storage system ID.

        Returns:
            ports_list (list): List of all storage ports. Each port is represented as a dictionary. ports_list has format:
                [
                    {
                        "portId": str,
                        "wwn": str,
                        "securitySwitchEnabled": bool,
                    },
                    {
                        "portId": str,
                        "wwn": str,
                        "securitySwitchEnabled": bool,
                    }
                ]
        """

        logger.info(
            "Fetching all storage ports from storage system %s.\n", storage_system_id
        )

        ports_response = self.get(f"storage-systems/{storage_system_id}/storage-ports")

        logger.debug(
            "Storage ports response:\n%s\n", json.dumps(ports_response, indent=2)
        )

        ports_list = []

        for port in ports_response.get("resources", []):
            port_info = {
                "portId": port.get("storagePortId"),
                "wwn": port.get("wwn"),
                "securitySwitchEnabled": port.get("securitySwitchEnabled"),
            }
            ports_list.append(port_info)

        logger.debug(
            "Fetched storage ports from storage system %s:\n%s\n",
            storage_system_id,
            json.dumps(ports_list, indent=2),
        )

        return ports_list

    def fetch_all_volumes(self, storage_system_id):
        """
        Fetches all volumes from the specified storage system.

        Args:
            storage_system_id (str): The storage system ID.

        Returns:
            volumes_list (list): List of all volumes. Each volume is represented as a dictionary. volumes_list has format:
                [
                    {
                        "volumeId": int,
                        "label": str,
                    },
                    {
                        "volumeId": int,
                        "label": str,
                    }
                ]
        """

        logger.info("Fetching all volumes from storage system %s.\n", storage_system_id)

        volumes_response = self.get(f"storage-systems/{storage_system_id}/volumes")

        volumes_list = []

        for volume in volumes_response.get("resources", []):
            volume_info = {
                "volumeId": volume.get("volumeId"),
                "label": volume.get("label"),
            }
            volumes_list.append(volume_info)

        logger.debug(
            "Fetched volumes from storage system %s:\n%s\n",
            storage_system_id,
            json.dumps(volumes_list, indent=2),
        )

        return volumes_list

    def fetch_all_hitachi_details(self, storage_system_id):
        """
        Fetches all relevant Hitachi details: servers, storage ports, and volumes.

        Args:
            storage_system_id (str): The storage system ID.

        Returns:
            hitachi_details: A dictionary containing lists of servers, storage ports, and volumes.
                {
                    "servers": [...],
                    "storage_ports": [...],
                    "volumes": [...]
                }
        """

        logger.info(
            "Fetching all Hitachi details from storage system %s.\n", storage_system_id
        )

        servers = self.fetch_all_servers()
        storage_ports = self.fetch_all_ports(storage_system_id)
        volumes = self.fetch_all_volumes(storage_system_id)

        hitachi_details = {
            "servers": servers,
            "storage_ports": storage_ports,
            "volumes": volumes,
        }

        logger.debug(
            "Fetched Hitachi details from storage system %s:\n%s\n",
            storage_system_id,
            json.dumps(hitachi_details, indent=2),
        )

        return hitachi_details

    def create_volume_and_map_it_to_server(
        self,
        storage_system_id,
        capacity_gib,
        mapped_ports_list,
        os_type,
        volume_label,
        lun_id=0,
        pool_type="Silver",
        enable_zoning=False,
        enable_lun_unification=True,
        force_overwrite_chap_secret=False,
    ):
        """
        Creates a volume on the Hitachi array and maps it to a server.

        Args:
            storage_system_id (str): The storage system ID (e.g., "643706")
            capacity_gib (int/float): Capacity in GiB (will be converted to bytes)
            mapped_ports_list (list): List of port mappings with serverId, serverWwns, and portIds.
                Example:
                    [
                        {
                            "serverId": 12,
                            "serverWwns": ["200A0025B5112002"],
                            "portIds": ["CL1-A"]
                        },
                        {
                            "serverId": 12,
                            "serverWwns": ["200B0025B5112002"],
                            "portIds": ["CL1-A"]
                        }
                    ]
            os_type (str): Operating system type (e.g., "VMWARE_EX", "LINUX", "WINDOWS")
            volume_label (str): Label/name for the volume.
            lun_id (int, optional): LUN ID for the volume mapping. Defaults to 0.
            pool_type (str, optional): Storage pool type. Defaults to "Silver".
            enable_zoning (bool, optional): Enable zoning. Defaults to False.
            enable_lun_unification (bool, optional): Enable LUN unification. Defaults to True.
            force_overwrite_chap_secret (bool, optional): Force overwrite CHAP secret. Defaults to False.

        Returns:
            dict: The JSON response from the API.
        """
        # Convert capacity from GiB to bytes
        capacity_bytes = int(capacity_gib * 1024 * 1024 * 1024)

        # Extract server ID from mapped ports list for LUN mapping
        # Format is "luns": [ { "serverId": lunId } ]
        lun_mapping = None
        if mapped_ports_list and len(mapped_ports_list) > 0:
            server_id = mapped_ports_list[0].get("serverId")
            if server_id:
                lun_mapping = [{str(server_id): lun_id}]

        # Build volume configuration with LUN specification
        volume_config = {
            "numberOfVolumes": 1,
            "label": volume_label,
            "capacity": capacity_bytes,
            "poolType": pool_type,
            "drsEnabled": False,
            "t10PiEnabled": False,
        }

        # Always include LUN mapping if available
        if lun_mapping:
            volume_config["luns"] = lun_mapping

        # Build the payload
        payload = {
            "storageSystemId": storage_system_id,
            "volumes": [volume_config],
            "ports": mapped_ports_list,
            "enableZoning": enable_zoning,
            "enableLunUnification": enable_lun_unification,
            "forceOverwriteChapSecret": force_overwrite_chap_secret,
            "hostModeOptions": [54, 63],
            "intendedImageType": os_type,
            "skipProtection": True,
            "mandateSpecifiedLuns": True,
        }

        logger.info(
            "Creating volume '%s' (%d GiB, LUN %d) and mapping to server on storage system %s.\n",
            volume_label,
            capacity_gib,
            lun_id,
            storage_system_id,
        )

        # POST to the volume-manager/create-attach-protect endpoint
        response = self.post("volume-manager/create-attach-protect", payload)

        return response

    def create_formatted_mapped_ports_list(self, server_name, wwns_ports_map_list):
        """
        Alias of :meth:`create_formatted_ports_list`, kept for backward compatibility
        with callers that use the "mapped ports" naming for volume creation/mapping.
        """
        return self.create_formatted_ports_list(server_name, wwns_ports_map_list)

    # Method to test connectivity to the Hitachi API by fetching servers
    def test_connectivity(self):
        """
        Test connectivity to the Hitachi API by fetching the list of servers.

        Returns:
            dict: Servers response if the request is successful.

        Raises:
            RuntimeError: If the API request fails.
        """
        logger.info("Testing connectivity to Hitachi API by fetching servers.\n")
        try:
            result = self.get("compute/servers")
            logger.info(
                "Successfully connected to Hitachi API. Servers list retrieved.\n"
            )
            return result
        except Exception as e:
            logger.error("Failed to connect to Hitachi API: %s\n", e)
            raise RuntimeError(f"Failed to connect to Hitachi API: {str(e)}") from e
