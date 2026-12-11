variable "region" {
  description = "AWS region. us-east-1 supports SES inbound email."
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Name prefix for every resource"
  type        = string
  default     = "helpdesk"
}

variable "oncall_email" {
  description = "Email of the on-call agent who receives SLA escalations and alarms"
  type        = string
}

variable "demo_users" {
  description = "Demo sign-in users: email => group (requesters or agents)"
  type        = map(string)

  validation {
    condition     = alltrue([for g in values(var.demo_users) : contains(["requesters", "agents"], g)])
    error_message = "Each user's group must be \"requesters\" or \"agents\"."
  }
}

variable "demo_password" {
  description = "Permanent password for all demo users (8+ chars, upper, lower, number, symbol)"
  type        = string
  sensitive   = true
}

variable "sla_minutes" {
  description = "Minutes until a ticket that is still Open gets escalated, by priority"
  type        = map(number)
  default = {
    P1 = 15
    P2 = 60
    P3 = 240
    P4 = 1440
  }
}

variable "enable_email_intake" {
  description = "Create the inbound email (email-to-ticket) pieces"
  type        = bool
  default     = true
}

variable "email_domain" {
  description = "Subdomain that receives help desk email. Its NS records must point to the Route 53 zone Terraform creates."
  type        = string
  default     = "help.2zcloud.net"
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for every Lambda"
  type        = number
  default     = 14
}
