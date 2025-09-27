# sih.py
from flask import Flask, render_template, request, redirect, url_for, flash, session
from my_transaction import process_transaction, get_transactions, get_balances, save_balances
from utils.validation import validate_account_number
from utils.language import TRANSLATIONS
import fraud
import random
import json
import os
import requests
import time
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'sih25_secret_key'

# Bank and Branch Data
BANKS = ["SBI", "PNB", "Axis Bank", "HDFC Bank", "ICICI Bank"]
BRANCHES = ["Bhubaneswar", "Cuttack", "Rourkela", "Berhampur", "Balasore", "Sambalpur"]

# OTP storage
OTP_STORE = {}

# Files
OFFLINE_QUEUE_FILE = "data/offline_queue.json"
TRANSACTIONS_FILE = "data/transactions.json"
os.makedirs("data", exist_ok=True)

if not os.path.exists(TRANSACTIONS_FILE):
    with open(TRANSACTIONS_FILE, "w") as f:
        json.dump([], f)
if not os.path.exists(OFFLINE_QUEUE_FILE):
    with open(OFFLINE_QUEUE_FILE, "w") as f:
        json.dump([], f)

SUPPORTED_LANGS = list(TRANSLATIONS.keys())

# ---------------- Utilities ----------------

def load_offline_queue():
    try:
        with open(OFFLINE_QUEUE_FILE, "r") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []

def save_offline_queue(queue):
    with open(OFFLINE_QUEUE_FILE, "w") as f:
        json.dump(queue, f, indent=4)

def is_online():
    try:
        requests.get("https://www.google.com", timeout=3)
        return True
    except Exception:
        return False

def mask_account(acc):
    s = str(acc)
    if len(s) <= 4:
        return "****" + s
    return "*" * (len(s) - 4) + s[-4:]

def make_txn_id():
    return f"TXN{int(time.time()*1000)}{random.randint(100,999)}"

def save_receipt_record(record):
    try:
        with open(TRANSACTIONS_FILE, "r") as f:
            data = json.load(f)
    except Exception:
        data = []
    data.append(record)
    with open(TRANSACTIONS_FILE, "w") as f:
        json.dump(data, f, indent=4)

def translate(key, **kwargs):
    lang = session.get('lang', 'en-US')
    trans = TRANSLATIONS.get(lang, TRANSLATIONS['en-US'])
    text = trans.get(key, TRANSLATIONS['en-US'].get(key, key))
    return text.format(**kwargs) if kwargs else text

# ---------------- Routes ----------------

@app.route('/', methods=['GET'])
def home():
    status = translate('status_online') if is_online() else translate('status_offline')
    offline_queue = load_offline_queue()
    session['voice_message'] = translate('welcome')
    lang = session.get('lang', 'en-US')
    return render_template(
        'index.html',
        banks=BANKS,
        branches=BRANCHES,
        offline_queue=offline_queue,
        status=status,
        languages=SUPPORTED_LANGS,
        TRANSLATIONS=TRANSLATIONS,
        current_lang=lang
    )

@app.route('/set-language', methods=['POST'])
def set_language():
    lang = request.form.get('language', 'en-US')
    if lang not in SUPPORTED_LANGS:
        lang = 'en-US'
    session['lang'] = lang
    flash(TRANSLATIONS[lang]['lang_name'] + " selected")
    return redirect(url_for('home'))

# ---------------- SEND MONEY (with OTP) ----------------
@app.route('/check-transaction', methods=['POST'])
def check_transaction():
    bank = request.form.get('bank')
    branch = request.form.get('branch')
    account_number = request.form.get('account_number')
    amount = request.form.get('amount')

    if not bank or not branch or not account_number or not amount:
        flash(translate('otp_invalid'))
        return redirect(url_for('home'))

    if not validate_account_number(account_number):
        flash("Account number must be alphanumeric and max 15 characters!")
        return redirect(url_for('home'))

    try:
        amount = float(amount)
        if amount <= 0:
            flash("Amount must be greater than 0!")
            return redirect(url_for('home'))
    except ValueError:
        flash("Invalid amount!")
        return redirect(url_for('home'))

    otp = str(random.randint(100000, 999999))
    OTP_STORE[account_number] = {
        "otp": otp,
        "bank": bank,
        "branch": branch,
        "amount": amount,
        "time": time.time()
    }

    session['account_number'] = account_number
    session['otp_display'] = otp
    return redirect(url_for('otp_verification'))

@app.route('/otp-verification', methods=['GET', 'POST'])
def otp_verification():
    account_number = session.get('account_number')
    otp_display = session.get('otp_display')
    if not account_number or account_number not in OTP_STORE:
        flash(translate('otp_invalid'))
        return redirect(url_for('home'))

    otp_data = OTP_STORE[account_number]
    elapsed = time.time() - otp_data['time']
    remaining_time = int(120 - elapsed)
    if remaining_time <= 0:
        OTP_STORE.pop(account_number, None)
        session.pop('otp_display', None)
        flash(translate('otp_expired'))
        return redirect(url_for('home'))

    if request.method == 'POST':
        entered = request.form.get('otp')
        if entered == otp_data['otp']:
            data = OTP_STORE.pop(account_number)
            session.pop('otp_display', None)

            txn_id = make_txn_id()
            timestamp = datetime.now().isoformat(sep=' ', timespec='seconds')
            masked = mask_account(account_number)

            balances = get_balances()

            if is_online():
                flagged = fraud.check_fraud(data['bank'], data['branch'], account_number, data['amount'])
                status = 'fraud' if flagged else 'success'
                process_transaction(data['bank'], data['branch'], account_number, data['amount'], bool(flagged))
            else:
                flagged = False
                status = 'queued'
                q = load_offline_queue()
                q.append({
                    "txn_id": txn_id,
                    "bank": data['bank'],
                    "branch": data['branch'],
                    "account_number": account_number,
                    "amount": data['amount'],
                    "queued_at": datetime.now().isoformat(sep=' ', timespec='seconds')
                })
                save_offline_queue(q)

            balances = get_balances()
            remaining_balance = balances.get(data['bank'], {}).get(data['branch'], {}).get(account_number, 0)

            receipt = {
                "txn_id": txn_id,
                "bank": data['bank'],
                "branch": data['branch'],
                "account_masked": masked,
                "amount": data['amount'],
                "timestamp": timestamp,
                "status": status,
                "flagged": bool(flagged),
                "remaining_balance": remaining_balance,
                "type": "debit"
            }
            save_receipt_record(receipt)
            session['last_txn'] = receipt

            if status == 'success':
                session['voice_message'] = translate('success', amount=data['amount'])
                flash(translate('txn_success_flash', amount=data['amount']))
            elif status == 'fraud':
                session['voice_message'] = translate('fraud', amount=data['amount'])
                flash(translate('txn_fraud_flash', amount=data['amount']))
            else:
                session['voice_message'] = translate('offline_queued', amount=data['amount'])
                flash(translate('txn_queued_flash', amount=data['amount']))

            return redirect(url_for('receipt'))
        else:
            flash(translate('otp_invalid'))
            return redirect(url_for('otp_verification'))

    lang = session.get('lang', 'en-US')
    return render_template(
        'otp.html',
        account_number=account_number,
        otp_display=otp_display,
        remaining_time=remaining_time,
        TRANSLATIONS=TRANSLATIONS,
        current_lang=lang
    )

# ---------------- RECEIVE MONEY ----------------
@app.route("/receive", methods=["GET", "POST"])
def receive_money():
    balances = get_balances()
    if request.method == "POST":
        bank = request.form["bank"]
        branch = request.form["branch"]
        account = request.form["account"]
        amount = float(request.form["amount"])

        balances[bank][branch][account] += amount
        save_balances(balances)

        txn_id = make_txn_id()
        timestamp = datetime.now().isoformat(sep=' ', timespec='seconds')
        masked = mask_account(account)

        txn = {
            "txn_id": txn_id,
            "bank": bank,
            "branch": branch,
            "account_masked": masked,
            "amount": amount,
            "timestamp": timestamp,
            "status": "success",
            "remaining_balance": balances[bank][branch][account],
            "type": "credit"
        }

        save_receipt_record(txn)
        flash("Money received successfully ✅")
        session["voice_message"] = "Money received successfully"
        return redirect(url_for("history"))

    return render_template("receive.html", banks=balances.keys())

# ---------------- RECEIPT ----------------
@app.route('/receipt')
def receipt():
    last = session.get('last_txn')
    if not last:
        flash("No recent transaction to show receipt for.")
        return redirect(url_for('home'))
    lang = session.get('lang', 'en-US')
    t = TRANSLATIONS.get(lang, TRANSLATIONS['en-US'])
    return render_template(
        'receipt.html',
        txn=last,
        t=t,
        TRANSLATIONS=TRANSLATIONS,
        current_lang=lang
    )

# ---------------- HISTORY ----------------
@app.route('/history')
def history():
    try:
        with open(TRANSACTIONS_FILE, "r") as f:
            receipts = json.load(f)
    except Exception:
        receipts = []
    lang = session.get('lang', 'en-US')
    t = TRANSLATIONS.get(lang, TRANSLATIONS['en-US'])
    return render_template(
        'history.html',
        receipts=receipts,
        t=t,
        TRANSLATIONS=TRANSLATIONS,
        current_lang=lang
    )

# ---------------- Main ----------------
if __name__ == '__main__':
    app.run(debug=True)
# sih.py
from flask import Flask, render_template, request, redirect, url_for, flash, session
from my_transaction import process_transaction, get_transactions, get_balances, save_balances
from utils.validation import validate_account_number
from utils.language import TRANSLATIONS
import fraud
import random
import json
import os
import requests
import time
from datetime import datetime

app = Flask(__name__)
app.secret_key = 'sih25_secret_key'

# ------------------- Bank & Branch -------------------
BANKS = ["SBI", "PNB", "Axis Bank", "HDFC Bank", "ICICI Bank"]
BRANCHES = ["Bhubaneswar", "Cuttack", "Rourkela", "Berhampur", "Balasore", "Sambalpur"]

# OTP store
OTP_STORE = {}

# ------------------- File paths -------------------
OFFLINE_QUEUE_FILE = "data/offline_queue.json"
TRANSACTIONS_FILE = "data/transactions.json"
os.makedirs("data", exist_ok=True)

if not os.path.exists(TRANSACTIONS_FILE):
    with open(TRANSACTIONS_FILE, "w") as f:
        json.dump([], f)
if not os.path.exists(OFFLINE_QUEUE_FILE):
    with open(OFFLINE_QUEUE_FILE, "w") as f:
        json.dump([], f)

SUPPORTED_LANGS = list(TRANSLATIONS.keys())

# ------------------- Utils -------------------
def load_offline_queue():
    try:
        with open(OFFLINE_QUEUE_FILE, "r") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []

def save_offline_queue(queue):
    with open(OFFLINE_QUEUE_FILE, "w") as f:
        json.dump(queue, f, indent=4)

def is_online():
    try:
        requests.get("https://www.google.com", timeout=3)
        return True
    except Exception:
        return False

def mask_account(acc):
    s = str(acc)
    if len(s) <= 4:
        return "****" + s
    return "*" * (len(s) - 4) + s[-4:]

def make_txn_id():
    return f"TXN{int(time.time()*1000)}{random.randint(100,999)}"

def save_receipt_record(record):
    try:
        with open(TRANSACTIONS_FILE, "r") as f:
            data = json.load(f)
    except Exception:
        data = []
    data.append(record)
    with open(TRANSACTIONS_FILE, "w") as f:
        json.dump(data, f, indent=4)

def translate(key, **kwargs):
    lang = session.get('lang', 'en-US')
    trans = TRANSLATIONS.get(lang, TRANSLATIONS['en-US'])
    text = trans.get(key, TRANSLATIONS['en-US'].get(key, key))
    return text.format(**kwargs) if kwargs else text

# ------------------- Routes -------------------

@app.route('/', methods=['GET'])
def home():
    status = translate('status_online') if is_online() else translate('status_offline')
    offline_queue = load_offline_queue()
    session['voice_message'] = translate('welcome')
    lang = session.get('lang', 'en-US')
    return render_template(
        'index.html',
        banks=BANKS,
        branches=BRANCHES,
        offline_queue=offline_queue,
        status=status,
        languages=SUPPORTED_LANGS,
        TRANSLATIONS=TRANSLATIONS,
        current_lang=lang
    )

@app.route('/set-language', methods=['POST'])
def set_language():
    lang = request.form.get('language', 'en-US')
    if lang not in SUPPORTED_LANGS:
        lang = 'en-US'
    session['lang'] = lang
    flash(TRANSLATIONS[lang]['lang_name'] + " selected")
    return redirect(url_for('home'))

# ---------------- SEND MONEY ----------------
@app.route('/check-transaction', methods=['POST'])
def check_transaction():
    bank = request.form.get('bank')
    branch = request.form.get('branch')
    account_number = request.form.get('account_number')
    amount = request.form.get('amount')

    if not bank or not branch or not account_number or not amount:
        flash(translate('otp_invalid'))
        return redirect(url_for('home'))

    if not validate_account_number(account_number):
        flash("Account number must be alphanumeric and max 15 characters!")
        return redirect(url_for('home'))

    try:
        amount = float(amount)
        if amount <= 0:
            flash("Amount must be greater than 0!")
            return redirect(url_for('home'))
    except ValueError:
        flash("Invalid amount!")
        return redirect(url_for('home'))

    otp = str(random.randint(100000, 999999))
    OTP_STORE[account_number] = {
        "otp": otp,
        "bank": bank,
        "branch": branch,
        "amount": amount,
        "time": time.time()
    }

    session['account_number'] = account_number
    session['otp_display'] = otp
    return redirect(url_for('otp_verification'))

@app.route('/otp-verification', methods=['GET', 'POST'])
def otp_verification():
    account_number = session.get('account_number')
    otp_display = session.get('otp_display')
    if not account_number or account_number not in OTP_STORE:
        flash(translate('otp_invalid'))
        return redirect(url_for('home'))

    otp_data = OTP_STORE[account_number]
    elapsed = time.time() - otp_data['time']
    remaining_time = int(120 - elapsed)
    if remaining_time <= 0:
        OTP_STORE.pop(account_number, None)
        session.pop('otp_display', None)
        flash(translate('otp_expired'))
        return redirect(url_for('home'))

    if request.method == 'POST':
        entered = request.form.get('otp')
        if entered == otp_data['otp']:
            data = OTP_STORE.pop(account_number)
            session.pop('otp_display', None)

            txn_id = make_txn_id()
            timestamp = datetime.now().isoformat(sep=' ', timespec='seconds')
            masked = mask_account(account_number)

            balances = get_balances()

            if is_online():
                flagged = fraud.check_fraud(data['bank'], data['branch'], account_number, data['amount'])
                status = 'fraud' if flagged else 'success'
                process_transaction(data['bank'], data['branch'], account_number, data['amount'], bool(flagged))
            else:
                flagged = False
                status = 'queued'
                q = load_offline_queue()
                q.append({
                    "txn_id": txn_id,
                    "bank": data['bank'],
                    "branch": data['branch'],
                    "account_number": account_number,
                    "amount": data['amount'],
                    "queued_at": datetime.now().isoformat(sep=' ', timespec='seconds')
                })
                save_offline_queue(q)

            balances = get_balances()
            remaining_balance = balances.get(data['bank'], {}).get(data['branch'], {}).get(account_number, 0)

            receipt = {
                "txn_id": txn_id,
                "bank": data['bank'],
                "branch": data['branch'],
                "account_masked": masked,
                "amount": data['amount'],
                "timestamp": timestamp,
                "status": status,
                "flagged": bool(flagged),
                "remaining_balance": remaining_balance,
                "type": "debit"
            }
            save_receipt_record(receipt)
            session['last_txn'] = receipt

            if status == 'success':
                session['voice_message'] = translate('success', amount=data['amount'])
                flash(translate('txn_success_flash', amount=data['amount']))
            elif status == 'fraud':
                session['voice_message'] = translate('fraud', amount=data['amount'])
                flash(translate('txn_fraud_flash', amount=data['amount']))
            else:
                session['voice_message'] = translate('offline_queued', amount=data['amount'])
                flash(translate('txn_queued_flash', amount=data['amount']))

            return redirect(url_for('receipt'))
        else:
            flash(translate('otp_invalid'))
            return redirect(url_for('otp_verification'))

    lang = session.get('lang', 'en-US')
    return render_template(
        'otp.html',
        account_number=account_number,
        otp_display=otp_display,
        remaining_time=remaining_time,
        TRANSLATIONS=TRANSLATIONS,
        current_lang=lang
    )

# ---------------- RECEIVE MONEY ----------------
@app.route("/receive", methods=["GET", "POST"])
def receive_money():
    balances = get_balances()
    if request.method == "POST":
        bank = request.form["bank"]
        branch = request.form["branch"]
        account = request.form["account"]
        amount = float(request.form["amount"])

        if bank not in balances:
            balances[bank] = {}
        if branch not in balances[bank]:
            balances[bank][branch] = {}
        if account not in balances[bank][branch]:
            balances[bank][branch][account] = 0

        balances[bank][branch][account] += amount
        save_balances(balances)

        txn_id = make_txn_id()
        timestamp = datetime.now().isoformat(sep=' ', timespec='seconds')
        masked = mask_account(account)

        txn = {
            "txn_id": txn_id,
            "bank": bank,
            "branch": branch,
            "account_masked": masked,
            "amount": amount,
            "timestamp": timestamp,
            "status": "success",
            "remaining_balance": balances[bank][branch][account],
            "type": "credit"
        }

        save_receipt_record(txn)
        flash("Money received successfully ✅")
        session["voice_message"] = "Money received successfully"
        session["last_txn"] = txn
        return redirect(url_for("receipt"))

    return render_template("receive.html", banks=BANKS, branches=BRANCHES)

# ---------------- RECEIPT ----------------
@app.route('/receipt')
def receipt():
    last = session.get('last_txn')
    if not last:
        flash("No recent transaction to show receipt for.")
        return redirect(url_for('home'))
    lang = session.get('lang', 'en-US')
    t = TRANSLATIONS.get(lang, TRANSLATIONS['en-US'])
    return render_template(
        'receipt.html',
        txn=last,
        t=t,
        TRANSLATIONS=TRANSLATIONS,
        current_lang=lang
    )

# ---------------- HISTORY ----------------
@app.route('/history')
def history():
    try:
        with open(TRANSACTIONS_FILE, "r") as f:
            receipts = json.load(f)
    except Exception:
        receipts = []
    lang = session.get('lang', 'en-US')
    t = TRANSLATIONS.get(lang, TRANSLATIONS['en-US'])
    return render_template(
        'history.html',
        receipts=receipts,
        t=t,
        TRANSLATIONS=TRANSLATIONS,
        current_lang=lang
    )

# ---------------- MAIN ----------------
if __name__ == '__main__':
    app.run(debug=True)
