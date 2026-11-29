
import pandas as pd
from pathlib import Path

root = Path(__file__).resolve().parents[1]
output_dir = root / "CSV_Output"

files = [
    p for p in root.rglob("*")
    if p.suffix.lower() in [".xlsx", ".xls"]
    and not p.name.startswith("~$")
]

success = 0
failed = 0

print(f"找到 {len(files)} 個 Excel 檔案\n")

for i, file in enumerate(files, 1):
    try:
        df = pd.read_excel(file, dtype=str)

        relative_path = file.relative_to(root)
        output = output_dir / relative_path.with_suffix(".csv")
        output.parent.mkdir(parents=True, exist_ok=True)

        df.to_csv(
            output,
            index=False,
            encoding="utf-8-sig"
        )

        success += 1
        print(f"[{i}/{len(files)}] 成功：{relative_path}")
        print(f"資料筆數：{len(df):,}\n")

    except Exception as e:
        failed += 1
        print(f"[失敗] {file.name}：{e}")

print("========== 轉換完成 ==========")
print(f"成功：{success} 份")
print(f"失敗：{failed} 份")
print(f"輸出位置：{output_dir}")
