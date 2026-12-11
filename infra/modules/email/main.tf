# Email-to-ticket on a delegated subdomain (help.2zcloud.net):
#   Route 53 zone for the subdomain (you add its 4 NS records at Namecheap, once)
#   SES domain identity + MX record -> SES receipt rule -> raw email saved to S3 -> Email Lambda creates a ticket
# The parent domain's Microsoft 365 email is not touched.

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

resource "aws_route53_zone" "this" {
  name          = var.domain
  force_destroy = true
}

# ---------- SES domain verification ----------
resource "aws_ses_domain_identity" "this" {
  domain = var.domain
}

resource "aws_route53_record" "ses_verification" {
  zone_id = aws_route53_zone.this.zone_id
  name    = "_amazonses.${var.domain}"
  type    = "TXT"
  ttl     = 300
  records = [aws_ses_domain_identity.this.verification_token]
}

resource "aws_ses_domain_dkim" "this" {
  domain = aws_ses_domain_identity.this.domain
}

resource "aws_route53_record" "dkim" {
  count   = 3
  zone_id = aws_route53_zone.this.zone_id
  name    = "${aws_ses_domain_dkim.this.dkim_tokens[count.index]}._domainkey.${var.domain}"
  type    = "CNAME"
  ttl     = 300
  records = ["${aws_ses_domain_dkim.this.dkim_tokens[count.index]}.dkim.amazonses.com"]
}

resource "aws_route53_record" "mx" {
  zone_id = aws_route53_zone.this.zone_id
  name    = var.domain
  type    = "MX"
  ttl     = 300
  records = ["10 inbound-smtp.${data.aws_region.current.name}.amazonaws.com"]
}

# ---------- Bucket for raw inbound email ----------
resource "aws_s3_bucket" "inbound" {
  bucket        = "${var.name_prefix}-inbound-email-${data.aws_caller_identity.current.account_id}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "inbound" {
  bucket                  = aws_s3_bucket.inbound.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "inbound" {
  bucket = aws_s3_bucket.inbound.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "inbound" {
  bucket = aws_s3_bucket.inbound.id
  rule {
    id     = "expire-raw-email"
    status = "Enabled"
    filter {}
    expiration {
      days = 30
    }
  }
}

data "aws_iam_policy_document" "inbound" {
  statement {
    sid       = "AllowSESPuts"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.inbound.arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["ses.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_s3_bucket_policy" "inbound" {
  bucket = aws_s3_bucket.inbound.id
  policy = data.aws_iam_policy_document.inbound.json
}

# ---------- Email Lambda ----------
data "aws_iam_policy_document" "email" {
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.inbound.arn}/*"]
  }
  statement {
    actions   = ["dynamodb:PutItem"]
    resources = [var.table_arn]
  }
}

module "fn" {
  source = "../lambda"

  name = "${var.name_prefix}-email-intake"
  source_files = {
    "handler.py"   = "${var.src_dir}/email_intake/handler.py"
    "ticketlib.py" = "${var.src_dir}/common/ticketlib.py"
  }
  policy_json        = data.aws_iam_policy_document.email.json
  log_retention_days = var.log_retention_days
  alarm_topic_arn    = var.alarm_topic_arn
  timeout            = 20

  environment = {
    TABLE_NAME     = var.table_name
    INBOUND_BUCKET = aws_s3_bucket.inbound.bucket
    INBOUND_PREFIX = "raw/"
    SLA_MINUTES    = jsonencode(var.sla_minutes)
  }
}

resource "aws_lambda_permission" "ses" {
  statement_id   = "AllowSES"
  action         = "lambda:InvokeFunction"
  function_name  = module.fn.function_name
  principal      = "ses.amazonaws.com"
  source_account = data.aws_caller_identity.current.account_id
}

# ---------- SES receipt rule ----------
resource "aws_ses_receipt_rule_set" "this" {
  rule_set_name = "${var.name_prefix}-inbound"
}

resource "aws_ses_active_receipt_rule_set" "this" {
  rule_set_name = aws_ses_receipt_rule_set.this.rule_set_name
}

resource "aws_ses_receipt_rule" "to_ticket" {
  name          = "to-ticket"
  rule_set_name = aws_ses_receipt_rule_set.this.rule_set_name
  recipients    = [var.domain] # any address @help.2zcloud.net
  enabled       = true
  scan_enabled  = true

  s3_action {
    bucket_name       = aws_s3_bucket.inbound.bucket
    object_key_prefix = "raw/"
    position          = 1
  }

  lambda_action {
    function_arn    = module.fn.arn
    invocation_type = "Event"
    position        = 2
  }

  depends_on = [
    aws_s3_bucket_policy.inbound,
    aws_lambda_permission.ses,
  ]
}
