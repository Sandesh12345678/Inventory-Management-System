from django.contrib import admin

from .models import (
    Customer,
    DispatchOrder,
    DispatchOrderItem,
    LocationStock,
    Product,
    ProductSupplier,
    StockMovement,
    StockReceipt,
    StockReceiptItem,
    Supplier,
    WarehouseLocation,
)


class ProductSupplierInline(admin.TabularInline):
    model = ProductSupplier
    extra = 1


class LocationStockInline(admin.TabularInline):
    model = LocationStock
    extra = 0


@admin.register(WarehouseLocation)
class WarehouseLocationAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "zone", "capacity", "is_active")
    list_filter = ("zone", "is_active")
    search_fields = ("code", "name", "zone")


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "contact_person", "email", "lead_time_days", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "name", "contact_person", "email")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "contact_person", "email", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "name", "contact_person", "email")


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "sku",
        "name",
        "category",
        "primary_supplier",
        "location_display",
        "quantity",
        "reserved_quantity",
        "is_active",
    )
    search_fields = ("name", "sku", "category")
    list_filter = ("category", "is_active", "primary_supplier")
    inlines = [ProductSupplierInline, LocationStockInline]


class StockReceiptItemInline(admin.TabularInline):
    model = StockReceiptItem
    extra = 1


@admin.register(StockReceipt)
class StockReceiptAdmin(admin.ModelAdmin):
    list_display = ("receipt_number", "supplier", "reference_number", "status", "received_at")
    list_filter = ("status", "supplier")
    search_fields = ("receipt_number", "reference_number", "supplier__name")
    inlines = [StockReceiptItemInline]


class DispatchOrderItemInline(admin.TabularInline):
    model = DispatchOrderItem
    extra = 1


@admin.register(DispatchOrder)
class DispatchOrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "customer",
        "priority",
        "status",
        "requested_date",
        "dispatched_at",
    )
    list_filter = ("status", "priority", "customer")
    search_fields = ("order_number", "customer__name", "tracking_number")
    inlines = [DispatchOrderItemInline]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "movement_type",
        "product",
        "quantity",
        "balance_after",
        "reference",
    )
    list_filter = ("movement_type", "created_at")
    search_fields = ("product__name", "product__sku", "reference", "note")
