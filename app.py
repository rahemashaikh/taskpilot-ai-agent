import ast
import operator
import os
from datetime import datetime, timezone

import mysql.connector
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from google import genai
from google.genai import types

load_dotenv()

app = Flask(__name__)

# Configuration is read from environment variables. Never hard-code API keys
# or database passwords in source code.
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "ai_agent"),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "ai_agent_db"),
}
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
CHAT_ENDPOINT = os.getenv("CHAT_ENDPOINT", "/assistant/api/chat")

client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

# A deliberately limited operator set for safe calculator expressions.
_ALLOWED_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def get_db():
    """Create a short-lived MySQL connection."""
    return mysql.connector.connect(**DB_CONFIG)


def initialize_database():
    """Create the application tables if they do not already exist."""
    connection = get_db()
    cursor = connection.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INT AUTO_INCREMENT PRIMARY KEY,
            task_type VARCHAR(50) NOT NULL,
            user_input TEXT NOT NULL,
            result TEXT,
            status VARCHAR(30) DEFAULT 'completed',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS conversation_history (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_message TEXT NOT NULL,
            assistant_response TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    connection.commit()
    cursor.close()
    connection.close()


def _safe_eval(node):
    """Evaluate only numeric constants and approved arithmetic operators."""
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_OPERATORS:
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 10:
            raise ValueError("Exponent is too large.")
        result = _ALLOWED_OPERATORS[type(node.op)](left, right)
        if abs(result) > 1e100:
            raise ValueError("Result is too large.")
        return result
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_OPERATORS:
        return _ALLOWED_OPERATORS[type(node.op)](_safe_eval(node.operand))
    raise ValueError("Only basic arithmetic is supported.")


def calculator(expression):
    """Safely calculate a basic arithmetic expression."""
    try:
        parsed = ast.parse(expression.strip(), mode="eval")
        result = _safe_eval(parsed)
        return {"success": True, "result": result, "message": f"{expression} = {result}"}
    except Exception as exc:
        return {"success": False, "message": f"Could not calculate expression: {exc}"}


def save_note(note):
    """Save a note in the tasks table."""
    note = str(note).strip()
    if not note:
        return {"success": False, "message": "The note cannot be empty."}
    connection = get_db()
    cursor = connection.cursor()
    cursor.execute(
        "INSERT INTO tasks (task_type, user_input, result, status) VALUES (%s, %s, %s, %s)",
        ("note", note, "Note saved successfully.", "completed"),
    )
    note_id = cursor.lastrowid
    connection.commit()
    cursor.close()
    connection.close()
    return {"success": True, "note_id": note_id, "message": "Your note has been saved."}


def search_notes(keyword):
    """Search saved notes using a keyword."""
    keyword = str(keyword).strip()
    if not keyword:
        return {"success": False, "message": "Please provide a search keyword."}
    connection = get_db()
    cursor = connection.cursor(dictionary=True)
    cursor.execute(
        """SELECT id, user_input, created_at
           FROM tasks
           WHERE task_type = 'note' AND user_input LIKE %s
           ORDER BY created_at DESC LIMIT 20""",
        (f"%{keyword}%",),
    )
    rows = cursor.fetchall()
    cursor.close()
    connection.close()
    notes = [
        {
            "id": row["id"],
            "note": row["user_input"],
            "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        }
        for row in rows
    ]
    return {"success": True, "count": len(notes), "notes": notes}


def execute_tool(name, args):
    """Dispatch Gemini function calls to the application's allowed tools."""
    if name == "calculator":
        return calculator(args.get("expression", ""))
    if name == "save_note":
        return save_note(args.get("note", ""))
    if name == "search_notes":
        return search_notes(args.get("keyword", ""))
    return {"success": False, "message": f"Unknown tool: {name}"}


def build_tools():
    """Declare the tools Gemini is allowed to call."""
    return [
        types.Tool(function_declarations=[
            types.FunctionDeclaration(
                name="calculator",
                description="Calculate a basic arithmetic expression.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "expression": types.Schema(type=types.Type.STRING, description="Arithmetic expression, e.g. 250 * 18")
                    },
                    required=["expression"],
                ),
            ),
            types.FunctionDeclaration(
                name="save_note",
                description="Save a note supplied by the user to the MySQL database.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"note": types.Schema(type=types.Type.STRING, description="The note to save")},
                    required=["note"],
                ),
            ),
            types.FunctionDeclaration(
                name="search_notes",
                description="Search saved notes using a keyword.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"keyword": types.Schema(type=types.Type.STRING, description="Keyword to search for")},
                    required=["keyword"],
                ),
            ),
        ])
    ]


def ask_gemini(user_message):
    """Ask Gemini and handle up to five rounds of tool calls."""
    if client is None:
        raise RuntimeError("GEMINI_API_KEY is not configured.")
    contents = [types.Content(role="user", parts=[types.Part.from_text(text=user_message)])]
    config = types.GenerateContentConfig(
        tools=build_tools(),
        system_instruction=(
            "You are TaskPilot AI, a helpful task assistant. "
            "Use calculator for arithmetic, save_note when the user asks to save a note, "
            "and search_notes when the user asks to find saved notes. "
            "Do not claim a note was saved or found unless the corresponding tool confirms it. "
            "Give clear, concise responses."
        ),
    )

    for _ in range(5):
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=contents,
            config=config,
        )
        function_calls = response.function_calls or []
        if not function_calls:
            return response.text or "I couldn't generate a text response."

        contents.append(response.candidates[0].content)
        for call in function_calls:
            result = execute_tool(call.name, dict(call.args or {}))
            contents.append(
                types.Content(
                    role="tool",
                    parts=[types.Part.from_function_response(name=call.name, response=result)],
                )
            )
    return "I reached the tool-call limit. Please try a simpler request."


@app.route("/")
def index():
    return render_template("index.html", chat_endpoint=CHAT_ENDPOINT)


@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    user_message = str(data.get("message", "")).strip()
    if not user_message:
        return jsonify({"error": "Please enter a message."}), 400
    if len(user_message) > 5000:
        return jsonify({"error": "Message is too long."}), 400

    try:
        assistant_response = ask_gemini(user_message)
        connection = get_db()
        cursor = connection.cursor()
        cursor.execute(
            "INSERT INTO conversation_history (user_message, assistant_response) VALUES (%s, %s)",
            (user_message, assistant_response),
        )
        connection.commit()
        cursor.close()
        connection.close()
        return jsonify({"response": assistant_response})
    except Exception:
        app.logger.exception("Chat request failed")
        return jsonify({"error": "The assistant could not process this request. Check server logs."}), 500


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "TaskPilot AI", "time": datetime.now(timezone.utc).isoformat()})


if __name__ == "__main__":
    # Development only. In production, use Gunicorn behind Apache/Nginx.
    app.run(host="127.0.0.1", port=5000, debug=False)
