variable "name" {
  description = "Function name"
  type        = string
}

variable "source_files" {
  description = "Files to zip: filename inside the zip => path on disk"
  type        = map(string)
}

variable "handler" {
  type    = string
  default = "handler.lambda_handler"
}

variable "policy_json" {
  description = "IAM policy for what this function may do (besides writing its own logs)"
  type        = string
}

variable "environment" {
  type    = map(string)
  default = {}
}

variable "timeout" {
  type    = number
  default = 10
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "alarm_topic_arn" {
  description = "SNS topic that receives the error alarm"
  type        = string
}
