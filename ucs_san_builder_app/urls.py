from django.urls import path

from . import views

app_name = "ucs_san_builder_app"

urlpatterns = [
    # =====================================================================
    # PAGE VIEWS (HTML)
    # =====================================================================
    path("", views.home, name="home"),
    path("devices/", views.device_list, name="device_list"),
    path("intersight/", views.intersight_list, name="intersight_list"),
    path("storage/", views.storage_list, name="storage_list"),
    path("build/", views.build, name="build"),
    path("deploy-progress/", views.deploy_progress, name="deploy_progress"),
    # =====================================================================
    # MDS DEVICE API
    # =====================================================================
    path("api/devices/create/", views.device_create, name="device_create"),
    path(
        "api/devices/<int:device_id>/update/",
        views.device_update,
        name="device_update",
    ),
    path(
        "api/devices/<int:device_id>/delete/",
        views.device_delete,
        name="device_delete",
    ),
    path("api/devices/reorder/", views.device_reorder, name="device_reorder"),
    path(
        "api/devices/<int:device_id>/test-connectivity/",
        views.device_test_connectivity,
        name="device_test_connectivity",
    ),
    path(
        "api/devices/<int:device_id>/detail/",
        views.device_detail,
        name="device_detail",
    ),
    # =====================================================================
    # INTERSIGHT API
    # =====================================================================
    path("api/intersight/create/", views.intersight_create, name="intersight_create"),
    path(
        "api/intersight/<int:account_id>/update/",
        views.intersight_update,
        name="intersight_update",
    ),
    path(
        "api/intersight/<int:account_id>/delete/",
        views.intersight_delete,
        name="intersight_delete",
    ),
    path(
        "api/intersight/reorder/",
        views.intersight_reorder,
        name="intersight_reorder",
    ),
    path(
        "api/intersight/<int:account_id>/test-connectivity/",
        views.intersight_test_connectivity,
        name="intersight_test_connectivity",
    ),
    path(
        "api/intersight/<int:account_id>/vhbas/",
        views.fetch_vhbas,
        name="fetch_vhbas_direct",
    ),
    # =====================================================================
    # STORAGE ARRAY API
    # =====================================================================
    path("api/storage/list/", views.storage_list_api, name="storage_list_api"),
    path("api/storage/default/", views.get_default_storage, name="get_default_storage"),
    path("api/storage/<int:storage_id>/", views.storage_detail, name="storage_detail"),
    path("api/storage/create/", views.storage_create, name="storage_create"),
    path(
        "api/storage/<int:storage_id>/update/",
        views.storage_update,
        name="storage_update",
    ),
    path(
        "api/storage/<int:storage_id>/delete/",
        views.storage_delete,
        name="storage_delete",
    ),
    path("api/storage/reorder/", views.storage_reorder, name="storage_reorder"),
    path(
        "api/storage/<int:storage_id>/test-connectivity/",
        views.storage_test_connectivity,
        name="storage_test_connectivity",
    ),
    # =====================================================================
    # BUILD WIZARD API (defaults + data fetch + deploy)
    # =====================================================================
    path(
        "api/build/get-default-intersight/",
        views.get_default_intersight,
        name="get_default_intersight",
    ),
    path(
        "api/build/get-default-mds/",
        views.get_default_mds,
        name="get_default_mds",
    ),
    path("api/build/get-orgs/", views.get_orgs, name="get_orgs"),
    path("api/build/get-profiles/", views.get_profiles, name="get_profiles"),
    path(
        "api/build/fetch-organizations/<int:account_id>/",
        views.fetch_organizations,
        name="fetch_organizations",
    ),
    path(
        "api/build/fetch-server-profiles/<int:account_id>/",
        views.fetch_server_profiles,
        name="fetch_server_profiles",
    ),
    path(
        "api/build/fetch-vhbas/<int:account_id>/",
        views.fetch_vhbas,
        name="fetch_vhbas",
    ),
    path(
        "api/build/fetch-netapp-luns/",
        views.fetch_netapp_luns,
        name="fetch_netapp_luns",
    ),
    path(
        "api/build/fetch-hitachi-volumes/",
        views.fetch_hitachi_volumes,
        name="fetch_hitachi_volumes",
    ),
    path(
        "api/build/deploy/",
        views.deploy_device_aliases,
        name="deploy_device_aliases",
    ),
    # =====================================================================
    # DEPLOYMENT HISTORY API
    # =====================================================================
    path(
        "api/deployments/history/",
        views.get_deployment_history,
        name="get_deployment_history",
    ),
    path(
        "api/deployments/<int:deployment_id>/delete/",
        views.delete_deployment,
        name="delete_deployment",
    ),
]
