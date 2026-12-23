import csv
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.db.models import Count, F, ProtectedError, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    CustomerForm,
    DispatchFulfillForm,
    DispatchOrderForm,
    DispatchOrderItemFormSet,
    ProductForm,
    ProductSupplierForm,
    StockAdjustmentForm,
    StockMovementForm,
    StockReceiptForm,
    StockReceiptItemFormSet,
    SupplierForm,
    TransferForm,
    WarehouseLocationForm,
)
from .models import (
    Customer,
    DispatchOrder,
    LocationStock,
    Product,
    ProductSupplier,
    StockMovement,
    StockReceipt,
    Supplier,
    WarehouseLocation,
)
from .services import (
    StockError,
    adjust_stock_to_count,
    approve_dispatch_order,
    cancel_dispatch_order,
    cancel_receipt,
    confirm_receipt,
    fulfill_dispatch_order,
    generate_code,
    mark_order_packing,
    record_stock_movement,
)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

def dashboard(request):
    products = Product.objects.all()
    category_totals = {}
    inventory_value = Decimal("0.00")
    reserved_total = 0
    for category, quantity, reserved, cost_price in products.values_list(
        "category", "quantity", "reserved_quantity", "cost_price"
    ):
        label = category or "Uncategorized"
        category_totals[label] = category_totals.get(label, 0) + quantity
        reserved_total += reserved
        inventory_value += (cost_price or Decimal("0.00")) * quantity

    unit_count = products.aggregate(total=Sum("quantity"))["total"] or 0
    max_category_qty = max(category_totals.values(), default=1) or 1
    category_rows = [
        (label, qty, round((qty / max_category_qty) * 100))
        for label, qty in sorted(category_totals.items())
    ]

    low_stock_qs = products.filter(quantity__lte=F("low_stock_threshold")).order_by("quantity", "name")
    pending_orders_qs = (
        DispatchOrder.objects.select_related("customer")
        .filter(status__in=[DispatchOrder.PENDING, DispatchOrder.APPROVED, DispatchOrder.PACKING])
        .order_by("requested_date", "-created_at")
    )
    draft_receipts_count = StockReceipt.objects.filter(status=StockReceipt.DRAFT).count()

    since = timezone.now() - timedelta(days=30)
    recent_in = (
        StockMovement.objects.filter(
            movement_type__in=[StockMovement.IN, StockMovement.RETURN],
            created_at__gte=since,
        ).aggregate(total=Sum("quantity"))["total"]
        or 0
    )
    recent_out = (
        StockMovement.objects.filter(
            movement_type=StockMovement.OUT, created_at__gte=since
        ).aggregate(total=Sum("quantity"))["total"]
        or 0
    )
    recent_transfers = StockMovement.objects.filter(
        movement_type=StockMovement.TRANSFER, created_at__gte=since
    ).count()

    locations = (
        WarehouseLocation.objects.filter(is_active=True)
        .annotate(annotated_units=Sum("stock_items__quantity"))
        .order_by("zone", "code")[:6]
    )

    context = {
        "product_count": products.count(),
        "unit_count": unit_count,
        "reserved_count": reserved_total,
        "available_count": max(0, unit_count - reserved_total),
        "inventory_value": inventory_value,
        "low_stock_count": low_stock_qs.count(),
        "out_of_stock_count": products.filter(quantity=0).count(),
        "low_stock_products": low_stock_qs[:6],
        "pending_orders_count": pending_orders_qs.count(),
        "pending_orders": pending_orders_qs[:5],
        "draft_receipts_count": draft_receipts_count,
        "supplier_count": Supplier.objects.filter(is_active=True).count(),
        "customer_count": Customer.objects.filter(is_active=True).count(),
        "recent_in": recent_in,
        "recent_out": recent_out,
        "recent_transfers": recent_transfers,
        "locations": locations,
        "recent_movements": StockMovement.objects.select_related(
            "product", "supplier", "customer", "from_location", "to_location"
        )[:8],
        "category_totals": sorted(category_totals.items()),
        "category_rows": category_rows,
    }
    return render(request, "inventory/dashboard.html", context)


# ---------------------------------------------------------------------------
# Products / Inventory
# ---------------------------------------------------------------------------

def product_list(request):
    query = request.GET.get("q", "").strip()
    category_filter = request.GET.get("category", "").strip()
    supplier_filter = request.GET.get("supplier", "").strip()
    low_only = request.GET.get("low") == "1"
    out_only = request.GET.get("out") == "1"

    products = Product.objects.select_related("storage_location", "primary_supplier")
    if query:
        products = products.filter(
            Q(name__icontains=query)
            | Q(sku__icontains=query)
            | Q(category__icontains=query)
            | Q(location__icontains=query)
            | Q(storage_location__code__icontains=query)
            | Q(primary_supplier__name__icontains=query)
        )
    if category_filter:
        products = products.filter(category=category_filter)
    if supplier_filter:
        products = products.filter(
            Q(primary_supplier_id=supplier_filter) | Q(suppliers__id=supplier_filter)
        ).distinct()
    if out_only:
        products = products.filter(quantity=0)
    elif low_only:
        products = products.filter(quantity__lte=F("low_stock_threshold"))

    categories = (
        Product.objects.exclude(category="")
        .values_list("category", flat=True)
        .distinct()
        .order_by("category")
    )
    suppliers = Supplier.objects.filter(is_active=True)

    return render(
        request,
        "inventory/product_list.html",
        {
            "products": products,
            "query": query,
            "category_filter": category_filter,
            "supplier_filter": supplier_filter,
            "categories": categories,
            "suppliers": suppliers,
            "low_only": low_only,
            "out_only": out_only,
        },
    )


def product_export_csv(request):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="inventory_export.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "SKU",
            "Name",
            "Category",
            "Primary Supplier",
            "Location",
            "On Hand",
            "Reserved",
            "Available",
            "Unit",
            "Low Stock Threshold",
            "Cost Price",
            "Unit Price",
            "Status",
        ]
    )
    for p in Product.objects.select_related("storage_location", "primary_supplier"):
        writer.writerow(
            [
                p.sku,
                p.name,
                p.category,
                p.primary_supplier.name if p.primary_supplier else "",
                p.location_display,
                p.quantity,
                p.reserved_quantity,
                p.available_quantity,
                p.unit,
                p.low_stock_threshold,
                p.cost_price,
                p.unit_price,
                p.stock_status_label,
            ]
        )
    return response


def product_detail(request, pk):
    product = get_object_or_404(
        Product.objects.select_related("storage_location", "primary_supplier"), pk=pk
    )
    form = StockMovementForm(request.POST or None)
    supplier_form = ProductSupplierForm()

    if request.method == "POST":
        action = request.POST.get("action", "movement")
        if action == "add_supplier":
            supplier_form = ProductSupplierForm(request.POST)
            if supplier_form.is_valid():
                link = supplier_form.save(commit=False)
                link.product = product
                if ProductSupplier.objects.filter(
                    product=product, supplier=link.supplier
                ).exists():
                    messages.error(request, "This supplier is already linked to this product.")
                else:
                    if link.is_preferred:
                        ProductSupplier.objects.filter(product=product).update(is_preferred=False)
                        product.primary_supplier = link.supplier
                        product.save(update_fields=["primary_supplier", "updated_at"])
                    link.save()
                    messages.success(request, f"Linked supplier {link.supplier.name}.")
                    return redirect("product_detail", pk=pk)
        elif form.is_valid():
            cd = form.cleaned_data
            try:
                record_stock_movement(
                    product_id=pk,
                    movement_type=cd["movement_type"],
                    quantity=cd["quantity"],
                    supplier=cd.get("supplier"),
                    from_location=cd.get("from_location"),
                    to_location=cd.get("to_location"),
                    reference=cd.get("reference", ""),
                    note=cd.get("note", ""),
                )
            except StockError as exc:
                form.add_error("quantity", str(exc))
            else:
                messages.success(request, "Stock movement recorded.")
                return redirect("product_detail", pk=pk)

    return render(
        request,
        "inventory/product_detail.html",
        {
            "product": product,
            "form": form,
            "supplier_form": supplier_form,
            "supplier_links": product.supplier_links.select_related("supplier"),
            "location_stocks": product.location_stocks.select_related("location"),
            "movements": product.movements.select_related(
                "supplier", "customer", "from_location", "to_location"
            )[:20],
        },
    )


@require_POST
def product_supplier_remove(request, pk, link_id):
    link = get_object_or_404(ProductSupplier, pk=link_id, product_id=pk)
    link.delete()
    messages.success(request, "Supplier removed from product.")
    return redirect("product_detail", pk=pk)


def product_create(request):
    form = ProductForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        product = form.save()
        messages.success(request, "Product added.")
        return redirect("product_detail", pk=product.pk)
    return render(
        request, "inventory/product_form.html", {"form": form, "title": "Add product"}
    )


def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    form = ProductForm(request.POST or None, instance=product)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Product updated.")
        return redirect("product_detail", pk=product.pk)
    return render(
        request, "inventory/product_form.html", {"form": form, "title": "Edit product"}
    )


def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        try:
            product.delete()
        except ProtectedError:
            messages.error(
                request,
                "Cannot delete a product referenced by receipts or dispatch orders. "
                "Mark it inactive instead.",
            )
            return redirect("product_detail", pk=pk)
        messages.success(request, "Product deleted.")
        return redirect("product_list")
    return render(request, "inventory/product_confirm_delete.html", {"product": product})


# ---------------------------------------------------------------------------
# Movements, Transfers, Adjustments
# ---------------------------------------------------------------------------

def movement_list(request):
    movements = StockMovement.objects.select_related(
        "product", "supplier", "customer", "from_location", "to_location", "receipt", "dispatch_order"
    )
    query = request.GET.get("q", "").strip()
    movement_type = request.GET.get("type", "").strip()
    if query:
        movements = movements.filter(
            Q(product__name__icontains=query)
            | Q(product__sku__icontains=query)
            | Q(reference__icontains=query)
            | Q(note__icontains=query)
            | Q(supplier__name__icontains=query)
            | Q(customer__name__icontains=query)
            | Q(from_location__code__icontains=query)
            | Q(to_location__code__icontains=query)
        )
    if movement_type:
        movements = movements.filter(movement_type=movement_type)

    return render(
        request,
        "inventory/movement_list.html",
        {
            "movements": movements[:200],
            "query": query,
            "movement_type": movement_type,
            "movement_types": StockMovement.MOVEMENT_TYPES,
        },
    )


def movement_export_csv(request):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="stock_movements.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "Date",
            "Type",
            "Product",
            "SKU",
            "Quantity",
            "Delta",
            "Balance After",
            "From Location",
            "To Location",
            "Supplier / Customer",
            "Reference",
            "Note",
        ]
    )
    for m in StockMovement.objects.select_related(
        "product", "supplier", "customer", "from_location", "to_location"
    ):
        writer.writerow(
            [
                m.created_at.strftime("%Y-%m-%d %H:%M"),
                m.get_movement_type_display(),
                m.product.name,
                m.product.sku,
                m.quantity,
                m.quantity_delta,
                m.balance_after,
                m.from_location.code if m.from_location else "",
                m.to_location.code if m.to_location else "",
                m.party_display if m.party_display != "—" else "",
                m.reference,
                m.note,
            ]
        )
    return response


def stock_transfer(request):
    initial = {}
    if request.GET.get("product"):
        initial["product"] = request.GET.get("product")
    form = TransferForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        try:
            record_stock_movement(
                product_id=cd["product"].pk,
                movement_type=StockMovement.TRANSFER,
                quantity=cd["quantity"],
                from_location=cd["from_location"],
                to_location=cd["to_location"],
                reference=cd["reference"] or generate_code(StockMovement, "reference", "TRF"),
                note=cd["note"],
            )
        except StockError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(
                request,
                f"Transferred {cd['quantity']} × {cd['product'].sku} "
                f"from {cd['from_location'].code} to {cd['to_location'].code}.",
            )
            return redirect("movement_list")
    recent_transfers = StockMovement.objects.filter(
        movement_type=StockMovement.TRANSFER
    ).select_related("product", "from_location", "to_location")[:10]
    return render(
        request,
        "inventory/stock_transfer.html",
        {"form": form, "recent_transfers": recent_transfers},
    )


def stock_adjust(request):
    initial = {}
    if request.GET.get("product"):
        initial["product"] = request.GET.get("product")
    form = StockAdjustmentForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        try:
            adjust_stock_to_count(
                product_id=cd["product"].pk,
                counted_quantity=cd["counted_quantity"],
                location=cd.get("location"),
                reason=cd["reason"],
                reference=cd.get("reference") or "CYCLE-COUNT",
            )
        except StockError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(
                request,
                f"Adjusted {cd['product'].sku} stock to {cd['counted_quantity']}.",
            )
            return redirect("product_detail", pk=cd["product"].pk)
    recent_adjustments = StockMovement.objects.filter(
        movement_type=StockMovement.ADJUST
    ).select_related("product", "from_location", "to_location")[:10]
    return render(
        request,
        "inventory/stock_adjust.html",
        {"form": form, "recent_adjustments": recent_adjustments},
    )


# ---------------------------------------------------------------------------
# Warehouse Locations
# ---------------------------------------------------------------------------

def location_list(request):
    locations = (
        WarehouseLocation.objects.annotate(
            annotated_units=Sum("stock_items__quantity"),
            sku_count=Count("stock_items", distinct=True),
        )
        .order_by("zone", "code")
    )
    query = request.GET.get("q", "").strip()
    if query:
        locations = locations.filter(
            Q(code__icontains=query) | Q(name__icontains=query) | Q(zone__icontains=query)
        )
    return render(
        request,
        "inventory/location_list.html",
        {"locations": locations, "query": query},
    )


def location_detail(request, pk):
    location = get_object_or_404(WarehouseLocation, pk=pk)
    stocks = LocationStock.objects.filter(location=location).select_related("product")
    movements = StockMovement.objects.filter(
        Q(from_location=location) | Q(to_location=location)
    ).select_related("product", "from_location", "to_location")[:20]
    return render(
        request,
        "inventory/location_detail.html",
        {"location": location, "stocks": stocks, "movements": movements},
    )


def location_create(request):
    form = WarehouseLocationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        loc = form.save()
        messages.success(request, f"Location {loc.code} created.")
        return redirect("location_detail", pk=loc.pk)
    return render(
        request,
        "inventory/simple_form.html",
        {
            "form": form,
            "title": "Add location",
            "eyebrow": "WAREHOUSE",
            "subtitle": "Create a storage zone, aisle, rack, or bin.",
            "cancel_url": "location_list",
            "breadcrumb_parent": "Locations",
        },
    )


def location_edit(request, pk):
    location = get_object_or_404(WarehouseLocation, pk=pk)
    form = WarehouseLocationForm(request.POST or None, instance=location)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Location {location.code} updated.")
        return redirect("location_detail", pk=location.pk)
    return render(
        request,
        "inventory/simple_form.html",
        {
            "form": form,
            "title": f"Edit {location.code}",
            "eyebrow": "WAREHOUSE",
            "subtitle": "Update bin metadata and capacity.",
            "cancel_url": "location_list",
            "breadcrumb_parent": "Locations",
        },
    )


# ---------------------------------------------------------------------------
# Suppliers
# ---------------------------------------------------------------------------

def supplier_list(request):
    query = request.GET.get("q", "").strip()
    suppliers = Supplier.objects.annotate(
        product_count=Count("product_links", distinct=True),
        receipt_count=Count("receipts", distinct=True),
    )
    if query:
        suppliers = suppliers.filter(
            Q(name__icontains=query)
            | Q(code__icontains=query)
            | Q(contact_person__icontains=query)
            | Q(email__icontains=query)
        )
    return render(
        request,
        "inventory/supplier_list.html",
        {"suppliers": suppliers, "query": query},
    )


def supplier_detail(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    product_links = supplier.product_links.select_related("product")
    receipts = supplier.receipts.all()[:15]
    return render(
        request,
        "inventory/supplier_detail.html",
        {"supplier": supplier, "product_links": product_links, "receipts": receipts},
    )


def supplier_create(request):
    initial = {"code": generate_code(Supplier, "code", "SUP", pad=3)}
    form = SupplierForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        supplier = form.save()
        messages.success(request, f"Supplier {supplier.name} added.")
        return redirect("supplier_detail", pk=supplier.pk)
    return render(
        request,
        "inventory/simple_form.html",
        {
            "form": form,
            "title": "Add supplier",
            "eyebrow": "PARTNERS",
            "subtitle": "Register a vendor that supplies products to your warehouse.",
            "cancel_url": "supplier_list",
            "breadcrumb_parent": "Suppliers",
        },
    )


def supplier_edit(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    form = SupplierForm(request.POST or None, instance=supplier)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Supplier {supplier.name} updated.")
        return redirect("supplier_detail", pk=supplier.pk)
    return render(
        request,
        "inventory/simple_form.html",
        {
            "form": form,
            "title": f"Edit {supplier.name}",
            "eyebrow": "PARTNERS",
            "subtitle": "Update supplier contact and lead-time details.",
            "cancel_url": "supplier_list",
            "breadcrumb_parent": "Suppliers",
        },
    )


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------

def customer_list(request):
    query = request.GET.get("q", "").strip()
    customers = Customer.objects.annotate(order_count=Count("dispatch_orders", distinct=True))
    if query:
        customers = customers.filter(
            Q(name__icontains=query)
            | Q(code__icontains=query)
            | Q(contact_person__icontains=query)
            | Q(email__icontains=query)
        )
    return render(
        request,
        "inventory/customer_list.html",
        {"customers": customers, "query": query},
    )


def customer_detail(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    orders = customer.dispatch_orders.all()[:20]
    return render(
        request,
        "inventory/customer_detail.html",
        {"customer": customer, "orders": orders},
    )


def customer_create(request):
    initial = {"code": generate_code(Customer, "code", "CUS", pad=3)}
    form = CustomerForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        customer = form.save()
        messages.success(request, f"Customer {customer.name} added.")
        return redirect("customer_detail", pk=customer.pk)
    return render(
        request,
        "inventory/simple_form.html",
        {
            "form": form,
            "title": "Add customer",
            "eyebrow": "PARTNERS",
            "subtitle": "Register a customer that receives dispatched orders.",
            "cancel_url": "customer_list",
            "breadcrumb_parent": "Customers",
        },
    )


def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    form = CustomerForm(request.POST or None, instance=customer)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Customer {customer.name} updated.")
        return redirect("customer_detail", pk=customer.pk)
    return render(
        request,
        "inventory/simple_form.html",
        {
            "form": form,
            "title": f"Edit {customer.name}",
            "eyebrow": "PARTNERS",
            "subtitle": "Update customer contact and shipping address.",
            "cancel_url": "customer_list",
            "breadcrumb_parent": "Customers",
        },
    )


# ---------------------------------------------------------------------------
# Stock Receipts (Goods Received Notes / Receiving from Suppliers)
# ---------------------------------------------------------------------------

def receipt_list(request):
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    receipts = StockReceipt.objects.select_related("supplier").prefetch_related("items")
    if query:
        receipts = receipts.filter(
            Q(receipt_number__icontains=query)
            | Q(supplier__name__icontains=query)
            | Q(reference_number__icontains=query)
        )
    if status_filter:
        receipts = receipts.filter(status=status_filter)
    return render(
        request,
        "inventory/receipt_list.html",
        {
            "receipts": receipts,
            "query": query,
            "status_filter": status_filter,
            "statuses": StockReceipt.STATUS_CHOICES,
        },
    )


def receipt_create(request):
    initial = {}
    if request.GET.get("supplier"):
        initial["supplier"] = request.GET.get("supplier")
    form = StockReceiptForm(request.POST or None, initial=initial)
    item_initial = []
    if request.GET.get("product"):
        product = Product.objects.filter(pk=request.GET.get("product")).first()
        if product:
            item_initial.append(
                {
                    "product": product.pk,
                    "quantity": product.reorder_quantity or 10,
                    "unit_cost": product.cost_price,
                    "to_location": product.storage_location_id,
                }
            )
    formset = StockReceiptItemFormSet(
        request.POST or None, prefix="items", initial=item_initial
    )

    if request.method == "POST" and form.is_valid() and formset.is_valid():
        receipt = form.save(commit=False)
        receipt.receipt_number = generate_code(StockReceipt, "receipt_number", "RCV")
        receipt.save()
        formset.instance = receipt
        items = formset.save(commit=False)
        for item in items:
            if not item.unit_cost:
                item.unit_cost = item.product.cost_price
            item.save()
        for deleted in formset.deleted_objects:
            deleted.delete()

        if request.POST.get("receive_now") == "1":
            try:
                confirm_receipt(receipt.pk)
            except StockError as exc:
                messages.warning(request, f"Saved as draft: {exc}")
            else:
                messages.success(
                    request, f"Receipt {receipt.receipt_number} received and stock updated."
                )
        else:
            messages.success(request, f"Draft receipt {receipt.receipt_number} created.")
        return redirect("receipt_detail", pk=receipt.pk)

    return render(
        request,
        "inventory/receipt_form.html",
        {"form": form, "formset": formset, "title": "New stock receipt"},
    )


def receipt_detail(request, pk):
    receipt = get_object_or_404(
        StockReceipt.objects.select_related("supplier").prefetch_related(
            "items__product", "items__to_location"
        ),
        pk=pk,
    )
    return render(
        request,
        "inventory/receipt_detail.html",
        {"receipt": receipt, "items": receipt.items.all()},
    )


@require_POST
def receipt_confirm(request, pk):
    try:
        receipt = confirm_receipt(pk)
    except StockError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request, f"Receipt {receipt.receipt_number} confirmed. Inventory stock updated."
        )
    return redirect("receipt_detail", pk=pk)


@require_POST
def receipt_cancel(request, pk):
    try:
        receipt = cancel_receipt(pk)
    except StockError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Receipt {receipt.receipt_number} cancelled.")
    return redirect("receipt_detail", pk=pk)


# ---------------------------------------------------------------------------
# Dispatch Orders (Incoming Customer Orders -> Fulfillment)
# ---------------------------------------------------------------------------

def order_list(request):
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    orders = DispatchOrder.objects.select_related("customer").prefetch_related("items")
    if query:
        orders = orders.filter(
            Q(order_number__icontains=query)
            | Q(customer__name__icontains=query)
            | Q(tracking_number__icontains=query)
        )
    if status_filter:
        orders = orders.filter(status=status_filter)

    status_counts = {
        "pending": DispatchOrder.objects.filter(status=DispatchOrder.PENDING).count(),
        "approved": DispatchOrder.objects.filter(status=DispatchOrder.APPROVED).count(),
        "packing": DispatchOrder.objects.filter(status=DispatchOrder.PACKING).count(),
        "dispatched": DispatchOrder.objects.filter(status=DispatchOrder.DISPATCHED).count(),
    }

    return render(
        request,
        "inventory/order_list.html",
        {
            "orders": orders,
            "query": query,
            "status_filter": status_filter,
            "statuses": DispatchOrder.STATUS_CHOICES,
            "status_counts": status_counts,
        },
    )


def order_create(request):
    initial = {}
    if request.GET.get("customer"):
        initial["customer"] = request.GET.get("customer")
    form = DispatchOrderForm(request.POST or None, initial=initial)
    formset = DispatchOrderItemFormSet(request.POST or None, prefix="items")

    if request.method == "POST" and form.is_valid() and formset.is_valid():
        order = form.save(commit=False)
        order.order_number = generate_code(DispatchOrder, "order_number", "DSP")
        if not order.shipping_address and order.customer.shipping_address:
            order.shipping_address = order.customer.shipping_address
        order.save()
        formset.instance = order
        items = formset.save(commit=False)
        for item in items:
            if not item.unit_price:
                item.unit_price = item.product.unit_price
            item.save()
        for deleted in formset.deleted_objects:
            deleted.delete()

        if request.POST.get("approve_now") == "1":
            try:
                approve_dispatch_order(order.pk)
            except StockError as exc:
                messages.warning(request, f"Order saved as pending: {exc}")
            else:
                messages.success(
                    request, f"Order {order.order_number} created and stock reserved."
                )
        else:
            messages.success(request, f"Dispatch order {order.order_number} created.")
        return redirect("order_detail", pk=order.pk)

    return render(
        request,
        "inventory/order_form.html",
        {"form": form, "formset": formset, "title": "New dispatch order"},
    )


def order_detail(request, pk):
    order = get_object_or_404(
        DispatchOrder.objects.select_related("customer").prefetch_related(
            "items__product", "items__from_location"
        ),
        pk=pk,
    )
    fulfill_form = DispatchFulfillForm(
        initial={"carrier": order.carrier, "tracking_number": order.tracking_number}
    )
    return render(
        request,
        "inventory/order_detail.html",
        {
            "order": order,
            "items": order.items.all(),
            "fulfill_form": fulfill_form,
        },
    )


def order_packing_slip(request, pk):
    order = get_object_or_404(
        DispatchOrder.objects.select_related("customer").prefetch_related(
            "items__product", "items__from_location"
        ),
        pk=pk,
    )
    return render(
        request,
        "inventory/order_packing_slip.html",
        {"order": order, "items": order.items.all()},
    )


@require_POST
def order_approve(request, pk):
    try:
        order = approve_dispatch_order(pk)
    except StockError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Order {order.order_number} approved and stock reserved.")
    return redirect("order_detail", pk=pk)


@require_POST
def order_pack(request, pk):
    try:
        order = mark_order_packing(pk)
    except StockError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Order {order.order_number} marked as packing.")
    return redirect("order_detail", pk=pk)


@require_POST
def order_dispatch(request, pk):
    form = DispatchFulfillForm(request.POST)
    carrier = ""
    tracking_number = ""
    if form.is_valid():
        carrier = form.cleaned_data.get("carrier", "")
        tracking_number = form.cleaned_data.get("tracking_number", "")
    try:
        order = fulfill_dispatch_order(
            pk, carrier=carrier, tracking_number=tracking_number
        )
    except StockError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            f"Order {order.order_number} dispatched. Inventory deducted and logged.",
        )
    return redirect("order_detail", pk=pk)


@require_POST
def order_cancel(request, pk):
    try:
        order = cancel_dispatch_order(pk)
    except StockError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            f"Order {order.order_number} cancelled. Any reserved stock has been released.",
        )
    return redirect("order_detail", pk=pk)
