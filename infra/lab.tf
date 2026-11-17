locals {
  implementation_skill_content = join("\n\n", concat(
    [file("${path.module}/skills/implementation-lab/SKILL.md")],
    [for name in ["main.py", "requirements.txt", "test_main.py", "run_tests.py"] :
      "### Exact reference file: ${name}\n\n```${endswith(name, ".py") ? "python" : "text"}\n${file("${path.module}/skills/implementation-lab/examples/fastapi-mcp/${name}")}```"
    ]
  ))
  gateway_enabled = var.enable_web_search || var.enable_web_answer
  connectors = merge(
    var.enable_web_search ? { "web-search" = { operation = "WebSearch", action = "InvokeWebSearch", version = var.web_search_connector_version } } : {},
    var.enable_web_answer ? { "web-answer" = { operation = "WebAnswer", action = "InvokeWebAnswer", version = null } } : {}
  )
  api_key_names = nonsensitive(toset(keys(var.api_key_providers)))
  model_key_arn = var.model_options.api_key_name == null ? null : aws_bedrockagentcore_api_key_credential_provider.lab[var.model_options.api_key_name].credential_provider_arn
}

resource "aws_bedrockagentcore_api_key_credential_provider" "lab" {
  for_each = local.api_key_names
  name     = "${var.name}-${each.key}"
  api_key  = var.api_key_providers[each.key]
}

resource "aws_s3_bucket" "lab" {
  bucket_prefix = "${replace(var.name, "_", "-")}-lab-"
  force_destroy = var.lab_force_destroy
}

resource "aws_s3_bucket_public_access_block" "lab" {
  bucket                  = aws_s3_bucket.lab.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lab" {
  bucket = aws_s3_bucket.lab.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_policy" "lab" {
  bucket = aws_s3_bucket.lab.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Deny", Principal = "*", Action = "s3:*"
    Resource  = [aws_s3_bucket.lab.arn, "${aws_s3_bucket.lab.arn}/*"]
    Condition = { Bool = { "aws:SecureTransport" = "false" } }
  }] })
}

resource "aws_s3_object" "skill" {
  for_each     = var.enable_lab_skill ? fileset("${path.module}/skills", "**/*") : toset([])
  bucket       = aws_s3_bucket.lab.id
  key          = "skills/${each.key}"
  source       = each.key == "implementation-lab/SKILL.md" ? null : "${path.module}/skills/${each.key}"
  content      = each.key == "implementation-lab/SKILL.md" ? local.implementation_skill_content : null
  source_hash  = each.key == "implementation-lab/SKILL.md" ? md5(local.implementation_skill_content) : filemd5("${path.module}/skills/${each.key}")
  content_type = endswith(each.key, ".md") ? "text/markdown" : "text/plain"
}

resource "aws_iam_role" "browser" {
  count       = var.enable_browser ? 1 : 0
  name_prefix = "${var.name}-browser-"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Allow", Action = "sts:AssumeRole", Principal = { Service = "bedrock-agentcore.amazonaws.com" }
    Condition = { StringEquals = { "aws:SourceAccount" = local.account } }
  }] })
}

resource "aws_iam_role_policy" "browser_recording" {
  count = var.enable_browser && var.enable_browser_recording ? 1 : 0
  role  = aws_iam_role.browser[0].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["s3:PutObject", "s3:GetObject", "s3:ListMultipartUploadParts", "s3:AbortMultipartUpload"], Resource = "${aws_s3_bucket.lab.arn}/browser-recordings/*" },
    { Effect = "Allow", Action = ["s3:GetBucketLocation", "s3:ListBucket"], Resource = aws_s3_bucket.lab.arn }
  ] })
}

resource "aws_bedrockagentcore_browser" "lab" {
  count              = var.enable_browser ? 1 : 0
  name               = "${var.name}_browser"
  execution_role_arn = aws_iam_role.browser[0].arn
  network_configuration { network_mode = "PUBLIC" }
  recording {
    enabled = var.enable_browser_recording
    dynamic "s3_location" {
      for_each = var.enable_browser_recording ? [1] : []
      content {
        bucket = aws_s3_bucket.lab.id
        prefix = "browser-recordings"
      }
    }
  }
  depends_on = [aws_iam_role_policy.browser_recording]
}

resource "aws_bedrockagentcore_code_interpreter" "lab" {
  count = var.enable_code_interpreter ? 1 : 0
  name  = "${var.name}_code"
  network_configuration { network_mode = "SANDBOX" }
}

resource "aws_iam_role" "gateway" {
  count       = local.gateway_enabled ? 1 : 0
  name_prefix = "${var.name}-search-"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect    = "Allow", Action = "sts:AssumeRole", Principal = { Service = "bedrock-agentcore.amazonaws.com" }
    Condition = { StringEquals = { "aws:SourceAccount" = local.account } }
  }] })
}

resource "aws_bedrockagentcore_gateway" "research" {
  count           = local.gateway_enabled ? 1 : 0
  name            = "${replace(var.name, "_", "-")}-research"
  role_arn        = aws_iam_role.gateway[0].arn
  authorizer_type = "AWS_IAM"
  protocol_type   = "MCP"
}

resource "aws_iam_role_policy" "gateway" {
  count = local.gateway_enabled ? 1 : 0
  role  = aws_iam_role.gateway[0].id
  policy = jsonencode({ Version = "2012-10-17", Statement = concat([
    { Effect = "Allow", Action = ["bedrock-agentcore:InvokeGateway"], Resource = aws_bedrockagentcore_gateway.research[0].gateway_arn }
    ], [for name, connector in local.connectors : {
      Effect = "Allow", Action = ["bedrock-agentcore:${connector.action}"], Resource = "arn:${local.partition}:bedrock-agentcore:${var.aws_region}:aws:tool/${name}.v1"
  }]) })
}

resource "aws_bedrockagentcore_gateway_target" "research" {
  for_each           = local.connectors
  name               = each.key
  gateway_identifier = aws_bedrockagentcore_gateway.research[0].gateway_id
  credential_provider_configuration {
    gateway_iam_role {}
  }
  target_configuration {
    mcp {
      connector {
        source {
          connector_id = each.key
          version      = each.value.version
        }
        configuration {
          name             = each.value.operation
          parameter_values = jsonencode({})
        }
      }
    }
  }
  depends_on = [aws_iam_role_policy.gateway]
}

resource "aws_iam_role_policy" "lab_tools" {
  role = aws_iam_role.harness.id
  policy = jsonencode({ Version = "2012-10-17", Statement = concat(
    [{ Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.lab.arn}/skills/*" },
    { Effect = "Allow", Action = ["s3:ListBucket"], Resource = aws_s3_bucket.lab.arn, Condition = { StringLike = { "s3:prefix" = ["skills/*"] } } }],
    var.enable_browser ? [{ Effect = "Allow", Action = ["bedrock-agentcore:StartBrowserSession", "bedrock-agentcore:StopBrowserSession", "bedrock-agentcore:GetBrowserSession", "bedrock-agentcore:ListBrowserSessions", "bedrock-agentcore:UpdateBrowserStream", "bedrock-agentcore:ConnectBrowserAutomationStream", "bedrock-agentcore:ConnectBrowserLiveViewStream"], Resource = aws_bedrockagentcore_browser.lab[0].browser_arn }] : [],
    var.enable_code_interpreter ? [{ Effect = "Allow", Action = ["bedrock-agentcore:StartCodeInterpreterSession", "bedrock-agentcore:StopCodeInterpreterSession", "bedrock-agentcore:GetCodeInterpreterSession", "bedrock-agentcore:ListCodeInterpreterSessions", "bedrock-agentcore:InvokeCodeInterpreter"], Resource = aws_bedrockagentcore_code_interpreter.lab[0].code_interpreter_arn }] : [],
    local.gateway_enabled ? [{ Effect = "Allow", Action = ["bedrock-agentcore:InvokeGateway"], Resource = aws_bedrockagentcore_gateway.research[0].gateway_arn }] : [],
    length(local.api_key_names) > 0 ? [
      { Effect = "Allow", Action = ["bedrock-agentcore:GetResourceApiKey"], Resource = concat(["${local.ac_prefix}:token-vault/default"], [for key in aws_bedrockagentcore_api_key_credential_provider.lab : key.credential_provider_arn]) },
      { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = [for key in aws_bedrockagentcore_api_key_credential_provider.lab : key.api_key_secret_arn] }
    ] : []
  ) })
}

resource "aws_cloudwatch_log_group" "harness" {
  name              = "/aws/bedrock-agentcore/runtimes/${aws_bedrockagentcore_harness.assistant.environment[0].agentcore_runtime_environment[0].agent_runtime_id}-DEFAULT"
  retention_in_days = var.log_retention_days
}
