from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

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
from .services import (
    StockError,
    adjust_stock_to_count,
    approve_dispatch_order,
    cancel_dispatch_order,
    confirm_receipt,
    fulfill_dispatch_order,
    mark_order_packing,
    record_stock_movement,
)


class InventoryTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name="Shipping box", sku="BOX-001", quantity=8
        )

    def test_stock_increases_and_movement_is_recorded(self):
        response = self.client.post(
            reverse("product_detail", args=[self.product.pk]),
            {"action": "movement", "movement_type": StockMovement.IN, "quantity": 4, "note": "Delivery"},
        )

        self.assertRedirects(response, reverse("product_detail", args=[self.product.pk]))
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 12)
        movement = self.product.movements.get()
        self.assertEqual(movement.quantity, 4)
        self.assertEqual(movement.balance_after, 12)
        self.assertEqual(movement.quantity_delta, 4)

    def test_stock_out_cannot_make_quantity_negative(self):
        response = self.client.post(
            reverse("product_detail", args=[self.product.pk]),
            {"action": "movement", "movement_type": StockMovement.OUT, "quantity": 9, "note": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 8)
        self.assertFalse(self.product.movements.exists())

    def test_dashboard_summarizes_stock_by_category(self):
        self.product.category = "Packaging"
        self.product.save()
        for number in range(7):
            Product.objects.create(name=f"Low item {number}", sku=f"LOW-{number}")

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Packaging")
        self.assertContains(response, "8 units")
        self.assertEqual(response.context["low_stock_count"], 7)
        self.assertEqual(len(response.context["low_stock_products"]), 6)


class WarehouseOperationsTests(TestCase):
    def setUp(self):
        self.loc_a = WarehouseLocation.objects.create(
            code="A-01-01", name="Bin A1", zone="Zone A", capacity=100
        )
        self.loc_b = WarehouseLocation.objects.create(
            code="B-01-01", name="Bin B1", zone="Zone B", capacity=100
        )
        self.supplier_1 = Supplier.objects.create(name="Apex Supply", code="SUP-001")
        self.supplier_2 = Supplier.objects.create(name="Beta Traders", code="SUP-002")
        self.customer = Customer.objects.create(
            name="Metro Retail", code="CUS-001", shipping_address="123 Main St"
        )
        self.product = Product.objects.create(
            name="Packing Tape",
            sku="TAPE-01",
            category="Packaging",
            storage_location=self.loc_a,
            cost_price=Decimal("2.00"),
            unit_price=Decimal("5.00"),
            low_stock_threshold=10,
        )

    def test_multi_supplier_receipts_update_stock_and_links(self):
        r1 = StockReceipt.objects.create(
            receipt_number="RCV-0001", supplier=self.supplier_1, reference_number="PO-1"
        )
        StockReceiptItem.objects.create(
            receipt=r1,
            product=self.product,
            quantity=30,
            unit_cost=Decimal("2.50"),
            to_location=self.loc_a,
        )
        confirm_receipt(r1.pk)

        r2 = StockReceipt.objects.create(
            receipt_number="RCV-0002", supplier=self.supplier_2, reference_number="PO-2"
        )
        StockReceiptItem.objects.create(
            receipt=r2,
            product=self.product,
            quantity=20,
            unit_cost=Decimal("2.75"),
            to_location=self.loc_b,
        )
        confirm_receipt(r2.pk)

        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 50)
        self.assertEqual(self.product.cost_price, Decimal("2.75"))
        self.assertEqual(self.product.primary_supplier, self.supplier_1)
        self.assertEqual(ProductSupplier.objects.filter(product=self.product).count(), 2)
        self.assertEqual(
            LocationStock.objects.get(product=self.product, location=self.loc_a).quantity, 30
        )
        self.assertEqual(
            LocationStock.objects.get(product=self.product, location=self.loc_b).quantity, 20
        )
        self.assertEqual(
            StockMovement.objects.filter(product=self.product, movement_type=StockMovement.IN).count(),
            2,
        )

    def test_dispatch_order_reserve_pack_dispatch_workflow(self):
        record_stock_movement(
            product_id=self.product.pk,
            movement_type=StockMovement.IN,
            quantity=25,
            to_location=self.loc_a,
            supplier=self.supplier_1,
        )
        order = DispatchOrder.objects.create(
            order_number="DSP-0001", customer=self.customer
        )
        DispatchOrderItem.objects.create(
            order=order,
            product=self.product,
            quantity_requested=10,
            unit_price=Decimal("5.00"),
            from_location=self.loc_a,
        )

        # Approve reserves stock
        approve_dispatch_order(order.pk)
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 25)
        self.assertEqual(self.product.reserved_quantity, 10)
        self.assertEqual(self.product.available_quantity, 15)

        # Regular OUT cannot eat into reserved stock
        with self.assertRaises(StockError):
            record_stock_movement(
                product_id=self.product.pk,
                movement_type=StockMovement.OUT,
                quantity=16,
            )

        # Packing keeps reservation intact
        mark_order_packing(order.pk)
        order.refresh_from_db()
        self.assertEqual(order.status, DispatchOrder.PACKING)

        # Dispatch deducts stock and clears reservation
        fulfill_dispatch_order(order.pk, carrier="UPS", tracking_number="1Z999")
        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, DispatchOrder.DISPATCHED)
        self.assertEqual(order.carrier, "UPS")
        self.assertEqual(order.tracking_number, "1Z999")
        self.assertEqual(self.product.quantity, 15)
        self.assertEqual(self.product.reserved_quantity, 0)
        self.assertEqual(
            LocationStock.objects.get(product=self.product, location=self.loc_a).quantity, 15
        )
        out_movement = StockMovement.objects.get(
            dispatch_order=order, movement_type=StockMovement.OUT
        )
        self.assertEqual(out_movement.quantity, 10)
        self.assertEqual(out_movement.balance_after, 15)

    def test_dispatch_order_cancel_releases_reservation(self):
        record_stock_movement(
            product_id=self.product.pk,
            movement_type=StockMovement.IN,
            quantity=12,
            to_location=self.loc_a,
        )
        order = DispatchOrder.objects.create(order_number="DSP-0002", customer=self.customer)
        DispatchOrderItem.objects.create(
            order=order, product=self.product, quantity_requested=7
        )
        approve_dispatch_order(order.pk)
        self.product.refresh_from_db()
        self.assertEqual(self.product.reserved_quantity, 7)

        cancel_dispatch_order(order.pk)
        self.product.refresh_from_db()
        order.refresh_from_db()
        self.assertEqual(order.status, DispatchOrder.CANCELLED)
        self.assertEqual(self.product.reserved_quantity, 0)
        self.assertEqual(self.product.available_quantity, 12)

    def test_dispatch_order_rejects_insufficient_stock(self):
        record_stock_movement(
            product_id=self.product.pk,
            movement_type=StockMovement.IN,
            quantity=5,
            to_location=self.loc_a,
        )
        order = DispatchOrder.objects.create(order_number="DSP-0003", customer=self.customer)
        DispatchOrderItem.objects.create(
            order=order, product=self.product, quantity_requested=6
        )

        with self.assertRaises(StockError):
            approve_dispatch_order(order.pk)

        order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(order.status, DispatchOrder.PENDING)
        self.assertEqual(self.product.reserved_quantity, 0)

    def test_internal_transfer_moves_bin_stock_without_changing_total(self):
        record_stock_movement(
            product_id=self.product.pk,
            movement_type=StockMovement.IN,
            quantity=20,
            to_location=self.loc_a,
        )
        movement = record_stock_movement(
            product_id=self.product.pk,
            movement_type=StockMovement.TRANSFER,
            quantity=8,
            from_location=self.loc_a,
            to_location=self.loc_b,
            reference="TRF-0001",
        )

        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 20)
        self.assertEqual(movement.quantity_delta, 0)
        self.assertEqual(movement.balance_after, 20)
        self.assertEqual(
            LocationStock.objects.get(product=self.product, location=self.loc_a).quantity, 12
        )
        self.assertEqual(
            LocationStock.objects.get(product=self.product, location=self.loc_b).quantity, 8
        )

    def test_cycle_count_adjustment_updates_stock_and_logs_delta(self):
        record_stock_movement(
            product_id=self.product.pk,
            movement_type=StockMovement.IN,
            quantity=20,
            to_location=self.loc_a,
        )
        movement = adjust_stock_to_count(
            product_id=self.product.pk,
            counted_quantity=17,
            location=self.loc_a,
            reason="Damaged rolls removed",
        )

        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 17)
        self.assertEqual(movement.movement_type, StockMovement.ADJUST)
        self.assertEqual(movement.quantity, 3)
        self.assertEqual(movement.quantity_delta, -3)
        self.assertEqual(movement.balance_after, 17)

    def test_key_pages_and_csv_exports_return_200(self):
        order = DispatchOrder.objects.create(order_number="DSP-0099", customer=self.customer)
        receipt = StockReceipt.objects.create(receipt_number="RCV-0099", supplier=self.supplier_1)

        urls = [
            reverse("dashboard"),
            reverse("product_list"),
            reverse("product_detail", args=[self.product.pk]),
            reverse("product_export_csv"),
            reverse("movement_list"),
            reverse("movement_export_csv"),
            reverse("stock_transfer"),
            reverse("stock_adjust"),
            reverse("location_list"),
            reverse("location_detail", args=[self.loc_a.pk]),
            reverse("supplier_list"),
            reverse("supplier_detail", args=[self.supplier_1.pk]),
            reverse("customer_list"),
            reverse("customer_detail", args=[self.customer.pk]),
            reverse("receipt_list"),
            reverse("receipt_detail", args=[receipt.pk]),
            reverse("receipt_create"),
            reverse("order_list"),
            reverse("order_detail", args=[order.pk]),
            reverse("order_packing_slip", args=[order.pk]),
            reverse("order_create"),
        ]
        for url in urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, f"Failed for URL {url}")
