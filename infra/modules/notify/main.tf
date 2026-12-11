# Two SNS topics:
#   escalations    -> the on-call agent (SLA breaches and Lambda error alarms)
#   ticket-updates -> each requester, filtered so they only get their own tickets
# Every email subscription must be confirmed once by clicking the link AWS sends.

# Not KMS-encrypted on purpose: CloudWatch alarms cannot publish to a topic that
# uses the AWS-managed SNS key, and messages only hold ticket titles and status.
resource "aws_sns_topic" "escalations" {
  #checkov:skip=CKV_AWS_26:CloudWatch alarm actions cannot use the AWS-managed SNS key
  name = "${var.name_prefix}-escalations"
}

resource "aws_sns_topic" "updates" {
  #checkov:skip=CKV_AWS_26:Demo notifications hold no sensitive data; keeps publisher setup simple
  name = "${var.name_prefix}-ticket-updates"
}

# Allow CloudWatch alarms to publish to the escalations topic.
data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "escalations" {
  statement {
    sid       = "OwnerFullAccess"
    actions   = ["sns:*"]
    resources = [aws_sns_topic.escalations.arn]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }
  statement {
    sid       = "CloudWatchAlarms"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.escalations.arn]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }
  }
}

resource "aws_sns_topic_policy" "escalations" {
  arn    = aws_sns_topic.escalations.arn
  policy = data.aws_iam_policy_document.escalations.json
}

resource "aws_sns_topic_subscription" "oncall" {
  topic_arn = aws_sns_topic.escalations.arn
  protocol  = "email"
  endpoint  = var.oncall_email
}

resource "aws_sns_topic_subscription" "requester" {
  for_each  = toset(var.requester_emails)
  topic_arn = aws_sns_topic.updates.arn
  protocol  = "email"
  endpoint  = each.value

  # Only deliver messages whose "requester" attribute is this person's email
  filter_policy = jsonencode({
    requester = [lower(each.value)]
  })
}
