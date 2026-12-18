from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
from datetime import datetime
from math import ceil

app = Flask(__name__)
app.secret_key = "change-this-secret-key"
DATABASE = "parking.db"

TOTAL_SLOTS = 20
HOURLY_RATE = 20  # Demo rate in rupees per started hour


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS vehicles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vehicle_number TEXT NOT NULL,
                vehicle_type TEXT NOT NULL,
                slot_number INTEGER NOT NULL,
                entry_time TEXT NOT NULL,
                exit_time TEXT,
                duration_hours INTEGER,
                fee REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'Parked'
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_vehicle_status
            ON vehicles(status)
        """)


@app.template_filter("currency")
def currency(value):
    return f"₹{float(value or 0):.2f}"


@app.route("/")
def dashboard():
    with get_db() as conn:
        parked_count = conn.execute(
            "SELECT COUNT(*) FROM vehicles WHERE status='Parked'"
        ).fetchone()[0]
        revenue = conn.execute(
            "SELECT COALESCE(SUM(fee), 0) FROM vehicles WHERE status='Exited'"
        ).fetchone()[0]
        active_vehicles = conn.execute("""
            SELECT * FROM vehicles
            WHERE status='Parked'
            ORDER BY entry_time ASC
        """).fetchall()
        recent = conn.execute("""
            SELECT * FROM vehicles
            ORDER BY id DESC LIMIT 6
        """).fetchall()

    slots = []
    occupied_slots = {row["slot_number"] for row in active_vehicles}
    for number in range(1, TOTAL_SLOTS + 1):
        slots.append({"number": number, "occupied": number in occupied_slots})

    return render_template(
        "dashboard.html",
        total_slots=TOTAL_SLOTS,
        parked_count=parked_count,
        available_count=TOTAL_SLOTS - parked_count,
        revenue=revenue,
        active_vehicles=active_vehicles,
        recent=recent,
        slots=slots,
    )


@app.route("/entry", methods=["POST"])
def vehicle_entry():
    number = request.form.get("vehicle_number", "").strip().upper()
    vehicle_type = request.form.get("vehicle_type", "").strip()

    if not number:
        flash("Please enter a vehicle number.", "error")
        return redirect(url_for("dashboard"))

    if vehicle_type not in {"Car", "Bike", "Van"}:
        flash("Please select a valid vehicle type.", "error")
        return redirect(url_for("dashboard"))

    with get_db() as conn:
        duplicate = conn.execute("""
            SELECT id FROM vehicles
            WHERE vehicle_number=? AND status='Parked'
        """, (number,)).fetchone()

        if duplicate:
            flash("This vehicle is already parked.", "error")
            return redirect(url_for("dashboard"))

        occupied = {
            row["slot_number"] for row in conn.execute(
                "SELECT slot_number FROM vehicles WHERE status='Parked'"
            ).fetchall()
        }
        free_slot = next(
            (slot for slot in range(1, TOTAL_SLOTS + 1) if slot not in occupied),
            None
        )

        if free_slot is None:
            flash("Parking is full. No slots are available.", "error")
            return redirect(url_for("dashboard"))

        conn.execute("""
            INSERT INTO vehicles
            (vehicle_number, vehicle_type, slot_number, entry_time)
            VALUES (?, ?, ?, ?)
        """, (
            number,
            vehicle_type,
            free_slot,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ))

    flash(f"Vehicle added successfully. Assigned slot: {free_slot}.", "success")
    return redirect(url_for("dashboard"))


@app.route("/exit/<int:vehicle_id>", methods=["POST"])
def vehicle_exit(vehicle_id):
    with get_db() as conn:
        vehicle = conn.execute("""
            SELECT * FROM vehicles
            WHERE id=? AND status='Parked'
        """, (vehicle_id,)).fetchone()

        if vehicle is None:
            flash("Active parking record was not found.", "error")
            return redirect(url_for("dashboard"))

        entry_time = datetime.strptime(vehicle["entry_time"], "%Y-%m-%d %H:%M:%S")
        exit_time = datetime.now()
        elapsed_seconds = max(0, (exit_time - entry_time).total_seconds())
        duration_hours = max(1, ceil(elapsed_seconds / 3600))
        fee = duration_hours * HOURLY_RATE

        conn.execute("""
            UPDATE vehicles
            SET exit_time=?, duration_hours=?, fee=?, status='Exited'
            WHERE id=?
        """, (
            exit_time.strftime("%Y-%m-%d %H:%M:%S"),
            duration_hours,
            fee,
            vehicle_id
        ))

    flash(
        f"Vehicle checked out. Duration: {duration_hours} hour(s). Fee: ₹{fee:.2f}.",
        "success"
    )
    return redirect(url_for("history"))


@app.route("/history")
def history():
    search = request.args.get("q", "").strip()
    with get_db() as conn:
        if search:
            records = conn.execute("""
                SELECT * FROM vehicles
                WHERE vehicle_number LIKE ?
                ORDER BY id DESC
            """, (f"%{search}%",)).fetchall()
        else:
            records = conn.execute(
                "SELECT * FROM vehicles ORDER BY id DESC"
            ).fetchall()

    return render_template("history.html", records=records, search=search)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
