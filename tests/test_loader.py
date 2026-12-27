
from commerce_api.data_loader import load_datasets

if __name__ == "__main__":
    datasets = load_datasets()

    print("\nDATASETS LOADED SUCCESSFULLY!")

    for name, records in datasets.items():
        print(f"{name}: {len(records)} records")
