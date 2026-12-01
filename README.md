# 🛠️ Autonomous SWE & Self-Healing Sandbox Engine

An autonomous, test-verified software engineering pipeline built with **LangGraph**, **Google Gemini**, **Python AST/NetworkX**, and **isolated Git worktrees**. Instead of passive code suggestions, this system explores multi-file repositories, synthesizes competing patches, enforces anti-cheating guardrails, runs real `pytest` suites in isolated sandboxes, and opens verified GitHub Draft Pull Requests.

## 🏗️ System Architecture

```text
[GitHub Repo URL + Issue]
           │
           ▼
┌───────────────────────────────────────┐
│ 1. AST Explorer & Blast-Radius Node   │ ◄── Parses Python AST & NetworkX call graph
└───────────────────────────────────────┘
           │
           ▼
┌───────────────────────────────────────┐
│ 2. Dual-Patcher Tournament Node       │ ◄── Candidate A (Surgical) vs. Candidate B (Defensive)
└───────────────────────────────────────┘
           │
           ▼
┌───────────────────────────────────────┐
│ 3. Guardrail & Pytest Sandbox Judge   │ ◄── AST syntax check, anti-cheating gate, pytest + Git rollback
└───────────────────────────────────────┘
      │                       │
 [Failed & < Max]        [All Passed]
      │                       │
      ▼                       ▼
 (Self-Heal Loop)   [GitHub Draft PR & .patch Export]
```

## 🛡️ Core Engineering Guardrails

- **Isolated Git Worktree Sandboxing (`sandbox/git_manager.py`):** Clones repositories into ephemeral workspaces on dedicated `agent-fix/*` branches with Git checkpoints and `git reset --hard` time-travel rollbacks.
- **AST Call-Graph & Blast-Radius Analysis (`analysis/ast_graph.py`):** Maps cross-file function definitions and callers locally before any code edit occurs.
- **Anti-Cheating Diff Validator (`guardrails/diff_validator.py`):** Rejects patches that delete existing unit tests/assertions, introduce syntax errors, or exceed diff size limits.
- **Competitive Dual-Patcher Tournament (`agents/nodes.py`):** Evaluates a surgical minimalist fix against a defensive root-cause refactor and selects the cleanest passing patch.
- **Multi-Model Fallback Resilience (`config.py`):** Automatically fails over across Gemini Flash models during rate-limit or traffic spikes.

## 🚀 Local Setup & Execution

1. **Clone & Activate Virtual Environment:**
   ```bash
   git clone https://github.com<YOUR-USERNAME>/autonomous-swe-engine.git
   cd autonomous-swe-engine
   python -m venv venv
   venv\Scripts\activate
   ```
2. **Install Dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
3. **Configure Environment Variables (`.env`):**
   ```env
   GOOGLE_API_KEY=your_google_ai_studio_key
   GITHUB_TOKEN=your_github_pat_token
   ```
4. **Launch Mission Control UI:**
   ```bash
   streamlit run app.py
   ```
