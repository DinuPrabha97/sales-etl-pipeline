# Dashboard Setup — Metabase

This project uses [Metabase](https://www.metabase.com/) (open source, runs in Docker)
as the BI layer on top of the `warehouse` schema in Postgres. It ships as a service
in `docker-compose.yml`, so anyone cloning this repo can spin it up alongside the
database — no separate install needed.

## 1. Start the containers

```bash
docker compose up -d
```

This starts:
- `sales_etl_postgres` — the warehouse (host port `5433`)
- `sales_etl_metabase` — the BI tool (host port `3000`)

Confirm both are up:

```bash
docker ps
```

## 2. First-time Metabase setup

1. Open **http://localhost:3000** in your browser.
2. Metabase will walk you through a one-time setup wizard: create an admin
   account (this is local to your machine, not a hosted service).
3. When asked to add a database, choose:

   | Field | Value |
   |---|---|
   | Database type | PostgreSQL |
   | Display name | Sales DW |
   | Host | `postgres` *(the container name — not `localhost`)* |
   | Port | `5432` *(the container-internal port — not `5433`)* |
   | Database name | `sales_dw` |
   | Username | `postgres` |
   | Password | `postgres` |

   > `postgres`/`5432` works here because Metabase and Postgres talk to each
   > other over the Docker Compose network, where each service reaches the
   > other by its service name. `5433` is only relevant when connecting from
   > your host machine (e.g. `psql`, DBeaver).

4. Click **Connect**. Metabase will scan the schema — you should see
   `warehouse` and `staging` show up as available schemas within a minute or two.

## 3. Build the dashboard

Go to **+ New → Dashboard**, name it something like `Sales Warehouse Overview`,
then add each question below (create each as a **New Question → SQL query**,
paste the query, save it, then add it to the dashboard).

See `dashboard_queries.sql` for the exact queries to use — they map to a
6-tile dashboard:

1. Monthly Net Revenue by Region (line/bar chart)
2. Top 10 Products by Revenue (bar chart)
3. Order Status Breakdown (pie chart)
4. Sales Rep Leaderboard (table)
5. Customer Segment Distribution — current customers only (pie chart)
6. **SCD Type 2 — Customer Version History** (table) — this is the tile
   that shows off what makes the pipeline more than a basic ETL, so put it
   somewhere visible.

## 4. Save a screenshot for the repo

Once the dashboard has real data in it:

1. Use Metabase's built-in **sharing/export** option (top right of the
   dashboard) to download a screenshot or PNG, or just take a manual screenshot.
2. Save it to `docs/dashboard_overview.png`.
3. Reference it in `README.md`, e.g.:

   ```markdown
   ## Dashboard

   ![Sales dashboard](docs/dashboard_overview.png)
   ```

That gives your GitHub README (and LinkedIn post) an actual visual instead of
just code and tables.

## 5. Re-running the pipeline updates the dashboard automatically

Since Metabase queries the warehouse live, running
`python etl/run_pipeline.py` again (e.g. after the incremental-load demo in
the main README) and refreshing a dashboard tile will show the change —
useful for demonstrating the SCD Type 2 behavior visually: refresh the
"Customer Version History" tile after updating `CUST0001`'s segment and
re-running the pipeline, and you'll see the second row appear.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Metabase can't connect to `postgres` host | Postgres container isn't healthy yet — wait a few seconds and retry, or check `docker logs sales_etl_postgres` |
| Metabase loads but `warehouse` schema is empty | The ETL pipeline hasn't been run yet, or failed — check `logs/etl_pipeline.log` and the `.env` `DB_PORT` value (should be `5433` for host-side connections) |
| `docker compose up -d` fails with a `npipe`/Docker API error | Docker Desktop isn't running — open it and wait for the whale icon to show "running" before retrying |
