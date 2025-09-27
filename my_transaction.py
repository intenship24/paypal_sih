# my_transaction.py

import json
import os

# Path to store transactions
DATA_FILE = os.path.join(os.path.dirname(__file__), 'data', 'transactions.json')
BALANCES_FILE = os.path.join(os.path.dirname(__file__), 'data', 'balances.json')


def process_transaction(bank, branch, account_number, amount, flagged=False):
    """
    Adds a new transaction to the JSON file.
    """
    transaction = {
        "bank": bank,
        "branch": branch,
        "account_number": account_number,
        "amount": amount,
        "flagged": flagged
    }

    # Ensure the data directory exists
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)

    # Initialize the file if it doesn't exist
    if not os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'w') as f:
            json.dump([], f)

    # Read existing transactions, append, and save back
    with open(DATA_FILE, 'r+') as f:
        try:
            transactions = json.load(f)
            if not isinstance(transactions, list):
                transactions = []
        except json.JSONDecodeError:
            transactions = []

        transactions.append(transaction)
        f.seek(0)
        json.dump(transactions, f, indent=4)
        f.truncate()


def get_transactions():
    """
    Returns a list of all transactions from the JSON file.
    """
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, 'r') as f:
                transactions = json.load(f)
                if isinstance(transactions, list):
                    return transactions
        except json.JSONDecodeError:
            return []
    return []


def get_balances():
    """
    Returns a dict of account balances.
    """
    if os.path.exists(BALANCES_FILE):
        try:
            with open(BALANCES_FILE, 'r') as f:
                balances = json.load(f)
                if isinstance(balances, dict):
                    return balances
        except json.JSONDecodeError:
            return {}
    return {}


def save_balances(balances):
    """
    Saves the balances dict to JSON.
    """
    os.makedirs(os.path.dirname(BALANCES_FILE), exist_ok=True)
    with open(BALANCES_FILE, 'w') as f:
        json.dump(balances, f, indent=4)
