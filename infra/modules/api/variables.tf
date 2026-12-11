variable "name_prefix" {
  type = string
}

variable "src_dir" {
  description = "Path to the src folder with the Lambda code"
  type        = string
}

variable "table_name" {
  type = string
}

variable "table_arn" {
  type = string
}

variable "attachments_bucket" {
  type = string
}

variable "attachments_bucket_arn" {
  type = string
}

variable "updates_topic_arn" {
  type = string
}

variable "alarm_topic_arn" {
  type = string
}

variable "issuer_url" {
  type = string
}

variable "client_id" {
  type = string
}

variable "sla_minutes" {
  type = map(number)
}

variable "allowed_origins" {
  description = "Browser origins allowed to call the API (CORS)"
  type        = list(string)
}

variable "log_retention_days" {
  type = number
}
