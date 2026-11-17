locals {
  nova_reasoning_params = var.model_provider == "bedrock" && strcontains(var.model_id, "nova-2-lite") && var.nova_reasoning_effort != "disabled" ? jsonencode({
    additionalModelRequestFields = { reasoningConfig = { type = "enabled", maxReasoningEffort = var.nova_reasoning_effort } }
  }) : null
  partition            = data.aws_partition.current.partition
  account              = data.aws_caller_identity.current.account_id
  ac_prefix            = "arn:${local.partition}:bedrock-agentcore:${var.aws_region}:${local.account}"
  models               = length(var.model_resource_arns) > 0 ? var.model_resource_arns : (local.is_inference_profile ? concat([data.aws_bedrock_inference_profile.model[0].inference_profile_arn], [for model in data.aws_bedrock_inference_profile.model[0].models : model.model_arn]) : ["arn:${local.partition}:bedrock:${var.aws_region}::foundation-model/${var.model_id}"])
  is_inference_profile = var.model_provider == "bedrock" && can(regex("^(us|eu|apac|global)\\.", var.model_id))
  log_group            = "arn:${local.partition}:logs:${var.aws_region}:${local.account}:log-group:/aws/bedrock-agentcore/runtimes/*"
}
data "aws_bedrock_inference_profile" "model" {
  count                = local.is_inference_profile ? 1 : 0
  inference_profile_id = var.model_id
}
resource "aws_iam_role" "harness" {
  name_prefix = "${var.name}-agent-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow", Action = "sts:AssumeRole",
      Principal = { Service = "bedrock-agentcore.amazonaws.com" }
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account }
        ArnLike      = { "aws:SourceArn" = "${local.ac_prefix}:*" }
      }
    }]
  })
}
resource "aws_iam_role_policy" "harness" {
  role = aws_iam_role.harness.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"], Resource = local.models },
      # Managed Harness in PUBLIC network mode pulls its AWS-managed image.
      { Effect = "Allow", Action = ["ecr-public:GetAuthorizationToken"], Resource = "*" },
      { Effect = "Allow", Action = ["sts:GetServiceBearerToken"], Resource = "*" },
      { Effect = "Allow", Action = ["logs:CreateLogGroup", "logs:DescribeLogStreams"], Resource = local.log_group },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = "${local.log_group}:log-stream:*" },
      { Effect = "Allow", Action = ["logs:DescribeLogGroups", "logs:PutResourcePolicy"], Resource = "*" },
      { Effect = "Allow", Action = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"], Resource = "*" },
      {
        Effect    = "Allow", Action = "cloudwatch:PutMetricData", Resource = "*"
        Condition = { StringEquals = { "cloudwatch:namespace" = "bedrock-agentcore" } }
      },
      {
        Effect   = "Allow"
        Action   = ["bedrock-agentcore:GetWorkloadAccessToken", "bedrock-agentcore:GetWorkloadAccessTokenForJWT"]
        Resource = ["${local.ac_prefix}:workload-identity-directory/default", "${local.ac_prefix}:workload-identity-directory/default/workload-identity/harness_${var.name}-*"]
      },
      {
        Effect = "Allow"
        Action = ["bedrock-agentcore:CreateEvent", "bedrock-agentcore:DeleteEvent", "bedrock-agentcore:GetEvent", "bedrock-agentcore:ListEvents", "bedrock-agentcore:RetrieveMemoryRecords"]
        # AWS derives/abbreviates managed memory names. Scope to managed harness
        # memories in this account/Region, without a circular ARN dependency.
        Resource = "${local.ac_prefix}:memory/harness_*"
      }
    ]
  })
}
resource "aws_bedrockagentcore_harness" "assistant" {
  harness_name          = var.name
  execution_role_arn    = aws_iam_role.harness.arn
  environment_variables = var.runtime_environment_variables
  model {
    dynamic "bedrock_model_config" {
      for_each = var.model_provider == "bedrock" ? [1] : []
      content {
        model_id          = var.model_id
        api_format        = var.model_options.api_format
        max_tokens        = var.model_options.max_tokens
        temperature       = var.model_options.temperature
        top_p             = var.model_options.top_p
        additional_params = var.model_options.additional_params != null ? var.model_options.additional_params : local.nova_reasoning_params
      }
    }
    dynamic "openai_model_config" {
      for_each = var.model_provider == "openai" ? [1] : []
      content {
        model_id          = var.model_id
        api_key_arn       = local.model_key_arn
        api_format        = var.model_options.api_format
        max_tokens        = var.model_options.max_tokens
        temperature       = var.model_options.temperature
        top_p             = var.model_options.top_p
        additional_params = var.model_options.additional_params
      }
    }
    dynamic "gemini_model_config" {
      for_each = var.model_provider == "gemini" ? [1] : []
      content {
        model_id          = var.model_id
        api_key_arn       = local.model_key_arn
        max_tokens        = var.model_options.max_tokens
        temperature       = var.model_options.temperature
        top_p             = var.model_options.top_p
        top_k             = var.model_options.top_k
        additional_params = var.model_options.additional_params
      }
    }
    dynamic "litellm_model_config" {
      for_each = var.model_provider == "litellm" ? [1] : []
      content {
        model_id          = var.model_id
        api_key_arn       = local.model_key_arn
        api_base          = var.model_options.api_base
        max_tokens        = var.model_options.max_tokens
        temperature       = var.model_options.temperature
        top_p             = var.model_options.top_p
        additional_params = var.model_options.additional_params
      }
    }
  }
  system_prompt {
    text = file("${path.module}/system-prompt.txt")
  }
  memory {
    dynamic "managed_memory_configuration" {
      for_each = var.memory_options.enabled ? [1] : []
      content {
        event_expiry_duration = var.memory_options.expiry_days
        strategies            = var.memory_options.strategies
      }
    }
    dynamic "disabled" {
      for_each = var.memory_options.enabled ? [] : [1]
      content {}
    }
  }
  truncation = [{
    strategy = var.truncation_options.strategy
    config = [{
      sliding_window = var.truncation_options.strategy == "sliding_window" ? [{ messages_count = var.truncation_options.messages_count }] : null
      summarization = var.truncation_options.strategy == "summarization" ? [{
        preserve_recent_messages    = var.truncation_options.preserve_recent_messages
        summary_ratio               = var.truncation_options.summary_ratio
        summarization_system_prompt = null
      }] : null
    }]
  }]
  dynamic "skill" {
    for_each = length(var.aws_skill_paths) > 0 ? [1] : []
    content {
      aws_skills { paths = var.aws_skill_paths }
    }
  }
  dynamic "skill" {
    for_each = var.enable_lab_skill ? ["research-lab", "implementation-lab"] : []
    content {
      s3 { uri = "s3://${aws_s3_bucket.lab.id}/skills/${skill.value}/" }
    }
  }
  dynamic "skill" {
    for_each = var.git_skills
    content {
      git {
        url  = skill.value.url
        path = skill.value.path
      }
    }
  }
  dynamic "skill" {
    for_each = var.filesystem_skill_paths
    content { path = skill.value }
  }
  tool {
    name = "get_current_time"
    type = "inline_function"
    config {
      inline_function {
        description = "Get the current date and time in an IANA timezone. Call before searching for today's news or interpreting relative dates. Default timezone is Asia/Tokyo."
        input_schema = jsonencode({
          type                 = "object", properties = { timezone = { type = "string", description = "IANA timezone, for example Asia/Tokyo, Europe/London or UTC" } }
          additionalProperties = false
        })
      }
    }
  }
  dynamic "tool" {
    for_each = local.gateway_enabled ? [1] : []
    content {
      name = "research"
      type = "agentcore_gateway"
      config {
        agentcore_gateway {
          gateway_arn = aws_bedrockagentcore_gateway.research[0].gateway_arn
          outbound_auth { aws_iam = true }
        }
      }
    }
  }
  dynamic "tool" {
    for_each = var.enable_browser ? [1] : []
    content {
      name = "browser"
      type = "agentcore_browser"
      config {
        agentcore_browser { browser_arn = aws_bedrockagentcore_browser.lab[0].browser_arn }
      }
    }
  }
  dynamic "tool" {
    for_each = var.enable_code_interpreter ? [1] : []
    content {
      name = "code_interpreter"
      type = "agentcore_code_interpreter"
      config {
        agentcore_code_interpreter { code_interpreter_arn = aws_bedrockagentcore_code_interpreter.lab[0].code_interpreter_arn }
      }
    }
  }
  tool {
    name = "get_order_status"
    type = "inline_function"
    config {
      inline_function {
        description = "Look up an order belonging to the signed-in user. Ask for an order ID if missing."
        input_schema = jsonencode({
          type     = "object", properties = { order_id = { type = "string", pattern = "^TS-[0-9]{4}$" } }
          required = ["order_id"], additionalProperties = false
        })
      }
    }
  }
  dynamic "tool" {
    for_each = var.mcp_servers
    content {
      name = tool.key
      type = "remote_mcp"
      config {
        remote_mcp {
          url = tool.value.url
          headers = merge({ Accept = "application/json, text/event-stream" }, tool.value.api_key_name == null ? {} : {
            (tool.value.api_key_header) = "$${${aws_bedrockagentcore_api_key_credential_provider.lab[tool.value.api_key_name].credential_provider_arn}}"
          })
        }
      }
    }
  }
  allowed_tools = var.allow_all_tools ? ["*"] : concat(var.restricted_tool_selectors, [for key in keys(var.mcp_servers) : "@${key}"], local.gateway_enabled ? ["@research"] : [])
  environment {
    agentcore_runtime_environment {
      network_configuration {
        network_mode = var.runtime_network.mode
        dynamic "network_mode_config" {
          for_each = var.runtime_network.mode == "VPC" ? [1] : []
          content {
            subnets         = var.runtime_network.subnet_ids
            security_groups = var.runtime_network.security_groups
          }
        }
      }
      filesystem_configuration {
        session_storage { mount_path = var.session_storage_path }
      }
      lifecycle_configuration {
        idle_runtime_session_timeout = var.execution_limits.idle_session_seconds
        max_lifetime                 = var.execution_limits.session_max_seconds
      }
    }
  }
  dynamic "environment_artifact" {
    for_each = var.custom_container_uri == null ? [] : [1]
    content {
      container_configuration { container_uri = var.custom_container_uri }
    }
  }
  max_iterations  = var.execution_limits.max_iterations
  max_tokens      = var.execution_limits.max_tokens
  timeout_seconds = var.execution_limits.timeout_seconds
  depends_on      = [aws_iam_role_policy.harness, aws_iam_role_policy.lab_tools, aws_bedrockagentcore_gateway_target.research, aws_s3_object.skill]
  lifecycle {
    precondition {
      condition     = !contains(["openai", "gemini"], var.model_provider) || local.model_key_arn != null
      error_message = "External model providers need model_options.api_key_name referencing api_key_providers."
    }
    precondition {
      condition     = var.model_provider != "openai" || contains(["responses", "chat_completions"], var.model_options.api_format)
      error_message = "OpenAI requires api_format responses or chat_completions."
    }
  }
}
resource "aws_iam_policy" "invoke" {
  name_prefix = "${var.name}-invoke-"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["bedrock-agentcore:InvokeHarness", "bedrock-agentcore:InvokeAgentRuntime", "bedrock-agentcore:InvokeAgentRuntimeCommand"]
      Resource = [aws_bedrockagentcore_harness.assistant.arn]
      }, {
      Effect   = "Allow"
      Action   = ["bedrock:InvokeModel"]
      Resource = local.attachment_models
    }]
  })
}
resource "aws_iam_role_policy_attachment" "existing_caller" {
  count      = var.caller_role_name == null ? 0 : 1
  role       = var.caller_role_name
  policy_arn = aws_iam_policy.invoke.arn
}
