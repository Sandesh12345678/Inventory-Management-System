from django.urls import path

from . import views


urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    # Products / Inventory
    path("products/", views.product_list, name="product_list"),
    path("products/export/", views.product_export_csv, name="product_export_csv"),
    path("products/add/", views.product_create, name="product_create"),
    path("products/<int:pk>/", views.product_detail, name="product_detail"),
    path("products/<int:pk>/edit/", views.product_edit, name="product_edit"),
    path("products/<int:pk>/delete/", views.product_delete, name="product_delete"),
    path(
        "products/<int:pk>/suppliers/<int:link_id>/remove/",
        views.product_supplier_remove,
        name="product_supplier_remove",
    ),
    # Movements, transfers, adjustments
    path("movements/", views.movement_list, name="movement_list"),
    path("movements/export/", views.movement_export_csv, name="movement_export_csv"),
    path("movements/transfer/", views.stock_transfer, name="stock_transfer"),
    path("movements/adjust/", views.stock_adjust, name="stock_adjust"),
    # Warehouse Locations
    path("locations/", views.location_list, name="location_list"),
    path("locations/add/", views.location_create, name="location_create"),
    path("locations/<int:pk>/", views.location_detail, name="location_detail"),
    path("locations/<int:pk>/edit/", views.location_edit, name="location_edit"),
    # Suppliers
    path("suppliers/", views.supplier_list, name="supplier_list"),
    path("suppliers/add/", views.supplier_create, name="supplier_create"),
    path("suppliers/<int:pk>/", views.supplier_detail, name="supplier_detail"),
    path("suppliers/<int:pk>/edit/", views.supplier_edit, name="supplier_edit"),
    # Customers
    path("customers/", views.customer_list, name="customer_list"),
    path("customers/add/", views.customer_create, name="customer_create"),
    path("customers/<int:pk>/", views.customer_detail, name="customer_detail"),
    path("customers/<int:pk>/edit/", views.customer_edit, name="customer_edit"),
    # Stock Receipts (Inbound from Suppliers)
    path("receipts/", views.receipt_list, name="receipt_list"),
    path("receipts/add/", views.receipt_create, name="receipt_create"),
    path("receipts/<int:pk>/", views.receipt_detail, name="receipt_detail"),
    path("receipts/<int:pk>/confirm/", views.receipt_confirm, name="receipt_confirm"),
    path("receipts/<int:pk>/cancel/", views.receipt_cancel, name="receipt_cancel"),
    # Dispatch Orders (Outbound to Customers)
    path("orders/", views.order_list, name="order_list"),
    path("orders/add/", views.order_create, name="order_create"),
    path("orders/<int:pk>/", views.order_detail, name="order_detail"),
    path("orders/<int:pk>/slip/", views.order_packing_slip, name="order_packing_slip"),
    path("orders/<int:pk>/approve/", views.order_approve, name="order_approve"),
    path("orders/<int:pk>/pack/", views.order_pack, name="order_pack"),
    path("orders/<int:pk>/dispatch/", views.order_dispatch, name="order_dispatch"),
    path("orders/<int:pk>/cancel/", views.order_cancel, name="order_cancel"),
]
