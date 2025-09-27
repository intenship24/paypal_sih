import re

def validate_account_number(account_number):
    return len(account_number) <= 15 and re.match("^[A-Za-z0-9]+$", account_number)
