variable "region" {
  description = "AWS region. Everything of this project stays in eu-north-1."
  type        = string
  default     = "eu-north-1"

  validation {
    condition     = var.region == "eu-north-1"
    error_message = "This project stays in eu-north-1: the pipeline roles allow no other region."
  }
}
