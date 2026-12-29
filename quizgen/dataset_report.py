"""Dataset evidence for Part 1 (SciQ). Run: pip install datasets pandas; python dataset_report.py"""
from datasets import load_dataset

data = load_dataset("allenai/sciq")  # train/validation/test splits already separated
for name, split in data.items():
    df = split.to_pandas()
    print(f"\n== {name}: {len(df)} records ==")
    print(df.dtypes)
    print("Empty values:\n", (df.apply(lambda c: c.astype(str).str.strip()) == "").sum())
    print("Duplicate questions:", df.question.duplicated().sum())
    print(df.head(3).to_dict("records"))
