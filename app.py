import math
import os

from cs50 import SQL
from flask import Flask, jsonify, redirect, render_template, request, session
from flask_session import Session
from werkzeug.security import check_password_hash, generate_password_hash
from datetime import datetime
from decimal import Decimal, InvalidOperation
from stock_symbols import STOCKS as stocks


from helpers import apology, login_required, lookup, usd

# Configure application 
app = Flask(__name__)

# Custom filter
app.jinja_env.filters["usd"] = usd

# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

# Configure library
db = SQL("sqlite:///finance.db")

if __name__ == "__main__":
    app.run(debug=True)

@app.after_request
def after_request(response):
    """Ensure responses aren't cached"""
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Expires"] = 0
    response.headers["Pragma"] = "no-cache"
    return response


@app.route("/")
@login_required
def index():
    """Show portfolio of stocks"""
    stocks = db.execute("SELECT symbol, shares FROM user_stocks WHERE user_id = ? AND shares > 0", session["user_id"])
    user_info = db.execute("SELECT cash, username FROM users WHERE id = ?", session["user_id"])
    
    cash = user_info[0]["cash"]
    name = user_info[0]["username"]

    portfolio = []
    grand_total = cash

    for stock in stocks:
        quote = lookup(stock["symbol"])
        if quote:
            quantity = stock["shares"]
            total_price = quote["price"] * quantity

            portfolio.append({
                "symbol": quote["symbol"],
                "shares": quantity,
                "price": usd(quote["price"]),
                "total": usd(total_price)
            })

            grand_total += total_price

    return render_template("index.html", portfolio=portfolio, cash=usd(cash), grand_total=usd(grand_total), username=name)


@app.route("/buy", methods=["GET", "POST"])
@login_required
def buy():
    """Buy shares of stock"""
    if request.method == "POST":

        symbol = request.form.get("symbol")
        shares = request.form.get("shares")

        if not symbol:
            return apology("Must provide symbol", 400)

        stock = lookup(symbol)

        if stock is None:
            return apology("Invalid symbol", 400)

        try:
            shares_count = float(shares)
            if shares_count <= 0 or not shares_count.is_integer():
                return apology("Must provide a positive whole number", 400)

            shares_count = int(shares)
        except (ValueError, TypeError):
            return apology("Must provide a valid integer for shares", 400)

        price = stock["price"]
        total_price = price * shares_count
        cash = db.execute("SELECT cash FROM users WHERE id = ?", session["user_id"])

        if len(cash) != 1:
            return apology("Error occured", 400)

        if total_price > cash[0]["cash"]:
            return apology("Insufficient balance", 400)

        user_stock = db.execute("SELECT shares FROM user_stocks WHERE user_id = ? AND symbol = ?", session["user_id"], stock["symbol"])

        if len(user_stock) == 1:
            new_shares = user_stock[0]["shares"] +  shares_count
            new_total = new_shares * price
            db.execute("UPDATE user_stocks SET shares = ?, total = ? WHERE user_id = ? AND symbol = ?", new_shares, new_total, session["user_id"], stock["symbol"])
        else:
            db.execute("INSERT INTO user_stocks (user_id, symbol, price, shares, total) VALUES (?, ?, ?, ?, ?)", session["user_id"], stock["symbol"], price, shares_count, total_price)


        balance = cash[0]["cash"] - total_price
        db.execute("UPDATE users SET cash = ? WHERE id = ?", balance, session["user_id"])
        db.execute("INSERT INTO buy_stocks (user_id, symbol, price, quantity, total) VALUES (?, ?, ?, ?, ?)", session["user_id"], stock["symbol"], price, shares_count, total_price)

        transaction = datetime.now()
        db.execute("INSERT INTO history (user_id, symbol, shares, price, transacted) VALUES (?, ?, ?, ?, ?)", session["user_id"], stock["symbol"], shares_count, price, str(transaction))

        return redirect("/")
    else:
        cash = db.execute("SELECT cash FROM users WHERE id = ?", session["user_id"])
        user_cash = cash[0]["cash"]
        return render_template("buy.html", user_cash=usd(user_cash))



@app.route("/history")
@login_required
def history():
    trades = db.execute(
        "SELECT symbol, shares, price, transacted FROM history "
        "WHERE user_id = ? ORDER BY transacted DESC",
        session["user_id"]
    )

    deposits = db.execute(
        "SELECT bank_type, amount, transacted FROM deposits "
        "WHERE user_id = ? ORDER BY transacted DESC",
        session["user_id"]
    )

    return render_template("history.html", trades=trades, deposits=deposits)


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log user in"""

    # Forget any user_id
    session.clear()

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
        # Ensure username was submitted
        if not request.form.get("username"):
            return apology("must provide username", 403)

        # Ensure password was submitted
        elif not request.form.get("password"):
            return apology("must provide password", 403)

        # Query database for username
        rows = db.execute(
            "SELECT * FROM users WHERE username = ?", request.form.get("username")
        )

        # Ensure username exists and password is correct
        if len(rows) != 1 or not check_password_hash(
            rows[0]["hash"], request.form.get("password")
        ):
            return apology("invalid username and/or password", 403)

        # Remember which user has logged in
        session["user_id"] = rows[0]["id"]

        # Redirect user to home page
        return redirect("/")

    # User reached route via GET (as by clicking a link or via redirect)
    else:
        return render_template("login.html")


@app.route("/logout")
def logout():
    """Log user out"""

    # Forget any user_id
    session.clear()

    # Redirect user to login form
    return redirect("/")


@app.route("/quote", methods=["GET", "POST"])
@login_required
def quote():
    """Get stock quote."""
    if request.method == "POST":

        symbol = request.form.get("symbol")

        if not symbol:
            return apology("Must provide symbol", 400)

        stock = lookup(symbol)

        if stock is None:
            return apology("Invalid symbol", 400)

        return render_template("quoted.html", name=stock["name"], price=usd(stock["price"]), symbol=stock["symbol"])

    else:
        return render_template("quote.html")


@app.route("/stock-symbols")
@login_required
def stock_symbols():
    """Return matching stock symbols for the quote form autocomplete."""
    query = request.args.get("q", "").strip().casefold()
    if not query:
        return jsonify([])

    matches = []
    for stock in stocks:
        symbol = stock["symbol"]
        name = stock["name"]
        symbol_lower = symbol.casefold()
        name_lower = name.casefold()

        if symbol_lower.startswith(query):
            priority = 0
        elif name_lower.startswith(query):
            priority = 1
        elif query in symbol_lower:
            priority = 2
        elif query in name_lower:
            priority = 3
        else:
            continue

        matches.append((priority, stock["rank"], symbol, name))

    matches.sort()
    return jsonify([
        {"symbol": symbol, "name": name}
        for _, _, symbol, name in matches[:10]
    ])



@app.route("/register", methods=["GET", "POST"])
def register():
    """Register user"""
    if request.method == "POST":

        try:
            username = request.form.get("username")
            if not username:
                return apology("Must provide username", 400)

            password = request.form.get("password")
            if not password:
                return apology("Must provide password", 400)

            confirmation = request.form.get("confirmation")
            if not confirmation:
                return apology("Must provide confirmation", 400)

            hash_password = generate_password_hash(password, method='scrypt', salt_length=16)

            if not check_password_hash(hash_password, confirmation):
                return apology("Password mismatch", 400)

            db.execute("INSERT INTO users (username, hash) VALUES (?, ?)", username, hash_password)
            return redirect("/login")

        except ValueError:  # Checks the user's input in username has already been taken
            return apology("Username is already taken", 400)
    else:
        return render_template("register.html")

@app.route("/sell", methods=["GET", "POST"])
@login_required
def sell():
    """Sell shares of stock"""
    if request.method == "POST":

        symbol = request.form.get("symbol")
        shares = request.form.get("shares")

        if symbol == "None" or not symbol:
             return apology("Must provide symbol", 403)

        if not shares:
            return apology("Must provide shares", 403)

        try:
            shares_count = float(shares)

            if shares_count <= 0 or not shares_count.is_integer():
                return apology("Must provide a positive whole number", 400)

            shares_count = int(shares)

        except (ValueError, TypeError):
            return apology("Must provide a valid integer for shares", 400)

        stock = lookup(symbol)

        stock_quantity = db.execute("SELECT shares FROM user_stocks WHERE symbol = ? AND user_id = ?", stock["symbol"], session["user_id"])

        if len(stock_quantity) != 1:
            return apology("Error occured", 400)

        user_stock_shares = stock_quantity[0]["shares"]

        # Returns apology if the user's input on shares is higher than the shares he/she has
        if shares_count > user_stock_shares:
            invalid_shares = f"You only have {user_stock_shares} shares of {stock["symbol"]}"
            return apology(invalid_shares, 400)

        price = stock["price"]
        total_price = price * shares_count
        new_shares = user_stock_shares - shares_count

        db.execute("UPDATE user_stocks SET shares = ? WHERE user_id = ? AND symbol = ?", new_shares, session["user_id"], stock["symbol"])

        # Adding user's cash with what he/she has sold
        user = db.execute("SELECT cash FROM users WHERE id = ?", session["user_id"])
        cash = user[0]["cash"]
        balance = cash + total_price

        db.execute("UPDATE users SET cash = ? WHERE id = ?", balance, session["user_id"])
        db.execute("INSERT INTO sell_stocks (user_id, symbol, price, quantity, total) VALUES (?, ?, ?, ?, ?)", session["user_id"], stock["symbol"], price, shares_count, total_price)

        transaction = datetime.now()
        db.execute("INSERT INTO history (user_id, symbol, shares, price, transacted) VALUES (?, ?, ?, ?, ?)", session["user_id"], stock["symbol"], -abs(shares_count), price, str(transaction))

        return redirect("/")
    else:
        symbols = db.execute("SELECT symbol FROM user_stocks WHERE user_id = ? AND shares > 0", session["user_id"])
        return render_template("sell.html", symbols=symbols)

# Account number lengths per bank (digits only).
# Double-check these against each bank's official info. As far as I know,
# BDO is commonly 12 digits and BPI 10, so your mapping may be swapped.
BANK_ACCOUNT_LENGTHS = {"BDO": 12, "BPI": 10, "Metrobank": 13}


def is_valid_bank_account(bank_type, number):
    expected_len = BANK_ACCOUNT_LENGTHS.get(bank_type)
    return (
        expected_len is not None
        and number.isascii()
        and number.isdigit()
        and len(number) == expected_len
    )


@app.route("/deposit", methods=["GET", "POST"])
@login_required
def deposit():
    if request.method == "POST":
        try:
            # Strip spaces/dashes people often type, e.g. "1234-5678-90"
            bank_no = (request.form.get("bank_no") or "").replace(" ", "").replace("-", "")
            bank_type = request.form.get("bank_type")
            deposited_amount = request.form.get("cash_amount_added")

            if not bank_type or bank_type not in BANK_ACCOUNT_LENGTHS:
                return apology("Must provide bank type", 403)

            if not bank_no:
                return apology("Must provide a bank number", 403)

            if not is_valid_bank_account(bank_type, bank_no):
                return apology(
                    f"{bank_type} account numbers must be "
                    f"{BANK_ACCOUNT_LENGTHS[bank_type]} digits", 400
                )

            if not deposited_amount:
                return apology("Must provide amount to deposit", 403)

            amount = Decimal(deposited_amount)
            if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -2:
                return apology("Must provide a valid amount to deposit", 400)

            amount = float(amount)
            if not math.isfinite(amount):
                return apology("Must provide a valid amount to deposit", 400)

            db.execute("BEGIN")
            try:
                db.execute(
                    "UPDATE users SET cash = cash + ? WHERE id = ?",
                    amount, session["user_id"]
                )
                db.execute(
                    "INSERT INTO deposits (user_id, bank_type, amount, transacted) VALUES (?, ?, ?, ?)",
                    session["user_id"], bank_type, amount, datetime.now()
                )
                db.execute("COMMIT")
            except Exception:
                try:
                    db.execute("ROLLBACK")
                except Exception:
                    app.logger.exception("Could not roll back failed deposit transaction")
                raise

            return redirect("/")
        except InvalidOperation:
            return apology("Must provide a valid amount to deposit", 400)
        except Exception:
            app.logger.exception("Failed to process deposit")
            return apology("Could not process deposit", 500)
    else:
        return render_template("deposit.html", bank_types=list(BANK_ACCOUNT_LENGTHS))