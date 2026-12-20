# TaskPilot AI

TaskPilot AI is a web-based agentic AI assistant built with Python Flask, Google's Gemini API, and MySQL. It can call application tools to perform calculations, save notes, and search saved notes.

## Features

- Gemini-powered conversational assistant
- Calculator tool with a restricted arithmetic evaluator
- Save notes to MySQL
- Search saved notes in MySQL
- Conversation history stored in MySQL
- Responsive browser interface
- Environment-based configuration for credentials

## Technology stack

- Python and Flask
- Google Gemini API (`google-genai`)
- MySQL
- HTML, CSS and JavaScript
- Gunicorn for production serving
- Apache reverse proxy (deployment configuration)

## Project structure

```text
taskpilot-ai-agent/
├── app.py
├── templates/
│   └── index.html
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Requirements

- Python 3.10 or newer
- MySQL 8 or compatible
- A Gemini API key
- Internet access for Gemini API requests

## Setup

1. Clone the repository:

   ```bash
   git clone https://github.com/rahemashaikh/taskpilot-ai-agent.git
   cd taskpilot-ai-agent
   ```

2. Create and activate a virtual environment:

   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

   On Windows PowerShell:

   ```powershell
   py -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Create the MySQL database and user. Run these statements in MySQL as an administrator, replacing the example password:

   ```sql
   CREATE DATABASE ai_agent_db;
   CREATE USER 'ai_agent'@'localhost' IDENTIFIED BY 'CHOOSE_A_STRONG_PASSWORD';
   GRANT ALL PRIVILEGES ON ai_agent_db.* TO 'ai_agent'@'localhost';
   FLUSH PRIVILEGES;
   ```

5. Create your private environment file:

   ```bash
   cp .env.example .env
   nano .env
   ```

   Add your own MySQL password and Gemini API key. Do not upload `.env` to GitHub.

6. Start the application:

   For local development, set `CHAT_ENDPOINT=/api/chat` in `.env`, then run:

   ```bash
   python app.py
   ```

   Open `http://127.0.0.1:5000`.

   The database tables are created automatically when the first chat request is processed only if your database tables already exist? To initialize them, run:

   ```bash
   python -c "from app import initialize_database; initialize_database()"
   ```

## Agent tools

The model can choose from these declared tools:

| Tool | Purpose |
|---|---|
| `calculator(expression)` | Calculates basic arithmetic using an AST allowlist |
| `save_note(note)` | Stores a note in the MySQL `tasks` table |
| `search_notes(keyword)` | Finds saved notes in MySQL |

The `/api/chat` endpoint accepts JSON:

```json
{
  "message": "Calculate 250 * 18"
}
```

A successful response is returned as JSON:

```json
{
  "response": "250 * 18 = 4500"
}
```

## Production deployment notes

For production, run the Flask application with Gunicorn behind a web server such as Apache. Do not expose the Gunicorn port or MySQL port publicly. Use HTTPS, authentication, firewall restrictions, backups, and a least-privilege database account.

Example Gunicorn command:

```bash
gunicorn --workers 1 --bind 127.0.0.1:5000 app:app
```

## Security

- Never commit `.env`, API keys, database passwords, private SSH keys, or database backups.
- Keep the GitHub repository free of real credentials.
- Use a restricted database account.
- Keep MySQL bound to localhost or a protected private network.
- Use HTTPS for public deployments.
- Rotate any key that has accidentally been exposed.


