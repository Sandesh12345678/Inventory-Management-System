# Stockroom

A simple Django warehouse inventory app for tracking products, stock levels, and stock-in/stock-out history.

## Run locally

```powershell
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000/. The optional Django admin is available at `/admin/`; create an admin account with `python manage.py createsuperuser`.

## Inventory features

- Add, edit, search, and remove products.
- Record stock receipts and issues with a movement history. Stock issues cannot exceed available units.
- See low-stock items and unit totals by category on the dashboard.

The dashboard builds category totals with a dictionary, taking one pass over the products (O(n) time). Product SKUs are unique and indexed by the database for efficient exact lookups.
