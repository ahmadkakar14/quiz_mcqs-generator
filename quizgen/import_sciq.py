"""Load SciQ into the question bank. Safe to run twice. Needs: pip install datasets"""
from datasets import load_dataset
from app import app, db
import bank

def main():
    with app.app_context():
        for split, rows in load_dataset("allenai/sciq").items():
            print(f"{split}: {len(rows)} read, {bank.insert(db(), rows, split)} added")
        print("Records in bank:", db().execute("SELECT COUNT(*) FROM bank").fetchone()[0])

if __name__ == "__main__":
    main()
