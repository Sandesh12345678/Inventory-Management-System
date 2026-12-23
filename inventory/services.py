from django.db import transaction
from django.utils import timezone

from .models import (
    DispatchOrder,
    LocationStock,
    Product,
    ProductSupplier,
    StockMovement,
    StockReceipt,
)


class StockError(Exception):
    """Raised when a warehouse stock or order transition violates stock rules."""


def generate_code(model, field_name, prefix, pad=4):
    """Generate the next sequential human-readable code like RCV-0001."""
    prefix_dash = f"{prefix}-"
    existing = model.objects.filter(**{f"{field_name}__startswith": prefix_dash}).values_list(
        field_name, flat=True
    )
    max_num = 0
    for code in existing:
        suffix = code[len(prefix_dash) :]
        if suffix.isdigit():
            max_num = max(max_num, int(suffix))
    return f"{prefix_dash}{max_num + 1:0{pad}d}"


def _increase_location_stock(product, location, quantity):
    if not location or quantity <= 0:
        return
    loc_stock, _ = LocationStock.objects.select_for_update().get_or_create(
        product=product, location=location, defaults={"quantity": 0}
    )
    loc_stock.quantity += quantity
    loc_stock.save(update_fields=["quantity", "updated_at"])


def _decrease_location_stock(product, location, quantity):
    if not location or quantity <= 0:
        return
    loc_stock = LocationStock.objects.select_for_update().filter(
        product=product, location=location
    ).first()
    if loc_stock:
        loc_stock.quantity = max(0, loc_stock.quantity - quantity)
        if loc_stock.quantity == 0:
            loc_stock.delete()
        else:
            loc_stock.save(update_fields=["quantity", "updated_at"])


@transaction.atomic
def record_stock_movement(
    *,
    product_id,
    movement_type,
    quantity,
    note="",
    reference="",
    supplier=None,
    customer=None,
    from_location=None,
    to_location=None,
    receipt=None,
    dispatch_order=None,
    enforce_available=True,
):
    """Atomically mutate product stock and write a StockMovement audit entry."""
    if quantity <= 0:
        raise StockError("Quantity must be at least 1.")

    product = Product.objects.select_for_update().get(pk=product_id)

    if movement_type in (StockMovement.IN, StockMovement.RETURN):
        product.quantity += quantity
        delta = quantity
        target_loc = to_location or product.storage_location
        if target_loc:
            _increase_location_stock(product, target_loc, quantity)
            to_location = target_loc
            if not product.storage_location_id:
                product.storage_location = target_loc
                product.location = target_loc.code

    elif movement_type == StockMovement.OUT:
        max_out = product.available_quantity if enforce_available else product.quantity
        if quantity > max_out:
            if product.reserved_quantity and quantity <= product.quantity:
                raise StockError(
                    f"Only {product.available_quantity} {product.unit} available "
                    f"({product.reserved_quantity} reserved for pending orders)."
                )
            raise StockError(
                f"Cannot remove more stock than is available ({max_out} {product.unit})."
            )
        product.quantity -= quantity
        delta = -quantity
        src_loc = from_location or product.storage_location
        if src_loc:
            _decrease_location_stock(product, src_loc, quantity)
            from_location = src_loc

    elif movement_type == StockMovement.TRANSFER:
        if not from_location or not to_location:
            raise StockError("Both source and destination locations are required for a transfer.")
        if from_location.pk == to_location.pk:
            raise StockError("Source and destination locations must be different.")
        if quantity > product.quantity:
            raise StockError(
                f"Cannot transfer {quantity} {product.unit}; only {product.quantity} on hand."
            )
        src_stock = LocationStock.objects.select_for_update().filter(
            product=product, location=from_location
        ).first()
        if src_stock is not None:
            if quantity > src_stock.quantity:
                raise StockError(
                    f"Only {src_stock.quantity} {product.unit} stored at {from_location.code}."
                )
            src_stock.quantity -= quantity
            if src_stock.quantity == 0:
                src_stock.delete()
            else:
                src_stock.save(update_fields=["quantity", "updated_at"])
        _increase_location_stock(product, to_location, quantity)
        if not product.storage_location_id or (
            product.storage_location_id == from_location.pk
            and not LocationStock.objects.filter(
                product=product, location=from_location
            ).exists()
        ):
            product.storage_location = to_location
            product.location = to_location.code
        delta = 0

    else:
        raise StockError(f"Unsupported movement type: {movement_type}")

    product.save(
        update_fields=["quantity", "storage_location", "location", "updated_at"]
    )
    movement = StockMovement.objects.create(
        product=product,
        movement_type=movement_type,
        quantity=quantity,
        quantity_delta=delta,
        balance_after=product.quantity,
        from_location=from_location,
        to_location=to_location,
        supplier=supplier,
        customer=customer,
        receipt=receipt,
        dispatch_order=dispatch_order,
        reference=reference,
        note=note,
    )
    return movement


@transaction.atomic
def adjust_stock_to_count(*, product_id, counted_quantity, location=None, reason="", reference=""):
    """Adjust a product's on-hand quantity to match a physical cycle count."""
    if counted_quantity < 0:
        raise StockError("Counted quantity cannot be negative.")

    product = Product.objects.select_for_update().get(pk=product_id)
    if counted_quantity < product.reserved_quantity:
        raise StockError(
            f"Counted quantity ({counted_quantity}) is below reserved stock ({product.reserved_quantity}). "
            "Cancel or adjust pending dispatch orders first."
        )

    delta = counted_quantity - product.quantity
    if delta == 0:
        raise StockError("Counted quantity matches current stock; no adjustment needed.")

    product.quantity = counted_quantity
    target_loc = location or product.storage_location
    if target_loc:
        if delta > 0:
            _increase_location_stock(product, target_loc, delta)
        else:
            _decrease_location_stock(product, target_loc, abs(delta))

    product.save(update_fields=["quantity", "updated_at"])
    return StockMovement.objects.create(
        product=product,
        movement_type=StockMovement.ADJUST,
        quantity=abs(delta),
        quantity_delta=delta,
        balance_after=product.quantity,
        to_location=target_loc if delta > 0 else None,
        from_location=target_loc if delta < 0 else None,
        reference=reference or "CYCLE-COUNT",
        note=reason or f"Adjusted by {delta:+d} to {counted_quantity}",
    )


@transaction.atomic
def confirm_receipt(receipt_id):
    """Mark a draft StockReceipt as received, increasing stock for every line item."""
    receipt = StockReceipt.objects.select_for_update().get(pk=receipt_id)
    if receipt.status == StockReceipt.RECEIVED:
        raise StockError("This receipt has already been received.")
    if receipt.status == StockReceipt.CANCELLED:
        raise StockError("Cannot receive a cancelled receipt.")

    items = list(receipt.items.select_related("product", "to_location"))
    if not items:
        raise StockError("Add at least one line item before receiving this shipment.")

    now = timezone.now()
    for item in items:
        record_stock_movement(
            product_id=item.product_id,
            movement_type=StockMovement.IN,
            quantity=item.quantity,
            supplier=receipt.supplier,
            to_location=item.to_location or item.product.storage_location,
            receipt=receipt,
            reference=receipt.receipt_number,
            note=receipt.reference_number or f"Received from {receipt.supplier.name}",
        )
        # Keep product–supplier link and cost up to date.
        link, created = ProductSupplier.objects.get_or_create(
            product=item.product,
            supplier=receipt.supplier,
            defaults={
                "unit_cost": item.unit_cost,
                "lead_time_days": receipt.supplier.lead_time_days,
                "last_received_at": now,
            },
        )
        if not created:
            if item.unit_cost > 0:
                link.unit_cost = item.unit_cost
            link.last_received_at = now
            link.save(update_fields=["unit_cost", "last_received_at"])

        if item.unit_cost > 0:
            prod = Product.objects.select_for_update().get(pk=item.product_id)
            prod.cost_price = item.unit_cost
            if not prod.primary_supplier_id:
                prod.primary_supplier = receipt.supplier
            prod.save(update_fields=["cost_price", "primary_supplier", "updated_at"])

    receipt.status = StockReceipt.RECEIVED
    receipt.received_at = now
    receipt.save(update_fields=["status", "received_at", "updated_at"])
    return receipt


@transaction.atomic
def cancel_receipt(receipt_id):
    receipt = StockReceipt.objects.select_for_update().get(pk=receipt_id)
    if receipt.status != StockReceipt.DRAFT:
        raise StockError("Only draft receipts can be cancelled.")
    receipt.status = StockReceipt.CANCELLED
    receipt.save(update_fields=["status", "updated_at"])
    return receipt


@transaction.atomic
def approve_dispatch_order(order_id):
    """Validate stock availability across all items and reserve stock."""
    order = DispatchOrder.objects.select_for_update().get(pk=order_id)
    if order.status != DispatchOrder.PENDING:
        raise StockError("Only pending orders can be approved.")

    items = list(order.items.select_related("product"))
    if not items:
        raise StockError("Add at least one item before approving this order.")

    # Aggregate requested quantities per product to handle duplicate lines accurately.
    requested_by_product = {}
    for item in items:
        requested_by_product[item.product_id] = (
            requested_by_product.get(item.product_id, 0) + item.quantity_requested
        )

    shortfalls = []
    locked_products = {}
    for pid, total_req in requested_by_product.items():
        product = Product.objects.select_for_update().get(pk=pid)
        locked_products[pid] = product
        if total_req > product.available_quantity:
            shortfalls.append(
                f"{product.name} ({product.sku}): need {total_req}, "
                f"only {product.available_quantity} available"
            )

    if shortfalls:
        raise StockError("Insufficient stock to approve order: " + "; ".join(shortfalls))

    for item in items:
        if not item.is_reserved:
            product = locked_products[item.product_id]
            product.reserved_quantity += item.quantity_requested
            product.save(update_fields=["reserved_quantity", "updated_at"])
            item.is_reserved = True
            item.save(update_fields=["is_reserved"])

    order.status = DispatchOrder.APPROVED
    order.save(update_fields=["status", "updated_at"])
    return order


@transaction.atomic
def mark_order_packing(order_id):
    order = DispatchOrder.objects.select_for_update().get(pk=order_id)
    if order.status != DispatchOrder.APPROVED:
        raise StockError("Only approved orders can be moved to packing.")
    order.status = DispatchOrder.PACKING
    order.save(update_fields=["status", "updated_at"])
    return order


@transaction.atomic
def fulfill_dispatch_order(order_id, carrier="", tracking_number=""):
    """Dispatch an order: release reservations, deduct stock, and log OUT movements."""
    order = DispatchOrder.objects.select_for_update().get(pk=order_id)
    if order.status == DispatchOrder.DISPATCHED:
        raise StockError("This order has already been dispatched.")
    if order.status == DispatchOrder.CANCELLED:
        raise StockError("Cannot dispatch a cancelled order.")

    items = list(order.items.select_related("product", "from_location"))
    if not items:
        raise StockError("Cannot dispatch an order with no line items.")

    # Pre-check availability for any unreserved items so failure is atomic and clear.
    unreserved_req = {}
    total_req = {}
    for item in items:
        total_req[item.product_id] = total_req.get(item.product_id, 0) + item.quantity_requested
        if not item.is_reserved:
            unreserved_req[item.product_id] = (
                unreserved_req.get(item.product_id, 0) + item.quantity_requested
            )

    shortfalls = []
    for pid, qty_needed in total_req.items():
        product = Product.objects.select_for_update().get(pk=pid)
        if qty_needed > product.quantity:
            shortfalls.append(
                f"{product.name} ({product.sku}): need {qty_needed}, only {product.quantity} on hand"
            )
        elif unreserved_req.get(pid, 0) > product.available_quantity:
            shortfalls.append(
                f"{product.name} ({product.sku}): need {unreserved_req[pid]} unreserved, "
                f"only {product.available_quantity} available"
            )

    if shortfalls:
        raise StockError("Insufficient stock to dispatch order: " + "; ".join(shortfalls))

    for item in items:
        if item.is_reserved:
            product = Product.objects.select_for_update().get(pk=item.product_id)
            product.reserved_quantity = max(
                0, product.reserved_quantity - item.quantity_requested
            )
            product.save(update_fields=["reserved_quantity", "updated_at"])
            item.is_reserved = False

        record_stock_movement(
            product_id=item.product_id,
            movement_type=StockMovement.OUT,
            quantity=item.quantity_requested,
            customer=order.customer,
            from_location=item.from_location or item.product.storage_location,
            dispatch_order=order,
            reference=order.order_number,
            note=f"Dispatched to {order.customer.name}",
            enforce_available=False,
        )
        item.quantity_dispatched = item.quantity_requested
        item.save(update_fields=["is_reserved", "quantity_dispatched"])

    order.status = DispatchOrder.DISPATCHED
    order.dispatched_at = timezone.now()
    if carrier:
        order.carrier = carrier
    if tracking_number:
        order.tracking_number = tracking_number
    order.save(
        update_fields=["status", "dispatched_at", "carrier", "tracking_number", "updated_at"]
    )
    return order


@transaction.atomic
def cancel_dispatch_order(order_id):
    """Cancel an order and release any stock reserved by it."""
    order = DispatchOrder.objects.select_for_update().get(pk=order_id)
    if order.status == DispatchOrder.DISPATCHED:
        raise StockError("Dispatched orders cannot be cancelled.")
    if order.status == DispatchOrder.CANCELLED:
        raise StockError("Order is already cancelled.")

    for item in order.items.select_related("product"):
        if item.is_reserved:
            product = Product.objects.select_for_update().get(pk=item.product_id)
            product.reserved_quantity = max(
                0, product.reserved_quantity - item.quantity_requested
            )
            product.save(update_fields=["reserved_quantity", "updated_at"])
            item.is_reserved = False
            item.save(update_fields=["is_reserved"])

    order.status = DispatchOrder.CANCELLED
    order.save(update_fields=["status", "updated_at"])
    return order
