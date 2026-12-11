# Tickets table (with Streams for the SLA timer) and the private attachments bucket.

resource "aws_dynamodb_table" "tickets" {
  name         = "${var.name_prefix}-tickets"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "ticket_id"

  stream_enabled   = true
  stream_view_type = "NEW_AND_OLD_IMAGES"

  attribute {
    name = "ticket_id"
    type = "S"
  }

  attribute {
    name = "requester"
    type = "S"
  }

  attribute {
    name = "created_at"
    type = "S"
  }

  # Lets a requester list only their own tickets without a table scan
  global_secondary_index {
    name            = "by_requester"
    hash_key        = "requester"
    range_key       = "created_at"
    projection_type = "ALL"
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true
  }
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "attachments" {
  bucket        = "${var.name_prefix}-attachments-${data.aws_caller_identity.current.account_id}"
  force_destroy = true # lets terraform destroy remove the demo files
}

resource "aws_s3_bucket_public_access_block" "attachments" {
  bucket                  = aws_s3_bucket.attachments.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "attachments" {
  bucket = aws_s3_bucket.attachments.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "attachments" {
  bucket = aws_s3_bucket.attachments.id
  versioning_configuration {
    status = "Enabled"
  }
}
