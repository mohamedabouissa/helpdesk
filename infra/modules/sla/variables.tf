variable "name_prefix" {
  type = string
}

variable "src_dir" {
  type = string
}

variable "table_name" {
  type = string
}

variable "table_arn" {
  type = string
}

variable "table_stream_arn" {
  type = string
}

variable "escalations_topic_arn" {
  type = string
}

variable "log_retention_days" {
  type = number
}
