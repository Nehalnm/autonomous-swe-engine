# ⚡ Autonomous SWE & Self-Healing Sandbox Engine

### Autonomous Multi-Agent Software Engineering | AST-Based Code Analysis | Competitive Patch Generation | Test-Verified Self-Healing

An autonomous software engineering system that investigates repository-level bugs, understands cross-file dependencies, generates competing solutions, and validates patches through deterministic guardrails and isolated test execution.

Instead of relying on a single AI-generated fix, the engine uses a multi-agent workflow to explore, reason, compete, test, and iteratively repair software.

**Built for the Zyrelyx Global AI Hackathon 2026.**

---

## 🚀 Project Overview

Modern AI coding assistants can generate code quickly, but generating a plausible patch does not guarantee that the patch is correct, safe, or compatible with the existing codebase.

The Autonomous SWE Engine addresses this challenge through a test-driven, multi-agent software engineering architecture.

Given a GitHub repository and a bug description, the system:

1. Explores the repository using static AST analysis.
2. Identifies relevant files, functions, and cross-file dependencies.
3. Generates two competing patch candidates using different engineering strategies.
4. Audits proposed changes using deterministic guardrails.
5. Executes the repository's pytest suite inside an isolated Git workspace.
6. Rolls back unsuccessful candidates and feeds failure traces into another repair iteration.
7. Selects the best verified candidate and optionally publishes it as a GitHub Draft Pull Request.

**Core philosophy: AI proposes. Deterministic guardrails inspect. Tests decide.**

---

## ✨ Key Features

### 1. Multi-Agent Autonomous Workflow

Powered by LangGraph, the system coordinates specialized engineering agents through a cyclic state machine.

- Repository Explorer Agent: Localizes relevant files and symbols.
- Candidate A – Surgical Engineer: Proposes minimal, targeted changes.
- Candidate B – Defensive Engineer: Proposes more comprehensive root-cause fixes.
- Sandbox Judge: Evaluates both candidates against guardrails and the test suite.
- Self-Healing Loop: Uses failed execution traces to guide subsequent attempts.

The workflow supports configurable repair iterations and structured LLM outputs using Pydantic.

### 2. AST-Based Repository Intelligence

Uses Python's built-in `ast` module and NetworkX to construct a repository-level symbol and call graph.

Capabilities include:

- Indexing functions, asynchronous functions, and classes.
- Extracting function-call relationships.
- Identifying relevant definitions.
- Mapping direct callers and callees.
- Visualizing cross-file dependencies.
- Providing blast-radius context before patch generation.

This helps agents reason beyond the immediately visible buggy function.

### 3. Dual-Patcher Tournament

Rather than accepting the first generated solution, the engine creates two competing candidates.

| Candidate   | Engineering strategy          |
| ----------- | ----------------------------- |
| Candidate A | Surgical Minimalist           |
| Candidate B | Defensive Root-Cause Engineer |

Both candidates are evaluated independently against the same baseline repository state.

The winning candidate must pass the configured guardrails and pytest execution. When multiple candidates pass, the current selection strategy prefers the patch with fewer deleted lines.

### 4. Deterministic Anti-Cheating Guardrails

The `DiffGuardrailValidator` independently examines proposed changes.

Current checks include:

- Rejecting empty patches.
- Parsing modified Python files to detect syntax errors.
- Blocking deletion of existing `test_*` function definitions in recognized test files.
- Blocking deletion of existing assertion statements in recognized test files.
- Enforcing a configurable deleted-line limit.

These checks are deterministic and do not depend on the LLM's judgment.

### 5. Isolated Git Sandbox

Every execution operates on a temporary Git clone or a temporary benchmark repository.

The sandbox provides:

- Dedicated fix branches.
- Git checkpoints and rollback.
- Candidate-by-candidate evaluation.
- Cleanup of temporary workspaces.
- Preservation of the winning verified patch.
- Windows-compatible cleanup handling.

Failed candidates are rolled back before the next candidate is evaluated.

### 6. Test-Driven Self-Healing

The engine executes the repository's pytest suite using a configurable execution timeout.

When candidates fail:

1. Execution output and error traces are captured.
2. Failed patch attempts are tracked using hashes.
3. Failure information is passed back into candidate generation.
4. New candidates are generated.
5. The evaluation cycle repeats until verification succeeds or the iteration limit is reached.

A patch is considered successful only when the configured validation and test execution succeed.

### 7. GitHub Integration

The application supports:

- Fetching GitHub issues through their URLs.
- Extracting issue titles, labels, and descriptions.
- Cloning repository workspaces.
- Publishing verified branches.
- Creating GitHub Draft Pull Requests.

Draft PR publishing is optional and can be enabled through the application interface.

### 8. Mission Control Dashboard

A Streamlit dashboard provides visibility into the autonomous engineering workflow.

Dashboard features:

- Live pipeline progression.
- Execution and guardrail logs.
- Color-coded AST dependency graphs.
- Candidate A vs. Candidate B comparison.
- Verification status and execution metrics.
- Verified unified diff preview.
- Downloadable `.patch` files.
- Copy-ready GitHub PR descriptions.
- Configurable self-healing iterations.

---

## 🏗️ System Architecture

```mermaid
flowchart TD
    A["GitHub Repository + Issue"] --> B["AST Explorer Agent"]
    B --> C["Repository Map + Blast Radius"]
    C --> D["Dual-Patcher Tournament"]
    D --> E["Candidate A: Surgical"]
    D --> F["Candidate B: Defensive"]
    E --> G["Deterministic Guardrails"]
    F --> G
    G --> H["Isolated Git Sandbox"]
    H --> I["Pytest Execution"]
    I --> J{"All Checks Passed?"}
    J -->|No| K["Capture Failure Trace"]
    K --> D
    J -->|Yes| L["Select Winning Patch"]
    L --> M["Verified Patch"]
    M --> N["Optional GitHub Draft PR"]
```

### Technology Stack

| Component              | Technology                               |
| ---------------------- | ---------------------------------------- |
| Language               | Python 3.10+                             |
| Agent orchestration    | LangGraph                                |
| LLM integration        | LangChain Google GenAI                   |
| AI models              | Configurable Gemini Flash fallback chain |
| Structured outputs     | Pydantic                                 |
| Static analysis        | Python AST                               |
| Dependency graph       | NetworkX                                 |
| Version control        | Git                                      |
| Test execution         | Pytest                                   |
| GitHub integration     | PyGithub                                 |
| Frontend               | Streamlit                                |
| Deployment             | Streamlit Community Cloud                |
| Environment management | Python venv, python-dotenv               |

---

## 📁 Project Structure

```text
autonomous-swe-engine/
│
├── app.py
├── config.py
├── requirements.txt
├── test_e2e_demo.py
├── README.md
│
├── agents/
│   ├── __init__.py
│   ├── graph.py
│   ├── nodes.py
│   ├── state.py
│   └── tools.py
│
├── analysis/
│   ├── __init__.py
│   └── ast_graph.py
│
├── guardrails/
│   ├── __init__.py
│   └── diff_validator.py
│
├── sandbox/
│   ├── __init__.py
│   ├── git_manager.py
│   ├── issue_fetcher.py
│   ├── pr_publisher.py
│   ├── presets.py
│   └── test_runner.py
│
└── .devcontainer/
    └── devcontainer.json
```

---

## ⚙️ Installation & Setup

### Prerequisites

- Python 3.10 or later.
- Git installed and accessible from the terminal.
- Google Gemini API key.
- GitHub Personal Access Token (for authenticated GitHub operations).

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/YOUR_REPOSITORY.git

cd YOUR_REPOSITORY
```

### 2. Create a Virtual Environment

**Windows:**

```bash
python -m venv venv

venv\Scripts\activate
```

**Linux / macOS:**

```bash
python3 -m venv venv

source venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a `.env` file in the project root:

```env
GOOGLE_API_KEY=your_google_gemini_api_key
GITHUB_TOKEN=your_github_personal_access_token
```

Keep your `.env` file private. Never commit API keys or access tokens to GitHub.

The GitHub token should have the repository permissions required for the operations you intend to perform, including issue access and pull request creation.

### 5. Launch the Application

```bash
streamlit run app.py
```

Open the local Streamlit URL, normally:

```text
http://localhost:8501
```

---

## 🖥️ How to Use

### Option 1: Benchmark Presets

Choose **Benchmark Presets** from the workspace selector.

Select an engineering scenario, inspect its problem specification, and launch the autonomous fix pipeline.

The application currently includes three built-in scenarios:

| Benchmark                          | Focus                                            |
| ---------------------------------- | ------------------------------------------------ |
| Cross-File Business Logic Bug      | Dependency analysis and input validation         |
| Critical SQL Injection & Auth Flaw | Secure SQL queries and authentication validation |
| Financial Ledger Precision Bug     | Decimal arithmetic and overdraft protection      |

Each preset generates a temporary Git repository with buggy source files and existing tests.

### Option 2: GitHub Repository / Issue

1. Select **GitHub Repository / Issue URL**.
2. Enter a GitHub repository URL or issue URL.
3. Use **Fetch Issue** to retrieve an issue's details when an issue URL is supplied.
4. Review the issue description.
5. Configure the maximum self-healing iterations.
6. Optionally enable Draft PR creation.
7. Click **Run Autonomous Fix & Verification**.

The engine will execute its workflow and display the resulting verification status, candidate comparison, execution logs, dependency graph, and patch.

---

## 🧪 Running the End-to-End Demo

The repository includes an end-to-end demonstration that creates a temporary multi-file buggy repository.

Run:

```bash
python test_e2e_demo.py
```

The demonstration uses an inventory management example involving:

- Insufficient stock validation.
- Non-positive quantity validation.
- Cross-file function dependencies.
- Existing pytest assertions.
- Autonomous patch generation and verification.

The script invokes the actual LLM-backed pipeline, so valid API credentials and network access are required.

---

## 🛡️ Security & Reliability Considerations

The project emphasizes deterministic validation and controlled execution, but several boundaries are important.

- LLM-generated patches are treated as untrusted proposals.
- Modified Python files are checked for syntax validity.
- Recognized test-function and assertion deletions are blocked.
- Diff size is restricted.
- Failed candidate changes are rolled back.
- Pytest execution has a configurable timeout.
- API credentials should be stored in environment secrets rather than source files.

**Important:** The current Git workspace is isolated using temporary Git clones and rollback mechanisms. This is not equivalent to operating-system-level process isolation or a hardened container sandbox. Pytest executes as a subprocess under the application's operating-system permissions.

The current guardrails are not a complete defense against arbitrary malicious code, test manipulation, indirect test modifications, or every possible diff-based bypass. Repository execution should therefore be restricted to trusted projects until stronger sandbox isolation is implemented.

---

## ☁️ Deployment

The application is designed to run on Streamlit Community Cloud.

Deployment workflow:

1. Push the project to a GitHub repository.
2. Connect the repository to Streamlit Community Cloud.
3. Select `app.py` as the application entry point.
4. Configure the required environment variables in Streamlit's application secrets.
5. Deploy the application.

Required secrets:

```toml
GOOGLE_API_KEY = "your_google_gemini_api_key"
GITHUB_TOKEN = "your_github_personal_access_token"
```

Ensure that the deployed application has the necessary Git and Python dependencies.

---

## 🔮 Future Scope

Potential improvements to the current architecture include:

- Stronger container-based execution isolation.
- Multi-language AST and dependency analysis.
- More advanced repository indexing and semantic code search.
- Independent verification agents.
- Expanded anti-cheating and patch-integrity detection.
- Regression testing and coverage-aware patch evaluation.
- More sophisticated candidate ranking beyond deleted-line count.
- Persistent execution history and patch provenance.
- Benchmark suites for measuring repair accuracy and reliability.
- Human approval checkpoints before remote repository modifications.

---

## 🎯 Project Vision

The goal is to move beyond AI-assisted code completion toward autonomous, verification-driven software engineering.

The engine combines multi-agent reasoning with static analysis, deterministic guardrails, competitive patch synthesis, and real test execution to make autonomous bug resolution more accountable.

**Not just code generation. An engineering workflow that must prove its fix works.**

---

## 👩‍💻 Built For

**Zyrelyx Global AI Hackathon 2026**

Project: Autonomous SWE & Self-Healing Sandbox Engine
