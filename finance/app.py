import os

from cs50 import SQL
from flask import Flask, flash, redirect, render_template, request, session
from flask_session import Session
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import apology, login_required, lookup, usd

# Configure application
app = Flask(__name__)

# Custom filter
app.jinja_env.filters["usd"] = usd

# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

# Configure CS50 Library to use SQLite database
db = SQL("sqlite:///finance.db")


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
    user_id = session["user_id"]
    user = db.execute("SELECT cash FROM users WHERE id = ?", user_id)[0]
    cash = user["cash"]
    rows = db.execute("""
        SELECT symbol, SUM(shares) AS total_shares
        FROM transactions
        WHERE user_id = ?
        GROUP BY symbol
        HAVING total_shares > 0
    """, user_id)
    stocks = []
    total_value = cash

    for row in rows:
        symbol = row["symbol"]
        shares = row["total_shares"]

        quote = lookup(symbol)
        if quote:
            name = quote["name"]
            price = quote["price"]
            total = price * shares
            total_value += total

            stocks.append({
                "symbol": symbol,
                "name": name,
                "shares": shares,
                "price": price,
                "total": total
            })

    return render_template("index.html", stocks=stocks, cash=cash, total=total_value)


@app.route("/buy", methods=["GET", "POST"])
@login_required
def buy():
    """Buy shares of stock"""
    if request.method == "POST":
        symbol = request.form.get("symbol").upper()
        shares = request.form.get("shares")
        if not symbol:
            return apology("must provide stock symbol", 400)

        stock = lookup(symbol)
        if not stock:
            return apology("invalid stock symbol", 400)

        try:
            shares = int(shares)
            if shares <= 0:
                raise ValueError
        except:
            return apology("shares must be a positive integer", 400)

        user_id = session["user_id"]
        user_cash = db.execute("SELECT cash FROM users WHERE id = ?", user_id)[0]["cash"]
        price = stock["price"]
        total_cost = price * shares

        if total_cost > user_cash:
            return apology("can't afford", 400)
        db.execute("UPDATE users SET cash = cash - ? WHERE id = ?", total_cost, user_id)
        db.execute(
            "INSERT INTO transactions (user_id, symbol, shares, price) VALUES (?, ?, ?, ?)",
            user_id, symbol, shares, price
        )
        flash(f"Bought {shares} shares of {symbol} at {usd(price)} each!")
        return redirect("/")

    else:
        return render_template("buy.html")


@app.route("/history")
@login_required
def history():
    """Show history of transactions"""
    user_id = session["user_id"]

    user = db.execute("SELECT cash FROM users WHERE id = ?", user_id)[0]
    cash = user["cash"]

    transactions = db.execute("""
        SELECT symbol, shares, price, timestamp
        FROM transactions
        WHERE user_id = ?
        ORDER BY timestamp DESC
    """, user_id)

    transaction_history = []

    for transaction in transactions:
        transaction_history.append({
            "symbol": transaction["symbol"],
            "shares": transaction["shares"],
            "price": transaction["price"],
            "timestamp": transaction["timestamp"]
        })

    return render_template("history.html", transactions=transaction_history, cash=cash)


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
        symbol = request.form.get("symbol").upper()

        if not symbol:
            return apology("must provide stock symbol", 400)

        quote = lookup(symbol)
        if not quote:
            return apology("invalid stock symbol", 400)

        return render_template("quote.html", quote=quote)

    else:
        return render_template("quote.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    """Register user"""
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        confirmation = request.form.get("confirmation")

        if not username:
            return apology("must provide username", 400)
        if not password:
            return apology("must provide password", 400)
        if not confirmation:
            return apology("must confirm password", 400)

        if password != confirmation:
            return apology("passwords do not match", 400)

        hash = generate_password_hash(password)

        try:
            new_user = db.execute(
                "INSERT INTO users (username, hash) VALUES (?, ?)", username, hash)
        except:
            return apology("username already taken", 400)

        session["user_id"] = new_user

        return redirect("/")
    else:
        return render_template("register.html")


@app.route("/sell", methods=["GET", "POST"])
@login_required
def sell():
    """Sell shares of stock"""
    user_id = session["user_id"]

    if request.method == "POST":
        symbol = request.form.get("symbol").upper()  # Get the stock symbol from the form
        shares_to_sell = request.form.get("shares")  # Get the number of shares to sell

        # Validate the stock symbol
        if not symbol:
            return apology("must provide stock symbol", 400)

        # Validate the shares input
        try:
            shares_to_sell = int(shares_to_sell)
            if shares_to_sell <= 0:
                raise ValueError
        except:
            return apology("shares must be a positive integer", 400)

        # Check if the user has enough shares to sell
        rows = db.execute("""
            SELECT SUM(shares) AS total_shares
            FROM transactions
            WHERE user_id = ? AND symbol = ?
            GROUP BY symbol
        """, user_id, symbol)

        if len(rows) == 0 or rows[0]["total_shares"] < shares_to_sell:
            return apology("not enough shares to sell", 400)

        # Lookup the current price of the stock
        quote = lookup(symbol)
        if not quote:
            return apology("invalid stock symbol", 400)

        price = quote["price"]  # Get the current price of the stock
        total_sale = price * shares_to_sell  # Calculate the total sale amount

        # Update the user's cash balance
        db.execute("UPDATE users SET cash = cash + ? WHERE id = ?", total_sale, user_id)

        # Record the transaction in the database
        db.execute(
            "INSERT INTO transactions (user_id, symbol, shares, price) VALUES (?, ?, ?, ?)",
            user_id, symbol, -shares_to_sell, price
        )

        # Flash a success message
        flash(f"Sold {shares_to_sell} shares of {symbol} at {usd(price)} each!")
        return redirect("/")

    else:
        # GET request: retrieve the stocks the user owns
        rows = db.execute("""
            SELECT symbol, SUM(shares) AS total_shares
            FROM transactions
            WHERE user_id = ?
            GROUP BY symbol
            HAVING total_shares > 0
        """, user_id)

        return render_template("sell.html", stocks=rows)
