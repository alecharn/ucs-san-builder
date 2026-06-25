#!/usr/bin/env python3

"""
This module defines the `NetappClient` class to interact with NetApp API.

Author:
    Adrien LECHARNY - January 2026
"""

# Standard library imports
import json
import sys

# Third-party library imports
import requests
import urllib3

# Local application imports
from base_logger import logger

# Disable SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

##############################################################################
#                            NetappClient class                              #
##############################################################################


class NetappClient:
    """
    A class to interact with the NetApp API.
    """

    def __init__(self, netapp_ip_address, netapp_username, netapp_password):
        """
        Initialize the NetApp client with a minimal configuration.

        Args:
            netapp_ip_address (str): NetApp IP address.
            username (str): Username for basic auth.
            password (str): Password for basic auth.

        Behavior:
            - Base URL is normalized and '/api' is appended for all requests.
        """
        # Simple approach: assume host is an IP address and use https
        self.base_url = f"https://{netapp_ip_address}"
        self.api_base = f"{self.base_url}/api"

        self.username = netapp_username
        self.password = netapp_password
        self.session = requests.Session()
        self.session.auth = (self.username, self.password)
        self.session.verify = False  # Disable SSL verification

        # Track last response details for logging in higher-level methods
        self.last_status_code = None
        self.last_response_json = None

        # Job polling configuration
        self.job_poll_interval = 2  # seconds
        self.job_poll_max_attempts = 30  # max 60 seconds total

        logger.info(
            "NetApp client initialized with IP address %s.\n", netapp_ip_address
        )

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
            sys.exit(1)

    def poll_job(self, job_uuid):
        """
        Poll a NetApp async job until it completes or times out.

        Args:
            job_uuid (str): The UUID of the job to poll.

        Returns:
            dict: The final job state response.

        Raises:
            RuntimeError: If job fails or exceeds max poll attempts.
        """
        import time

        logger.info("Polling job %s for completion.\n", job_uuid)
        endpoint = f"cluster/jobs/{job_uuid}"

        for attempt in range(1, self.job_poll_max_attempts + 1):
            try:
                job_state = self.get(endpoint)
                state = job_state.get("state", "UNKNOWN")
                logger.debug("Job %s attempt %d: state=%s\n", job_uuid, attempt, state)

                # Check if job is complete
                if state == "success":
                    logger.info("Job %s completed successfully.\n", job_uuid)
                    return job_state
                elif state == "failure":
                    error_msg = job_state.get("message", "Unknown error")
                    logger.error("Job %s failed: %s.\n", job_uuid, error_msg)
                    raise RuntimeError(f"Job {job_uuid} failed: {error_msg}")
                elif state in ["running", "queued"]:
                    # Still running, wait and retry
                    time.sleep(self.job_poll_interval)
                    continue
                else:
                    logger.warning("Job %s in unexpected state: %s\n", job_uuid, state)
                    time.sleep(self.job_poll_interval)
                    continue

            except requests.exceptions.RequestException as e:
                logger.error("Failed to poll job %s: %s.\n", job_uuid, e)
                raise

        # Max attempts exceeded
        raise RuntimeError(
            f"Job {job_uuid} did not complete within {self.job_poll_max_attempts * self.job_poll_interval} seconds."
        )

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
        logger.debug("Sending POST request to URL: %s.\n", url)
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
                    # ONTAP REST API error format: {"error": {"message": "...", "code": "..."}}
                    err_obj = self.last_response_json.get("error")
                    if isinstance(err_obj, dict) and err_obj.get("message"):
                        code = err_obj.get("code")
                        error_msg = (
                            f"{err_obj['message']} (code={code})"
                            if code
                            else err_obj["message"]
                        )
                    elif self.last_response_json.get("message"):
                        error_msg = self.last_response_json["message"]
                logger.error(
                    "POST request returned error for %s: %s. Response body: %s\n",
                    url,
                    error_msg,
                    self.last_response_json,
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

    def create_initiator_group(
        self, name, svm_name, os_type, protocol="mixed", initiators=None
    ):
        """
        Create a SAN initiator group (igroup).

        Args:
            name (str): Igroup name.
            svm_name (str): SVM name (storage virtual machine).
            os_type (str): Host OS type (e.g., 'vmware').
            protocol (str): Protocol type (e.g., 'mixed', 'fcp'). Default is 'mixed'.
            initiators (list[str] | list[dict] | None): List of WWPN strings or dicts with 'name'.

        Returns:
            dict: API response JSON.
        """
        if initiators is None:
            initiators = []

        logger.info(
            "Creating initiator group '%s' on SVM '%s' for OS type '%s'. Following initiators will be added to the igroup: %s\n",
            name,
            svm_name,
            os_type,
            initiators,
        )

        # Normalize initiators into required shape for the NetApp API
        # The API expects each initiator to be a dict with a 'name' key
        norm_initiators = []
        for ini in initiators:
            # If initiator is already a dict with 'name' key, use it directly
            if isinstance(ini, dict) and "name" in ini:
                norm_initiators.append({"name": ini["name"]})
            # If initiator is a string (WWPN), wrap it in the expected dict format
            elif isinstance(ini, str):
                norm_initiators.append({"name": ini})
            # Skip any initiators that don't match expected formats

        payload = {
            "name": name,
            "svm": {"name": svm_name},
            "os_type": os_type,
            "protocol": protocol,
            "initiators": norm_initiators,
        }

        endpoint = "protocols/san/igroups"
        logger.debug("Endpoint Request: %s\nPayload: %s.\n", endpoint, payload)
        result = self.post(endpoint, payload)
        # Log array response status code and payload
        logger.info("Array responded with status code: %s.\n", self.last_status_code)
        logger.debug("Array response payload: %s.\n", result)

        # Check for error response from post()
        if isinstance(result, dict) and "status_code" in result:
            status = result.get("status_code")
            if isinstance(status, int) and status >= 400:
                error_msg = result.get("error", f"HTTP {status}")
                logger.error("Failed to create initiator group: %s.\n", error_msg)
                raise RuntimeError(
                    f"Failed to create initiator group '{name}': {error_msg}"
                )

        # If response is async (202 Accepted), poll the job for completion
        if self.last_status_code == 202 and isinstance(result, dict):
            job_info = result.get("job")
            if isinstance(job_info, dict):
                job_uuid = job_info.get("uuid")
                if job_uuid:
                    logger.info(
                        "Detected async job %s, polling for completion.\n", job_uuid
                    )
                    try:
                        job_result = self.poll_job(job_uuid)
                        logger.info(
                            "Successfully created initiator group '%s' (job %s completed).\n",
                            name,
                            job_uuid,
                        )
                        # Return job result to caller
                        return job_result
                    except RuntimeError as e:
                        logger.error(
                            "Initiator group creation failed during job execution: %s.\n",
                            e,
                        )
                        raise

        logger.info("Successfully created initiator group '%s'.\n", name)
        return result

    def map_initiator_group_to_existing_lun(
        self, lun_name, initiator_group_name, svm_name, lun_uuid=None
    ):
        """
        Map an existing initiator group to an existing LUN.

        Args:
            lun_name (str): Name (path) of the LUN to map.
            initiator_group_name (str): Name of the initiator group.
            svm_name (str): Name of the SVM (storage virtual machine).
            lun_uuid (str, optional): UUID of the LUN. When provided, the LUN is
                referenced by UUID (more reliable than name/path).

        Returns:
            dict: API response JSON containing the mapping details.

        Raises:
            RuntimeError: If mapping fails or job polling times out.
        """
        logger.info(
            "Mapping initiator group '%s' to LUN '%s' (uuid=%s) on SVM '%s'.\n",
            initiator_group_name,
            lun_name,
            lun_uuid,
            svm_name,
        )

        # Prefer UUID reference when available; fall back to name/path otherwise.
        if lun_uuid:
            lun_ref = {"uuid": lun_uuid}
        else:
            lun_ref = {"name": lun_name}

        payload = {
            "lun": lun_ref,
            "igroup": {"name": initiator_group_name},
            "svm": {"name": svm_name},
        }

        endpoint = "protocols/san/lun_maps"

        logger.debug("Endpoint Request: %s\nPayload: %s.\n", endpoint, payload)

        result = self.post(endpoint, payload)

        # Log array response status code and payload
        logger.info("Array responded with status code: %s.\n", self.last_status_code)
        # logger.debug("Array response payload: %s.\n", result)

        # Check for error response from post()
        if isinstance(result, dict) and "status_code" in result:
            status = result.get("status_code")
            if isinstance(status, int) and status >= 400:
                error_msg = result.get("error", f"HTTP {status}")
                logger.error("Failed to map initiator group to LUN: %s.\n", error_msg)
                raise RuntimeError(f"Failed to map initiator group to LUN: {error_msg}")

        # If response is async (202 Accepted), poll the job for completion
        if self.last_status_code == 202 and isinstance(result, dict):
            job_info = result.get("job")
            if isinstance(job_info, dict):
                job_uuid = job_info.get("uuid")
                if job_uuid:
                    logger.info(
                        "Detected async job %s, polling for completion.\n", job_uuid
                    )
                    try:
                        job_result = self.poll_job(job_uuid)
                        logger.info(
                            "Successfully mapped initiator group to LUN (job %s completed).\n",
                            job_uuid,
                        )
                        # Return job result to caller
                        return job_result
                    except RuntimeError as e:
                        logger.error(
                            "LUN mapping failed during job execution: %s.\n", e
                        )
                        raise

        logger.info("Successfully mapped initiator group to LUN.\n")
        return result

    def fetch_all_svm_and_lun(self):
        """
        Fetch all SVMs and LUNs from the NetApp storage system.

        Returns:
            dict: A dictionary containing both SVMs and LUNs with the following structure:
                {
                    "svms": [
                        {
                            "name": "svm-name",
                            "uuid": "svm-uuid-string"
                        },
                        ...
                    ],
                    "luns": [
                        {
                            "lun_name": "/vol/volume_name/lun_name",
                            "lun_uuid": "uuid-string",
                            "svm_name": "svm-name",
                            "svm_uuid": "svm-uuid-string"
                        },
                        ...
                    ]
                }

        Raises:
            RuntimeError: If the API request fails.
        """
        logger.info("Fetching all SVMs and LUNs from NetApp storage system.\n")

        endpoint = "storage/luns"
        query_params = {
            "fields": "svm,location,os_type,space,status,qos_policy,consistency_group",
            "status.container_state": "online",
            "max_records": "1000",
        }

        # Build query string
        query_string = "&".join(f"{k}={v}" for k, v in query_params.items())
        full_endpoint = f"{endpoint}?{query_string}"

        logger.debug("Fetching LUNs from endpoint: %s\n", full_endpoint)

        try:
            result = self.get(full_endpoint)
            # logger.debug("API response: %s\n", result)

        except Exception as e:
            logger.error("Failed to fetch LUNs: %s\n", e)
            raise RuntimeError(f"Failed to fetch LUNs: {str(e)}") from e

        # Parse and extract the relevant data
        lun_list = []
        svm_dict = {}  # Dictionary to track unique SVMs by UUID

        if isinstance(result, dict) and "records" in result:
            for lun_record in result["records"]:
                lun_entry = {
                    "lun_name": lun_record.get("name", ""),
                    "lun_uuid": lun_record.get("uuid", ""),
                    "svm_name": lun_record.get("svm", {}).get("name", ""),
                    "svm_uuid": lun_record.get("svm", {}).get("uuid", ""),
                }
                lun_list.append(lun_entry)
                # logger.debug("Added LUN to list: %s\n", lun_entry)

                # Extract unique SVMs
                svm_uuid = lun_entry.get("svm_uuid")
                svm_name = lun_entry.get("svm_name")
                if svm_uuid and svm_name and svm_uuid not in svm_dict:
                    svm_dict[svm_uuid] = {"name": svm_name, "uuid": svm_uuid}
                    logger.debug(
                        "Added SVM to list: name=%s, uuid=%s\n", svm_name, svm_uuid
                    )

        # Convert SVM dict to list
        svm_list = list(svm_dict.values())

        logger.info(
            "Successfully fetched %d SVMs and %d LUNs from NetApp storage system.\n",
            len(svm_list),
            len(lun_list),
        )
        logger.debug("SVM list: %s\n", svm_list)
        logger.debug("LUN list: %s\n", lun_list)

        return {"svms": svm_list, "luns": lun_list}

    def fetch_all_lun(self):
        """
        Fetch all LUNs from the NetApp storage system.

        Deprecated: Use fetch_all_svm_and_lun() instead which returns both SVMs and LUNs.

        Returns:
            list: A list of dictionaries with the following structure:
                [
                    {
                        "lun_name": "/vol/volume_name/lun_name",
                        "lun_uuid": "uuid-string",
                        "svm_name": "svm-name",
                        "svm_uuid": "svm-uuid-string"
                    },
                    ...
                ]

        Raises:
            RuntimeError: If the API request fails.
        """
        logger.warning(
            "fetch_all_lun() is deprecated. Use fetch_all_svm_and_lun() instead.\n"
        )
        result = self.fetch_all_svm_and_lun()
        return result["luns"]

    def create_lun_with_initiator_group(
        self, name, svm_name, lun_count, capacity_per_lun_gib, os_type, igroup_name
    ):
        """
        Create one or more SAN LUNs and map them to an existing initiator group.

        Parameters (required):
            name (str): Application/LUN set name.
            svm_name (str): Storage VM name.
            lun_count (int): Number of LUNs to create.
            capacity_per_lun_gib (int | float): Capacity per LUN, in GiB.
            os_type (str): Host operating system (e.g., 'vmware', 'windows', 'linux').
            igroup_name (str): Name of the existing initiator group to map.

        Behavior:
            - Constructs an application payload aligned with misc/payload_lun.json
            - Computes total size in bytes as capacity_per_lun_gib * lun_count
            - Uses storage service 'extreme' by default
            - Posts to the ONTAP REST endpoint 'application/applications'

        Returns:
            dict: The JSON response from the API.
        """

        # Normalize/validate numeric inputs
        try:
            lc = int(lun_count)
        except (TypeError, ValueError):
            logger.error("Invalid 'lun_count': %s. It must be an integer.\n", lun_count)
            raise

        try:
            size_gib = float(capacity_per_lun_gib)
        except (TypeError, ValueError):
            logger.error(
                "Invalid 'capacity_per_lun_gib': %s. It must be a number.\n",
                capacity_per_lun_gib,
            )
            raise

        # Convert GiB to bytes; total_size represents aggregate capacity
        total_size_bytes = int(size_gib * (1024**3) * lc)

        payload = {
            "name": name,
            "smart_container": True,
            "svm": {"name": svm_name},
            "san": {
                "os_type": os_type,
                "application_components": [
                    {
                        "name": name,
                        "total_size": total_size_bytes,
                        "lun_count": lc,
                        "igroup_name": igroup_name,
                        "storage_service": {"name": "extreme"},
                    }
                ],
                "protection_type": {"remote_rpo": "none"},
            },
        }

        endpoint = "application/applications"

        logger.info(
            "Creating SAN LUN application '%s' on SVM '%s' (count=%s, per_lun_gib=%s, os=%s, igroup=%s).\n",
            name,
            svm_name,
            lc,
            size_gib,
            os_type,
            igroup_name,
        )

        logger.debug("Endpoint Request: %s\nPayload: %s.\n", endpoint, payload)

        result = self.post(endpoint, payload)

        # Log array response status code and payload
        logger.info("Array responded with status code: %s.\n", self.last_status_code)
        logger.debug("Array response payload: %s.\n", result)

        # Check for error response from post()
        if isinstance(result, dict) and "status_code" in result:
            status = result.get("status_code")
            if isinstance(status, int) and status >= 400:
                error_msg = result.get("error", f"HTTP {status}")
                logger.error("Failed to create LUN application: %s.\n", error_msg)
                raise RuntimeError(
                    f"Failed to create LUN application '{name}': {error_msg}"
                )

        # If response is async (202 Accepted), poll the job for completion
        if self.last_status_code == 202 and isinstance(result, dict):
            job_info = result.get("job")
            if isinstance(job_info, dict):
                job_uuid = job_info.get("uuid")
                if job_uuid:
                    logger.info(
                        "Detected async job %s, polling for completion.\n", job_uuid
                    )
                    try:
                        job_result = self.poll_job(job_uuid)
                        logger.info(
                            "Successfully created LUN application '%s' (job %s completed).\n",
                            name,
                            job_uuid,
                        )
                        # Return job result to caller
                        return job_result
                    except RuntimeError as e:
                        logger.error(
                            "LUN application creation failed during job execution: %s.\n",
                            e,
                        )
                        raise

        logger.info("Successfully created LUN application '%s'.\n", name)
        return result

    # Method to test connectivity to the NetApp API by fetching cluster information
    def test_connectivity(self):
        """
        Test connectivity to the NetApp API by fetching cluster information.

        Returns:
            dict: Cluster information if the request is successful.

        Raises:
            RuntimeError: If the API request fails.
        """
        logger.info(
            "Testing connectivity to NetApp API by fetching cluster information.\n"
        )
        endpoint = "cluster"

        try:
            result = self.get(endpoint)
            logger.info(
                "Successfully connected to NetApp API. Cluster information retrieved.\n"
            )
            return result

        except Exception as e:
            logger.error("Failed to connect to NetApp API: %s\n", e)
            raise RuntimeError(f"Failed to connect to NetApp API: {str(e)}") from e
