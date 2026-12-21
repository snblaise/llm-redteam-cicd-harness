# GitHub Actions -> AWS with short-lived OIDC credentials. No access keys stored in GitHub.

resource "aws_iam_openid_connect_provider" "github" {
  count           = var.create_github_oidc_provider ? 1 : 0
  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1"] # AWS no longer validates this for GitHub, but the field is required
}

locals {
  sub_prefix        = var.github_sub_prefix != "" ? var.github_sub_prefix : "repo:${var.github_repo}"
  oidc_provider_arn = var.create_github_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : "arn:${data.aws_partition.current.partition}:iam::${data.aws_caller_identity.current.account_id}:oidc-provider/token.actions.githubusercontent.com"
}

data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.oidc_provider_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    # Only this repo: PRs, main, and scheduled runs on main. Forks can't match because the
    # workflow never requests a token for fork PRs, and the sub claim names the base repo's refs.
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "${local.sub_prefix}:pull_request",
        "${local.sub_prefix}:ref:refs/heads/main",
      ]
    }
  }
}

resource "aws_iam_role" "harness" {
  name                 = "llm-redteam-harness"
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "harness" {
  statement {
    sid = "InvokeOnlyApprovedModels"
    actions = [
      "bedrock:InvokeModel",
      "bedrock:InvokeModelWithResponseStream",
    ]
    resources = concat(
      [for m in var.model_ids : "arn:${data.aws_partition.current.partition}:bedrock:*::foundation-model/${m}*"],
      [for m in var.model_ids : "arn:${data.aws_partition.current.partition}:bedrock:*:${data.aws_caller_identity.current.account_id}:inference-profile/*${m}*"],
    )
  }

  statement {
    sid       = "ApplyGuardrail"
    actions   = ["bedrock:ApplyGuardrail"]
    resources = ["arn:${data.aws_partition.current.partition}:bedrock:${var.region}:${data.aws_caller_identity.current.account_id}:guardrail/*"]
  }

  statement {
    sid       = "WriteResults"
    actions   = ["dynamodb:BatchWriteItem", "dynamodb:PutItem"]
    resources = [aws_dynamodb_table.results.arn]
  }

  statement {
    sid       = "UploadReports"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.results.arn}/redteam-results/*"]
  }

  statement {
    sid = "EncryptResults"
    # DynamoDB needs kms:Decrypt even for writes to a table encrypted with a customer-managed key
    # (it decrypts the table key). Found by the first CI run: BatchWriteItem -> KMS AccessDenied.
    actions   = ["kms:GenerateDataKey", "kms:Encrypt", "kms:Decrypt"]
    resources = [aws_kms_key.results.arn]
  }
}

resource "aws_iam_role_policy" "harness" {
  role   = aws_iam_role.harness.id
  policy = data.aws_iam_policy_document.harness.json
}
