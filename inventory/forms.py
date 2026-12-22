from django import forms

from .models import Product, StockMovement


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ["name", "sku", "category", "location", "low_stock_threshold"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Packing tape"}),
            "sku": forms.TextInput(attrs={"placeholder": "e.g. PKG-001"}),
            "category": forms.TextInput(attrs={"placeholder": "e.g. Packaging"}),
            "location": forms.TextInput(attrs={"placeholder": "e.g. Aisle 2"}),
            "low_stock_threshold": forms.NumberInput(attrs={"min": 0}),
        }


class StockMovementForm(forms.ModelForm):
    class Meta:
        model = StockMovement
        fields = ["movement_type", "quantity", "note"]
        widgets = {
            "quantity": forms.NumberInput(attrs={"min": 1}),
            "note": forms.TextInput(attrs={"placeholder": "Optional reference"}),
        }
