# Jeeves Docs Table Scraper

Export one or more tables from `https://docs.jeeves.cloud/Table/<table-name>` to semicolon-separated CSV.

Requires Python 3.10 or newer.

```powershell
python jeeves_scrape.py bh
```

This writes `output\bh.csv` with the six visible grid columns:

- Prompt
- Data name
- Jeeves data type
- Number of characters
- Decimal places
- SQL data type

You can also pass a full table URL:

```powershell
python jeeves_scrape.py https://docs.jeeves.cloud/Table/bh
```

To export multiple tables, add one table name or table URL per line in `tables.txt`:

```text
bh
be
https://docs.jeeves.cloud/Table/ftg
```

Then run:

```powershell
python jeeves_scrape.py --input tables.txt
```

This writes one file per table, for example `output\bh.csv`, `output\be.csv`, and `output\ftg.csv`.

To place output in a different folder:

```powershell
python jeeves_scrape.py --input tables.txt --output exports
```

Useful options:

```powershell
python jeeves_scrape.py bh --output exports
python jeeves_scrape.py bh --version 20260
python jeeves_scrape.py bh --format xlsx
```

Existing files with the same table name and format are overwritten.

CSV export uses semicolon as the fixed separator for Danish/European Excel defaults and only needs the Python standard library. XLSX export requires `openpyxl`, which is listed in `requirements.txt`:

```powershell
python -m pip install -r requirements.txt
```
