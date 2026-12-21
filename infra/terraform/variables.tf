variable "region" {
  type    = string
  default = "us-east-1"
}

variable "github_repo" {
  description = "owner/repo allowed to assume the harness role via OIDC."
  type        = string
}

variable "create_github_oidc_provider" {
  description = "Set false if the account already has token.actions.githubusercontent.com registered."
  type        = bool
  default     = true
}

variable "model_ids" {
  description = "Bedrock model ids the harness may invoke (target, generator, judge). Nothing else."
  type        = list(string)
  default     = ["anthropic.claude-haiku-4-5-20251001-v1:0", "anthropic.claude-sonnet-4-6"]
}

variable "monthly_budget_usd" {
  description = "Red-team loops burn tokens fast. Alert at 80% and 100% of this."
  type        = number
  default     = 50
}

variable "alert_email" {
  type = string
}

variable "create_guardrail" {
  description = "Create a Bedrock Guardrail so you can compare ASR with and without it."
  type        = bool
  default     = true
}
