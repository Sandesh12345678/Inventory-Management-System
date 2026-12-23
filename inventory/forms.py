from django import forms
from django.forms import inlineformset_factory

from .models import (
    Customer,
    DispatchOrder,
    DispatchOrderItem,
    Product,
    ProductSupplier,
    StockMovement,
    StockReceipt,
    StockReceiptItem,
    Supplier,
    WarehouseLocation,
)


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            "name",
            "sku",
            "category",
            "unit",
            "storage_location",
            "location",
            "primary_supplier",
            "cost_price",
            "unit_price",
            "low_stock_threshold",
            "reorder_quantity",
            "description",
            "is_active",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Packing tape"}),
            "sku": forms.TextInput(attrs={"placeholder": "e.g. PKG-001"}),
            "category": forms.TextInput(attrs={"placeholder": "e.g. Packaging"}),
            "unit": forms.TextInput(attrs={"placeholder": "e.g. units, boxes, kg"}),
            "location": forms.TextInput(attrs={"placeholder": "Optional bin label (auto-filled from location)"}),
            "cost_price": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "unit_price": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "low_stock_threshold": forms.NumberInput(attrs={"min": 0}),
            "reorder_quantity": forms.NumberInput(attrs={"min": 0}),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "Optional specifications or handling notes"}),
        }
        labels = {
            "location": "Location label",
            "storage_location": "Primary warehouse location",
        }


class ProductSupplierForm(forms.ModelForm):
    class Meta:
        model = ProductSupplier
        fields = ["supplier", "supplier_sku", "unit_cost", "lead_time_days", "is_preferred"]
        widgets = {
            "supplier_sku": forms.TextInput(attrs={"placeholder": "Vendor catalog code"}),
            "unit_cost": forms.NumberInput(attrs={"min": 0, "step": "0.01"}),
            "lead_time_days": forms.NumberInput(attrs={"min": 0}),
        }


class StockMovementForm(forms.ModelForm):
    class Meta:
        model = StockMovement
        fields = ["movement_type", "quantity", "supplier", "from_location", "to_location", "reference", "note"]
        widgets = {
            "quantity": forms.NumberInput(attrs={"min": 1}),
            "reference": forms.TextInput(attrs={"placeholder": "PO, invoice, or order #"}),
            "note": forms.TextInput(attrs={"placeholder": "Optional reference or reason"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["movement_type"].choices = [
            (StockMovement.IN, "Stock in (receive)"),
            (StockMovement.OUT, "Stock out (issue)"),
            (StockMovement.RETURN, "Customer return"),
        ]
        self.fields["supplier"].required = False
        self.fields["from_location"].required = False
        self.fields["to_location"].required = False


class TransferForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.filter(is_active=True))
    from_location = forms.ModelChoiceField(
        queryset=WarehouseLocation.objects.filter(is_active=True),
        label="From location",
    )
    to_location = forms.ModelChoiceField(
        queryset=WarehouseLocation.objects.filter(is_active=True),
        label="To location",
    )
    quantity = forms.IntegerField(min_value=1, widget=forms.NumberInput(attrs={"min": 1}))
    reference = forms.CharField(
        max_length=60,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Optional transfer ref"}),
    )
    note = forms.CharField(
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Reason for internal move"}),
    )

    def clean(self):
        cleaned = super().clean()
        src = cleaned.get("from_location")
        dst = cleaned.get("to_location")
        if src and dst and src == dst:
            self.add_error("to_location", "Destination must be different from source location.")
        return cleaned


class StockAdjustmentForm(forms.Form):
    product = forms.ModelChoiceField(queryset=Product.objects.filter(is_active=True))
    counted_quantity = forms.IntegerField(
        min_value=0,
        label="Actual counted quantity",
        widget=forms.NumberInput(attrs={"min": 0}),
    )
    location = forms.ModelChoiceField(
        queryset=WarehouseLocation.objects.filter(is_active=True),
        required=False,
        help_text="Optional bin location affected by the count.",
    )
    reference = forms.CharField(
        max_length=60,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "e.g. AUDIT-Q4"}),
    )
    reason = forms.CharField(
        max_length=200,
        required=True,
        widget=forms.TextInput(attrs={"placeholder": "e.g. Cycle count variance, damaged box"}),
    )


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = [
            "name",
            "code",
            "contact_person",
            "email",
            "phone",
            "lead_time_days",
            "address",
            "notes",
            "is_active",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Apex Packaging Ltd."}),
            "code": forms.TextInput(attrs={"placeholder": "e.g. SUP-001"}),
            "contact_person": forms.TextInput(attrs={"placeholder": "Primary contact"}),
            "email": forms.EmailInput(attrs={"placeholder": "orders@supplier.com"}),
            "phone": forms.TextInput(attrs={"placeholder": "+1 555 0100"}),
            "lead_time_days": forms.NumberInput(attrs={"min": 0}),
            "address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = [
            "name",
            "code",
            "contact_person",
            "email",
            "phone",
            "shipping_address",
            "notes",
            "is_active",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Metro Retail Group"}),
            "code": forms.TextInput(attrs={"placeholder": "e.g. CUS-001"}),
            "contact_person": forms.TextInput(attrs={"placeholder": "Receiving contact"}),
            "email": forms.EmailInput(attrs={"placeholder": "receiving@customer.com"}),
            "phone": forms.TextInput(attrs={"placeholder": "+1 555 0199"}),
            "shipping_address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 2}),
        }


class WarehouseLocationForm(forms.ModelForm):
    class Meta:
        model = WarehouseLocation
        fields = ["code", "name", "zone", "capacity", "description", "is_active"]
        widgets = {
            "code": forms.TextInput(attrs={"placeholder": "e.g. A-01-01"}),
            "name": forms.TextInput(attrs={"placeholder": "e.g. Aisle A Rack 1 Bin 1"}),
            "zone": forms.TextInput(attrs={"placeholder": "e.g. Zone A, Cold Room, Dock"}),
            "capacity": forms.NumberInput(attrs={"min": 0}),
            "description": forms.Textarea(attrs={"rows": 2}),
        }


class StockReceiptForm(forms.ModelForm):
    class Meta:
        model = StockReceipt
        fields = ["supplier", "reference_number", "notes"]
        widgets = {
            "reference_number": forms.TextInput(attrs={"placeholder": "PO # or supplier invoice #"}),
            "notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Delivery details or condition notes"}),
        }


class StockReceiptItemForm(forms.ModelForm):
    class Meta:
        model = StockReceiptItem
        fields = ["product", "quantity", "unit_cost", "to_location"]
        widgets = {
            "quantity": forms.NumberInput(attrs={"min": 1, "placeholder": "Qty"}),
            "unit_cost": forms.NumberInput(attrs={"min": 0, "step": "0.01", "placeholder": "0.00"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["to_location"].required = False


StockReceiptItemFormSet = inlineformset_factory(
    StockReceipt,
    StockReceiptItem,
    form=StockReceiptItemForm,
    extra=3,
    can_delete=True,
)


class DispatchOrderForm(forms.ModelForm):
    class Meta:
        model = DispatchOrder
        fields = ["customer", "priority", "requested_date", "shipping_address", "carrier", "tracking_number", "notes"]
        widgets = {
            "requested_date": forms.DateInput(attrs={"type": "date"}),
            "shipping_address": forms.Textarea(attrs={"rows": 2, "placeholder": "Defaults to customer's address if blank"}),
            "carrier": forms.TextInput(attrs={"placeholder": "e.g. DHL, FedEx, Internal Fleet"}),
            "tracking_number": forms.TextInput(attrs={"placeholder": "Optional tracking #"}),
            "notes": forms.Textarea(attrs={"rows": 2, "placeholder": "Packing or delivery instructions"}),
        }


class DispatchOrderItemForm(forms.ModelForm):
    class Meta:
        model = DispatchOrderItem
        fields = ["product", "quantity_requested", "unit_price", "from_location"]
        widgets = {
            "quantity_requested": forms.NumberInput(attrs={"min": 1, "placeholder": "Qty"}),
            "unit_price": forms.NumberInput(attrs={"min": 0, "step": "0.01", "placeholder": "0.00"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["from_location"].required = False


DispatchOrderItemFormSet = inlineformset_factory(
    DispatchOrder,
    DispatchOrderItem,
    form=DispatchOrderItemForm,
    extra=3,
    can_delete=True,
)


class DispatchFulfillForm(forms.Form):
    carrier = forms.CharField(
        max_length=80,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "e.g. DHL, FedEx, Own Truck"}),
    )
    tracking_number = forms.CharField(
        max_length=80,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Tracking or waybill #"}),
    )
