# AgentCore Harness Studio

An end-to-end learning application built on **AWS Bedrock AgentCore Managed Harness**, with a React/TypeScript frontend, FastAPI backend, PostgreSQL database, and Terraform infrastructure.

- Streaming chat with Markdown, code highlighting, conversation management, and tool activity.
- Web search, remote MCP servers, Browser, Code Interpreter, skills, and managed memory.
- Image/file uploads, clipboard image paste, and generated-file downloads.

## Architecture

AWS mode is shown below. In local demo mode, a simulated Harness replaces AWS execution. Dashed connections represent configuration and permissions.

### Application and agent

```mermaid
flowchart TB
    UI["Browser<br/>React + TypeScript"]

    subgraph APP["Application — Docker Compose"]
        WEB["Nginx<br/>Frontend assets and API proxy"]
        API["FastAPI<br/>Authentication, run worker, inline tools"]
        DB[("PostgreSQL<br/>Users, orders, conversations, run events,<br/>uploads and captured files")]
        WEB <-->|"API requests and streamed events"| API
        API <-->|"Persist and retrieve"| DB
    end

    subgraph AWS["AWS managed services"]
        HARNESS["AgentCore Managed Harness<br/>Agent loop and session workspace"]
        MODEL["Amazon Bedrock<br/>Nova 2 Lite"]
        MEMORY[("AgentCore Memory<br/>Conversation context and long-term memory")]
        IAM["IAM<br/>Application caller policy and execution roles"]
        HARNESS <-->|"Model inference"| MODEL
        HARNESS <-->|"Store and recall"| MEMORY
        IAM -.-> HARNESS
    end

    UI <-->|"Chat, uploads and downloads"| WEB
    API <--> HARNESS
    API <-->|"Converse: image and PDF analysis"| MODEL
    IAM -. "Authorize AWS calls" .-> API

    TF["Terraform"]
    TF -. "Configure agent, memory and tools" .-> HARNESS
    TF -. "Provision permissions" .-> IAM
    TF -. "Outputs synchronized to .env" .-> API
```

FastAPI calls `InvokeHarness` and streams replies to the browser. Order lookups and the clock tool execute in FastAPI through streamed tool handoffs. Image/PDF analysis supplies extracted context to the Harness.

### Harness tools and storage

```mermaid
flowchart LR
    HARNESS["AgentCore Managed Harness"]

    GATEWAY["AgentCore Gateway<br/>Web Search and Web Answer"]
    BROWSER["AgentCore Browser"]
    CODE["Code Interpreter<br/>Isolated sandbox"]
    WORKSPACE["Built-in tools<br/>Shell, files, planning and subagents<br/>Session workspace: /mnt/session"]
    SKILLS[("Private S3 lab bucket<br/>Skills prefix")]
    RECORDINGS[("Private S3 lab bucket<br/>Browser recordings prefix")]
    LOGS["CloudWatch and X-Ray<br/>Logs, metrics and traces"]

    MCP["Remote MCP services<br/>AWS Knowledge and DeepWiki"]
    SITES["Public websites"]
    SEARCH["Public search sources"]

    HARNESS <-->|"Research"| GATEWAY
    GATEWAY <-->|"Search and answers"| SEARCH
    HARNESS <-->|"Remote tools"| MCP
    HARNESS <-->|"Browse"| BROWSER
    BROWSER <-->|"Read websites"| SITES
    BROWSER -->|"Save recordings"| RECORDINGS
    HARNESS <-->|"Run calculations and code"| CODE
    HARNESS <-->|"Build projects and use files"| WORKSPACE
    HARNESS -->|"Load skills"| SKILLS
    HARNESS -->|"Telemetry"| LOGS
```

Terraform configures these AWS capabilities and the connections to external MCP services. Code Interpreter and the Harness session workspace have separate filesystems. FastAPI captures supported project files from the Harness workspace and stores them in PostgreSQL for authenticated downloads.

## Prerequisites

- Docker Engine or Docker Desktop with Compose v2.
- Python 3.10+ for the setup scripts.
- For AWS mode: Terraform 1.9+, AWS CLI v2, and an AWS account with AgentCore Harness and model access.

Run the commands below from the repository root in Bash or Zsh.

## Run locally

```bash
python3 scripts/init_env.py
docker compose up --build -d --wait
```

Open **http://localhost:8080** and sign in using `SEED_EMAIL` and `SEED_PASSWORD` from the generated `.env` file.

The application starts in **Local demo** mode with simulated responses and no AWS usage. Try **“Check order TS-1001”** to verify the chat and backend tool flow. Follow the next section to enable the real agent and connected tools.

The setup script creates `.env` only once. On subsequent starts, run the Docker Compose command directly. Database migrations run automatically.

## Enable AWS mode

This setup runs the application locally and provisions the managed agent and its tools on AWS. AWS usage incurs charges. The default configuration uses **`us-east-1`** and **Amazon Nova 2 Lite** (`us.amazon.nova-2-lite-v1:0`).

### 1. Authenticate and configure

Configure an AWS CLI profile with permission to provision AgentCore resources and create/pass IAM roles. Replace `your-profile` below with its name:

```bash
export AWS_PROFILE=your-profile
export AWS_REGION=us-east-1
aws sts get-caller-identity
cp infra/terraform.tfvars.example infra/terraform.tfvars
```

For an SSO profile, run `aws sso login --profile "$AWS_PROFILE"` before the identity check.

Review `infra/terraform.tfvars`. Keep `create_host = false` for this local application setup; it is already the default. The example enables the learning tools and remote MCP servers.

### 2. Provision the Harness

```bash
terraform -chdir=infra init
terraform -chdir=infra validate
terraform -chdir=infra plan -out=deployment.tfplan
terraform -chdir=infra apply deployment.tfplan
terraform -chdir=infra output -json | python3 scripts/configure_aws.py
```

Provisioning can take several minutes. The final command updates `.env` with AWS mode, the Harness ARN, and the deployed capability settings. Keep the included Terraform provider lock file.

The backend identity must have the invocation permissions defined by this policy:

```bash
terraform -chdir=infra output -raw invoke_policy_arn
```

Set `caller_role_name` in `terraform.tfvars` to attach that policy to an existing IAM role. For IAM Identity Center, grant the equivalent permissions through its permission set. The policy covers both Harness invocation and attachment analysis.

### 3. Start the application with AWS credentials

Export temporary credentials from your authenticated profile and pass them to the backend container:

```bash
eval "$(aws configure export-credentials --profile "$AWS_PROFILE" --format env)"
docker compose -f compose.yaml -f compose.aws-credentials.yaml up --build -d --wait
```

Refresh **http://localhost:8080**. The badge should read **AWS Harness**. Open **Explore capabilities** or try:

- “Find three recent AI news stories and include source links.”
- “Use AWS Knowledge MCP to explain AgentCore Memory.”
- “Check order TS-1001.”

Use the paperclip, drag-and-drop, or clipboard paste to attach images, PDFs, and text/code files. Each message supports up to four files, 3 MiB each; text/code files are limited to 100 KiB. Visual analysis requires AWS mode.

**Keep using both Compose files in AWS mode.** When credentials expire, repeat the export command, then recreate the backend:

```bash
docker compose -f compose.yaml -f compose.aws-credentials.yaml up -d --force-recreate --wait backend
```

## Configuration

| Setting | Location |
|---|---|
| Models, tools, MCP servers, memory, and execution limits | [infra/terraform.tfvars.example](infra/terraform.tfvars.example), copied to `infra/terraform.tfvars` |
| Agent instructions | [infra/system-prompt.txt](infra/system-prompt.txt) |
| Backend business tools | [backend/app/tools.py](backend/app/tools.py) |
| Local credentials and application settings | `.env`, generated from [.env.example](.env.example) |

After Terraform changes, run plan/apply, synchronize outputs with `scripts/configure_aws.py`, and recreate the backend with the credential overlay.

This is a single-backend learning application. Runs default to a 15-minute deadline and a 90,000-token output budget. Generated projects may require local verification; Node.js and Docker are not guaranteed in the managed execution environment.

Keep `.env`, AWS credentials, and Terraform state/plans private. They are excluded by `.gitignore`. Preserve your Terraform state until the AWS resources are decommissioned.

## Troubleshooting

Inspect service status and backend logs:

```bash
docker compose ps
docker compose logs --tail=100 backend
```

| Issue | Action |
|---|---|
| Missing or expired AWS credentials | Export fresh credentials and recreate the backend using both Compose files. Host authentication alone does not supply credentials to Docker. |
| AWS access denied | Check the backend invocation policy, Harness execution-role permissions, and model access. |
| Run stopped | Inspect the error and tool activity. Break large requests into smaller steps; reloading a conversation does not rerun failed work. |
| Login fails after editing `.env` | The seed password only creates a new account. Reset an existing account with the command below. |

```bash
docker compose exec backend python -m app.admin demo@example.com
```

## Tests

For development checks, use Python 3.12 and Node.js 22:

```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
(cd backend && .venv/bin/python -m pytest -q)
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
```

Backend tests use isolated SQLite storage and mocked AWS calls.

## Stop and remove resources

Stop local containers while retaining conversations and uploaded files:

```bash
docker compose down
```

Remove the AWS resources using the deployment profile and the original Terraform state:

```bash
terraform -chdir=infra destroy
```

The default lab configuration allows Terraform to delete the lab bucket and its contents. Review the destruction plan before confirming.

To also **permanently delete local conversations, uploads, and saved files**:

```bash
docker compose down -v
```
