"""
PTB-XL to Excel - configured for Shifali's Mac
"""
import pandas as pd
import ast
import os

# Your exact paths
DATASET_PATH = "/Users/shifaligupta/Downloads/ptb-xl-a-large-publicly-available-electrocardiography-dataset-1.0.1"
OUTPUT_FOLDER = "/Users/shifaligupta/Downloads/ptbxl_excel_output"

os.makedirs(OUTPUT_FOLDER, exist_ok=True)

print("Step 1/4: Loading ptbxl_database.csv ...")
db = pd.read_csv(os.path.join(DATASET_PATH, "ptbxl_database.csv"),
                 index_col="ecg_id")
print(f"  Loaded {len(db)} ECG records.")

print("Step 2/4: Loading scp_statements.csv ...")
scp = pd.read_csv(os.path.join(DATASET_PATH, "scp_statements.csv"), index_col=0)

print("Step 3/4: Adding readable diagnosis column ...")
db.scp_codes = db.scp_codes.apply(lambda x: ast.literal_eval(x))

def describe(codes_dict):
    parts = []
    for code, conf in codes_dict.items():
        if code in scp.index:
            desc = scp.loc[code, "description"]
            parts.append(f"{code} ({desc}) [{conf}]")
        else:
            parts.append(f"{code} [{conf}]")
    return "; ".join(parts)

db["diagnosis_readable"] = db.scp_codes.apply(describe)
db["scp_codes"] = db["scp_codes"].astype(str)  # make Excel-friendly

print("Step 4/4: Writing Excel files ...")
out_main = os.path.join(OUTPUT_FOLDER, "ptbxl_metadata.xlsx")
db.to_excel(out_main, index=True)
print(f"  -> {out_main}")

out_scp = os.path.join(OUTPUT_FOLDER, "scp_statements.xlsx")
scp.to_excel(out_scp, index=True)
print(f"  -> {out_scp}")

print(f"\nDONE. Files are in: {OUTPUT_FOLDER}")
print(f"Open them in Excel or Numbers.")