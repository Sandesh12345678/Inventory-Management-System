# Stockroom — Warehouse Inventory Management System

A Django web application for managing warehouse inventory across multiple suppliers, storage locations, incoming goods receipts, customer dispatch requests, and full stock movement tracking.

## Run locally

```powershell
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_warehouse   # optional demo dataset
python manage.py runserver
```

Alternatively, apply migrations and add the demo dataset with one command:

```powershell
python script.py
```

Open http://127.0.0.1:8000/. The Django admin is available at `/admin/`; create an admin account with `python manage.py createsuperuser`.

## Core Features

- **Inventory Management (`/products/`)**: Full product catalog with unique indexed SKUs, categories, cost/sale pricing, reorder thresholds, on-hand vs. reserved vs. available quantities, filters, and CSV export.
- **Multi-Supplier Management (`/suppliers/`)**: Track multiple suppliers per product with preferred vendor flags, supplier SKUs, unit costs, and lead times.
- **Incoming Stock Receipts (`/receipts/`)**: Goods Received Notes (GRNs) with multi-line items. Save as draft or receive immediately to atomically increment inventory, update bin stock, update supplier links/costs, and record `IN` movements.
- **Customer & Dispatch Order Workflow (`/orders/`)**: Manage customer orders through `Pending → Approved (Reserved) → Packing → Dispatched` (or `Cancelled`). Approving validates available stock and reserves units; dispatching atomically deducts stock, clears reservations, logs `OUT` movements, and records carrier/tracking info. Includes printable packing slips.
- **Warehouse Locations (`/locations/`)**: Organize storage into zones, aisles, racks, and bins with capacity and utilization tracking plus bin-level stock counts.
- **Movement Monitoring (`/movements/`)**: Complete immutable audit trail with signed deltas, running balances, routes (`from → to`), supplier/customer references, search/type filters, and CSV export.
  - **Internal Transfers (`/movements/transfer/`)**: Move stock between warehouse locations without altering total warehouse quantity.
  - **Stock Adjustments (`/movements/adjust/`)**: Reconcile physical cycle counts with reason tracking.
- **Dashboard (`/`)**: Real-time KPIs (products, on-hand/reserved/available units, low/out-of-stock alerts, open dispatches, stock value), category breakdown, active dispatch queue, 30-day inflow/outflow/transfer summary, bin utilization, and recent movements.

## Tests

```powershell
python manage.py test
```
