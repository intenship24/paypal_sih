# fraud.py

def check_fraud(bank, branch, account_number, amount, threshold=1000):
    """
    Simple fraud detection: flags transaction if amount exceeds threshold.
    Returns True if fraudulent, False otherwise.
    """
    if amount > threshold:
        return True
    return False
