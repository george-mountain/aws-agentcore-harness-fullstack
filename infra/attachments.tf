variable "attachment_model_id" {
  description = "Bedrock Converse model for image/PDF attachment analysis. Must support images and documents; independent of the Harness text model."
  type        = string
  default     = "us.amazon.nova-2-lite-v1:0"
}

locals {
  attachment_is_profile = can(regex("^(us|eu|apac|global)\\.", var.attachment_model_id))
  attachment_models = local.attachment_is_profile ? concat(
    [data.aws_bedrock_inference_profile.attachments[0].inference_profile_arn],
    [for model in data.aws_bedrock_inference_profile.attachments[0].models : model.model_arn]
  ) : ["arn:${local.partition}:bedrock:${var.aws_region}::foundation-model/${var.attachment_model_id}"]
}

data "aws_bedrock_inference_profile" "attachments" {
  count                = local.attachment_is_profile ? 1 : 0
  inference_profile_id = var.attachment_model_id
}
