# Star export

Written by `scripts/export_star.py` out of the app's own database (`../tahsil.db`). No row is typed by hand; an empty table is written with its header and says 0 rows.

| file | table | rows | columns |
| --- | --- | --- | --- |
| `dim_customers` | customers | 12 | id, name, phone, area, lat, lon, terms_days, demo_id |
| `invoices` | invoices | 16 | id, customer_id, number, issued_on, due_on, total, paid, demo_id |
| `payments` | payments | 2 | id, client_uuid, invoice_id, customer_id, rep_id, amount, method, note, photo, lat, lon, captured_at, recorded_at, device, demo_id |
| `dim_reps` | reps | 3 | id, code, token, name, phone, role, active, demo_id |
| `visits` | visits | 0 | id, client_uuid, customer_id, rep_id, outcome, note, lat, lon, at, recorded_at, demo_id |

Fact tables keep the grain of their source table: one row per record. Dimension tables are the tables marked `dim_`; join them on the id column they share with the fact table (`party_id`, `invoice_id`, `code`, ...).
