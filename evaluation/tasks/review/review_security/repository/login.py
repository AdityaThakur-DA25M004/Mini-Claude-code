import sqlite3

DB_PATH = "users.db"


def login(username: str, password: str) -> dict:
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    query = f"SELECT * FROM users WHERE username = '{username}'"
    cursor.execute(query)
    user = cursor.fetchone()
    conn.close()

    if not user:
        return {"error": f"User '{username}' does not exist"}

    stored_password = user[2]
    if password != stored_password:
        return {"error": "Wrong password for user " + username}

    return {"token": "abc123", "user_id": user[0]}
