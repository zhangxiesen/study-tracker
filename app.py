import sqlite3
import os
import socket
from datetime import date, datetime, timedelta
from flask import Flask, request, jsonify, render_template

app = Flask(__name__)
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "study.db")

# Use Beijing time (UTC+8) for all date calculations
TZ_OFFSET = timedelta(hours=8)


def today_str():
    return (datetime.utcnow() + TZ_OFFSET).strftime("%Y-%m-%d")


def get_local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            avatar_color TEXT NOT NULL DEFAULT '#4F46E5',
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            task_date TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            completed_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS check_ins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            check_date TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE,
            UNIQUE(member_id, check_date)
        );
    """)
    conn.commit()
    conn.close()


# ---------- Members ----------

@app.route("/api/members", methods=["GET"])
def list_members():
    db = get_db()
    members = db.execute(
        "SELECT * FROM members ORDER BY created_at ASC"
    ).fetchall()
    db.close()
    return jsonify([dict(m) for m in members])


@app.route("/api/members", methods=["POST"])
def add_member():
    data = request.get_json()
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "名称不能为空"}), 400
    color = data.get("avatar_color") or "#4F46E5"
    db = get_db()
    cur = db.execute(
        "INSERT INTO members (name, avatar_color) VALUES (?, ?)",
        (name, color)
    )
    db.commit()
    member = db.execute("SELECT * FROM members WHERE id = ?", (cur.lastrowid,)).fetchone()
    db.close()
    return jsonify(dict(member)), 201


@app.route("/api/members/<int:member_id>", methods=["DELETE"])
def delete_member(member_id):
    db = get_db()
    db.execute("DELETE FROM members WHERE id = ?", (member_id,))
    db.commit()
    db.close()
    return jsonify({"ok": True})


# ---------- Tasks ----------

@app.route("/api/tasks", methods=["GET"])
def list_tasks():
    task_date = request.args.get("date", today_str())
    db = get_db()
    tasks = db.execute(
        """SELECT t.*, m.name as member_name, m.avatar_color
           FROM tasks t JOIN members m ON t.member_id = m.id
           WHERE t.task_date = ?
           ORDER BY m.created_at, t.created_at""",
        (task_date,)
    ).fetchall()
    db.close()
    return jsonify([dict(t) for t in tasks])


@app.route("/api/tasks", methods=["POST"])
def create_task():
    data = request.get_json()
    member_id = data.get("member_id")
    title = (data.get("title") or "").strip()
    task_date = data.get("date", today_str())
    if not member_id or not title:
        return jsonify({"error": "成员和任务内容不能为空"}), 400
    db = get_db()
    cur = db.execute(
        "INSERT INTO tasks (member_id, title, task_date) VALUES (?, ?, ?)",
        (member_id, title, task_date)
    )
    db.commit()
    task = db.execute(
        """SELECT t.*, m.name as member_name, m.avatar_color
           FROM tasks t JOIN members m ON t.member_id = m.id
           WHERE t.id = ?""",
        (cur.lastrowid,)
    ).fetchone()
    db.close()
    return jsonify(dict(task)), 201


@app.route("/api/tasks/<int:task_id>", methods=["PATCH"])
def toggle_task(task_id):
    db = get_db()
    task = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not task:
        db.close()
        return jsonify({"error": "任务不存在"}), 404

    new_status = 1 if task["completed"] == 0 else 0
    completed_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if new_status else None
    db.execute(
        "UPDATE tasks SET completed = ?, completed_at = ? WHERE id = ?",
        (new_status, completed_at, task_id)
    )

    # Auto check-in when any task is completed on a given day
    if new_status:
        db.execute(
            "INSERT OR IGNORE INTO check_ins (member_id, check_date) VALUES (?, ?)",
            (task["member_id"], task["task_date"])
        )

    db.commit()
    task = db.execute(
        """SELECT t.*, m.name as member_name, m.avatar_color
           FROM tasks t JOIN members m ON t.member_id = m.id
           WHERE t.id = ?""",
        (task_id,)
    ).fetchone()
    db.close()
    return jsonify(dict(task))


@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    db = get_db()
    db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    db.commit()
    db.close()
    return jsonify({"ok": True})


# ---------- Check-ins ----------

@app.route("/api/checkins", methods=["POST"])
def manual_checkin():
    data = request.get_json()
    member_id = data.get("member_id")
    check_date = data.get("date", today_str())
    if not member_id:
        return jsonify({"error": "成员不能为空"}), 400
    db = get_db()
    db.execute(
        "INSERT OR IGNORE INTO check_ins (member_id, check_date) VALUES (?, ?)",
        (member_id, check_date)
    )
    db.commit()
    db.close()
    return jsonify({"ok": True}), 201


@app.route("/api/checkins", methods=["DELETE"])
def remove_checkin():
    data = request.get_json()
    member_id = data.get("member_id")
    check_date = data.get("date", today_str())
    db = get_db()
    db.execute(
        "DELETE FROM check_ins WHERE member_id = ? AND check_date = ?",
        (member_id, check_date)
    )
    db.commit()
    db.close()
    return jsonify({"ok": True})


# ---------- Stats ----------

@app.route("/api/stats", methods=["GET"])
def get_stats():
    today = today_str()
    db = get_db()

    members = db.execute("SELECT * FROM members ORDER BY created_at").fetchall()

    today_checkins = db.execute(
        "SELECT member_id FROM check_ins WHERE check_date = ?", (today,)
    ).fetchall()
    today_set = {r["member_id"] for r in today_checkins}

    today_tasks = db.execute(
        "SELECT member_id, COUNT(*) as total, SUM(completed) as done FROM tasks WHERE task_date = ? GROUP BY member_id",
        (today,)
    ).fetchall()
    today_task_map = {r["member_id"]: {"total": r["total"], "done": r["done"] or 0} for r in today_tasks}

    total_checkins = db.execute(
        "SELECT member_id, COUNT(*) as cnt FROM check_ins GROUP BY member_id"
    ).fetchall()
    checkin_map = {r["member_id"]: r["cnt"] for r in total_checkins}

    last_checkins = db.execute(
        "SELECT member_id, MAX(check_date) as last_date FROM check_ins GROUP BY member_id"
    ).fetchall()
    last_checkin_map = {r["member_id"]: r["last_date"] for r in last_checkins}

    db.close()

    result = []
    for m in members:
        mid = m["id"]
        tt = today_task_map.get(mid, {"total": 0, "done": 0})
        last_date = last_checkin_map.get(mid)
        if last_date:
            days_since = (date.today() - datetime.strptime(last_date, "%Y-%m-%d").date()).days
        else:
            days_since = None  # never checked in
        result.append({
            "id": mid,
            "name": m["name"],
            "avatar_color": m["avatar_color"],
            "checked_in_today": mid in today_set,
            "today_tasks_total": tt["total"],
            "today_tasks_done": tt["done"],
            "total_checkins": checkin_map.get(mid, 0),
            "last_checkin_date": last_date,
            "days_since_last_checkin": days_since,
        })

    return jsonify(result)


# ---------- Pages ----------

@app.route("/")
def index():
    return render_template("index.html")


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    local_ip = get_local_ip()
    print("=" * 50)
    print("  自律进步群学习打卡 — 服务已启动")
    print("=" * 50)
    print(f"  本机访问: http://127.0.0.1:{port}")
    print(f"  局域网访问: http://{local_ip}:{port}")
    print("  按 Ctrl+C 停止服务")
    print("=" * 50)
    try:
        from waitress import serve
        print("  使用生产级服务器 (waitress)")
        serve(app, host="0.0.0.0", port=port)
    except ImportError:
        print("  使用开发服务器")
        app.run(debug=False, host="0.0.0.0", port=port)
