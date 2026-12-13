import glob
import os
import pandas as pd

RAW_DIR = r"data\kmv\arecanut_raw"
OUT_CSV = r"data\kmv\arecanut_kmv_2021_2026.csv"

files = sorted(glob.glob(os.path.join(RAW_DIR, "*.xls*")))
frames = []
skipped_empty = 0

for path in files:
    try:
        tables = pd.read_html(path)
    except Exception:
        try:
            tables = [pd.read_excel(path)]
        except Exception as e:
            print(f"[SKIP] Could not parse {os.path.basename(path)}: {e}")
            continue

    df = max(tables, key=len)
    if df.empty or df.astype(str).apply(lambda c: c.str.contains("No Records Found", case=False, na=False)).any().any():
        skipped_empty += 1
        continue

    # Promote first header row if pandas used numeric column indices
    if all(isinstance(c, int) for c in df.columns):
        df.columns = [str(v).strip() for v in df.iloc[0]]
        df = df.iloc[1:].copy()

    # Forward-fill Market / District from KMV merged table cells
    for col in df.columns:
        if col.lower() in {"market", "apmc", "district", "market name"}:
            df[col] = df[col].ffill()

    df["Source_File"] = os.path.basename(path)
    frames.append(df)

merged = pd.concat(frames, ignore_index=True)
os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
merged.to_csv(OUT_CSV, index=False)
print(f"Merged {len(frames)} valid files (skipped {skipped_empty} empty) -> {len(merged):,} rows saved to {OUT_CSV}")