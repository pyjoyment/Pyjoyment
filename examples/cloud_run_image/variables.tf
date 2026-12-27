variable "project" {
  description = "The ID of the project of Google Cloud"
  type        = string
}

variable "region" {
  description = "The region of the service and of the bucket"
  type        = string
  default     = "europe-central2"
}

variable "name" {
  description = "The name of the service and of the other resources"
  type        = string
  default     = "pyjoyment-image"
}

variable "image" {
  description = "The public image of Pyjoyment, whose tag Cloud Run resolves when it deploys a revision"
  type        = string
  default     = "docker.io/pyjoyment/pyjoyment:python3.15"
}

variable "mount" {
  description = "Where the application is, the script in a \"secret\", or the directory in a \"bucket\""
  type        = string
  default     = "secret"

  validation {
    condition     = contains(["secret", "bucket"], var.mount)
    error_message = "The application is in a \"secret\" or in a \"bucket\"."
  }
}

variable "enabled" {
  description = "Whether the service runs, or stays with all its resources, scaled to zero, and answers no requests"
  type        = bool
  default     = true
}

variable "public" {
  description = "Whether anyone calls the service, or only who has the role roles/run.invoker"
  type        = bool
  default     = true
}

variable "workers" {
  description = "The number of the workers of the server, for the CPU of the instance"
  type        = number
  default     = 2
}

variable "max_instances" {
  description = "The most instances of the service, which bound its cost"
  type        = number
  default     = 2
}
