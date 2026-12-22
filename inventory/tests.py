from django.test import TestCase
from django.urls import reverse

from .models import Product, StockMovement


class InventoryTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name="Shipping box", sku="BOX-001", quantity=8
        )

    def test_stock_increases_and_movement_is_recorded(self):
        response = self.client.post(
            reverse("product_detail", args=[self.product.pk]),
            {"movement_type": StockMovement.IN, "quantity": 4, "note": "Delivery"},
        )

        self.assertRedirects(response, reverse("product_detail", args=[self.product.pk]))
        self.product.refresh_from_db()
        self.assertEqual(self.product.quantity, 12)
        self.assertEqual(self.product.movements.get().quantity, 4)

    def test_stock_out_cannot_make_quantity_negative(self):
        response = self.client.post(
            reverse("product_detail", args=[self.product.pk]),
            {"movement_type": StockMovement.OUT, "quantity": 9, "note": ""},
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
