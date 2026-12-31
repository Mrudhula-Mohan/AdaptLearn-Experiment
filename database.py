import os
import json
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv
from datetime import datetime, timezone

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not configured.")


def get_connection():
    return psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row
    )


def initialize_database():
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS participants (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    roll_number INTEGER NOT NULL UNIQUE,
                    algorithm TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
                )
            """)


def register_participant(name, email, roll_number, algorithm):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("""
                    INSERT INTO participants
                    (name, email, roll_number, algorithm)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id
                """, (name, email, roll_number, algorithm))

                result = cursor.fetchone()
                return result["id"]

    except psycopg.errors.UniqueViolation:
        return None


def initialize_session_results_table():
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS session_results (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    participant_id BIGINT NOT NULL,
                    session_number INTEGER NOT NULL,
                    started_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
                    completed_at TIMESTAMPTZ,
                    duration_seconds INTEGER,
                    answers TEXT,
                    score INTEGER,
                    completion INTEGER DEFAULT 0,
                    reward DOUBLE PRECISION,
                    FOREIGN KEY (participant_id)
                        REFERENCES participants(id),
                    UNIQUE (participant_id, session_number)
                )
            """)


def initialize_adaptive_columns():
    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                ALTER TABLE session_results
                ADD COLUMN IF NOT EXISTS selected_ui_variant TEXT
            """)

            cursor.execute("""
                ALTER TABLE session_results
                ADD COLUMN IF NOT EXISTS context TEXT
            """)


def start_learning_session(participant_id, session_number):

    if session_number not in [1, 2, 3, 4]:
        return False

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT id FROM participants
                WHERE id = %s
            """, (participant_id,))

            participant = cursor.fetchone()

            if participant is None:
                return False

            if session_number > 1:

                cursor.execute("""
                    SELECT COUNT(*) AS completed_count
                    FROM session_results
                    WHERE participant_id = %s
                    AND session_number < %s
                    AND completion = 1
                """, (participant_id, session_number))

                result = cursor.fetchone()

                if result["completed_count"] != session_number - 1:
                    return False

            cursor.execute("""
                INSERT INTO session_results
                (participant_id, session_number)
                VALUES (%s, %s)
                ON CONFLICT (participant_id, session_number)
                DO NOTHING
            """, (participant_id, session_number))

    return True


def is_session_started(participant_id, session_number):

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT id
                FROM session_results
                WHERE participant_id = %s
                AND session_number = %s
            """, (participant_id, session_number))

            return cursor.fetchone() is not None


def is_session_completed(participant_id, session_number):

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT completion
                FROM session_results
                WHERE participant_id = %s
                AND session_number = %s
            """, (participant_id, session_number))

            result = cursor.fetchone()

            return result is not None and result["completion"] == 1


def complete_learning_session(
    participant_id, session_number, answers, score, reward
):

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT started_at
                FROM session_results
                WHERE participant_id = %s
                AND session_number = %s
            """, (participant_id, session_number))

            result = cursor.fetchone()

            if result is None:
                return False

            started_at = result["started_at"]

            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=timezone.utc)

            completed_at = datetime.now(timezone.utc)

            duration_seconds = int(
                (completed_at - started_at).total_seconds()
            )

            cursor.execute("""
                UPDATE session_results
                SET completed_at = %s,
                    duration_seconds = %s,
                    answers = %s,
                    score = %s,
                    completion = 1,
                    reward = %s
                WHERE participant_id = %s
                AND session_number = %s
                AND completion = 0
            """, (
                completed_at,
                duration_seconds,
                json.dumps(answers),
                score,
                reward,
                participant_id,
                session_number
            ))

            updated = cursor.rowcount == 1

    return updated


def initialize_final_result_table():

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS final_results (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    participant_id BIGINT NOT NULL UNIQUE,
                    answers TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    total_questions INTEGER DEFAULT 15,
                    completed_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (participant_id)
                        REFERENCES participants(id)
                )
            """)


def get_participant(participant_id):

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT id, name, email, roll_number, algorithm
                FROM participants
                WHERE id = %s
            """, (participant_id,))

            return cursor.fetchone()


def get_participant_context(participant_id, session_number):

    previous_score = 0
    previous_duration = 0
    previous_completion = 0

    if session_number > 1:

        with get_connection() as connection:
            with connection.cursor() as cursor:

                cursor.execute("""
                    SELECT score, duration_seconds, completion
                    FROM session_results
                    WHERE participant_id = %s
                    AND session_number = %s
                """, (participant_id, session_number - 1))

                previous_session = cursor.fetchone()

                if previous_session:
                    previous_score = (
                        previous_session["score"] or 0
                    ) / 5

                    previous_duration = (
                        previous_session["duration_seconds"] or 0
                    ) / 600

                    previous_duration = min(previous_duration, 1)

                    previous_completion = (
                        previous_session["completion"] or 0
                    )

    return [
        1.0,
        previous_score,
        previous_duration,
        float(previous_completion),
        (session_number - 1) / 3
    ]


def save_ui_selection(
    participant_id, session_number, ui_variant, context
):

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                UPDATE session_results
                SET selected_ui_variant = %s,
                    context = %s
                WHERE participant_id = %s
                AND session_number = %s
            """, (
                ui_variant,
                json.dumps(context),
                participant_id,
                session_number
            ))

            return cursor.rowcount == 1


def initialize_model_storage_table():

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS algorithm_models (
                    algorithm TEXT PRIMARY KEY,
                    model_state TEXT NOT NULL,
                    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
                )
            """)


def save_algorithm_model(algorithm, model_state):

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                INSERT INTO algorithm_models
                (algorithm, model_state)
                VALUES (%s, %s)
                ON CONFLICT (algorithm)
                DO UPDATE SET
                    model_state = EXCLUDED.model_state,
                    updated_at = CURRENT_TIMESTAMP
            """, (algorithm, json.dumps(model_state)))


def load_algorithm_model(algorithm):

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT model_state
                FROM algorithm_models
                WHERE algorithm = %s
            """, (algorithm,))

            result = cursor.fetchone()

            if result is None:
                return None

            return json.loads(result["model_state"])