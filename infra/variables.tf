variable "aws_region" {
  type    = string
  default = "us-east-1"
}
variable "name" {
  type    = string
  default = "harness_studio"
  validation {
    condition     = can(regex("^[A-Za-z][A-Za-z0-9_]{0,19}$", var.name))
    error_message = "Use 1-20 letters, numbers or underscores, beginning with a letter."
  }
}
variable "model_id" {
  type    = string
  default = "us.amazon.nova-2-lite-v1:0"
}
variable "model_resource_arns" {
  type        = list(string)
  default     = []
  description = "For inference profiles, supply the profile ARN and all destination model ARNs. Empty defaults to one regional foundation-model ARN."
}
variable "caller_role_name" {
  type        = string
  default     = null
  description = "Optional existing IAM role to receive invoke permissions for local AWS access."
}
variable "mcp_servers" {
  type = map(object({
    url            = string
    api_key_name   = optional(string)
    api_key_header = optional(string, "x-api-key")
  }))
  default = {
    aws_knowledge = { url = "https://knowledge-mcp.global.api.aws" }
    deepwiki      = { url = "https://mcp.deepwiki.com/mcp" }
  }
  description = "Remote MCP servers. Optional api_key_name references a Terraform-owned Identity provider; never put secrets in URLs."
  validation {
    condition     = alltrue([for server in var.mcp_servers : startswith(server.url, "https://")])
    error_message = "MCP endpoints must use HTTPS."
  }
}
variable "create_host" {
  type    = bool
  default = false
}
variable "vpc_id" {
  type    = string
  default = null
}
variable "public_subnet_id" {
  type        = string
  default     = null
  description = "Existing subnet with an internet gateway route, required when create_host=true."
}
variable "instance_type" {
  type    = string
  default = "t3.medium"
}
variable "publish_https" {
  type        = bool
  default     = false
  description = "Explicitly allow internet TCP 80/443 to the optional host for the Caddy deployment."
}
