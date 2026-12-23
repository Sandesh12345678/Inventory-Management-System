import os
from datetime import timedelta
from decimal import Decimal

import django
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "warehouse.settings")
    django.setup()

    call_command("migrate", interactive=False, verbosity=1)
    call_command("seed_warehouse")

    from inventory.models import (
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

    with transaction.atomic():
        location_data = [
            ("A-01-01", "Packaging Rack 1", "Zone A", 300),
            ("A-01-02", "Packaging Rack 2", "Zone A", 250),
            ("A-02-01", "Packing Supplies Bin", "Zone A", 200),
            ("B-01-01", "Hardware Bin 1", "Zone B", 200),
            ("B-01-02", "Hardware Bin 2", "Zone B", 180),
            ("B-02-01", "Fasteners Shelf", "Zone B", 220),
            ("C-01-01", "Safety Gear Shelf", "Zone C", 150),
            ("C-01-02", "Protective Equipment Bin", "Zone C", 180),
            ("C-02-01", "First Aid Cabinet", "Zone C", 100),
            ("D-01-01", "Electronics Cabinet", "Zone D", 160),
            ("D-02-01", "Computer Accessories Bin", "Zone D", 140),
            ("E-01-01", "High-Shelf Storage", "Zone E", 300),
            ("F-00-01", "Dispatch Staging Bay", "Dock", 400),
            ("F-00-02", "Returns Inspection Area", "Dock", 120),
        ]
        locations = {}
        for code, name, zone, capacity in location_data:
            location, _ = WarehouseLocation.objects.update_or_create(
                code=code,
                defaults={
                    "name": name,
                    "zone": zone,
                    "capacity": capacity,
                    "description": f"{name} in {zone}",
                    "is_active": True,
                },
            )
            locations[code] = location

        supplier_data = [
            ("SUP-001", "Apex Packaging Ltd.", "Maya Patel", "orders@apexpack.example", "Packaging"),
            ("SUP-002", "Northstar Supply Co.", "David Chen", "sales@northstarsupply.example", "Hardware"),
            ("SUP-003", "SafeLine Gear", "Elena Brooks", "supply@safeline.example", "Safety"),
            ("SUP-004", "Circuit City Wholesale", "Ravi Shah", "orders@circuitcity.example", "Electronics"),
        ]
        suppliers = {}
        for code, name, contact, email, category in supplier_data:
            supplier, _ = Supplier.objects.update_or_create(
                code=code,
                defaults={
                    "name": name,
                    "contact_person": contact,
                    "email": email,
                    "phone": "+1 555 0100",
                    "lead_time_days": 3,
                    "address": "500 Warehouse Avenue",
                    "is_active": True,
                    "notes": f"{category} supplier",
                },
            )
            suppliers[code] = supplier

        customer_data = [
            ("CUS-001", "Metro Retail Group", "Liam Carter", "receiving@metroretail.example"),
            ("CUS-002", "Harbor Hardware", "Sofia Gomez", "ops@harborhw.example"),
            ("CUS-003", "Summit Office Supply", "Aarav Mehta", "orders@summitoffice.example"),
            ("CUS-004", "Greenfield Stores", "Nina Wilson", "shipping@greenfield.example"),
        ]
        customers = {}
        for code, name, contact, email in customer_data:
            customer, _ = Customer.objects.update_or_create(
                code=code,
                defaults={
                    "name": name,
                    "contact_person": contact,
                    "email": email,
                    "phone": "+1 555 0200",
                    "shipping_address": "100 Customer Road",
                    "is_active": True,
                    "notes": "Seeded customer account",
                },
            )
            customers[code] = customer

        product_data = [
            ("PKG-101", "Corrugated Shipping Box (Large)", "Packaging", "boxes", "A-01-01", "SUP-001", 40, 1.40, 2.90),
            ("PKG-204", "Heavy-Duty Packing Tape", "Packaging", "rolls", "A-01-02", "SUP-001", 25, 2.10, 4.50),
            ("HDW-310", "Stainless Hex Bolt Kit", "Hardware", "kits", "B-01-01", "SUP-002", 15, 8.50, 16.00),
            ("PPE-412", "Nitrile Safety Gloves (Pack)", "Safety", "packs", "C-01-01", "SUP-003", 20, 6.25, 12.00),
            ("ELE-501", "USB-C Charging Cable", "Electronics", "units", "D-01-01", "SUP-004", 30, 4.75, 9.99),
            ("ELE-502", "Wireless Barcode Scanner", "Electronics", "units", "D-02-01", "SUP-004", 10, 42.00, 79.00),
            ("OFF-601", "Thermal Shipping Labels", "Office", "rolls", "A-02-01", "SUP-001", 35, 3.25, 7.50),
            ("SAF-701", "Safety Face Shield", "Safety", "units", "C-02-01", "SUP-003", 12, 5.80, 11.50),
            ("PKG-205", "Bubble Wrap Roll", "Packaging", "rolls", "A-01-02", "SUP-001", 18, 7.20, 14.00),
            ("HDW-311", "Hex Key Set", "Hardware", "sets", "B-02-01", "SUP-002", 8, 9.40, 18.75),
        ]
        products = {}
        for sku, name, category, unit, location_code, supplier_code, threshold, cost, price in product_data:
            product, _ = Product.objects.update_or_create(
                sku=sku,
                defaults={
                    "name": name,
                    "category": category,
                    "unit": unit,
                    "storage_location": locations[location_code],
                    "location": location_code,
                    "primary_supplier": suppliers[supplier_code],
                    "cost_price": Decimal(str(cost)),
                    "unit_price": Decimal(str(price)),
                    "quantity": 0,
                    "reserved_quantity": 0,
                    "low_stock_threshold": threshold,
                    "reorder_quantity": threshold * 3,
                    "is_active": True,
                },
            )
            products[sku] = product

            link, _ = ProductSupplier.objects.update_or_create(
                product=product,
                supplier=suppliers[supplier_code],
                defaults={
                    "supplier_sku": f"V-{sku}",
                    "unit_cost": Decimal(str(cost)),
                    "lead_time_days": suppliers[supplier_code].lead_time_days,
                    "is_preferred": True,
                },
            )

        stock_data = [
            ("PKG-101", "A-01-01", 145),
            ("PKG-101", "F-00-01", 35),
            ("PKG-204", "A-01-02", 42),
            ("PKG-204", "A-02-01", 18),
            ("HDW-310", "B-01-01", 48),
            ("HDW-310", "B-02-01", 12),
            ("PPE-412", "C-01-01", 28),
            ("PPE-412", "C-01-02", 16),
            ("ELE-501", "D-01-01", 90),
            ("ELE-501", "E-01-01", 25),
            ("ELE-502", "D-02-01", 22),
            ("OFF-601", "A-02-01", 70),
            ("OFF-601", "E-01-01", 30),
            ("SAF-701", "C-02-01", 36),
            ("SAF-701", "C-01-02", 14),
            ("PKG-205", "A-01-02", 55),
            ("PKG-205", "F-00-01", 20),
            ("HDW-311", "B-01-02", 32),
            ("HDW-311", "B-02-01", 10),
            ("ELE-502", "E-01-01", 8),
        ]
        for sku, location_code, quantity in stock_data:
            LocationStock.objects.update_or_create(
                product=products[sku],
                location=locations[location_code],
                defaults={"quantity": quantity},
            )

        for product in products.values():
            product.quantity = sum(
                location_stock.quantity
                for location_stock in product.location_stocks.all()
            )
            product.reserved_quantity = 0
            product.save(update_fields=["quantity", "reserved_quantity", "updated_at"])

        now = timezone.now()
        receipt_specs = [
            ("RCV-0101", "SUP-001", "PO-2026-101", StockReceipt.RECEIVED, "PKG-101", 100, "A-01-01"),
            ("RCV-0102", "SUP-002", "PO-2026-102", StockReceipt.RECEIVED, "HDW-310", 60, "B-01-01"),
            ("RCV-0103", "SUP-003", "PO-2026-103", StockReceipt.DRAFT, "PPE-412", 40, "C-01-01"),
            ("RCV-0104", "SUP-004", "PO-2026-104", StockReceipt.RECEIVED, "ELE-501", 80, "D-01-01"),
        ]
        receipts = {}
        for number, supplier_code, reference, status, sku, quantity, location_code in receipt_specs:
            receipt, _ = StockReceipt.objects.update_or_create(
                receipt_number=number,
                defaults={
                    "supplier": suppliers[supplier_code],
                    "reference_number": reference,
                    "status": status,
                    "received_at": now if status == StockReceipt.RECEIVED else None,
                    "notes": "Seeded inventory receipt",
                },
            )
            receipts[number] = receipt
            StockReceiptItem.objects.update_or_create(
                receipt=receipt,
                product=products[sku],
                defaults={
                    "quantity": quantity,
                    "unit_cost": products[sku].cost_price,
                    "to_location": locations[location_code],
                },
            )

        order_specs = [
            ("DSP-0101", "CUS-001", DispatchOrder.DISPATCHED, DispatchOrder.HIGH, "PKG-101", 15, "A-01-01", "DHL-8829104"),
            ("DSP-0102", "CUS-002", DispatchOrder.APPROVED, DispatchOrder.NORMAL, "HDW-310", 10, "B-01-01", ""),
            ("DSP-0103", "CUS-003", DispatchOrder.PACKING, DispatchOrder.URGENT, "ELE-501", 12, "D-01-01", ""),
            ("DSP-0104", "CUS-004", DispatchOrder.PENDING, DispatchOrder.LOW, "PPE-412", 8, "C-01-01", ""),
        ]
        orders = {}
        for number, customer_code, status, priority, sku, quantity, location_code, tracking in order_specs:
            order, _ = DispatchOrder.objects.update_or_create(
                order_number=number,
                defaults={
                    "customer": customers[customer_code],
                    "status": status,
                    "priority": priority,
                    "requested_date": timezone.localdate(),
                    "shipping_address": customers[customer_code].shipping_address,
                    "carrier": "DHL Freight" if tracking else "",
                    "tracking_number": tracking,
                    "dispatched_at": now if status == DispatchOrder.DISPATCHED else None,
                    "notes": "Seeded dispatch order",
                },
            )
            orders[number] = order
            item, _ = DispatchOrderItem.objects.update_or_create(
                order=order,
                product=products[sku],
                defaults={
                    "quantity_requested": quantity,
                    "quantity_dispatched": quantity if status == DispatchOrder.DISPATCHED else 0,
                    "unit_price": products[sku].unit_price,
                    "from_location": locations[location_code],
                    "is_reserved": status in (DispatchOrder.APPROVED, DispatchOrder.PACKING),
                },
            )
            if item.is_reserved:
                product = products[sku]
                product.reserved_quantity += quantity
                product.save(update_fields=["reserved_quantity", "updated_at"])

        movement_specs = [
            ("PKG-101", StockMovement.IN, 145, None, "A-01-01", "SUP-001", None, "RCV-0101"),
            ("PKG-204", StockMovement.IN, 60, None, "A-01-02", "SUP-001", None, "RCV-0101"),
            ("HDW-310", StockMovement.IN, 60, None, "B-01-01", "SUP-002", None, "RCV-0102"),
            ("PPE-412", StockMovement.IN, 44, None, "C-01-01", "SUP-003", None, "RCV-0103"),
            ("ELE-501", StockMovement.IN, 115, None, "D-01-01", "SUP-004", None, "RCV-0104"),
            ("ELE-502", StockMovement.IN, 30, None, "D-02-01", "SUP-004", None, "RCV-0104"),
            ("PKG-101", StockMovement.TRANSFER, 35, "A-01-01", "F-00-01", None, None, "TRF-0101"),
            ("PKG-101", StockMovement.OUT, 15, "A-01-01", None, None, "CUS-001", "DSP-0101"),
            ("HDW-310", StockMovement.OUT, 5, "B-01-01", None, None, "CUS-002", "DSP-0102"),
            ("PPE-412", StockMovement.RETURN, 4, None, "C-01-01", None, "CUS-004", "RET-0101"),
            ("OFF-601", StockMovement.IN, 100, None, "A-02-01", "SUP-001", None, "RCV-0105"),
            ("SAF-701", StockMovement.IN, 50, None, "C-02-01", "SUP-003", None, "RCV-0106"),
        ]
        StockMovement.objects.filter(reference__startswith="SEED").delete()
        for sku, movement_type, quantity, from_code, to_code, supplier_code, customer_code, reference in movement_specs:
            product = products[sku]
            balance = product.quantity
            if movement_type == StockMovement.OUT:
                delta = -quantity
            elif movement_type in (StockMovement.IN, StockMovement.RETURN):
                delta = quantity
            else:
                delta = 0
            StockMovement.objects.create(
                product=product,
                movement_type=movement_type,
                quantity=quantity,
                quantity_delta=delta,
                balance_after=max(0, balance),
                from_location=locations[from_code] if from_code else None,
                to_location=locations[to_code] if to_code else None,
                supplier=suppliers[supplier_code] if supplier_code else None,
                customer=customers[customer_code] if customer_code else None,
                receipt=receipts.get(reference) if reference.startswith("RCV-") else None,
                dispatch_order=orders.get(reference) if reference.startswith("DSP-") else None,
                reference=f"SEED-{reference}",
                note="Seeded warehouse movement",
            )

    print(
        "Seeded demo data: "
        f"{WarehouseLocation.objects.count()} locations, "
        f"{Supplier.objects.count()} suppliers, "
        f"{Customer.objects.count()} customers, "
        f"{Product.objects.count()} products, "
        f"{LocationStock.objects.count()} location stocks, "
        f"{ProductSupplier.objects.count()} product-supplier links, "
        f"{StockReceipt.objects.count()} receipts, "
        f"{StockReceiptItem.objects.count()} receipt items, "
        f"{DispatchOrder.objects.count()} dispatch orders, "
        f"{DispatchOrderItem.objects.count()} dispatch items, "
        f"{StockMovement.objects.count()} movements."
    )


if __name__ == "__main__":
    main()
