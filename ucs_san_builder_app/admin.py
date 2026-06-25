from django.contrib import admin
from .models import MDS, Intersight, Storage


@admin.register(MDS)
class MDSAdmin(admin.ModelAdmin):
    """
    Admin interface for MDS model.
    """

    list_display = (
        "name",
        "model",
        "ip_address",
        "fabric",
        "is_default_for_fabric",
        "is_active",
        "created_at",
        "updated_at",
    )
    list_filter = (
        "is_active",
        "fabric",
        "is_default_for_fabric",
        "created_at",
        "updated_at",
    )
    search_fields = ("name", "model", "ip_address", "username", "description")
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        ("Basic Information", {"fields": ("name", "description", "is_active")}),
        ("Connection Details", {"fields": ("ip_address", "username", "password")}),
        (
            "SAN Configuration",
            {
                "fields": ("fabric", "is_default_for_fabric", "default_zoneset"),
                "description": "Configure fabric assignment and default values. Only one MDS per fabric can be set as default.",
            },
        ),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )


@admin.register(Intersight)
class IntersightAdmin(admin.ModelAdmin):
    """
    Admin interface for Intersight model.
    """

    list_display = (
        "name",
        "key_id",
        "default_organization",
        "is_default_account",
        "is_active",
        "created_at",
        "updated_at",
    )
    list_filter = ("is_active", "is_default_account", "created_at", "updated_at")
    search_fields = ("name", "key_id", "description")
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        ("Basic Information", {"fields": ("name", "description", "is_active")}),
        ("Connection Details", {"fields": ("url", "key_id")}),
        (
            "Authentication",
            {
                "fields": ("private_key_file", "private_key_text"),
                "description": "Provide either a private key file OR text content, not both.",
            },
        ),
        (
            "Intersight Configuration",
            {
                "fields": ("is_default_account", "default_organization"),
                "description": "Mark this as the default Intersight account. Only one account can be set as default. Specify a default organization name to auto-select it in the basic wizard.",
            },
        ),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )


@admin.register(Storage)
class StorageAdmin(admin.ModelAdmin):
    """
    Admin interface for Storage model.
    """

    list_display = (
        "name",
        "vendor",
        "model",
        "ip_address",
        "is_default_storage_array",
        "is_active",
        "created_at",
        "updated_at",
    )
    list_filter = (
        "is_active",
        "is_default_storage_array",
        "vendor",
        "created_at",
        "updated_at",
    )
    search_fields = ("name", "vendor", "model", "ip_address", "description")
    readonly_fields = ("created_at", "updated_at")

    fieldsets = (
        (
            "Basic Information",
            {"fields": ("name", "vendor", "model", "description", "is_active")},
        ),
        ("Connection Details", {"fields": ("ip_address", "username", "password")}),
        (
            "Storage Configuration",
            {
                "fields": (
                    "default_svm",
                    "storage_system_id",
                    "is_default_storage_array",
                ),
                "description": "Configure default SVM (NetApp only), storage system ID (Hitachi only), and mark this as the default storage array.",
            },
        ),
        (
            "Hitachi Fabric Ports",
            {
                "fields": (
                    "default_fabric_a_ports",
                    "default_fabric_b_ports",
                ),
                "description": "Default storage ports for Hitachi arrays (comma-separated, e.g., 'CL1-A, CL2-A')",
                "classes": ("collapse",),
            },
        ),
        (
            "Timestamps",
            {"fields": ("created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )
