variable "enable_web_search" {
  type        = bool
  default     = true
  description = "Provision an IAM-authenticated Gateway with the AWS Web Search connector."
}

variable "enable_web_answer" {
  type        = bool
  default     = true
  description = "Add the AWS Web Answer connector; currently supported in us-east-1."
  validation {
    condition     = !var.enable_web_answer || var.aws_region == "us-east-1"
    error_message = "Web Answer requires us-east-1; disable it in other Regions."
  }
}

variable "web_search_connector_version" {
  type    = string
  default = "1.2.0"
}

variable "enable_browser" {
  type    = bool
  default = true
}

variable "enable_browser_recording" {
  type    = bool
  default = true
}

variable "enable_code_interpreter" {
  type    = bool
  default = true
}

variable "enable_lab_skill" {
  type    = bool
  default = true
}

variable "aws_skill_paths" {
  type        = list(string)
  default     = ["core-skills/aws-cdk", "core-skills/aws-serverless"]
  description = "AWS Toolkit skill patterns. Empty disables AWS skills. Skills do not grant AWS API permissions."
}

variable "git_skills" {
  type        = list(object({ url = string, path = optional(string) }))
  default     = []
  description = "Public HTTPS Git skill sources; only use repositories you trust."
  validation {
    condition     = alltrue([for source in var.git_skills : startswith(source.url, "https://")])
    error_message = "Git skill URLs must use HTTPS."
  }
}

variable "filesystem_skill_paths" {
  type    = list(string)
  default = []
}

variable "allow_all_tools" {
  type        = bool
  default     = true
  description = "Learning preset: enable configured tools and AWS's recommended built-ins, including shell, files, planning, web fetch and subagents."
}

variable "restricted_tool_selectors" {
  type        = list(string)
  default     = ["web_fetch", "read", "retrieve_context", "todo_write"]
  description = "Used only when allow_all_tools=false. Verify inline tool discovery when restricting selectors."
}

variable "lab_force_destroy" {
  type        = bool
  default     = true
  description = "Delete lab skill files and browser recordings with terraform destroy. Turn off to require manual backup/emptying."
}

variable "log_retention_days" {
  type    = number
  default = 7
}

variable "model_provider" {
  type    = string
  default = "bedrock"
  validation {
    condition     = contains(["bedrock", "openai", "gemini", "litellm"], var.model_provider)
    error_message = "Choose bedrock, openai, gemini or litellm."
  }
}

variable "model_options" {
  type = object({
    api_format        = optional(string, "converse_stream")
    max_tokens        = optional(number, 16384)
    temperature       = optional(number)
    top_p             = optional(number)
    top_k             = optional(number)
    additional_params = optional(string)
    api_base          = optional(string)
    api_key_name      = optional(string)
  })
  default = {}
}

variable "nova_reasoning_effort" {
  type        = string
  default     = "medium"
  description = "Reasoning effort for Nova 2 Lite coding and multi-step tasks; ignored for other models or explicit additional_params."
  validation {
    condition     = contains(["disabled", "low", "medium", "high"], var.nova_reasoning_effort)
    error_message = "Choose disabled, low, medium or high."
  }
}

variable "api_key_providers" {
  type        = map(string)
  default     = {}
  sensitive   = true
  description = "Optional AgentCore Identity API keys for external models/MCP; supplied through TF_VAR_api_key_providers. Terraform state is sensitive."
}

variable "memory_options" {
  type = object({
    enabled     = optional(bool, true)
    expiry_days = optional(number, 7)
    strategies  = optional(set(string), ["SEMANTIC", "SUMMARIZATION", "USER_PREFERENCE", "EPISODIC"])
  })
  default = {}
  validation {
    condition     = var.memory_options.expiry_days >= 3 && var.memory_options.expiry_days <= 365 && alltrue([for strategy in var.memory_options.strategies : contains(["SEMANTIC", "SUMMARIZATION", "USER_PREFERENCE", "EPISODIC"], strategy)])
    error_message = "Memory retention must be 3-365 days and use supported managed strategies."
  }
}

variable "execution_limits" {
  type = object({
    max_iterations       = optional(number, 40)
    max_tokens           = optional(number, 90000)
    timeout_seconds      = optional(number, 900)
    idle_session_seconds = optional(number, 900)
    session_max_seconds  = optional(number, 3600)
  })
  default = {}
  validation {
    condition     = var.execution_limits.timeout_seconds >= 1 && var.execution_limits.timeout_seconds <= 900 && var.execution_limits.max_iterations >= 1 && var.execution_limits.max_tokens >= 1 && var.execution_limits.idle_session_seconds >= 60 && var.execution_limits.session_max_seconds >= var.execution_limits.idle_session_seconds
    error_message = "Use positive limits, a 1-900 second app deadline, and a session lifetime at least as long as its idle timeout (minimum 60 seconds)."
  }
}

variable "truncation_options" {
  type = object({
    strategy                 = optional(string, "summarization")
    messages_count           = optional(number, 40)
    preserve_recent_messages = optional(number, 10)
    summary_ratio            = optional(number, 0.3)
  })
  default = {}
  validation {
    condition     = contains(["sliding_window", "summarization"], var.truncation_options.strategy)
    error_message = "Choose sliding_window or summarization."
  }
}

variable "runtime_network" {
  type = object({
    mode            = optional(string, "PUBLIC")
    subnet_ids      = optional(set(string), [])
    security_groups = optional(set(string), [])
  })
  default = {}
  validation {
    condition     = contains(["PUBLIC", "VPC"], var.runtime_network.mode) && (var.runtime_network.mode != "VPC" || (length(var.runtime_network.subnet_ids) > 0 && length(var.runtime_network.security_groups) > 0))
    error_message = "VPC mode requires subnet IDs and security groups with egress for the enabled tools."
  }
}

variable "session_storage_path" {
  type    = string
  default = "/mnt/session"
}

variable "runtime_environment_variables" {
  type        = map(string)
  default     = {}
  description = "Non-secret runtime environment settings. Never place application or provider credentials here."
}

variable "custom_container_uri" {
  type        = string
  default     = null
  description = "Optional existing compatible Harness image; its repository is externally managed."
}
