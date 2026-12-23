from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class WarehouseLocation(models.Model):
    code = models.CharField(max_length=30, unique=True, db_index=True)
    name = models.CharField(max_length=100, blank=True)
    zone = models.CharField(max_length=60, default="General", db_index=True)
    capacity = models.PositiveIntegerField(
        default=0, help_text="Maximum units this bin can hold (0 = unlimited)."
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["zone", "code"]

    def __str__(self):
        if self.name:
            return f"{self.code} · {self.name}"
        return self.code

    @property
    def total_units(self):
        if hasattr(self, "annotated_units"):
            return self.annotated_units or 0
        return (
            self.stock_items.aggregate(total=models.Sum("quantity"))["total"] or 0
        )

    @property
    def utilization_percent(self):
        if not self.capacity:
            return None
        return min(100, round((self.total_units / self.capacity) * 100))


class Supplier(models.Model):
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=30, unique=True, db_index=True)
    contact_person = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)
    lead_time_days = models.PositiveIntegerField(default=3)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class Customer(models.Model):
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=30, unique=True, db_index=True)
    contact_person = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    shipping_address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class Product(models.Model):
    name = models.CharField(max_length=120)
    sku = models.CharField(max_length=40, unique=True, db_index=True)
    category = models.CharField(max_length=80, blank=True, db_index=True)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=20, default="units")
    location = models.CharField(max_length=80, blank=True)
    storage_location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="primary_products",
    )
    primary_supplier = models.ForeignKey(
        Supplier,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="primary_products",
    )
    suppliers = models.ManyToManyField(
        Supplier,
        through="ProductSupplier",
        related_name="supplied_products",
        blank=True,
    )
    cost_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    quantity = models.PositiveIntegerField(default=0)
    reserved_quantity = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=5)
    reorder_quantity = models.PositiveIntegerField(default=20)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.sku})"

    def save(self, *args, **kwargs):
        if self.storage_location_id and not self.location:
            self.location = self.storage_location.code
        super().save(*args, **kwargs)

    @property
    def available_quantity(self):
        return max(0, self.quantity - self.reserved_quantity)

    @property
    def is_out_of_stock(self):
        return self.quantity == 0

    @property
    def is_low_stock(self):
        return self.quantity <= self.low_stock_threshold

    @property
    def stock_value(self):
        return self.quantity * self.cost_price

    @property
    def stock_status(self):
        if self.quantity == 0:
            return "OUT"
        if self.quantity <= self.low_stock_threshold:
            return "LOW"
        return "OK"

    @property
    def stock_status_label(self):
        if self.quantity == 0:
            return "Out of stock"
        if self.quantity <= self.low_stock_threshold:
            return "Low stock"
        return "In stock"

    @property
    def location_display(self):
        if self.storage_location_id:
            return self.storage_location.code
        return self.location or "—"


class ProductSupplier(models.Model):
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="supplier_links"
    )
    supplier = models.ForeignKey(
        Supplier, on_delete=models.CASCADE, related_name="product_links"
    )
    supplier_sku = models.CharField(max_length=50, blank=True)
    unit_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    lead_time_days = models.PositiveIntegerField(default=3)
    is_preferred = models.BooleanField(default=False)
    last_received_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-is_preferred", "supplier__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "supplier"], name="unique_product_supplier"
            )
        ]

    def __str__(self):
        return f"{self.product.sku} ← {self.supplier.code}"


class LocationStock(models.Model):
    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="location_stocks"
    )
    location = models.ForeignKey(
        WarehouseLocation, on_delete=models.CASCADE, related_name="stock_items"
    )
    quantity = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["location__zone", "location__code", "product__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "location"], name="unique_product_location_stock"
            )
        ]

    def __str__(self):
        return f"{self.product.sku} @ {self.location.code}: {self.quantity}"


class StockReceipt(models.Model):
    DRAFT = "DRAFT"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"
    STATUS_CHOICES = [
        (DRAFT, "Draft"),
        (RECEIVED, "Received"),
        (CANCELLED, "Cancelled"),
    ]

    receipt_number = models.CharField(max_length=30, unique=True, db_index=True)
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="receipts"
    )
    reference_number = models.CharField(
        max_length=60, blank=True, help_text="Purchase order or supplier invoice number."
    )
    status = models.CharField(
        max_length=12, choices=STATUS_CHOICES, default=DRAFT, db_index=True
    )
    received_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.receipt_number} ({self.supplier.name})"

    @property
    def total_quantity(self):
        return sum(item.quantity for item in self.items.all())

    @property
    def total_cost(self):
        return sum((item.line_total for item in self.items.all()), Decimal("0.00"))


class StockReceiptItem(models.Model):
    receipt = models.ForeignKey(
        StockReceipt, on_delete=models.CASCADE, related_name="items"
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="receipt_items"
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    to_location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="receipt_items",
    )

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity} × {self.product.sku}"

    @property
    def line_total(self):
        return self.quantity * self.unit_cost


class DispatchOrder(models.Model):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    PACKING = "PACKING"
    DISPATCHED = "DISPATCHED"
    CANCELLED = "CANCELLED"
    STATUS_CHOICES = [
        (PENDING, "Pending"),
        (APPROVED, "Approved · Reserved"),
        (PACKING, "Packing"),
        (DISPATCHED, "Dispatched"),
        (CANCELLED, "Cancelled"),
    ]

    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT = "URGENT"
    PRIORITY_CHOICES = [
        (LOW, "Low"),
        (NORMAL, "Normal"),
        (HIGH, "High"),
        (URGENT, "Urgent"),
    ]

    order_number = models.CharField(max_length=30, unique=True, db_index=True)
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, related_name="dispatch_orders"
    )
    status = models.CharField(
        max_length=12, choices=STATUS_CHOICES, default=PENDING, db_index=True
    )
    priority = models.CharField(
        max_length=10, choices=PRIORITY_CHOICES, default=NORMAL, db_index=True
    )
    requested_date = models.DateField(default=timezone.localdate)
    shipping_address = models.TextField(blank=True)
    carrier = models.CharField(max_length=80, blank=True)
    tracking_number = models.CharField(max_length=80, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.order_number} ({self.customer.name})"

    @property
    def total_quantity(self):
        return sum(item.quantity_requested for item in self.items.all())

    @property
    def total_value(self):
        return sum((item.line_total for item in self.items.all()), Decimal("0.00"))

    @property
    def can_approve(self):
        return self.status == self.PENDING

    @property
    def can_pack(self):
        return self.status == self.APPROVED

    @property
    def can_dispatch(self):
        return self.status in (self.PENDING, self.APPROVED, self.PACKING)

    @property
    def can_cancel(self):
        return self.status in (self.PENDING, self.APPROVED, self.PACKING)

    @property
    def is_reserved(self):
        return self.items.filter(is_reserved=True).exists()


class DispatchOrderItem(models.Model):
    order = models.ForeignKey(
        DispatchOrder, on_delete=models.CASCADE, related_name="items"
    )
    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="dispatch_items"
    )
    quantity_requested = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    quantity_dispatched = models.PositiveIntegerField(default=0)
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    from_location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dispatch_items",
    )
    is_reserved = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity_requested} × {self.product.sku}"

    @property
    def line_total(self):
        return self.quantity_requested * self.unit_price


class StockMovement(models.Model):
    IN = "IN"
    OUT = "OUT"
    TRANSFER = "TRANSFER"
    ADJUST = "ADJUST"
    RETURN = "RETURN"
    MOVEMENT_TYPES = [
        (IN, "Stock in"),
        (OUT, "Stock out"),
        (TRANSFER, "Transfer"),
        (ADJUST, "Adjustment"),
        (RETURN, "Return"),
    ]

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="movements"
    )
    movement_type = models.CharField(
        max_length=10, choices=MOVEMENT_TYPES, db_index=True
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    quantity_delta = models.IntegerField(default=0)
    balance_after = models.PositiveIntegerField(default=0)
    from_location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="outgoing_movements",
    )
    to_location = models.ForeignKey(
        WarehouseLocation,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incoming_movements",
    )
    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movements",
    )
    customer = models.ForeignKey(
        Customer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movements",
    )
    receipt = models.ForeignKey(
        StockReceipt,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movements",
    )
    dispatch_order = models.ForeignKey(
        DispatchOrder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movements",
    )
    reference = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.get_movement_type_display()}: {self.quantity} x {self.product}"

    @property
    def party_display(self):
        if self.supplier_id:
            return self.supplier.name
        if self.customer_id:
            return self.customer.name
        return "—"

    @property
    def route_display(self):
        src = self.from_location.code if self.from_location_id else None
        dst = self.to_location.code if self.to_location_id else None
        if src and dst:
            return f"{src} → {dst}"
        if dst:
            return f"→ {dst}"
        if src:
            return f"{src} →"
        return "—"
