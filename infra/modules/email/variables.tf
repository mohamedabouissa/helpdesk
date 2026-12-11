variable "name_prefix" {
  type = string
}

variable "domain" {
  description = "Subdomain that receives email, e.g. help.2zcloud.net"
  type        = string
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

variable "sla_minutes" {
  type = map(number)
}

variable "alarm_topic_arn" {
  type = string
}

variable "log_retention_days" {
  type = number
}
