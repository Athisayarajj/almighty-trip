import sqlite3, os, json
from datetime import datetime
from functools import wraps
from flask import (Flask, render_template, request, redirect,
                   url_for, session, flash, jsonify, g)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "almighty-trip-planner-secret-2025"
DB_PATH = os.path.join(os.path.dirname(__file__), "almighty.db")

# ──────────────────────────────────────────────────────────────
#  DATABASE
# ──────────────────────────────────────────────────────────────
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop("db", None)
    if db: db.close()

def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'client',
        phone TEXT DEFAULT '',
        joined TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS trips (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        destination TEXT NOT NULL,
        duration TEXT NOT NULL,
        description TEXT DEFAULT '',
        price REAL NOT NULL,
        seats INTEGER NOT NULL,
        booked_seats INTEGER NOT NULL DEFAULT 0,
        category TEXT NOT NULL DEFAULT 'Beach',
        status TEXT NOT NULL DEFAULT 'active',
        start_date TEXT NOT NULL,
        image TEXT NOT NULL DEFAULT '🌍',
        created TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL,
        trip_id INTEGER NOT NULL,
        passengers INTEGER NOT NULL DEFAULT 1,
        amount REAL NOT NULL,
        status TEXT NOT NULL DEFAULT 'confirmed',
        booked_on TEXT NOT NULL,
        FOREIGN KEY(client_id) REFERENCES users(id),
        FOREIGN KEY(trip_id) REFERENCES trips(id)
    );
    CREATE TABLE IF NOT EXISTS inquiries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        phone TEXT DEFAULT '',
        message TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'new',
        submitted TEXT NOT NULL
    );
    """)

    # Seed admin (only me)
    existing = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()
    if not existing:
        db.execute(
            "INSERT INTO users (name,email,password,role,joined) VALUES (?,?,?,?,?)",
            ("Admin", "admin@almightytrip.com",
             generate_password_hash("Admin@2025"), "admin",
             datetime.now().strftime("%Y-%m-%d"))
        )

    # Seed sample trips
    if not db.execute("SELECT id FROM trips LIMIT 1").fetchone():
        sample_trips = [
            ("Bali Bliss","Bali, Indonesia","7 days","Lush jungles, temples and stunning beaches",45000,8,2,"Beach","active","2025-08-10","🌴"),
            ("Kerala Backwaters","Kerala, India","5 days","Serene houseboat rides through palm-lined canals",18000,10,3,"Nature","active","2025-09-15","🛶"),
            ("Rajasthan Royal","Rajasthan, India","6 days","Forts, palaces and colourful desert culture",22000,12,1,"Culture","active","2025-10-01","🏰"),
            ("Manali Mountains","Manali, India","4 days","Snow peaks, adventure sports and crisp mountain air",12000,6,4,"Adventure","active","2025-07-20","🏔️"),
            ("Goa Beach Party","Goa, India","3 days","Sun, sand, seafood and vibrant nightlife",9500,15,0,"Beach","draft","2025-12-25","🎉"),
            ("Coorg Coffee Trail","Coorg, India","3 days","Misty hills, coffee estates and waterfalls",11000,8,0,"Nature","active","2025-11-05","☕"),
        ]
        now = datetime.now().strftime("%Y-%m-%d")
        db.executemany(
            "INSERT INTO trips(title,destination,duration,description,price,seats,booked_seats,category,status,start_date,image,created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(*t, now) for t in sample_trips]
        )

    # Seed sample clients
    if db.execute("SELECT COUNT(*) FROM users WHERE role='client'").fetchone()[0] == 0:
        clients = [
            ("Priya Sharma","priya@example.com","Priya@123","client","9876543210"),
            ("Rahul Mehta","rahul@example.com","Rahul@123","client","9123456780"),
            ("Sara Ali","sara@example.com","Sara@123","client","9000111222"),
        ]
        now = datetime.now().strftime("%Y-%m-%d")
        for name,email,pw,role,phone in clients:
            db.execute(
                "INSERT INTO users(name,email,password,role,phone,joined) VALUES (?,?,?,?,?,?)",
                (name,email,generate_password_hash(pw),role,phone,now)
            )
        # seed a booking
        db.execute(
            "INSERT INTO bookings(client_id,trip_id,passengers,amount,status,booked_on) VALUES (2,1,2,90000,'confirmed',?)",
            (datetime.now().strftime("%Y-%m-%d"),)
        )
        db.execute(
            "INSERT INTO bookings(client_id,trip_id,passengers,amount,status,booked_on) VALUES (3,4,1,12000,'pending',?)",
            (datetime.now().strftime("%Y-%m-%d"),)
        )

    # seed inquiries
    if not db.execute("SELECT id FROM inquiries LIMIT 1").fetchone():
        now = datetime.now().strftime("%Y-%m-%d")
        db.execute("INSERT INTO inquiries(name,email,phone,message,status,submitted) VALUES (?,?,?,?,?,?)",
                   ("Ananya K","ananya@gmail.com","9888777666","Honeymoon package to Maldives for 2 people in October","new",now))

    db.commit()
    db.close()

# ──────────────────────────────────────────────────────────────
#  AUTH HELPERS
# ──────────────────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Admin access only.", "danger")
            return redirect(url_for("index"))
        return f(*args, **kwargs)
    return decorated

def current_user():
    if "user_id" not in session:
        return None
    db = get_db()
    return db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()

# ──────────────────────────────────────────────────────────────
#  PUBLIC ROUTES
# ──────────────────────────────────────────────────────────────
@app.route("/")
def index():
    db = get_db()
    featured = db.execute(
        "SELECT * FROM trips WHERE status='active' ORDER BY created DESC LIMIT 3"
    ).fetchall()
    return render_template("index.html", featured=featured, user=current_user())

@app.route("/trips")
def trips():
    db = get_db()
    cat = request.args.get("cat", "All")
    if cat == "All":
        rows = db.execute("SELECT * FROM trips WHERE status='active' ORDER BY start_date").fetchall()
    else:
        rows = db.execute("SELECT * FROM trips WHERE status='active' AND category=? ORDER BY start_date", (cat,)).fetchall()
    return render_template("trips.html", trips=rows, active_cat=cat, user=current_user())

@app.route("/inquiry", methods=["POST"])
def inquiry():
    name = request.form.get("name","").strip()
    email = request.form.get("email","").strip()
    phone = request.form.get("phone","").strip()
    message = request.form.get("message","").strip()
    if name and email and message:
        db = get_db()
        db.execute(
            "INSERT INTO inquiries(name,email,phone,message,status,submitted) VALUES (?,?,?,?,?,?)",
            (name, email, phone, message, "new", datetime.now().strftime("%Y-%m-%d"))
        )
        db.commit()
        flash("✅ Your inquiry has been sent! We'll contact you within 24 hours.", "success")
    else:
        flash("Please fill in all required fields.", "danger")
    return redirect(url_for("index") + "#contact")

# ──────────────────────────────────────────────────────────────
#  AUTH ROUTES
# ──────────────────────────────────────────────────────────────
@app.route("/login", methods=["GET","POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("admin_dashboard" if session.get("role")=="admin" else "client_dashboard"))
    portal = request.args.get("portal", "client")  # "admin" | "client"
    if request.method == "POST":
        email    = request.form.get("email","").strip()
        password = request.form.get("password","")
        portal   = request.form.get("portal","client")
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password"], password):
            if portal == "admin" and user["role"] != "admin":
                flash("This account does not have admin access.", "danger")
                return render_template("login.html", portal=portal)
            if portal == "client" and user["role"] == "admin":
                flash("Please use the Admin Portal to sign in.", "danger")
                return render_template("login.html", portal=portal)
            session["user_id"] = user["id"]
            session["role"]    = user["role"]
            session["name"]    = user["name"]
            flash(f"Welcome back, {user['name']}! 👋", "success")
            return redirect(url_for("admin_dashboard" if user["role"]=="admin" else "client_dashboard"))
        else:
            flash("Invalid email or password.", "danger")
    return render_template("login.html", portal=portal)

@app.route("/register", methods=["GET","POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("client_dashboard"))
    if request.method == "POST":
        name     = request.form.get("name","").strip()
        email    = request.form.get("email","").strip()
        password = request.form.get("password","")
        phone    = request.form.get("phone","").strip()
        if not name or not email or not password:
            flash("All fields are required.", "danger")
            return render_template("register.html")
        db = get_db()
        if db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone():
            flash("Email already registered. Please log in.", "warning")
            return redirect(url_for("login", portal="client"))
        db.execute(
            "INSERT INTO users(name,email,password,role,phone,joined) VALUES (?,?,?,?,?,?)",
            (name, email, generate_password_hash(password), "client", phone,
             datetime.now().strftime("%Y-%m-%d"))
        )
        db.commit()
        user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        session["user_id"] = user["id"]
        session["role"]    = "client"
        session["name"]    = user["name"]
        flash(f"Welcome to Almighty Trip Planner, {name}! 🎉", "success")
        return redirect(url_for("client_dashboard"))
    return render_template("register.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You've been logged out.", "info")
    return redirect(url_for("index"))

# ──────────────────────────────────────────────────────────────
#  ADMIN ROUTES
# ──────────────────────────────────────────────────────────────
@app.route("/admin")
@login_required
@admin_required
def admin_dashboard():
    db = get_db()
    clients      = db.execute("SELECT * FROM users WHERE role='client' ORDER BY joined DESC").fetchall()
    trips        = db.execute("SELECT * FROM trips ORDER BY created DESC").fetchall()
    bookings     = db.execute("""
        SELECT b.*, u.name as client_name, t.title as trip_title
        FROM bookings b
        JOIN users u ON u.id=b.client_id
        JOIN trips t ON t.id=b.trip_id
        ORDER BY b.booked_on DESC LIMIT 10
    """).fetchall()
    inquiries    = db.execute("SELECT * FROM inquiries ORDER BY submitted DESC LIMIT 5").fetchall()
    total_rev    = db.execute("SELECT SUM(amount) FROM bookings WHERE status='confirmed'").fetchone()[0] or 0
    new_inq      = db.execute("SELECT COUNT(*) FROM inquiries WHERE status='new'").fetchone()[0]
    active_trips = db.execute("SELECT COUNT(*) FROM trips WHERE status='active'").fetchone()[0]
    return render_template("admin/dashboard.html",
        clients=clients, trips=trips, bookings=bookings,
        inquiries=inquiries, total_rev=total_rev,
        new_inq=new_inq, active_trips=active_trips,
        user=current_user()
    )

# ── Admin: Trips ──
@app.route("/admin/trips")
@login_required
@admin_required
def admin_trips():
    db = get_db()
    q      = request.args.get("q","")
    status = request.args.get("status","all")
    sql = "SELECT * FROM trips WHERE 1=1"
    params = []
    if q:
        sql += " AND (title LIKE ? OR destination LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if status != "all":
        sql += " AND status=?"
        params.append(status)
    sql += " ORDER BY created DESC"
    trips = db.execute(sql, params).fetchall()
    return render_template("admin/trips.html", trips=trips, q=q, status=status, user=current_user())

@app.route("/admin/trips/add", methods=["GET","POST"])
@login_required
@admin_required
def admin_trip_add():
    if request.method == "POST":
        db = get_db()
        db.execute("""INSERT INTO trips(title,destination,duration,description,price,seats,
                       booked_seats,category,status,start_date,image,created)
                      VALUES (?,?,?,?,?,?,0,?,?,?,?,?)""",
            (request.form["title"], request.form["destination"],
             request.form["duration"], request.form.get("description",""),
             float(request.form["price"]), int(request.form["seats"]),
             request.form["category"], request.form["status"],
             request.form["start_date"], request.form.get("image","🌍"),
             datetime.now().strftime("%Y-%m-%d"))
        )
        db.commit()
        flash("✅ Trip added successfully!", "success")
        return redirect(url_for("admin_trips"))
    return render_template("admin/trip_form.html", trip=None, user=current_user())

@app.route("/admin/trips/<int:tid>/edit", methods=["GET","POST"])
@login_required
@admin_required
def admin_trip_edit(tid):
    db = get_db()
    trip = db.execute("SELECT * FROM trips WHERE id=?", (tid,)).fetchone()
    if not trip:
        flash("Trip not found.", "danger")
        return redirect(url_for("admin_trips"))
    if request.method == "POST":
        db.execute("""UPDATE trips SET title=?,destination=?,duration=?,description=?,
                       price=?,seats=?,category=?,status=?,start_date=?,image=?
                      WHERE id=?""",
            (request.form["title"], request.form["destination"],
             request.form["duration"], request.form.get("description",""),
             float(request.form["price"]), int(request.form["seats"]),
             request.form["category"], request.form["status"],
             request.form["start_date"], request.form.get("image","🌍"), tid)
        )
        db.commit()
        flash("✅ Trip updated successfully!", "success")
        return redirect(url_for("admin_trips"))
    return render_template("admin/trip_form.html", trip=trip, user=current_user())

@app.route("/admin/trips/<int:tid>/delete", methods=["POST"])
@login_required
@admin_required
def admin_trip_delete(tid):
    db = get_db()
    db.execute("DELETE FROM bookings WHERE trip_id=?", (tid,))
    db.execute("DELETE FROM trips WHERE id=?", (tid,))
    db.commit()
    flash("Trip deleted.", "warning")
    return redirect(url_for("admin_trips"))

@app.route("/admin/trips/<int:tid>/toggle", methods=["POST"])
@login_required
@admin_required
def admin_trip_toggle(tid):
    db = get_db()
    trip = db.execute("SELECT status FROM trips WHERE id=?", (tid,)).fetchone()
    if trip:
        new_status = "draft" if trip["status"] == "active" else "active"
        db.execute("UPDATE trips SET status=? WHERE id=?", (new_status, tid))
        db.commit()
    return redirect(url_for("admin_trips"))

# ── Admin: Clients ──
@app.route("/admin/clients")
@login_required
@admin_required
def admin_clients():
    db = get_db()
    clients = db.execute("""
        SELECT u.*,
               COUNT(b.id) as booking_count,
               COALESCE(SUM(CASE WHEN b.status='confirmed' THEN b.amount ELSE 0 END),0) as total_spent
        FROM users u
        LEFT JOIN bookings b ON b.client_id=u.id
        WHERE u.role='client'
        GROUP BY u.id
        ORDER BY u.joined DESC
    """).fetchall()
    return render_template("admin/clients.html", clients=clients, user=current_user())

@app.route("/admin/clients/<int:cid>")
@login_required
@admin_required
def admin_client_detail(cid):
    db = get_db()
    client = db.execute("SELECT * FROM users WHERE id=? AND role='client'", (cid,)).fetchone()
    if not client:
        flash("Client not found.", "danger")
        return redirect(url_for("admin_clients"))
    bookings = db.execute("""
        SELECT b.*, t.title as trip_title, t.destination, t.image
        FROM bookings b JOIN trips t ON t.id=b.trip_id
        WHERE b.client_id=?  ORDER BY b.booked_on DESC
    """, (cid,)).fetchall()
    return render_template("admin/client_detail.html", client=client, bookings=bookings, user=current_user())

@app.route("/admin/clients/<int:cid>/delete", methods=["POST"])
@login_required
@admin_required
def admin_client_delete(cid):
    db = get_db()
    db.execute("DELETE FROM bookings WHERE client_id=?", (cid,))
    db.execute("DELETE FROM users WHERE id=? AND role='client'", (cid,))
    db.commit()
    flash("Client removed.", "warning")
    return redirect(url_for("admin_clients"))

# ── Admin: Bookings ──
@app.route("/admin/bookings")
@login_required
@admin_required
def admin_bookings():
    db = get_db()
    bookings = db.execute("""
        SELECT b.*, u.name as client_name, u.email as client_email,
               t.title as trip_title, t.destination, t.image
        FROM bookings b
        JOIN users u ON u.id=b.client_id
        JOIN trips t ON t.id=b.trip_id
        ORDER BY b.booked_on DESC
    """).fetchall()
    return render_template("admin/bookings.html", bookings=bookings, user=current_user())

@app.route("/admin/bookings/<int:bid>/status", methods=["POST"])
@login_required
@admin_required
def admin_booking_status(bid):
    new_status = request.form.get("status","confirmed")
    db = get_db()
    db.execute("UPDATE bookings SET status=? WHERE id=?", (new_status, bid))
    db.commit()
    flash("Booking status updated.", "success")
    return redirect(url_for("admin_bookings"))

# ── Admin: Inquiries ──
@app.route("/admin/inquiries")
@login_required
@admin_required
def admin_inquiries():
    db = get_db()
    inquiries = db.execute("SELECT * FROM inquiries ORDER BY submitted DESC").fetchall()
    return render_template("admin/inquiries.html", inquiries=inquiries, user=current_user())

@app.route("/admin/inquiries/<int:iid>/respond", methods=["POST"])
@login_required
@admin_required
def admin_inquiry_respond(iid):
    db = get_db()
    db.execute("UPDATE inquiries SET status='responded' WHERE id=?", (iid,))
    db.commit()
    flash("Inquiry marked as responded.", "success")
    return redirect(url_for("admin_inquiries"))

@app.route("/admin/inquiries/<int:iid>/delete", methods=["POST"])
@login_required
@admin_required
def admin_inquiry_delete(iid):
    db = get_db()
    db.execute("DELETE FROM inquiries WHERE id=?", (iid,))
    db.commit()
    flash("Inquiry deleted.", "warning")
    return redirect(url_for("admin_inquiries"))

# ──────────────────────────────────────────────────────────────
#  CLIENT ROUTES
# ──────────────────────────────────────────────────────────────
@app.route("/client")
@login_required
def client_dashboard():
    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    db    = get_db()
    uid   = session["user_id"]
    bookings = db.execute("""
        SELECT b.*, t.title as trip_title, t.destination,
               t.image, t.start_date, t.duration
        FROM bookings b JOIN trips t ON t.id=b.trip_id
        WHERE b.client_id=? ORDER BY b.booked_on DESC
    """, (uid,)).fetchall()
    total_spent = sum(b["amount"] for b in bookings if b["status"]=="confirmed")
    return render_template("client/dashboard.html",
        bookings=bookings, total_spent=total_spent, user=current_user())

@app.route("/client/explore")
@login_required
def client_explore():
    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    db   = get_db()
    uid  = session["user_id"]
    cat  = request.args.get("cat","All")
    if cat == "All":
        all_trips = db.execute("SELECT * FROM trips WHERE status='active' ORDER BY start_date").fetchall()
    else:
        all_trips = db.execute("SELECT * FROM trips WHERE status='active' AND category=? ORDER BY start_date", (cat,)).fetchall()
    booked_ids = {b["trip_id"] for b in db.execute("SELECT trip_id FROM bookings WHERE client_id=?", (uid,)).fetchall()}
    return render_template("client/explore.html",
        trips=all_trips, booked_ids=booked_ids, active_cat=cat, user=current_user())

@app.route("/client/book/<int:tid>", methods=["GET","POST"])
@login_required
def client_book(tid):
    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    db  = get_db()
    uid = session["user_id"]
    trip = db.execute("SELECT * FROM trips WHERE id=? AND status='active'", (tid,)).fetchone()
    if not trip:
        flash("Trip not available.", "danger")
        return redirect(url_for("client_explore"))
    already = db.execute("SELECT id FROM bookings WHERE client_id=? AND trip_id=?", (uid, tid)).fetchone()
    if already:
        flash("You've already booked this trip.", "warning")
        return redirect(url_for("client_explore"))
    if request.method == "POST":
        passengers = int(request.form.get("passengers", 1))
        avail = trip["seats"] - trip["booked_seats"]
        if passengers > avail:
            flash(f"Only {avail} seat(s) available.", "danger")
            return render_template("client/book.html", trip=trip, user=current_user())
        amount = trip["price"] * passengers
        db.execute(
            "INSERT INTO bookings(client_id,trip_id,passengers,amount,status,booked_on) VALUES (?,?,?,?,?,?)",
            (uid, tid, passengers, amount, "confirmed", datetime.now().strftime("%Y-%m-%d"))
        )
        db.execute("UPDATE trips SET booked_seats=booked_seats+? WHERE id=?", (passengers, tid))
        db.commit()
        flash(f"🎉 Booking confirmed! {passengers} seat(s) for {trip['title']}.", "success")
        return redirect(url_for("client_dashboard"))
    return render_template("client/book.html", trip=trip, user=current_user())

@app.route("/client/bookings")
@login_required
def client_bookings():
    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    db  = get_db()
    uid = session["user_id"]
    bookings = db.execute("""
        SELECT b.*, t.title as trip_title, t.destination,
               t.image, t.start_date, t.duration, t.category
        FROM bookings b JOIN trips t ON t.id=b.trip_id
        WHERE b.client_id=? ORDER BY b.booked_on DESC
    """, (uid,)).fetchall()
    return render_template("client/bookings.html", bookings=bookings, user=current_user())

@app.route("/client/profile", methods=["GET","POST"])
@login_required
def client_profile():
    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    db  = get_db()
    uid = session["user_id"]
    if request.method == "POST":
        name  = request.form.get("name","").strip()
        phone = request.form.get("phone","").strip()
        new_pw = request.form.get("new_password","")
        if name:
            if new_pw:
                db.execute("UPDATE users SET name=?,phone=?,password=? WHERE id=?",
                           (name, phone, generate_password_hash(new_pw), uid))
            else:
                db.execute("UPDATE users SET name=?,phone=? WHERE id=?", (name, phone, uid))
            db.commit()
            session["name"] = name
            flash("Profile updated!", "success")
    return render_template("client/profile.html", user=current_user())

# ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5050)
