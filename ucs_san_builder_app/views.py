from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import ensure_csrf_cookie
from .models import MDS, Intersight, Storage, Deployment
import json
import sys
import tempfile
import os
from pathlib import Path
import logging

# Get logger
logger = logging.getLogger(__name__)


# ===========================================================================
# HELPERS — client factories & utilities
# ===========================================================================


def get_intersight_client(account_id):
    """Build an authenticated ``IntersightClient`` for a stored account.

    If the account holds the private key as text (rather than a file), the
    text is written to a temporary ``.pem`` file because the Intersight SDK
    requires a path. The caller is responsible for removing that temp file
    via :func:`_cleanup_temp_file`.

    Args:
        account_id: Primary key of the :class:`Intersight` row.

    Returns:
        tuple ``(client, temp_file_created, private_key_path)`` where
        ``client`` is the initialized ``IntersightClient``,
        ``temp_file_created`` is ``True`` when a temp file was written,
        and ``private_key_path`` is the path to the key (temp or stored).

    Raises:
        Http404: the account does not exist.
        FileNotFoundError: the bundled ``device_classes`` folder is missing.
        ImportError: ``IntersightClient`` cannot be imported.
        ValueError: the account has neither a key file nor key text.
    """
    from django.shortcuts import get_object_or_404

    # Get the Intersight account
    account = get_object_or_404(Intersight, id=account_id)

    # Setup path to device_classes
    current_dir = Path(__file__).resolve().parent
    project_root = current_dir.parent
    device_classes_path = project_root / "device_classes"

    if not device_classes_path.exists():
        raise FileNotFoundError(
            f"device_classes directory not found at {device_classes_path}"
        )

    if str(device_classes_path) not in sys.path:
        sys.path.insert(0, str(device_classes_path))

    try:
        from intersight_client_class import IntersightClient
    except ImportError as ie:
        raise ImportError(f"Failed to import IntersightClient: {str(ie)}")

    # Handle private key
    if account.private_key_file:
        private_key_path = account.private_key_file
        temp_file_created = False
    elif account.private_key_text:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".pem", delete=False) as f:
            f.write(account.private_key_text)
            private_key_path = f.name
        temp_file_created = True
    else:
        raise ValueError("No private key configured for this Intersight account")

    # Create and return client
    client = IntersightClient(
        intersight_key_id=account.key_id,
        intersight_secret_key_path=private_key_path,
        intersight_url=account.url,
    )

    return client, temp_file_created, private_key_path


def get_mds_client(device_id):
    """Build an ``MdsClient`` for the given MDS switch using stored credentials.

    Args:
        device_id: Primary key of the :class:`MDS` row.

    Returns:
        An initialized ``MdsClient`` ready to issue NX-API calls.

    Raises:
        Http404: the device does not exist.
        FileNotFoundError: the bundled ``device_classes`` folder is missing.
        ImportError: ``MdsClient`` cannot be imported.
    """
    from django.shortcuts import get_object_or_404

    # Get the MDS device
    device = get_object_or_404(MDS, id=device_id)

    # Setup path to device_classes
    current_dir = Path(__file__).resolve().parent
    project_root = current_dir.parent
    device_classes_path = project_root / "device_classes"

    if not device_classes_path.exists():
        raise FileNotFoundError(
            f"device_classes directory not found at {device_classes_path}"
        )

    if str(device_classes_path) not in sys.path:
        sys.path.insert(0, str(device_classes_path))

    try:
        from mds_client_class import MdsClient
    except ImportError as ie:
        raise ImportError(f"Failed to import MdsClient: {str(ie)}")

    # Create and return client
    client = MdsClient(
        mds_ip_address=device.ip_address,
        mds_username=device.username,
        mds_password=device.password,
    )

    return client


def _cleanup_temp_file(path):
    """Best-effort removal of a temporary file.

    A no-op when ``path`` is falsy. Any :class:`OSError` (e.g. the file is
    already gone, permission denied) is logged at WARNING and swallowed so
    cleanup never masks the original exception path.
    """
    if not path:
        return
    try:
        os.unlink(path)
    except OSError as exc:
        logger.warning("Failed to remove temp file %s: %s", path, exc)


# ===========================================================================
# PAGE VIEWS — server-rendered HTML pages
# ===========================================================================


def home(request):
    """Render the landing page.

    HTTP: ``GET /`` → ``text/html`` (template ``home.html``).
    """
    return render(request, "ucs_san_builder_html/home.html")


def device_list(request):
    """Render the MDS device management page.

    HTTP: ``GET /devices/`` → ``text/html`` (template ``device_list.html``).
    Context: ``devices`` = all :class:`MDS` rows ordered by
    ``display_order`` then newest first.
    """
    devices = MDS.objects.all().order_by("display_order", "-created_at")
    return render(
        request, "ucs_san_builder_html/device_list.html", {"devices": devices}
    )


def intersight_list(request):
    """Render the Intersight account management page.

    HTTP: ``GET /intersight/`` → ``text/html`` (template
    ``intersight_list.html``). Context: ``accounts`` = all
    :class:`Intersight` rows ordered by ``display_order`` then newest first.
    """
    accounts = Intersight.objects.all().order_by("display_order", "-created_at")
    return render(
        request, "ucs_san_builder_html/intersight_list.html", {"accounts": accounts}
    )


def storage_list(request):
    """Render the storage array management page.

    HTTP: ``GET /storage/`` → ``text/html`` (template ``storage_list.html``).
    Context: ``storage_arrays`` = all :class:`Storage` rows ordered by
    ``display_order`` then newest first.
    """
    storage_arrays = Storage.objects.all().order_by("display_order", "-created_at")
    return render(
        request,
        "ucs_san_builder_html/storage_list.html",
        {"storage_arrays": storage_arrays},
    )


@ensure_csrf_cookie
def build(request):
    """Render the Build / Deploy page and seed a CSRF cookie.

    HTTP: ``GET /build/`` → ``text/html`` (template ``build.html``).
    Decorated with ``@ensure_csrf_cookie`` so the in-page JavaScript can
    issue authenticated POSTs.
    Context: ``mds_devices`` and ``intersight_accounts`` ordered by name.
    """
    mds_devices = MDS.objects.all().order_by("name")
    intersight_accounts = Intersight.objects.all().order_by("name")
    return render(
        request,
        "ucs_san_builder_html/build.html",
        {"mds_devices": mds_devices, "intersight_accounts": intersight_accounts},
    )


def deploy_progress(request):
    """Render the deployment-progress page.

    HTTP: ``GET /deploy-progress/`` → ``text/html`` (template
    ``deploy_progress.html``).
    """
    return render(request, "ucs_san_builder_html/deploy_progress.html")


# ===========================================================================
# MDS SWITCHES — CRUD, reorder, connectivity, detail
# ===========================================================================


@require_http_methods(["POST"])
def device_reorder(request):
    """Persist a new display order for MDS devices.

    HTTP: ``POST /api/devices/reorder/``.
    Body (JSON): ``{"order": [device_id, ...]}`` — the position of each id
    in the list becomes its ``display_order``.
    Returns: ``{"success": true}`` on success,
    ``{"success": false, "error": str}`` (400) on failure.
    """
    try:
        data = json.loads(request.body)
        order = data.get("order", [])

        for index, device_id in enumerate(order):
            MDS.objects.filter(id=device_id).update(display_order=index)

        return JsonResponse({"success": True})
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=400)


@require_http_methods(["POST"])
def device_create(request):
    """Create an MDS device.

    HTTP: ``POST /api/devices/create/``.
    Body (JSON): required ``name``, ``ip_address``, ``username``,
    ``password``; optional ``model``, ``fabric`` (default ``"A"``),
    ``description``, ``default_zoneset``, ``is_default_for_fabric``.
    Newly created devices are always ``is_active=True``.
    Returns: ``{"success": true, "device": {id, name, ip_address,
    username, description, is_active}}`` on success; 400/500 with an
    ``error`` field on validation or server failure.
    """
    try:
        data = json.loads(request.body)

        # Validate required fields
        required_fields = ["name", "ip_address", "username", "password"]
        for field in required_fields:
            if not data.get(field):
                return JsonResponse(
                    {
                        "success": False,
                        "error": f"{field.replace('_', ' ').title()} is required",
                    },
                    status=400,
                )

        # Create the device (always active when created)
        device = MDS.objects.create(
            name=data["name"],
            model=data.get("model", ""),
            ip_address=data["ip_address"],
            username=data["username"],
            password=data["password"],
            fabric=data.get("fabric", "A"),
            description=data.get("description", ""),
            default_zoneset=data.get("default_zoneset", ""),
            is_default_for_fabric=data.get("is_default_for_fabric", False),
            is_active=True,
        )

        return JsonResponse(
            {
                "success": True,
                "device": {
                    "id": device.id,
                    "name": device.name,
                    "ip_address": device.ip_address,
                    "username": device.username,
                    "description": device.description,
                    "is_active": device.is_active,
                },
            }
        )

    except json.JSONDecodeError:
        return JsonResponse(
            {"success": False, "error": "Invalid JSON data"}, status=400
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["POST", "PUT"])
def device_update(request, device_id):
    """Update an existing MDS device.

    HTTP: ``POST|PUT /api/devices/<int:device_id>/update/``.
    Body shape is identical to :func:`device_create` (same required
    fields). ``is_active`` is preserved; ``is_default_for_fabric``
    defaults to ``False`` if omitted.
    Returns: ``{"success": true, "device": {...}}`` on success;
    404 if the device does not exist; 400/500 on errors.
    """
    try:
        device = get_object_or_404(MDS, id=device_id)
        data = json.loads(request.body)

        # Validate required fields
        required_fields = ["name", "ip_address", "username", "password"]
        for field in required_fields:
            if not data.get(field):
                return JsonResponse(
                    {
                        "success": False,
                        "error": f"{field.replace('_', ' ').title()} is required",
                    },
                    status=400,
                )

        # Update the device
        device.name = data["name"]
        device.model = data.get("model", "")
        device.ip_address = data["ip_address"]
        device.username = data["username"]
        device.password = data["password"]
        device.fabric = data.get("fabric", device.fabric)
        device.description = data.get("description", "")
        device.default_zoneset = data.get("default_zoneset", "")
        device.is_default_for_fabric = data.get("is_default_for_fabric", False)
        device.save()

        return JsonResponse(
            {
                "success": True,
                "device": {
                    "id": device.id,
                    "name": device.name,
                    "ip_address": device.ip_address,
                    "username": device.username,
                    "description": device.description,
                    "is_active": device.is_active,
                },
            }
        )

    except json.JSONDecodeError:
        return JsonResponse(
            {"success": False, "error": "Invalid JSON data"}, status=400
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["DELETE"])
def device_delete(request, device_id):
    """Delete an MDS device.

    HTTP: ``DELETE /api/devices/<int:device_id>/delete/``.
    Returns: ``{"success": true, "message": str}``; 404 if missing.
    """
    try:
        device = get_object_or_404(MDS, id=device_id)
        device_name = device.name
        device.delete()

        return JsonResponse(
            {"success": True, "message": f'Device "{device_name}" deleted successfully'}
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["POST"])
def device_test_connectivity(request, device_id):
    """Test NX-API reachability and refresh cached state.

    HTTP: ``POST /api/devices/<int:device_id>/test-connectivity/``.
    On success calls ``show version`` and ``show zone active`` to refresh
    ``software_version``, ``chassis_id`` and ``active_zones``, then
    persists ``is_connected=True``. On failure persists
    ``is_connected=False`` and ``active_zones=[]``. Always returns 200 so
    the frontend can render the error inline.
    Returns: ``{"success": true, "result": "connected", "zones_count": int}``
    or ``{"success": false, "error": str}``.
    """
    try:
        device = get_object_or_404(MDS, id=device_id)
        client = get_mds_client(device_id)
        result = client.confirm_connectivity()
        device.is_connected = True

        # Parse version info from show version response
        try:
            version_body = (
                result.get("ins_api", {})
                .get("outputs", {})
                .get("output", {})
                .get("body", {})
            )
            if isinstance(version_body, dict):
                device.software_version = version_body.get(
                    "sys_ver_str", ""
                ) or version_body.get("kickstart_ver_str", "")
                device.chassis_id = version_body.get("chassis_id", "")
        except Exception as ver_error:
            logger.warning(
                "Connected to MDS '%s' but failed to parse version info: %s",
                device.name,
                str(ver_error),
            )

        # Also poll active zones on successful connectivity
        try:
            active_zones = client.show_zone_active()
            device.active_zones = active_zones if active_zones else []
        except Exception as zone_error:
            logger.warning(
                "Connected to MDS '%s' but failed to fetch active zones: %s",
                device.name,
                str(zone_error),
            )
            device.active_zones = []

        device.save(
            update_fields=[
                "is_connected",
                "active_zones",
                "software_version",
                "chassis_id",
            ]
        )
        return JsonResponse(
            {
                "success": True,
                "result": "connected",
                "zones_count": len(device.active_zones),
            }
        )
    except Exception as e:
        try:
            device = MDS.objects.get(id=device_id)
            device.is_connected = False
            device.active_zones = []
            device.save(update_fields=["is_connected", "active_zones"])
        except MDS.DoesNotExist:
            pass
        return JsonResponse({"success": False, "error": str(e)}, status=200)


@require_http_methods(["GET"])
def device_detail(request, device_id):
    """Return detailed information about an MDS device.

    HTTP: ``GET /api/devices/<int:device_id>/detail/``.
    Returns: ``{"success": true, "device": {id, name, model, ip_address,
    fabric, description, default_zoneset, is_connected,
    is_default_for_fabric, software_version, chassis_id, active_zones,
    created_at, updated_at}}``. 404 if the device does not exist; 500 on
    errors. Credentials are never serialized.
    """
    try:
        device = get_object_or_404(MDS, id=device_id)
        return JsonResponse(
            {
                "success": True,
                "device": {
                    "id": device.id,
                    "name": device.name,
                    "model": device.model or "",
                    "ip_address": device.ip_address,
                    "fabric": device.fabric,
                    "description": device.description or "",
                    "default_zoneset": device.default_zoneset or "",
                    "is_connected": device.is_connected,
                    "is_default_for_fabric": device.is_default_for_fabric,
                    "software_version": device.software_version or "",
                    "chassis_id": device.chassis_id or "",
                    "active_zones": device.active_zones or [],
                    "created_at": device.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "updated_at": device.updated_at.strftime("%Y-%m-%d %H:%M:%S"),
                },
            }
        )
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


# ===========================================================================
# INTERSIGHT ACCOUNTS — CRUD, reorder, connectivity
# ===========================================================================


@require_http_methods(["POST"])
def intersight_create(request):
    """Create an Intersight account.

    HTTP: ``POST /api/intersight/create/``.
    Body (JSON): required ``name``, ``key_id``, ``private_key_text``.
    The connection URL is derived from ``deployment_mode``:
    ``"saas"`` → looked up in :data:`Intersight.SAAS_REGION_URLS` using
    ``saas_region`` (default ``"usa"``); anything else → built from
    ``appliance_fqdn`` (required, ``https://`` prepended if missing).
    Optional: ``description``, ``is_default_account``,
    ``default_organization``. Newly created accounts are ``is_active=True``.
    Returns: ``{"success": true, "account": {...public fields...}}``;
    400 on validation, 500 on errors. ``private_key_text`` is never
    returned in any response.
    """
    try:
        data = json.loads(request.body)

        # Validate required fields
        required_fields = ["name", "key_id"]
        for field in required_fields:
            if not data.get(field):
                return JsonResponse(
                    {
                        "success": False,
                        "error": f"{field.replace('_', ' ').title()} is required",
                    },
                    status=400,
                )

        # Validate that at least one private key method is provided
        if not data.get("private_key_text"):
            return JsonResponse(
                {"success": False, "error": "Private key content is required"},
                status=400,
            )

        # Determine URL from deployment mode
        deployment_mode = data.get("deployment_mode", "saas")
        saas_region = data.get("saas_region", "usa")

        if deployment_mode == "saas":
            url = Intersight.SAAS_REGION_URLS.get(saas_region, "https://intersight.com")
        else:
            # Appliance mode - require appliance_fqdn
            appliance_fqdn = data.get("appliance_fqdn", "").strip()
            if not appliance_fqdn:
                return JsonResponse(
                    {"success": False, "error": "Appliance FQDN is required"},
                    status=400,
                )
            # Build URL from FQDN
            if appliance_fqdn.startswith("https://"):
                url = appliance_fqdn
            else:
                url = f"https://{appliance_fqdn}"
            saas_region = ""

        # Create the account
        account = Intersight.objects.create(
            name=data["name"],
            key_id=data["key_id"],
            url=url,
            deployment_mode=deployment_mode,
            saas_region=saas_region,
            private_key_text=data["private_key_text"],
            description=data.get("description", ""),
            is_active=True,
            is_default_account=data.get("is_default_account", False),
            default_organization=data.get("default_organization", ""),
        )

        return JsonResponse(
            {
                "success": True,
                "account": {
                    "id": account.id,
                    "name": account.name,
                    "key_id": account.key_id,
                    "url": account.url,
                    "deployment_mode": account.deployment_mode,
                    "saas_region": account.saas_region,
                    "description": account.description,
                    "is_active": account.is_active,
                    "is_default_account": account.is_default_account,
                    "default_organization": account.default_organization,
                },
            }
        )

    except json.JSONDecodeError:
        return JsonResponse(
            {"success": False, "error": "Invalid JSON data"}, status=400
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["POST", "PUT"])
def intersight_update(request, account_id):
    """Update an existing Intersight account.

    HTTP: ``POST|PUT /api/intersight/<int:account_id>/update/``.
    Body shape is identical to :func:`intersight_create`. The URL is
    recomputed from ``deployment_mode``/``saas_region``/``appliance_fqdn``
    on every save.
    Returns: ``{"success": true, "account": {...}}``; 404 if missing;
    400/500 on errors.
    """
    try:
        account = get_object_or_404(Intersight, id=account_id)
        data = json.loads(request.body)

        # Validate required fields
        required_fields = ["name", "key_id"]
        for field in required_fields:
            if not data.get(field):
                return JsonResponse(
                    {
                        "success": False,
                        "error": f"{field.replace('_', ' ').title()} is required",
                    },
                    status=400,
                )

        # Validate that at least one private key method is provided
        if not data.get("private_key_text"):
            return JsonResponse(
                {"success": False, "error": "Private key content is required"},
                status=400,
            )

        # Determine URL from deployment mode
        deployment_mode = data.get("deployment_mode", "saas")
        saas_region = data.get("saas_region", "usa")

        if deployment_mode == "saas":
            url = Intersight.SAAS_REGION_URLS.get(saas_region, "https://intersight.com")
        else:
            # Appliance mode - require appliance_fqdn
            appliance_fqdn = data.get("appliance_fqdn", "").strip()
            if not appliance_fqdn:
                return JsonResponse(
                    {"success": False, "error": "Appliance FQDN is required"},
                    status=400,
                )
            # Build URL from FQDN
            if appliance_fqdn.startswith("https://"):
                url = appliance_fqdn
            else:
                url = f"https://{appliance_fqdn}"
            saas_region = ""

        # Update the account
        account.name = data["name"]
        account.key_id = data["key_id"]
        account.url = url
        account.deployment_mode = deployment_mode
        account.saas_region = saas_region
        account.private_key_text = data["private_key_text"]
        account.description = data.get("description", "")
        account.is_default_account = data.get("is_default_account", False)
        account.default_organization = data.get("default_organization", "")
        account.save()

        return JsonResponse(
            {
                "success": True,
                "account": {
                    "id": account.id,
                    "name": account.name,
                    "key_id": account.key_id,
                    "url": account.url,
                    "deployment_mode": account.deployment_mode,
                    "saas_region": account.saas_region,
                    "description": account.description,
                    "is_active": account.is_active,
                    "is_default_account": account.is_default_account,
                    "default_organization": account.default_organization,
                },
            }
        )

    except json.JSONDecodeError:
        return JsonResponse(
            {"success": False, "error": "Invalid JSON data"}, status=400
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["DELETE"])
def intersight_delete(request, account_id):
    """Delete an Intersight account.

    HTTP: ``DELETE /api/intersight/<int:account_id>/delete/``.
    Returns: ``{"success": true, "message": str}``; 404 if missing.
    """
    try:
        account = get_object_or_404(Intersight, id=account_id)
        account_name = account.name
        account.delete()

        return JsonResponse(
            {
                "success": True,
                "message": f'Account "{account_name}" deleted successfully',
            }
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["POST"])
def intersight_reorder(request):
    """Persist a new display order for Intersight accounts.

    HTTP: ``POST /api/intersight/reorder/``.
    Body (JSON): ``{"order": [account_id, ...]}``.
    Returns: ``{"success": true}``; 400 on errors.
    """
    try:
        data = json.loads(request.body)
        order = data.get("order", [])
        for index, account_id in enumerate(order):
            Intersight.objects.filter(id=account_id).update(display_order=index)
        return JsonResponse({"success": True})
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=400)


def intersight_test_connectivity(request, account_id):
    """Test API reachability for an Intersight account.

    HTTP: ``POST /api/intersight/<int:account_id>/test-connectivity/``.
    Calls ``IntersightClient.test_connectivity()`` and persists
    ``is_connected`` on the account row. Always returns 200 so the
    frontend can render the error inline.
    Returns: ``{"success": true, "result": "connected"}`` or
    ``{"success": false, "error": str}``.
    """
    temp_file_created = False
    temp_file_path = None
    try:
        account = get_object_or_404(Intersight, id=account_id)
        client, temp_file_created, temp_file_path = get_intersight_client(account_id)
        result = client.test_connectivity()
        if result:
            account.is_connected = True
            account.save(update_fields=["is_connected"])
            return JsonResponse({"success": True, "result": "connected"})
        else:
            account.is_connected = False
            account.save(update_fields=["is_connected"])
            return JsonResponse(
                {"success": False, "error": "Connection test failed"}, status=200
            )
    except Exception as e:
        try:
            account = Intersight.objects.get(id=account_id)
            account.is_connected = False
            account.save(update_fields=["is_connected"])
        except Intersight.DoesNotExist:
            pass
        return JsonResponse({"success": False, "error": str(e)}, status=200)
    finally:
        if temp_file_created and temp_file_path:
            import os

            try:
                os.unlink(temp_file_path)
            except OSError:
                pass


# ===========================================================================
# INTERSIGHT — data fetch (orgs, profiles, vHBAs)
# ===========================================================================


@require_http_methods(["GET"])
def get_orgs(request):
    """List organizations visible to an Intersight account (Basic Mode).

    HTTP: ``GET /api/build/get-orgs/?account_id=<id>``.
    Returns: ``{"success": true, "organizations": [...]}``; 400 if
    ``account_id`` is missing; 500 with ``error`` and ``details`` on
    failure.
    """
    temp_file_created = False
    temp_file_path = None

    try:
        account_id = request.GET.get("account_id")

        if not account_id:
            return JsonResponse(
                {"success": False, "error": "account_id parameter required"}, status=400
            )

        try:
            client, temp_file_created, temp_file_path = get_intersight_client(
                int(account_id)
            )
            organizations = client.fetch_all_organizations()

            return JsonResponse({"success": True, "organizations": organizations})

        finally:
            _cleanup_temp_file(temp_file_path if temp_file_created else None)

    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        return JsonResponse(
            {"success": False, "error": str(e), "details": error_details}, status=500
        )


@require_http_methods(["GET"])
def get_profiles(request):
    """List server profiles in an organization (Basic Mode).

    HTTP: ``GET /api/build/get-profiles/?account_id=<id>&org_id=<moid>``.
    Returns: ``{"success": true, "profiles": [...]}``; 400 if any query
    parameter is missing; 500 on failure.
    """
    try:
        account_id = request.GET.get("account_id")
        org_id = request.GET.get("org_id")

        if not account_id or not org_id:
            return JsonResponse(
                {
                    "success": False,
                    "error": "account_id and org_id parameters required",
                },
                status=400,
            )

        temp_file_created = False
        temp_file_path = None

        try:
            client, temp_file_created, temp_file_path = get_intersight_client(
                int(account_id)
            )
            profiles = client.fetch_all_server_profiles(org_id)

            return JsonResponse({"success": True, "profiles": profiles})

        finally:
            _cleanup_temp_file(temp_file_path if temp_file_created else None)

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["POST"])
def fetch_organizations(request, account_id):
    """List organizations visible to an Intersight account (Advanced Mode).

    HTTP: ``POST /api/build/fetch-organizations/<int:account_id>/`` (no
    body required).
    Returns: ``{"success": true, "organizations": [...]}`` or 500 with
    ``error`` and ``details``.
    """
    temp_file_created = False
    temp_file_path = None

    try:
        client, temp_file_created, temp_file_path = get_intersight_client(account_id)

        # Fetch organizations
        organizations = client.fetch_all_organizations()

        return JsonResponse({"success": True, "organizations": organizations})

    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        return JsonResponse(
            {
                "success": False,
                "error": f"Failed to fetch organizations: {str(e)}",
                "details": error_details,
            },
            status=500,
        )

    finally:
        _cleanup_temp_file(temp_file_path if temp_file_created else None)


@require_http_methods(["POST"])
def fetch_server_profiles(request, account_id):
    """List server profiles in an organization (Advanced Mode).

    HTTP: ``POST /api/build/fetch-server-profiles/<int:account_id>/``.
    Body (JSON): ``{"organization_moid": str}`` (required).
    Returns: ``{"success": true, "server_profiles": [...]}``;
    400 if the moid is missing; 500 on failure.
    """
    temp_file_created = False
    temp_file_path = None

    try:
        # Get request data
        data = json.loads(request.body)
        organization_moid = data.get("organization_moid")

        if not organization_moid:
            return JsonResponse(
                {"success": False, "error": "Organization moid is required"}, status=400
            )

        client, temp_file_created, temp_file_path = get_intersight_client(account_id)

        # Fetch server profiles
        server_profiles = client.fetch_all_server_profiles(organization_moid)

        return JsonResponse({"success": True, "server_profiles": server_profiles})

    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        return JsonResponse(
            {
                "success": False,
                "error": f"Failed to fetch server profiles: {str(e)}",
                "details": error_details,
            },
            status=500,
        )

    finally:
        _cleanup_temp_file(temp_file_path if temp_file_created else None)


@require_http_methods(["GET", "POST"])
def fetch_vhbas(request, account_id):
    """List vHBAs attached to a server profile.

    HTTP: ``GET|POST /api/intersight/<int:account_id>/vhbas/``.
    ``server_profile_moid`` is read from the query string for ``GET`` or
    from the JSON body for ``POST``.
    Returns: ``{"success": true, "vhbas": [...]}``; 400 if the moid is
    missing; 500 on failure.
    """
    temp_file_created = False
    temp_file_path = None

    try:
        server_profile_moid = None

        # Get server_profile_moid from either GET query params or POST body
        if request.method == "GET":
            server_profile_moid = request.GET.get("server_profile_moid")
        else:
            data = json.loads(request.body)
            server_profile_moid = data.get("server_profile_moid")

        if not server_profile_moid:
            return JsonResponse(
                {"success": False, "error": "Server profile moid is required"},
                status=400,
            )

        client, temp_file_created, temp_file_path = get_intersight_client(account_id)

        # Fetch vHBAs
        vhbas = client.fetch_vhba_from_server_profile_moid(server_profile_moid)

        return JsonResponse({"success": True, "vhbas": vhbas})

    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        return JsonResponse(
            {
                "success": False,
                "error": f"Failed to fetch vHBAs: {str(e)}",
                "details": error_details,
            },
            status=500,
        )

    finally:
        _cleanup_temp_file(temp_file_path if temp_file_created else None)


# ===========================================================================
# STORAGE ARRAYS — CRUD, reorder, list, connectivity
# ===========================================================================


@require_http_methods(["POST"])
def storage_reorder(request):
    """Persist a new display order for storage arrays.

    HTTP: ``POST /api/storage/reorder/``.
    Body (JSON): ``{"order": [storage_id, ...]}``.
    Returns: ``{"success": true}``; 400 on errors.
    """
    try:
        data = json.loads(request.body)
        order = data.get("order", [])
        for index, storage_id in enumerate(order):
            Storage.objects.filter(id=storage_id).update(display_order=index)
        return JsonResponse({"success": True})
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=400)


def storage_list_api(request):
    """Return active storage arrays with their WWPN data.

    HTTP: ``GET /api/storage/list/``.
    Returns: ``{"success": true, "storage_arrays": [{id, name, vendor,
    model, ip_address, wwpn_fabric_a, wwpn_fabric_b}, ...]}`` —
    ``is_active=False`` rows are filtered out. Credentials are not
    included.
    """
    try:
        storage_arrays = Storage.objects.filter(is_active=True).order_by("name")

        storage_data = [
            {
                "id": storage.id,
                "name": storage.name,
                "vendor": storage.vendor,
                "model": storage.model,
                "ip_address": storage.ip_address,
                "wwpn_fabric_a": storage.wwpn_fabric_a,
                "wwpn_fabric_b": storage.wwpn_fabric_b,
            }
            for storage in storage_arrays
        ]

        return JsonResponse({"success": True, "storage_arrays": storage_data})

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["POST"])
def storage_create(request):
    """Create a storage array.

    HTTP: ``POST /api/storage/create/``.
    Body (JSON): required ``name``, ``vendor``, ``ip_address``,
    ``username``, ``password``; optional ``model``, ``wwpn_fabric_a``,
    ``wwpn_fabric_b``, ``description``, ``default_svm``,
    ``storage_system_id``, ``is_default_storage_array``. New rows are
    ``is_active=True``.
    Returns: ``{"success": true, "storage": {...public fields...}}``;
    400 on validation; 500 on errors.
    """
    try:
        data = json.loads(request.body)

        # Validate required fields
        required_fields = ["name", "vendor", "ip_address", "username", "password"]
        for field in required_fields:
            if not data.get(field):
                return JsonResponse(
                    {
                        "success": False,
                        "error": f"{field.replace('_', ' ').title()} is required",
                    },
                    status=400,
                )

        # Create the storage array (always active when created)
        storage = Storage.objects.create(
            name=data["name"],
            vendor=data["vendor"],
            model=data.get("model", ""),
            ip_address=data["ip_address"],
            username=data["username"],
            password=data["password"],
            wwpn_fabric_a=data.get("wwpn_fabric_a", []),
            wwpn_fabric_b=data.get("wwpn_fabric_b", []),
            description=data.get("description", ""),
            default_svm=data.get("default_svm", ""),
            storage_system_id=data.get("storage_system_id", ""),
            is_default_storage_array=data.get("is_default_storage_array", False),
            is_active=True,
        )

        return JsonResponse(
            {
                "success": True,
                "storage": {
                    "id": storage.id,
                    "name": storage.name,
                    "vendor": storage.vendor,
                    "model": storage.model,
                    "ip_address": storage.ip_address,
                    "username": storage.username,
                    "description": storage.description,
                    "is_active": storage.is_active,
                },
            }
        )

    except json.JSONDecodeError:
        return JsonResponse(
            {"success": False, "error": "Invalid JSON data"}, status=400
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


def storage_detail(request, storage_id):
    """Return storage array details.

    HTTP: ``GET /api/storage/<int:storage_id>/``.
    Returns the full row minus ``password`` (and minus port defaults).
    404 if the array does not exist; 500 on errors.
    """
    try:
        storage = get_object_or_404(Storage, id=storage_id)

        return JsonResponse(
            {
                "id": storage.id,
                "name": storage.name,
                "vendor": storage.vendor,
                "model": storage.model,
                "ip_address": storage.ip_address,
                "username": storage.username,
                "wwpn_fabric_a": storage.wwpn_fabric_a,
                "wwpn_fabric_b": storage.wwpn_fabric_b,
                "description": storage.description,
                "default_svm": storage.default_svm,
                "is_default_storage_array": storage.is_default_storage_array,
                "is_active": storage.is_active,
            }
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["POST", "PUT"])
def storage_update(request, storage_id):
    """Update an existing storage array.

    HTTP: ``POST|PUT /api/storage/<int:storage_id>/update/``.
    Body shape mirrors :func:`storage_create` and additionally accepts
    ``default_fabric_a_ports`` / ``default_fabric_b_ports``. ``is_active``
    is preserved.
    Returns: ``{"success": true, "storage": {...}}``; 404 if missing;
    400/500 on errors.
    """
    try:
        storage = get_object_or_404(Storage, id=storage_id)
        data = json.loads(request.body)

        # Validate required fields
        required_fields = ["name", "vendor", "ip_address", "username", "password"]
        for field in required_fields:
            if not data.get(field):
                return JsonResponse(
                    {
                        "success": False,
                        "error": f"{field.replace('_', ' ').title()} is required",
                    },
                    status=400,
                )

        # Update the storage array
        storage.name = data["name"]
        storage.vendor = data["vendor"]
        storage.model = data.get("model", "")
        storage.ip_address = data["ip_address"]
        storage.username = data["username"]
        storage.password = data["password"]
        storage.wwpn_fabric_a = data.get("wwpn_fabric_a", [])
        storage.wwpn_fabric_b = data.get("wwpn_fabric_b", [])
        storage.description = data.get("description", "")
        storage.default_svm = data.get("default_svm", "")
        storage.storage_system_id = data.get("storage_system_id", "")
        storage.default_fabric_a_ports = data.get("default_fabric_a_ports", "")
        storage.default_fabric_b_ports = data.get("default_fabric_b_ports", "")
        storage.is_default_storage_array = data.get("is_default_storage_array", False)
        storage.save()

        return JsonResponse(
            {
                "success": True,
                "storage": {
                    "id": storage.id,
                    "name": storage.name,
                    "vendor": storage.vendor,
                    "model": storage.model,
                    "ip_address": storage.ip_address,
                    "username": storage.username,
                    "description": storage.description,
                    "is_active": storage.is_active,
                },
            }
        )

    except json.JSONDecodeError:
        return JsonResponse(
            {"success": False, "error": "Invalid JSON data"}, status=400
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["DELETE"])
def storage_delete(request, storage_id):
    """Delete a storage array.

    HTTP: ``DELETE /api/storage/<int:storage_id>/delete/``.
    Returns: ``{"success": true, "message": str}``; 404 if missing.
    """
    try:
        storage = get_object_or_404(Storage, id=storage_id)
        storage_name = storage.name
        storage.delete()

        return JsonResponse(
            {
                "success": True,
                "message": f'Storage array "{storage_name}" deleted successfully',
            }
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["POST"])
def storage_test_connectivity(request, storage_id):
    """Test reachability for a NetApp or Hitachi storage array.

    HTTP: ``POST /api/storage/<int:storage_id>/test-connectivity/``.
    Dispatches on ``storage.vendor`` and calls the vendor client's
    ``test_connectivity()``. Persists ``is_connected`` on the row.
    Unknown vendors short-circuit to a 200 error response.
    Returns: ``{"success": true, "result": "connected"}`` or
    ``{"success": false, "error": str}`` (always HTTP 200).
    """
    try:
        storage = get_object_or_404(Storage, id=storage_id)

        # Setup path to device_classes
        current_dir = Path(__file__).resolve().parent
        project_root = current_dir.parent
        device_classes_path = project_root / "device_classes"

        if str(device_classes_path) not in sys.path:
            sys.path.insert(0, str(device_classes_path))

        if storage.vendor == "NetApp":
            from netapp_client_class import NetappClient

            client = NetappClient(
                netapp_ip_address=storage.ip_address,
                netapp_username=storage.username,
                netapp_password=storage.password,
            )
            client.test_connectivity()

        elif storage.vendor == "Hitachi":
            from hitachi_client_class import HitachiClient

            client = HitachiClient(
                hitachi_ip_address=storage.ip_address,
                hitachi_username=storage.username,
                hitachi_password=storage.password,
            )
            client.test_connectivity()

        else:
            storage.is_connected = False
            storage.save(update_fields=["is_connected"])
            return JsonResponse(
                {"success": False, "error": f"Unsupported vendor: {storage.vendor}"},
                status=200,
            )

        storage.is_connected = True
        storage.save(update_fields=["is_connected"])
        return JsonResponse({"success": True, "result": "connected"})

    except Exception as e:
        try:
            storage = Storage.objects.get(id=storage_id)
            storage.is_connected = False
            storage.save(update_fields=["is_connected"])
        except Storage.DoesNotExist:
            pass
        return JsonResponse({"success": False, "error": str(e)}, status=200)


# ===========================================================================
# STORAGE — vendor data fetch (NetApp / Hitachi)
# ===========================================================================


@require_http_methods(["POST"])
def fetch_netapp_luns(request):
    """List SVMs and LUNs on a NetApp array.

    HTTP: ``POST /api/storage/fetch-netapp-luns/``.
    Body (JSON): ``{"storage_array_id": int}``.
    Returns: ``{"success": true, "svms": [...], "luns": [...]}``;
    400 on validation; 500 with traceback ``details`` on backend errors.
    """
    try:
        data = json.loads(request.body)

        # Get storage array ID
        storage_array_id = data.get("storage_array_id")
        if not storage_array_id:
            return JsonResponse(
                {"success": False, "error": "storage_array_id is required"},
                status=400,
            )

        # Get the storage array
        storage_array = get_object_or_404(Storage, id=storage_array_id)

        # Setup path to device_classes
        current_dir = Path(__file__).resolve().parent
        project_root = current_dir.parent
        device_classes_path = project_root / "device_classes"

        if not device_classes_path.exists():
            raise FileNotFoundError(
                f"device_classes directory not found at {device_classes_path}"
            )

        if str(device_classes_path) not in sys.path:
            sys.path.insert(0, str(device_classes_path))

        try:
            from netapp_client_class import NetappClient
        except ImportError as ie:
            raise ImportError(f"Failed to import NetappClient: {str(ie)}")

        # Initialize NetApp client
        client = NetappClient(
            netapp_ip_address=storage_array.ip_address,
            netapp_username=storage_array.username,
            netapp_password=storage_array.password,
        )

        # Fetch all SVMs and LUNs
        result = client.fetch_all_svm_and_lun()

        return JsonResponse(
            {
                "success": True,
                "svms": result.get("svms", []),
                "luns": result.get("luns", []),
            }
        )

    except json.JSONDecodeError:
        return JsonResponse(
            {"success": False, "error": "Invalid JSON data"}, status=400
        )

    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        logger.error("Error fetching LUNs: %s\n%s", str(e), error_details)
        return JsonResponse(
            {"success": False, "error": str(e), "details": error_details}, status=500
        )


@require_http_methods(["POST"])
def fetch_hitachi_volumes(request):
    """List servers, storage ports and volumes on a Hitachi array.

    HTTP: ``POST /api/storage/fetch-hitachi-volumes/``.
    Body (JSON): ``{"storage_array_id": int}``.
    Uses the array's stored ``storage_system_id`` for the Hitachi REST
    query.
    Returns: ``{"success": true, "servers": [...], "storage_ports": [...],
    "volumes": [...]}``; 400 on validation; 500 with ``details`` on
    backend errors.
    """
    try:
        data = json.loads(request.body)

        # Get storage array ID
        storage_array_id = data.get("storage_array_id")
        if not storage_array_id:
            return JsonResponse(
                {"success": False, "error": "storage_array_id is required"},
                status=400,
            )

        # Get the storage array
        storage_array = get_object_or_404(Storage, id=storage_array_id)

        # Setup path to device_classes
        current_dir = Path(__file__).resolve().parent
        project_root = current_dir.parent
        device_classes_path = project_root / "device_classes"

        if not device_classes_path.exists():
            raise FileNotFoundError(
                f"device_classes directory not found at {device_classes_path}"
            )

        if str(device_classes_path) not in sys.path:
            sys.path.insert(0, str(device_classes_path))

        try:
            from hitachi_client_class import HitachiClient
        except ImportError as ie:
            raise ImportError(f"Failed to import HitachiClient: {str(ie)}")

        # Initialize Hitachi client
        client = HitachiClient(
            hitachi_ip_address=storage_array.ip_address,
            hitachi_username=storage_array.username,
            hitachi_password=storage_array.password,
        )

        # Fetch all Hitachi details (servers, storage_ports, volumes)
        hitachi_details = client.fetch_all_hitachi_details(
            storage_system_id=storage_array.storage_system_id
        )

        return JsonResponse(
            {
                "success": True,
                "servers": hitachi_details.get("servers", []),
                "storage_ports": hitachi_details.get("storage_ports", []),
                "volumes": hitachi_details.get("volumes", []),
            }
        )

    except json.JSONDecodeError:
        return JsonResponse(
            {"success": False, "error": "Invalid JSON data"}, status=400
        )

    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        logger.error("Error fetching Hitachi volumes: %s\n%s", str(e), error_details)
        return JsonResponse(
            {"success": False, "error": str(e), "details": error_details}, status=500
        )


# ===========================================================================
# BUILD — defaults for selectors
# ===========================================================================


@require_http_methods(["GET"])
def get_default_intersight(request):
    """Return the Intersight account flagged as default.

    HTTP: ``GET /api/build/get-default-intersight/``.
    Used by the Basic Mode wizard to pre-select an account.
    Returns: ``{"success": true, "account_id": int, "account_name": str,
    "default_organization": str}``; 404 if no default is configured;
    500 on errors.
    """
    try:
        default_account = Intersight.objects.filter(is_default_account=True).first()

        if not default_account:
            return JsonResponse(
                {"success": False, "error": "No default Intersight account found"},
                status=404,
            )

        return JsonResponse(
            {
                "success": True,
                "account_id": default_account.id,
                "account_name": default_account.name,
                "default_organization": default_account.default_organization or "",
            }
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["GET"])
def get_default_storage(request):
    """Return the active storage array flagged as default.

    HTTP: ``GET /api/build/get-default-storage/``.
    Used by the Basic Mode wizard.
    Returns: ``{"success": true, "storage": {id, name, vendor, model,
    ip_address, wwpn_fabric_a, wwpn_fabric_b, default_svm,
    storage_system_id, default_fabric_a_ports, default_fabric_b_ports}}``;
    404 if no default is configured; 500 on errors.
    """
    try:
        default_storage = Storage.objects.filter(
            is_default_storage_array=True, is_active=True
        ).first()

        if not default_storage:
            return JsonResponse(
                {"success": False, "error": "No default storage array found"},
                status=404,
            )

        return JsonResponse(
            {
                "success": True,
                "storage": {
                    "id": default_storage.id,
                    "name": default_storage.name,
                    "vendor": default_storage.vendor,
                    "model": default_storage.model,
                    "ip_address": default_storage.ip_address,
                    "wwpn_fabric_a": default_storage.wwpn_fabric_a,
                    "wwpn_fabric_b": default_storage.wwpn_fabric_b,
                    "default_svm": default_storage.default_svm,
                    "storage_system_id": default_storage.storage_system_id,
                    "default_fabric_a_ports": default_storage.default_fabric_a_ports,
                    "default_fabric_b_ports": default_storage.default_fabric_b_ports,
                },
            }
        )

    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@require_http_methods(["GET"])
def get_default_mds(request):
    """Return the default MDS device for each fabric.

    HTTP: ``GET /api/build/get-default-mds/``.
    Returns: ``{"success": true, "fabric_a": {...} | null,
    "fabric_b": {...} | null}`` — each fabric is independent, ``null``
    when no default is set for that fabric.
    """
    try:
        fabric_a = MDS.objects.filter(is_default_for_fabric=True, fabric="A").first()
        fabric_b = MDS.objects.filter(is_default_for_fabric=True, fabric="B").first()

        def serialize(device):
            if not device:
                return None
            return {
                "id": device.id,
                "name": device.name,
                "ip_address": device.ip_address,
                "default_zoneset": device.default_zoneset,
            }

        return JsonResponse(
            {
                "success": True,
                "fabric_a": serialize(fabric_a),
                "fabric_b": serialize(fabric_b),
            }
        )
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


# ===========================================================================
# DEPLOYMENT — execute build + history
# ===========================================================================


@require_http_methods(["POST"])
def deploy_device_aliases(request):
    """Execute a full build against the configured fabrics and storage.

    HTTP: ``POST /api/deploy/device-aliases/``.

    Body (JSON) — top-level keys:
        ``server_profile_name`` (str), ``intersight_account`` (str),
        ``organization_name`` (str) — used for the audit row.
        ``fabric_a`` / ``fabric_b`` (dict | null): per-fabric MDS config
        with ``device_id``, ``aliases`` (list of ``{alias, wwpn}``) and
        ``zoning`` (``zone_name``, ``vsan_id``, optional ``add_member``,
        ``add_to_zoneset``, ``activate_zoneset``).
        ``storage`` (dict | list-of-one-dict): storage steps. May contain
        ``initiator_group``, ``lun_creation``, ``map_igroup``,
        ``hitachi_server``, ``hitachi_volume``,
        ``hitachi_existing_volumes`` — each gated by an ``enabled`` flag.

    Side effects: Calls NX-API on each MDS switch (device aliases, zone /
    zoneset, activation), calls NetApp / Hitachi REST APIs for the
    selected storage steps, then writes a :class:`Deployment` row with
    every step's status (``success`` / ``error`` / ``completed``).

    Returns: ``{"success": bool, "steps": [{fabric, device, status,
    message}, ...]}``. Step-level errors do not abort the deployment;
    the next step is still attempted. Top-level ``success`` is ``False``
    if any step failed. 400 on invalid JSON; 500 with traceback
    ``details`` on uncaught exceptions.
    """
    try:
        # Get request data
        data = json.loads(request.body)

        fabric_a_config = data.get("fabric_a")
        fabric_b_config = data.get("fabric_b")

        # Extract metadata for deployment history
        server_profile_name = data.get("server_profile_name", "Unknown")
        intersight_account = data.get("intersight_account", "Unknown")
        organization_name = data.get("organization_name", "Unknown")

        # Normalize storage config - convert list to dict if needed
        storage_config_raw = data.get("storage")
        logger.debug(
            f"Initial storage_config type: {type(storage_config_raw)}, is list: {isinstance(storage_config_raw, list)}"
        )
        if isinstance(storage_config_raw, list):
            logger.debug(
                f"Converting storage config from list to dict. List length: {len(storage_config_raw)}"
            )
            storage_config_raw = storage_config_raw[0] if storage_config_raw else {}
        # Store the normalized storage config back in data for consistent access
        data["storage"] = storage_config_raw
        logger.debug(f"Normalized storage_config type: {type(data.get('storage'))}")

        deployment_results = {"success": True, "steps": []}

        # Deploy to Fabric A
        if fabric_a_config and fabric_a_config.get("device_id"):
            device_id = fabric_a_config["device_id"]
            aliases = fabric_a_config.get("aliases", [])
            zoning_config = fabric_a_config.get("zoning")
            fabric_a_has_errors = False

            try:
                device = get_object_or_404(MDS, id=device_id)
                client = get_mds_client(device_id)

                # Step 1: Configure device aliases if provided
                if aliases:
                    for alias_data in aliases:
                        alias_name = alias_data["alias"]
                        wwpn = alias_data["wwpn"]

                        try:
                            response = client.add_device_alias(
                                device_alias_name=alias_name, wwpn=wwpn
                            )
                            deployment_results["steps"].append(
                                {
                                    "fabric": "A",
                                    "device": device.name,
                                    "status": "success",
                                    "message": f"Added device alias: {alias_name} -> {wwpn}",
                                }
                            )
                        except Exception as e:
                            deployment_results["steps"].append(
                                {
                                    "fabric": "A",
                                    "device": device.name,
                                    "status": "error",
                                    "message": f"Failed to add device alias {alias_name}: {str(e)}",
                                }
                            )
                            deployment_results["success"] = False
                            fabric_a_has_errors = True

                # Step 2: Configure zoning if enabled
                if zoning_config:
                    zone_name = zoning_config.get("zone_name")
                    vsan_id = zoning_config.get("vsan_id")

                    try:
                        # Configure the zone
                        response = client.configure_zone(
                            zone_name=zone_name, vsan_id=vsan_id
                        )
                        deployment_results["steps"].append(
                            {
                                "fabric": "A",
                                "device": device.name,
                                "status": "success",
                                "message": f"Configured zone: {zone_name} (VSAN {vsan_id})",
                            }
                        )
                    except Exception as e:
                        deployment_results["steps"].append(
                            {
                                "fabric": "A",
                                "device": device.name,
                                "status": "error",
                                "message": f"Failed to configure zone {zone_name}: {str(e)}",
                            }
                        )
                        deployment_results["success"] = False
                        fabric_a_has_errors = True

                    # Step 3: Add member to zone if enabled
                    if zoning_config.get("add_member"):
                        member_value = zoning_config.get("member_value")
                        member_type = zoning_config.get("member_type")

                        try:
                            if member_type == "alias":
                                response = client.configure_zone_and_add_member(
                                    zone_name=zone_name,
                                    vsan_id=vsan_id,
                                    device_alias_name=member_value,
                                )
                            else:
                                response = client.configure_zone_and_add_member(
                                    zone_name=zone_name,
                                    vsan_id=vsan_id,
                                    wwpn=member_value,
                                )
                            deployment_results["steps"].append(
                                {
                                    "fabric": "A",
                                    "device": device.name,
                                    "status": "success",
                                    "message": f"Added member to zone {zone_name}: {member_value}",
                                }
                            )
                        except Exception as e:
                            deployment_results["steps"].append(
                                {
                                    "fabric": "A",
                                    "device": device.name,
                                    "status": "error",
                                    "message": f"Failed to add member to zone {zone_name}: {str(e)}",
                                }
                            )
                            deployment_results["success"] = False
                            fabric_a_has_errors = True

                    # Step 3.5: Add storage members (WWPNs or Device Aliases) to zone if enabled
                    storage_config = data.get("storage")
                    if storage_config and storage_config.get("add_to_zone_a"):
                        members = storage_config.get("wwpn_fabric_a", [])
                        storage_name = storage_config.get(
                            "storage_name", "Storage Array"
                        )

                        for member in members:
                            try:
                                # Detect if member is a WWPN (contains colons) or Device Alias
                                if ":" in member:
                                    # It's a WWPN
                                    response = client.configure_zone_and_add_member(
                                        zone_name=zone_name,
                                        vsan_id=vsan_id,
                                        wwpn=member,
                                    )
                                    member_type = "WWPN"
                                else:
                                    # It's a Device Alias
                                    response = client.configure_zone_and_add_member(
                                        zone_name=zone_name,
                                        vsan_id=vsan_id,
                                        device_alias_name=member,
                                    )
                                    member_type = "Device Alias"

                                deployment_results["steps"].append(
                                    {
                                        "fabric": "A",
                                        "device": device.name,
                                        "status": "success",
                                        "message": f"Added {storage_name} {member_type} to zone {zone_name}: {member}",
                                    }
                                )
                            except Exception as e:
                                deployment_results["steps"].append(
                                    {
                                        "fabric": "A",
                                        "device": device.name,
                                        "status": "error",
                                        "message": f"Failed to add storage member to zone {zone_name}: {str(e)}",
                                    }
                                )
                                deployment_results["success"] = False
                                fabric_a_has_errors = True

                    # Step 4: Add zone to zoneset if enabled
                    if zoning_config.get("add_to_zoneset"):
                        zoneset_name = zoning_config.get("zoneset_name")

                        try:
                            response = client.add_zone_to_zoneset(
                                zone_name=zone_name,
                                zoneset_name=zoneset_name,
                                vsan_id=vsan_id,
                            )
                            deployment_results["steps"].append(
                                {
                                    "fabric": "A",
                                    "device": device.name,
                                    "status": "success",
                                    "message": f"Added zone {zone_name} to zoneset {zoneset_name}",
                                }
                            )
                        except Exception as e:
                            deployment_results["steps"].append(
                                {
                                    "fabric": "A",
                                    "device": device.name,
                                    "status": "error",
                                    "message": f"Failed to add zone to zoneset: {str(e)}",
                                }
                            )
                            deployment_results["success"] = False
                            fabric_a_has_errors = True

                        # Step 5: Activate zoneset if enabled
                        activate_flag = zoning_config.get("activate_zoneset", False)
                        logger.info(
                            "Fabric A - activate_zoneset flag: %s", activate_flag
                        )
                        if activate_flag:
                            logger.info(
                                "Activating zoneset %s in VSAN %s for Fabric A",
                                zoneset_name,
                                vsan_id,
                            )
                            try:
                                response = client.activate_zoneset(
                                    zoneset_name=zoneset_name, vsan_id=vsan_id
                                )
                                deployment_results["steps"].append(
                                    {
                                        "fabric": "A",
                                        "device": device.name,
                                        "status": "success",
                                        "message": f"Activated zoneset {zoneset_name} in VSAN {vsan_id}",
                                    }
                                )
                            except Exception as e:
                                deployment_results["steps"].append(
                                    {
                                        "fabric": "A",
                                        "device": device.name,
                                        "status": "error",
                                        "message": f"Failed to activate zoneset: {str(e)}",
                                    }
                                )
                                deployment_results["success"] = False
                                fabric_a_has_errors = True

                # Add completion step
                deployment_results["steps"].append(
                    {
                        "fabric": "A",
                        "device": device.name,
                        "status": "error" if fabric_a_has_errors else "completed",
                        "message": f"{'✗ ' if fabric_a_has_errors else '✓ '}{device.name} configuration {'failed with errors' if fabric_a_has_errors else 'completed'}",
                    }
                )

            except Exception as e:
                deployment_results["steps"].append(
                    {
                        "fabric": "A",
                        "device": "Unknown",
                        "status": "error",
                        "message": f"Failed to configure Fabric A: {str(e)}",
                    }
                )
                deployment_results["success"] = False

        # Deploy to Fabric B
        if fabric_b_config and fabric_b_config.get("device_id"):
            device_id = fabric_b_config["device_id"]
            aliases = fabric_b_config.get("aliases", [])
            zoning_config = fabric_b_config.get("zoning")
            fabric_b_has_errors = False

            try:
                device = get_object_or_404(MDS, id=device_id)
                client = get_mds_client(device_id)

                # Step 1: Configure device aliases if provided
                if aliases:
                    for alias_data in aliases:
                        alias_name = alias_data["alias"]
                        wwpn = alias_data["wwpn"]

                        try:
                            response = client.add_device_alias(
                                device_alias_name=alias_name, wwpn=wwpn
                            )
                            deployment_results["steps"].append(
                                {
                                    "fabric": "B",
                                    "device": device.name,
                                    "status": "success",
                                    "message": f"Added device alias: {alias_name} -> {wwpn}",
                                }
                            )
                        except Exception as e:
                            deployment_results["steps"].append(
                                {
                                    "fabric": "B",
                                    "device": device.name,
                                    "status": "error",
                                    "message": f"Failed to add device alias {alias_name}: {str(e)}",
                                }
                            )
                            deployment_results["success"] = False
                            fabric_b_has_errors = True

                # Step 2: Configure zoning if enabled
                if zoning_config:
                    zone_name = zoning_config.get("zone_name")
                    vsan_id = zoning_config.get("vsan_id")

                    try:
                        # Configure the zone
                        response = client.configure_zone(
                            zone_name=zone_name, vsan_id=vsan_id
                        )
                        deployment_results["steps"].append(
                            {
                                "fabric": "B",
                                "device": device.name,
                                "status": "success",
                                "message": f"Configured zone: {zone_name} (VSAN {vsan_id})",
                            }
                        )
                    except Exception as e:
                        deployment_results["steps"].append(
                            {
                                "fabric": "B",
                                "device": device.name,
                                "status": "error",
                                "message": f"Failed to configure zone {zone_name}: {str(e)}",
                            }
                        )
                        deployment_results["success"] = False
                        fabric_b_has_errors = True

                    # Step 3: Add member to zone if enabled
                    if zoning_config.get("add_member"):
                        member_value = zoning_config.get("member_value")
                        member_type = zoning_config.get("member_type")

                        try:
                            if member_type == "alias":
                                response = client.configure_zone_and_add_member(
                                    zone_name=zone_name,
                                    vsan_id=vsan_id,
                                    device_alias_name=member_value,
                                )
                            else:
                                response = client.configure_zone_and_add_member(
                                    zone_name=zone_name,
                                    vsan_id=vsan_id,
                                    wwpn=member_value,
                                )
                            deployment_results["steps"].append(
                                {
                                    "fabric": "B",
                                    "device": device.name,
                                    "status": "success",
                                    "message": f"Added member to zone {zone_name}: {member_value}",
                                }
                            )
                        except Exception as e:
                            deployment_results["steps"].append(
                                {
                                    "fabric": "B",
                                    "device": device.name,
                                    "status": "error",
                                    "message": f"Failed to add member to zone {zone_name}: {str(e)}",
                                }
                            )
                            deployment_results["success"] = False
                            fabric_b_has_errors = True

                    # Step 3.5: Add storage members (WWPNs or Device Aliases) to zone if enabled
                    storage_config = data.get("storage")
                    if storage_config and storage_config.get("add_to_zone_b"):
                        members = storage_config.get("wwpn_fabric_b", [])
                        storage_name = storage_config.get(
                            "storage_name", "Storage Array"
                        )

                        for member in members:
                            try:
                                # Detect if member is a WWPN (contains colons) or Device Alias
                                if ":" in member:
                                    # It's a WWPN
                                    response = client.configure_zone_and_add_member(
                                        zone_name=zone_name,
                                        vsan_id=vsan_id,
                                        wwpn=member,
                                    )
                                    member_type = "WWPN"
                                else:
                                    # It's a Device Alias
                                    response = client.configure_zone_and_add_member(
                                        zone_name=zone_name,
                                        vsan_id=vsan_id,
                                        device_alias_name=member,
                                    )
                                    member_type = "Device Alias"

                                deployment_results["steps"].append(
                                    {
                                        "fabric": "B",
                                        "device": device.name,
                                        "status": "success",
                                        "message": f"Added {storage_name} {member_type} to zone {zone_name}: {member}",
                                    }
                                )
                            except Exception as e:
                                deployment_results["steps"].append(
                                    {
                                        "fabric": "B",
                                        "device": device.name,
                                        "status": "error",
                                        "message": f"Failed to add storage member to zone {zone_name}: {str(e)}",
                                    }
                                )
                                deployment_results["success"] = False
                                fabric_b_has_errors = True

                    # Step 4: Add zone to zoneset if enabled
                    if zoning_config.get("add_to_zoneset"):
                        zoneset_name = zoning_config.get("zoneset_name")

                        try:
                            response = client.add_zone_to_zoneset(
                                zone_name=zone_name,
                                zoneset_name=zoneset_name,
                                vsan_id=vsan_id,
                            )
                            deployment_results["steps"].append(
                                {
                                    "fabric": "B",
                                    "device": device.name,
                                    "status": "success",
                                    "message": f"Added zone {zone_name} to zoneset {zoneset_name}",
                                }
                            )
                        except Exception as e:
                            deployment_results["steps"].append(
                                {
                                    "fabric": "B",
                                    "device": device.name,
                                    "status": "error",
                                    "message": f"Failed to add zone to zoneset: {str(e)}",
                                }
                            )
                            deployment_results["success"] = False
                            fabric_b_has_errors = True

                        # Step 5: Activate zoneset if enabled
                        activate_flag = zoning_config.get("activate_zoneset", False)
                        logger.info(
                            "Fabric B - activate_zoneset flag: %s", activate_flag
                        )
                        if activate_flag:
                            logger.info(
                                "Activating zoneset %s in VSAN %s for Fabric B",
                                zoneset_name,
                                vsan_id,
                            )
                            try:
                                response = client.activate_zoneset(
                                    zoneset_name=zoneset_name, vsan_id=vsan_id
                                )
                                deployment_results["steps"].append(
                                    {
                                        "fabric": "B",
                                        "device": device.name,
                                        "status": "success",
                                        "message": f"Activated zoneset {zoneset_name} in VSAN {vsan_id}",
                                    }
                                )
                            except Exception as e:
                                deployment_results["steps"].append(
                                    {
                                        "fabric": "B",
                                        "device": device.name,
                                        "status": "error",
                                        "message": f"Failed to activate zoneset: {str(e)}",
                                    }
                                )
                                deployment_results["success"] = False
                                fabric_b_has_errors = True

                # Add completion step
                deployment_results["steps"].append(
                    {
                        "fabric": "B",
                        "device": device.name,
                        "status": "error" if fabric_b_has_errors else "completed",
                        "message": f"{'✗ ' if fabric_b_has_errors else '✓ '}{device.name} configuration {'failed with errors' if fabric_b_has_errors else 'completed'}",
                    }
                )

            except Exception as e:
                deployment_results["steps"].append(
                    {
                        "fabric": "B",
                        "device": "Unknown",
                        "status": "error",
                        "message": f"Failed to configure Fabric B: {str(e)}",
                    }
                )
                deployment_results["success"] = False

        # Step 6: Configure Initiator Group on Storage Array if enabled
        storage_config = data.get("storage")
        if isinstance(storage_config, list):
            storage_config = storage_config[0] if storage_config else {}

        # Normalize nested initiator_group config
        initiator_group = (
            storage_config.get("initiator_group", {}) if storage_config else {}
        )
        if isinstance(initiator_group, list):
            initiator_group = initiator_group[0] if initiator_group else {}

        if (
            storage_config
            and isinstance(storage_config, dict)
            and isinstance(initiator_group, dict)
            and initiator_group.get("enabled")
        ):
            igroup_config = initiator_group
            storage_id = storage_config.get("storage_id")

            try:
                from device_classes.netapp_client_class import NetappClient

                storage = get_object_or_404(Storage, id=storage_id)

                # Create NetApp client
                client = NetappClient(
                    storage.ip_address, storage.username, storage.password
                )

                # Get SVM name from config or use default
                svm_name = igroup_config.get("svm_name", "svm-demo")

                # Create initiator group
                response = client.create_initiator_group(
                    name=igroup_config["name"],
                    svm_name=svm_name,
                    os_type=igroup_config["os_type"],
                    protocol="mixed",
                    initiators=igroup_config["initiators"],
                )

                # Format initiators list for display
                initiators_list = ", ".join(igroup_config["initiators"])

                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name,
                        "status": "success",
                        "message": f"Created initiator group: {igroup_config['name']} on SVM {svm_name} with initiators: {initiators_list}",
                    }
                )
            except Exception as e:
                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name if "storage" in locals() else "Unknown",
                        "status": "error",
                        "message": f"Failed to create initiator group: {str(e)}",
                    }
                )
                deployment_results["success"] = False

        # Step 7: Create LUNs and map to Initiator Group if enabled
        # Normalize nested lun_creation config
        lun_creation = storage_config.get("lun_creation", {}) if storage_config else {}
        if isinstance(lun_creation, list):
            lun_creation = lun_creation[0] if lun_creation else {}

        if (
            storage_config
            and isinstance(storage_config, dict)
            and isinstance(lun_creation, dict)
            and lun_creation.get("enabled")
        ):
            lun_cfg = lun_creation
            storage_id = storage_config.get("storage_id")
            try:
                from device_classes.netapp_client_class import NetappClient

                storage = get_object_or_404(Storage, id=storage_id)
                client = NetappClient(
                    storage.ip_address, storage.username, storage.password
                )

                response = client.create_lun_with_initiator_group(
                    name=lun_cfg["name"],
                    svm_name=lun_cfg["svm_name"],
                    lun_count=int(lun_cfg["lun_count"]),
                    capacity_per_lun_gib=float(lun_cfg["capacity_per_lun_gib"]),
                    os_type=lun_cfg["os_type"],
                    igroup_name=lun_cfg["igroup_name"],
                )

                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name,
                        "status": "success",
                        "message": (
                            f"Created LUN application '{lun_cfg['name']}' (count={lun_cfg['lun_count']}, "
                            f"sizeGiB={lun_cfg['capacity_per_lun_gib']}, os={lun_cfg['os_type']}) "
                            f"and mapped to igroup {lun_cfg['igroup_name']} on SVM {lun_cfg['svm_name']}"
                        ),
                    }
                )
            except Exception as e:
                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name if "storage" in locals() else "Unknown",
                        "status": "error",
                        "message": f"Failed to create LUNs: {str(e)}",
                    }
                )
                deployment_results["success"] = False

        # Step 8: Map Initiator Group to Existing LUNs if enabled
        # Normalize nested map_igroup config
        map_igroup = storage_config.get("map_igroup", {}) if storage_config else {}
        if isinstance(map_igroup, list):
            map_igroup = map_igroup[0] if map_igroup else {}

        if (
            storage_config
            and isinstance(storage_config, dict)
            and isinstance(map_igroup, dict)
            and map_igroup.get("enabled")
        ):
            map_igroup_cfg = map_igroup
            storage_id = storage_config.get("storage_id")
            try:
                from device_classes.netapp_client_class import NetappClient

                storage = get_object_or_404(Storage, id=storage_id)
                client = NetappClient(
                    storage.ip_address, storage.username, storage.password
                )

                igroup_name = map_igroup_cfg.get("igroup_name")
                svm_name = map_igroup_cfg.get("svm_name")
                luns = map_igroup_cfg.get("luns", [])

                # Iterate through each selected LUN and map it to the initiator group
                for lun_data in luns:
                    # Handle both 'name'/'uuid' (from JavaScript) and 'lun_name'/'lun_uuid' formats
                    lun_name = lun_data.get("name") or lun_data.get("lun_name")
                    lun_uuid = lun_data.get("uuid") or lun_data.get("lun_uuid")

                    try:
                        response = client.map_initiator_group_to_existing_lun(
                            lun_name=lun_name,
                            initiator_group_name=igroup_name,
                            svm_name=svm_name,
                            lun_uuid=lun_uuid,
                        )

                        deployment_results["steps"].append(
                            {
                                "fabric": "Storage",
                                "device": storage.name,
                                "status": "success",
                                "message": f"Mapped existing LUN '{lun_name}' to initiator group '{igroup_name}' on SVM '{svm_name}'",
                            }
                        )
                    except Exception as e:
                        deployment_results["steps"].append(
                            {
                                "fabric": "Storage",
                                "device": storage.name,
                                "status": "error",
                                "message": f"Failed to map LUN '{lun_name}' to initiator group: {str(e)}",
                            }
                        )
                        deployment_results["success"] = False

            except Exception as e:
                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name if "storage" in locals() else "Unknown",
                        "status": "error",
                        "message": f"Failed to map initiator group to existing LUNs: {str(e)}",
                    }
                )
                deployment_results["success"] = False

        # Step 9: Create Hitachi Server if enabled
        # Normalize nested hitachi_server config
        hitachi_server = (
            storage_config.get("hitachi_server", {}) if storage_config else {}
        )
        if isinstance(hitachi_server, list):
            hitachi_server = hitachi_server[0] if hitachi_server else {}

        if (
            storage_config
            and isinstance(storage_config, dict)
            and isinstance(hitachi_server, dict)
            and hitachi_server.get("enabled")
        ):
            logger.debug(
                f"Step 9: hitachi_server enabled: {hitachi_server.get('enabled')}"
            )
            logger.info("Step 9: Condition met, creating Hitachi server")
            hitachi_cfg = hitachi_server
            storage_id = storage_config.get("storage_id")
            try:
                from device_classes.hitachi_client_class import HitachiClient

                storage = get_object_or_404(Storage, id=storage_id)

                # Create Hitachi client
                client = HitachiClient(
                    storage.ip_address, storage.username, storage.password
                )

                # Prepare initiators list with user-defined names
                initiators_list = []
                for initiator in hitachi_cfg.get("initiators", []):
                    wwpn = initiator.get("wwpn")
                    friendly_name = initiator.get("friendly_name", wwpn)
                    initiators_list.append(
                        {"wwpn": wwpn, "wwpnUserDefinedName": friendly_name}
                    )

                # Create server on Hitachi array
                response = client.add_server(
                    server_name=hitachi_cfg["server_name"],
                    protocol="FIBRE",
                    wwpns_with_user_defined_name=initiators_list,
                    os_type=hitachi_cfg["os_type"],
                    description="Created by UCS SAN Builder",
                    ip_address="",
                )

                # Format initiators list for display
                initiators_display = ", ".join(
                    [
                        f"{i['wwpn']} ({i['wwpnUserDefinedName']})"
                        for i in initiators_list
                    ]
                )

                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name,
                        "status": "success",
                        "message": f"Created Hitachi server: {hitachi_cfg['server_name']} (OS: {hitachi_cfg['os_type']}) with initiators: {initiators_display}",
                    }
                )
            except Exception as e:
                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name if "storage" in locals() else "Unknown",
                        "status": "error",
                        "message": f"Failed to create Hitachi server: {str(e)}",
                    }
                )
                deployment_results["success"] = False

        # Step 10: Create Hitachi Volume if enabled
        # Normalize nested hitachi_volume config
        hitachi_volume = (
            storage_config.get("hitachi_volume", {}) if storage_config else {}
        )
        if isinstance(hitachi_volume, list):
            hitachi_volume = hitachi_volume[0] if hitachi_volume else {}

        if (
            storage_config
            and isinstance(storage_config, dict)
            and isinstance(hitachi_volume, dict)
            and hitachi_volume.get("enabled")
        ):
            logger.debug(
                f"Step 10: hitachi_volume enabled: {hitachi_volume.get('enabled')}"
            )
            logger.info("Step 10: Condition met, creating Hitachi volume")
            volume_cfg = hitachi_volume
            storage_id = storage_config.get("storage_id")
            try:
                from device_classes.hitachi_client_class import HitachiClient

                storage = get_object_or_404(Storage, id=storage_id)

                # Create Hitachi client
                client = HitachiClient(
                    storage.ip_address, storage.username, storage.password
                )

                # Get the server name - either from volume config or hitachi_server config
                server_name = volume_cfg.get("server_name") or storage_config.get(
                    "hitachi_server", {}
                ).get("server_name")
                if not server_name:
                    raise ValueError(
                        "Hitachi server name not found in configuration. Please specify a server name for volume mapping."
                    )

                # Build wwns_ports_map_list from port_mappings
                # port_mappings format: [{"vhba_index", "vhba_name", "vhba_wwpn", "ports": []}, ...]
                wwns_ports_map_list = []
                for mapping in volume_cfg.get("port_mappings", []):
                    wwpn = mapping.get("vhba_wwpn")
                    ports = mapping.get("ports", [])
                    if wwpn and ports:
                        wwns_ports_map_list.append({wwpn: ports})

                # Create formatted mapped ports list
                mapped_ports_list = client.create_formatted_mapped_ports_list(
                    server_name, wwns_ports_map_list
                )

                # Create volume and map to server
                response = client.create_volume_and_map_it_to_server(
                    storage_system_id=storage.storage_system_id,
                    capacity_gib=volume_cfg.get("capacity_gib", 100),
                    mapped_ports_list=mapped_ports_list,
                    os_type=volume_cfg.get("os_type")
                    or storage_config.get("hitachi_server", {}).get(
                        "os_type", "VMWARE_EX"
                    ),
                    volume_label=volume_cfg.get("volume_label")
                    or f"{data.get('server_profile_name', 'profile')}_boot",
                    lun_id=volume_cfg.get("lun_id", 0),
                    pool_type="Silver",
                    enable_zoning=False,
                    enable_lun_unification=True,
                    force_overwrite_chap_secret=False,
                )

                # Format port mappings for display
                port_mappings_display = "; ".join(
                    [
                        f"{m.get('vhba_name', m.get('vhba_wwpn', 'Unknown'))} ({m.get('vhba_wwpn', 'N/A')}): {', '.join(m.get('ports', []))}"
                        for m in volume_cfg.get("port_mappings", [])
                    ]
                )

                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name,
                        "status": "success",
                        "message": f"Created Hitachi volume: {volume_cfg['volume_label']} ({volume_cfg.get('capacity_gib', 100)} GiB, LUN {volume_cfg.get('lun_id', 0)}) and mapped to server {server_name} via ports: {port_mappings_display}",
                    }
                )
            except Exception as e:
                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name if "storage" in locals() else "Unknown",
                        "status": "error",
                        "message": f"Failed to create Hitachi volume: {str(e)}",
                    }
                )
                deployment_results["success"] = False

        # Step 11: Map Server to Existing Hitachi Volumes if enabled
        storage_config = data.get("storage")
        # Ensure storage_config is a dict (normalize if it's a list)
        if isinstance(storage_config, list):
            storage_config = storage_config[0] if storage_config else {}
            logger.warning("Step 11: storage_config was a list, converted to dict")

        # Normalize nested hitachi_existing_volumes config
        hitachi_existing_volumes = (
            storage_config.get("hitachi_existing_volumes", {}) if storage_config else {}
        )
        if isinstance(hitachi_existing_volumes, list):
            hitachi_existing_volumes = (
                hitachi_existing_volumes[0] if hitachi_existing_volumes else {}
            )
            logger.warning(
                "Step 11: hitachi_existing_volumes was a list, converted to dict"
            )

        if (
            storage_config
            and isinstance(storage_config, dict)
            and isinstance(hitachi_existing_volumes, dict)
            and hitachi_existing_volumes.get("enabled")
        ):
            logger.debug(
                f"Step 11: hitachi_existing_volumes type: {type(hitachi_existing_volumes)}, value: {hitachi_existing_volumes}"
            )
            logger.debug(
                f"Step 11: After normalization - enabled: {hitachi_existing_volumes.get('enabled')}, storage_config type: {type(storage_config)}, hitachi_existing_volumes type: {type(hitachi_existing_volumes)}"
            )
            logger.info(
                "Step 11: Condition met, proceeding with Hitachi existing volumes mapping"
            )
            existing_volumes_cfg = hitachi_existing_volumes
            storage_id = storage_config.get("storage_id")
            try:
                from device_classes.hitachi_client_class import HitachiClient

                storage = get_object_or_404(Storage, id=storage_id)

                # Create Hitachi client
                client = HitachiClient(
                    storage.ip_address, storage.username, storage.password
                )

                # Get the server name from hitachi_existing_volumes config or hitachi_server config
                server_name = existing_volumes_cfg.get(
                    "server_name"
                ) or storage_config.get("hitachi_server", {}).get("server_name")
                if not server_name:
                    raise ValueError(
                        "Hitachi server name not found in configuration. Please specify a server name for volume mapping."
                    )

                # Process each volume mapping
                for volume_mapping in existing_volumes_cfg.get("volume_mappings", []):
                    volume_id = volume_mapping.get("volume_id")
                    lun_id = volume_mapping.get("lun_id", 0)

                    # Handle wwns_ports_map_list from frontend
                    # Format: [{'WWPN': {'PORT': 'LUN_ID'}}, ...]
                    wwns_ports_map_list = volume_mapping.get("wwns_ports_map_list", [])

                    if not volume_id:
                        logger.warning(
                            "Step 11: Skipping volume mapping with no volume_id"
                        )
                        continue

                    if not wwns_ports_map_list:
                        logger.warning(
                            f"Step 11: No port mappings for volume {volume_id}"
                        )
                        continue

                    # Create formatted ports list using the wwns_ports_map_list
                    formatted_ports = client.create_formatted_ports_list(
                        server_name=server_name, wwns_ports_map_list=wwns_ports_map_list
                    )

                    # Create formatted volumes list with the existing volume ID
                    formatted_volumes = [{"volumeId": volume_id, "lun": lun_id}]

                    # Attach server to existing volume
                    response = client.attach_servers_to_volumes(
                        storage_system_id=storage.storage_system_id,
                        volumes=formatted_volumes,
                        ports=formatted_ports,
                        enable_zoning=False,
                        enable_lun_unification=True,
                        force_overwrite_chap_secret=False,
                    )

                    # Format port mappings for display - extract from wwns_ports_map_list
                    port_display_parts = []
                    for wwn_mapping in wwns_ports_map_list:
                        for wwpn, ports in wwn_mapping.items():
                            # ports is now a list of port IDs, not a dict
                            if isinstance(ports, list):
                                port_list = ", ".join(ports)
                            else:
                                # Fallback for old format where ports was a dict with port:lun mapping
                                port_list = ", ".join(
                                    [f"{p}:{v}" for p, v in ports.items()]
                                )
                            port_display_parts.append(f"{wwpn}: {port_list}")

                    port_mappings_display = "; ".join(port_display_parts)

                    deployment_results["steps"].append(
                        {
                            "fabric": "Storage",
                            "device": storage.name,
                            "status": "success",
                            "message": f"Mapped server {server_name} to existing volume ID {volume_id} (LUN {lun_id}) via ports: {port_mappings_display}",
                        }
                    )

            except Exception as e:
                deployment_results["steps"].append(
                    {
                        "fabric": "Storage",
                        "device": storage.name if "storage" in locals() else "Unknown",
                        "status": "error",
                        "message": f"Failed to map server to existing Hitachi volumes: {str(e)}",
                    }
                )
                deployment_results["success"] = False

        # Determine deployment status
        if not deployment_results["steps"]:
            # No steps were executed (no device alias configured)
            deployment_status = "success"
        elif deployment_results["success"]:
            deployment_status = "success"
        else:
            # Check if we have a mix of successes and errors
            has_errors = any(
                s["status"] == "error" for s in deployment_results["steps"]
            )
            has_successes = any(
                s["status"] in ["success", "completed"]
                for s in deployment_results["steps"]
            )

            if has_errors and has_successes:
                deployment_status = "partial"
            elif has_errors:
                deployment_status = "failed"
            else:
                deployment_status = "success"

        # Save deployment history
        try:
            fabric_a_device = None
            fabric_b_device = None

            if fabric_a_config and fabric_a_config.get("device_id"):
                fabric_a_device = MDS.objects.get(id=fabric_a_config["device_id"])

            if fabric_b_config and fabric_b_config.get("device_id"):
                fabric_b_device = MDS.objects.get(id=fabric_b_config["device_id"])

            Deployment.objects.create(
                server_profile_name=server_profile_name,
                intersight_account=intersight_account,
                organization_name=organization_name,
                status=deployment_status,
                fabric_a_device=fabric_a_device,
                fabric_b_device=fabric_b_device,
                fabric_a_config=fabric_a_config,
                fabric_b_config=fabric_b_config,
                deployment_steps=deployment_results["steps"],
            )
        except Exception as e:
            # Log error but don't fail the deployment
            import traceback

            print(f"Error saving deployment history: {str(e)}")
            print(traceback.format_exc())

        return JsonResponse(deployment_results)

    except json.JSONDecodeError:
        return JsonResponse(
            {"success": False, "error": "Invalid JSON data"}, status=400
        )

    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        logger.error("Deploy endpoint error: %s\n%s", str(e), error_details)
        return JsonResponse(
            {
                "success": False,
                "error": f"Deployment failed: {str(e)}",
                "details": error_details,
            },
            status=500,
        )


@require_http_methods(["GET"])
def get_deployment_history(request):
    """Return all past deployments with their step logs.

    HTTP: ``GET /api/deployments/history/``.
    Returns: ``{"success": true, "deployments": [{id,
    server_profile_name, intersight_account, organization_name, status,
    fabric_a_device, fabric_b_device, fabric_a_config, fabric_b_config,
    deployment_steps, created_at, created_at_formatted}, ...]}``.
    500 with traceback ``details`` on errors.
    """
    try:
        deployments = Deployment.objects.all()

        deployment_list = []
        for deployment in deployments:
            deployment_list.append(
                {
                    "id": deployment.id,
                    "server_profile_name": deployment.server_profile_name,
                    "intersight_account": deployment.intersight_account,
                    "organization_name": deployment.organization_name,
                    "status": deployment.status,
                    "fabric_a_device": (
                        deployment.fabric_a_device.name
                        if deployment.fabric_a_device
                        else None
                    ),
                    "fabric_b_device": (
                        deployment.fabric_b_device.name
                        if deployment.fabric_b_device
                        else None
                    ),
                    "fabric_a_config": deployment.fabric_a_config,
                    "fabric_b_config": deployment.fabric_b_config,
                    "deployment_steps": deployment.deployment_steps,
                    "created_at": deployment.created_at.isoformat(),
                    "created_at_formatted": deployment.created_at.strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                }
            )

        return JsonResponse({"success": True, "deployments": deployment_list})

    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        return JsonResponse(
            {
                "success": False,
                "error": f"Failed to retrieve deployment history: {str(e)}",
                "details": error_details,
            },
            status=500,
        )


@require_http_methods(["POST"])
def delete_deployment(request, deployment_id):
    """Delete a deployment history row.

    HTTP: ``POST /api/deployments/<int:deployment_id>/delete/``.
    Returns: ``{"success": true, "message": str}`` on success;
    404 if the deployment id does not exist; 500 on errors.
    """
    try:
        deployment = get_object_or_404(Deployment, id=deployment_id)
        deployment.delete()

        return JsonResponse(
            {
                "success": True,
                "message": f"Deployment {deployment_id} deleted successfully",
            }
        )

    except Deployment.DoesNotExist:
        return JsonResponse(
            {"success": False, "error": f"Deployment {deployment_id} not found"},
            status=404,
        )

    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        return JsonResponse(
            {
                "success": False,
                "error": f"Failed to delete deployment: {str(e)}",
                "details": error_details,
            },
            status=500,
        )
