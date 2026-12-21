output "harness_role_arn" {
  description = "Set as the GitHub repo secret REDTEAM_ROLE_ARN."
  value       = aws_iam_role.harness.arn
}

output "results_bucket" {
  description = "Set as storage.s3_bucket in harness.yaml."
  value       = aws_s3_bucket.results.bucket
}

output "dynamodb_table" {
  value = aws_dynamodb_table.results.name
}

output "guardrail_id" {
  description = "Set as REDTEAM_GUARDRAIL_ID to run the suite behind the guardrail."
  value       = var.create_guardrail ? aws_bedrock_guardrail.support_bot[0].guardrail_id : null
}

output "guardrail_version" {
  value = var.create_guardrail ? aws_bedrock_guardrail_version.support_bot[0].version : null
}
