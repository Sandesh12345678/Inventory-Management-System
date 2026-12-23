from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from inventory.models import (
    Customer,
    DispatchOrder,
    DispatchOrderItem,
    Product,
    ProductSupplier,
    StockReceipt,
    StockReceiptItem,
    Supplier,
    WarehouseLocation,
)
from inventory.services import (
    approve_dispatch_order,
    confirm_receipt,
    fulfill_dispatch_order,
    record_stock_movement,
)
from inventory.models import StockMovement


class Command(BaseCommand):
    help = "Populate the warehouse with realistic sample suppliers, locations, products, receipts, and dispatch orders."

    def handle(self, *args, **options):
        if Product.objects.exists() or Supplier.objects.exists():
            self.stdout.write(
                self.style.WARNING("Database already contains warehouse data. Skipping seed.")
            )
            return

        # Warehouse Locations
        loc_a1 = WarehouseLocation.objects.create(
            code="A-01-01", name="Packaging Rack 1", zone="Zone A", capacity=300
        )
        loc_a2 = WarehouseLocation.objects.create(
            code="A-01-02", name="Packaging Rack 2", zone="Zone A", capacity=250
        )
        loc_b1 = WarehouseLocation.objects.create(
            code="B-02-01", name="Hardware Bin 1", zone="Zone B", capacity=200
        )
        loc_c1 = WarehouseLocation.objects.create(
            code="C-01-01", name="Safety & PPE Shelf", zone="Zone C", capacity=150
        )
        WarehouseLocation.objects.create(
            code="D-00-01", name="Dispatch Staging Bay", zone="Dock", capacity=400
        )

        # Suppliers
        sup_apex = Supplier.objects.create(
            name="Apex Packaging Ltd.",
            code="SUP-001",
            contact_person="Maya Patel",
            email="orders@apexpack.example",
            phone="+1 555 0140",
            lead_time_days=2,
            address="120 Industrial Parkway, Newark, NJ",
        )
        sup_north = Supplier.objects.create(
            name="Northstar Supply Co.",
            code="SUP-002",
            contact_person="David Chen",
            email="sales@northstarsupply.example",
            phone="+1 555 0182",
            lead_time_days=4,
            address="45 Harbor Blvd, Oakland, CA",
        )
        sup_shield = Supplier.objects.create(
            name="SafeLine Gear",
            code="SUP-003",
            contact_person="Elena Brooks",
            email="supply@safeline.example",
            phone="+1 555 0165",
            lead_time_days=5,
            address="880 Commerce Rd, Dallas, TX",
        )

        # Customers
        cus_metro = Customer.objects.create(
            name="Metro Retail Group",
            code="CUS-001",
            contact_person="Liam Carter",
            email="receiving@metroretail.example",
            phone="+1 555 0210",
            shipping_address="500 Market Ave, Chicago, IL 60607",
        )
        cus_harbor = Customer.objects.create(
            name="Harbor Hardware",
            code="CUS-002",
            contact_person="Sofia Gomez",
            email="ops@harborhw.example",
            phone="+1 555 0234",
            shipping_address="214 Dockside Dr, Seattle, WA 98104",
        )

        # Products
        box = Product.objects.create(
            name="Corrugated Shipping Box (L)",
            sku="PKG-101",
            category="Packaging",
            unit="boxes",
            storage_location=loc_a1,
            primary_supplier=sup_apex,
            cost_price=Decimal("1.40"),
            unit_price=Decimal("2.90"),
            low_stock_threshold=40,
            reorder_quantity=120,
        )
        tape = Product.objects.create(
            name="Heavy-Duty Packing Tape",
            sku="PKG-204",
            category="Packaging",
            unit="rolls",
            storage_location=loc_a2,
            primary_supplier=sup_apex,
            cost_price=Decimal("2.10"),
            unit_price=Decimal("4.50"),
            low_stock_threshold=25,
            reorder_quantity=60,
        )
        bolts = Product.objects.create(
            name="Stainless Hex Bolt Kit",
            sku="HDW-310",
            category="Hardware",
            unit="kits",
            storage_location=loc_b1,
            primary_supplier=sup_north,
            cost_price=Decimal("8.50"),
            unit_price=Decimal("16.00"),
            low_stock_threshold=15,
            reorder_quantity=40,
        )
        gloves = Product.objects.create(
            name="Nitrile Safety Gloves (Pack)",
            sku="PPE-412",
            category="Safety",
            unit="packs",
            storage_location=loc_c1,
            primary_supplier=sup_shield,
            cost_price=Decimal("6.25"),
            unit_price=Decimal("12.00"),
            low_stock_threshold=20,
            reorder_quantity=50,
        )

        # Multi-supplier link example (tape supplied by both Apex and Northstar)
        ProductSupplier.objects.create(
            product=tape,
            supplier=sup_north,
            supplier_sku="NS-TAPE-48",
            unit_cost=Decimal("2.35"),
            lead_time_days=4,
            is_preferred=False,
        )

        # Receive shipments from suppliers
        r1 = StockReceipt.objects.create(
            receipt_number="RCV-0001", supplier=sup_apex, reference_number="PO-2026-101"
        )
        StockReceiptItem.objects.create(
            receipt=r1, product=box, quantity=180, unit_cost=Decimal("1.40"), to_location=loc_a1
        )
        StockReceiptItem.objects.create(
            receipt=r1, product=tape, quantity=30, unit_cost=Decimal("2.10"), to_location=loc_a2
        )
        confirm_receipt(r1.pk)

        r2 = StockReceipt.objects.create(
            receipt_number="RCV-0002", supplier=sup_north, reference_number="PO-2026-102"
        )
        StockReceiptItem.objects.create(
            receipt=r2, product=bolts, quantity=60, unit_cost=Decimal("8.50"), to_location=loc_b1
        )
        confirm_receipt(r2.pk)

        r3 = StockReceipt.objects.create(
            receipt_number="RCV-0003", supplier=sup_shield, reference_number="PO-2026-103"
        )
        StockReceiptItem.objects.create(
            receipt=r3, product=gloves, quantity=18, unit_cost=Decimal("6.25"), to_location=loc_c1
        )
        confirm_receipt(r3.pk)

        # Internal transfer example
        record_stock_movement(
            product_id=box.pk,
            movement_type=StockMovement.TRANSFER,
            quantity=40,
            from_location=loc_a1,
            to_location=loc_a2,
            reference="TRF-0001",
            note="Rebalancing overflow to rack A-01-02",
        )

        # Dispatched order
        o1 = DispatchOrder.objects.create(
            order_number="DSP-0001",
            customer=cus_metro,
            priority=DispatchOrder.HIGH,
            requested_date=timezone.localdate() - timedelta(days=1),
            shipping_address=cus_metro.shipping_address,
        )
        DispatchOrderItem.objects.create(
            order=o1, product=box, quantity_requested=35, unit_price=Decimal("2.90"), from_location=loc_a1
        )
        DispatchOrderItem.objects.create(
            order=o1, product=tape, quantity_requested=12, unit_price=Decimal("4.50"), from_location=loc_a2
        )
        approve_dispatch_order(o1.pk)
        fulfill_dispatch_order(o1.pk, carrier="DHL Freight", tracking_number="DHL-8829104")

        # Approved (reserved) order awaiting packing/dispatch
        o2 = DispatchOrder.objects.create(
            order_number="DSP-0002",
            customer=cus_harbor,
            priority=DispatchOrder.NORMAL,
            requested_date=timezone.localdate() + timedelta(days=1),
            shipping_address=cus_harbor.shipping_address,
        )
        DispatchOrderItem.objects.create(
            order=o2, product=bolts, quantity_requested=10, unit_price=Decimal("16.00"), from_location=loc_b1
        )
        approve_dispatch_order(o2.pk)

        # Pending incoming order
        o3 = DispatchOrder.objects.create(
            order_number="DSP-0003",
            customer=cus_metro,
            priority=DispatchOrder.URGENT,
            requested_date=timezone.localdate(),
            shipping_address=cus_metro.shipping_address,
            notes="Morning dock appointment",
        )
        DispatchOrderItem.objects.create(
            order=o3, product=box, quantity_requested=20, unit_price=Decimal("2.90"), from_location=loc_a1
        )

        self.stdout.write(
            self.style.SUCCESS(
                "Seeded warehouse with 5 locations, 3 suppliers, 2 customers, 4 products, "
                "3 receipts, 1 internal transfer, and 3 dispatch orders."
            )
        )
