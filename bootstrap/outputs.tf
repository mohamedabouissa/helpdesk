output "state_bucket" {
  description = "Put this in GitHub repo variable TF_STATE_BUCKET and in infra/backend.hcl"
  value       = aws_s3_bucket.state.bucket
}

output "github_role_arn" {
  description = "Put this in GitHub repo variable AWS_ROLE_ARN"
  value       = aws_iam_role.github_deploy.arn
}
