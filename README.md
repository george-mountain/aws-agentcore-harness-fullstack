# AgentCore Harness Studio

A complete learning application: React + TypeScript chat, FastAPI business logic, PostgreSQL persistence, and an **AWS-native Amazon Bedrock AgentCore Harness** provisioned with Terraform.

The sample is an order-support assistant. Ask **“Check order TS-1001”**. The managed agent chooses a tool; FastAPI checks the authenticated account, queries its order, sends the result back to AWS, and streams the assistant's answer into the browser.

**Start with local demo mode below.** It exercises the same backend/tool/streaming path with deterministic simulated model events and no AWS charges. AWS mode calls the real `InvokeHarness` API; it never silently falls back to the demo.

## What is included

| Component | Implementation |
|---|---|
| Managed agent | Terraform `aws_bedrockagentcore_harness`: model, system prompt, managed semantic/summarization memory, inline business tool, optional MCP servers, explicit tool allowlist, execution limits, PUBLIC runtime network |
| Permissions | Harness execution role and separate caller policy; optional policy attachment to your existing backend role |
| Backend | FastAPI, AWS boto3 streaming adapter, inline tool handoffs, authenticated account checks, bounded concurrency, cancellation and durable run events |
| Frontend | React/TypeScript: login, conversation list, streaming chat, activity panel, reconnect and stop controls |
| Database | PostgreSQL with Alembic migrations; conversations, messages, events, runs, users and sample orders |
| Containers | Backend, frontend/Nginx, PostgreSQL, optional Caddy HTTPS proxy and Terraform runner |
| Optional AWS host | EC2 instance, instance role, SSM access, encrypted disk, private deployment bucket, optional HTTP/HTTPS ingress |

AWS operates the native Harness runtime. There is **no agent Docker image to build or upload to ECR** for this design. Your application components are Dockerized; AWS's managed Harness is configured through Terraform. This project does not deploy a custom Strands/LangGraph runtime or the older Bedrock Agents API.

This is an end-to-end starter, not a highly available production platform. It deliberately runs one backend process and one database. See [Architecture](docs/ARCHITECTURE.md) and [Validation](docs/VALIDATION.md) for its limits.

## Harness learning lab

The AWS preset now includes managed web search and web answers, AWS Knowledge and DeepWiki remote MCP servers, Browser with recordings, a sandboxed Code Interpreter, a current-time inline tool, all recommended built-ins, skills, and four managed memory strategies. Open **Explore capabilities** to try examples and inspect the deployed configuration. Tool activity and token usage are restored when reopening conversations.

See [Learning lab setup, feature coverage and teardown](docs/LEARNING_LAB.md) for Terraform settings, model options, credential providers, provider limitations, and the complete decommission procedure. Features and their resources are managed by Terraform; the local Docker database is separate.

## 1. Run the full application locally

Requirements: Docker Engine or Docker Desktop with Compose v2, Python 3.10+ for the setup script, and about 4 GB of available memory. The containers install their own Node/Python dependencies; you do not need them on your host to run the application.

From the extracted `agentcore-harness-starter` directory:

```bash
python3 scripts/init_env.py
docker compose up --build -d
docker compose ps
docker compose logs --tail=100 backend
```

Open **http://localhost:8080**. Sign in with `SEED_EMAIL` and the randomly generated `SEED_PASSWORD` from your local `.env` file. Keep that file private; it also contains the database password and JWT signing secret.

Try these requests:

- `Check order TS-1001` — shipped wireless headphones.
- `What is happening with TS-1002?` — a USB-C dock in processing.
- `Check order TS-9999` — a safe “not found for this account” result.

The activity panel shows the real FastAPI tool handoff. The **Local demo** badge makes clear that the response is simulated. Refresh the page and reopen a conversation while it is running: saved events are replayed and streaming continues. Closing the browser does not cancel a run; **Stop** requests cancellation.

Database and conversations survive `docker compose down` because they live in a named volume. `docker compose down -v` deletes that data.

## 2. Provision the native Harness on AWS

Use an AWS account/Region where native Harness is available. The supplied default is `us-east-1` with `us.amazon.nova-2-lite-v1:0`. Availability, model access, organizational policies and service quotas must allow your deployment. The screenshots' model choice is not hard-coded into this example.

Install Terraform 1.9+ and AWS CLI v2, and authenticate your deployment profile. The provider is pinned to `hashicorp/aws` **6.64.0**, which contains the native Harness resource. Keep the included lock file. Do not downgrade it to an older AgentCore-only provider.

```bash
export AWS_PROFILE=your-deployment-profile
export AWS_REGION=us-east-1
aws sso login --profile "$AWS_PROFILE"  # if this is an SSO profile
aws sts get-caller-identity
cp infra/terraform.tfvars.example infra/terraform.tfvars
```

Edit `infra/terraform.tfvars`. For a Harness with your existing application hosting, keep `create_host = false`. If you have a separate existing backend role, set `caller_role_name` to its IAM role **name**, not ARN. The deployer must be allowed to create/pass roles and provision AgentCore resources; the app's limited caller policy is not a deployment policy.

```bash
terraform -chdir=infra init
terraform -chdir=infra fmt -check
terraform -chdir=infra validate
terraform -chdir=infra plan -out=deployment.tfplan
terraform -chdir=infra apply deployment.tfplan
terraform -chdir=infra output -json | python3 scripts/configure_aws.py
```

The last command updates `.env` with the provisioned Harness ARN, Region and `AGENT_MODE=aws`. It does not copy credentials. Wait for provisioning to complete; managed memory can take several minutes.

The default uses a regional foundation-model ID. If you choose an inference profile, set `model_id` to the supported profile identifier and `model_resource_arns` to the profile ARN **and every required destination model ARN**. This is necessary for cross-Region inference permission checks.

**Model/prompt/limits/tool configuration belongs in Terraform.** FastAPI sends messages, the server-owned actor/session identifiers, and a request deadline. It does not let browser clients override IAM, the tool allowlist or the system prompt.

### Call AWS from local Docker

The identity used by the backend needs the policy printed by:

```bash
terraform -chdir=infra output -raw invoke_policy_arn
```

For IAM roles you control, `caller_role_name` attaches it. For an IAM Identity Center role, configure the permission set appropriately instead of trying to manage the AWS-reserved role directly. The backend uses the normal boto3 credential chain; no AWS credential is sent to React.

The most portable local option is short-lived exported credentials. Use a current AWS CLI v2 with `configure export-credentials` support:

```bash
# Authenticate the intended application caller profile first.
aws sso login --profile your-app-profile
eval "$(aws configure export-credentials --profile your-app-profile --format env)"
docker compose -f compose.yaml -f compose.aws-credentials.yaml up --build -d
```

The CLI command exports credentials into your current shell. The overlay passes them into Docker, without writing them to the ZIP or `.env`. They are visible to administrators of that Docker host. When they expire, re-export and rerun `up -d --force-recreate backend` with the same two Compose files.

Alternatively use `compose.aws-profile.yaml` with `AWS_CONFIG_DIR` set to your absolute `.aws` directory and `AWS_PROFILE` set. The backend runs as UID 10001; mounted profile/SSO cache files must be readable by that user. Prefer exported temporary credentials if host file ownership prevents this. Do not make your credential directory world-readable.

If the backend logs `NoCredentialsError: Unable to locate credentials`, the backend container has no AWS credentials. Setting `AGENT_MODE=aws` and `HARNESS_ARN`, or authenticating the AWS CLI on your host, does not supply credentials to Docker. The base `docker compose up` command does not include either credential overlay.

For an already authenticated default profile, run these commands in the same terminal from the project directory:

```bash
aws sts get-caller-identity --profile default
eval "$(aws configure export-credentials --profile default --format env)"
docker compose -f compose.yaml -f compose.aws-credentials.yaml up --build -d --force-recreate backend
```

Replace `default` with your application caller profile if needed. Keep using both Compose files when updating or recreating the local AWS backend; a later base-only `up` can remove its credentials. Send a new message after recreating the backend. Reconnect only replays the failed run's saved events.

Refresh the browser. The badge should read **AWS Harness**. Ask about `TS-1001`; inspect `docker compose logs -f backend` if invocation fails. An error is shown in the UI, with partial text preserved when available.

### Run Terraform in its container instead

With temporary credentials exported as above, substitute the following for the native Terraform commands. The Terraform service has a tools profile and does not run with ordinary `compose up`.

```bash
docker compose -f compose.yaml -f compose.aws-credentials.yaml build terraform
docker compose -f compose.yaml -f compose.aws-credentials.yaml run --rm -T terraform init
docker compose -f compose.yaml -f compose.aws-credentials.yaml run --rm -T terraform validate
docker compose -f compose.yaml -f compose.aws-credentials.yaml run --rm terraform plan -out=deployment.tfplan
docker compose -f compose.yaml -f compose.aws-credentials.yaml run --rm terraform apply deployment.tfplan
docker compose -f compose.yaml -f compose.aws-credentials.yaml run --rm -T terraform output -json | python3 scripts/configure_aws.py
```

The bind-mounted `infra/` directory keeps Terraform state and plans on your host. Treat them as sensitive. Configure a secured remote state backend with locking before team use; it is intentionally not bootstrapped by this sample.

## 3. Deploy the Docker application to AWS

Follow [AWS deployment instructions](docs/DEPLOY_AWS.md). Terraform can create an optional EC2 host and deployment bucket. The host uses an IAM instance profile, so **no static AWS keys** need to be copied to it. Access starts with Systems Manager port forwarding; an optional Caddy overlay supplies HTTPS for a real domain.

This path uses your existing public subnet and VPC. Terraform provisions the host and the managed Harness; deployment instructions build and start the application containers. A `terraform apply` alone does not upload/start the FastAPI and React application.

## 4. Customize and develop

- Change the managed agent instructions in `infra/system-prompt.txt`, then plan/apply.
- Replace the order implementation in `backend/app/tools.py` with your business service. Always scope queries using the authenticated run owner.
- To add a tool, define its JSON schema in `infra/harness.tf`, add its name to `allowed_tools`, implement validation/dispatch in `tools.py`, and test authorization before applying.
- Remote MCP servers are set in `mcp_servers`; the preset includes AWS Knowledge and DeepWiki. These are separate server-side tool connections; the default inline tool needs no inbound connection from AWS to FastAPI. See the learning lab guide before adding authenticated or tenant-sensitive MCP tools.
- Update your application with `docker compose up --build -d`. Back up the database before schema changes; add new Alembic revisions rather than editing a migration already applied to a live database.
- Add/reset an account with `docker compose exec backend python -m app.admin person@example.com`. Password entry is hidden. Existing sessions remain valid for up to eight hours; rotating `APP_SECRET` and recreating the backend revokes all sessions. New accounts receive no sample orders automatically.
- The seed password only creates a missing seed account. Editing it in `.env` does not reset an existing account password.

### Run checks without Docker

```bash
cd backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
cd ../frontend
npm ci
npm test
npm run build
cd ../infra
terraform init
terraform fmt -check
terraform validate
```

Tests set isolated SQLite/mock settings; they do not invoke AWS. Runtime Compose uses PostgreSQL. For native development use PostgreSQL, set backend environment variables, run `alembic upgrade head`, then `uvicorn app.main:app --port 8000`. Run `npm run dev` in `frontend`; Vite proxies `/api` to port 8000. Set `PUBLIC_ORIGIN=http://localhost:5173` for that workflow.

### Source layout

```text
backend/app/            API, auth, worker, AWS adapter, tool and account CLI
backend/migrations/     Alembic database schema
backend/tests/          Integration, SDK contract and recovery tests
frontend/src/           React application and incremental stream parser
infra/                  Native Harness, IAM and optional EC2 Terraform
scripts/                Environment setup, output wiring and source ZIP packaging
docs/                   Architecture, AWS deployment and validation notes
compose*.yaml           Local, credential and public HTTPS deployment variants
```

Build a source bundle from the latest Git commit with `python3 scripts/package.py`. This requires a Git checkout with at least one commit; commit intended source changes first. The packager uses `git archive HEAD`, so untracked credentials, Terraform state/plans, dependencies, build caches, and uncommitted edits are not copied. Never force-add ignored secrets: a committed secret would also be included in the archive.

## References

Implementation contracts were checked against the following official sources on November 17, 2026:

- [AWS native Harness getting started](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-get-started.html)
- [Harness tools and inline function results](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-tools.html)
- [Harness security and IAM](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-security.html)
- [boto3 InvokeHarness API](https://docs.aws.amazon.com/boto3/latest/reference/services/bedrock-agentcore/client/invoke_harness.html)
- [Pinned Terraform Harness resource documentation](https://github.com/hashicorp/terraform-provider-aws/blob/v6.64.0/website/docs/r/bedrockagentcore_harness.html.markdown)

## Interface design

The English interface follows the local **ArchiX Design System 261013** product kit: its original color/type tokens, white and ink surfaces, blue actions, ruled capability grid, Lucide icons, and self-hosted Inter and Chivo Mono fonts. The supplied Noto Sans JP font supports Japanese content. The UI includes capability filters/search, searchable conversation history, responsive navigation and activity drawers, Markdown responses, and a per-call activity timeline. The design tokens live in `frontend/src/archix.css`; product layouts are in `style.css` and `lab.css`.

### Image and file attachments

Use the composer paperclip, drop files onto the composer, or paste an image from the clipboard. Up to four files can be sent per message, including a message containing only attachments. Draft attachments can be removed before sending. Reopening a conversation restores unsent uploads from the last 24 hours; sent files remain with their message and can be downloaded. Deleting a conversation deletes its local attachments too.

Supported uploads: PNG, JPEG, GIF, WebP, PDF, and UTF-8 text/code files (including Markdown, CSV, JSON, Python, JavaScript, TypeScript, YAML and Terraform). Files are limited to 3 MiB each; text/code files to 100 KiB. Images are limited to 8000 pixels per side and 25 megapixels. Animated images use the first frame. Archives, audio/video, SVG and Office documents are not accepted. PDFs must be readable and unencrypted.

Nova 2 Lite supports vision, but `InvokeHarness` currently accepts text/tool content rather than native image or document blocks. The backend therefore uses Bedrock `Converse` with `attachment_model_id` (default `us.amazon.nova-2-lite-v1:0`) to inspect images, PDFs and large text files before the Harness turn. Small text files are passed directly as quoted evidence. The activity panel shows attachment reading and includes its model usage. On follow-up turns, the latest message containing attachments is inspected again against the new question, including after an AWS session reset. Attaching new files replaces that inspection set; reattach older files to inspect them again. The Harness receives a model-generated report for visual documents, so analysis can omit details and should be checked against originals. Files are not automatically copied into the remote shell workspace.

Terraform manages the additional, model-scoped `bedrock:InvokeModel` permission on the application's caller policy. Set `attachment_model_id` to a Bedrock Converse model with image/document support, apply Terraform, and run `scripts/configure_aws.py` against Terraform outputs. This can remain Nova even if the main Harness model changes. Without synchronized Terraform metadata, `ATTACHMENT_MODEL_ID` configures the reader. The application caller needs the updated policy; Harness execution-role permission alone is insufficient. No extra AWS storage or model deployment is created by uploads.

Original bytes are stored in the application's PostgreSQL database and served only after conversation ownership checks. The backend validates content, filenames, count and size; the proxy and streaming upload handler enforce body limits. Changing the main model does not send attachments to another provider. Demo mode stores images/PDFs but explicitly does not claim to analyze them. Local Docker database volumes are separate from Terraform: `terraform destroy` removes the managed AWS resources, while deleting local database data still requires an explicit `docker compose down -v` (which deletes all local conversations and files).

AWS references: [Nova 2 multimodal input](https://docs.aws.amazon.com/nova/latest/nova2-userguide/using-multimodal-models.html) and [Harness content-block API](https://docs.aws.amazon.com/bedrock-agentcore/latest/APIReference/API_HarnessContentBlock.html).

Complex runs have a configurable 15-minute overall deadline (`execution_limits.timeout_seconds`, synchronized to `RUN_TIMEOUT_SECONDS`); a completion reserve leaves roughly 14 minutes for attachment analysis and agent execution. Each AWS handoff uses the remaining time. This is a bounded learning application, not an unbounded build worker. The agent is instructed to build a runnable slice in `/mnt/session` early, preserve files and report actual verification. Code Interpreter has a separate filesystem and is intended for calculations/data experiments, not application project files. Nonzero shell exits now appear as errors in Run activity, even when the tool transport itself succeeded.

Harness `execution_limits.max_tokens` defaults to 90,000 total output tokens across model calls in one invocation, including reasoning tokens. This is separate from `model_options.max_tokens` (16,384 per model response). The larger budget allows multi-step builds but can increase usage on complex requests. Iteration, output-token, per-response token, context-window, and time limits are reported separately. The managed shell does not guarantee Node.js, npm, or Docker; generated frontend build configuration is not proof of a verified build.

When an answer has captured source files, **Download captured files (.zip)** packages exactly those saved files on demand, including for older conversations. This excludes dependency folders, uncaptured files, and existing binary archives; it does not certify that the generated project passed tests or that the full workspace was captured. The download uses the same ownership checks as individual files. It remains usable if the agent-generated ZIP exceeds the separate 1 MiB archive capture limit.
