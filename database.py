import sqlite3

DATABASE = "adaptlearn.db"


def get_connection():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS participants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            roll_number INTEGER NOT NULL UNIQUE,
            algorithm TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    connection.commit()
    connection.close()


def register_participant(name, email, roll_number, algorithm):
    connection = get_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("""
            INSERT INTO participants
            (name, email, roll_number, algorithm)
            VALUES (?, ?, ?, ?)
        """, (name, email, roll_number, algorithm))

        connection.commit()
        participant_id = cursor.lastrowid

        return participant_id

    except sqlite3.IntegrityError:
        return None

    finally:
        connection.close()


def initialize_session_results_table():
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS session_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            participant_id INTEGER NOT NULL,
            session_number INTEGER NOT NULL,
            started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP,
            duration_seconds INTEGER,
            answers TEXT,
            score INTEGER,
            completion INTEGER DEFAULT 0,
            reward REAL,
            FOREIGN KEY (participant_id) REFERENCES participants(id),
            UNIQUE (participant_id, session_number)
        )
    """)

def initialize_adaptive_columns():
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("PRAGMA table_info(session_results)")
    columns = [row["name"] for row in cursor.fetchall()]

    if "selected_ui_variant" not in columns:
        cursor.execute("""
            ALTER TABLE session_results
            ADD COLUMN selected_ui_variant TEXT
        """)

    if "context" not in columns:
        cursor.execute("""
            ALTER TABLE session_results
            ADD COLUMN context TEXT
        """)

    connection.commit()
    connection.close()

def start_learning_session(participant_id, session_number):

    if session_number not in [1, 2, 3, 4]:
        return False

    connection = get_connection()
    cursor = connection.cursor()

    # Verify participant exists
    cursor.execute("""
        SELECT id FROM participants
        WHERE id = ?
    """, (participant_id,))

    participant = cursor.fetchone()

    if participant is None:
        connection.close()
        return False

    # Check whether all previous sessions are completed
    if session_number > 1:

        cursor.execute("""
            SELECT COUNT(*) AS completed_count
            FROM session_results
            WHERE participant_id = ?
            AND session_number < ?
            AND completion = 1
        """, (participant_id, session_number))

        result = cursor.fetchone()

        if result["completed_count"] != session_number - 1:
            connection.close()
            return False

    # Create session record if it does not already exist
    cursor.execute("""
        INSERT OR IGNORE INTO session_results
        (participant_id, session_number)
        VALUES (?, ?)
    """, (participant_id, session_number))

    connection.commit()
    connection.close()

    return True

def is_session_started(participant_id, session_number):

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT id
        FROM session_results
        WHERE participant_id = ?
        AND session_number = ?
    """, (participant_id, session_number))

    result = cursor.fetchone()

    connection.close()

    return result is not None

def is_session_completed(participant_id, session_number):

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT completion
        FROM session_results
        WHERE participant_id = ?
        AND session_number = ?
    """, (participant_id, session_number))

    result = cursor.fetchone()

    connection.close()

    return result is not None and result["completion"] == 1

def complete_learning_session(participant_id, session_number, answers, score, reward):
    import json
    from datetime import datetime, timezone

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT started_at
        FROM session_results
        WHERE participant_id = ? AND session_number = ?
    """, (participant_id, session_number))

    result = cursor.fetchone()

    if result is None:
        connection.close()
        return False

    started_at = datetime.fromisoformat(result["started_at"])

    # SQLite CURRENT_TIMESTAMP stores UTC without timezone information.
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)

    completed_at = datetime.now(timezone.utc)

    duration_seconds = int(
        (completed_at - started_at).total_seconds()
    )

    cursor.execute("""
        UPDATE session_results
        SET completed_at = ?,
            duration_seconds = ?,
            answers = ?,
            score = ?,
            completion = 1,
            reward = ?
        WHERE participant_id = ?
        AND session_number = ?
        AND completion = 0
    """, (
        completed_at.isoformat(),
        duration_seconds,
        json.dumps(answers),
        score,
        reward,
        participant_id,
        session_number
    ))

    updated = cursor.rowcount == 1

    connection.commit()
    connection.close()

    return updated

def initialize_final_result_table():
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS final_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            participant_id INTEGER NOT NULL UNIQUE,
            answers TEXT NOT NULL,
            score INTEGER NOT NULL,
            total_questions INTEGER DEFAULT 15,
            completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (participant_id) REFERENCES participants(id)
        )
    """)

    connection.commit()
    connection.close()

def get_participant(participant_id):
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT id, name, email, roll_number, algorithm
        FROM participants
        WHERE id = ?
    """, (participant_id,))

    participant = cursor.fetchone()
    connection.close()

    return participant

def get_participant_context(participant_id, session_number):

    connection = get_connection()
    cursor = connection.cursor()

    previous_score = 0
    previous_duration = 0
    previous_completion = 0

    if session_number > 1:

        cursor.execute("""
            SELECT score, duration_seconds, completion
            FROM session_results
            WHERE participant_id = ?
            AND session_number = ?
        """, (participant_id, session_number - 1))

        previous_session = cursor.fetchone()

        if previous_session:
            previous_score = (previous_session["score"] or 0) / 5
            previous_duration = (
                previous_session["duration_seconds"] or 0
            ) / 600
            previous_duration = min(previous_duration, 1)
            previous_completion = previous_session["completion"] or 0

    connection.close()

    context = [
        1.0,
        previous_score,
        previous_duration,
        float(previous_completion),
        (session_number - 1) / 3
    ]

    return context

def save_ui_selection(participant_id, session_number, ui_variant, context):

    import json

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE session_results
        SET selected_ui_variant = ?,
            context = ?
        WHERE participant_id = ?
        AND session_number = ?
    """, (
        ui_variant,
        json.dumps(context),
        participant_id,
        session_number
    ))

    connection.commit()
    connection.close()

    return cursor.rowcount == 1

def initialize_model_storage_table():
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS algorithm_models (
            algorithm TEXT PRIMARY KEY,
            model_state TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    connection.commit()
    connection.close()

def save_algorithm_model(algorithm, model_state):
    import json

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO algorithm_models (algorithm, model_state)
        VALUES (?, ?)
        ON CONFLICT(algorithm)
        DO UPDATE SET
            model_state = excluded.model_state,
            updated_at = CURRENT_TIMESTAMP
    """, (algorithm, json.dumps(model_state)))

    connection.commit()
    connection.close()


def load_algorithm_model(algorithm):
    import json

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT model_state
        FROM algorithm_models
        WHERE algorithm = ?
    """, (algorithm,))

    result = cursor.fetchone()
    connection.close()

    if result is None:
        return None

    return json.loads(result["model_state"])