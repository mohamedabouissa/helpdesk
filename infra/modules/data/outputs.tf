output "table_name" {
  value = aws_dynamodb_table.tickets.name
}

output "table_arn" {
  value = aws_dynamodb_table.tickets.arn
}

output "table_stream_arn" {
  value = aws_dynamodb_table.tickets.stream_arn
}

output "attachments_bucket" {
  value = aws_s3_bucket.attachments.bucket
}

output "attachments_bucket_arn" {
  value = aws_s3_bucket.attachments.arn
}
