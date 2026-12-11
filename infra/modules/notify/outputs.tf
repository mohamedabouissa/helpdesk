output "escalations_topic_arn" {
  value = aws_sns_topic.escalations.arn
}

output "updates_topic_arn" {
  value = aws_sns_topic.updates.arn
}
