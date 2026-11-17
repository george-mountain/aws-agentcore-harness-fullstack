output "lab_bucket" { value = aws_s3_bucket.lab.id }
output "research_gateway_url" { value = try(aws_bedrockagentcore_gateway.research[0].gateway_url, null) }
output "browser_id" { value = try(aws_bedrockagentcore_browser.lab[0].browser_id, null) }
output "code_interpreter_id" { value = try(aws_bedrockagentcore_code_interpreter.lab[0].code_interpreter_id, null) }
output "lab_config" {
  value = {
    model                = { provider = var.model_provider, id = var.model_id }
    attachments          = { model_id = var.attachment_model_id, max_files = 4, max_file_bytes = 3145728, max_text_bytes = 102400 }
    limits               = var.execution_limits
    memory               = var.memory_options
    truncation           = var.truncation_options
    network              = var.runtime_network.mode
    session_storage_path = var.session_storage_path
    all_tools            = var.allow_all_tools
    capabilities = concat([
      { id = "attachments", title = "Images & files", enabled = true, execution = "Bedrock Converse + FastAPI", description = "Attach or paste images, PDFs, text and code. Nova inspects visual documents and passes their analysis into the Harness. Originals remain downloadable in your conversation.", prompt = "Help me analyze an image or document. I will attach it using the paperclip." },
      { id = "orders", title = "Business tools", enabled = true, execution = "FastAPI", description = "Account-scoped order lookup with a client-side tool handoff.", prompt = "Check order TS-1001 using the order tool." },
      { id = "time", title = "Current date & time", enabled = true, execution = "FastAPI", description = "Resolve today's date and timezone before current research.", prompt = "What date and time is it in Tokyo and London? Use the clock tool." },
      { id = "web_search", title = "Web search", enabled = var.enable_web_search, execution = "AgentCore Gateway", description = "AWS-managed search with source links and date filters.", prompt = "Find three AI news stories published today. Check today's date first and cite sources; if fewer than three are available, say so." },
      { id = "web_answer", title = "Web answers", enabled = var.enable_web_answer, execution = "AgentCore Gateway", description = "Managed research answers with citations.", prompt = "Use WebAnswer to compare current serverless container options on AWS, with sources." },
      { id = "browser", title = "Browser", enabled = var.enable_browser, execution = "AgentCore Browser", description = "Read public websites in a managed browser. Recordings stay in the lab bucket.", prompt = "Use the browser to visit https://example.com and tell me the page heading." },
      { id = "code", title = "Code & data", enabled = var.enable_code_interpreter, execution = "AgentCore Code Interpreter", description = "Run calculations and code in a sandbox.", prompt = "Use code interpreter to calculate the mean, median and standard deviation of 12, 18, 21, 25, 44." },
      { id = "workspace", title = "Files & shell", enabled = var.allow_all_tools, execution = "Harness session", description = "Create and inspect files inside the isolated session workspace.", prompt = "Create a small CSV of five fictional products in the session workspace, read it back and calculate the total price. Do not access AWS APIs." },
      { id = "planning", title = "Planning & subagents", enabled = var.allow_all_tools, execution = "Harness session", description = "Plan multi-step work and delegate independent research when useful.", prompt = "Use subagents to compare FastAPI and Flask from their public documentation. Combine the findings in a short table with sources." },
      { id = "skills", title = "Skills", enabled = var.enable_lab_skill || length(var.aws_skill_paths) + length(var.git_skills) + length(var.filesystem_skill_paths) > 0, execution = "Harness session", description = "Research and implementation skills from Terraform-managed S3, including a FastAPI/FastMCP project with protocol tests. AWS Toolkit, Git and filesystem sources are also configurable.", prompt = "Load the implementation-lab skill, create its FastAPI/FastMCP example, and run the protocol tests. Show the code and actual test outcome." },
      { id = "memory", title = "Memory", enabled = var.memory_options.enabled, execution = "AgentCore Memory", description = "Semantic facts, summaries, preferences and episodes, scoped to your account.", prompt = "Remember that I prefer concise Python examples and tables for comparisons." }
      ], [for name, server in var.mcp_servers : {
        id          = "mcp_${name}", title = replace(name, "_", " "), enabled = true, execution = "Remote MCP",
        description = "Tools from ${name}, executed by the remote MCP service.",
        prompt      = name == "aws_knowledge" ? "Use AWS Knowledge to explain AgentCore Gateway with links to current AWS documentation." : name == "deepwiki" ? "Use DeepWiki to explain the architecture of the public fastapi/fastapi repository." : "Use ${name} to demonstrate one of its read-only capabilities."
    }])
    provider_limitations = [
      "Lifecycle hooks are supported by AWS but are not configurable in the pinned Terraform Harness resource.",
      "Harness messages are text-only. Images and PDFs are analyzed through Bedrock Converse before the Harness turn; browser live view is not embedded in chat.",
      "External MCP services and public model endpoints are not owned or deleted by this Terraform stack."
    ]
  }
}
