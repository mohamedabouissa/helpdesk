variable "name_prefix" {
  type = string
}

variable "oncall_email" {
  type = string
}

variable "requester_emails" {
  type = list(string)
}
