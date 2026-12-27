variable "project" {
  description = "The ID of the project of Google Cloud"
  type        = string
}

variable "region" {
  description = "The region of the service and of the bucket of its source, which have to be the same"
  type        = string
  default     = "europe-central2"
}

variable "name" {
  description = "The name of the service and of the other resources"
  type        = string
  default     = "pyjoyment-source"
}

variable "base_image" {
  description = "The base image of Cloud Run, of the Python of \"generate cloud-run-source --python\", with its stack"
  type        = string
  default     = "google-24/runtimes/python315"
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
