from django.contrib import messages
from django.db import transaction
from django.db.models import F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render

from .forms import ProductForm, StockMovementForm
from .models import Product, StockMovement


def dashboard(request):
    products = Product.objects.all()
    category_totals = {}
    for category, quantity in products.values_list("category", "quantity"):
        label = category or "Uncategorized"
        category_totals[label] = category_totals.get(label, 0) + quantity

    context = {
        "product_count": products.count(),
        "unit_count": products.aggregate(total=Sum("quantity"))["total"] or 0,
        "low_stock_count": products.filter(
            quantity__lte=F("low_stock_threshold")
        ).count(),
        "low_stock_products": products.filter(
            quantity__lte=F("low_stock_threshold")
        )[:6],
        "recent_movements": StockMovement.objects.select_related("product")[:6],
        "category_totals": sorted(category_totals.items()),
    }
    return render(request, "inventory/dashboard.html", context)


def product_list(request):
    query = request.GET.get("q", "").strip()
    products = Product.objects.all()
    if query:
        products = products.filter(
            Q(name__icontains=query)
            | Q(sku__icontains=query)
            | Q(category__icontains=query)
            | Q(location__icontains=query)
        )
    if request.GET.get("low") == "1":
        products = products.filter(quantity__lte=F("low_stock_threshold"))
    return render(
        request,
        "inventory/product_list.html",
        {"products": products, "query": query, "low_only": request.GET.get("low") == "1"},
    )


def product_detail(request, pk):
    product = get_object_or_404(Product, pk=pk)
    form = StockMovementForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            product = Product.objects.select_for_update().get(pk=pk)
            movement = form.save(commit=False)
            movement.product = product
            if movement.movement_type == StockMovement.OUT and movement.quantity > product.quantity:
                form.add_error("quantity", "Cannot remove more stock than is available.")
            else:
                if movement.movement_type == StockMovement.IN:
                    product.quantity += movement.quantity
                else:
                    product.quantity -= movement.quantity
                product.save(update_fields=["quantity", "updated_at"])
                movement.save()
                messages.success(request, "Stock movement recorded.")
                return redirect("product_detail", pk=pk)
    return render(
        request,
        "inventory/product_detail.html",
        {
            "product": product,
            "form": form,
            "movements": product.movements.all()[:20],
        },
    )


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
        product.delete()
        messages.success(request, "Product deleted.")
        return redirect("product_list")
    return render(request, "inventory/product_confirm_delete.html", {"product": product})


def movement_list(request):
    movements = StockMovement.objects.select_related("product")
    query = request.GET.get("q", "").strip()
    if query:
        movements = movements.filter(
            Q(product__name__icontains=query) | Q(product__sku__icontains=query)
        )
    return render(
        request, "inventory/movement_list.html", {"movements": movements, "query": query}
    )
