output "harness_arn" { value = aws_bedrockagentcore_harness.assistant.arn }
output "harness_id" { value = aws_bedrockagentcore_harness.assistant.harness_id }
output "invoke_policy_arn" { value = aws_iam_policy.invoke.arn }
output "aws_region" { value = var.aws_region }
output "host_id" { value = try(aws_instance.host[0].id, null) }
output "host_public_ip" { value = try(aws_instance.host[0].public_ip, null) }
output "deployment_bucket" { value = try(aws_s3_bucket.deploy[0].id, null) }
