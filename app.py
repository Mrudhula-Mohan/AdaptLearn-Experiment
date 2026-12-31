from flask import Flask, render_template, request, session, redirect, url_for
from database import (
    get_connection, initialize_database, initialize_session_results_table,
    initialize_final_result_table, initialize_adaptive_columns,
    initialize_model_storage_table, is_session_completed, is_session_started, save_algorithm_model,
    load_algorithm_model,
    register_participant, start_learning_session, complete_learning_session,
    get_participant, get_participant_context, save_ui_selection
)
import os
from dotenv import load_dotenv
from algorithms.linucb import LinUCB
from algorithms.linear_thompson import LinearThompsonSampling
import json
from threading import RLock
import re

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("SECRET_KEY is not configured.")
# Available adaptive UI variants
UI_VARIANTS = [
    "hint",
    "example",
    "concise",
    "challenge"
]

# Number of context features
CONTEXT_DIM = 5

# Initialize shared algorithm models
linucb_model = LinUCB(
    arms=UI_VARIANTS,
    context_dim=CONTEXT_DIM,
    alpha=1.0
)

thompson_model = LinearThompsonSampling(
    arms=UI_VARIANTS,
    context_dim=CONTEXT_DIM,
    v=1.0
)

# Initialize database
initialize_database()
initialize_session_results_table()
initialize_final_result_table()
initialize_adaptive_columns()
initialize_model_storage_table()


# Load previously saved LinUCB model
linucb_state = load_algorithm_model("LinUCB")

if linucb_state is not None:
    linucb_model.load_model_state(linucb_state)
    print("LinUCB model loaded successfully.")
else:
    print("No saved LinUCB model found. Starting fresh.")
    save_algorithm_model("LinUCB", linucb_model.get_model_state())

# Load previously saved Thompson Sampling model
thompson_state = load_algorithm_model("Linear Thompson Sampling")

if thompson_state is not None:
    thompson_model.load_model_state(thompson_state)
    print("Linear Thompson Sampling model loaded successfully.")
else:
    print("No saved Thompson Sampling model found. Starting fresh.")
    save_algorithm_model(
        "Linear Thompson Sampling",
        thompson_model.get_model_state()
    )

def select_ui_variant(participant_id, session_number):

    # Protect selection and saving from simultaneous requests
    with model_lock:

        # Check whether a UI variant has already been selected
        connection = get_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT selected_ui_variant
            FROM session_results
            WHERE participant_id = %s
            AND session_number = %s
        """, (participant_id, session_number))

        result = cursor.fetchone()
        connection.close()

        # Reuse the existing selection if the page is refreshed
        if result and result["selected_ui_variant"]:
            return result["selected_ui_variant"]

        # Retrieve participant information
        participant = get_participant(participant_id)

        if participant is None:
            return "concise"

        # Generate context
        context = get_participant_context(
            participant_id,
            session_number
        )

        # Select the appropriate algorithm
        if participant["algorithm"] == "LinUCB":
            selected_variant = linucb_model.select_action(context)

        elif participant["algorithm"] == "Linear Thompson Sampling":
            selected_variant = thompson_model.select_action(context)

        else:
            selected_variant = "concise"

        # Save selection and context
        save_ui_selection(
            participant_id,
            session_number,
            selected_variant,
            context
        )

        return selected_variant

def update_algorithm_model(participant_id, session_number, reward):

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT
            p.algorithm,
            sr.selected_ui_variant,
            sr.context
        FROM participants p
        JOIN session_results sr
            ON p.id = sr.participant_id
        WHERE p.id = %s
        AND sr.session_number = %s
    """, (participant_id, session_number))

    result = cursor.fetchone()
    connection.close()

    if result is None:
        raise ValueError("Participant session record not found.")

    selected_variant = result["selected_ui_variant"]
    saved_context = result["context"]

    if not selected_variant or not saved_context:
        raise ValueError("UI selection or context is missing.")

    context = json.loads(saved_context)

    if len(context) != CONTEXT_DIM:
        raise ValueError("Invalid context dimension.")

    algorithm = result["algorithm"]

    # Protect model update and persistence together
    with model_lock:

        if algorithm == "LinUCB":
            linucb_model.update(
                selected_variant,
                context,
                reward
            )

            save_algorithm_model(
                "LinUCB",
                linucb_model.get_model_state()
            )

        elif algorithm == "Linear Thompson Sampling":
            thompson_model.update(
                selected_variant,
                context,
                reward
            )

            save_algorithm_model(
                "Linear Thompson Sampling",
                thompson_model.get_model_state()
            )

        else:
            raise ValueError("Unknown algorithm assigned to participant.")

        print(
            f"Model updated and saved: {algorithm} | "
            f"Participant: {participant_id} | "
            f"Session: {session_number} | "
            f"UI: {selected_variant} | "
            f"Reward: {reward:.2f}"
        )
        
def assign_algorithm(roll_number):
    if 1 <= roll_number <= 38:
        return "LinUCB"

    elif 39 <= roll_number <= 76:
        return "Linear Thompson Sampling"

    return None


@app.route("/")
def home():
    return render_template("register.html")


@app.route("/register", methods=["POST"])
def register():

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    roll_number_input = request.form.get("roll_number", "").strip()

    if not name or not email or not roll_number_input:
        return "Please fill in all fields."
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
      return "Please enter a valid email address."

    try:
        roll_number = int(roll_number_input)
    except ValueError:
        return "Invalid roll number."

    algorithm = assign_algorithm(roll_number)

    if algorithm is None:
        return "Roll number must be between 1 and 76."

    participant_id = register_participant(
        name, email, roll_number, algorithm
    )

    if participant_id is None:
        return "This email or roll number is already registered."
    session["participant_id"] = participant_id
    session["participant_name"] = name
    return render_template(
        "instructions.html",
        name=name
    )

@app.route("/session/1")
def session_one():

    if "participant_id" not in session:
        return redirect(url_for("home"))

    participant_id = session["participant_id"]

    # Create the session record
    if not start_learning_session(participant_id, 1):
      return redirect(url_for("home"))

    # Select the UI variant using the assigned algorithm
    selected_variant = select_ui_variant(participant_id, 1)

    # Display the lesson with the selected variant
    return render_template(
        "session1.html",
        ui_variant=selected_variant
    )

@app.route("/session/2")
def session_two():

    if "participant_id" not in session:
        return redirect(url_for("home"))

    participant_id = session["participant_id"]

    if not start_learning_session(participant_id, 2):
      return redirect(url_for("session_one"))

    selected_variant = select_ui_variant(participant_id, 2)

    return render_template(
        "session2.html",
        ui_variant=selected_variant
    )
model_lock = RLock()

@app.route("/session/3")
def session_three():

    if "participant_id" not in session:
        return redirect(url_for("home"))

    participant_id = session["participant_id"]

    if not start_learning_session(participant_id, 3):
      return redirect(url_for("session_two"))

    selected_variant = select_ui_variant(participant_id, 3)

    return render_template(
        "session3.html",
        ui_variant=selected_variant
    )


@app.route("/session/4")
def session_four():

    if "participant_id" not in session:
        return redirect(url_for("home"))

    participant_id = session["participant_id"]

    if not start_learning_session(participant_id, 4):
       return redirect(url_for("session_three"))
   
    selected_variant = select_ui_variant(participant_id, 4)

    return render_template(
        "session4.html",
        ui_variant=selected_variant
    )


@app.route("/quiz/1", methods=["GET", "POST"])
def quiz_one():

    if "participant_id" not in session:
        return redirect(url_for("home"))

    participant_id = session["participant_id"]

    if not is_session_started(participant_id, 1):
      return redirect(url_for("session_one"))

    if request.method == "GET":
        if is_session_completed(participant_id, 1):
           return redirect(url_for("session_two"))

        return render_template("quiz1.html")

    correct_answers = {
        "q1": "b",
        "q2": "c",
        "q3": "d",
        "q4": "a",
        "q5": "b"
    }

    submitted_answers = {}

    for question in correct_answers:
        submitted_answers[question] = request.form.get(question)

    # Validate submitted answers
    valid_options = {"a", "b", "c", "d"}

    if any(
      answer not in valid_options
      for answer in submitted_answers.values()
    ):
      return "Invalid or incomplete answers.", 400

    # Calculate score
    score = 0

    for question, correct_answer in correct_answers.items():
        if submitted_answers[question] == correct_answer:
            score += 1

    completion = 1

    reward = (0.8 * (score / 5)) + (0.2 * completion)

    saved = complete_learning_session(
        participant_id,
        1,
        submitted_answers,
        score,
        reward
    )

    if not saved:
        return "Session already completed or session not started."

    update_algorithm_model(participant_id, 1, reward)
    
    return render_template(
    "quiz_result.html",
    score=score,
    reward=round(reward, 2),
    session_number=1
)

@app.route("/quiz/2", methods=["GET", "POST"])
def quiz_two():
    if "participant_id" not in session:
        return redirect(url_for("home"))

    participant_id = session["participant_id"]

    if not is_session_started(participant_id, 2):
      return redirect(url_for("session_two"))

    if request.method == "GET":

      if is_session_completed(participant_id, 2):
        return redirect(url_for("session_three"))

      return render_template("quiz2.html")
    correct_answers = {
        "q1": "b",
        "q2": "c",
        "q3": "a",
        "q4": "d",
        "q5": "b"
    }

    submitted_answers = {}

    for question in correct_answers:
        submitted_answers[question] = request.form.get(question)
    
    # Validate all submitted answers
    if any(answer not in ["a", "b", "c", "d"]
           for answer in submitted_answers.values()):
        return "Please answer all questions correctly before submitting."

    score = 0

    for question, correct_answer in correct_answers.items():
        if submitted_answers[question] == correct_answer:
            score += 1

    completion = 1

    reward = (0.8 * (score / 5)) + (0.2 * completion)

    saved = complete_learning_session(
        participant_id, 2, submitted_answers, score, reward
    )

    if not saved:
        return "Session already completed or session not started."

    update_algorithm_model(participant_id, 2, reward)

    return render_template(
    "quiz_result.html",
    score=score,
    reward=round(reward, 2),
    session_number=2
)

@app.route("/quiz/3", methods=["GET", "POST"])
def quiz_three():
    if "participant_id" not in session:
        return redirect(url_for("home"))

    participant_id = session["participant_id"]

    if not is_session_started(participant_id, 3):
        return redirect(url_for("session_three"))

    if request.method == "GET":

      if is_session_completed(participant_id, 3):
        return redirect(url_for("session_four"))

      return render_template("quiz3.html")

    correct_answers = {
        "q1": "b",
        "q2": "c",
        "q3": "a",
        "q4": "d",
        "q5": "d"
    }

    submitted_answers = {}

    for question in correct_answers:
        submitted_answers[question] = request.form.get(question)

    if any(answer not in ["a", "b", "c", "d"]
           for answer in submitted_answers.values()):
        return "Please answer all questions before submitting."

    score = 0

    for question, correct_answer in correct_answers.items():
        if submitted_answers[question] == correct_answer:
            score += 1

    completion = 1
    reward = (0.8 * (score / 5)) + (0.2 * completion)

    saved = complete_learning_session(
        participant_id, 3, submitted_answers, score, reward
    )

    if not saved:
        return "Session already completed or session not started."

    update_algorithm_model(participant_id, 3, reward)
    
    return render_template(
    "quiz_result.html",
    score=score,
    reward=round(reward, 2),
    session_number=3
)
    

@app.route("/quiz/4", methods=["GET", "POST"])
def quiz_four():
    if "participant_id" not in session:
        return redirect(url_for("home"))

    participant_id = session["participant_id"]

    if not is_session_started(participant_id, 4):
       return redirect(url_for("session_four")) 

    if request.method == "GET":

      if is_session_completed(participant_id, 4):
        return redirect(url_for("final_quiz"))

      return render_template("quiz4.html")

    correct_answers = {
        "q1": "b",
        "q2": "c",
        "q3": "d",
        "q4": "b",
        "q5": "b"
    }

    submitted_answers = {}

    for question in correct_answers:
        submitted_answers[question] = request.form.get(question)

    if any(answer not in ["a", "b", "c", "d"]
           for answer in submitted_answers.values()):
        return "Please answer all questions before submitting."

    score = 0

    for question, correct_answer in correct_answers.items():
        if submitted_answers[question] == correct_answer:
            score += 1

    completion = 1
    reward = (0.8 * (score / 5)) + (0.2 * completion)

    saved = complete_learning_session(
        participant_id, 4, submitted_answers, score, reward
    )

    if not saved:
        return "Session already completed or session not started."

    update_algorithm_model(participant_id, 4, reward)

    return render_template(
    "quiz_result.html",
    score=score,
    reward=round(reward, 2),
    session_number=4
)

@app.route("/final-assessment", methods=["GET", "POST"])
def final_quiz():

    if "participant_id" not in session:
        return redirect(url_for("home"))

    participant_id = session["participant_id"]

    # Check whether all four session assessments are completed
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT COUNT(*) AS completed_sessions
        FROM session_results
        WHERE participant_id = %s AND completion = 1
    """, (participant_id,))

    result = cursor.fetchone()
    completed_sessions = result["completed_sessions"]

    connection.close()

    if completed_sessions != 4:
        return "Please complete all four session assessments first."

    # Prevent multiple final assessment submissions
    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT id FROM final_results
        WHERE participant_id = %s
    """, (participant_id,))

    existing_result = cursor.fetchone()
    connection.close()

    if existing_result:
        return "You have already completed the final assessment."

    if request.method == "GET":
        return render_template("final_quiz.html")

    correct_answers = {
        "q1": "b",
        "q2": "c",
        "q3": "d",
        "q4": "b",
        "q5": "b",
        "q6": "c",
        "q7": "d",
        "q8": "a",
        "q9": "b",
        "q10": "c",
        "q11": "a",
        "q12": "d",
        "q13": "c",
        "q14": "b",
        "q15": "b"
    }

    submitted_answers = {}

    for question in correct_answers:
        submitted_answers[question] = request.form.get(question)

    if any(answer not in ["a", "b", "c", "d"]
           for answer in submitted_answers.values()):
        return "Please answer all 15 questions before submitting."

    score = 0

    for question, correct_answer in correct_answers.items():
        if submitted_answers[question] == correct_answer:
            score += 1

    import json

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO final_results
        (participant_id, answers, score, total_questions)
        VALUES (%s, %s, %s, %s)
    """, (
        participant_id,
        json.dumps(submitted_answers),
        score,
        15
    ))

    connection.commit()
    connection.close()

    return render_template(
        "final_result.html",
        score=score,
        total=15,
        percentage=round((score / 15) * 100, 2)
    )

if __name__ == "__main__":
    app.run(debug=False)
