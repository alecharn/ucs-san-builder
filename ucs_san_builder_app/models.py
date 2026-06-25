from django.db import models
from django.core.validators import validate_ipv46_address, URLValidator
from django.core.exceptions import ValidationError
import re


# =========================================================================
# VALIDATORS
# =========================================================================


def validate_https_url(value):
    """
    Validate that the URL starts with https://
    """
    if not value.startswith("https://"):
        raise ValidationError("URL must start with https://")
    URLValidator()(value)


def validate_ip_or_fqdn_with_port(value):
    """
    Validate IP address or FQDN with optional port number.
    Supports IPv4, IPv6, and FQDN formats with optional port.

    Examples:
    - IPv4: 127.0.0.1, 127.0.0.1:8443
    - IPv6: [::1], [::1]:8443, ::1
    - FQDN: mds-switch.example.com, mds-switch.example.com:8443
    """
    # Pattern for IPv4:port or just IPv4
    ipv4_pattern = r"^(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(:\d{1,5})?$"
    # Pattern for [IPv6]:port or just IPv6
    ipv6_pattern = r"^\[([0-9a-fA-F:]+)\](:\d{1,5})?$|^([0-9a-fA-F:]+)$"
    # Pattern for FQDN:port or just FQDN
    # FQDN pattern: allows letters, numbers, hyphens, and dots
    # Must start and end with alphanumeric, labels separated by dots
    fqdn_pattern = r"^([a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?\.)*[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?(:\d{1,5})?$"

    # Check IPv4 with optional port
    ipv4_match = re.match(ipv4_pattern, value)
    if ipv4_match:
        ip_part = ipv4_match.group(1)
        port_part = ipv4_match.group(2)

        # Validate IPv4 address
        try:
            validate_ipv46_address(ip_part)
        except ValidationError:
            raise ValidationError(f"Invalid IPv4 address: {ip_part}")

        # Validate port if present
        if port_part:
            port_num = int(port_part[1:])  # Remove the colon
            if port_num < 1 or port_num > 65535:
                raise ValidationError(
                    f"Port number must be between 1 and 65535, got {port_num}"
                )
        return

    # Check IPv6 with optional port
    ipv6_match = re.match(ipv6_pattern, value)
    if ipv6_match:
        # IPv6 with port: [ipv6]:port
        if ipv6_match.group(1):
            ip_part = ipv6_match.group(1)
            port_part = ipv6_match.group(2)
        # IPv6 without port
        else:
            ip_part = ipv6_match.group(3)
            port_part = None

        # Validate IPv6 address
        try:
            validate_ipv46_address(ip_part)
        except ValidationError:
            raise ValidationError(f"Invalid IPv6 address: {ip_part}")

        # Validate port if present
        if port_part:
            port_num = int(port_part[1:])  # Remove the colon
            if port_num < 1 or port_num > 65535:
                raise ValidationError(
                    f"Port number must be between 1 and 65535, got {port_num}"
                )
        return

    # Check FQDN with optional port
    fqdn_match = re.match(fqdn_pattern, value)
    if fqdn_match:
        # Extract port if present (last group)
        port_match = re.search(r":(\d{1,5})$", value)
        if port_match:
            port_num = int(port_match.group(1))
            if port_num < 1 or port_num > 65535:
                raise ValidationError(
                    f"Port number must be between 1 and 65535, got {port_num}"
                )
            # Validate FQDN part (everything before the port)
            fqdn_part = value[: port_match.start()]
        else:
            fqdn_part = value

        # Additional FQDN validation
        if len(fqdn_part) > 253:  # Max FQDN length
            raise ValidationError(f"FQDN too long: {fqdn_part} (max 253 characters)")

        # Validate each label in the FQDN
        labels = fqdn_part.split(".")
        for label in labels:
            if len(label) > 63:  # Max label length
                raise ValidationError(f"Label '{label}' exceeds 63 characters")

        return

    raise ValidationError(
        f"Invalid format: {value}. "
        "Expected formats: 127.0.0.1, 127.0.0.1:8443, [::1], [::1]:8443, mds.example.com, or mds.example.com:8443"
    )


# =========================================================================
# MDS SWITCH MODEL
# =========================================================================


class MDS(models.Model):
    """
    Model representing a Cisco MDS (Multilayer Director Switch).

    This model stores the connection details and configuration for MDS switches
    that will be used for SAN zone configuration and management.
    """

    MDS_MODEL_CHOICES = [
        ("MDS 9124V", "MDS 9124V"),
        ("MDS 9132T", "MDS 9132T"),
        ("MDS 9148V", "MDS 9148V"),
        ("MDS 9148T", "MDS 9148T"),
        ("MDS 9220i", "MDS 9220i"),
        ("MDS 9396V", "MDS 9396V"),
        ("MDS 9396T", "MDS 9396T"),
        ("MDS 9706", "MDS 9706"),
        ("MDS 9710", "MDS 9710"),
        ("MDS 9718", "MDS 9718"),
    ]

    name = models.CharField(
        max_length=100, unique=True, help_text="Friendly name for the MDS switch"
    )

    model = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        choices=MDS_MODEL_CHOICES,
        help_text="MDS switch model",
    )

    ip_address = models.CharField(
        max_length=255,
        unique=True,
        validators=[validate_ip_or_fqdn_with_port],
        help_text="IP address or FQDN of the MDS switch with optional port (e.g., 192.168.1.1, 192.168.1.1:8443, mds.example.com, or mds.example.com:8443)",
    )

    username = models.CharField(
        max_length=150, help_text="Username for MDS switch authentication"
    )

    password = models.CharField(
        max_length=255, help_text="Encrypted password for MDS switch authentication"
    )

    fabric = models.CharField(
        max_length=1,
        choices=[("A", "Fabric A"), ("B", "Fabric B")],
        default="A",
        help_text="SAN Fabric designation (A or B)",
    )

    description = models.TextField(
        blank=True, null=True, help_text="Description or notes about this MDS switch"
    )

    is_active = models.BooleanField(
        default=True, help_text="Whether this MDS switch is currently active"
    )

    created_at = models.DateTimeField(
        auto_now_add=True, help_text="Timestamp when the record was created"
    )

    updated_at = models.DateTimeField(
        auto_now=True, help_text="Timestamp when the record was last updated"
    )

    # New field: default zoneset name for this MDS
    default_zoneset = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Default SAN zoneset name to use on this MDS",
    )

    # New field: mark this MDS as the default for its fabric
    is_default_for_fabric = models.BooleanField(
        default=False,
        help_text="Set this MDS as the default device for its fabric (A or B)",
    )

    display_order = models.IntegerField(
        default=0,
        help_text="Display order for drag-and-drop reordering",
    )

    is_connected = models.BooleanField(
        null=True,
        default=None,
        help_text="Connectivity status from last test (True=connected, False=failed, None=not tested)",
    )

    active_zones = models.JSONField(
        default=list,
        blank=True,
        help_text="Active zones with members retrieved from the MDS switch during connectivity test",
    )

    software_version = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="NX-OS software version retrieved from the MDS switch during connectivity test",
    )

    chassis_id = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Chassis identification string from the MDS switch",
    )

    class Meta:
        """
        Meta class for MDS Switch model configuration.

        Defines metadata options including verbose names for admin interface,
        default ordering by creation date (newest first), and database indexes
        for optimized queries on ip_address and is_active fields.
        """

        verbose_name = "MDS Switch"
        verbose_name_plural = "MDS Switches"
        ordering = ["display_order", "-created_at"]
        indexes = [
            models.Index(fields=["ip_address"]),
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.ip_address})"

    def save(self, *args, **kwargs):
        """
        Override save method to ensure IP address/FQDN validation and enforce
        only one default MDS per fabric.
        """
        # Validate IP address or FQDN format (with optional port)
        try:
            validate_ip_or_fqdn_with_port(self.ip_address)
        except ValidationError as e:
            raise ValidationError(f"Invalid IP address or FQDN format: {e}")

        # If this MDS is marked as default for its fabric, unset any other defaults
        if self.is_default_for_fabric:
            # Find all other MDS instances with the same fabric that are marked as default
            other_defaults = MDS.objects.filter(
                fabric=self.fabric, is_default_for_fabric=True
            ).exclude(pk=self.pk)

            # Unset the default flag for any other MDS in the same fabric
            if other_defaults.exists():
                other_defaults.update(is_default_for_fabric=False)

        super().save(*args, **kwargs)


# =========================================================================
# INTERSIGHT ACCOUNT MODEL
# =========================================================================


class Intersight(models.Model):
    """
    Model representing a Cisco Intersight account.

    This model stores the connection details and credentials for Intersight accounts
    that will be used for UCS server profile and vHBA management.
    """

    DEPLOYMENT_MODE_CHOICES = [
        ("saas", "SaaS"),
        ("appliance", "Appliance"),
    ]

    SAAS_REGION_CHOICES = [
        ("usa", "USA Instance"),
        ("europe", "Europe Instance"),
    ]

    SAAS_REGION_URLS = {
        "usa": "https://intersight.com",
        "europe": "https://eu-central-1.intersight.com",
    }

    name = models.CharField(
        max_length=100,
        unique=True,
        help_text="Friendly name for the Intersight account",
    )

    deployment_mode = models.CharField(
        max_length=20,
        choices=DEPLOYMENT_MODE_CHOICES,
        default="saas",
        help_text="Deployment mode: SaaS or Appliance",
    )

    saas_region = models.CharField(
        max_length=20,
        choices=SAAS_REGION_CHOICES,
        blank=True,
        default="usa",
        help_text="SaaS region (only applicable for SaaS mode)",
    )

    url = models.URLField(
        validators=[validate_https_url],
        help_text="Intersight API URL (must start with https://)",
    )

    key_id = models.CharField(max_length=255, help_text="Intersight API key ID")

    private_key_file = models.FileField(
        upload_to="intersight_keys/",
        blank=True,
        null=True,
        help_text="Upload the Intersight private key file",
    )

    private_key_text = models.TextField(
        blank=True, null=True, help_text="Paste the encrypted private key content here"
    )

    description = models.TextField(
        blank=True,
        null=True,
        help_text="Description or notes about this Intersight account",
    )

    is_active = models.BooleanField(
        default=True, help_text="Whether this Intersight account is currently active"
    )

    # New field: mark this Intersight account as the default
    is_default_account = models.BooleanField(
        default=False,
        help_text="Set this Intersight account as the default for deployment operations",
    )

    default_organization = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Default organization name for this Intersight account. If specified, will be auto-selected in the basic wizard.",
    )

    created_at = models.DateTimeField(
        auto_now_add=True, help_text="Timestamp when the record was created"
    )

    updated_at = models.DateTimeField(
        auto_now=True, help_text="Timestamp when the record was last updated"
    )

    display_order = models.IntegerField(
        default=0,
        help_text="Display order for drag-and-drop reordering",
    )

    is_connected = models.BooleanField(
        null=True,
        default=None,
        help_text="Connectivity status from last test (True=connected, False=failed, None=not tested)",
    )

    class Meta:
        """
        Meta class for Intersight account model configuration.

        Defines metadata options including verbose names for admin interface,
        default ordering by creation date (newest first), and database indexes
        for optimized queries on key_id and is_active fields.
        """

        verbose_name = "Intersight Account"
        verbose_name_plural = "Intersight Accounts"
        ordering = ["display_order", "-created_at"]
        indexes = [
            models.Index(fields=["key_id"]),
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.key_id})"

    def clean(self):
        """
        Validate that at least one private key method is provided.
        """
        if not self.private_key_file and not self.private_key_text:
            raise ValidationError(
                "Please provide either a private key file or private key text content."
            )

        if self.private_key_file and self.private_key_text:
            raise ValidationError(
                "Please provide only one method: either a private key file OR text content, not both."
            )

    def save(self, *args, **kwargs):
        """
        Override save method to enforce only one default Intersight account.
        """
        # If this Intersight account is marked as default, unset any other defaults
        if self.is_default_account:
            # Find all other Intersight instances marked as default
            other_defaults = Intersight.objects.filter(is_default_account=True).exclude(
                pk=self.pk
            )

            # Unset the default flag for any other Intersight account
            if other_defaults.exists():
                other_defaults.update(is_default_account=False)

        super().save(*args, **kwargs)


# =========================================================================
# STORAGE ARRAY MODEL
# =========================================================================


class Storage(models.Model):
    """
    Model representing a Storage Array device.

    This model stores the connection details and configuration for storage arrays
    that will be used for SAN zoning and LUN management.
    """

    VENDOR_CHOICES = [
        ("NetApp", "NetApp"),
        ("Hitachi", "Hitachi"),
    ]

    name = models.CharField(
        max_length=100, unique=True, help_text="Friendly name for the storage array"
    )

    vendor = models.CharField(
        max_length=100,
        choices=VENDOR_CHOICES,
        default="NetApp",
        help_text="Storage array vendor",
    )

    model = models.CharField(
        max_length=100, blank=True, null=True, help_text="Storage array model"
    )

    ip_address = models.CharField(
        max_length=255,
        unique=True,
        validators=[validate_ip_or_fqdn_with_port],
        help_text="Management IP address or FQDN of the storage array with optional port (e.g., 192.168.1.1, 192.168.1.1:8443, storage.example.com, or storage.example.com:8443)",
    )

    username = models.CharField(
        max_length=150,
        default="admin",
        help_text="Username for storage array authentication",
    )

    password = models.CharField(
        max_length=255,
        default="",
        help_text="Password for storage array authentication",
    )

    wwpn_fabric_a = models.JSONField(
        default=list,
        blank=True,
        help_text="List of WWPNs for Fabric A (format: ['50:00:00:00:00:00:00:01', '50:00:00:00:00:00:00:02'])",
    )

    wwpn_fabric_b = models.JSONField(
        default=list,
        blank=True,
        help_text="List of WWPNs for Fabric B (format: ['50:00:00:00:00:00:00:03', '50:00:00:00:00:00:00:04'])",
    )

    description = models.TextField(
        blank=True, null=True, help_text="Description or notes about this storage array"
    )

    is_active = models.BooleanField(
        default=True, help_text="Whether this storage array is currently active"
    )

    created_at = models.DateTimeField(
        auto_now_add=True, help_text="Timestamp when the record was created"
    )

    updated_at = models.DateTimeField(
        auto_now=True, help_text="Timestamp when the record was last updated"
    )

    # New field: default SVM for NetApp (optional for other vendors)
    default_svm = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Default NetApp SVM name associated with this storage array",
    )

    # New field: storage system ID for Hitachi arrays
    storage_system_id = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Hitachi storage system ID (e.g., '643706')",
    )

    # New field: mark this storage array as the default
    is_default_storage_array = models.BooleanField(
        default=False,
        help_text="Set this storage array as the default for deployment operations",
    )

    # New fields: default Hitachi ports for each fabric
    default_fabric_a_ports = models.TextField(
        blank=True,
        null=True,
        help_text="Default Hitachi storage ports for Fabric A (comma-separated, e.g., 'CL1-A, CL2-A')",
    )

    default_fabric_b_ports = models.TextField(
        blank=True,
        null=True,
        help_text="Default Hitachi storage ports for Fabric B (comma-separated, e.g., 'CL3-A, CL4-A')",
    )

    display_order = models.IntegerField(
        default=0,
        help_text="Display order for drag-and-drop reordering",
    )

    is_connected = models.BooleanField(
        null=True,
        default=None,
        help_text="Connectivity status from last test (True=connected, False=failed, None=not tested)",
    )

    class Meta:
        """
        Meta class for Storage Array model configuration.

        Defines metadata options including verbose names for admin interface,
        default ordering by creation date (newest first), and database indexes
        for optimized queries on ip_address and is_active fields.
        """

        verbose_name = "Storage Array"
        verbose_name_plural = "Storage Arrays"
        ordering = ["display_order", "-created_at"]
        indexes = [
            models.Index(fields=["ip_address"]),
            models.Index(fields=["is_active"]),
            models.Index(fields=["vendor"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.vendor})"

    def save(self, *args, **kwargs):
        """
        Override save method to ensure IP address/FQDN validation and enforce
        only one default storage array.
        """
        # Validate IP address or FQDN format (with optional port)
        try:
            validate_ip_or_fqdn_with_port(self.ip_address)
        except ValidationError as e:
            raise ValidationError(f"Invalid IP address or FQDN format: {e}")

        # If this storage array is marked as default, unset any other defaults
        if self.is_default_storage_array:
            # Find all other Storage instances marked as default
            other_defaults = Storage.objects.filter(
                is_default_storage_array=True
            ).exclude(pk=self.pk)

            # Unset the default flag for any other storage array
            if other_defaults.exists():
                other_defaults.update(is_default_storage_array=False)

        super().save(*args, **kwargs)


# =========================================================================
# DEPLOYMENT HISTORY MODEL
# =========================================================================


class Deployment(models.Model):
    """
    Model representing a SAN deployment history record.

    This model stores the details and results of each deployment made through
    the UCS SAN Builder, allowing users to track what configurations were deployed
    and when they were deployed.
    """

    STATUS_CHOICES = [
        ("success", "Successful"),
        ("partial", "Partial (some failures)"),
        ("failed", "Failed"),
    ]

    server_profile_name = models.CharField(
        max_length=255, help_text="Name of the UCS server profile deployed"
    )

    intersight_account = models.CharField(
        max_length=255, help_text="Intersight account name used for deployment"
    )

    organization_name = models.CharField(
        max_length=255, help_text="Intersight organization name"
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="success",
        help_text="Overall deployment status",
    )

    fabric_a_device = models.ForeignKey(
        MDS,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deployments_fabric_a",
        help_text="MDS device used for Fabric A",
    )

    fabric_b_device = models.ForeignKey(
        MDS,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deployments_fabric_b",
        help_text="MDS device used for Fabric B",
    )

    fabric_a_config = models.JSONField(
        null=True,
        blank=True,
        help_text="Configuration deployed to Fabric A (aliases data)",
    )

    fabric_b_config = models.JSONField(
        null=True,
        blank=True,
        help_text="Configuration deployed to Fabric B (aliases data)",
    )

    deployment_steps = models.JSONField(
        default=list, help_text="Detailed steps and results of the deployment"
    )

    created_at = models.DateTimeField(
        auto_now_add=True, help_text="Timestamp when the deployment was created"
    )

    updated_at = models.DateTimeField(
        auto_now=True, help_text="Timestamp when the deployment record was last updated"
    )

    class Meta:
        """
        Meta class for Deployment model configuration.

        Defines metadata options including verbose names for admin interface,
        default ordering by creation date (newest first), and database indexes
        for optimized queries on status and created_at fields.
        """

        verbose_name = "Deployment"
        verbose_name_plural = "Deployments"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["-created_at"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.server_profile_name} - {self.status} - {self.created_at.strftime('%Y-%m-%d %H:%M:%S')}"
